from __future__ import annotations

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from ai_chat.infrastructure.repository import ChatTurnRepository
from ai_chat.models import ChatTurn
from ai_chat.tasks import enqueue_chat_turn


class Command(BaseCommand):
    help = "Requeue durable Chat v2 turns stranded before Celery publish."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)
        parser.add_argument("--age-seconds", type=int, default=30)

    def handle(self, *args, **options):
        limit = max(1, min(int(options["limit"]), 1000))
        age_seconds = max(0, int(options["age_seconds"]))
        cutoff = timezone.now() - timedelta(seconds=age_seconds)
        turns = ChatTurn.objects.filter(
            status__in={ChatTurn.Status.ADMITTED, ChatTurn.Status.QUEUED},
            updated_at__lte=cutoff,
        ).order_by("updated_at")[:limit]
        repository = ChatTurnRepository()
        queued = 0
        failed = 0
        for turn in turns:
            try:
                turn = repository.mark_queued(turn)
                enqueue_chat_turn(str(turn.id))
                queued += 1
            except Exception as exc:
                failed += 1
                self.stderr.write(f"chat turn {turn.id}: {type(exc).__name__}")
        self.stdout.write(self.style.SUCCESS(f"requeued={queued} failed={failed}"))
