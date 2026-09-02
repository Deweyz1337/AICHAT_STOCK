from __future__ import annotations

from unittest.mock import patch

from django.test import TestCase, override_settings

from ai_chat.domain.contracts import Answer, AuthorizationContext, TurnRequest
from ai_chat.infrastructure.repository import ChatTurnRepository
from ai_chat.models import ChatEvent, ChatTurn
from ai_chat.tasks import execute_chat_turn_task


@override_settings(
    AI_CHAT_V2_ENABLED=True,
    AI_CHAT_V2_ASYNC_EXECUTION=True,
)
class AsyncQueueRecoveryTests(TestCase):
    def setUp(self):
        # The bootstrap endpoint issues the signed guest binding required by
        # all owner-scoped turn endpoints.
        self.client.get("/api/v2/ai/chat/capabilities")

    @patch("ai_chat.tasks.enqueue_chat_turn")
    def test_idempotent_replay_republishes_an_existing_pending_turn(self, enqueue):
        first = self.client.post(
            "/api/v2/ai/chat/turns",
            {"text": "P/E là gì?", "idempotency_key": "requeue-on-replay"},
            content_type="application/json",
        )
        self.assertEqual(first.status_code, 202)
        turn_id = first.json()["turn_id"]
        self.assertEqual(ChatTurn.objects.get(id=turn_id).status, ChatTurn.Status.QUEUED)
        enqueue.reset_mock()

        replay = self.client.post(
            "/api/v2/ai/chat/turns",
            {"text": "P/E là gì?", "idempotency_key": "requeue-on-replay"},
            content_type="application/json",
        )

        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json()["turn_id"], turn_id)
        enqueue.assert_called_once_with(turn_id)

    @patch("ai_chat.tasks.enqueue_chat_turn", side_effect=RuntimeError("broker down"))
    def test_replay_queue_failure_does_not_terminally_fail_pending_turn(self, enqueue):
        with patch("ai_chat.tasks.enqueue_chat_turn") as first_enqueue:
            created = self.client.post(
                "/api/v2/ai/chat/turns",
                {"text": "P/E là gì?", "idempotency_key": "requeue-outage"},
                content_type="application/json",
            )
            self.assertEqual(created.status_code, 202)
            first_enqueue.assert_called_once()

        replay = self.client.post(
            "/api/v2/ai/chat/turns",
            {"text": "P/E là gì?", "idempotency_key": "requeue-outage"},
            content_type="application/json",
        )

        self.assertEqual(replay.status_code, 503)
        self.assertEqual(replay.json()["error"]["code"], "QUEUE_UNAVAILABLE")
        self.assertEqual(
            ChatTurn.objects.get(id=created.json()["turn_id"]).status,
            ChatTurn.Status.QUEUED,
        )
        enqueue.assert_called_once_with(created.json()["turn_id"])

    @patch(
        "ai_chat.tasks.enqueue_chat_turn",
        side_effect=(RuntimeError("broker down"), None),
    )
    def test_first_queue_failure_stays_queued_and_same_key_can_retry(self, enqueue):
        first = self.client.post(
            "/api/v2/ai/chat/turns",
            {"text": "P/E là gì?", "idempotency_key": "first-queue-outage"},
            content_type="application/json",
        )

        self.assertEqual(first.status_code, 503)
        self.assertEqual(first.json()["error"]["code"], "QUEUE_UNAVAILABLE")
        self.assertTrue(first.json()["error"]["retryable"])
        self.assertEqual(first.json()["status"], ChatTurn.Status.QUEUED)
        self.assertTrue(first.json()["conversation_id"])
        self.assertEqual(first.json()["input_text"], "P/E là gì?")
        self.assertTrue(first.json()["events_url"].endswith("/events"))
        turn = ChatTurn.objects.get(id=first.json()["turn_id"])
        self.assertEqual(turn.status, ChatTurn.Status.QUEUED)
        self.assertEqual(turn.error_code, "")

        replay = self.client.post(
            "/api/v2/ai/chat/turns",
            {"text": "P/E là gì?", "idempotency_key": "first-queue-outage"},
            content_type="application/json",
        )

        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json()["turn_id"], str(turn.id))
        self.assertEqual(enqueue.call_count, 2)
        self.assertEqual(enqueue.call_args_list[0].args, (str(turn.id),))
        self.assertEqual(enqueue.call_args_list[1].args, (str(turn.id),))

    @patch("ai_chat.tasks.enqueue_chat_turn")
    def test_async_event_endpoint_does_not_execute_inline(self, enqueue):
        created = self.client.post(
            "/api/v2/ai/chat/turns",
            {"text": "P/E là gì?", "idempotency_key": "no-inline-events"},
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 202)

        with patch("ai_chat.views._service") as service:
            response = self.client.get(created.json()["events_url"])

        self.assertEqual(response.status_code, 200)
        service.assert_not_called()
        enqueue.assert_called_once_with(created.json()["turn_id"])


