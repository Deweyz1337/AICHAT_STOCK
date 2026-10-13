"""Explicit bounded offline/local worker; never starts shared services."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Process a bounded batch of complex questions in their existing ChatTurn"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=1)

    def handle(self, *args, **options):
        from ai_chat.complex_chat_integration import (
            complex_chat_enabled,
            execute_complex_turn,
        )
        if not complex_chat_enabled() or getattr(settings, "AI_CHAT_COMPLEX_WORKER_ENABLED", False) is not True:
            raise CommandError("Complex Chat worker requires explicit opt-in")
        limit = options["limit"]
        if not 1 <= limit <= 32:
            raise CommandError("limit must be 1..32")
        from ai_chat.models import ComplexChatRun
        ids = list(ComplexChatRun.objects.filter(state__in=["queued", "running"])
                   .order_by("created_at").values_list("turn_id", flat=True)[:limit])
        for turn_id in ids:
            result = execute_complex_turn(str(turn_id))
            self.stdout.write(f"{turn_id}: {result['status']}")
