from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from io import StringIO
from unittest.mock import Mock, patch

from asgiref.sync import async_to_sync
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError
from django.test import TestCase, override_settings
from rest_framework_simplejwt.tokens import AccessToken

from ai_chat.domain.contracts import Answer, AuthorizationContext, TurnRequest
from ai_chat.infrastructure.repository import ChatTurnRepository
from ai_chat.models import ChatEvent, ChatTurn
from ai_chat.tasks import execute_chat_turn_task


class _TaskContext:
    """Minimal bound-Celery task context for deterministic task-body tests."""

    def __init__(self, *, redelivered: bool = False, retries: int = 0):
        self.request = SimpleNamespace(
            delivery_info={"redelivered": redelivered},
            retries=retries,
        )
        self.max_retries = 12
        self.retry = Mock()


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
                text="worker answer",
                capability_id="financial_fact",
            ),
        )


@override_settings(
    AI_CHAT_V2_ENABLED=True,
    AI_CHAT_V2_ASYNC_EXECUTION=True,
    AI_CHAT_WORKER_ENABLED=True,
)
class WorkerRedeliveryAndFailureTests(TestCase):
    def _turn(self, key: str, *, principal: str | None = None) -> ChatTurn:
        principal = principal or f"guest:{key}"
        tenant = "public" if principal.startswith("guest:") else principal
        repository = ChatTurnRepository()
        turn, created = repository.get_or_create(
            AuthorizationContext(tenant, principal),
            TurnRequest(text="P/E là gì?", idempotency_key=key),
        )
        self.assertTrue(created)
        return repository.mark_queued(turn)

    @patch("ai_chat.tasks.DjangoCacheAdmission")
    @patch("ai_chat.tasks.build_chat_service")
    def test_redelivered_running_turn_is_requeued_claimed_and_completed_once(
        self, build_service, admission_cls
    ):
        turn = self._turn("redelivery-recovery")
        running, claimed = ChatTurnRepository().mark_running(turn)
        self.assertTrue(claimed)
        service = _PublishingService()
        build_service.return_value = service
        admission_cls.return_value.acquire.return_value = "lease"

        result = execute_chat_turn_task.run.__func__(
            _TaskContext(redelivered=True), str(running.id)
        )

        self.assertEqual(result["status"], ChatTurn.Status.COMPLETED)
        self.assertEqual(service.calls, 1)
        self.assertEqual(ChatTurn.objects.get(id=turn.id).status, ChatTurn.Status.COMPLETED)
        self.assertEqual(ChatEvent.objects.filter(turn_id=turn.id).count(), 3)
        admission_cls.return_value.release.assert_called_once()

    @patch("ai_chat.tasks.DjangoCacheAdmission")
    @patch("ai_chat.tasks.build_chat_service")
    def test_redis_admission_failure_records_retryable_terminal_error_without_execution(
        self, build_service, admission_cls
    ):
        turn = self._turn("redis-outage")
        admission_cls.return_value.acquire.side_effect = ConnectionError("redis down")

        result = execute_chat_turn_task.run.__func__(_TaskContext(), str(turn.id))

        turn.refresh_from_db()
        self.assertEqual(result["status"], ChatTurn.Status.FAILED)
        self.assertEqual(turn.error_code, "INTERNAL_ERROR")
        self.assertEqual(turn.error_message, "ConnectionError")
        self.assertTrue(
            ChatEvent.objects.get(turn_id=turn.id, event_type="error").payload["retryable"]
        )
        build_service.assert_not_called()
        admission_cls.return_value.release.assert_not_called()

    @patch("ai_chat.tasks.DjangoCacheAdmission")
    @patch("ai_chat.tasks.build_chat_service")
    def test_capacity_timeout_fails_without_calling_retry_or_executor(
        self, build_service, admission_cls
    ):
        turn = self._turn("capacity-timeout")
        admission_cls.return_value.acquire.return_value = None
        task = _TaskContext(retries=12)

        result = execute_chat_turn_task.run.__func__(task, str(turn.id))

        turn.refresh_from_db()
        self.assertEqual(result["status"], ChatTurn.Status.FAILED)
        self.assertEqual(turn.error_code, "QUEUE_TIMEOUT")
        task.retry.assert_not_called()
        build_service.assert_not_called()

    @patch("ai_chat.tasks.DjangoCacheAdmission")
    @patch("ai_chat.tasks.build_chat_service")
    def test_deleted_authenticated_principal_fails_before_admission_or_execution(
        self, build_service, admission_cls
    ):
        User = get_user_model()
        user = User.objects.create_user(
            email="deleted-worker@example.com",
            username="deleted-worker",
            password="safe-test-password",
        )
        principal = f"user:{user.pk}"
        turn = self._turn("deleted-principal", principal=principal)
        user.delete()

        result = execute_chat_turn_task.run.__func__(_TaskContext(), str(turn.id))

        turn.refresh_from_db()
        self.assertEqual(result["status"], ChatTurn.Status.FAILED)
        self.assertEqual(turn.error_code, "UNAUTHENTICATED")
        admission_cls.assert_not_called()
        build_service.assert_not_called()

    @override_settings(
        AI_CHAT_V2_ENABLED=True,
        AI_CHAT_V2_ASYNC_EXECUTION=True,
        AI_CHAT_WORKER_ENABLED=False,
    )
    @patch("ai_chat.tasks.DjangoCacheAdmission")
    @patch("ai_chat.tasks.build_chat_service")
    def test_worker_kill_switch_terminalizes_queued_turn_without_execution(
        self, build_service, admission_cls
    ):
        turn = self._turn("worker-kill-switch")

        result = execute_chat_turn_task.run.__func__(_TaskContext(), str(turn.id))

        turn.refresh_from_db()
        self.assertEqual(result["status"], ChatTurn.Status.FAILED)
        self.assertEqual(turn.error_code, "CHAT_RUNTIME_DISABLED")
        self.assertFalse(ChatEvent.objects.get(turn_id=turn.id, event_type="error").payload["retryable"])
        admission_cls.assert_not_called()
        build_service.assert_not_called()


