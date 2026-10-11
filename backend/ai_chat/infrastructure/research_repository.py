"""Transactional R4 owner. PostgreSQL locks fence all execution effects.

SQLite is supported only for sequential local tests. Source authority is always
reloaded through the supplied server-owned port, never an HTTP payload.
"""

import json
from dataclasses import replace
from datetime import timedelta, timezone
from decimal import Context, Decimal, localcontext
from uuid import UUID

from django.db import transaction
from django.db.models import Q

from ..application.research.budget import charge_usage
from ..application.research.checkpoints import validate_checkpoint
from ..application.research.evidence import render_artifact, validate_artifact
from ..application.research.execution import reconcile_costs, validate_execution_lease
from ..application.research.lifecycle import advance_run, request_cancellation
from ..domain.research_contracts import (
    ResearchAnswerState,
    ResearchContractError,
    ResearchPlan,
    ResearchRequest,
    ResearchRunSnapshot,
    ResearchRunState,
    _aware_datetime,
    _integer,
    canonical_request_hash,
    check_request_identity,
)
from ..domain.research_contracts import (
    ResearchCheckpoint as Checkpoint,
)
from ..domain.research_contracts import (
    ResearchUsage as Usage,
)
from ..domain.research_evidence import ResearchArtifactManifest, require
from ..domain.research_execution import (
    ResearchAttemptCost,
    ResearchAuthority,
    ResearchExecutionLease,
)
from ..domain.research_execution import (
    ResearchReservation as Reservation,
)
from ..research_store.models import (
    ChatResearchRun,
    PublishedResearchArtifact,
    ResearchCheckpoint,
    ResearchEvent,
    ResearchOutbox,
    ResearchOwner,
    ResearchProviderGate,
    ResearchReservation,
    ResearchSettlement,
    ResearchStepAttempt,
    ResearchUsage,
)

TERMINAL = {"completed", "failed", "cancelled", "expired"}


def utc(now):
    _aware_datetime(now, "now")
    return now.astimezone(timezone.utc)


