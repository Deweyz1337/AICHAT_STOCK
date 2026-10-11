"""PostgreSQL acceptance for source-bound prepared research jobs.

Only synthetic governed rows and an in-process, explicit model test double are
used.  No provider or real warehouse connection is created by this module.
"""
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from threading import Barrier, Event
from unittest import SkipTest
from unittest.mock import patch
from uuid import uuid4

from django.apps import apps

if not apps.is_installed("ai_chat.research_store"):
    raise SkipTest("R4 prepared-job acceptance requires config.settings_research_test")

from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.db import DatabaseError, close_old_connections, connection, transaction
from django.test import TransactionTestCase
from django.test.utils import override_settings

from ai_chat.application.research.preparation import prepare_evidence
from ai_chat.application.research.prepared_pipeline import PreparedResearchPipeline
from ai_chat.domain.research_contracts import (
    ResearchContractError,
    ResearchUsage,
    canonical_request_hash,
)
from ai_chat.domain.research_prepared_job import (
    TEST_DOUBLE_MODEL_VERSION,
    PreparationBinding,
    ResearchClosedReceipt,
    ResearchPreparedJobRequest,
    canonical_closed_evidence_hash,
)
from ai_chat.infrastructure.research_preparation_repository import (
    ResearchPreparationRepository,
)
from ai_chat.infrastructure.research_prepared_repository import (
    ResearchPreparedRepository,
)
from ai_chat.infrastructure.research_repository import ResearchRepository
from ai_chat.research_store.models import (
    ChatResearchRun,
    PublishedResearchArtifact,
    ResearchCheckpoint,
    ResearchEvent,
    ResearchOutbox,
    ResearchOwner,
    ResearchPreparation,
    ResearchReservation,
    ResearchSettlement,
    ResearchStepAttempt,
)
from ai_chat.research_store.models import (
    ResearchUsage as ResearchUsageRecord,
)
from ai_chat.tests_research_contracts import make_request
from ai_chat.tests_research_lifecycle import make_budget, make_plan
from ai_chat.tests_research_live import NOW
from ai_chat.tests_research_multitarget import rows_for, source_for, v2_request


class SimulatedProcessCrash(BaseException):
    """Escapes ordinary error handling just like process death after a commit."""


class PreparedSelectionTestDouble:
    model_version = TEST_DOUBLE_MODEL_VERSION
    fixture = True

    def __init__(self, *, on_finalize=None, fail=False, selected_ids=None, usage=None):
        self.calls = 0
        self.on_finalize = on_finalize
        self.fail = fail
        self.selected_ids = selected_ids
        self.usage = usage or ResearchUsage(llm_calls=1, input_tokens=80, output_tokens=24)

    def finalize(self, bundle, *, request, plan):
        self.calls += 1
        if self.on_finalize is not None:
            self.on_finalize(bundle, request, plan)
        if self.fail:
            raise RuntimeError("synthetic finalizer interruption")
        selected = self.selected_ids
        if selected is None:
            selected = tuple(item.evidence_id for item in bundle.evidence)
        return selected, self.usage


@skipUnless(connection.vendor == "postgresql", "Requires isolated PostgreSQL row locks")
@override_settings(SETTINGS_MODULE="config.settings_research_test",
                   RESEARCH_ENABLED=False, RESEARCH_LIVE_MODE=False,
                   RESEARCH_FIXTURE_MODE=False, RESEARCH_SOURCE_ONLY_MODE=True)
class PreparedResearchDurableAcceptanceTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        get_user_model().objects.create_user(pk=1, username="prepared-owner", password="test")
        self.authority, self.warehouse, self.source = source_for(
            rows_for(("dividends_paid",), ("SSI",))
        )
        self.preparation_request = v2_request(("dividends_paid",), ("SSI",))
        self.preparations = ResearchPreparationRepository()
        self.preparations.provision_owner(self.authority)
        self.now = [NOW]
        snapshot = prepare_evidence(
            self.preparation_request, self.authority, self.source,
            clock=lambda: self.now[0],
        )
        self.snapshot, duplicate = self.preparations.save(
            snapshot, self.authority, self.source, now=NOW,
        )
        self.assertFalse(duplicate)
        self.assertTrue(self.snapshot.evidence)
        self.assertTrue(all(not item.grant.fixture for item in self.snapshot.evidence))
        self.job_request = ResearchPreparedJobRequest(
            request_id="prepared-request-001",
            idempotency_key="prepared-job-key-001",
            preparation_id=self.snapshot.preparation_id,
            preparation_content_hash=self.snapshot.content_hash,
        )
        self.repository = ResearchPreparedRepository(test_double_allowed=True)

    def pipeline(self, synthesizer=None, *, repository=None):
        synthesizer = synthesizer or PreparedSelectionTestDouble()
        repository = repository or self.repository
        return PreparedResearchPipeline(
            repository, self.preparations, self.source, synthesizer,
            test_double_allowed=True,
        ), synthesizer

    def admit(self, request=None, *, repository=None, preparation_repository=None, clock=None):
        repository = repository or self.repository
        preparation_repository = preparation_repository or self.preparations
        return repository.admit_prepared(
            request or self.job_request, self.authority, preparation_repository, self.source,
            allowance=Decimal("2"), pending_limit=10,
            clock=clock or (lambda: self.now[0]),
        )

    @staticmethod
    def required_error(operation, code=None):
        try:
            operation()
        except ResearchContractError as exc:
            if code is not None:
                if exc.code != code:
                    raise AssertionError(f"expected {code!r}, received {exc.code!r}") from exc
            return exc
        raise AssertionError("expected a ResearchContractError")

    def test_default_test_double_gate_fails_before_source_read_or_billable_effects(self):
        guarded = ResearchPreparedRepository()
        with patch.object(self.preparations, "read", wraps=self.preparations.read) as fresh_read:
            self.required_error(
                lambda: guarded.admit_prepared(
                    self.job_request, self.authority, self.preparations, self.source,
                    allowance=Decimal("2"), pending_limit=10, clock=lambda: NOW,
                ),
                "provider_deferred",
            )
        fresh_read.assert_not_called()
        self.assertEqual(ResearchPreparation.objects.count(), 1)
        for model in (ChatResearchRun, ResearchReservation, ResearchStepAttempt,
                      ResearchCheckpoint, ResearchOutbox, ResearchEvent,
                      ResearchUsageRecord, PublishedResearchArtifact, ResearchSettlement):
            self.assertEqual(model.objects.count(), 0, model.__name__)

        # Even the explicit in-process test double flag cannot bypass the
        # isolated-profile gate. Exercise bad module identity and both live/
        # fixture settings while asserting no source or durable effect occurs.
        invalid_profiles = (
            {"SETTINGS_MODULE": "config.settings_chat_full_local"},
            {"SETTINGS_MODULE": "config.settings_research_test", "RESEARCH_ENABLED": True},
            {"SETTINGS_MODULE": "config.settings_research_test", "RESEARCH_FIXTURE_MODE": True},
        )
        for invalid_profile in invalid_profiles:
            explicit_double = ResearchPreparedRepository(test_double_allowed=True)
            with self.subTest(invalid_profile=invalid_profile), override_settings(
                **invalid_profile
            ), patch.object(
                self.preparations, "read", wraps=self.preparations.read
            ) as denied_read:
                with self.assertRaises(ResearchContractError) as raised:
                    explicit_double.admit_prepared(
                        self.job_request, self.authority, self.preparations, self.source,
                        allowance=Decimal(2), pending_limit=10, clock=lambda: NOW,
                    )
                self.assertEqual(raised.exception.code, "research_gated")
                denied_read.assert_not_called()
                self.assertEqual(ResearchPreparation.objects.count(), 1)
                for model in (ChatResearchRun, ResearchReservation, ResearchStepAttempt,
                              ResearchCheckpoint, ResearchOutbox, ResearchEvent,
                              ResearchUsageRecord, PublishedResearchArtifact, ResearchSettlement):
                    self.assertEqual(model.objects.count(), 0, model.__name__)

    def test_default_test_double_gate_rejects_prepared_acquisition_before_lease(self):
        run, _ = self.admit()
        guarded = ResearchPreparedRepository()
        with self.assertRaises(ResearchContractError):
            guarded.acquire(run.run_id, self.authority, now=NOW)
        stored = ChatResearchRun.objects.get(pk=run.run_id)
        self.assertEqual(stored.state, "queued")
        self.assertEqual(stored.lease_epoch, 0)
        self.assertIsNone(stored.lease_until)
        self.assertFalse(ResearchEvent.objects.filter(run_id=run.run_id, event_type="running").exists())
        self.assertFalse(ResearchStepAttempt.objects.filter(run_id=run.run_id).exists())

    def test_v1_run_cannot_be_acquired_through_the_prepared_repository(self):
        request = make_request()
        plan = make_plan(
            budget=make_budget(deadline=NOW + timedelta(hours=1)),
            request_hash=canonical_request_hash(request),
        )
        legacy_run, duplicate = ResearchRepository().admit(
            request, plan, self.authority, allowance=Decimal("10"),
            pending_limit=10, now=NOW,
        )
        self.assertFalse(duplicate)

        def state_image():
            row = ChatResearchRun.objects.get(pk=legacy_run.run_id)
            reservation = ResearchReservation.objects.get(run_id=legacy_run.run_id)
            return (
                row.state, row.lease_epoch, row.lease_until, row.event_sequence,
                row.request_payload, row.plan_payload, row.usage,
                reservation.amount,
                tuple(ResearchEvent.objects.filter(run_id=legacy_run.run_id).order_by("sequence")
                      .values_list("sequence", "event_type", "payload")),
                ResearchOutbox.objects.filter(run_id=legacy_run.run_id).count(),
                ResearchStepAttempt.objects.filter(run_id=legacy_run.run_id).count(),
                ResearchCheckpoint.objects.filter(run_id=legacy_run.run_id).count(),
            )

        before = state_image()
        default_repository = ResearchPreparedRepository()
        with patch.object(self.preparations, "read", wraps=self.preparations.read) as fresh_read:
            for repository in (default_repository, self.repository):
                with self.subTest(repository=repository, method="acquire"):
                    with self.assertRaises(ResearchContractError):
                        repository.acquire(legacy_run.run_id, self.authority, now=NOW)
                with self.subTest(repository=repository, method="acquire_prepared"):
                    with self.assertRaises(ResearchContractError):
                        repository.acquire_prepared(
                            legacy_run.run_id, self.authority, self.preparations, self.source,
                            clock=lambda: NOW,
                        )
                with self.subTest(repository=repository, method="pipeline_execute"):
                    pipeline, _ = self.pipeline(repository=repository)
                    with self.assertRaises(ResearchContractError):
                        pipeline.execute(
                            legacy_run.run_id, self.authority, clock=lambda: NOW,
                        )
                self.assertEqual(state_image(), before)
            fresh_read.assert_not_called()

    def test_prepared_repository_rejects_inherited_mutation_paths(self):
        run, _ = self.admit()
        lease = self.repository.acquire_prepared(
            run.run_id, self.authority, self.preparations, self.source, clock=lambda: NOW,
        )
        attempt_id = self.repository.prepare_prepared_attempt(
            lease, self.authority, "load-prepared", self.preparations, self.source,
            clock=lambda: NOW, allowance=Decimal("1"),
            allocated_usage=ResearchUsage(tool_calls=1),
        )
        self.repository.mark_prepared_dispatched(
            lease, self.authority, attempt_id, self.preparations, self.source,
            clock=lambda: NOW,
        )

        def state_image():
            row = ChatResearchRun.objects.get(pk=run.run_id)
            attempt = ResearchStepAttempt.objects.get(pk=attempt_id)
            return (
                row.state, row.lease_epoch, row.lease_until, row.event_sequence, row.usage,
                attempt.state, attempt.cost_outcome, attempt.actual_cost,
                attempt.actual_usage, attempt.output_payload,
                ResearchEvent.objects.filter(run_id=run.run_id).count(),
                ResearchCheckpoint.objects.filter(run_id=run.run_id).count(),
                PublishedResearchArtifact.objects.filter(run_id=run.run_id).count(),
            )

        before = state_image()
        operations = (
            ("client_plan_admit", lambda: self.repository.admit(
                make_request(), make_plan(), self.authority,
                allowance=Decimal("10"), pending_limit=10, now=NOW,
            )),
            ("client_attempt", lambda: self.repository.prepare_attempt(
                lease, self.authority, "load-prepared", allowance=Decimal("1"),
                allocated_usage=ResearchUsage(tool_calls=1), now=NOW,
            )),
            ("raw_dispatch", lambda: self.repository.mark_dispatched(
                lease, self.authority, str(uuid4()), now=NOW,
            )),
            ("raw_checkpoint", lambda: self.repository.checkpoint(
                lease, self.authority, (), now=NOW,
            )),
            ("raw_advance", lambda: self.repository.advance(
                lease, self.authority, "validating", now=NOW,
            )),
            ("raw_source_output", lambda: self.repository.resolve_attempt(
                run.run_id, self.authority, attempt_id, outcome="confirmed",
                actual_cost=Decimal("0"), actual_usage=ResearchUsage(tool_calls=1),
                output={"untrusted": "client-supplied source text"}, now=NOW,
            )),
            ("v1_publish", lambda: self.repository.publish(
                lease, self.authority, object(), self.source, now=NOW, fixture_allowed=True,
            )),
            ("v1_read", lambda: self.repository.read_artifact(
                run.run_id, self.authority, self.source, now=NOW, fixture_allowed=True,
            )),
            ("context_free_resume", lambda: self.repository.resume_payload(
                lease, self.authority, now=NOW,
            )),
            ("generic_recovery", lambda: self.repository.recover(now=NOW)),
            ("generic_outbox_delivery", lambda: self.repository.dispatch_outbox(
                lambda payload: True, now=NOW,
            )),
        )
        for name, operation in operations:
            with self.subTest(path=name):
                with self.assertRaises(ResearchContractError):
                    operation()
                self.assertEqual(state_image(), before)

    def test_semantic_idempotency_and_conflict_are_checked_before_a_fresh_read(self):
        first, duplicate = self.admit()
        self.assertFalse(duplicate)
        transport_only = replace(self.job_request, request_id="prepared-request-replayed")
        same, duplicate = self.admit(transport_only)
        self.assertTrue(duplicate)
        self.assertEqual(first.run_id, same.run_id)

        conflict = replace(self.job_request, preparation_content_hash="b" * 64)
        with patch.object(self.preparations, "read", wraps=self.preparations.read) as fresh_read:
            self.required_error(lambda: self.admit(conflict), "request_conflict")
        fresh_read.assert_not_called()
        self.assertEqual(ChatResearchRun.objects.count(), 1)
        self.assertEqual(ResearchReservation.objects.count(), 1)
        self.assertEqual(ResearchOutbox.objects.count(), 1)

    def test_pipeline_persists_one_native_receipt_chain_and_one_llm_call(self):
        run, duplicate = self.admit()
        self.assertFalse(duplicate)
        pipeline, synthesizer = self.pipeline()
        result = pipeline.execute(run.run_id, self.authority, clock=lambda: self.now[0])
        self.assertIsNotNone(result)

        stored = ChatResearchRun.objects.get(pk=run.run_id)
        self.assertEqual(stored.state, "completed")
        attempts = list(ResearchStepAttempt.objects.filter(run=stored).order_by("step_id"))
        self.assertEqual([item.step_id for item in attempts], ["finalize", "load-prepared"])
        self.assertTrue(all(item.cost_outcome == "confirmed" and item.output_payload for item in attempts))
        by_step = {item.step_id: item for item in attempts}
        load = ResearchClosedReceipt.from_dict(by_step["load-prepared"].output_payload)
        final = ResearchClosedReceipt.from_dict(by_step["finalize"].output_payload)
        for receipt, attempt in ((load, by_step["load-prepared"]), (final, by_step["finalize"])):
            self.assertEqual(receipt.run_id, run.run_id)
            self.assertEqual(receipt.attempt_id, str(attempt.pk))
            self.assertEqual(receipt.preparation_binding, PreparationBinding.from_dict(
                stored.plan_payload["preparation_binding"]))
        self.assertEqual(final.usage.llm_calls, 1)
        self.assertEqual(stored.usage["llm_calls"], 1)
        self.assertEqual(synthesizer.calls, 1)
        self.assertEqual(final.execution_provenance, "test_double")
        self.assertEqual(final.source_provenance, "test_double")
        self.assertEqual(final.provider_calls, 0)
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt=by_step["finalize"]).count(), 1)

        artifact = self.repository.read_prepared_artifact(
            run.run_id, self.authority, self.preparations, self.source,
            clock=lambda: self.now[0],
        )
        self.assertEqual(artifact.execution_provenance, "test_double")
        self.assertEqual(artifact.source_provenance, "test_double")
        self.assertTrue(artifact.fixture)
        self.assertEqual(artifact.model_version, TEST_DOUBLE_MODEL_VERSION)
        self.assertEqual(artifact.provider_calls, 0)
        self.assertLessEqual(artifact.expires_at, self.snapshot.expires_at)
        self.assertEqual(PublishedResearchArtifact.objects.count(), 1)
        self.assertEqual(ResearchCheckpoint.objects.filter(run=stored).count(), 2)
        self.assertEqual(ResearchEvent.objects.filter(run=stored, event_type="completed").count(), 1)
        event_types = list(ResearchEvent.objects.filter(run=stored).order_by("sequence")
                           .values_list("event_type", flat=True))
        self.assertEqual([event_types.count(stage) for stage in
                          ("validating", "publishing", "completed")], [1, 1, 1])
        self.assertLess(event_types.index("validating"), event_types.index("publishing"))
        self.assertLess(event_types.index("publishing"), event_types.index("completed"))
        self.assertNotIn("recovery", event_types)
        self.assertNotIn("failed", event_types)
        self.assertNotIn("expired", event_types)
        self.assertNotIn("cancelled", event_types)
        self.assertEqual(synthesizer.calls, 1)

        reconciliation = self.repository.settle(run.run_id, self.authority)
        self.assertTrue(reconciliation.settlement_ready)
        self.assertEqual(ResearchSettlement.objects.count(), 1)

    def test_slow_read_cannot_return_a_current_grant_past_its_deadline(self):
        clock_now = [NOW]
        base_source = self.source
        refresh = {"pre_read_calls": 0, "post_read_calls": 0, "read_complete": False}

        class SlowShortGrantSource:
            def __getattr__(self, name):
                return getattr(base_source, name)

            def current_grant(self, reference, *, authority, now):
                grant = base_source.current_grant(reference, authority=authority, now=now)
                if refresh["read_complete"]:
                    refresh["post_read_calls"] += 1
                    clock_now[0] = NOW + timedelta(seconds=2)
                    return replace(grant, valid_until=NOW + timedelta(seconds=1))
                refresh["pre_read_calls"] += 1
                return grant

        original_read = self.preparations.read

        class ReadThenMarkComplete:
            def read(inner, preparation_id, authority, source, *, now):
                result = original_read(preparation_id, authority, source, now=now)
                refresh["read_complete"] = True
                return result

        slow_source = SlowShortGrantSource()
        slow_preparations = ReadThenMarkComplete()
        guarded = ResearchPreparedRepository(test_double_allowed=True)
        with self.assertRaises(ResearchContractError) as raised:
            guarded.admit_prepared(
                self.job_request, self.authority, slow_preparations, slow_source,
                allowance=Decimal("2"), pending_limit=10, clock=lambda: clock_now[0],
            )
        self.assertEqual(raised.exception.code, "source_expired")
        self.assertTrue(refresh["read_complete"])
        self.assertGreater(refresh["pre_read_calls"], 0)
        self.assertEqual(refresh["post_read_calls"], 1)
        self.assertEqual(clock_now[0], NOW + timedelta(seconds=2))
        self.assertEqual(ChatResearchRun.objects.count(), 0)
        self.assertEqual(ResearchReservation.objects.count(), 0)
        self.assertEqual(ResearchOutbox.objects.count(), 0)

    def test_empty_source_rechecks_every_root_after_the_owner_scoped_read(self):
        authority, _, source = source_for([])
        request = v2_request(request_id="empty-source", idempotency_key="empty-source-key")
        snapshot = prepare_evidence(request, authority, source, clock=lambda: NOW)
        self.assertEqual(snapshot.evidence, ())
        self.assertEqual(len(snapshot.missing_obligations), 2)
        saved, duplicate = self.preparations.save(
            snapshot, authority, source, now=NOW,
        )
        self.assertFalse(duplicate)
        job = ResearchPreparedJobRequest(
            request_id="empty-job-request",
            idempotency_key="empty-job-key",
            preparation_id=saved.preparation_id,
            preparation_content_hash=saved.content_hash,
        )
        access = {"denied": False, "checks": 0, "requirements": None}
        original_validate_access = source.validate_access

        def validate_access(requirements, *, authority, source_authority, now):
            access["checks"] += 1
            access["requirements"] = tuple(requirements)
            if access["denied"]:
                raise ResearchContractError("source_forbidden", "Synthetic all-root grant revoked")
            return original_validate_access(
                requirements, authority=authority, source_authority=source_authority, now=now,
            )

        source.validate_access = validate_access
        original_read = self.preparations.read

        class ReadThenRevoke:
            def read(inner, preparation_id, read_authority, read_source, *, now):
                result = original_read(
                    preparation_id, read_authority, read_source, now=now,
                )
                access["denied"] = True
                return result

        guarded = ResearchPreparedRepository(test_double_allowed=True)
        with self.assertRaises(ResearchContractError):
            guarded.admit_prepared(
                job, authority, ReadThenRevoke(), source,
                allowance=Decimal("2"), pending_limit=10, clock=lambda: NOW,
            )
        self.assertGreaterEqual(access["checks"], 2)
        self.assertEqual(access["requirements"], saved.requirements)
        self.assertEqual(ChatResearchRun.objects.count(), 0)
        self.assertEqual(ResearchReservation.objects.count(), 0)
        self.assertEqual(ResearchOutbox.objects.count(), 0)

    def test_clock_cannot_roll_back_between_fresh_context_loads(self):
        clock_now = [NOW]
        original_read = self.preparations.read
        reads = {"count": 0}

        class RollbackOnSecondRead:
            def read(inner, preparation_id, authority, source, *, now):
                result = original_read(preparation_id, authority, source, now=now)
                reads["count"] += 1
                if reads["count"] == 2:
                    clock_now[0] = NOW - timedelta(microseconds=1)
                return result

        with self.assertRaises(ResearchContractError):
            self.admit(clock=lambda: clock_now[0], preparation_repository=RollbackOnSecondRead())
        self.assertEqual(reads["count"], 2)
        self.assertEqual(ChatResearchRun.objects.count(), 0)
        self.assertEqual(ResearchReservation.objects.count(), 0)
        self.assertEqual(ResearchOutbox.objects.count(), 0)

    def test_expiry_while_reservation_rows_are_staged_rolls_back_the_admission(self):
        clock_now = [NOW]
        original_query = self.repository._query
        staged = {"hook_calls": 0, "rows": None}

        class ExpireAfterReservationStaged:
            def __init__(self, query, expire):
                self.query = query
                self.expire = expire

            def create(self, **kwargs):
                if kwargs.get("event_type") == "queued":
                    staged["hook_calls"] += 1
                    run = kwargs["run"]
                    staged["rows"] = {
                        "runs": ChatResearchRun.objects.filter(pk=run.pk).count(),
                        "reservations": ResearchReservation.objects.filter(run_id=run.pk).count(),
                        "outbox": ResearchOutbox.objects.filter(run_id=run.pk).count(),
                        "prior_events": ResearchEvent.objects.filter(run_id=run.pk).count(),
                    }
                    clock_now[0] = self.expire + timedelta(microseconds=1)
                return self.query.create(**kwargs)

            def __getattr__(self, name):
                return getattr(self.query, name)

        def query_with_expiry(model):
            query = original_query(model)
            return (
                ExpireAfterReservationStaged(query, self.snapshot.expires_at)
                if model is ResearchEvent
                else query
            )

        with patch.object(self.repository, "_query", side_effect=query_with_expiry):
            with self.assertRaises(ResearchContractError) as raised:
                self.admit(clock=lambda: clock_now[0])
        self.assertEqual(raised.exception.code, "source_expired")
        self.assertEqual(staged["hook_calls"], 1)
        self.assertEqual(
            staged["rows"],
            {"runs": 1, "reservations": 1, "outbox": 1, "prior_events": 2},
        )
        self.assertEqual(clock_now[0], self.snapshot.expires_at + timedelta(microseconds=1))
        self.assertEqual(ChatResearchRun.objects.count(), 0)
        self.assertEqual(ResearchReservation.objects.count(), 0)
        self.assertEqual(ResearchOutbox.objects.count(), 0)
        self.assertEqual(ResearchEvent.objects.count(), 0)

    def test_known_usage_with_unselected_evidence_is_confirmed_once_without_output(self):
        run, _ = self.admit()
        usage = ResearchUsage(llm_calls=1, input_tokens=80, output_tokens=24)
        pipeline, synthesizer = self.pipeline(
            PreparedSelectionTestDouble(selected_ids=("not-in-the-prepared-set",), usage=usage)
        )
        with self.assertRaises(ResearchContractError):
            pipeline.execute(run.run_id, self.authority, clock=lambda: NOW)
        self.assertEqual(synthesizer.calls, 1)
        attempt = ResearchStepAttempt.objects.get(run_id=run.run_id, step_id="finalize")
        load_attempt = ResearchStepAttempt.objects.get(run_id=run.run_id, step_id="load-prepared")
        self.assertEqual(attempt.cost_outcome, "confirmed")
        self.assertEqual(attempt.actual_cost, Decimal("0"))
        self.assertEqual(attempt.actual_usage, usage.to_dict())
        self.assertIsNone(attempt.output_payload)
        self.assertEqual(attempt.state, "resolved")
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt=attempt).count(), 1)
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt=load_attempt).count(), 1)
        usage_rows_before = tuple(
            ResearchUsageRecord.objects.filter(attempt__run_id=run.run_id)
            .order_by("attempt__step_id")
            .values_list("attempt__step_id", "attempt_id", "payload")
        )
        self.assertEqual(
            usage_rows_before,
            (
                ("finalize", attempt.pk, usage.to_dict()),
                ("load-prepared", load_attempt.pk, ResearchUsage(tool_calls=1).to_dict()),
            ),
        )
        self.assertEqual(len(usage_rows_before), 2)
        self.assertFalse(PublishedResearchArtifact.objects.filter(run_id=run.run_id).exists())
        stored_before_busy = ChatResearchRun.objects.get(pk=run.run_id)
        usage_before_busy = stored_before_busy.usage
        deadline_before_busy = stored_before_busy.deadline
        lease_until_before_busy = stored_before_busy.lease_until
        events_before_busy = tuple(
            ResearchEvent.objects.filter(run_id=run.run_id).order_by("sequence")
            .values_list("sequence", "event_type", "payload")
        )
        checkpoint_count_before_busy = ResearchCheckpoint.objects.filter(run_id=run.run_id).count()
        self.assertIsNone(
            pipeline.execute(run.run_id, self.authority, clock=lambda: NOW + timedelta(seconds=1))
        )
        self.assertEqual(synthesizer.calls, 1)
        attempt.refresh_from_db()
        self.assertEqual(attempt.ordinal, 1)
        stored_before_busy.refresh_from_db()
        self.assertEqual(stored_before_busy.state, "running")
        self.assertEqual(stored_before_busy.usage, usage_before_busy)
        self.assertEqual(stored_before_busy.deadline, deadline_before_busy)
        self.assertEqual(stored_before_busy.lease_until, lease_until_before_busy)
        self.assertEqual(
            tuple(ResearchEvent.objects.filter(run_id=run.run_id).order_by("sequence")
                  .values_list("sequence", "event_type", "payload")),
            events_before_busy,
        )
        self.assertEqual(
            ResearchCheckpoint.objects.filter(run_id=run.run_id).count(),
            checkpoint_count_before_busy,
        )
        self.assertEqual(ResearchStepAttempt.objects.filter(run_id=run.run_id).count(), 2)
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt__run_id=run.run_id).count(), 2)
        self.assertEqual(
            tuple(ResearchUsageRecord.objects.filter(attempt__run_id=run.run_id)
                  .order_by("attempt__step_id")
                  .values_list("attempt__step_id", "attempt_id", "payload")),
            usage_rows_before,
        )
        self.assertFalse(PublishedResearchArtifact.objects.filter(run_id=run.run_id).exists())
        self.assertFalse(ResearchSettlement.objects.filter(reservation__run_id=run.run_id).exists())

        retry_now = NOW + timedelta(seconds=121)
        recovered = self.repository.recover_prepared(clock=lambda: retry_now)
        self.assertEqual(recovered, [run.run_id])
        queued = ChatResearchRun.objects.get(pk=run.run_id)
        self.assertEqual(queued.state, "queued")
        self.assertEqual(queued.deadline, deadline_before_busy)
        self.assertEqual(queued.usage, usage_before_busy)
        self.assertIsNone(queued.lease_until)
        original_prepare_prepared_attempt = self.repository.prepare_prepared_attempt
        retry_boundary = {}

        def capture_retry_boundary(*args, **kwargs):
            stored = ChatResearchRun.objects.get(pk=run.run_id)
            retry_boundary["run"] = (
                stored.state, stored.deadline, stored.usage, stored.lease_epoch,
                stored.lease_until, stored.event_sequence,
            )
            return original_prepare_prepared_attempt(*args, **kwargs)

        with patch.object(
            self.repository,
            "prepare_prepared_attempt",
            side_effect=capture_retry_boundary,
        ) as prepare_spy:
            with self.assertRaises(ResearchContractError) as raised:
                pipeline.execute(run.run_id, self.authority, clock=lambda: retry_now)
        self.assertEqual(raised.exception.code, "unknown_usage")
        finalize_prepares = [
            call for call in prepare_spy.call_args_list
            if call.args[2] == "finalize"
        ]
        self.assertEqual(len(finalize_prepares), 1)
        self.assertEqual(len(retry_boundary), 1)
        after_retry_failure = ChatResearchRun.objects.get(pk=run.run_id)
        self.assertEqual(
            (
                after_retry_failure.state, after_retry_failure.deadline,
                after_retry_failure.usage, after_retry_failure.lease_epoch,
                after_retry_failure.lease_until, after_retry_failure.event_sequence,
            ),
            retry_boundary["run"],
        )
        self.assertEqual(synthesizer.calls, 1)
        self.assertEqual(ResearchStepAttempt.objects.filter(run_id=run.run_id).count(), 2)
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt__run_id=run.run_id).count(), 2)
        self.assertEqual(
            tuple(ResearchUsageRecord.objects.filter(attempt__run_id=run.run_id)
                  .order_by("attempt__step_id")
                  .values_list("attempt__step_id", "attempt_id", "payload")),
            usage_rows_before,
        )
        self.assertFalse(PublishedResearchArtifact.objects.filter(run_id=run.run_id).exists())

        self.repository.terminate(
            run.run_id, self.authority, state="failed", reason_code="unsupported_claim",
            now=retry_now,
        )
        result = self.repository.settle(run.run_id, self.authority)
        self.assertTrue(result.settlement_ready)
        settlement = ResearchSettlement.objects.get(reservation__run_id=run.run_id)
        self.assertEqual(settlement.confirmed_charge, Decimal("0"))
        self.assertEqual(ResearchSettlement.objects.filter(reservation__run_id=run.run_id).count(), 1)
        self.assertEqual(ResearchEvent.objects.filter(run_id=run.run_id, event_type="failed").count(), 1)
        closed_run = ChatResearchRun.objects.get(pk=run.run_id)
        self.assertTrue(closed_run.attempt_set_closed)
        self.assertEqual(closed_run.error_code, "unsupported_claim")
        attempt.refresh_from_db()
        self.assertEqual(attempt.cost_outcome, "confirmed")
        self.assertEqual(attempt.actual_usage, usage.to_dict())
        self.assertIsNone(attempt.output_payload)
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt=attempt).count(), 1)
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt=load_attempt).count(), 1)
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt__run_id=run.run_id).count(), 2)
        self.assertEqual(
            tuple(ResearchUsageRecord.objects.filter(attempt__run_id=run.run_id)
                  .order_by("attempt__step_id")
                  .values_list("attempt__step_id", "attempt_id", "payload")),
            usage_rows_before,
        )

    def test_known_usage_and_cost_survive_allowed_true_owner_epoch_bump(self):
        run, _ = self.admit()

        def advance_epochs(bundle, request, plan):
            ResearchOwner.objects.filter(
                tenant_id=self.authority.tenant_id,
                principal_id=self.authority.principal_id,
            ).update(authorization_epoch=2, policy_epoch=2, allowed=True)

        pipeline, synthesizer = self.pipeline(
            PreparedSelectionTestDouble(on_finalize=advance_epochs)
        )
        with self.assertRaises(ResearchContractError):
            pipeline.execute(run.run_id, self.authority, clock=lambda: NOW)
        self.assertEqual(synthesizer.calls, 1)
        owner = ResearchOwner.objects.get(tenant_id=self.authority.tenant_id,
                                          principal_id=self.authority.principal_id)
        self.assertTrue(owner.allowed)
        self.assertEqual((owner.authorization_epoch, owner.policy_epoch), (2, 2))
        attempt = ResearchStepAttempt.objects.get(run_id=run.run_id, step_id="finalize")
        self.assertEqual(attempt.cost_outcome, "confirmed")
        self.assertEqual(attempt.actual_cost, Decimal("0"))
        self.assertEqual(attempt.actual_usage["llm_calls"], 1)
        self.assertIsNone(attempt.output_payload)
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt=attempt).count(), 1)
        self.assertFalse(PublishedResearchArtifact.objects.filter(run_id=run.run_id).exists())

    def test_postlock_clock_rollback_commits_known_finalizer_usage_without_output(self):
        run, _ = self.admit()
        clock_state = {"armed": False, "samples_after_arm": 0}

        class RollbackAfterTrustedUsageClock:
            def __call__(inner):
                if not clock_state["armed"]:
                    return NOW
                clock_state["samples_after_arm"] += 1
                if clock_state["samples_after_arm"] == 1:
                    return NOW
                return NOW - timedelta(seconds=1)

        def arm_clock_after_trusted_usage(bundle, request, plan):
            clock_state["armed"] = True

        pipeline, synthesizer = self.pipeline(
            PreparedSelectionTestDouble(on_finalize=arm_clock_after_trusted_usage)
        )
        with self.assertRaises(ResearchContractError) as raised:
            pipeline.execute(
                run.run_id,
                self.authority,
                clock=RollbackAfterTrustedUsageClock(),
            )
        self.assertEqual(raised.exception.code, "clock_rollback")
        self.assertEqual(clock_state["samples_after_arm"], 2)
        self.assertEqual(synthesizer.calls, 1)

        attempt = ResearchStepAttempt.objects.get(run_id=run.run_id, step_id="finalize")
        self.assertEqual(attempt.cost_outcome, "confirmed")
        self.assertEqual(attempt.actual_cost, Decimal("0"))
        self.assertEqual(attempt.actual_usage["llm_calls"], 1)
        self.assertEqual(attempt.resolved_at, NOW)
        self.assertIsNone(attempt.output_payload)
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt=attempt).count(), 1)
        stored = ChatResearchRun.objects.get(pk=run.run_id)
        self.assertEqual(stored.usage["llm_calls"], 1)
        self.assertEqual(ResearchCheckpoint.objects.filter(run=stored).count(), 1)
        self.assertFalse(PublishedResearchArtifact.objects.filter(run_id=run.run_id).exists())
        self.assertFalse(ResearchSettlement.objects.filter(reservation__run_id=run.run_id).exists())

    def test_sql_failure_in_freshness_fence_rolls_back_only_its_savepoint(self):
        run, _ = self.admit()
        fault = {"armed": False, "raised": False}
        original_read = self.preparations.read

        def arm_fault(bundle, request, plan):
            fault["armed"] = True

        class FaultInFreshnessRead:
            def read(inner, preparation_id, authority, source, *, now):
                result = original_read(preparation_id, authority, source, now=now)
                if fault["armed"] and not fault["raised"]:
                    fault["raised"] = True
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT 1 / 0")
                return result

        pipeline, synthesizer = self.pipeline(
            PreparedSelectionTestDouble(on_finalize=arm_fault)
        )
        pipeline.preparation_repository = FaultInFreshnessRead()
        with self.assertRaises(DatabaseError):
            pipeline.execute(run.run_id, self.authority, clock=lambda: NOW)
        self.assertTrue(fault["raised"])
        self.assertEqual(synthesizer.calls, 1)
        attempt = ResearchStepAttempt.objects.get(run_id=run.run_id, step_id="finalize")
        self.assertEqual(attempt.cost_outcome, "confirmed")
        self.assertEqual(attempt.actual_cost, Decimal("0"))
        self.assertEqual(attempt.actual_usage["llm_calls"], 1)
        self.assertIsNone(attempt.output_payload)
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt=attempt).count(), 1)
        self.assertFalse(PublishedResearchArtifact.objects.filter(run_id=run.run_id).exists())
        self.assertFalse(connection.needs_rollback)

    def test_lock_delay_past_plan_deadline_creates_no_lease_or_running_event(self):
        run, _ = self.admit()
        clock_now = [NOW]
        original_run = self.repository._run
        calls = {"count": 0}

        def delayed_locked_run(*args, **kwargs):
            result = original_run(*args, **kwargs)
            calls["count"] += 1
            if calls["count"] == 1:
                clock_now[0] = result.deadline + timedelta(microseconds=1)
            return result

        pipeline, synthesizer = self.pipeline()
        with patch.object(self.repository, "_run", side_effect=delayed_locked_run):
            with self.assertRaises(ResearchContractError):
                pipeline.execute(run.run_id, self.authority, clock=lambda: clock_now[0])
        stored = ChatResearchRun.objects.get(pk=run.run_id)
        self.assertEqual(stored.state, "queued")
        self.assertEqual(stored.lease_epoch, 0)
        self.assertIsNone(stored.lease_until)
        self.assertFalse(ResearchEvent.objects.filter(run_id=run.run_id, event_type="running").exists())
        self.assertFalse(ResearchStepAttempt.objects.filter(run_id=run.run_id).exists())
        self.assertEqual(synthesizer.calls, 0)

    def test_completed_recovery_settles_without_replaying_or_returning_expired_output(self):
        run, _ = self.admit()
        pipeline, synthesizer = self.pipeline()
        original_publish = self.repository.publish_prepared

        def publish_then_crash(*args, **kwargs):
            artifact_id = original_publish(*args, **kwargs)
            raise SimulatedProcessCrash(f"simulated lost acknowledgement after {artifact_id}")

        # This stub creates a completed-but-unsettled row for the explicit
        # economic recovery path. Normal publication settles atomically with
        # the artifact and completed state, so this is not a split-commit crash.
        with patch.object(self.repository, "settle", return_value=None):
            with patch.object(self.repository, "publish_prepared", side_effect=publish_then_crash):
                with self.assertRaises(SimulatedProcessCrash):
                    pipeline.execute(run.run_id, self.authority, clock=lambda: NOW)
        self.assertFalse(ResearchSettlement.objects.filter(reservation__run_id=run.run_id).exists())
        self.assertEqual(PublishedResearchArtifact.objects.filter(run_id=run.run_id).count(), 1)

        # A completed retry closes same-owner economics without asking source
        # authorities for an expired preparation or exposing the old artifact.
        ResearchOwner.objects.filter(
            tenant_id=self.authority.tenant_id,
            principal_id=self.authority.principal_id,
        ).update(authorization_epoch=2, policy_epoch=2, allowed=False)
        with patch.object(
            self.preparations, "read", side_effect=AssertionError("completed preflight read source")
        ) as fresh_read:
            result = pipeline.execute(
                run.run_id, self.authority, clock=lambda: NOW + timedelta(days=2),
            )
            fresh_read.assert_not_called()
        self.assertIsNone(result)
        denied_owner = ResearchOwner.objects.get(
            tenant_id=self.authority.tenant_id, principal_id=self.authority.principal_id,
        )
        self.assertEqual((denied_owner.authorization_epoch, denied_owner.policy_epoch), (2, 2))
        self.assertFalse(denied_owner.allowed)
        self.assertEqual(synthesizer.calls, 1)
        self.assertEqual(ResearchSettlement.objects.filter(reservation__run_id=run.run_id).count(), 1)
        self.assertEqual(ResearchUsageRecord.objects.filter(
            attempt__run_id=run.run_id, attempt__step_id="finalize").count(), 1)

        def completed_image():
            stored = ChatResearchRun.objects.get(pk=run.run_id)
            reservation = ResearchReservation.objects.get(run_id=run.run_id)
            settlement = ResearchSettlement.objects.get(reservation=reservation)
            return (
                stored.state, stored.deadline, stored.usage, stored.event_sequence,
                stored.plan_version, stored.request_payload, stored.plan_payload,
                stored.lease_epoch, stored.lease_until, stored.attempt_set_closed,
                reservation.amount, settlement.confirmed_charge, settlement.refunded_amount,
                reservation.pk, reservation.created_at, settlement.pk, settlement.created_at,
                tuple(ResearchEvent.objects.filter(run_id=run.run_id).order_by("sequence")
                      .values_list("sequence", "event_type", "payload")),
                tuple(ResearchStepAttempt.objects.filter(run_id=run.run_id).order_by("step_id")
                      .values_list("step_id", "ordinal", "cost_outcome", "actual_usage", "output_payload")),
                tuple(PublishedResearchArtifact.objects.filter(run_id=run.run_id)
                      .values_list("pk", "content_hash", "expires_at", "created_at", "revoked")),
                tuple(ResearchUsageRecord.objects.filter(attempt__run_id=run.run_id)
                      .order_by("attempt__step_id")
                      .values_list("attempt_id", "payload", "created_at")),
            )

        before_denials = completed_image()
        stale_disallowed_same_owner = replace(self.authority, allowed=False)
        with patch.object(
            self.preparations, "read",
            side_effect=AssertionError("idempotent completed cleanup read source"),
        ) as idempotent_read, patch.object(
            self.source, "validate_access", wraps=self.source.validate_access,
        ) as idempotent_access, patch.object(
            self.source, "current_grant", wraps=self.source.current_grant,
        ) as idempotent_grant:
            idempotent_result = pipeline.execute(
                run.run_id,
                stale_disallowed_same_owner,
                clock=lambda: NOW + timedelta(days=2),
            )
            idempotent_read.assert_not_called()
            idempotent_access.assert_not_called()
            idempotent_grant.assert_not_called()
        self.assertIsNone(idempotent_result)
        self.assertEqual(synthesizer.calls, 1)
        self.assertEqual(completed_image(), before_denials)

        gated_pipeline, _ = self.pipeline(repository=ResearchPreparedRepository())
        with patch.object(
            self.preparations, "read", side_effect=AssertionError("gated preflight reached source")
        ) as gated_read:
            with self.assertRaises(ResearchContractError) as gated:
                gated_pipeline.execute(
                    run.run_id, self.authority, clock=lambda: NOW + timedelta(days=2),
                )
            self.assertEqual(gated.exception.code, "provider_deferred")
            gated_read.assert_not_called()
        self.assertEqual(completed_image(), before_denials)

        # Keep the missing-principal case, and also prove that a provisioned
        # different owner reaches the run-owner filter for this exact run ID.
        other_user = get_user_model().objects.create_user(
            pk=2, username="other-prepared-owner", password="test",
        )
        provisioned_wrong_owner = type(self.authority)(
            f"user:{other_user.pk}", str(other_user.pk), 1, 1, True,
        )
        self.repository.provision_owner(provisioned_wrong_owner)
        synthesis_calls_before_denials = synthesizer.calls
        for wrong_owner in (
            replace(self.authority, principal_id="999999"),
            provisioned_wrong_owner,
        ):
            with self.subTest(wrong_owner=wrong_owner.principal_id):
                with patch.object(
                    self.preparations, "read",
                    side_effect=AssertionError("wrong owner reached preparation read"),
                ) as denied_read, patch.object(
                    self.source, "validate_access", wraps=self.source.validate_access,
                ) as denied_access, patch.object(
                    self.source, "current_grant", wraps=self.source.current_grant,
                ) as denied_grant:
                    with self.assertRaises(ResearchContractError) as denied:
                        pipeline.execute(
                            run.run_id, wrong_owner,
                            clock=lambda: NOW + timedelta(days=2),
                        )
                    self.assertEqual(denied.exception.code, "not_found")
                    denied_read.assert_not_called()
                    denied_access.assert_not_called()
                    denied_grant.assert_not_called()
                self.assertEqual(synthesizer.calls, synthesis_calls_before_denials)
                self.assertEqual(completed_image(), before_denials)

        stored = ChatResearchRun.objects.get(pk=run.run_id)
        original_plan = stored.plan_payload
        stored.plan_payload = {**original_plan, "execution_provenance": "provider"}
        stored.save(update_fields=["plan_payload"])
        with patch.object(
            self.preparations, "read", side_effect=AssertionError("invalid plan reached source")
        ) as invalid_plan_read:
            with self.assertRaises(ResearchContractError):
                pipeline.execute(run.run_id, self.authority, clock=lambda: NOW + timedelta(days=2))
            invalid_plan_read.assert_not_called()
        stored.plan_payload = original_plan
        stored.save(update_fields=["plan_payload"])
        self.assertEqual(completed_image(), before_denials)

    def test_crash_after_publish_returns_with_artifact_and_settlement_committed(self):
        run, _ = self.admit()
        pipeline, synthesizer = self.pipeline()
        original_publish = self.repository.publish_prepared

        def publish_then_crash(*args, **kwargs):
            artifact_id = original_publish(*args, **kwargs)
            raise SimulatedProcessCrash(f"publication {artifact_id} committed before worker acknowledgement")

        with patch.object(self.repository, "publish_prepared", side_effect=publish_then_crash):
            with self.assertRaises(SimulatedProcessCrash):
                pipeline.execute(run.run_id, self.authority, clock=lambda: NOW)
        self.assertEqual(synthesizer.calls, 1)
        self.assertEqual(PublishedResearchArtifact.objects.filter(run_id=run.run_id).count(), 1)
        self.assertEqual(ResearchEvent.objects.filter(run_id=run.run_id, event_type="completed").count(), 1)
        settlement = ResearchSettlement.objects.get(reservation__run_id=run.run_id)
        self.assertEqual(settlement.confirmed_charge, Decimal("0"))
        self.assertEqual(ResearchUsageRecord.objects.filter(
            attempt__run_id=run.run_id, attempt__step_id="finalize").count(), 1)

    def test_renewed_same_epoch_rights_replay_the_immutable_bounded_artifact(self):
        run, _ = self.admit()
        pipeline, synthesizer = self.pipeline()
        captured = {}
        original_publish = self.repository.publish_prepared

        def capture_publish(lease, authority, artifact, preparation_repository, source, *, clock):
            captured.update(lease=lease, artifact=artifact)
            return original_publish(
                lease, authority, artifact, preparation_repository, source, clock=clock,
            )

        with patch.object(self.repository, "publish_prepared", side_effect=capture_publish):
            artifact_id = pipeline.execute(run.run_id, self.authority, clock=lambda: NOW)
        artifact = captured["artifact"]
        self.assertEqual(artifact.expires_at, self.snapshot.expires_at)

        class RenewedSource:
            policy = self.source.policy

            def validate_access(inner, requirements, *, authority, source_authority, now):
                return self.source.validate_access(
                    requirements, authority=authority, source_authority=source_authority, now=now,
                )

            def retrieve(inner, requirement, *, request, authority):
                return self.source.retrieve(requirement, request=request, authority=authority)

            def current_grant(inner, reference, *, authority, now):
                grant = self.source.current_grant(reference, authority=authority, now=now)
                return replace(grant, valid_until=self.snapshot.expires_at + timedelta(days=1))

        renewed = RenewedSource()
        replayed_id = self.repository.publish_prepared(
            captured["lease"], self.authority, artifact, self.preparations, renewed,
            clock=lambda: NOW + timedelta(seconds=1),
        )
        self.assertEqual(replayed_id, artifact_id)
        reread = self.repository.read_prepared_artifact(
            run.run_id, self.authority, self.preparations, renewed,
            clock=lambda: NOW + timedelta(seconds=1),
        )
        self.assertEqual(reread.content_hash, artifact.content_hash)
        self.assertEqual(reread.expires_at, self.snapshot.expires_at)
        self.assertGreater(self.snapshot.expires_at, NOW + timedelta(seconds=1))
        self.assertEqual(synthesizer.calls, 1)
        self.assertEqual(PublishedResearchArtifact.objects.filter(run_id=run.run_id).count(), 1)
        self.assertEqual(ResearchSettlement.objects.filter(reservation__run_id=run.run_id).count(), 1)
        self.assertEqual(ResearchEvent.objects.filter(run_id=run.run_id, event_type="completed").count(), 1)

    def test_revoked_artifact_blocks_identical_publish_retry_and_read_without_side_effects(self):
        run, _ = self.admit()
        captured = {}
        original_publish = self.repository.publish_prepared

        def capture_publish(lease, authority, artifact, preparation_repository, source, *, clock):
            captured.update(lease=lease, artifact=artifact)
            return original_publish(
                lease, authority, artifact, preparation_repository, source, clock=clock,
            )

        pipeline, synthesizer = self.pipeline()
        with patch.object(self.repository, "publish_prepared", side_effect=capture_publish):
            artifact_id = pipeline.execute(run.run_id, self.authority, clock=lambda: NOW)

        artifact = captured["artifact"]
        stored_artifact = PublishedResearchArtifact.objects.get(pk=artifact_id)
        stored_artifact.revoked = True
        stored_artifact.save(update_fields=["revoked"])
        settlement_before = ResearchSettlement.objects.get(reservation__run_id=run.run_id)
        settlement_image = (
            settlement_before.confirmed_charge,
            settlement_before.refunded_amount,
            settlement_before.created_at,
        )
        events_before = tuple(
            ResearchEvent.objects.filter(run_id=run.run_id).order_by("sequence")
            .values_list("sequence", "event_type", "payload")
        )

        with self.assertRaises(ResearchContractError):
            self.repository.publish_prepared(
                captured["lease"], self.authority, artifact, self.preparations, self.source,
                clock=lambda: NOW + timedelta(seconds=1),
            )
        with self.assertRaises(ResearchContractError):
            self.repository.read_prepared_artifact(
                run.run_id, self.authority, self.preparations, self.source,
                clock=lambda: NOW + timedelta(seconds=1),
            )

        stored_artifact.refresh_from_db()
        settlement_after = ResearchSettlement.objects.get(reservation__run_id=run.run_id)
        self.assertTrue(stored_artifact.revoked)
        self.assertEqual(PublishedResearchArtifact.objects.filter(run_id=run.run_id).count(), 1)
        self.assertEqual(
            (settlement_after.confirmed_charge, settlement_after.refunded_amount,
             settlement_after.created_at),
            settlement_image,
        )
        self.assertEqual(ResearchSettlement.objects.filter(reservation__run_id=run.run_id).count(), 1)
        self.assertEqual(
            tuple(ResearchEvent.objects.filter(run_id=run.run_id).order_by("sequence")
                  .values_list("sequence", "event_type", "payload")),
            events_before,
        )
        self.assertEqual(synthesizer.calls, 1)

    def test_fresh_source_denial_during_recovery_blocks_receipt_replay_before_model(self):
        run, _ = self.admit()
        checkpointed = {}
        original_checkpoint = self.repository.checkpoint_prepared

        def checkpoint_then_crash(lease, authority, completed, preparation_repository, source, *, clock):
            result = original_checkpoint(
                lease, authority, completed, preparation_repository, source, clock=clock
            )
            if tuple(completed) == ("load-prepared",):
                checkpointed["lease"] = lease
                raise SimulatedProcessCrash("load receipt committed; process exited")
            return result

        pipeline, synthesizer = self.pipeline()
        with patch.object(self.repository, "checkpoint_prepared", side_effect=checkpoint_then_crash):
            with self.assertRaises(SimulatedProcessCrash):
                pipeline.execute(run.run_id, self.authority, clock=lambda: NOW)
        self.assertEqual(synthesizer.calls, 0)
        self.assertEqual(ResearchCheckpoint.objects.filter(run_id=run.run_id).count(), 1)

        self.warehouse.data[0]["is_active"] = False
        with self.assertRaises(ResearchContractError):
            self.repository.resume_prepared_payload(
                checkpointed["lease"], self.authority, self.preparations, self.source,
                clock=lambda: NOW,
            )
        self.assertEqual(synthesizer.calls, 0)
        self.assertFalse(PublishedResearchArtifact.objects.filter(run_id=run.run_id).exists())

    def test_confirmed_receipt_before_checkpoint_recovers_by_attempt_identity(self):
        run, _ = self.admit()
        original_checkpoint = self.repository.checkpoint_prepared
        crash_once = {"raised": False}

        def crash_before_final_checkpoint(lease, authority, completed, preparation_repository, source, *, clock):
            if set(completed) == {"load-prepared", "finalize"} and not crash_once["raised"]:
                crash_once["raised"] = True
                raise SimulatedProcessCrash("confirmed receipt committed before checkpoint")
            return original_checkpoint(
                lease, authority, completed, preparation_repository, source, clock=clock
            )

        pipeline, synthesizer = self.pipeline()
        with patch.object(self.repository, "checkpoint_prepared", side_effect=crash_before_final_checkpoint):
            with self.assertRaises(SimulatedProcessCrash):
                pipeline.execute(run.run_id, self.authority, clock=lambda: NOW)
        self.assertEqual(synthesizer.calls, 1)
        final_attempt = ResearchStepAttempt.objects.get(run_id=run.run_id, step_id="finalize")
        self.assertEqual(final_attempt.cost_outcome, "confirmed")
        self.assertEqual(final_attempt.output_payload["attempt_id"], str(final_attempt.pk))
        checkpoint = ResearchCheckpoint.objects.filter(run_id=run.run_id).order_by("-sequence").first()
        self.assertEqual(checkpoint.payload["completed_step_ids"], ["load-prepared"])
        self.assertEqual(checkpoint.payload["usage"]["tool_calls"], 1)
        self.assertEqual(checkpoint.payload["usage"]["llm_calls"], 0)
        stored_before_recovery = ChatResearchRun.objects.get(pk=run.run_id)
        self.assertEqual(stored_before_recovery.usage["tool_calls"], 1)
        self.assertEqual(stored_before_recovery.usage["llm_calls"], 1)

        original_checkpoint_payload = checkpoint.payload
        undercounted_checkpoint = dict(original_checkpoint_payload)
        undercounted_usage = dict(original_checkpoint_payload["usage"])
        undercounted_usage["tool_calls"] = 0
        undercounted_checkpoint["usage"] = undercounted_usage
        checkpoint.payload = undercounted_checkpoint
        checkpoint.save(update_fields=["payload"])
        with self.assertRaises(ResearchContractError):
            self.repository.resume_prepared_payload(
                # Resume still uses the last committed lease token from the
                # interrupted execution; it rejects forged history before promotion.
                self.repository._lease(stored_before_recovery, self.authority),
                self.authority, self.preparations, self.source, clock=lambda: NOW,
            )
        checkpoint.payload = original_checkpoint_payload
        checkpoint.save(update_fields=["payload"])

        original_run_usage = stored_before_recovery.usage
        forged_run_usage = dict(original_run_usage)
        forged_run_usage["llm_calls"] = 0
        stored_before_recovery.usage = forged_run_usage
        stored_before_recovery.save(update_fields=["usage"])
        with self.assertRaises(ResearchContractError):
            self.repository.resume_prepared_payload(
                self.repository._lease(stored_before_recovery, self.authority),
                self.authority, self.preparations, self.source, clock=lambda: NOW,
            )
        stored_before_recovery.usage = original_run_usage
        stored_before_recovery.save(update_fields=["usage"])

        original_allocation = final_attempt.allocated_usage
        forged_allocation = dict(original_allocation)
        forged_allocation["output_tokens"] += 1
        final_attempt.allocated_usage = forged_allocation
        final_attempt.save(update_fields=["allocated_usage"])
        with self.assertRaises(ResearchContractError):
            self.repository.resume_prepared_payload(
                self.repository._lease(stored_before_recovery, self.authority),
                self.authority, self.preparations, self.source, clock=lambda: NOW,
            )
        final_attempt.allocated_usage = original_allocation
        final_attempt.save(update_fields=["allocated_usage"])

        before_busy = ChatResearchRun.objects.get(pk=run.run_id)
        busy_usage = before_busy.usage
        busy_deadline = before_busy.deadline
        busy_lease_until = before_busy.lease_until
        busy_plan = before_busy.plan_payload
        reservation_amount = ResearchReservation.objects.get(run_id=run.run_id).amount
        busy_events = tuple(
            ResearchEvent.objects.filter(run_id=run.run_id).order_by("sequence")
            .values_list("sequence", "event_type", "payload")
        )
        self.assertIsNone(
            pipeline.execute(run.run_id, self.authority, clock=lambda: NOW + timedelta(seconds=31))
        )
        self.assertEqual(synthesizer.calls, 1)
        self.assertFalse(PublishedResearchArtifact.objects.filter(run_id=run.run_id).exists())
        self.assertEqual(ResearchStepAttempt.objects.filter(run_id=run.run_id).count(), 2)
        self.assertEqual(ResearchCheckpoint.objects.filter(run_id=run.run_id).count(), 1)
        busy_after = ChatResearchRun.objects.get(pk=run.run_id)
        self.assertEqual(busy_after.state, "running")
        self.assertEqual(busy_after.deadline, busy_deadline)
        self.assertEqual(busy_after.lease_until, busy_lease_until)
        self.assertEqual(busy_after.usage, busy_usage)
        self.assertEqual(busy_after.plan_payload, busy_plan)
        self.assertEqual(ResearchReservation.objects.get(run_id=run.run_id).amount, reservation_amount)
        self.assertEqual(
            tuple(ResearchEvent.objects.filter(run_id=run.run_id).order_by("sequence")
                  .values_list("sequence", "event_type", "payload")),
            busy_events,
        )

        recovery_now = NOW + timedelta(seconds=121)
        self.assertEqual(
            self.repository.recover_prepared(clock=lambda: recovery_now), [run.run_id],
        )
        recovered = ChatResearchRun.objects.get(pk=run.run_id)
        self.assertEqual(recovered.state, "queued")
        self.assertEqual(recovered.deadline, busy_deadline)
        self.assertEqual(recovered.usage, busy_usage)
        self.assertEqual(recovered.plan_payload, busy_plan)
        self.assertEqual(ResearchReservation.objects.get(run_id=run.run_id).amount, reservation_amount)
        self.assertIsNone(recovered.lease_until)

        result = pipeline.execute(run.run_id, self.authority, clock=lambda: recovery_now)
        self.assertIsNotNone(result)
        self.assertEqual(synthesizer.calls, 1)
        self.assertEqual(ResearchStepAttempt.objects.filter(run_id=run.run_id, step_id="load-prepared").count(), 1)
        self.assertEqual(ResearchStepAttempt.objects.filter(run_id=run.run_id, step_id="finalize").count(), 1)
        self.assertEqual(ResearchCheckpoint.objects.filter(run_id=run.run_id).count(), 2)
        self.assertEqual(PublishedResearchArtifact.objects.filter(run_id=run.run_id).count(), 1)
        final_run = ChatResearchRun.objects.get(pk=run.run_id)
        self.assertEqual(final_run.state, "completed")
        self.assertEqual(final_run.deadline, busy_deadline)
        self.assertEqual(final_run.usage["llm_calls"], 1)
        final_checkpoint = ResearchCheckpoint.objects.filter(run_id=run.run_id).order_by("-sequence").first()
        self.assertEqual(final_checkpoint.payload["completed_step_ids"], ["load-prepared", "finalize"])
        self.assertEqual(final_checkpoint.payload["usage"], final_run.usage)
        self.assertEqual(ResearchEvent.objects.filter(run_id=run.run_id, event_type="completed").count(), 1)
        self.assertEqual(ResearchUsageRecord.objects.filter(
            attempt__run_id=run.run_id, attempt__step_id="finalize").count(), 1)

    def test_finalizer_resolution_revalidates_the_durable_load_receipt(self):
        run, _ = self.admit()

        def corrupt_load_receipt(bundle, request, plan):
            load_attempt = ResearchStepAttempt.objects.get(
                run_id=run.run_id, step_id="load-prepared",
            )
            forged = dict(load_attempt.output_payload)
            forged["closed_evidence_hash"] = "f" * 64
            load_attempt.output_payload = forged
            load_attempt.save(update_fields=["output_payload"])

        pipeline, synthesizer = self.pipeline(
            PreparedSelectionTestDouble(on_finalize=corrupt_load_receipt)
        )
        with self.assertRaises(ResearchContractError):
            pipeline.execute(run.run_id, self.authority, clock=lambda: NOW)
        self.assertEqual(synthesizer.calls, 1)
        final_attempt = ResearchStepAttempt.objects.get(run_id=run.run_id, step_id="finalize")
        self.assertEqual(final_attempt.cost_outcome, "confirmed")
        self.assertEqual(final_attempt.actual_cost, Decimal("0"))
        self.assertEqual(final_attempt.actual_usage["llm_calls"], 1)
        self.assertIsNone(final_attempt.output_payload)
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt=final_attempt).count(), 1)
        self.assertFalse(PublishedResearchArtifact.objects.filter(run_id=run.run_id).exists())

    def test_wrong_receipt_run_attempt_and_binding_are_rejected_on_resume(self):
        run, _ = self.admit()
        captured = {}
        original_checkpoint = self.repository.checkpoint_prepared

        def final_checkpoint_then_crash(lease, authority, completed, preparation_repository, source, *, clock):
            result = original_checkpoint(
                lease, authority, completed, preparation_repository, source, clock=clock
            )
            if set(completed) == {"load-prepared", "finalize"}:
                captured["lease"] = lease
                raise SimulatedProcessCrash("checkpoint committed; publish not started")
            return result

        pipeline, synthesizer = self.pipeline()
        with patch.object(self.repository, "checkpoint_prepared", side_effect=final_checkpoint_then_crash):
            with self.assertRaises(SimulatedProcessCrash):
                pipeline.execute(run.run_id, self.authority, clock=lambda: NOW)
        self.assertEqual(synthesizer.calls, 1)
        attempt = ResearchStepAttempt.objects.get(run_id=run.run_id, step_id="finalize")
        original = attempt.output_payload
        mutations = []
        wrong_run = dict(original)
        wrong_run["run_id"] = str(uuid4())
        mutations.append(wrong_run)
        wrong_attempt = dict(original)
        wrong_attempt["attempt_id"] = str(uuid4())
        mutations.append(wrong_attempt)
        wrong_binding = dict(original)
        binding = PreparationBinding.from_dict(wrong_binding["preparation_binding"])
        forged_binding = replace(binding, source_policy_hash="c" * 64)
        wrong_binding["preparation_binding"] = forged_binding.to_dict()
        wrong_binding["binding_hash"] = forged_binding.binding_hash
        mutations.append(wrong_binding)

        for mutation in mutations:
            with self.subTest(mutation=mutation):
                attempt.output_payload = mutation
                attempt.save(update_fields=["output_payload"])
                with self.assertRaises(ResearchContractError):
                    self.repository.resume_prepared_payload(
                        captured["lease"], self.authority, self.preparations, self.source,
                        clock=lambda: NOW,
                    )
        attempt.output_payload = original
        attempt.save(update_fields=["output_payload"])

        load_attempt = ResearchStepAttempt.objects.get(run_id=run.run_id, step_id="load-prepared")
        original_load = load_attempt.output_payload
        load_receipt = ResearchClosedReceipt.from_dict(original_load)
        self.assertTrue(load_receipt.evidence)
        first = load_receipt.evidence[0]
        forged_first = replace(
            first,
            observation=replace(first.observation, text=first.observation.text + " forged"),
        )
        forged_evidence = (forged_first, *load_receipt.evidence[1:])
        forged_load = replace(
            load_receipt,
            evidence=forged_evidence,
            closed_evidence_hash=canonical_closed_evidence_hash(forged_evidence),
        ).to_dict()
        latest_checkpoint = ResearchCheckpoint.objects.filter(run_id=run.run_id).order_by("-sequence").first()
        original_checkpoint_outputs = latest_checkpoint.output_payload
        forged_checkpoint_outputs = [forged_load, *original_checkpoint_outputs[1:]]
        load_attempt.output_payload = forged_load
        load_attempt.save(update_fields=["output_payload"])
        latest_checkpoint.output_payload = forged_checkpoint_outputs
        latest_checkpoint.save(update_fields=["output_payload"])
        try:
            with self.assertRaises(ResearchContractError):
                self.repository.resume_prepared_payload(
                    captured["lease"], self.authority, self.preparations, self.source,
                    clock=lambda: NOW,
                )
        finally:
            load_attempt.output_payload = original_load
            load_attempt.save(update_fields=["output_payload"])
            latest_checkpoint.output_payload = original_checkpoint_outputs
            latest_checkpoint.save(update_fields=["output_payload"])

    def test_known_late_usage_survives_identity_revocation_without_output(self):
        run, _ = self.admit()

        def deactivate_user(bundle, request, plan):
            get_user_model().objects.filter(pk=1).update(is_active=False)

        pipeline, synthesizer = self.pipeline(PreparedSelectionTestDouble(on_finalize=deactivate_user))
        with self.assertRaises(ResearchContractError):
            pipeline.execute(run.run_id, self.authority, clock=lambda: NOW)
        self.assertEqual(synthesizer.calls, 1)
        final_attempt = ResearchStepAttempt.objects.get(run_id=run.run_id, step_id="finalize")
        self.assertEqual(final_attempt.cost_outcome, "confirmed")
        self.assertIsNotNone(final_attempt.actual_cost)
        self.assertEqual(final_attempt.actual_usage["llm_calls"], 1)
        self.assertIsNone(final_attempt.output_payload)
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt=final_attempt).count(), 1)
        self.assertFalse(PublishedResearchArtifact.objects.filter(run_id=run.run_id).exists())
        self.assertEqual(ResearchStepAttempt.objects.filter(run_id=run.run_id, step_id="finalize").count(), 1)

    def test_known_late_usage_survives_source_revocation_without_output(self):
        run, _ = self.admit()

        def revoke_source(bundle, request, plan):
            self.warehouse.data[0]["is_active"] = False

        pipeline, synthesizer = self.pipeline(PreparedSelectionTestDouble(on_finalize=revoke_source))
        with self.assertRaises(ResearchContractError):
            pipeline.execute(run.run_id, self.authority, clock=lambda: NOW)
        self.assertEqual(synthesizer.calls, 1)
        attempt = ResearchStepAttempt.objects.get(run_id=run.run_id, step_id="finalize")
        self.assertEqual(attempt.cost_outcome, "confirmed")
        self.assertEqual(attempt.actual_cost, Decimal("0"))
        self.assertEqual(attempt.actual_usage["llm_calls"], 1)
        self.assertIsNone(attempt.output_payload)
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt=attempt).count(), 1)
        self.assertFalse(PublishedResearchArtifact.objects.filter(run_id=run.run_id).exists())

    def test_cancel_during_finalization_keeps_known_economics_and_suppresses_output(self):
        run, _ = self.admit()

        def cancel_during_model(bundle, request, plan):
            self.repository.cancel(run.run_id, self.authority)

        pipeline, synthesizer = self.pipeline(
            PreparedSelectionTestDouble(on_finalize=cancel_during_model)
        )
        with self.assertRaises(ResearchContractError):
            pipeline.execute(run.run_id, self.authority, clock=lambda: NOW)
        self.assertEqual(synthesizer.calls, 1)
        stored = ChatResearchRun.objects.get(pk=run.run_id)
        self.assertTrue(stored.cancel_requested)
        attempt = ResearchStepAttempt.objects.get(run_id=run.run_id, step_id="finalize")
        self.assertEqual(attempt.cost_outcome, "confirmed")
        self.assertEqual(attempt.actual_cost, Decimal("0"))
        self.assertEqual(attempt.actual_usage["llm_calls"], 1)
        self.assertIsNone(attempt.output_payload)
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt=attempt).count(), 1)
        self.assertFalse(PublishedResearchArtifact.objects.filter(run_id=run.run_id).exists())

    def test_unknown_dispatched_finalizer_cost_stays_held_and_is_not_retried(self):
        run, _ = self.admit()
        pipeline, synthesizer = self.pipeline(PreparedSelectionTestDouble())
        original_resolve = self.repository.resolve_prepared_attempt

        def lose_final_receipt(lease, authority, attempt_id, *args, **kwargs):
            attempt = ResearchStepAttempt.objects.get(pk=attempt_id, run_id=lease.run_id)
            if attempt.step_id == "finalize":
                raise SimulatedProcessCrash("model returned, receipt commit was lost")
            return original_resolve(lease, authority, attempt_id, *args, **kwargs)

        with patch.object(self.repository, "resolve_prepared_attempt", side_effect=lose_final_receipt):
            with self.assertRaises(SimulatedProcessCrash):
                pipeline.execute(run.run_id, self.authority, clock=lambda: NOW)
        self.assertEqual(synthesizer.calls, 1)
        final_attempt = ResearchStepAttempt.objects.get(run_id=run.run_id, step_id="finalize")
        self.assertIn(final_attempt.cost_outcome, {"in_flight", "unknown"})
        self.assertIsNone(final_attempt.actual_cost)

        pending = self.repository.settle(run.run_id, self.authority)
        self.assertGreater(pending.pending_hold, Decimal("0"))
        self.assertIsNone(pending.refundable_amount)
        self.assertFalse(ResearchSettlement.objects.filter(reservation__run_id=run.run_id).exists())

        with patch.object(self.preparations, "read", wraps=self.preparations.read) as fresh_read:
            changes = self.repository.recover_prepared(
                clock=lambda: NOW + timedelta(seconds=121),
            )
        self.assertIn(str(run.run_id), changes)
        fresh_read.assert_not_called()
        final_attempt.refresh_from_db()
        self.assertEqual(final_attempt.state, "abandoned")
        self.assertEqual(final_attempt.cost_outcome, "unknown")
        with self.assertRaises(ResearchContractError):
            pipeline.execute(run.run_id, self.authority, clock=lambda: NOW + timedelta(seconds=121))
        self.assertEqual(synthesizer.calls, 1)
        self.assertEqual(ResearchStepAttempt.objects.filter(run_id=run.run_id, step_id="finalize").count(), 1)
        held = self.repository.settle(run.run_id, self.authority)
        self.assertGreater(held.pending_hold, Decimal("0"))
        self.assertIsNone(held.refundable_amount)

    def test_prepared_recovery_reconciles_only_v2_and_keeps_unknown_usage_held(self):
        legacy_request = make_request()
        legacy_plan = make_plan(
            budget=make_budget(deadline=NOW + timedelta(hours=1)),
            request_hash=canonical_request_hash(legacy_request),
        )
        legacy_run, duplicate = ResearchRepository().admit(
            legacy_request, legacy_plan, self.authority, allowance=Decimal("10"),
            pending_limit=10, now=NOW,
        )
        self.assertFalse(duplicate)
        legacy_lease = ResearchRepository().acquire(
            legacy_run.run_id, self.authority, now=NOW,
        )
        self.assertIsNotNone(legacy_lease)

        prepared_run, _ = self.admit()
        lease = self.repository.acquire_prepared(
            prepared_run.run_id, self.authority, self.preparations, self.source,
            clock=lambda: NOW,
        )
        attempt_id = self.repository.prepare_prepared_attempt(
            lease, self.authority, "load-prepared", self.preparations, self.source,
            allowance=Decimal("1"), allocated_usage=ResearchUsage(tool_calls=1),
            clock=lambda: NOW,
        )
        self.repository.mark_prepared_dispatched(
            lease, self.authority, attempt_id, self.preparations, self.source,
            clock=lambda: NOW,
        )

        def row_image(run_id):
            row = ChatResearchRun.objects.get(pk=run_id)
            reservation = ResearchReservation.objects.get(run_id=run_id)
            events = tuple(ResearchEvent.objects.filter(run_id=run_id).order_by("sequence")
                           .values_list("sequence", "event_type", "payload"))
            outbox = tuple(ResearchOutbox.objects.filter(run_id=run_id).order_by("generation")
                           .values_list("generation", "delivered_at"))
            return row, reservation.amount, events, outbox

        legacy_before, legacy_amount, legacy_events, legacy_outbox = row_image(legacy_run.run_id)
        prepared_before, prepared_amount, _, prepared_outbox = row_image(prepared_run.run_id)
        owner_id = ResearchOwner.objects.get(
            tenant_id=self.authority.tenant_id,
            principal_id=self.authority.principal_id,
        ).pk
        owner_locked = Event()
        release_owner = Event()
        recovery_started = Event()
        clock_sampled = Event()
        recovery_time = [NOW]

        def hold_owner_lock():
            close_old_connections()
            try:
                with transaction.atomic():
                    ResearchOwner.objects.select_for_update().get(pk=owner_id)
                    owner_locked.set()
                    if not release_owner.wait(timeout=15):
                        raise AssertionError("test owner-lock release timed out")
            finally:
                close_old_connections()

        def sample_recovery_clock():
            clock_sampled.set()
            return recovery_time[0]

        def recover_in_another_connection():
            close_old_connections()
            try:
                recovery_started.set()
                return self.repository.recover_prepared(clock=sample_recovery_clock)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            owner_future = pool.submit(hold_owner_lock)
            try:
                self.assertTrue(owner_locked.wait(timeout=10))
                with patch.object(self.preparations, "read", wraps=self.preparations.read) as fresh_read:
                    recovery_future = pool.submit(recover_in_another_connection)
                    self.assertTrue(recovery_started.wait(timeout=5))
                    with self.assertRaises(FutureTimeoutError):
                        recovery_future.result(timeout=0.25)
                    self.assertFalse(clock_sampled.is_set())
                    recovery_time[0] = NOW + timedelta(seconds=121)
                    release_owner.set()
                    changes = recovery_future.result(timeout=10)
                    fresh_read.assert_not_called()
                owner_future.result(timeout=10)
            finally:
                release_owner.set()
        self.assertIn(str(prepared_run.run_id), {str(item) for item in changes})
        self.assertNotIn(str(legacy_run.run_id), {str(item) for item in changes})

        legacy_after, legacy_amount_after, legacy_events_after, legacy_outbox_after = row_image(
            legacy_run.run_id
        )
        self.assertEqual(legacy_after.state, legacy_before.state)
        self.assertEqual(legacy_after.lease_epoch, legacy_before.lease_epoch)
        self.assertEqual(legacy_after.lease_until, legacy_before.lease_until)
        self.assertEqual(legacy_after.recovery_count, legacy_before.recovery_count)
        self.assertEqual(legacy_after.deadline, legacy_before.deadline)
        self.assertEqual(legacy_after.usage, legacy_before.usage)
        self.assertEqual(legacy_amount_after, legacy_amount)
        self.assertEqual(legacy_events_after, legacy_events)
        self.assertEqual(legacy_outbox_after, legacy_outbox)

        prepared_after, prepared_amount_after, prepared_events, prepared_outbox_after = row_image(
            prepared_run.run_id
        )
        self.assertEqual(prepared_after.state, "queued")
        self.assertGreater(prepared_after.lease_epoch, prepared_before.lease_epoch)
        self.assertIsNone(prepared_after.lease_until)
        self.assertEqual(prepared_after.recovery_count, prepared_before.recovery_count + 1)
        self.assertEqual(prepared_after.deadline, prepared_before.deadline)
        self.assertEqual(prepared_after.usage, prepared_before.usage)
        self.assertEqual(prepared_amount_after, prepared_amount)
        self.assertEqual(prepared_outbox_after[:-1], prepared_outbox)
        self.assertEqual(prepared_outbox_after[-1][0], 1)
        self.assertEqual(
            [event_type for _sequence, event_type, _payload in prepared_events].count("recovery"),
            1,
        )
        attempt = ResearchStepAttempt.objects.get(pk=attempt_id, run_id=prepared_run.run_id)
        self.assertEqual(attempt.state, "abandoned")
        self.assertEqual(attempt.cost_outcome, "unknown")
        self.assertIsNone(attempt.actual_cost)
        self.assertIsNone(attempt.output_payload)
        self.assertEqual(ResearchUsageRecord.objects.filter(attempt=attempt).count(), 0)
        self.assertEqual(ResearchStepAttempt.objects.filter(run_id=prepared_run.run_id).count(), 1)

    def test_cross_owner_cannot_read_a_completed_prepared_artifact(self):
        run, _ = self.admit()
        pipeline, _ = self.pipeline()
        pipeline.execute(run.run_id, self.authority, clock=lambda: NOW)
        other_user = get_user_model().objects.create_user(pk=2, username="other-prepared-owner")
        from ai_chat.domain.research_execution import ResearchAuthority
        other = ResearchAuthority(f"user:{other_user.pk}", str(other_user.pk), 1, 1, True)
        self.repository.provision_owner(other)
        with self.assertRaises(ResearchContractError):
            self.repository.read_prepared_artifact(
                run.run_id, other, self.preparations, self.source, clock=lambda: NOW,
            )
        self.assertEqual(PublishedResearchArtifact.objects.filter(run_id=run.run_id).count(), 1)

    def test_two_connections_racing_prepared_admission_create_one_reservation(self):
        barrier = Barrier(2)

        def invoke():
            close_old_connections()
            try:
                source_authority, _, source = source_for(rows_for(("dividends_paid",), ("SSI",)))
                barrier.wait(timeout=10)
                repository = ResearchPreparedRepository(test_double_allowed=True)
                return repository.admit_prepared(
                    self.job_request, source_authority, ResearchPreparationRepository(), source,
                    allowance=Decimal("2"), pending_limit=10, clock=lambda: NOW,
                )
            except ResearchContractError as exc:
                return exc.code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _index: invoke(), range(2)))
        self.assertTrue(all(isinstance(item, tuple) for item in results), results)
        self.assertEqual(sorted(item[1] for item in results), [False, True])
        self.assertEqual(len({item[0].run_id for item in results}), 1)
        self.assertEqual(ChatResearchRun.objects.count(), 1)
        self.assertEqual(ResearchReservation.objects.count(), 1)
        self.assertEqual(ResearchOutbox.objects.count(), 1)

    def test_concurrent_cancel_and_lease_acquisition_fence_late_execution(self):
        run, _ = self.admit()
        barrier = Barrier(2)

        def acquire():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return ResearchPreparedRepository(test_double_allowed=True).acquire_prepared(
                    run.run_id, self.authority, ResearchPreparationRepository(), self.source,
                    clock=lambda: NOW,
                )
            except ResearchContractError as exc:
                return exc.code
            finally:
                close_old_connections()

        def cancel():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return ResearchPreparedRepository(test_double_allowed=True).cancel(
                    run.run_id, self.authority,
                )
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            lease_future = pool.submit(acquire)
            cancel_future = pool.submit(cancel)
            lease = lease_future.result(timeout=20)
            cancel_result = cancel_future.result(timeout=20)
        self.assertTrue(cancel_result.cancel_requested)
        stored = ChatResearchRun.objects.get(pk=run.run_id)
        self.assertTrue(stored.cancel_requested)
        if lease is not None and not isinstance(lease, str):
            with self.assertRaises(ResearchContractError):
                self.repository.prepare_prepared_attempt(
                    lease, self.authority, "load-prepared", self.preparations, self.source,
                    allowance=Decimal("1"), allocated_usage=ResearchUsage(tool_calls=1),
                    clock=lambda: NOW,
                )
        pipeline, synthesizer = self.pipeline()
        self.assertIsNone(pipeline.execute(run.run_id, self.authority, clock=lambda: NOW))
        self.assertEqual(synthesizer.calls, 0)
        with patch.object(self.preparations, "read", wraps=self.preparations.read) as fresh_read:
            changes = self.repository.recover_prepared(clock=lambda: NOW)
        self.assertIn(str(run.run_id), changes)
        fresh_read.assert_not_called()
        stored.refresh_from_db()
        self.assertEqual(stored.state, "cancelled")
        self.assertTrue(stored.cancel_requested)
        self.assertFalse(ResearchStepAttempt.objects.filter(run_id=run.run_id).exists())
        self.assertFalse(PublishedResearchArtifact.objects.filter(run_id=run.run_id).exists())