@override_settings(
    ROOT_URLCONF="config.urls_chat",
    AI_CHAT_V2_ENABLED=True,
    AI_CHAT_V2_ASYNC_EXECUTION=True,
)
class BearerAuthenticationRegressionTests(TestCase):
    def _user(self, email: str):
        User = get_user_model()
        return User.objects.create_user(
            email=email,
            username=email.split("@", 1)[0],
            password="safe-test-password",
        )

    @patch("ai_chat.tasks.enqueue_chat_turn")
    def test_bearer_jwt_authenticates_premium_identity_without_guest_binding(self, enqueue):
        from aiagents.models import AiModelEntitlement, AiModelProfile

        user = self._user("bearer-premium@example.com")
        profile = AiModelProfile.objects.create(
            key="bearer-premium-profile",
            name="Bearer premium",
            tier=AiModelProfile.Tier.PREMIUM,
            quick_think_llm="test-quick",
            deep_think_llm="test-deep",
            is_active=True,
        )
        AiModelEntitlement.objects.create(user=user, model_profile=profile)
        token = str(AccessToken.for_user(user))

        with override_settings(
            AI_CHAT_R2_DOCUMENT_ENABLED=True,
            AI_CHAT_R2_ALLOWED_PLANS=("premium",),
        ):
            response = self.client.post(
                "/api/v2/ai/chat/turns",
                {
                    "text": "Giải thích báo cáo tài chính FPT",
                    "ticker": "FPT",
                    "capability_id": "document_explanation",
                    "idempotency_key": "bearer-premium-r2",
                },
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {token}",
            )

        self.assertEqual(response.status_code, 202)
        turn = ChatTurn.objects.get(id=response.json()["turn_id"])
        self.assertEqual(turn.tenant_key, f"user:{user.pk}")
        self.assertEqual(turn.principal_id, f"user:{user.pk}")
        self.assertEqual(turn.request_payload["service_plan"], "premium")
        enqueue.assert_called_once_with(str(turn.id))

    @patch("ai_chat.tasks.enqueue_chat_turn")
    def test_invalid_bearer_fails_closed_even_when_a_guest_binding_exists(self, enqueue):
        # Establish a valid guest cookie first; an invalid Bearer must not
        # silently downgrade this request to the guest principal.
        self.client.get("/api/v2/ai/chat/capabilities")

        response = self.client.post(
            "/api/v2/ai/chat/turns",
            {"text": "P/E là gì?", "idempotency_key": "invalid-bearer"},
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer malformed-token",
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["code"], "UNAUTHENTICATED")
        self.assertEqual(ChatTurn.objects.count(), 0)
        enqueue.assert_not_called()

    @patch("ai_chat.tasks.enqueue_chat_turn")
    def test_valid_bearer_identity_overrides_an_authenticated_session_identity(self, enqueue):
        session_user = self._user("session-owner@example.com")
        bearer_user = self._user("bearer-owner@example.com")
        self.client.force_login(session_user)
        token = str(AccessToken.for_user(bearer_user))

        response = self.client.post(
            "/api/v2/ai/chat/turns",
            {"text": "P/E là gì?", "idempotency_key": "bearer-over-session"},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )

        self.assertEqual(response.status_code, 202)
        turn = ChatTurn.objects.get(id=response.json()["turn_id"])
        self.assertEqual(turn.tenant_key, f"user:{bearer_user.pk}")
        self.assertEqual(turn.principal_id, f"user:{bearer_user.pk}")
        self.assertNotEqual(turn.principal_id, f"user:{session_user.pk}")
        enqueue.assert_called_once_with(str(turn.id))

    @patch("ai_chat.tasks.enqueue_chat_turn")
    def test_malformed_or_expired_bearer_fails_closed_even_with_authenticated_session(self, enqueue):
        session_user = self._user("session-invalid-bearer@example.com")
        self.client.force_login(session_user)
        expired = AccessToken.for_user(session_user)
        expired.set_exp(lifetime=timedelta(seconds=-1))

        for index, invalid_token in enumerate(("malformed-token", str(expired)), start=1):
            with self.subTest(token=invalid_token):
                response = self.client.post(
                    "/api/v2/ai/chat/turns",
                    {"text": "P/E là gì?", "idempotency_key": f"invalid-session-bearer-{index}"},
                    content_type="application/json",
                    HTTP_AUTHORIZATION=f"Bearer {invalid_token}",
                )
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json()["error"]["code"], "UNAUTHENTICATED")

        self.assertEqual(ChatTurn.objects.count(), 0)
        enqueue.assert_not_called()

    def test_capabilities_fail_closed_for_invalid_bearer_but_remain_public_without_bearer(self):
        invalid = self.client.get(
            "/api/v2/ai/chat/capabilities",
            HTTP_AUTHORIZATION="Bearer malformed-token",
        )
        anonymous = self.client.get("/api/v2/ai/chat/capabilities")

        self.assertEqual(invalid.status_code, 401)
        self.assertEqual(invalid.json()["error"]["code"], "UNAUTHENTICATED")
        self.assertEqual(anonymous.status_code, 200)
        self.assertEqual(anonymous.json()["version"], "capability_catalog.v1")


