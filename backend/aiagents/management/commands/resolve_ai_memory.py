from django.core.management.base import BaseCommand
from django.utils import timezone

from aiagents.services import resolve_pending_memory_entries


class Command(BaseCommand):
    help = "Resolve pending AI memory entries after their holding period."

    def add_arguments(self, parser):
        parser.add_argument("--holding-days", type=int, default=5)

    def handle(self, *args, **options):
        count = resolve_pending_memory_entries(timezone.localdate(), options["holding_days"])
        self.stdout.write(self.style.SUCCESS(f"Resolved {count} AI memory entries."))
