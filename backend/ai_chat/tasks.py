from __future__ import annotations

import logging

from celery import shared_task
from celery.exceptions import Retry
from django.conf import settings

from ai_chat.application.authorization import ChatAuthorizationError, worker_context_for_turn
from ai_chat.application.factory import build_chat_service
from ai_chat.infrastructure.admission import DjangoCacheAdmission
from ai_chat.infrastructure.repository import ChatTurnRepository
from ai_chat.logging_utils import log_chat_event, scope_digest
from ai_chat.models import ChatTurn


LOGGER = logging.getLogger("ai_chat.runtime")


def _scope_digest(turn: ChatTurn) -> str:
    return scope_digest(turn.tenant_key, turn.principal_id)


def _log_task_event(event: str, turn: ChatTurn, **fields: object) -> None:
    log_chat_event(
        LOGGER,
        event,
        turn_id=str(turn.id),
        tenant_key=turn.tenant_key,
        principal_id=turn.principal_id,
        capability=turn.capability,
        status=turn.status,
        **fields,
    )


def _authorization_for(turn: ChatTurn):
    """Resolve current authorization; never trust the admission snapshot."""

    return worker_context_for_turn(turn)


@shared_task(
    bind=True,
    name="ai_chat.tasks.execute_chat_turn_task",
    acks_late=True,
    reject_on_worker_lost=True,
    max_retries=getattr(settings, "AI_CHAT_QUEUE_MAX_RETRIES", 12),
    soft_time_limit=getattr(settings, "AI_CHAT_TASK_SOFT_TIME_LIMIT", 120),
    time_limit=getattr(settings, "AI_CHAT_TASK_TIME_LIMIT", 180),
)
def execute_chat_turn_task(self, turn_id: str) -> dict[str, str]:
    try:
        turn = ChatTurn.objects.select_related("conversation").get(id=turn_id)
    except (ChatTurn.DoesNotExist, ValueError):
        return {"turn_id": str(turn_id), "status": "not_found"}

    if turn.capability == "complex_question_answer":
        from ai_chat.complex_chat_integration import execute_complex_turn
        return execute_complex_turn(str(turn.id))

    terminal = {
        ChatTurn.Status.COMPLETED,
        ChatTurn.Status.FAILED,
        ChatTurn.Status.CANCELLED,
    }
    if turn.status in terminal:
        return {"turn_id": str(turn.id), "status": turn.status}

    _log_task_event("worker_started", turn, redelivered=bool((getattr(self.request, "delivery_info", {}) or {}).get("redelivered")))

    # A kill-switch or worker disable can race a message already present in
    # Redis. Never execute that stale message after async Chat is disabled;
    # persist a deterministic terminal state for client reconciliation.
    if getattr(settings, "AI_CHAT_V2_ASYNC_EXECUTION", True) and (
        not getattr(settings, "AI_CHAT_V2_ENABLED", False)
        or not getattr(settings, "AI_CHAT_WORKER_ENABLED", False)
    ):
        turn = ChatTurnRepository().fail(
            turn,
            "CHAT_RUNTIME_DISABLED",
            "chat_async_runtime_disabled",
            retryable=False,
        )
        _log_task_event("worker_failed", turn, error_code="CHAT_RUNTIME_DISABLED")
        return {"turn_id": str(turn.id), "status": turn.status}

    repository = ChatTurnRepository()
    redelivered = bool((getattr(self.request, "delivery_info", {}) or {}).get("redelivered"))
    if turn.status == ChatTurn.Status.RUNNING:
        if not redelivered:
            return {"turn_id": str(turn.id), "status": turn.status}
        turn = repository.requeue_running(turn)
    if turn.status == ChatTurn.Status.CANCEL_REQUESTED:
        turn = repository.request_cancel(turn)
        _log_task_event("worker_cancelled", turn)
        return {"turn_id": str(turn.id), "status": turn.status}

    lease = None
    try:
        auth = _authorization_for(turn)
        admission = DjangoCacheAdmission()
        lease = admission.acquire(auth)
        if lease is None:
            if self.request.retries >= self.max_retries:
                turn = repository.fail(
                    turn,
                    "QUEUE_TIMEOUT",
                    "principal_inflight_capacity_timeout",
                    retryable=True,
                )
                _log_task_event("worker_failed", turn, error_code="QUEUE_TIMEOUT")
                return {"turn_id": str(turn.id), "status": turn.status}
            base = max(1, int(getattr(settings, "AI_CHAT_QUEUE_RETRY_BASE_SEC", 2)))
            ceiling = max(base, int(getattr(settings, "AI_CHAT_QUEUE_RETRY_MAX_SEC", 30)))
            countdown = min(ceiling, base ** max(1, self.request.retries))
            _log_task_event(
                "worker_deferred",
                turn,
                attempt=int(self.request.retries),
                countdown=int(countdown),
                redelivered=redelivered,
            )
            raise self.retry(countdown=countdown)
        turn = build_chat_service().run(auth, turn)
        _log_task_event("worker_finished", turn)
        return {"turn_id": str(turn.id), "status": turn.status}
    except Retry:
        raise
    except ChatAuthorizationError as exc:
        try:
            turn = repository.fail(turn, exc.code, exc.detail, retryable=False)
            _log_task_event("worker_failed", turn, error_code=exc.code)
            return {"turn_id": str(turn.id), "status": turn.status}
        except Exception:
            raise
    except Exception as exc:
        try:
            turn = repository.fail(turn, "INTERNAL_ERROR", type(exc).__name__, retryable=True)
            _log_task_event("worker_failed", turn, error_code="INTERNAL_ERROR", exception=type(exc).__name__)
            return {"turn_id": str(turn.id), "status": turn.status}
        except Exception:
            # Preserve the original exception so Celery can redeliver the
            # message when the database itself is unavailable.
            raise
    finally:
        if lease is not None:
            admission.release(auth, lease)


def enqueue_chat_turn(turn_id: str) -> None:
    if ChatTurn.objects.filter(pk=turn_id, capability="complex_question_answer").exists():
        from ai_chat.complex_chat_tasks import enqueue_complex_chat_turn
        enqueue_complex_chat_turn(turn_id)
        return
    execute_chat_turn_task.apply_async(
        args=(str(turn_id),),
        queue=getattr(settings, "AI_CHAT_CELERY_QUEUE", None),
    )