@override_settings(
    ROOT_URLCONF="config.urls_chat",
    AI_CHAT_V2_ENABLED=True,
    AI_CHAT_V2_ASYNC_EXECUTION=True,
)
class SseReplayRegressionTests(TestCase):
    def setUp(self):
        self.client.get("/api/v2/ai/chat/capabilities")

    @staticmethod
    def _consume(response) -> bytes:
        async def consume(stream):
            return b"".join([chunk async for chunk in stream])

        return async_to_sync(consume)(response.streaming_content)

    def _completed_turn(self, key: str) -> ChatTurn:
        # Enter through the API so the durable turn is bound to this
        # client's signed guest principal; direct repository fixtures would
        # correctly be invisible to the client at the ownership boundary.
        with patch("ai_chat.tasks.enqueue_chat_turn"):
            response = self.client.post(
                "/api/v2/ai/chat/turns",
                {"text": "P/E là gì?", "idempotency_key": key},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 202)
        turn = ChatTurn.objects.get(id=response.json()["turn_id"])
        repository = ChatTurnRepository()
        turn, claimed = repository.mark_running(turn)
        self.assertTrue(claimed)
        return repository.publish(
            turn,
            Answer(state="full", text="answer", capability_id="financial_fact"),
        )

    def test_sse_reconnect_replays_only_events_strictly_after_last_event_id(self):
        turn = self._completed_turn("sse-replay")

        response = self.client.get(
            f"/api/v2/ai/chat/turns/{turn.id}/events",
            HTTP_LAST_EVENT_ID="1",
        )
        body = self._consume(response).decode("utf-8")

        self.assertEqual(response.status_code, 200)
        self.assertIn("id: 2\nevent: token", body)
        self.assertIn("id: 3\nevent: done", body)
        self.assertNotIn("id: 1\nevent: meta", body)

    def test_sse_reconnect_at_terminal_cursor_does_not_duplicate_event(self):
        turn = self._completed_turn("sse-terminal-cursor")

        response = self.client.get(
            f"/api/v2/ai/chat/turns/{turn.id}/events",
            HTTP_LAST_EVENT_ID="3",
        )
        body = self._consume(response).decode("utf-8")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(body, "")

    def test_sse_rejects_non_integer_replay_cursor(self):
        turn = self._completed_turn("sse-invalid-cursor")

        response = self.client.get(
            f"/api/v2/ai/chat/turns/{turn.id}/events",
            HTTP_LAST_EVENT_ID="not-a-sequence",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "INVALID_REQUEST")


