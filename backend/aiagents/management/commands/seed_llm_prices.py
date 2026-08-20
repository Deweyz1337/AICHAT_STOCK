import json
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from aiagents.models import LlmModelPrice


class Command(BaseCommand):
    help = "Seed LLM model prices from a JSON file."

    def add_arguments(self, parser):
        parser.add_argument("path", help="Path to a JSON file containing model price rows.")

    def handle(self, *args, **options):
        path = Path(options["path"])
        if not path.exists():
            raise CommandError(f"Price file does not exist: {path}")
        rows = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(rows, list):
            raise CommandError("Price file must contain a JSON list.")

        count = 0
        for row in rows:
            required = ["provider", "model", "input_usd_per_1m_tokens", "output_usd_per_1m_tokens", "effective_from"]
            missing = [field for field in required if not row.get(field)]
            if missing:
                raise CommandError(f"Missing required fields {missing} in row: {row}")
            LlmModelPrice.objects.update_or_create(
                provider=row["provider"],
                model=row["model"],
                effective_from=row["effective_from"],
                defaults={
                    "input_usd_per_1m_tokens": Decimal(str(row["input_usd_per_1m_tokens"])),
                    "output_usd_per_1m_tokens": Decimal(str(row["output_usd_per_1m_tokens"])),
                    "effective_to": row.get("effective_to") or None,
                    "currency": row.get("currency") or "USD",
                    "source_note": row.get("source_note") or "",
                    "is_active": bool(row.get("is_active", True)),
                },
            )
            count += 1
        self.stdout.write(self.style.SUCCESS(f"Seeded {count} LLM price rows."))
