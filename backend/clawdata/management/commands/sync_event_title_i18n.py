from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import ProgrammingError, connection, transaction


PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_MERGED_PATH = PROJECT_ROOT / "output" / "event_title_i18n" / "merged" / "event_title_translations.jsonl"
DEFAULT_COVERAGE_PATH = PROJECT_ROOT / "output" / "event_title_i18n" / "merged" / "coverage_report.json"

REQUIRED_FIELDS = {
    "translation_id",
    "timeline_id",
    "symbol",
    "event_title_vi",
    "title_en",
    "title_cn",
    "title_tw",
    "title_hash",
    "confidence",
    "needs_review",
}


def read_translation_records(path: Path) -> tuple[list[dict[str, Any]], str]:
    if not path.exists():
        raise CommandError(f"translation JSONL not found: {path}")
    text = path.read_text(encoding="utf-8")
    source_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    records: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for line_number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            row = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise CommandError(f"{path}:{line_number} is not valid JSON: {exc}") from exc
        missing = REQUIRED_FIELDS - set(row)
        if missing:
            raise CommandError(f"{path}:{line_number} missing fields: {', '.join(sorted(missing))}")

        translation_id = str(row["translation_id"]).strip()
        if not translation_id:
            raise CommandError(f"{path}:{line_number} translation_id is required")
        if translation_id in seen_ids:
            raise CommandError(f"{path}:{line_number} duplicate translation_id: {translation_id}")
        seen_ids.add(translation_id)

        for field in ("event_title_vi", "title_en", "title_cn", "title_tw"):
            if not str(row.get(field) or "").strip():
                raise CommandError(f"{path}:{line_number} {field} is required")

        confidence = row.get("confidence")
        if not isinstance(confidence, (int, float)) or confidence < 0 or confidence > 1:
            raise CommandError(f"{path}:{line_number} confidence must be a number from 0 to 1")
        if not isinstance(row.get("needs_review"), bool):
            raise CommandError(f"{path}:{line_number} needs_review must be boolean")

        records.append(row)

    if not records:
        raise CommandError(f"translation JSONL is empty: {path}")
    return records, source_hash


def validate_coverage_report(path: Path, expected_count: int) -> dict[str, Any]:
    if not path.exists():
        raise CommandError(f"coverage report not found: {path}")
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CommandError(f"coverage report is not valid JSON: {exc}") from exc

    expected_zero_fields = ("missing_count", "duplicate_count", "extra_count", "invalid_count")
    non_zero = {field: report.get(field) for field in expected_zero_fields if report.get(field) != 0}
    if non_zero:
        raise CommandError(f"coverage report is not clean: {non_zero}")

    for field in ("source_count", "translated_count", "merged_count"):
        if report.get(field) != expected_count:
            raise CommandError(f"coverage report {field}={report.get(field)} does not match records={expected_count}")
    return report


