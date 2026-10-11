"""Real disposable Redis delivery tests; no mock broker readiness claims."""
import os
import time
import uuid
from unittest import skipUnless
from unittest import SkipTest
from django.apps import apps

if not apps.is_installed("ai_chat.research_store"):
    raise SkipTest("R4 transport tests require config.settings_research_test")

from django.test import TestCase, override_settings
from django.core.management import call_command
from django.utils import timezone
from io import StringIO
from redis import Redis

from ai_chat.infrastructure.research_transport import RedisResearchTransport
from ai_chat.research_store.models import ResearchOutbox
from ai_chat.tests_research_repository import ResearchRepositoryTests
from ai_chat.tests_research_lifecycle import NOW
from ai_chat.tests_research_contracts import make_request
from ai_chat.application.research.local_fixture import compile_fixture, FIXTURE_QUESTION
from ai_chat.research_store.models import ChatResearchRun, PublishedResearchArtifact
from decimal import Decimal


@skipUnless(os.environ.get("R4_TEST_REDIS_PORT"), "Requires disposable Redis")
class ResearchRedisTests(TestCase):
    admit = ResearchRepositoryTests.admit

    def setUp(self):
        ResearchRepositoryTests.setUp(self)
        self.redis = Redis(host="127.0.0.1", port=int(os.environ["R4_TEST_REDIS_PORT"]), decode_responses=True)
        self.transport = RedisResearchTransport(self.redis, namespace="r4:test:" + uuid.uuid4().hex)

    def tearDown(self):
        self.redis.delete(self.transport.stream)
        self.redis.close()

    def test_real_enqueue_consume_ack(self):
        run, _ = self.admit()
        self.assertEqual(self.repository.dispatch_outbox(self.transport, now=NOW), 1)
        entry_id, fields = self.transport.receive("worker-a")
        self.assertEqual(fields["run_id"], run.run_id)
        self.assertEqual(self.transport.acknowledge(entry_id), 1)
        self.assertIsNone(self.transport.receive("worker-a"))

    def test_worker_loss_reclaims_unacknowledged_delivery(self):
        run, _ = self.admit()
        self.repository.dispatch_outbox(self.transport, now=NOW)
        first_id, _ = self.transport.receive("lost-worker")
        time.sleep(0.02)
        recovered_id, fields = self.transport.receive("recovery-worker", reclaim_idle_ms=1)
        self.assertEqual(first_id, recovered_id)
        self.assertEqual(fields["run_id"], run.run_id)
        self.transport.acknowledge(recovered_id)

    def test_broker_success_db_ack_crash_redelivers_without_second_lease(self):
        run, _ = self.admit()
        transport = self.transport
        class CrashAfterBroker:
            def enqueue(self, run_id, *, message_id):
                transport.enqueue(run_id, message_id=message_id)
                raise RuntimeError("Injected DB/ack boundary failure")
        with self.assertRaises(RuntimeError):
            self.repository.dispatch_outbox(CrashAfterBroker(), now=NOW)
        self.assertIsNone(ResearchOutbox.objects.get().delivered_at)
        self.repository.dispatch_outbox(self.transport, now=NOW)
        self.assertEqual(self.redis.xlen(self.transport.stream), 2)
        first_id, fields = self.transport.receive("worker-a")
        self.assertIsNotNone(self.repository.acquire(fields["run_id"], self.authority, now=NOW))
        self.transport.acknowledge(first_id)
        second_id, fields = self.transport.receive("worker-b")
        self.assertIsNone(self.repository.acquire(fields["run_id"], self.authority, now=NOW))
        self.transport.acknowledge(second_id)

    @override_settings(RESEARCH_ENABLED=True, RESEARCH_FIXTURE_MODE=True)
    def test_actual_worker_consumes_outbox_via_dedicated_redis(self):
        request = make_request(entity_ids=("DEMO",), question=FIXTURE_QUESTION)
        run, _ = self.repository.admit(request, compile_fixture(request, now=timezone.now()), self.authority,
            allowance=Decimal("10"), pending_limit=2, now=timezone.now())
        call_command("research_fixture_worker", redis_port=int(os.environ["R4_TEST_REDIS_PORT"]),
                     queue_namespace=self.transport.stream.removesuffix(":dispatch"), stdout=StringIO())
        self.assertEqual(ChatResearchRun.objects.get(pk=run.run_id).state, "completed")
        self.assertEqual(PublishedResearchArtifact.objects.count(), 1)
        self.assertEqual(self.redis.xpending(self.transport.stream, self.transport.group)["pending"], 0)
