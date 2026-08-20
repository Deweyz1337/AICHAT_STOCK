from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand
from django.db import connection

from clawdata.financial_field_registry import get_financial_field_registry, normalize_field_code


def find_missing_catalog_codes(
    catalog_rows: list[dict[str, Any]],
    registry: dict[str, dict[str, str]],
) -> list[dict[str, Any]]:
    registry_codes = {normalize_field_code(code) for code in registry}
    missing = []
    for row in catalog_rows:
        code = normalize_field_code(row["field_code"])
        if code not in registry_codes:
            missing.append(row)
    return sorted(missing, key=lambda item: int(item.get("row_count") or 0), reverse=True)


class Command(BaseCommand):
    help = "Export fiintrade catalog fields that are missing TRADINGWEB translations."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output",
            default="tools/financial_fields/missing_financial_field_translations.csv",
        )

    def handle(self, *args, **options):
        with connection.cursor() as cursor:
            cursor.execute("SET statement_timeout TO '30s'")
            cursor.execute(
                """
                SELECT
                    stmt_type, field_code, prefix, scope, row_count, symbol_count,
                    period_count, year_min, year_max, latest_year, latest_period,
                    latest_frequency, label, unit_note
                FROM equity_core.fiintrade_field_catalog
                ORDER BY stmt_type, field_code
                """
            )
            columns = [col[0] for col in cursor.description]
            catalog_rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

        missing = find_missing_catalog_codes(catalog_rows, get_financial_field_registry())
        output_path = Path(options["output"])
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with output_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=[
                "stmt_type", "field_code", "prefix", "scope", "row_count",
                "symbol_count", "period_count", "year_min", "year_max",
                "latest_year", "latest_period", "latest_frequency", "label", "unit_note",
            ])
            writer.writeheader()
            writer.writerows(missing)

        self.stdout.write(self.style.SUCCESS(f"Exported {len(missing)} missing fields to {output_path}"))
