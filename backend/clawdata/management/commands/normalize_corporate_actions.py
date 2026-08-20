from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from clawdata.ssi_backfill.jsonl import append_jsonl, read_jsonl
from clawdata.ssi_backfill.parsers import adapt_ssi_corporate_action


class Command(BaseCommand):
    help = "Normalize provider raw corporate-action JSONL into the shared action contract."

    def add_arguments(self, parser):
        parser.add_argument("--input", required=True)
        parser.add_argument("--output", default="output/ssi_backfill/corporate_action_normalized.rebuilt.jsonl")
        parser.add_argument("--source", default="ssi")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--write-db", action="store_true")

    def handle(self, *args, **options):
        if options["write_db"]:
            raise CommandError("DB writes are gated for the first implementation pass. Use --dry-run.")
        if options["source"] != "ssi":
            raise CommandError("Only the SSI adapter is implemented in this pass.")

        input_path = Path(options["input"])
        if not input_path.exists():
            raise CommandError(f"Input file not found: {input_path}")

        records = read_jsonl(input_path)
        normalized_records = []
        for record in records:
            payload = record.get("raw_payload") if isinstance(record.get("raw_payload"), dict) else record
            _raw, normalized = adapt_ssi_corporate_action(payload)
            normalized_records.append(normalized.to_dict())

        if options["dry_run"]:
            self.stdout.write(f"Validated {len(normalized_records)} normalized corporate-action records from {input_path}")
            return

        output_path = Path(options["output"])
        append_jsonl(output_path, normalized_records)
        self.stdout.write(self.style.SUCCESS(f"Wrote {len(normalized_records)} normalized records -> {output_path}"))