@override_settings(ROOT_URLCONF="config.urls_chat")
class RuntimeConfigurationRegressionTests(TestCase):
    @override_settings(AI_CHAT_V2_ENABLED=True, AI_CHAT_V2_ASYNC_EXECUTION=True)
    @patch("ai_chat.runtime._probe_broker", return_value=(True, None))
    @patch("ai_chat.runtime._probe_cache", return_value=(False, "ConnectionError"))
    @patch("ai_chat.runtime._probe_database", return_value=(True, None))
    def test_async_runtime_is_not_ready_when_redis_round_trip_fails(
        self, database_probe, cache_probe, broker_probe
    ):
        from ai_chat.runtime import runtime_status

        status = runtime_status()

        self.assertFalse(status["ready"])
        self.assertTrue(status["async_execution"])
        self.assertEqual(status["cache"], {"ok": False, "error": "ConnectionError"})
        database_probe.assert_called_once()
        cache_probe.assert_called_once()
        broker_probe.assert_called_once()

    def test_readiness_fails_closed_when_database_probe_fails(self):
        unavailable = {
            "ready": False,
            "database": {"ok": False, "error": "OperationalError"},
            "cache": {"ok": True},
            "broker": {"ok": True},
            "async_execution": False,
            "worker_required": False,
        }
        with patch("ai_chat.views.runtime_status", return_value=unavailable):
            response = self.client.get("/ready/")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "not_ready", **unavailable})

    def test_runtime_configuration_rejects_async_worker_without_queue_or_worker(self):
        from ai_chat.runtime import validate_runtime_config

        errors = validate_runtime_config(
            SimpleNamespace(
                AI_CHAT_V2_ENABLED=True,
                AI_CHAT_V2_ASYNC_EXECUTION=True,
                AI_CHAT_WORKER_ENABLED=False,
                AI_CHAT_CELERY_QUEUE="",
                AI_CHAT_CELERY_CONCURRENCY=0,
                AI_CHAT_QUEUE_MAX_RETRIES=0,
                AI_CHAT_QUEUE_RETRY_BASE_SEC=1,
            )
        )

        self.assertIn("AI_CHAT_V2_ASYNC_EXECUTION=True requires AI_CHAT_WORKER_ENABLED=True", errors)
        self.assertIn("AI_CHAT_CELERY_QUEUE must be non-empty for asynchronous Chat", errors)

    def test_runtime_configuration_rejects_lease_ttl_shorter_than_task_hard_limit(self):
        from ai_chat.runtime import validate_runtime_config

        errors = validate_runtime_config(
            SimpleNamespace(
                AI_CHAT_V2_ENABLED=True,
                AI_CHAT_V2_ASYNC_EXECUTION=True,
                AI_CHAT_WORKER_ENABLED=True,
                AI_CHAT_CELERY_QUEUE="ai_chat",
                AI_CHAT_CELERY_CONCURRENCY=1,
                AI_CHAT_QUEUE_MAX_RETRIES=0,
                AI_CHAT_QUEUE_RETRY_BASE_SEC=1,
                AI_CHAT_V2_INFLIGHT_TTL_SEC=180,
                AI_CHAT_TASK_TIME_LIMIT=180,
                AI_CHAT_V2_INFLIGHT_MARGIN_SEC=1,
            )
        )

        self.assertTrue(any("AI_CHAT_V2_INFLIGHT_TTL_SEC" in error for error in errors))

    def test_database_probe_is_not_ready_when_chat_turn_table_is_unavailable(self):
        from ai_chat.runtime import _probe_database

        with patch(
            "ai_chat.models.ChatTurn.objects.only",
            side_effect=OperationalError("relation ai_chat_turns_v2 does not exist"),
        ):
            ok, error = _probe_database()

        self.assertFalse(ok)
        self.assertEqual(error, "OperationalError")

    @override_settings(
        AI_CHAT_V2_ENABLED=True,
        AI_CHAT_R2_DOCUMENT_ENABLED=True,
        AI_CHAT_R2_ALLOWED_PLANS=("premium",),
    )
    def test_r2_catalog_is_enabled_only_for_entitled_plan(self):
        from ai_chat.views import _runtime_catalog

        free = {item["capability_id"]: item["status"] for item in _runtime_catalog("free")}
        premium = {item["capability_id"]: item["status"] for item in _runtime_catalog("premium")}

        self.assertEqual(free["document_explanation"], "gated")
        self.assertEqual(premium["document_explanation"], "enabled")


