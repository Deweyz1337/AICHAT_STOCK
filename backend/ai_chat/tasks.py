from __future__ import annotations

from celery import shared_task
from celery.exceptions import Retry
from django.conf import settings

from ai_chat.application.authorization import ChatAuthorizationError, worker_context_for_turn
from ai_chat.application.factory import build_chat_service
from ai_chat.infrastructure.admission import DjangoCacheAdmission
from ai_chat.infrastructure.repository import ChatTurnRepository
from ai_chat.models import ChatTurn


def _authorization_for(turn: ChatTurn):
    """Resolve current authorization; never trust the admission snapshot."""

    return worker_context_for_turn(turn)


@shared_task(
    bind=True,
    name="ai_chat.tasks.execute_chat_turn_task",
    acks_late=True,
    reject_on_worker_lost=True,
    max_retries=12,
)
def execute_chat_turn_task(self, turn_id: str) -> dict[str, str]:
    try:
        turn = ChatTurn.objects.select_related("conversation").get(id=turn_id)
    except (ChatTurn.DoesNotExist, ValueError):
        return {"turn_id": str(turn_id), "status": "not_found"}

    terminal = {
        ChatTurn.Status.COMPLETED,
        ChatTurn.Status.FAILED,
        ChatTurn.Status.CANCELLED,
    }
    if turn.status in terminal:
        return {"turn_id": str(turn.id), "status": turn.status}

    repository = ChatTurnRepository()
    redelivered = bool((getattr(self.request, "delivery_info", {}) or {}).get("redelivered"))
    if turn.status == ChatTurn.Status.RUNNING:
        if not redelivered:
            return {"turn_id": str(turn.id), "status": turn.status}
        turn = repository.requeue_running(turn)
    if turn.status == ChatTurn.Status.CANCEL_REQUESTED:
        turn = repository.request_cancel(turn)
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
                return {"turn_id": str(turn.id), "status": turn.status}
            raise self.retry(countdown=min(30, 2 ** max(0, self.request.retries)))
        turn = build_chat_service().run(auth, turn)
        return {"turn_id": str(turn.id), "status": turn.status}
    except Retry:
        raise
    except ChatAuthorizationError as exc:
        try:
            turn = repository.fail(turn, exc.code, exc.detail, retryable=False)
            return {"turn_id": str(turn.id), "status": turn.status}
        except Exception:
            raise
    except Exception as exc:
        try:
            turn = repository.fail(turn, "INTERNAL_ERROR", type(exc).__name__, retryable=True)
            return {"turn_id": str(turn.id), "status": turn.status}
        except Exception:
            # Preserve the original exception so Celery can redeliver the
            # message when the database itself is unavailable.
            raise
    finally:
        if lease is not None:
            admission.release(auth, lease)


def enqueue_chat_turn(turn_id: str) -> None:
    execute_chat_turn_task.apply_async(
        args=(str(turn_id),),
        queue=getattr(settings, "AI_CHAT_CELERY_QUEUE", None),
    )
