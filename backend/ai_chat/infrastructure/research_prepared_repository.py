"""Durable persistence boundary for native prepared research v2 jobs."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Q

from ..application.research.execution import validate_execution_lease
from ..application.research.prepared_job import (
    compile_prepared_job,
    load_prepared_context,
    monotonic_clock,
    require_prepared_context_current,
)
from ..application.research.prepared_pipeline import (
    canonical_prepared_evidence,
    prepared_coverage,
    render_prepared_artifact,
)
from ..domain.research_contracts import (
    ResearchCheckpoint as Checkpoint,
)
from ..domain.research_contracts import (
    ResearchContractError,
    ResearchRequest,
    ResearchRunState,
)
from ..domain.research_contracts import (
    ResearchUsage as Usage,
)
from ..domain.research_evidence import EVIDENCE_POLICY, VALIDATOR_VERSION, require
from ..domain.research_prepared_job import (
    JOB_REQUEST_SCHEMA_VERSION,
    TEST_DOUBLE_MODEL_VERSION,
    TEST_DOUBLE_PROVENANCE,
    ResearchClosedReceipt,
    ResearchPreparedArtifactManifest,
    ResearchPreparedJobRequest,
    ResearchPreparedPlan,
    canonical_closed_evidence_hash,
    canonical_prepared_job_request_hash,
    parse_research_plan,
)
from ..infrastructure.research_repository import TERMINAL, ResearchRepository, utc
from ..research_store.models import (
    ChatResearchRun,
    PublishedResearchArtifact,
    ResearchCheckpoint,
    ResearchOutbox,
    ResearchOwner,
    ResearchReservation,
    ResearchStepAttempt,
)


class ResearchPreparedRepository(ResearchRepository):
    """Version-specific repository for test-double prepared jobs.

    Base `ResearchRepository` remains v1. This subclass accepts only the exact
    native prepared-plan DTO and never turns a v2 request into a v1 alias.
    """

    def __init__(self, *, using="default", test_double_allowed=False):
        super().__init__(using=using)
        require(
            type(test_double_allowed) is bool,
            "invalid_request",
            "test_double_allowed must be boolean",
        )
        self.test_double_allowed = test_double_allowed

    @staticmethod
    def plan(run):
        plan = parse_research_plan(run.plan_payload)
        require(
            type(plan) is ResearchPreparedPlan,
            "unsupported_version",
            "Prepared repository only accepts research-plan/v2",
        )
        return plan

    def _require_test_double_mode(self):
        require(
            self.test_double_allowed,
            "provider_deferred",
            "Prepared provider execution remains deferred",
        )
        require(
            getattr(settings, "SETTINGS_MODULE", None)
            == "config.settings_research_test"
            and getattr(settings, "RESEARCH_ENABLED", True) is False
            and getattr(settings, "RESEARCH_FIXTURE_MODE", True) is False,
            "research_gated",
            "Prepared test doubles are restricted to the isolated research test profile",
        )

    def admit(self, *args, **kwargs):
        """The inherited admission path accepts only v1 client plans."""
        self._require_test_double_mode()
        require(
            False,
            "unsupported_version",
            "Use admit_prepared for the native research-job-request/v2 contract",
        )

    def publish(self, *args, **kwargs):
        require(
            False,
            "unsupported_version",
            "Use publish_prepared for the native research artifact/v2 contract",
        )

    def read_artifact(self, *args, **kwargs):
        require(
            False,
            "unsupported_version",
            "Use read_prepared_artifact for the native research artifact/v2 contract",
        )

    def resume_payload(self, *args, **kwargs):
        require(
            False,
            "source_authority_required",
            "Use resume_prepared_payload with the authoritative preparation source",
        )

    def recover(self, *args, **kwargs):
        require(
            False,
            "unsupported_version",
            "Prepared recovery requires its source-fenced execution dispatcher",
        )

    def recover_prepared(self, *, clock, max_recoveries=3, limit=32):
        """Housekeep native v2 leases without resetting or disclosing receipts.

        This test-profile recovery primitive performs no source or provider I/O.
        Every later execute/resume still revalidates the full source before an
        effect or output can be admitted.
        """
        self._require_test_double_mode()
        require(callable(clock), "invalid_request", "clock must be callable")
        require(
            type(max_recoveries) is int and 0 <= max_recoveries <= 10
            and type(limit) is int and 1 <= limit <= 128,
            "invalid_request",
            "Invalid prepared recovery bounds",
        )
        clock = monotonic_clock(clock)
        candidates = list(
            self._query(ChatResearchRun)
            .filter(request_payload__schema_version=JOB_REQUEST_SCHEMA_VERSION)
            .exclude(state__in=TERMINAL)
            .order_by("created_at")
            .values_list("pk", "owner_id")[:limit]
        )
        changes = []
        for run_id, owner_id in candidates:
            with transaction.atomic(using=self.using):
                owner = self._query(ResearchOwner).select_for_update().filter(
                    pk=owner_id
                ).first()
                if owner is None:
                    continue
                run = self._query(ChatResearchRun).select_for_update().filter(
                    pk=run_id, owner=owner
                ).first()
                if run is None or run.state in TERMINAL:
                    continue
                request, plan = self._validate_plan_run(run)
                require(
                    request.schema_version == JOB_REQUEST_SCHEMA_VERSION
                    and type(plan) is ResearchPreparedPlan,
                    "unsupported_version",
                    "Prepared recovery accepts only the native v2 request and plan",
                )
                active_attempts = list(
                    self._query(ResearchStepAttempt)
                    .select_for_update()
                    .filter(run=run, state__in=["prepared", "in_flight"])
                    .order_by("pk")
                )
                identity_active = self._identity_active(owner)
                now = clock()
                if run.cancel_requested:
                    state, reason = "cancelled", "cancelled"
                elif utc(now) >= utc(run.deadline):
                    state, reason = "expired", "deadline_exceeded"
                elif not (
                    owner.allowed
                    and identity_active
                    and (
                        not run.lease_epoch
                        or (
                            run.lease_authorization_epoch == owner.authorization_epoch
                            and run.lease_policy_epoch == owner.policy_epoch
                        )
                    )
                ):
                    state, reason = "failed", "authorization_changed"
                elif run.lease_until and utc(run.lease_until) <= utc(now):
                    if run.recovery_count >= max_recoveries:
                        state, reason = "failed", "worker_lost"
                    else:
                        for attempt in active_attempts:
                            attempt.state = "abandoned"
                            attempt.cost_outcome = "unknown"
                            attempt.save(
                                using=self.using,
                                update_fields=["state", "cost_outcome"],
                            )
                        run.recovery_count += 1
                        run.state = "queued"
                        run.lease_until = None
                        run.lease_epoch += 1
                        run.save(
                            using=self.using,
                            update_fields=[
                                "recovery_count",
                                "state",
                                "lease_until",
                                "lease_epoch",
                            ],
                        )
                        self._query(ResearchOutbox).create(
                            run=run, generation=run.recovery_count
                        )
                        self._event(
                            run,
                            "recovery",
                            state="queued",
                            reason_code="worker_lost",
                        )
                        changes.append(str(run.pk))
                        continue
                else:
                    continue

                for attempt in active_attempts:
                    attempt.state = "abandoned"
                    attempt.cost_outcome = "unknown"
                    attempt.save(
                        using=self.using,
                        update_fields=["state", "cost_outcome"],
                    )
                run.state = state
                run.error_code = reason
                run.attempt_set_closed = True
                run.save(
                    using=self.using,
                    update_fields=["state", "error_code", "attempt_set_closed"],
                )
                self._event(run, state, state=state, reason_code=reason)
                self.settle(str(run.pk), self._authority(owner))
                changes.append(str(run.pk))
        return changes

    def dispatch_outbox(self, *args, **kwargs):
        require(
            False,
            "unsupported_version",
            "Prepared outbox delivery requires its version-aware worker",
        )

    def history(self, authority, *, before=None, limit=20):
        require(
            type(limit) is int and 1 <= limit <= 50,
            "invalid_request",
            "Invalid history limit",
        )
        with transaction.atomic(using=self.using):
            owner = self._owner(authority)
            rows = self._query(ChatResearchRun).filter(owner=owner)
            if before is not None:
                boundary = self._run(before, authority)
                rows = rows.filter(
                    Q(created_at__lt=boundary.created_at)
                    | Q(created_at=boundary.created_at, id__lt=boundary.id)
                )
            page = list(rows.order_by("-created_at", "-id")[: limit + 1])
            items = []
            for row in page[:limit]:
                stored_plan = parse_research_plan(row.plan_payload)
                question = (
                    stored_plan.source_request.question
                    if type(stored_plan) is ResearchPreparedPlan
                    else ResearchRequest.from_dict(row.request_payload).question
                )
                items.append(
                    {
                        "job_id": str(row.id),
                        "question": question,
                        "created_at": row.created_at.isoformat(),
                        "state": row.state,
                        "answer_state": row.answer_state,
                        "error_code": row.error_code,
                    }
                )
            return {
                "schema_version": "research-job-history/v1",
                "items": items,
                "next_cursor": str(page[limit - 1].id)
                if len(page) > limit
                else None,
            }

    @staticmethod
    def _require_clock(clock):
        require(callable(clock), "invalid_request", "clock must be callable")

    @staticmethod
    def _request(run):
        request = ResearchPreparedJobRequest.from_dict(run.request_payload)
        require(
            request.idempotency_key == run.idempotency_key
            and canonical_prepared_job_request_hash(request) == run.request_hash,
            "prepared_identity_mismatch",
            "Stored prepared request identity differs from its run",
        )
        return request

    def _validate_plan_run(self, run):
        request = self._request(run)
        plan = self.plan(run)
        require(
            run.plan_version == plan.version
            and run.request_hash == plan.request_hash
            and plan.preparation_binding.preparation_id == request.preparation_id
            and plan.preparation_binding.preparation_content_hash
            == request.preparation_content_hash
            and plan.finalization_mode == request.finalization_mode
            and plan.execution_provenance == TEST_DOUBLE_PROVENANCE
            and plan.source_provenance == TEST_DOUBLE_PROVENANCE
            and utc(run.deadline) == utc(plan.budget.deadline),
            "prepared_identity_mismatch",
            "Stored prepared plan differs from its durable run identity",
        )
        return request, plan

    def settle_completed_prepared(self, run_id, authority):
        """Close economics for a completed native-v2 run without source access.

        Completed runs have no resumable execution effects. This identity-only
        path validates the same-owner native request/plan under owner→run locks,
        then performs only the base repository's idempotent economic settlement.
        It never reads source state or returns an artifact.
        """
        self._require_test_double_mode()
        with transaction.atomic(using=self.using):
            run = self._run_for_economics(run_id, authority)
            request, plan = self._validate_plan_run(run)
            require(
                request.schema_version == JOB_REQUEST_SCHEMA_VERSION
                and type(plan) is ResearchPreparedPlan,
                "unsupported_version",
                "Completed economic recovery accepts only native prepared jobs",
            )
            if run.state != "completed":
                return False
            result = super().settle(str(run.pk), authority)
            require(
                result.settlement_ready,
                "settlement_conflict",
                "Completed prepared run has unresolved economic receipts",
            )
            return True

    def _fresh_context_locked(
        self,
        run,
        authority,
        preparation_repository,
        source,
        *,
        clock,
        lease=None,
        operation="resume",
    ):
        request, plan = self._validate_plan_run(run)
        context = load_prepared_context(
            preparation_repository, request, authority, source, clock=clock
        )
        require(
            context.binding == plan.preparation_binding
            and context.snapshot.request == plan.source_request
            and context.snapshot.missing_obligations
            == plan.source_missing_obligations,
            "preparation_conflict",
            "Current source preparation differs from the durable prepared plan",
        )
        fresh_now = clock()
        require_prepared_context_current(context, now=fresh_now)
        if lease is not None:
            if operation == "stage_transition":
                require(
                    # The pre-transition guard sees running/validating; after
                    # validating→publishing, the same source/time fence runs
                    # against the committed target state. The base advance
                    # method still validates the actual transition edge.
                    run.state in {"running", "validating", "publishing"}
                    and lease.valid_until == run.lease_until,
                    "stale_lease",
                    "Prepared stage-transition lease changed",
                )
                validate_execution_lease(
                    lease,
                    replace(self.snapshot(run), state=ResearchRunState.RUNNING),
                    self.plan(run),
                    self._authority(run.owner),
                    now=fresh_now,
                    current_lease_epoch=run.lease_epoch,
                    operation="admit_evidence",
                )
            else:
                self._guard(run, lease, authority, now=fresh_now, operation=operation)
        else:
            # Re-read owner identity/epochs after the potentially blocking
            # source checks while its row remains locked by the caller.
            self._owner(authority)
        return request, plan, context

    def acquire(self, run_id, authority, *, now, ttl_seconds=30, clock=None):
        """Refuse the inherited lease path, which has no source adapter.

        Validate the native v2 identity first so a v1 run passed to this
        repository fails without changing its lease, state, or event history.
        The pipeline uses :meth:`acquire_prepared` for the source-fenced path.
        """
        self._require_test_double_mode()
        with transaction.atomic(using=self.using):
            run = self._run(run_id, authority)
            self._validate_plan_run(run)
            require(
                False,
                "prepared_context_required",
                "Use acquire_prepared with the authoritative preparation source",
            )

    def acquire_prepared(
        self,
        run_id,
        authority,
        preparation_repository,
        source,
        *,
        clock,
        ttl_seconds=120,
    ):
        """Acquire a lease only after and through fresh native-source checks."""
        self._require_test_double_mode()
        clock = monotonic_clock(clock)
        with transaction.atomic(using=self.using):
            run = self._run(run_id, authority)
            request, plan, context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
                operation="resume",
            )
            now = clock()
            require_prepared_context_current(context, now=now)
            lease = super().acquire(
                run_id,
                authority,
                now=now,
                ttl_seconds=ttl_seconds,
                clock=clock,
            )
            if lease is None:
                return None
            run.refresh_from_db(using=self.using)
            final_request, final_plan, final_context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
                lease=lease,
                operation="resume",
            )
            final_now = clock()
            require(
                final_request == request
                and final_plan == plan
                and final_context.binding == context.binding,
                "preparation_conflict",
                "Prepared source changed before lease acquisition committed",
            )
            require_prepared_context_current(final_context, now=final_now)
            self._guard(run, lease, authority, now=final_now, operation="resume")
            return lease

    def prepare_attempt(self, *args, **kwargs):
        self._require_test_double_mode()
        require(
            False,
            "prepared_context_required",
            "Use prepare_prepared_attempt with the authoritative preparation source",
        )

    def mark_dispatched(self, *args, **kwargs):
        self._require_test_double_mode()
        require(
            False,
            "prepared_context_required",
            "Use mark_prepared_dispatched with the authoritative preparation source",
        )

    def checkpoint(self, *args, **kwargs):
        self._require_test_double_mode()
        require(
            False,
            "prepared_context_required",
            "Use checkpoint_prepared with the authoritative preparation source",
        )

    def advance(self, *args, **kwargs):
        self._require_test_double_mode()
        require(
            False,
            "prepared_context_required",
            "Use advance_prepared with the authoritative preparation source",
        )

    @staticmethod
    def _same_preparation_context(left, right):
        return (
            left.binding == right.binding
            and left.snapshot == right.snapshot
            and left.bundle == right.bundle
        )

    def _get_attempt(self, run, step_id, attempt_id=None):
        rows = self._query(ResearchStepAttempt).filter(run=run, step_id=step_id)
        if attempt_id is not None:
            rows = rows.filter(pk=attempt_id)
        return rows.order_by("-ordinal").first()

    def _validate_receipt(
        self, run, plan, context, attempt, raw, *, load_receipt=None, persisted=True
    ):
        require(
            attempt is not None
            and attempt.run_id == run.pk
            and (
                (attempt.state == "resolved" and attempt.cost_outcome == "confirmed"
                 and attempt.actual_usage is not None and attempt.output_payload == raw)
                if persisted
                else attempt.state in {"in_flight", "resolved"}
            ),
            "receipt_conflict",
            "Closed receipt is not attached to a confirmed durable attempt",
        )
        receipt = ResearchClosedReceipt.from_dict(raw)
        step = next(
            (item for item in plan.steps if item.step_id == receipt.step_id), None
        )
        require(
            step is not None,
            "receipt_mismatch",
            "Closed receipt references an unknown prepared step",
        )
        allocation = Usage.from_dict(attempt.allocated_usage)
        require(
            allocation == step.allocation
            and all(
                amount <= step.allocation.to_dict()[key]
                for key, amount in receipt.usage.to_dict().items()
            )
            and all(
                getattr(receipt.usage, key) == getattr(step.allocation, key)
                for key in ("llm_calls", "tool_calls", "search_calls")
            ),
            "invalid_usage",
            "Closed receipt usage differs from its plan allocation",
        )
        require(
            receipt.run_id == str(run.pk)
            and receipt.attempt_id == str(attempt.pk)
            and receipt.step_id == attempt.step_id
            and receipt.request_hash == run.request_hash == plan.request_hash
            and receipt.plan_version == run.plan_version == plan.version
            and receipt.plan_content_hash == plan.plan_content_hash
            and receipt.preparation_binding == plan.preparation_binding
            and receipt.binding_hash == plan.preparation_binding.binding_hash
            and receipt.source_missing_obligations
            == plan.source_missing_obligations
            and receipt.execution_provenance == plan.execution_provenance
            and receipt.source_provenance == plan.source_provenance
            and receipt.provider_calls == 0
            and (
                not persisted
                or Usage.from_dict(attempt.actual_usage) == receipt.usage
            )
            and attempt.lease_epoch <= run.lease_epoch,
            "receipt_mismatch",
            "Closed receipt differs from its run, plan, provenance or attempt",
        )
        if receipt.step_id == "load-prepared":
            canonical_evidence = canonical_prepared_evidence(
                context.snapshot.evidence
            )
            require(
                receipt.findings == ()
                and receipt.evidence == canonical_evidence
                and receipt.source_missing_obligations
                == context.snapshot.missing_obligations
                and receipt.closed_evidence_hash
                == canonical_closed_evidence_hash(canonical_evidence),
                "closed_evidence_mismatch",
                "Load receipt differs from the current immutable preparation",
            )
            require(
                receipt.usage == Usage(tool_calls=1),
                "invalid_usage",
                "Prepared load receipt must account for one logical tool call",
            )
        else:
            require(
                receipt.step_id == "finalize"
                and receipt.evidence == ()
                and load_receipt is not None
                and receipt.closed_evidence_hash
                == load_receipt.closed_evidence_hash
                == canonical_closed_evidence_hash(load_receipt.evidence),
                "closed_evidence_mismatch",
                "Finalizer receipt does not reference the original load receipt",
            )
            prepared_coverage(plan, load_receipt.evidence, receipt.findings)
        return receipt

    def _validated_checkpoint_receipts(self, run, plan, context, checkpoint, *, now):
        if checkpoint is None:
            return (), {}
        payload = Checkpoint.from_dict(checkpoint.payload)
        self._validate_checkpoint_record(
            run,
            plan,
            payload,
            now=now,
            allow_completed=run.state == "completed",
        )
        completed = payload.completed_step_ids
        expected_order = tuple(
            step.step_id for step in plan.steps if step.step_id in set(completed)
        )
        require(
            completed == expected_order
            and len(checkpoint.output_payload) == len(completed),
            "checkpoint_mismatch",
            "Prepared checkpoint receipts must follow exact plan order",
        )
        parsed: dict[str, ResearchClosedReceipt] = {}
        load = None
        for step_id, raw in zip(completed, checkpoint.output_payload):
            require(type(raw) is dict, "invalid_receipt", "Checkpoint receipt must be an object")
            receipt_probe = ResearchClosedReceipt.from_dict(raw)
            attempt = self._get_attempt(run, step_id, receipt_probe.attempt_id)
            receipt = self._validate_receipt(
                run, plan, context, attempt, raw, load_receipt=load
            )
            require(receipt.step_id == step_id, "receipt_mismatch", "Receipt step order differs")
            parsed[step_id] = receipt
            if step_id == "load-prepared":
                load = receipt
        if "finalize" in parsed:
            require("load-prepared" in parsed, "checkpoint_dependencies", "Finalize lacks load receipt")
            # Re-run with the exact load receipt after the full ordered parse.
            raw = checkpoint.output_payload[completed.index("finalize")]
            attempt = self._get_attempt(run, "finalize", parsed["finalize"].attempt_id)
            parsed["finalize"] = self._validate_receipt(
                run, plan, context, attempt, raw, load_receipt=parsed["load-prepared"]
            )
        return completed, parsed

    def _validate_checkpoint_record(
        self, run, plan, payload, *, now, allow_completed=False
    ):
        snapshot = self.snapshot(run)
        current_usage = Usage.from_dict(run.usage)
        ledger_totals = {key: 0 for key in current_usage.to_dict()}
        for attempt in self._query(ResearchStepAttempt).filter(run=run):
            allocated = Usage.from_dict(attempt.allocated_usage)
            for key, amount in allocated.to_dict().items():
                ledger_totals[key] += amount
        require(
            Usage.from_dict(ledger_totals) == current_usage,
            "checkpoint_mismatch",
            "Prepared run usage differs from its durable attempt allocations",
        )
        require(
            payload.run_id == str(run.pk)
            and payload.request_hash == run.request_hash == plan.request_hash
            and payload.plan_version == run.plan_version == plan.version
            and all(
                amount <= current_usage.to_dict()[key]
                for key, amount in payload.usage.to_dict().items()
            )
            and payload.cancellation_epoch == run.cancellation_epoch
            and not run.cancel_requested,
            "checkpoint_mismatch",
            "Prepared checkpoint identity differs from its run",
        )
        if run.state in TERMINAL:
            require(
                allow_completed and run.state == "completed",
                "terminal_run",
                "Terminal run cannot resume a prepared checkpoint",
            )
        step_by_id = {step.step_id: step for step in plan.steps}
        completed = set(payload.completed_step_ids)
        require(
            completed <= set(step_by_id),
            "checkpoint_unknown_step",
            "Prepared checkpoint contains an unknown step",
        )
        for step_id in completed:
            require(
                set(step_by_id[step_id].depends_on) <= completed,
                "checkpoint_dependencies",
                "Prepared checkpoint is missing a dependency",
            )
        completed_totals = {key: 0 for key in current_usage.to_dict()}
        for step_id in completed:
            for key, amount in step_by_id[step_id].allocation.to_dict().items():
                completed_totals[key] += amount
        require(
            payload.usage == Usage.from_dict(completed_totals),
            "checkpoint_mismatch",
            "Prepared checkpoint usage differs from its completed step allocations",
        )
        usage = payload.usage
        budget = plan.budget
        require(
            usage.tool_calls <= budget.max_tool_calls
            and usage.search_calls <= budget.max_search_calls
            and usage.llm_calls <= budget.max_llm_calls
            and usage.input_tokens <= budget.max_input_tokens
            and usage.output_tokens <= budget.max_output_tokens,
            "budget_exceeded",
            "Prepared checkpoint usage exceeds its hard caps",
        )
        finalizer = next(step for step in plan.steps if step.kind == "finalize")
        if finalizer.step_id not in completed:
            require(
                usage.llm_calls
                <= budget.max_llm_calls - budget.finalization_llm_calls
                and usage.input_tokens
                <= budget.max_input_tokens - budget.finalization_input_tokens
                and usage.output_tokens
                <= budget.max_output_tokens - budget.finalization_output_tokens,
                "finalization_reserve",
                "Prepared checkpoint consumed the one-call finalization reserve",
            )
        if run.state != "completed":
            from ..application.research.checkpoints import validate_checkpoint

            validate_checkpoint(payload, snapshot, plan, now=now)

    def admit_prepared(
        self,
        job_request,
        authority,
        preparation_repository,
        source,
        *,
        allowance,
        pending_limit,
        clock,
    ):
        """Resolve native source binding and atomically reserve the prepared run."""
        self._require_test_double_mode()
        clock = monotonic_clock(clock)
        require(
            type(job_request) is ResearchPreparedJobRequest,
            "invalid_request",
            "job_request must be ResearchPreparedJobRequest",
        )
        require(
            type(pending_limit) is int and pending_limit > 0,
            "invalid_request",
            "pending_limit must be positive",
        )
        request_hash = canonical_prepared_job_request_hash(job_request)
        from ..domain.research_execution import ResearchReservation as Reservation

        Reservation("validation", "validation", allowance)
        with transaction.atomic(using=self.using):
            owner = self._owner(authority)
            existing = self._query(ChatResearchRun).filter(
                owner=owner,
                branch="research",
                idempotency_key=job_request.idempotency_key,
            ).first()
            if existing is not None:
                require(
                    existing.request_hash == request_hash,
                    "request_conflict",
                    "Prepared idempotency key was reused for another job",
                )
                request, plan, context = self._fresh_context_locked(
                    existing,
                    authority,
                    preparation_repository,
                    source,
                    clock=clock,
                )
                require(
                    request.idempotency_key == job_request.idempotency_key
                    and canonical_prepared_job_request_hash(request)
                    == request_hash
                    and context.binding == plan.preparation_binding,
                    "request_conflict",
                    "Prepared idempotency binding changed",
                )
                require_prepared_context_current(context, now=clock())
                return self.snapshot(existing), True

            context = load_prepared_context(
                preparation_repository,
                job_request,
                authority,
                source,
                clock=clock,
            )
            compile_now = clock()
            require_prepared_context_current(context, now=compile_now)
            plan = compile_prepared_job(
                job_request,
                context,
                now=compile_now,
                execution_provenance=TEST_DOUBLE_PROVENANCE,
                source_provenance=TEST_DOUBLE_PROVENANCE,
            )
            require(
                allowance >= Decimal(
                    plan.budget.max_tool_calls
                    + plan.budget.max_search_calls
                    + plan.budget.max_llm_calls
                ),
                "reservation_exceeded",
                "Prepared admission must reserve every bounded call",
            )
            require(
                compile_now < plan.budget.deadline,
                "deadline_exceeded",
                "Prepared job deadline elapsed during admission",
            )
            self._owner(authority)
            pending = (
                self._query(ChatResearchRun)
                .filter(owner=owner)
                .exclude(state__in=TERMINAL)
                .count()
            )
            require(pending < pending_limit, "pending_quota", "Research pending quota reached")
            commit_context = load_prepared_context(
                preparation_repository,
                job_request,
                authority,
                source,
                clock=clock,
            )
            require(
                self._same_preparation_context(context, commit_context),
                "preparation_conflict",
                "Prepared source changed before durable reservation",
            )
            commit_now = clock()
            require_prepared_context_current(commit_context, now=commit_now)
            require(
                commit_now < plan.budget.deadline,
                "deadline_exceeded",
                "Prepared job deadline elapsed before durable reservation",
            )
            self._owner(authority)
            run = self._query(ChatResearchRun).create(
                owner=owner,
                idempotency_key=job_request.idempotency_key,
                request_hash=request_hash,
                request_payload=job_request.to_dict(),
                plan_payload=plan.to_dict(),
                plan_version=plan.version,
                deadline=plan.budget.deadline,
                usage=Usage().to_dict(),
            )
            self._query(ResearchReservation).create(run=run, amount=allowance)
            self._query(ResearchOutbox).create(run=run)
            for event in ("accepted", "budget_reserved", "queued"):
                self._event(run, event, state=event)
            # The source read may block after durable rows are staged. A final
            # guard inside this transaction makes expiry/revocation roll back
            # the run, reservation, outbox and events together.
            final_context = load_prepared_context(
                preparation_repository,
                job_request,
                authority,
                source,
                clock=clock,
            )
            require(
                self._same_preparation_context(commit_context, final_context),
                "preparation_conflict",
                "Prepared source changed at reservation commit",
            )
            final_now = clock()
            require_prepared_context_current(final_context, now=final_now)
            require(
                final_now < plan.budget.deadline,
                "deadline_exceeded",
                "Prepared job deadline elapsed at reservation commit",
            )
            self._owner(authority)
            return self.snapshot(run), False

    def prepare_prepared_context(
        self,
        lease,
        authority,
        preparation_repository,
        source,
        *,
        clock,
    ):
        self._require_test_double_mode()
        clock = monotonic_clock(clock)
        with transaction.atomic(using=self.using):
            run = self._run(lease.run_id, authority)
            _request, _plan, context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
                lease=lease,
                operation="paid_io",
            )
            return context

    def ensure_prepared_current(
        self,
        lease,
        authority,
        preparation_repository,
        source,
        *,
        clock,
    ):
        self.prepare_prepared_context(
            lease,
            authority,
            preparation_repository,
            source,
            clock=clock,
        )

    def prepare_prepared_attempt(
        self,
        lease,
        authority,
        step_id,
        preparation_repository,
        source,
        *,
        clock,
        allowance,
        allocated_usage,
    ):
        self._require_test_double_mode()
        clock = monotonic_clock(clock)
        with transaction.atomic(using=self.using):
            run = self._run(lease.run_id, authority)
            _request, plan, _context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
                lease=lease,
                operation="paid_io",
            )
            require(
                any(step.step_id == step_id for step in plan.steps),
                "invalid_step",
                "Unknown prepared step",
            )
            prior = self._query(ResearchStepAttempt).filter(run=run, step_id=step_id)
            previous_unknown = (
                prior.filter(cost_outcome__in=["unknown", "in_flight"])
                .exclude(state="resolved")
                .exists()
                or prior.filter(
                    cost_outcome="confirmed",
                    state="resolved",
                    output_payload__isnull=True,
                ).exists()
            )
            require(
                not previous_unknown,
                "unknown_usage",
                "A prior prepared effect is unresolved and cannot be retried",
            )
            # Stage the attempt, then repeat the blocking source read before
            # the enclosing transaction can commit. If any root right or
            # expiry changed while the base budget queries ran, the staged
            # reservation rolls back with this transaction.
            attempt_id = super().prepare_attempt(
                lease,
                authority,
                step_id,
                allowance=allowance,
                allocated_usage=allocated_usage,
                now=clock(),
            )
            final_request, final_plan, final_context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
                lease=lease,
                operation="paid_io",
            )
            require(
                final_request == _request
                and final_plan == plan
                and final_context.binding == _context.binding,
                "preparation_conflict",
                "Prepared source changed before attempt commit",
            )
            final_now = clock()
            require_prepared_context_current(final_context, now=final_now)
            self._guard(run, lease, authority, now=final_now, operation="paid_io")
            return attempt_id

    def mark_prepared_dispatched(
        self,
        lease,
        authority,
        attempt_id,
        preparation_repository,
        source,
        *,
        clock,
    ):
        self._require_test_double_mode()
        clock = monotonic_clock(clock)
        with transaction.atomic(using=self.using):
            run = self._run(lease.run_id, authority)
            _request, _plan, context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
                lease=lease,
                operation="paid_io",
            )
            super().mark_dispatched(lease, authority, attempt_id, now=clock())
            _final_request, _final_plan, final_context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
                lease=lease,
                operation="paid_io",
            )
            require(
                final_context.binding == context.binding,
                "preparation_conflict",
                "Prepared source changed before dispatch commit",
            )
            return final_context

    def resolve_attempt(self, *args, clock=None, **kwargs):
        """Allow private economic reconciliation, never raw output writes."""
        self._require_test_double_mode()
        require(
            kwargs.get("output") is None and kwargs.get("output_fence") is None,
            "prepared_context_required",
            "Prepared output requires resolve_prepared_attempt source fencing",
        )
        return super().resolve_attempt(*args, clock=clock, **kwargs)

    def resolve_prepared_attempt(
        self,
        lease,
        authority,
        attempt_id,
        receipt,
        preparation_repository,
        source,
        *,
        actual_usage,
        clock,
    ):
        """Commit known usage only after a source fence under owner/run/attempt locks."""
        self._require_test_double_mode()
        clock = monotonic_clock(clock)
        require(
            type(actual_usage) is Usage,
            "invalid_usage",
            "Prepared attempt usage must be an exact bounded usage value",
        )
        require(
            receipt is None or type(receipt) is ResearchClosedReceipt,
            "invalid_receipt",
            "Prepared receipt must be a strict closed receipt",
        )
        raw = receipt.to_dict() if receipt is not None else None
        clock_error = None
        try:
            initial_now = clock()
            economic_clock = clock
        except ResearchContractError as exc:
            if exc.code != "clock_rollback" or clock.last_valid is None:
                raise
            # A bounded model usage result is already trusted. Preserve its
            # economic record at the last valid instant, suppressing output;
            # report the broken clock only after that receipt commits.
            clock_error = exc
            initial_now = clock.last_valid
            economic_clock = lambda: initial_now
            raw = None

        def output_fence(run, attempt):
            request, plan, context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
                lease=lease,
                operation="admit_evidence",
            )
            require(
                request == self._request(run)
                and plan == self.plan(run),
                "prepared_identity_mismatch",
                "Prepared run changed during source fencing",
            )
            load_receipt = None
            if receipt.step_id == "finalize":
                load_attempt = self._get_attempt(run, "load-prepared")
                require(
                    load_attempt is not None
                    and load_attempt.output_payload is not None,
                    "checkpoint_dependencies",
                    "Finalizer receipt lacks its durable load receipt",
                )
                load_receipt = self._validate_receipt(
                    run,
                    plan,
                    context,
                    load_attempt,
                    load_attempt.output_payload,
                )
            validated = self._validate_receipt(
                run,
                plan,
                context,
                attempt,
                raw,
                load_receipt=load_receipt,
                persisted=False,
            )
            require(
                validated.usage == actual_usage,
                "invalid_usage",
                "Prepared receipt usage differs from its economic receipt",
            )
            final_now = clock()
            require_prepared_context_current(context, now=final_now)
            self._guard(
                run,
                lease,
                authority,
                now=final_now,
                operation="admit_evidence",
            )
            return final_now

        result = super().resolve_attempt(
            lease.run_id,
            authority,
            attempt_id,
            outcome="confirmed",
            actual_cost=Decimal(0),
            actual_usage=actual_usage,
            output=raw,
            now=initial_now,
            clock=economic_clock,
            clock_rollback_fallback=(
                (lambda: clock.last_valid or initial_now)
                if clock_error is None
                else None
            ),
            output_fence=(
                output_fence
                if receipt is not None and clock_error is None
                else None
            ),
        )
        if clock_error is not None:
            raise clock_error
        return result

    def checkpoint_prepared(
        self,
        lease,
        authority,
        completed_step_ids,
        preparation_repository,
        source,
        *,
        clock,
    ):
        self._require_test_double_mode()
        clock = monotonic_clock(clock)
        with transaction.atomic(using=self.using):
            run = self._run(lease.run_id, authority)
            _request, plan, context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
                lease=lease,
                operation="admit_evidence",
            )
            ordered = tuple(
                step.step_id
                for step in plan.steps
                if step.step_id in set(completed_step_ids)
            )
            require(
                tuple(completed_step_ids) == ordered,
                "checkpoint_mismatch",
                "Prepared checkpoint steps must follow the native plan order",
            )
            payload = super().checkpoint(
                lease, authority, ordered, now=clock()
            )
            latest = self._query(ResearchCheckpoint).filter(run=run).order_by("-sequence").first()
            self._validated_checkpoint_receipts(
                run, plan, context, latest, now=clock()
            )
            final_request, final_plan, final_context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
                lease=lease,
                operation="admit_evidence",
            )
            require(
                final_request == _request and final_plan == plan,
                "prepared_identity_mismatch",
                "Prepared plan changed before checkpoint commit",
            )
            final_now = clock()
            require_prepared_context_current(final_context, now=final_now)
            self._validated_checkpoint_receipts(
                run, plan, final_context, latest, now=final_now
            )
            self._guard(run, lease, authority, now=final_now, operation="admit_evidence")
            return payload

    def resume_prepared_payload(
        self,
        lease,
        authority,
        preparation_repository,
        source,
        *,
        clock,
    ):
        self._require_test_double_mode()
        clock = monotonic_clock(clock)
        with transaction.atomic(using=self.using):
            run = self._run(lease.run_id, authority)
            _request, plan, context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
                lease=lease,
                operation="resume",
            )
            latest = self._query(ResearchCheckpoint).filter(run=run).order_by("-sequence").first()
            completed, parsed = self._validated_checkpoint_receipts(
                run, plan, context, latest, now=clock()
            )
            if latest is not None:
                payload = Checkpoint.from_dict(latest.payload)
                self._validate_checkpoint_record(run, plan, payload, now=clock())

            # Promote only already-confirmed, strictly linked receipts. A
            # dispatched unknown finalizer remains held and will not be retried.
            completed_list = list(completed)
            changed = False
            for step in plan.steps:
                if step.step_id in completed_list or not set(step.depends_on) <= set(completed_list):
                    continue
                attempt = self._get_attempt(run, step.step_id)
                if (
                    attempt is not None
                    and attempt.state == "resolved"
                    and attempt.cost_outcome == "confirmed"
                    and attempt.output_payload is not None
                ):
                    load = parsed.get("load-prepared")
                    receipt = self._validate_receipt(
                        run,
                        plan,
                        context,
                        attempt,
                        attempt.output_payload,
                        load_receipt=load,
                    )
                    require(
                        receipt.step_id == step.step_id,
                        "receipt_mismatch",
                        "Recovered receipt belongs to another prepared step",
                    )
                    if step.step_id == "load-prepared":
                        parsed["load-prepared"] = receipt
                    else:
                        parsed["finalize"] = receipt
                    completed_list.append(step.step_id)
                    changed = True
            if changed:
                ordered = tuple(
                    step.step_id
                    for step in plan.steps
                    if step.step_id in set(completed_list)
                )
                self.checkpoint_prepared(
                    lease,
                    authority,
                    ordered,
                    preparation_repository,
                    source,
                    clock=clock,
                )
                latest = self._query(ResearchCheckpoint).filter(run=run).order_by("-sequence").first()
                completed, parsed = self._validated_checkpoint_receipts(
                    run, plan, context, latest, now=clock()
                )
            final_request, final_plan, final_context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
                lease=lease,
                operation="resume",
            )
            require(
                final_request == _request and final_plan == plan,
                "prepared_identity_mismatch",
                "Prepared plan changed during resume",
            )
            final_now = clock()
            require_prepared_context_current(final_context, now=final_now)
            completed, _parsed = self._validated_checkpoint_receipts(
                run, plan, final_context, latest, now=final_now
            )
            self._guard(run, lease, authority, now=final_now, operation="resume")
            return {
                "request": run.request_payload,
                "plan": run.plan_payload,
                "checkpoint": latest.payload if latest else None,
                "receipts": latest.output_payload if latest else [],
            }

    def advance_prepared(
        self,
        lease,
        authority,
        target,
        preparation_repository,
        source,
        *,
        clock,
    ):
        self._require_test_double_mode()
        clock = monotonic_clock(clock)
        with transaction.atomic(using=self.using):
            run = self._run(lease.run_id, authority)
            request, plan, context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
                lease=lease,
                operation="stage_transition",
            )
            result = super().advance(lease, authority, target, now=clock())
            run.refresh_from_db(using=self.using)
            require(
                run.state == target,
                "invalid_transition",
                "Prepared stage transition did not commit its target state",
            )
            final_request, final_plan, final_context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
                lease=lease,
                operation="stage_transition",
            )
            require(
                final_request == request
                and final_plan == plan
                and final_context.binding == context.binding,
                "preparation_conflict",
                "Prepared source changed before stage transition commit",
            )
            return result

    def _artifact_receipts(self, run, plan, context, *, now):
        latest = self._query(ResearchCheckpoint).filter(run=run).order_by("-sequence").first()
        completed, receipts = self._validated_checkpoint_receipts(
            run, plan, context, latest, now=now
        )
        require(
            completed == tuple(step.step_id for step in plan.steps)
            and set(receipts) == {step.step_id for step in plan.steps},
            "checkpoint_dependencies",
            "Prepared publication requires every durable step receipt",
        )
        return receipts

    def _validate_prepared_artifact(
        self, run, plan, context, artifact, receipts, *, now, for_read=False
    ):
        require(
            type(artifact) is ResearchPreparedArtifactManifest,
            "invalid_artifact",
            "artifact must be ResearchPreparedArtifactManifest",
        )
        load_receipt = receipts["load-prepared"]
        finalize_receipt = receipts["finalize"]
        missing = prepared_coverage(plan, load_receipt.evidence, finalize_receipt.findings)
        expected_state = "full" if not missing else "partial" if finalize_receipt.findings else "insufficient"
        immutable_expiries = [context.snapshot.expires_at]
        immutable_expiries.extend(
            item.grant.valid_until for item in load_receipt.evidence
        )
        immutable_expiry = min(immutable_expiries)
        publication_expiry = min(context.valid_until, immutable_expiry)
        expires_within_publication_rights = (
            utc(artifact.expires_at) <= utc(immutable_expiry)
            and (
                for_read
                or utc(artifact.expires_at) == utc(publication_expiry)
            )
        )
        require(
            artifact.run_id == str(run.pk)
            and artifact.request_hash == run.request_hash == plan.request_hash
            and artifact.plan_version == run.plan_version == plan.version
            and artifact.plan_content_hash == plan.plan_content_hash
            and artifact.as_of == plan.source_request.as_of
            and artifact.answer_state == expected_state
            and artifact.findings == finalize_receipt.findings
            and artifact.evidence == load_receipt.evidence
            and artifact.missing_obligations == missing
            and artifact.source_missing_obligations == plan.source_missing_obligations
            and artifact.preparation_binding == plan.preparation_binding
            and artifact.binding_hash == plan.preparation_binding.binding_hash
            and artifact.closed_evidence_hash == load_receipt.closed_evidence_hash
            and artifact.finalization_mode == plan.finalization_mode
            and artifact.execution_provenance == plan.execution_provenance
            and artifact.source_provenance == plan.source_provenance
            and artifact.execution_provenance == TEST_DOUBLE_PROVENANCE
            and artifact.provider_calls == 0
            and artifact.fixture is True
            and artifact.model_version == TEST_DOUBLE_MODEL_VERSION
            and artifact.policy_version == EVIDENCE_POLICY
            and artifact.validator_version == VALIDATOR_VERSION
            and artifact.prepared_expires_at == context.snapshot.expires_at
            and expires_within_publication_rights
            and utc(now) < utc(artifact.expires_at),
            "artifact_mismatch",
            "Prepared artifact differs from its exact durable source/model receipts",
        )
        require_prepared_context_current(context, now=now)
        if for_read:
            require(
                utc(now) < utc(context.valid_until),
                "source_expired",
                "Current source rights expired before artifact read",
            )
        return artifact

    def publish_prepared(
        self,
        lease,
        authority,
        artifact,
        preparation_repository,
        source,
        *,
        clock,
    ):
        self._require_test_double_mode()
        clock = monotonic_clock(clock)
        with transaction.atomic(using=self.using):
            run = self._run(lease.run_id, authority)
            _request, plan, context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
                lease=lease if run.state != "completed" else None,
                operation="publish",
            )
            now = clock()
            receipts = self._artifact_receipts(run, plan, context, now=now)
            existing = self._query(PublishedResearchArtifact).select_for_update().filter(run=run).first()
            # A replay must validate the immutable artifact against current
            # read rights, not require a newly computed publication expiry.
            # Current grants can be renewed without changing their source
            # epoch, while the already published artifact keeps its original
            # (possibly shorter) expiry.
            self._validate_prepared_artifact(
                run,
                plan,
                context,
                artifact,
                receipts,
                now=now,
                for_read=existing is not None,
            )
            rendered = render_prepared_artifact(artifact)
            now = clock()
            require_prepared_context_current(context, now=now)
            if existing is not None:
                stored = self._validate_stored_artifact(existing, artifact)
                require(
                    existing.content_hash == artifact.content_hash,
                    "artifact_conflict",
                    "Published prepared artifact is immutable",
                )
                require(
                    run.state == "completed"
                    and not existing.revoked
                    and utc(now) < utc(stored.expires_at),
                    "not_found",
                    "Prepared research artifact is unavailable",
                )
                self.settle(str(run.pk), authority)
                final_request, final_plan, final_context = self._fresh_context_locked(
                    run,
                    authority,
                    preparation_repository,
                    source,
                    clock=clock,
                )
                final_now = clock()
                require(
                    final_request == _request
                    and final_plan == plan
                    and stored.expires_at == artifact.expires_at
                    and utc(final_now) < utc(stored.expires_at)
                    and utc(final_now) < utc(final_context.valid_until),
                    "source_expired",
                    "Prepared rights expired before publication replay completed",
                )
                require_prepared_context_current(final_context, now=final_now)
                return str(existing.pk)
            self._guard(run, lease, authority, now=now, operation="publish")
            require(
                run.state == "publishing",
                "invalid_transition",
                "Prepared artifact can publish only from publishing state",
            )
            row = self._query(PublishedResearchArtifact).create(
                run=run,
                content_hash=artifact.content_hash,
                manifest=artifact.to_dict(),
                rendered_text=rendered,
                fixture=artifact.fixture,
                expires_at=artifact.expires_at,
            )
            run.state = "completed"
            run.answer_state = artifact.answer_state
            run.attempt_set_closed = True
            self._event(
                run,
                "completed",
                state="completed",
                answer_state=artifact.answer_state,
                missing_obligations=list(artifact.missing_obligations),
            )
            # Artifact, completed state and economic settlement form one
            # commit boundary, so a crash cannot leave a published run held
            # without its idempotent reservation settlement.
            self.settle(str(run.pk), authority)
            final_request, final_plan, final_context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
                operation="publish",
            )
            require(
                final_request == _request and final_plan == plan,
                "prepared_identity_mismatch",
                "Prepared identity changed before publication commit",
            )
            final_now = clock()
            require_prepared_context_current(final_context, now=final_now)
            require(
                utc(artifact.expires_at) <= utc(final_context.valid_until)
                and utc(final_now) < utc(artifact.expires_at),
                "source_expired",
                "Prepared rights changed before artifact commit",
            )
            return str(row.pk)

    @staticmethod
    def _validate_stored_artifact(row, expected=None):
        artifact = ResearchPreparedArtifactManifest.from_dict(row.manifest)
        require(
            artifact.content_hash == row.content_hash
            and artifact.fixture == row.fixture
            and utc(artifact.expires_at) == utc(row.expires_at)
            and row.rendered_text == render_prepared_artifact(artifact),
            "artifact_mismatch",
            "Stored prepared artifact row differs from its immutable manifest",
        )
        if expected is not None:
            require(
                artifact.content_hash == expected.content_hash,
                "artifact_conflict",
                "Published prepared artifact differs from the retry",
            )
        return artifact

    def read_prepared_artifact(
        self,
        run_id,
        authority,
        preparation_repository,
        source,
        *,
        clock,
    ):
        self._require_test_double_mode()
        clock = monotonic_clock(clock)
        with transaction.atomic(using=self.using):
            run = self._run(run_id, authority)
            _request, plan, context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
            )
            row = self._query(PublishedResearchArtifact).filter(run=run).first()
            require(
                run.state == "completed"
                and row is not None
                and not row.revoked
                and utc(clock()) < utc(row.expires_at),
                "not_found",
                "Prepared research artifact is unavailable",
            )
            artifact = self._validate_stored_artifact(row)
            receipts = self._artifact_receipts(run, plan, context, now=clock())
            self._validate_prepared_artifact(
                run, plan, context, artifact, receipts, now=clock(), for_read=True
            )
            _final_request, final_plan, final_context = self._fresh_context_locked(
                run,
                authority,
                preparation_repository,
                source,
                clock=clock,
            )
            require(
                final_plan == plan,
                "prepared_identity_mismatch",
                "Prepared plan changed before artifact read",
            )
            final_now = clock()
            require_prepared_context_current(final_context, now=final_now)
            require(
                utc(final_now) < utc(row.expires_at)
                and utc(final_now) < utc(final_context.valid_until),
                "not_found",
                "Prepared research artifact expired before read completed",
            )
            self._validate_prepared_artifact(
                run, plan, final_context, artifact, receipts, now=final_now, for_read=True
            )
            self._owner(authority)
            return artifact


__all__ = ["ResearchPreparedRepository"]