class RuntimeManagementCommandTests(TestCase):
    @patch("ai_chat.management.commands.check_chat_runtime.validate_runtime_config", return_value=[])
    @patch(
        "ai_chat.management.commands.check_chat_runtime.runtime_status",
        return_value={
            "ready": True,
            "database": {"ok": True},
            "cache": {"ok": True},
            "broker": {"ok": True},
            "worker_required": False,
            "async_execution": False,
        },
    )
    def test_runtime_command_emits_machine_readable_healthy_status(self, runtime_status, validate):
        output = StringIO()

        call_command("check_chat_runtime", "--json", stdout=output)

        self.assertIn('"ready": true', output.getvalue())
        runtime_status.assert_called_once()
        validate.assert_called_once()

    @patch("ai_chat.management.commands.check_chat_runtime.validate_runtime_config", return_value=["queue missing"])
    @patch(
        "ai_chat.management.commands.check_chat_runtime.runtime_status",
        return_value={
            "ready": True,
            "database": {"ok": True},
            "cache": {"ok": True},
            "broker": {"ok": True},
            "worker_required": False,
            "async_execution": False,
        },
    )
    def test_runtime_command_fails_when_configuration_is_invalid(self, _runtime_status, _validate):
        with self.assertRaises(CommandError):
            call_command("check_chat_runtime", "--json", stdout=StringIO())

    @override_settings(AI_CHAT_CELERY_QUEUE="ai_chat")
    @patch("ai_chat.management.commands.check_chat_runtime.validate_runtime_config", return_value=[])
    @patch(
        "ai_chat.management.commands.check_chat_runtime.runtime_status",
        return_value={
            "ready": True,
            "database": {"ok": True},
            "cache": {"ok": True},
            "broker": {"ok": True},
            "worker_required": True,
            "async_execution": True,
        },
    )
    @patch("ai_chat.management.commands.check_chat_runtime.current_app.control.inspect")
    def test_runtime_command_rejects_pinging_worker_not_subscribed_to_chat_queue(
        self, inspect, _runtime_status, _validate
    ):
        inspector = inspect.return_value
        inspector.ping.return_value = {"worker@host": {"ok": "pong"}}
        inspector.active_queues.return_value = {
            "worker@host": [{"name": "default"}],
        }

        with self.assertRaises(CommandError):
            call_command("check_chat_runtime", "--json", stdout=StringIO())

        inspector.ping.assert_called_once()
        inspector.active_queues.assert_called_once()