class _PublishingService:
    def __init__(self):
        self.repository = ChatTurnRepository()
        self.calls = 0

    def run(self, auth, turn):
        self.calls += 1
        turn, claimed = self.repository.mark_running(turn)
        if not claimed:
            return turn
        return self.repository.publish(
            turn,
            Answer(
                state="full",
                text="deterministic worker answer",
                capability_id="financial_fact",
            ),
        )


@override_settings(
    AI_CHAT_V2_ENABLED=True,
    AI_CHAT_V2_ASYNC_EXECUTION=True,
    AI_CHAT_WORKER_ENABLED=True,
)
class AsyncWorkerTaskTests(TestCase):
    def _queued_turn(self, key: str) -> ChatTurn:
        repository = ChatTurnRepository()
        turn, created = repository.get_or_create(
            AuthorizationContext("public", f"guest:{key}"),
            TurnRequest(text="P/E là gì?", idempotency_key=key),
        )
        self.assertTrue(created)
        return repository.mark_queued(turn)

    @patch("ai_chat.tasks.DjangoCacheAdmission")
    @patch("ai_chat.tasks.build_chat_service")
    def test_worker_executes_queued_turn_and_persists_event_ledger(self, build_service, admission_cls):
        turn = self._queued_turn("worker-completes")
        service = _PublishingService()
        build_service.return_value = service
        admission = admission_cls.return_value
        admission.acquire.return_value = "lease-token"

        result = execute_chat_turn_task.run(str(turn.id))

        self.assertEqual(result["status"], ChatTurn.Status.COMPLETED)
        self.assertEqual(service.calls, 1)
        self.assertEqual(ChatTurn.objects.get(id=turn.id).status, ChatTurn.Status.COMPLETED)
        self.assertEqual(
            list(ChatEvent.objects.filter(turn_id=turn.id).values_list("sequence", flat=True)),
            [1, 2, 3],
        )
        admission.release.assert_called_once_with(
            AuthorizationContext(
                "public",
                "guest:worker-completes",
                service_plan="free",
            ),
            "lease-token",
        )

    @patch("ai_chat.tasks.DjangoCacheAdmission")
    @patch("ai_chat.tasks.build_chat_service")
    def test_redelivered_terminal_turn_is_a_noop(self, build_service, admission_cls):
        turn = self._queued_turn("worker-terminal-noop")
        repository = ChatTurnRepository()
        running, claimed = repository.mark_running(turn)
        self.assertTrue(claimed)
        repository.publish(
            running,
            Answer(state="full", text="already done", capability_id="financial_fact"),
        )

        result = execute_chat_turn_task.run(str(turn.id))

        self.assertEqual(result["status"], ChatTurn.Status.COMPLETED)
        build_service.assert_not_called()
        admission_cls.assert_not_called()

    @patch("ai_chat.tasks.DjangoCacheAdmission")
    @patch("ai_chat.tasks.build_chat_service")
    def test_duplicate_delivery_while_original_worker_runs_is_a_noop(self, build_service, admission_cls):
        turn = self._queued_turn("worker-running-noop")
        running, claimed = ChatTurnRepository().mark_running(turn)
        self.assertTrue(claimed)

        result = execute_chat_turn_task.run(str(running.id))

        self.assertEqual(result["status"], ChatTurn.Status.RUNNING)
        self.assertEqual(ChatTurn.objects.get(id=turn.id).status, ChatTurn.Status.RUNNING)
        build_service.assert_not_called()
        admission_cls.assert_not_called()

    @patch("ai_chat.tasks.DjangoCacheAdmission")
    @patch("ai_chat.tasks.build_chat_service")
    def test_cancelled_queued_turn_is_not_executed_by_worker(self, build_service, admission_cls):
        turn = self._queued_turn("worker-cancelled")
        repository = ChatTurnRepository()
        cancelled = repository.request_cancel(turn)
        self.assertEqual(cancelled.status, ChatTurn.Status.CANCELLED)

        result = execute_chat_turn_task.run(str(turn.id))

        self.assertEqual(result["status"], ChatTurn.Status.CANCELLED)
        build_service.assert_not_called()
        admission_cls.assert_not_called()
        self.assertEqual(ChatEvent.objects.filter(turn_id=turn.id).count(), 1)