class Command(BaseCommand):
    help = "Sync local event title translations into tradingweb_ref.company_event_title_i18n."

    def add_arguments(self, parser):
        parser.add_argument("--jsonl", default=str(DEFAULT_MERGED_PATH))
        parser.add_argument("--coverage", default=str(DEFAULT_COVERAGE_PATH))
        parser.add_argument("--source-name", default="event_title_translations.jsonl")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--confirm-write", action="store_true")

    def handle(self, *args, **options):
        jsonl_path = Path(options["jsonl"])
        coverage_path = Path(options["coverage"])
        records, source_hash = read_translation_records(jsonl_path)
        report = validate_coverage_report(coverage_path, len(records))

        if options["dry_run"]:
            self.stdout.write(
                f"Validated {len(records)} event title translations from {jsonl_path}; "
                f"coverage generated_at={report.get('generated_at')}"
            )
            return

        if not options["confirm_write"]:
            raise CommandError("Refusing to write without --confirm-write. Use --dry-run to validate only.")

        try:
            synced = self._sync_records(records, options["source_name"], source_hash, jsonl_path)
        except ProgrammingError as exc:
            raise CommandError(
                "Unable to create or update tradingweb_ref.company_event_title_i18n "
                f"with the current database role: {exc}"
            ) from exc

        self.stdout.write(self.style.SUCCESS(f"Synced {synced} event title translations"))

    def _sync_records(
        self,
        records: list[dict[str, Any]],
        source_name: str,
        source_hash: str,
        jsonl_path: Path,
    ) -> int:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT EXISTS (
                        SELECT 1
                        FROM information_schema.schemata
                        WHERE schema_name = 'tradingweb_ref'
                    )
                    """
                )
                if not cursor.fetchone()[0]:
                    raise CommandError("Schema tradingweb_ref does not exist.")

                cursor.execute(
                    """
                    INSERT INTO tradingweb_ref.translation_batches
                        (source_name, source_hash, field_count, notes)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (source_name, source_hash)
                    DO UPDATE SET field_count = EXCLUDED.field_count
                    RETURNING id
                    """,
                    [
                        source_name,
                        source_hash,
                        len(records),
                        f"Imported from {jsonl_path}",
                    ],
                )
                batch_id = cursor.fetchone()[0]

                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS tradingweb_ref.company_event_title_i18n (
                        translation_id text PRIMARY KEY,
                        timeline_id bigint NOT NULL UNIQUE,
                        action_id bigint,
                        symbol text NOT NULL,
                        event_date date,
                        event_type text,
                        event_code text,
                        event_title_vi text NOT NULL,
                        title_en text NOT NULL,
                        title_zh_cn text NOT NULL,
                        title_zh_tw text NOT NULL,
                        title_hash text NOT NULL,
                        numeric_tokens text,
                        confidence numeric(4, 3) NOT NULL,
                        needs_review boolean NOT NULL DEFAULT false,
                        verification_status text NOT NULL DEFAULT 'verified',
                        translation_notes text NOT NULL DEFAULT '',
                        source text,
                        source_batch_id bigint REFERENCES tradingweb_ref.translation_batches(id),
                        is_active boolean NOT NULL DEFAULT true,
                        created_at timestamptz NOT NULL DEFAULT now(),
                        updated_at timestamptz NOT NULL DEFAULT now(),
                        updated_by text NOT NULL DEFAULT CURRENT_USER,
                        CHECK (btrim(translation_id) <> ''),
                        CHECK (btrim(symbol) <> ''),
                        CHECK (btrim(event_title_vi) <> ''),
                        CHECK (btrim(title_en) <> ''),
                        CHECK (btrim(title_zh_cn) <> ''),
                        CHECK (btrim(title_zh_tw) <> ''),
                        CHECK (confidence >= 0 AND confidence <= 1),
                        CHECK (verification_status = ANY (ARRAY['draft', 'verified', 'review_required', 'deprecated']))
                    )
                    """
                )
                cursor.execute(
                    """
                    CREATE INDEX IF NOT EXISTS company_event_title_i18n_symbol_event_date_idx
                    ON tradingweb_ref.company_event_title_i18n (symbol, event_date DESC)
                    """
                )
                cursor.execute(
                    """
                    CREATE INDEX IF NOT EXISTS company_event_title_i18n_active_idx
                    ON tradingweb_ref.company_event_title_i18n (is_active, symbol)
                    """
                )

                for record in records:
                    verification_status = "review_required" if record["needs_review"] else "verified"
                    cursor.execute(
                        """
                        INSERT INTO tradingweb_ref.company_event_title_i18n
                            (translation_id, timeline_id, action_id, symbol, event_date, event_type, event_code,
                             event_title_vi, title_en, title_zh_cn, title_zh_tw, title_hash, numeric_tokens,
                             confidence, needs_review, verification_status, translation_notes, source,
                             source_batch_id, is_active, updated_at, updated_by)
                        VALUES
                            (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                             %s, true, now(), CURRENT_USER)
                        ON CONFLICT (translation_id)
                        DO UPDATE SET
                            timeline_id = EXCLUDED.timeline_id,
                            action_id = EXCLUDED.action_id,
                            symbol = EXCLUDED.symbol,
                            event_date = EXCLUDED.event_date,
                            event_type = EXCLUDED.event_type,
                            event_code = EXCLUDED.event_code,
                            event_title_vi = EXCLUDED.event_title_vi,
                            title_en = EXCLUDED.title_en,
                            title_zh_cn = EXCLUDED.title_zh_cn,
                            title_zh_tw = EXCLUDED.title_zh_tw,
                            title_hash = EXCLUDED.title_hash,
                            numeric_tokens = EXCLUDED.numeric_tokens,
                            confidence = EXCLUDED.confidence,
                            needs_review = EXCLUDED.needs_review,
                            verification_status = EXCLUDED.verification_status,
                            translation_notes = EXCLUDED.translation_notes,
                            source = EXCLUDED.source,
                            source_batch_id = EXCLUDED.source_batch_id,
                            is_active = true,
                            updated_at = now(),
                            updated_by = CURRENT_USER
                        """,
                        [
                            record["translation_id"],
                            record["timeline_id"],
                            record.get("action_id"),
                            record["symbol"],
                            record.get("event_date") or None,
                            record.get("event_type") or None,
                            record.get("event_code") or None,
                            record["event_title_vi"],
                            record["title_en"],
                            record["title_cn"],
                            record["title_tw"],
                            record["title_hash"],
                            record.get("numeric_tokens") or None,
                            record["confidence"],
                            record["needs_review"],
                            verification_status,
                            record.get("translation_notes") or "",
                            record.get("source") or None,
                            batch_id,
                        ],
                    )

                cursor.execute(
                    """
                    UPDATE tradingweb_ref.company_event_title_i18n
                    SET is_active = false,
                        updated_at = now(),
                        updated_by = CURRENT_USER
                    WHERE source_batch_id IS DISTINCT FROM %s
                    """
                    ,
                    [batch_id],
                )

        return len(records)
