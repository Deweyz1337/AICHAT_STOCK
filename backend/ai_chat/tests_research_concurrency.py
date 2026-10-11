"""Real PostgreSQL row-lock tests. SQLite skips cannot certify this gate."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
import os
import subprocess
import sys
from unittest import skipUnless
from unittest.mock import patch
from unittest import SkipTest
from django.apps import apps

if not apps.is_installed("ai_chat.research_store"):
    raise SkipTest("R4 concurrency tests require config.settings_research_test")

from django.db import close_old_connections, connection
from django.test import TransactionTestCase

from ai_chat.domain.research_contracts import ResearchContractError, ResearchUsage
from ai_chat.infrastructure.research_repository import ResearchRepository
from ai_chat.research_store.models import ChatResearchRun, PublishedResearchArtifact, ResearchReservation, ResearchSettlement, ResearchStepAttempt
from ai_chat.tests_research_repository import ResearchRepositoryTests
from ai_chat.tests_research_lifecycle import NOW


@skipUnless(connection.vendor == "postgresql", "Requires isolated PostgreSQL")
class ResearchPostgresConcurrencyTests(TransactionTestCase):
    setUp = ResearchRepositoryTests.setUp
    admit = ResearchRepositoryTests.admit

    def race(self, callbacks):
        barrier = Barrier(len(callbacks))
        def invoke(callback):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    return callback(ResearchRepository())
                except ResearchContractError as exc:
                    return exc.code
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=len(callbacks)) as pool:
            return list(pool.map(invoke, callbacks))

    def test_concurrent_same_key_has_one_run_reservation_and_duplicate(self):
        callback = lambda repo: repo.admit(self.request, self.plan, self.authority,
                                          allowance=Decimal("10"), pending_limit=1, now=NOW)
        result = self.race([callback, callback])
        self.assertEqual(ChatResearchRun.objects.count(), 1)
        self.assertEqual(ResearchReservation.objects.count(), 1)
        self.assertEqual(sorted(item[1] for item in result), [False, True])

    def test_owner_lock_prevents_pending_quota_race(self):
        requests = [replace(self.request, idempotency_key=f"key-{index}") for index in range(2)]
        result = self.race([lambda repo, request=request: repo.admit(request, self.plan, self.authority,
            allowance=Decimal("10"), pending_limit=1, now=NOW) for request in requests])
        self.assertEqual(sum(item == "pending_quota" for item in result), 1)
        self.assertEqual(ChatResearchRun.objects.count(), 1)

    def test_concurrent_delivery_has_one_active_lease(self):
        run, _ = self.admit()
        result = self.race([lambda repo: repo.acquire(run.run_id, self.authority, now=NOW)] * 2)
        self.assertEqual(sum(item is None for item in result), 1)
        self.assertEqual(ChatResearchRun.objects.get().lease_epoch, 1)

    def test_concurrent_attempt_has_one_active_record(self):
        run, _ = self.admit()
        lease = self.repository.acquire(run.run_id, self.authority, now=NOW)
        callback = lambda repo: repo.prepare_attempt(lease, self.authority, "retrieve", allowance=Decimal("1"),
                                                     allocated_usage=ResearchUsage(tool_calls=1), now=NOW)
        result = self.race([callback, callback])
        self.assertEqual(result.count("attempt_active"), 1)
        self.assertEqual(ResearchStepAttempt.objects.count(), 1)

    def ready_artifact(self):
        run, _ = self.admit()
        captured = {}
        def intercept(lease, authority, artifact, source_authority, **kwargs):
            captured.update(lease=lease, artifact=artifact)
            return "not-published"
        with patch.object(self.repository, "publish", side_effect=intercept):
            self.pipeline.execute(run.run_id, self.authority, (self.requirement,), clock=lambda: NOW)
        return run, captured

    def test_publish_and_settlement_races_have_one_business_effect(self):
        run, captured = self.ready_artifact()
        callback = lambda repo: repo.publish(captured["lease"], self.authority, captured["artifact"], self.source,
                                             now=NOW, fixture_allowed=True)
        result = self.race([callback, callback])
        self.assertEqual(result[0], result[1])
        self.assertEqual(PublishedResearchArtifact.objects.count(), 1)
        self.race([lambda repo: repo.settle(run.run_id, self.authority)] * 2)
        self.assertEqual(ResearchSettlement.objects.count(), 1)

    def test_cancel_commit_fences_publication_even_with_valid_old_token(self):
        run, captured = self.ready_artifact()
        self.repository.cancel(run.run_id, self.authority)
        with self.assertRaises(ResearchContractError):
            self.repository.publish(captured["lease"], self.authority, captured["artifact"], self.source,
                                     now=NOW, fixture_allowed=True)
        self.assertFalse(PublishedResearchArtifact.objects.exists())

    def crash_process(self, run_id, *, after_receipt=False):
        environment = dict(os.environ, DJANGO_SETTINGS_MODULE="config.settings_research_test", R4_TEST_PG_DB="test_r4_isolated")
        code = '''
import os, sys, django
django.setup()
from decimal import Decimal
from ai_chat.infrastructure.research_repository import ResearchRepository
from ai_chat.research_store.models import ChatResearchRun
from ai_chat.domain.research_contracts import ResearchUsage
from ai_chat.tests_research_evidence import evidence_fixture
from ai_chat.application.research.evidence import admit_observation
from ai_chat.infrastructure.research_fixture import FixtureResearchSourceAuthority
from ai_chat.tests_research_lifecycle import NOW
from ai_chat.domain.research_contracts import ResearchRequest
repo = ResearchRepository()
run = ChatResearchRun.objects.select_related("owner").get(pk=sys.argv[1])
authority = repo._authority(run.owner)
lease = repo.acquire(str(run.pk), authority, now=NOW, ttl_seconds=1)
attempt = repo.prepare_attempt(lease, authority, "retrieve", allowance=Decimal("1"), allocated_usage=ResearchUsage(tool_calls=1), now=NOW)
repo.mark_dispatched(lease, authority, attempt, now=NOW)
if sys.argv[2] == "receipt":
    _, requirement, candidate, grant = evidence_fixture(authority)
    source = FixtureResearchSourceAuthority((grant,))
    accepted = admit_observation(candidate, requirement, ResearchRequest.from_dict(run.request_payload), authority, source, now=NOW, fixture_allowed=True)
    repo.resolve_attempt(str(run.pk), authority, attempt, outcome="confirmed", actual_cost=Decimal("0"), actual_usage=ResearchUsage(tool_calls=1), output={"evidence":[accepted.to_dict()]}, now=NOW)
os._exit(23)
'''
        result = subprocess.run([sys.executable, "-c", code, run_id, "receipt" if after_receipt else "in_flight"],
            env=environment, capture_output=True, text=True, timeout=20,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        self.assertEqual(result.returncode, 23, result.stderr)

    def test_actual_process_loss_keeps_unknown_cost_hold(self):
        run, _ = self.admit()
        self.crash_process(run.run_id)
        self.repository.cancel(run.run_id, self.authority)
        self.repository.recover(now=NOW + timedelta(seconds=2))
        result = self.repository.settle(run.run_id, self.authority)
        self.assertEqual(result.pending_hold, Decimal("1"))
        self.assertIsNone(result.refundable_amount)
        self.assertFalse(ResearchSettlement.objects.exists())

    def test_actual_process_loss_after_receipt_resumes_without_duplicate_retrieval(self):
        run, _ = self.admit()
        self.crash_process(run.run_id, after_receipt=True)
        self.repository.recover(now=NOW + timedelta(seconds=2))
        self.pipeline.execute(run.run_id, self.authority, (self.requirement,), clock=lambda: NOW + timedelta(seconds=2))
        self.assertEqual(ResearchStepAttempt.objects.filter(step_id="retrieve").count(), 1)
        self.assertEqual(PublishedResearchArtifact.objects.count(), 1)
