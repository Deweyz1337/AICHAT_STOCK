"""Storage/fault acceptance. PostgreSQL-only concurrency lives in its own tests."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from unittest import SkipTest
from django.apps import apps

if not apps.is_installed("ai_chat.research_store"):
    raise SkipTest("R4 storage tests require config.settings_research_test")

from django.test import TestCase
from django.db import IntegrityError, transaction

from ai_chat.application.research.pipeline import FixtureResearchSynthesizer, ResearchPipeline
from ai_chat.domain.research_contracts import ResearchContractError, ResearchUsage, canonical_request_hash
from ai_chat.domain.research_execution import ResearchAuthority
from ai_chat.infrastructure.research_fixture import FixtureResearchEvidencePort, FixtureResearchSourceAuthority
from ai_chat.infrastructure.research_repository import ResearchRepository
from ai_chat.research_store.models import (
    ChatResearchRun, PublishedResearchArtifact, ResearchCheckpoint, ResearchEvent, ResearchOutbox,
    ResearchReservation, ResearchSettlement, ResearchStepAttempt, ResearchUsage as ResearchUsageRecord,
)
from ai_chat.tests_research_contracts import make_request
from ai_chat.tests_research_evidence import evidence_fixture
from ai_chat.tests_research_lifecycle import NOW, make_plan


class ResearchRepositoryTests(TestCase):
    def setUp(self):
        self.repository = ResearchRepository()
        self.authority, self.requirement, self.candidate, self.grant = evidence_fixture()
        self.repository.provision_owner(self.authority)
        self.request = make_request()
        self.plan = make_plan(request_hash=canonical_request_hash(self.request))
        self.source = FixtureResearchSourceAuthority((self.grant,))
        self.pipeline = ResearchPipeline(self.repository, FixtureResearchEvidencePort((self.candidate,)),
                                         self.source, FixtureResearchSynthesizer(), fixture_allowed=True)

    def admit(self, request=None, plan=None, quota=2):
        return self.repository.admit(request or self.request, plan or self.plan, self.authority,
                                     allowance=Decimal("10"), pending_limit=quota, now=NOW)

    def test_atomic_admission_reserve_and_outbox_rollback(self):
        with patch.object(self.repository, "_event", side_effect=RuntimeError("injected crash")):
            with self.assertRaises(RuntimeError):
                self.admit()
        for model in (ChatResearchRun, ResearchReservation, ResearchOutbox, ResearchEvent):
            self.assertEqual(model.objects.count(), 0)
        self.admit()
        self.assertEqual(ResearchOutbox.objects.count(), 1)

    def test_duplicate_reuses_run_and_changed_hash_conflicts_before_quota(self):
        first, _ = self.admit(quota=1)
        duplicate, reused = self.admit(quota=1)
        self.assertTrue(reused)
        self.assertEqual(first, duplicate)
        request = replace(self.request, question="Different request")
        with self.assertRaises(ResearchContractError) as caught:
            self.admit(request=request, plan=make_plan(request_hash=canonical_request_hash(request)), quota=1)
        self.assertEqual(caught.exception.code, "request_conflict")
        self.assertEqual(ResearchReservation.objects.count(), 1)

    def test_owner_isolation_and_pending_limit(self):
        run, _ = self.admit(quota=1)
        other = ResearchAuthority("tenant-b", "principal-b", 1, 2, True)
        self.repository.provision_owner(other)
        with self.assertRaises(ResearchContractError) as caught:
            self.repository.status(run.run_id, other)
        self.assertEqual(caught.exception.code, "not_found")
        with self.assertRaises(ResearchContractError):
            self.admit(request=replace(self.request, idempotency_key="other"), quota=1)

    def test_duplicate_worker_acquisition_and_expired_lease_cannot_renew(self):
        run, _ = self.admit()
        lease = self.repository.acquire(run.run_id, self.authority, now=NOW)
        self.assertIsNone(self.repository.acquire(run.run_id, self.authority, now=NOW))
        with self.assertRaises(ResearchContractError):
            self.repository.renew(lease, self.authority, now=NOW + timedelta(seconds=30))
        replaced = self.repository.acquire(run.run_id, self.authority, now=NOW + timedelta(seconds=31))
        self.assertGreater(replaced.lease_epoch, lease.lease_epoch)
        with self.assertRaises(ResearchContractError):
            self.repository.prepare_attempt(lease, self.authority, "retrieve", allowance=Decimal("1"),
                allocated_usage=ResearchUsage(tool_calls=1), now=NOW + timedelta(seconds=31))

    def test_cancellation_is_idempotent_and_blocks_old_worker(self):
        run, _ = self.admit()
        lease = self.repository.acquire(run.run_id, self.authority, now=NOW)
        first = self.repository.cancel(run.run_id, self.authority)
        self.assertEqual(first, self.repository.cancel(run.run_id, self.authority))
        with self.assertRaises(ResearchContractError):
            self.repository.prepare_attempt(lease, self.authority, "retrieve", allowance=Decimal("1"),
                allocated_usage=ResearchUsage(tool_calls=1), now=NOW)
        self.repository.recover(now=NOW)
        self.assertEqual(ChatResearchRun.objects.get(pk=run.run_id).state, "cancelled")
        self.assertEqual(ResearchSettlement.objects.get().refunded_amount, Decimal("10"))

    def prepare(self, *, dispatched=True):
        run, _ = self.admit()
        lease = self.repository.acquire(run.run_id, self.authority, now=NOW)
        attempt_id = self.repository.prepare_attempt(lease, self.authority, "retrieve", allowance=Decimal("1"),
                                                     allocated_usage=ResearchUsage(tool_calls=1), now=NOW)
        if dispatched:
            self.repository.mark_dispatched(lease, self.authority, attempt_id, now=NOW)
        return run, lease, attempt_id

    def test_unknown_cost_survives_cancel_and_late_receipt_allows_one_settlement(self):
        run, lease, attempt_id = self.prepare()
        self.repository.cancel(run.run_id, self.authority)
        self.repository.recover(now=NOW)
        result = self.repository.settle(run.run_id, self.authority)
        self.assertEqual(result.pending_hold, Decimal("1"))
        self.assertIsNone(result.refundable_amount)
        self.assertFalse(ResearchSettlement.objects.exists())
        self.repository.resolve_attempt(run.run_id, self.authority, attempt_id, outcome="confirmed",
            actual_cost=Decimal("0.25"), actual_usage=ResearchUsage(tool_calls=1), output={"evidence": []}, now=NOW)
        result = self.repository.settle(run.run_id, self.authority)
        self.assertEqual(result.confirmed_charge, Decimal("0.25"))
        self.assertEqual(result.refundable_amount, Decimal("9.75"))
        self.repository.settle(run.run_id, self.authority)
        self.assertEqual(ResearchSettlement.objects.count(), 1)
        with self.assertRaises(ResearchContractError):
            self.repository.checkpoint(lease, self.authority, ("retrieve",), now=NOW)

    def test_intent_alone_never_certifies_non_dispatch_or_zero_cost(self):
        run, _, attempt_id = self.prepare(dispatched=False)
        with self.assertRaises(ResearchContractError):
            self.repository.resolve_attempt(run.run_id, self.authority, attempt_id, outcome="not_sent",
                actual_cost=Decimal("0"), actual_usage=ResearchUsage(), output=None, now=NOW)
        self.assertIsNone(ResearchStepAttempt.objects.get().actual_cost)

    def test_missing_dependencies_receipts_and_over_budget_cannot_checkpoint(self):
        run, lease, _ = self.prepare()
        with self.assertRaises(ResearchContractError):
            self.repository.checkpoint(lease, self.authority, ("retrieve",), now=NOW)
        with self.assertRaises(ResearchContractError):
            self.repository.prepare_attempt(lease, self.authority, "finalize", allowance=Decimal("1"),
                                            allocated_usage=self.plan.steps[1].allocation, now=NOW)
        with self.assertRaises(ResearchContractError):
            self.repository.prepare_attempt(lease, self.authority, "retrieve", allowance=Decimal("1"),
                                            allocated_usage=ResearchUsage(tool_calls=3), now=NOW)

    def test_end_to_end_fixture_has_one_artifact_settlement_and_no_draft_events(self):
        run, _ = self.admit()
        artifact_id = self.pipeline.execute(run.run_id, self.authority, (self.requirement,), clock=lambda: NOW)
        artifact = self.repository.read_artifact(run.run_id, self.authority, self.source, now=NOW, fixture_allowed=True)
        self.assertEqual(artifact.answer_state, "full")
        self.assertEqual(PublishedResearchArtifact.objects.count(), 1)
        self.assertEqual(ResearchSettlement.objects.count(), 1)
        self.assertEqual(ResearchCheckpoint.objects.count(), 2)
        self.assertIsNone(self.pipeline.execute(run.run_id, self.authority, (self.requirement,), clock=lambda: NOW))
        for event in self.repository.status(run.run_id, self.authority)["events"]:
            self.assertFalse(set(event["payload"]) & {"text", "evidence", "findings", "draft", "prompt"})

    def test_insufficient_fixture_preserves_missing_roots(self):
        run, _ = self.admit()
        pipeline = ResearchPipeline(self.repository, FixtureResearchEvidencePort(()), self.source,
                                    FixtureResearchSynthesizer(), fixture_allowed=True)
        pipeline.execute(run.run_id, self.authority, (self.requirement,), clock=lambda: NOW)
        artifact = self.repository.read_artifact(run.run_id, self.authority, self.source, now=NOW, fixture_allowed=True)
        self.assertEqual(artifact.answer_state, "insufficient")
        self.assertEqual(artifact.missing_obligations, ("root-1",))

    def test_artifact_read_rechecks_source_revocation_and_hash(self):
        run, _ = self.admit()
        self.pipeline.execute(run.run_id, self.authority, (self.requirement,), clock=lambda: NOW)
        revoked = FixtureResearchSourceAuthority((replace(self.grant, revoked=True),))
        with self.assertRaises(ResearchContractError):
            self.repository.read_artifact(run.run_id, self.authority, revoked, now=NOW, fixture_allowed=True)
        row = PublishedResearchArtifact.objects.get()
        row.manifest["findings"][0]["text"] = "Modified"
        row.save()
        with self.assertRaises(ResearchContractError):
            self.repository.read_artifact(run.run_id, self.authority, self.source, now=NOW, fixture_allowed=True)

    def test_outbox_retains_work_on_broker_failure_and_redelivery_is_safe(self):
        run, _ = self.admit()
        class Transport:
            def enqueue(self, *args, **kwargs):
                raise RuntimeError("broker unavailable")
        with self.assertRaises(RuntimeError):
            self.repository.dispatch_outbox(Transport(), now=NOW)
        self.assertIsNone(ResearchOutbox.objects.get().delivered_at)
        self.assertIsNotNone(self.repository.acquire(run.run_id, self.authority, now=NOW))
        self.assertIsNone(self.repository.acquire(run.run_id, self.authority, now=NOW))

    def test_recovery_requeues_with_fencing_and_bounded_dead_letter(self):
        run, lease, attempt_id = self.prepare()
        self.repository.recover(now=NOW + timedelta(seconds=31), max_recoveries=1)
        row = ChatResearchRun.objects.get(pk=run.run_id)
        self.assertEqual(row.state, "queued")
        self.assertGreater(row.lease_epoch, lease.lease_epoch)
        self.assertEqual(ResearchOutbox.objects.count(), 2)
        attempt = ResearchStepAttempt.objects.get(pk=attempt_id)
        self.assertEqual(attempt.cost_outcome, "unknown")
        self.assertIsNone(attempt.actual_cost)
        self.repository.acquire(run.run_id, self.authority, now=NOW + timedelta(seconds=31))
        self.repository.recover(now=NOW + timedelta(seconds=62), max_recoveries=1)
        self.assertEqual(ChatResearchRun.objects.get(pk=run.run_id).error_code, "worker_lost")
        self.assertFalse(ResearchSettlement.objects.exists())

    def test_current_owner_revocation_fences_io_and_recovery(self):
        run, lease, _ = self.prepare()
        current = replace(self.authority, authorization_epoch=2, allowed=False)
        self.repository.provision_owner(current)
        with self.assertRaises(ResearchContractError):
            self.repository.checkpoint(lease, self.authority, (), now=NOW)
        self.repository.recover(now=NOW)
        self.assertEqual(ChatResearchRun.objects.get(pk=run.run_id).error_code, "authorization_changed")

    def test_authorization_epoch_advance_while_allowed_keeps_receipt_and_drops_output(self):
        run, lease, attempt_id = self.prepare()
        current = replace(self.authority, authorization_epoch=self.authority.authorization_epoch + 1,
                          allowed=True)
        self.repository.provision_owner(current)

        receipt = dict(outcome="confirmed", actual_cost=Decimal("0.25"),
                       actual_usage=ResearchUsage(tool_calls=1),
                       output={"evidence": [{"late": "must not persist"}]}, now=NOW)
        for _ in range(2):
            self.repository.resolve_attempt(run.run_id, current, attempt_id, **receipt)

        attempt = ResearchStepAttempt.objects.get(pk=attempt_id)
        self.assertEqual(attempt.actual_cost, Decimal("0.25"))
        self.assertEqual(attempt.actual_usage, ResearchUsage(tool_calls=1).to_dict())
        self.assertEqual(attempt.usage_receipt.payload, ResearchUsage(tool_calls=1).to_dict())
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt=attempt).count(), 1)
        self.assertIsNone(attempt.output_payload)
        with self.assertRaises(ResearchContractError):
            self.repository.checkpoint(lease, current, (), now=NOW)

    def test_policy_epoch_advance_while_allowed_keeps_receipt_and_drops_output(self):
        run, lease, attempt_id = self.prepare()
        current = replace(self.authority, policy_epoch=self.authority.policy_epoch + 1, allowed=True)
        self.repository.provision_owner(current)

        receipt = dict(outcome="confirmed", actual_cost=Decimal("0.25"),
                       actual_usage=ResearchUsage(tool_calls=1),
                       output={"evidence": [{"late": "must not persist"}]}, now=NOW)
        for _ in range(2):
            self.repository.resolve_attempt(run.run_id, current, attempt_id, **receipt)

        attempt = ResearchStepAttempt.objects.get(pk=attempt_id)
        self.assertEqual(attempt.actual_cost, Decimal("0.25"))
        self.assertEqual(attempt.actual_usage, ResearchUsage(tool_calls=1).to_dict())
        self.assertEqual(attempt.usage_receipt.payload, ResearchUsage(tool_calls=1).to_dict())
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt=attempt).count(), 1)
        self.assertIsNone(attempt.output_payload)
        with self.assertRaises(ResearchContractError):
            self.repository.checkpoint(lease, current, (), now=NOW)

    def test_sql_null_semantics_cannot_bypass_completion_or_zero_cost_checks(self):
        run, _, attempt_id = self.prepare(dispatched=False)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ChatResearchRun.objects.filter(pk=run.run_id).update(state="completed", answer_state=None)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ResearchStepAttempt.objects.filter(pk=attempt_id).update(cost_outcome="not_sent", actual_cost=None)

    def test_epoch_cannot_be_reused_when_access_changes(self):
        with self.assertRaises(ResearchContractError):
            self.repository.provision_owner(replace(self.authority, allowed=False))

    def test_admission_reserves_worst_case_before_creating_any_record(self):
        with self.assertRaises(ResearchContractError):
            self.repository.admit(self.request, self.plan, self.authority, allowance=Decimal("1"), pending_limit=2, now=NOW)
        self.assertFalse(ChatResearchRun.objects.exists())

    def test_late_economic_receipt_replay_is_idempotent_without_persisting_output(self):
        run, _, attempt_id = self.prepare()
        self.repository.cancel(run.run_id, self.authority)
        self.repository.recover(now=NOW)
        receipt = dict(outcome="confirmed", actual_cost=Decimal("0.25"), actual_usage=ResearchUsage(tool_calls=1),
                       output={"evidence": [{"late": "must not persist"}]}, now=NOW)
        for _ in range(2):
            self.repository.resolve_attempt(run.run_id, self.authority, attempt_id, **receipt)
        self.assertIsNone(ResearchStepAttempt.objects.get().output_payload)
        self.assertEqual(self.repository.settle(run.run_id, self.authority).refundable_amount, Decimal("9.75"))

    def test_certified_non_dispatch_receipt_can_be_replayed(self):
        run, _, attempt_id = self.prepare(dispatched=False)
        for _ in range(2):
            self.repository.resolve_attempt(run.run_id, self.authority, attempt_id, outcome="not_sent",
                actual_cost=Decimal("0"), actual_usage=ResearchUsage(), output=None, now=NOW, certified_not_sent=True)
        self.assertEqual(ResearchStepAttempt.objects.get().cost_outcome, "not_sent")
