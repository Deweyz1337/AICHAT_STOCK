from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from clawdata.financial_field_registry import clear_financial_field_registry_cache, normalize_field_code
from clawdata.queries import RATIO_FIELD_DEFINITIONS


DEFAULT_SEED_PATH = (
    Path(__file__).resolve().parents[4]
    / "tools"
    / "financial_fields"
    / "financial_field_registry.seed.json"
)
DEFAULT_LAYOUT_PATH = (
    Path(__file__).resolve().parents[4]
    / "tools"
    / "financial_fields"
    / "financial_statement_layouts.seed.json"
)

RATIO_CODES = {field for field, _, _ in RATIO_FIELD_DEFINITIONS}
RATIO_ALIAS_PREFIXES = ("ryq", "ryd", "nob", "rqq")
RATIO_ALIAS_CODES = {
    "casa",
    "cashcycle",
    "rev",
    "rtq50",
    "rtq51",
}
STATEMENT_PREFIX_TO_TYPE = {
    "bsa": "balance_sheet",
    "bsb": "balance_sheet",
    "bsi": "balance_sheet",
    "bss": "balance_sheet",
    "cfa": "cash_flow",
    "cfb": "cash_flow",
    "cfi": "cash_flow",
    "cfs": "cash_flow",
    "ope": "cash_flow",
    "isa": "income_statement",
    "isb": "income_statement",
    "isi": "income_statement",
    "iss": "income_statement",
    "ebi": "income_statement",
    "rtq": "income_statement",
}
BALANCE_SHEET_ALIAS_CODES = {
    "otherassetbank",
    "otherassetnonbank",
    "otherliabilties",
}


def infer_stmt_type(field_code: str) -> str:
    code = normalize_field_code(field_code)
    if code in RATIO_CODES or code in RATIO_ALIAS_CODES or code.startswith(RATIO_ALIAS_PREFIXES):
        return "ratios"
    if code in BALANCE_SHEET_ALIAS_CODES:
        return "balance_sheet"
    for prefix, stmt_type in STATEMENT_PREFIX_TO_TYPE.items():
        if code.startswith(prefix):
            return stmt_type
    return "ratios"


def build_translation_records(seed: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for field_code, labels in sorted(seed.items()):
        code = normalize_field_code(field_code)
        if not code:
            continue
        vi = labels.get("vi")
        if not vi:
            raise ValueError(f"missing vi label for {code}")
        records.append({
            "stmt_type": infer_stmt_type(code),
            "field_code": code,
            "label_vi": vi,
            "label_en": labels.get("en"),
            "label_zh_cn": labels.get("zh_cn"),
            "label_zh_tw": labels.get("zh_tw"),
            "verification_status": labels.get("verification_status", "verified"),
        })
    return records


def build_layout_records(layout_seed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    records = []
    for item in layout_seed:
        field_code = normalize_field_code(item.get("field_code"))
        if not field_code:
            raise ValueError("layout field_code is required")
        records.append({
            "stmt_type": item["stmt_type"],
            "financial_schema": item.get("financial_schema", "all"),
            "field_code": field_code,
            "section": item.get("section", "universal"),
            "display_order": int(item.get("display_order", 9999)),
            "indent_level": int(item.get("indent_level", 0)),
            "is_total_row": bool(item.get("is_total_row", False)),
        })
    return records


class Command(BaseCommand):
    help = "Sync TRADINGWEB financial field translation seed into tradingweb_ref tables."

    def add_arguments(self, parser):
        parser.add_argument("--seed", default=str(DEFAULT_SEED_PATH))
        parser.add_argument("--layouts", default=str(DEFAULT_LAYOUT_PATH))
        parser.add_argument("--source-name", default="financial_field_registry.seed.json")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        seed_path = Path(options["seed"])
        if not seed_path.exists():
            raise CommandError(f"seed file not found: {seed_path}")

        seed_text = seed_path.read_text(encoding="utf-8")
        source_hash = hashlib.sha256(seed_text.encode("utf-8")).hexdigest()
        seed = json.loads(seed_text)

        try:
            records = build_translation_records(seed)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        layout_path = Path(options["layouts"])
        layout_records = []
        if layout_path.exists():
            try:
                layout_records = build_layout_records(json.loads(layout_path.read_text(encoding="utf-8")))
            except ValueError as exc:
                raise CommandError(str(exc)) from exc

        if options["dry_run"]:
            self.stdout.write(
                f"Validated {len(records)} translation records and {len(layout_records)} layout records"
                f" from {seed_path}"
            )
            return

        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO tradingweb_ref.translation_batches
                        (source_name, source_hash, field_count, notes)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (source_name, source_hash)
                    DO UPDATE SET field_count = EXCLUDED.field_count
                    RETURNING id
                    """,
                    [options["source_name"], source_hash, len(records), f"Imported from {seed_path}"],
                )
                batch_id = cursor.fetchone()[0]

                for record in records:
                    cursor.execute(
                        """
                        INSERT INTO tradingweb_ref.financial_field_translations
                            (stmt_type, field_code, label_vi, label_en, label_zh_cn, label_zh_tw,
                             verification_status, source_batch_id, is_active, updated_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, true, now())
                        ON CONFLICT (stmt_type, normalized_field_code)
                        DO UPDATE SET
                            field_code = EXCLUDED.field_code,
                            label_vi = EXCLUDED.label_vi,
                            label_en = EXCLUDED.label_en,
                            label_zh_cn = EXCLUDED.label_zh_cn,
                            label_zh_tw = EXCLUDED.label_zh_tw,
                            verification_status = EXCLUDED.verification_status,
                            source_batch_id = EXCLUDED.source_batch_id,
                            is_active = true,
                            updated_at = now()
                        """,
                        [
                            record["stmt_type"],
                            record["field_code"],
                            record["label_vi"],
                            record["label_en"],
                            record["label_zh_cn"],
                            record["label_zh_tw"],
                            record["verification_status"],
                            batch_id,
                        ],
                    )

                for record in layout_records:
                    cursor.execute(
                        """
                        INSERT INTO tradingweb_ref.financial_statement_layouts
                            (stmt_type, financial_schema, field_code, section, display_order,
                             indent_level, is_total_row, is_active, updated_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, true, now())
                        ON CONFLICT (stmt_type, financial_schema, normalized_field_code)
                        DO UPDATE SET
                            field_code = EXCLUDED.field_code,
                            section = EXCLUDED.section,
                            display_order = EXCLUDED.display_order,
                            indent_level = EXCLUDED.indent_level,
                            is_total_row = EXCLUDED.is_total_row,
                            is_active = true,
                            updated_at = now()
                        """,
                        [
                            record["stmt_type"],
                            record["financial_schema"],
                            record["field_code"],
                            record["section"],
                            record["display_order"],
                            record["indent_level"],
                            record["is_total_row"],
                        ],
                    )

        clear_financial_field_registry_cache()
        self.stdout.write(
            self.style.SUCCESS(
                f"Synced {len(records)} financial field translations and {len(layout_records)} layouts"
            )
        )
