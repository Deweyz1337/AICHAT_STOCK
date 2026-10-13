"""Separate delivery queue for bounded complex Chat execution."""
from celery import shared_task


@shared_task(name="ai_chat.complex_chat.execute", acks_late=True, reject_on_worker_lost=True,
             max_retries=0, soft_time_limit=110, time_limit=120)
def execute_complex_chat_task(turn_id):
    from ai_chat.complex_chat_integration import execute_complex_turn
    return execute_complex_turn(turn_id)


def enqueue_complex_chat_turn(turn_id):
    execute_complex_chat_task.apply_async(args=[str(turn_id)], queue="ai_chat_complex")


@shared_task(name="ai_chat.complex_chat.recover", max_retries=0)
def recover_complex_chat_tasks(limit=32):
    """The run table is the durable outbox; periodically deliver eligible rows."""
    from django.conf import settings
    from django.db.models import Q
    from django.utils import timezone

    from ai_chat.complex_chat_integration import complex_chat_enabled
    if not complex_chat_enabled() or getattr(settings, "AI_CHAT_COMPLEX_RECOVERY_ENABLED", False) is not True:
        return {"status": "disabled", "delivered": 0}
    if type(limit) is not int or not 1 <= limit <= 32:
        raise ValueError("recovery limit must be 1..32")
    from ai_chat.models import ComplexChatRun
    now = timezone.now()
    eligible = Q(state="queued") | (Q(state="running") & (Q(lease_until__lte=now) | Q(lease_until=None)))
    ids = list(ComplexChatRun.objects.filter(eligible).order_by("created_at")
               .values_list("turn_id", flat=True)[:limit])
    delivered = 0
    for turn_id in ids:
        try:
            enqueue_complex_chat_turn(str(turn_id))
            delivered += 1
        except Exception:  # noqa: BLE001 - durable outbox remains eligible after broker errors
            # The durable row remains eligible for the next bounded sweep.
            break
    return {"status": "complete", "delivered": delivered}
