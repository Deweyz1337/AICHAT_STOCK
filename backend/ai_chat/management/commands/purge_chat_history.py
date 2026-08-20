from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from ai_chat.models import ChatConversation, ChatTurn


class Command(BaseCommand):
    help = "Report or purge terminal Chat v2 history older than the retention window."

    def add_arguments(self, parser):
        parser.add_argument("--older-than-days", type=int, default=None)
        parser.add_argument("--batch-size", type=int, default=None)
        parser.add_argument(
            "--execute",
            action="store_true",
            help="Actually delete rows. Without this flag the command is dry-run only.",
        )

    def handle(self, *args, **options):
        days = options["older_than_days"]
        if days is None:
            days = int(getattr(settings, "AI_CHAT_LOG_RETENTION_DAYS", 90))
        batch_size = options["batch_size"]
        if batch_size is None:
            batch_size = int(getattr(settings, "AI_CHAT_RETENTION_BATCH_SIZE", 500))
        if days < 1 or batch_size < 1 or batch_size > 5000:
            raise CommandError("older-than-days must be >= 1 and batch-size must be between 1 and 5000")

        cutoff = timezone.now() - timedelta(days=days)
        terminal = {
            ChatTurn.Status.COMPLETED,
            ChatTurn.Status.FAILED,
            ChatTurn.Status.CANCELLED,
        }
        candidate_qs = ChatTurn.objects.filter(
            status__in=terminal,
            completed_at__isnull=False,
            completed_at__lt=cutoff,
        ).order_by("completed_at", "id")
        candidate_count = candidate_qs.count()
        empty_conversations = ChatConversation.objects.filter(
            updated_at__lt=cutoff,
            turns__isnull=True,
        ).count()
        mode = "execute" if options["execute"] else "dry-run"
        self.stdout.write(
            f"mode={mode} older_than_days={days} candidate_turns={candidate_count} "
            f"empty_conversations={empty_conversations}"
        )
        if not options["execute"]:
            self.stdout.write("No rows deleted. Re-run with --execute after reviewing the counts.")
            return

        deleted_turns = 0
        while True:
            ids = list(candidate_qs.values_list("id", flat=True)[:batch_size])
            if not ids:
                break
            deleted_turns += len(ids)
            ChatTurn.objects.filter(id__in=ids).delete()
        deleted_conversations, _ = ChatConversation.objects.filter(
            updated_at__lt=cutoff,
            turns__isnull=True,
        ).delete()
        self.stdout.write(
            self.style.SUCCESS(
                f"deleted_rows={deleted_turns + deleted_conversations} "
                f"deleted_turns={deleted_turns} deleted_conversations={deleted_conversations}"
            )
        )
