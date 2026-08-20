"""
Import backfilled index OHLCV JSON files into PostgreSQL market_daily.price_history.

Reads JSON files from output/index_backfill/ and UPSERTs into the database.
Designed to run on VPS via SSH, or locally with SSH tunnel to port 15432.

Usage:
    # Copy JSON files to VPS first, then:
    python scripts/import_index_to_db.py --dsn "host=127.0.0.1 port=5432 dbname=openclaw user=openclaw password=<pw>"

    # Or run locally with SSH tunnel:
    python scripts/import_index_to_db.py --dsn "host=127.0.0.1 port=15432 dbname=openclaw user=openclaw password=<pw>"

    # Dry run (preview only):
    python scripts/import_index_to_db.py --dry-run
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
import psycopg2.extras

logger = logging.getLogger(__name__)

UPSERT_SQL = """
INSERT INTO market_daily.price_history (
    symbol, instrument_type, organ_code, trading_date,
    open_price, high_price, low_price, close_price, volume,
    com_group_code, source, observed_at, data_status, updated_at
)
VALUES (
    %(symbol)s, %(instrument_type)s, %(organ_code)s, %(trading_date)s,
    %(open_price)s, %(high_price)s, %(low_price)s, %(close_price)s, %(volume)s,
    %(com_group_code)s, %(source)s, %(observed_at)s, %(data_status)s, %(updated_at)s
)
ON CONFLICT (symbol, trading_date, instrument_type) DO UPDATE SET
    open_price = EXCLUDED.open_price,
    high_price = EXCLUDED.high_price,
    low_price = EXCLUDED.low_price,
    close_price = EXCLUDED.close_price,
    volume = EXCLUDED.volume,
    source = EXCLUDED.source,
    updated_at = EXCLUDED.updated_at
WHERE market_daily.price_history.source = 'vietcap_gap_chart_backfill'
   OR market_daily.price_history.close_price IS NULL
"""


def load_json_files(input_dir: Path) -> dict[str, list[dict]]:
    """Load all index JSON files from the backfill output directory."""
    result = {}
    for f in sorted(input_dir.glob("*.json")):
        if f.name.startswith("_"):
            continue
        symbol = f.stem
        with open(f, encoding="utf-8") as fh:
            rows = json.load(fh)
        if rows:
            result[symbol] = rows
    return result


def prepare_rows(rows: list[dict]) -> list[dict]:
    """Convert JSON rows to DB-ready parameter dicts."""
    now = datetime.now(timezone.utc)
    prepared = []
    for r in rows:
        prepared.append({
            "symbol": r["symbol"],
            "instrument_type": "index",
            "organ_code": None,
            "trading_date": r["trading_date"],
            "open_price": r.get("open_price"),
            "high_price": r.get("high_price"),
            "low_price": r.get("low_price"),
            "close_price": r["close_price"],
            "volume": r.get("volume"),
            "com_group_code": None,
            "source": "vietcap_gap_chart_backfill",
            "observed_at": now,
            "data_status": "success",
            "updated_at": now,
        })
    return prepared


def import_to_db(dsn: str, all_data: dict[str, list[dict]], dry_run: bool = False):
    """Import all index data into PostgreSQL."""
    if dry_run:
        for symbol, rows in sorted(all_data.items()):
            prepared = prepare_rows(rows)
            logger.info("  [DRY RUN] %s: %d rows (%s → %s)",
                        symbol, len(prepared),
                        prepared[0]["trading_date"], prepared[-1]["trading_date"])
        return

    conn = psycopg2.connect(dsn)
    conn.autocommit = False
    cur = conn.cursor()

    try:
        total_inserted = 0
        total_updated = 0

        for symbol, rows in sorted(all_data.items()):
            prepared = prepare_rows(rows)

            # Check existing count before insert
            cur.execute(
                "SELECT COUNT(*) FROM market_daily.price_history "
                "WHERE symbol = %s AND instrument_type = 'index'",
                [symbol],
            )
            existing_count = cur.fetchone()[0]

            # Batch upsert
            psycopg2.extras.execute_batch(cur, UPSERT_SQL, prepared, page_size=500)
            conn.commit()

            # Check new count
            cur.execute(
                "SELECT COUNT(*) FROM market_daily.price_history "
                "WHERE symbol = %s AND instrument_type = 'index'",
                [symbol],
            )
            new_count = cur.fetchone()[0]
            inserted = new_count - existing_count
            updated = len(prepared) - inserted

            total_inserted += max(0, inserted)
            total_updated += max(0, updated)

            logger.info("  ✅ %s: %d rows → %d new, %d updated (total in DB: %d)",
                        symbol, len(prepared), max(0, inserted), max(0, updated), new_count)

        logger.info("\nTotal: %d inserted, %d updated", total_inserted, total_updated)

    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="Import index backfill JSON to PostgreSQL")
    parser.add_argument(
        "--dsn", default="",
        help="PostgreSQL DSN. Can also set via POSTGRES_DSN env var.",
    )
    parser.add_argument(
        "--input-dir", default="output/index_backfill",
        help="Directory containing JSON files from backfill script",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper()),
        format="%(asctime)s %(levelname)s %(message)s",
    )

    dsn = args.dsn or os.getenv("POSTGRES_DSN", "")
    input_dir = Path(args.input_dir)

    if not input_dir.exists():
        logger.error("Input directory not found: %s", input_dir)
        return 1

    logger.info("=" * 60)
    logger.info("Import Index Backfill → PostgreSQL")
    logger.info("=" * 60)
    logger.info("Input: %s", input_dir)
    logger.info("DSN:   %s", "***" if dsn else "(none)")

    all_data = load_json_files(input_dir)
    total_rows = sum(len(v) for v in all_data.values())
    logger.info("Loaded %d indices, %d total rows", len(all_data), total_rows)

    if not all_data:
        logger.warning("No JSON files found")
        return 1

    for sym, rows in sorted(all_data.items()):
        logger.info("  %s: %d rows [%s → %s]",
                    sym, len(rows), rows[0]["trading_date"], rows[-1]["trading_date"])

    if args.dry_run or not dsn:
        if not dsn:
            logger.info("\nNo DSN provided — showing dry run only")
        import_to_db(dsn, all_data, dry_run=True)
        return 0

    import_to_db(dsn, all_data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