class ResearchRepository:
    def __init__(self, *, using="default"):
        self.using = using

    def _query(self, model):
        return model.objects.using(self.using)

    def provider_blocked(self, provider_key):
        return self._query(ResearchProviderGate).filter(pk=provider_key, blocked=True).exists()

    def block_provider(self, provider_key):
        self._query(ResearchProviderGate).update_or_create(pk=provider_key,
            defaults={"blocked": True, "reason_code": "provider_quota_exhausted"})

    def reset_provider_gate(self, provider_key):
        self._query(ResearchProviderGate).update_or_create(pk=provider_key,
            defaults={"blocked": False, "reason_code": ""})

    def provision_owner(self, authority):
        """Trusted administrative operation; deliberately absent from the API."""
        require(type(authority) is ResearchAuthority, "invalid_execution", "Invalid authority")
        with transaction.atomic(using=self.using):
            owner, _ = self._query(ResearchOwner).get_or_create(
                tenant_id=authority.tenant_id, principal_id=authority.principal_id,
                defaults={"authorization_epoch": authority.authorization_epoch, "policy_epoch": authority.policy_epoch,
                          "allowed": authority.allowed})
            owner = self._query(ResearchOwner).select_for_update().get(pk=owner.pk)
            require(authority.authorization_epoch >= owner.authorization_epoch and authority.policy_epoch >= owner.policy_epoch,
                    "authorization_changed", "Authority epochs cannot move backwards")
            require(owner.allowed == authority.allowed or authority.authorization_epoch > owner.authorization_epoch,
                    "authorization_changed", "Changing access requires a new authorization epoch")
            owner.authorization_epoch = authority.authorization_epoch
            owner.policy_epoch = authority.policy_epoch
            owner.allowed = authority.allowed
            owner.save(using=self.using)
            return owner

    def _owner(self, authority, *, allowed=True):
        require(type(authority) is ResearchAuthority, "invalid_execution", "Invalid authority")
        owner = self._query(ResearchOwner).select_for_update().filter(
            tenant_id=authority.tenant_id, principal_id=authority.principal_id).first()
        require(owner is not None, "not_found", "Research owner not found")
        require((owner.authorization_epoch, owner.policy_epoch) == (authority.authorization_epoch, authority.policy_epoch),
                "authorization_changed", "Current owner epochs changed")
        require(not allowed or (owner.allowed and authority.allowed), "authorization_changed", "Research access denied")
        require(not allowed or self._identity_active(owner), "authorization_changed", "Current user access changed")
        return owner

    def _owner_identity(self, authority):
        """Lock the owner identity for economic reconciliation, ignoring stale epochs.

        This deliberately does not authorize evidence or output. It only lets a
        known cost/usage receipt be recorded against the same tenant/principal
        after their permission epochs have changed.
        """
        require(type(authority) is ResearchAuthority, "invalid_execution", "Invalid authority")
        owner = self._query(ResearchOwner).select_for_update().filter(
            tenant_id=authority.tenant_id, principal_id=authority.principal_id
        ).first()
        require(owner is not None, "not_found", "Research owner not found")
        return owner

    def _identity_active(self, owner):
        if not owner.tenant_id.startswith("user:"):
            return True  # Explicit internal scopes use the server-owned ledger.
        from django.contrib.auth import get_user_model
        if not owner.principal_id.isascii() or not owner.principal_id.isdigit():
            return False
        return self._query(get_user_model()).filter(pk=owner.principal_id, is_active=True).exists()

    def _run(self, run_id, authority, *, allowed=True):
        owner = self._owner(authority, allowed=allowed)
        try:
            run_uuid = UUID(str(run_id))
        except (ValueError, TypeError, AttributeError):
            require(False, "not_found", "Research run not found")
        run = self._query(ChatResearchRun).select_for_update().filter(pk=run_uuid, owner=owner).first()
        require(run is not None, "not_found", "Research run not found")
        return run

    def _run_for_economics(self, run_id, authority):
        """Lock owner before run while preserving same-owner economic receipts."""
        owner = self._owner_identity(authority)
        try:
            run_uuid = UUID(str(run_id))
        except (ValueError, TypeError, AttributeError):
            require(False, "not_found", "Research run not found")
        run = self._query(ChatResearchRun).select_for_update().filter(
            pk=run_uuid, owner=owner
        ).first()
        require(run is not None, "not_found", "Research run not found")
        return run

    @staticmethod
    def snapshot(run):
        return ResearchRunSnapshot(str(run.pk), run.request_hash, run.plan_version, ResearchRunState(run.state),
                                   run.cancellation_epoch, run.cancel_requested,
                                   ResearchAnswerState(run.answer_state) if run.answer_state else None)

    @staticmethod
    def plan(run):
        return ResearchPlan.from_dict(run.plan_payload)

    @staticmethod
    def _authority(owner):
        return ResearchAuthority(owner.tenant_id, owner.principal_id, owner.authorization_epoch, owner.policy_epoch, owner.allowed)

    def _event(self, run, event_type, **payload):
        require(event_type in {"accepted", "budget_reserved", "queued", "running", "checkpoint", "validating",
                               "publishing", "completed", "cancel_requested", "cancelled", "failed", "expired", "recovery"},
                "invalid_event", "Event type is not public")
        require(set(payload) <= {"state", "step_id", "reason_code", "answer_state", "missing_obligations"},
                "invalid_event", "Public events cannot contain drafts or evidence")
        run.event_sequence += 1
        self._query(ResearchEvent).create(run=run, sequence=run.event_sequence, event_type=event_type, payload=payload)
        run.save(using=self.using)

    def admit(self, request, plan, authority, *, allowance, pending_limit, now):
        require(type(request) is ResearchRequest and type(plan) is ResearchPlan, "invalid_request", "Invalid admission")
        require(type(pending_limit) is int and pending_limit > 0, "invalid_request", "Invalid pending quota")
        require(plan.request_hash == canonical_request_hash(request), "request_conflict", "Plan request hash mismatch")
        require(utc(now) < utc(plan.budget.deadline), "deadline_exceeded", "Admission deadline exceeded")
        Reservation("validation", "validation", allowance)
        maximum_attempts = min(128, plan.budget.max_tool_calls + plan.budget.max_search_calls + plan.budget.max_llm_calls)
        require(allowance >= Decimal(maximum_attempts), "reservation_exceeded",
                "Simulation admission must reserve the bounded worst-case attempt allowance")
        with transaction.atomic(using=self.using):
            owner = self._owner(authority)
            existing = self._query(ChatResearchRun).filter(owner=owner, branch="research",
                                                          idempotency_key=request.idempotency_key).first()
            if existing:
                check_request_identity(existing.request_hash, request)
                return self.snapshot(existing), True
            pending = self._query(ChatResearchRun).filter(owner=owner).exclude(state__in=TERMINAL).count()
            require(pending < pending_limit, "pending_quota", "Research pending quota reached")
            run = self._query(ChatResearchRun).create(
                owner=owner, idempotency_key=request.idempotency_key, request_hash=plan.request_hash,
                request_payload=request.to_dict(), plan_payload=plan.to_dict(), plan_version=plan.version,
                deadline=plan.budget.deadline, usage=Usage().to_dict())
            self._query(ResearchReservation).create(run=run, amount=allowance)
            self._query(ResearchOutbox).create(run=run)
            for event in ("accepted", "budget_reserved", "queued"):
                self._event(run, event, state=event)
            return self.snapshot(run), False

    def acquire(self, run_id, authority, *, now, ttl_seconds=30, clock=None):
        require(type(ttl_seconds) is int and 1 <= ttl_seconds <= 300, "invalid_execution", "Invalid lease TTL")
        require(clock is None or callable(clock), "invalid_execution", "Invalid acquisition clock")
        with transaction.atomic(using=self.using):
            run = self._run(run_id, authority)
            if run.state in TERMINAL or run.cancel_requested:
                return None
            lease_now = clock() if clock is not None else now
            require(utc(lease_now) < utc(run.deadline), "deadline_exceeded", "Execution deadline exceeded")
            if run.lease_until and utc(run.lease_until) > utc(lease_now):
                return None
            require(run.state in {"queued", "running"}, "invalid_transition", "Run cannot acquire a lease")
            if run.lease_until:
                self._query(ResearchStepAttempt).filter(run=run, state__in=["prepared", "in_flight"]).update(
                    state="abandoned", cost_outcome="unknown")
            run.lease_epoch += 1
            run.lease_until = min(utc(lease_now) + timedelta(seconds=ttl_seconds), utc(run.deadline))
            run.lease_authorization_epoch = authority.authorization_epoch
            run.lease_policy_epoch = authority.policy_epoch
            run.state = "running"
            self._event(run, "running", state="running")
            return self._lease(run, authority)

    @staticmethod
    def _lease(run, authority):
        return ResearchExecutionLease(str(run.pk), run.request_hash, run.plan_version, authority.tenant_id,
            authority.principal_id, run.lease_epoch, run.lease_authorization_epoch, run.lease_policy_epoch,
            run.cancellation_epoch, run.lease_until)

    def _guard(self, run, lease, authority, *, now, operation):
        require(type(lease) is ResearchExecutionLease and lease.valid_until == run.lease_until,
                "stale_lease", "Committed lease has changed")
        validate_execution_lease(lease, self.snapshot(run), self.plan(run), self._authority(run.owner),
                                 now=now, current_lease_epoch=run.lease_epoch, operation=operation)

    def renew(self, lease, authority, *, now, ttl_seconds=30):
        require(type(ttl_seconds) is int and 1 <= ttl_seconds <= 300, "invalid_execution", "Invalid lease TTL")
        with transaction.atomic(using=self.using):
            run = self._run(lease.run_id, authority)
            self._guard(run, lease, authority, now=now, operation="resume")
            run.lease_until = min(utc(now) + timedelta(seconds=ttl_seconds), utc(run.deadline))
            run.save(using=self.using)
            return self._lease(run, authority)

    def cancel(self, run_id, authority):
        with transaction.atomic(using=self.using):
            run = self._run(run_id, authority)
            if run.state in TERMINAL:
                return self.snapshot(run)
            updated = request_cancellation(self.snapshot(run))
            if not run.cancel_requested:
                run.cancellation_epoch = updated.cancellation_epoch
                run.cancel_requested = True
                self._event(run, "cancel_requested", state=run.state)
            return self.snapshot(run)

    def prepare_attempt(self, lease, authority, step_id, *, allowance, allocated_usage, now):
        Reservation("validation", lease.run_id, allowance)
        require(type(allocated_usage) is Usage, "invalid_usage", "Invalid usage allocation")
        require(allowance <= Decimal("1"), "invalid_cost", "Simulation attempt allowance cannot exceed one internal credit")
        require(allocated_usage.tool_calls + allocated_usage.search_calls + allocated_usage.llm_calls > 0,
                "invalid_usage", "Paid I/O must reserve at least one counted call")
        with transaction.atomic(using=self.using):
            run = self._run(lease.run_id, authority)
            self._guard(run, lease, authority, now=now, operation="paid_io")
            plan = self.plan(run)
            step = next((item for item in plan.steps if item.step_id == step_id), None)
            require(step is not None, "invalid_step", "Unknown research step")
            latest = self._query(ResearchCheckpoint).filter(run=run).order_by("-sequence").first()
            completed = set(latest.payload["completed_step_ids"]) if latest else set()
            require(step_id not in completed and set(step.depends_on) <= completed,
                    "checkpoint_dependencies", "Step is completed or its dependencies are missing")
            require(not self._query(ResearchStepAttempt).filter(run=run, step_id=step_id,
                    state__in=["prepared", "in_flight"]).exists(), "attempt_active", "Step already has an active attempt")
            for key, amount in allocated_usage.to_dict().items():
                require(amount <= step.allocation.to_dict()[key], "budget_exceeded", "Attempt exceeds step allocation")
            require(allocated_usage.llm_calls == step.allocation.llm_calls
                    and allocated_usage.tool_calls == step.allocation.tool_calls
                    and allocated_usage.search_calls == step.allocation.search_calls,
                    "invalid_usage", "Attempt must reserve every planned call")
            attempts = list(self._query(ResearchStepAttempt).filter(run=run))
            require(len(attempts) < 128 and not run.attempt_set_closed, "attempt_set_closed", "Attempt set is closed or full")
            with localcontext(Context(prec=32)):
                total = sum((item.allowance for item in attempts), Decimal(0)) + allowance
            require(total <= run.reservation.amount, "reservation_exceeded", "Attempt exceeds remaining reservation")
            used = charge_usage(plan.budget, Usage.from_dict(run.usage), allocated_usage,
                                now=now, finalizing=step.kind == "finalize")
            ordinal = 1 + max((item.ordinal for item in attempts if item.step_id == step_id), default=0)
            attempt = self._query(ResearchStepAttempt).create(run=run, step_id=step_id, ordinal=ordinal,
                lease_epoch=lease.lease_epoch, allowance=allowance, allocated_usage=allocated_usage.to_dict())
            run.usage = used.to_dict()
            run.save(using=self.using)
            return str(attempt.pk)

    def mark_dispatched(self, lease, authority, attempt_id, *, now):
        with transaction.atomic(using=self.using):
            run = self._run(lease.run_id, authority)
            self._guard(run, lease, authority, now=now, operation="paid_io")
            attempt = self._query(ResearchStepAttempt).filter(pk=attempt_id, run=run, lease_epoch=lease.lease_epoch).first()
            require(attempt is not None and attempt.state == "prepared", "attempt_conflict", "Attempt cannot dispatch again")
            attempt.state = "in_flight"
            attempt.cost_outcome = "in_flight"
            attempt.save(using=self.using)

    def resolve_attempt(self, run_id, authority, attempt_id, *, outcome, actual_cost, actual_usage,
                        output, now, certified_not_sent=False, clock=None, output_fence=None,
                        clock_rollback_fallback=None):
        """Usage can reconcile after cancel/lease loss. This cannot publish output."""
        require(type(actual_usage) is Usage, "invalid_usage", "Resolved usage must be explicit")
        require(type(certified_not_sent) is bool, "invalid_cost", "Invalid non-dispatch receipt")
        require(clock is None or callable(clock), "invalid_cost", "clock must be callable")
        require(output_fence is None or callable(output_fence), "invalid_cost", "Invalid output fence")
        require(clock_rollback_fallback is None or callable(clock_rollback_fallback),
                "invalid_cost", "Invalid clock rollback fallback")
        fence_error = None
        clock_rolled_back = False
        with transaction.atomic(using=self.using):
            # Economic reconciliation is identity-scoped. It intentionally
            # locks owner before run, then suppresses output below unless every
            # current owner/lease fence still agrees.
            run = self._run_for_economics(run_id, authority)
            attempt = self._query(ResearchStepAttempt).select_for_update().filter(pk=attempt_id, run=run).first()
            require(attempt is not None, "not_found", "Attempt not found")
            try:
                resolution_now = clock() if clock is not None else now
            except ResearchContractError as exc:
                if exc.code != "clock_rollback" or clock_rollback_fallback is None:
                    raise
                # Prepared jobs may already have a bounded, trusted usage
                # receipt when the clock fails while waiting for these locks.
                # Keep the economic write timestamp at the last observed
                # instant, suppress all output, then surface the clock error
                # after this transaction commits.
                resolution_now = clock_rollback_fallback()
                fence_error = exc
                clock_rolled_back = True
            utc(resolution_now)
            ResearchAttemptCost(str(attempt.pk), attempt.allowance, outcome, actual_cost)
            require(outcome in {"confirmed", "not_sent"}, "invalid_cost", "Unresolved usage cannot be certified")
            require(outcome != "not_sent" or (certified_not_sent and (attempt.state == "prepared"
                    or (attempt.resolved_at is not None and attempt.cost_outcome == "not_sent"))
                    and actual_usage == Usage() and output is None), "invalid_cost", "Non-dispatch must be independently certified")
            require(outcome != "confirmed" or attempt.state != "prepared", "attempt_conflict", "Attempt was not dispatched")
            allocated = Usage.from_dict(attempt.allocated_usage)
            require(all(value <= allocated.to_dict()[key] for key, value in actual_usage.to_dict().items()),
                    "budget_exceeded", "Receipt exceeds reserved usage")
            if outcome == "confirmed":
                require(all(getattr(actual_usage, key) == getattr(allocated, key)
                        for key in ("llm_calls", "tool_calls", "search_calls")),
                        "invalid_usage", "Dispatched calls must remain accounted")
            output_permitted = (not clock_rolled_back and run.state == "running"
                and not run.cancel_requested and run.owner.allowed
                and authority.allowed
                and authority.authorization_epoch == run.owner.authorization_epoch
                and authority.policy_epoch == run.owner.policy_epoch
                and run.lease_authorization_epoch == run.owner.authorization_epoch
                and run.lease_policy_epoch == run.owner.policy_epoch
                and self._identity_active(run.owner) and attempt.lease_epoch == run.lease_epoch
                and run.lease_until is not None and utc(resolution_now) < utc(run.lease_until))
            if output_permitted and output is not None and output_fence is not None:
                try:
                    # Run source access inside a savepoint. A failed query in
                    # the fence must roll back only that validation attempt so
                    # the outer transaction can still commit known usage and
                    # cost with output suppressed.
                    with transaction.atomic(using=self.using):
                        fenced_at = output_fence(run, attempt)
                    if fenced_at is not None:
                        utc(fenced_at)
                        resolution_now = fenced_at
                        output_permitted = (
                            run.state == "running"
                            and not run.cancel_requested
                            and run.owner.allowed
                            and authority.allowed
                            and authority.authorization_epoch
                            == run.owner.authorization_epoch
                            and authority.policy_epoch == run.owner.policy_epoch
                            and run.lease_authorization_epoch
                            == run.owner.authorization_epoch
                            and run.lease_policy_epoch == run.owner.policy_epoch
                            and self._identity_active(run.owner)
                            and attempt.lease_epoch == run.lease_epoch
                            and run.lease_until is not None
                            and utc(resolution_now) < utc(run.lease_until)
                        )
                except Exception as exc:  # noqa: BLE001 - every ordinary source-fence failure must commit economics
                    # A stale source fence must suppress output without
                    # rolling back the known economic receipt. Re-raise only
                    # after this atomic block commits.
                    fence_error = exc
                    output_permitted = False
            if attempt.resolved_at is not None:
                require((attempt.cost_outcome, attempt.actual_cost, attempt.actual_usage)
                        == (outcome, actual_cost, actual_usage.to_dict())
                        and (not output_permitted or attempt.output_payload == output),
                        "attempt_conflict", "Resolved receipt is immutable")
            else:
                # Late usage/cost can reconcile without permission to persist
                # new evidence. Never attach late output after a stale fence.
                if not output_permitted:
                    output = None
                attempt.cost_outcome = outcome
                attempt.actual_cost = actual_cost
                attempt.actual_usage = actual_usage.to_dict()
                attempt.output_payload = output
                attempt.state = "resolved"
                attempt.resolved_at = utc(resolution_now)
                attempt.save(using=self.using)
                self._query(ResearchUsage).create(attempt=attempt, payload=actual_usage.to_dict())
        if fence_error is not None:
            raise fence_error

    def record_provider_receipt(self, run_id, authority, attempt_id, receipt):
        """Safe economic metadata survives cancellation/revocation; no draft text."""
        fields = {"provider_status", "response_id", "configured_model", "returned_model", "api_kind",
                  "provider_billing", "quota_currency", "quota_policy", "elapsed_seconds", "usage"}
        require(type(receipt) is dict and set(receipt) == fields and len(json.dumps(receipt)) <= 4096,
                "invalid_usage", "Unexpected provider receipt fields")
        require(receipt["provider_billing"] == "unreconciled" and receipt["quota_currency"] == "internal_credit"
                and receipt["quota_policy"] == "r4-internal-per-call/v2", "invalid_cost", "Unexpected quota receipt")
        if receipt["usage"] is not None:
            Usage.from_dict(receipt["usage"])
        with transaction.atomic(using=self.using):
            owner = self._owner_identity(authority)
            run = self._query(ChatResearchRun).select_for_update().filter(pk=run_id, owner=owner).first()
            require(run is not None, "not_found", "Research run not found")
            attempt = self._query(ResearchStepAttempt).select_for_update().filter(pk=attempt_id, run=run).first()
            require(attempt is not None and attempt.state != "prepared", "attempt_conflict", "Provider attempt was not dispatched")
            require(attempt.provider_receipt is None or attempt.provider_receipt == receipt,
                    "attempt_conflict", "Provider receipt is immutable")
            attempt.provider_receipt = receipt
            attempt.save(using=self.using, update_fields=["provider_receipt"])

    def checkpoint(self, lease, authority, completed_step_ids, *, now):
        with transaction.atomic(using=self.using):
            run = self._run(lease.run_id, authority)
            self._guard(run, lease, authority, now=now, operation="admit_evidence")
            latest = self._query(ResearchCheckpoint).filter(run=run).order_by("-sequence").first()
            previous = set(latest.payload["completed_step_ids"]) if latest else set()
            require(previous <= set(completed_step_ids), "checkpoint_mismatch", "Checkpoint cannot discard completed work")
            payload = Checkpoint(str(run.pk), run.request_hash, run.plan_version, run.cancellation_epoch,
                                 completed_step_ids, Usage.from_dict(run.usage))
            validate_checkpoint(payload, self.snapshot(run), self.plan(run), now=now)
            receipts = []
            for step_id in completed_step_ids:
                receipt = self._query(ResearchStepAttempt).filter(run=run, step_id=step_id,
                    cost_outcome="confirmed", state="resolved", output_payload__isnull=False).order_by("-ordinal").first()
                require(receipt is not None, "checkpoint_receipt_missing", "Completed step needs a durable receipt")
                receipts.append(receipt.output_payload)
            if latest and latest.payload == payload.to_dict():
                return payload
            self._query(ResearchCheckpoint).create(run=run, sequence=(latest.sequence + 1 if latest else 1),
                lease_epoch=lease.lease_epoch, payload=payload.to_dict(), output_payload=receipts)
            self._event(run, "checkpoint", state=run.state)
            return payload

    def advance(self, lease, authority, target, *, now):
        require(target in {"validating", "publishing"}, "invalid_transition", "Use terminal/publication operations")
        with transaction.atomic(using=self.using):
            run = self._run(lease.run_id, authority)
            require(lease.valid_until == run.lease_until, "stale_lease", "Committed lease changed")
            # Validate every identity/epoch/time field at both stage boundaries;
            # advance_run below separately validates the actual stage edge.
            validate_execution_lease(lease, replace(self.snapshot(run), state=ResearchRunState.RUNNING),
                self.plan(run), self._authority(run.owner), now=now, current_lease_epoch=run.lease_epoch,
                operation="admit_evidence")
            latest = self._query(ResearchCheckpoint).filter(run=run).order_by("-sequence").first()
            require(latest is not None and set(latest.payload["completed_step_ids"])
                    == {step.step_id for step in self.plan(run).steps}, "checkpoint_dependencies", "All steps must be durable")
            updated = advance_run(self.snapshot(run), ResearchRunState(target), budget=self.plan(run).budget,
                                  now=now, expected_cancellation_epoch=lease.cancellation_epoch)
            run.state = updated.state.value
            self._event(run, target, state=target)

    def publish(self, lease, authority, artifact, source_authority, *, now, fixture_allowed=False):
        with transaction.atomic(using=self.using):
            run = self._run(lease.run_id, authority)
            existing = self._query(PublishedResearchArtifact).filter(run=run).first()
            if existing:
                current = self.read_artifact(str(run.pk), authority, source_authority, now=now,
                                             fixture_allowed=fixture_allowed)
                require(current.content_hash == artifact.content_hash, "artifact_conflict", "Published artifact is immutable")
                return str(existing.pk)
            self._guard(run, lease, authority, now=now, operation="publish")
            validate_artifact(artifact, ResearchRequest.from_dict(run.request_payload), self.plan(run), self.snapshot(run),
                              authority, source_authority, now=now, fixture_allowed=fixture_allowed)
            latest = self._query(ResearchCheckpoint).filter(run=run).order_by("-sequence").first()
            require(latest is not None and set(latest.payload["completed_step_ids"])
                    == {step.step_id for step in self.plan(run).steps}, "checkpoint_dependencies", "Finalization not durable")
            durable_evidence = [entry for receipt in latest.output_payload for entry in receipt.get("evidence", [])]
            durable_findings = [entry for receipt in latest.output_payload for entry in receipt.get("findings", [])]
            require([item.to_dict() for item in artifact.evidence] == durable_evidence
                    and [item.to_dict() for item in artifact.findings] == durable_findings,
                    "artifact_mismatch", "Artifact is not the closed durable evidence snapshot")
            expires = min((item.grant.valid_until for item in artifact.evidence), default=utc(now) + timedelta(days=1))
            row = self._query(PublishedResearchArtifact).create(run=run, content_hash=artifact.content_hash,
                manifest=artifact.to_dict(), rendered_text=render_artifact(artifact), fixture=artifact.fixture, expires_at=expires)
            run.state = "completed"
            run.answer_state = artifact.answer_state
            run.attempt_set_closed = True
            self._event(run, "completed", state="completed", answer_state=artifact.answer_state,
                        missing_obligations=list(artifact.missing_obligations))
            return str(row.pk)

    def read_artifact(self, run_id, authority, source_authority, *, now, fixture_allowed=False):
        with transaction.atomic(using=self.using):
            run = self._run(run_id, authority)
            row = self._query(PublishedResearchArtifact).filter(run=run).first()
            require(run.state == "completed" and row is not None and not row.revoked and utc(now) < utc(row.expires_at),
                    "not_found", "Research artifact is unavailable")
            artifact = ResearchArtifactManifest.from_dict(row.manifest)
            require(artifact.content_hash == row.content_hash, "artifact_mismatch", "Stored artifact hash mismatch")
            validate_artifact(artifact, ResearchRequest.from_dict(run.request_payload), self.plan(run), self.snapshot(run),
                              authority, source_authority, now=now, fixture_allowed=fixture_allowed)
            return artifact

    def terminate(self, run_id, authority, *, state, reason_code, now):
        require(state in {"failed", "cancelled", "expired"} and reason_code in {
            "cancelled", "deadline_exceeded", "worker_lost", "budget_exceeded", "source_forbidden", "dependency_error",
            "authorization_changed", "research_failed", "reservation_exceeded", "unsupported_claim"},
            "invalid_transition", "Invalid safe terminal reason")
        with transaction.atomic(using=self.using):
            run = self._run(run_id, authority, allowed=False)
            if run.state in TERMINAL:
                return self.snapshot(run)
            require(state != "cancelled" or run.cancel_requested, "invalid_transition", "Cancellation was not requested")
            run.state, run.error_code = state, reason_code
            run.attempt_set_closed = True
            self._query(ResearchStepAttempt).filter(run=run, state__in=["prepared", "in_flight"]).update(
                state="abandoned", cost_outcome="unknown")
            self._event(run, state, state=state, reason_code=reason_code)
            return self.snapshot(run)

    def settle(self, run_id, authority):
        with transaction.atomic(using=self.using):
            # Settlement only reconciles already durable economic receipts;
            # a stale authority epoch must not prevent cleanup for the same
            # owner identity. This grants no output or source permission.
            run = self._run_for_economics(run_id, authority)
            reservation = run.reservation
            result = reconcile_costs(Reservation(str(reservation.pk), str(run.pk), reservation.amount), tuple(
                ResearchAttemptCost(str(item.pk), item.allowance, item.cost_outcome, item.actual_cost)
                for item in self._query(ResearchStepAttempt).filter(run=run)), attempt_set_closed=run.attempt_set_closed)
            if result.settlement_ready:
                row, _ = self._query(ResearchSettlement).get_or_create(reservation=reservation,
                    defaults={"confirmed_charge": result.confirmed_charge, "refunded_amount": result.refundable_amount})
                require(row.confirmed_charge == result.confirmed_charge and row.refunded_amount == result.refundable_amount,
                        "settlement_conflict", "Applied settlement is immutable")
            return result

    def status(self, run_id, authority, *, after_sequence=0):
        require(type(after_sequence) is int and after_sequence >= 0, "invalid_request", "Invalid event cursor")
        with transaction.atomic(using=self.using):
            run = self._run(run_id, authority)
            require(after_sequence <= run.event_sequence, "invalid_request", "Cursor is ahead of stored events")
            page = list(self._query(ResearchEvent).filter(run=run, sequence__gt=after_sequence).order_by("sequence")[:129])
            events = page[:128]
            return {"schema_version": "research-status/v1", "job": self.snapshot(run).to_dict(),
                    "sequence": events[-1].sequence if events else after_sequence,
                    "latest_sequence": run.event_sequence, "has_more": len(page) > 128, "error_code": run.error_code,
                    "events": [{"sequence": item.sequence, "event_type": item.event_type, "payload": item.payload}
                               for item in events]}

    def history(self, authority, *, before=None, limit=20):
        """Owner-scoped metadata only. A cursor never grants access to another run."""
        _integer(limit, "limit", minimum=1, maximum=50)
        with transaction.atomic(using=self.using):
            owner = self._owner(authority)
            rows = self._query(ChatResearchRun).filter(owner=owner)
            if before is not None:
                boundary = self._run(before, authority)
                rows = rows.filter(Q(created_at__lt=boundary.created_at)
                                   | Q(created_at=boundary.created_at, id__lt=boundary.id))
            page = list(rows.order_by("-created_at", "-id")[:limit + 1])
            return {"schema_version": "research-job-history/v1",
                    "items": [{"job_id": str(row.id), "question": row.request_payload["question"],
                               "created_at": row.created_at.isoformat(), "state": row.state,
                               "answer_state": row.answer_state, "error_code": row.error_code}
                              for row in page[:limit]],
                    "next_cursor": str(page[limit - 1].id) if len(page) > limit else None}

    def resume_payload(self, lease, authority, *, now):
        with transaction.atomic(using=self.using):
            run = self._run(lease.run_id, authority)
            self._guard(run, lease, authority, now=now, operation="resume")
            checkpoint = self._query(ResearchCheckpoint).filter(run=run).order_by("-sequence").first()
            completed = list(checkpoint.payload["completed_step_ids"]) if checkpoint else []
            # A confirmed output+usage receipt survived even if checkpoint ack
            # crashed. Reuse that durable receipt rather than invoking again.
            for step in self.plan(run).steps:
                if step.step_id in completed or not set(step.depends_on) <= set(completed):
                    continue
                receipt = self._query(ResearchStepAttempt).filter(run=run, step_id=step.step_id,
                    cost_outcome="confirmed", state="resolved", output_payload__isnull=False).exists()
                if receipt:
                    completed.append(step.step_id)
            if completed and (checkpoint is None or completed != checkpoint.payload["completed_step_ids"]):
                self.checkpoint(lease, authority, tuple(completed), now=now)
                checkpoint = self._query(ResearchCheckpoint).filter(run=run).order_by("-sequence").first()
            return {"request": run.request_payload, "plan": run.plan_payload,
                    "checkpoint": checkpoint.payload if checkpoint else None,
                    "receipts": checkpoint.output_payload if checkpoint else []}

    def dispatch_outbox(self, transport, *, now, limit=32):
        require(type(limit) is int and 1 <= limit <= 128, "invalid_request", "Invalid outbox limit")
        delivered = 0
        ids = list(self._query(ResearchOutbox).filter(delivered_at__isnull=True).order_by("created_at")
                   .values_list("pk", flat=True)[:limit])
        for row_id in ids:
            with transaction.atomic(using=self.using):
                row = self._query(ResearchOutbox).select_for_update().get(pk=row_id)
                if row.delivered_at is not None:
                    continue
                # Broker success followed by DB failure redelivers the same run.
                # Transport and acquire therefore never promise exactly-once I/O.
                transport.enqueue(str(row.run_id), message_id=str(row.pk))
                row.deliveries += 1
                row.delivered_at = utc(now)
                row.save(using=self.using)
                delivered += 1
        return delivered

    def recover(self, *, now, max_recoveries=3, limit=32):
        require(type(max_recoveries) is int and 0 <= max_recoveries <= 10 and type(limit) is int and 1 <= limit <= 128,
                "invalid_request", "Invalid recovery bounds")
        run_ids = list(self._query(ChatResearchRun).exclude(state__in=TERMINAL).order_by("created_at")
                       .values_list("pk", flat=True)[:limit])
        changes = []
        for run_id in run_ids:
            owner_id = self._query(ChatResearchRun).values_list("owner_id", flat=True).get(pk=run_id)
            with transaction.atomic(using=self.using):
                owner = self._query(ResearchOwner).select_for_update().get(pk=owner_id)
                run = self._query(ChatResearchRun).select_for_update().get(pk=run_id)
                if run.state in TERMINAL:
                    continue
                authority = self._authority(owner)
                reason, state = None, None
                if run.cancel_requested:
                    state, reason = "cancelled", "cancelled"
                elif utc(now) >= utc(run.deadline):
                    state, reason = "expired", "deadline_exceeded"
                elif not owner.allowed or (run.lease_epoch and (run.lease_authorization_epoch != owner.authorization_epoch
                        or run.lease_policy_epoch != owner.policy_epoch)):
                    state, reason = "failed", "authorization_changed"
                elif run.lease_until and utc(run.lease_until) <= utc(now):
                    if run.recovery_count >= max_recoveries:
                        state, reason = "failed", "worker_lost"
                    else:
                        self._query(ResearchStepAttempt).filter(run=run, state__in=["prepared", "in_flight"]).update(
                            state="abandoned", cost_outcome="unknown")
                        run.recovery_count += 1
                        run.state = "queued"
                        run.lease_until = None
                        run.lease_epoch += 1
                        self._query(ResearchOutbox).create(run=run, generation=run.recovery_count)
                        self._event(run, "recovery", state="queued", reason_code="worker_lost")
                        changes.append(str(run.pk))
                if state:
                    self.terminate(str(run.pk), authority, state=state, reason_code=reason, now=now)
                    self.settle(str(run.pk), authority)
                    changes.append(str(run.pk))
        return changes
