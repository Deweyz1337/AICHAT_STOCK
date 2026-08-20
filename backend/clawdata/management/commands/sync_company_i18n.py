from __future__ import annotations

import csv
import hashlib
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import ProgrammingError, connection, transaction


DEFAULT_COMPANY_I18N_PATH = (
    Path(__file__).resolve().parents[4]
    / "data"
    / "companies"
    / "companies_i18n.csv"
)

CSV_COLUMNS = {
    "ticker": "Mã",
    "name_vi": "Tên công ty tiếng việt",
    "name_en": "Tên công ty tiếng Anh",
    "name_zh_cn": "Tên công ty tiếng Trung",
    "name_zh_tw": "Tên công ty tiếng Đài",
}


class Command(BaseCommand):
    help = "Sync company multilingual names into tradingweb_ref.company_i18n."

    def add_arguments(self, parser):
        parser.add_argument("--csv", default=str(DEFAULT_COMPANY_I18N_PATH))
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        csv_path = Path(options["csv"])
        if not csv_path.exists():
            raise CommandError(f"CSV file not found: {csv_path}")

        csv_text = csv_path.read_text(encoding="utf-8-sig")
        source_hash = hashlib.sha256(csv_text.encode("utf-8")).hexdigest()
        records = self._read_records(csv_path)

        if options["dry_run"]:
            self.stdout.write(f"Validated {len(records)} company i18n records from {csv_path}")
            return

        try:
            self._sync_records(records, csv_path.name, source_hash)
        except ProgrammingError as exc:
            raise CommandError(
                "Unable to create or update tradingweb_ref.company_i18n with the "
                f"current database role: {exc}"
            ) from exc

        self.stdout.write(self.style.SUCCESS(f"Synced {len(records)} company i18n records"))

    def _sync_records(
        self,
        records: list[dict[str, str | None]],
        source_name: str,
        source_hash: str,
    ) -> None:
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
                    CREATE TABLE IF NOT EXISTS tradingweb_ref.company_i18n (
                        ticker text PRIMARY KEY,
                        name_vi text NOT NULL,
                        name_en text,
                        name_zh_cn text,
                        name_zh_tw text,
                        source_name text NOT NULL DEFAULT 'companies_i18n.csv',
                        source_hash text,
                        is_active boolean NOT NULL DEFAULT true,
                        created_at timestamptz NOT NULL DEFAULT now(),
                        updated_at timestamptz NOT NULL DEFAULT now()
                    )
                    """
                )
                cursor.execute(
                    """
                    CREATE INDEX IF NOT EXISTS company_i18n_active_idx
                    ON tradingweb_ref.company_i18n (is_active, ticker)
                    """
                )

                for record in records:
                    cursor.execute(
                        """
                        INSERT INTO tradingweb_ref.company_i18n
                            (ticker, name_vi, name_en, name_zh_cn, name_zh_tw,
                             source_name, source_hash, is_active, updated_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, true, now())
                        ON CONFLICT (ticker)
                        DO UPDATE SET
                            name_vi = EXCLUDED.name_vi,
                            name_en = EXCLUDED.name_en,
                            name_zh_cn = EXCLUDED.name_zh_cn,
                            name_zh_tw = EXCLUDED.name_zh_tw,
                            source_name = EXCLUDED.source_name,
                            source_hash = EXCLUDED.source_hash,
                            is_active = true,
                            updated_at = now()
                        """,
                        [
                            record["ticker"],
                            record["name_vi"],
                            record["name_en"],
                            record["name_zh_cn"],
                            record["name_zh_tw"],
                            source_name,
                            source_hash,
                        ],
                    )

    def _read_records(self, csv_path: Path) -> list[dict[str, str | None]]:
        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            required = set(CSV_COLUMNS.values())
            missing = required - set(reader.fieldnames or [])
            if missing:
                raise CommandError(f"CSV missing columns: {', '.join(sorted(missing))}")

            records = []
            for row_number, row in enumerate(reader, start=2):
                ticker = (row.get(CSV_COLUMNS["ticker"]) or "").strip().upper()
                name_vi = (row.get(CSV_COLUMNS["name_vi"]) or "").strip()
                if not ticker or not name_vi:
                    raise CommandError(f"row {row_number}: ticker and Vietnamese name are required")
                records.append({
                    "ticker": ticker,
                    "name_vi": name_vi,
                    "name_en": (row.get(CSV_COLUMNS["name_en"]) or "").strip() or None,
                    "name_zh_cn": (row.get(CSV_COLUMNS["name_zh_cn"]) or "").strip() or None,
                    "name_zh_tw": (row.get(CSV_COLUMNS["name_zh_tw"]) or "").strip() or None,
                })

        return records
