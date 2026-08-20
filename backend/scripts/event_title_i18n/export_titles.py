from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from scripts.event_title_i18n.common import (
    build_connection_kwargs,
    source_row_from_db,
    utc_now_iso,
    write_csv,
    write_json,
    write_jsonl,
)

SOURCE_QUERY = """
SELECT timeline_id, action_id, symbol, event_date, event_type, event_code, event_title, source
FROM tradingweb_events.company_event_timeline
WHERE event_title IS NOT NULL
  AND btrim(event_title) <> ''
ORDER BY symbol ASC, event_date ASC, timeline_id ASC
"""

SOURCE_QUERY_WITH_LIMIT = """
SELECT timeline_id, action_id, symbol, event_date, event_type, event_code, event_title, source
FROM tradingweb_events.company_event_timeline
WHERE event_title IS NOT NULL
  AND btrim(event_title) <> ''
ORDER BY symbol ASC, event_date ASC, timeline_id ASC
LIMIT %(limit)s
"""


def fetch_event_titles(limit: int | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    connection_kwargs = build_connection_kwargs()
    query = SOURCE_QUERY_WITH_LIMIT if limit else SOURCE_QUERY
    params = {"limit": limit} if limit else None
    with psycopg.connect(**connection_kwargs, row_factory=dict_row) as conn:
        with conn.cursor() as cursor:
            cursor.execute("SET statement_timeout TO '30s'")
            cursor.execute("SELECT current_database() AS database_name, current_user AS user_name")
            db_info = dict(cursor.fetchone())
            cursor.execute(query, params)
            rows = [source_row_from_db(dict(row)) for row in cursor.fetchall()]
    return rows, db_info


def write_export(output_dir: Path, rows: list[dict[str, Any]], db_info: dict[str, Any], limit: int | None) -> dict[str, Any]:
    source_dir = output_dir / "source"
    jsonl_path = source_dir / "event_titles.jsonl"
    csv_path = source_dir / "event_titles.csv"
    manifest_path = source_dir / "translation_manifest.json"
    write_jsonl(jsonl_path, rows)
    write_csv(
        csv_path,
        rows,
        [
            "translation_id",
            "timeline_id",
            "action_id",
            "symbol",
            "event_date",
            "event_type",
            "event_code",
            "event_title_vi",
            "title_hash",
            "numeric_tokens",
            "source",
        ],
    )
    manifest = {
        "generated_at": utc_now_iso(),
        "database": db_info.get("database_name"),
        "database_user": db_info.get("user_name"),
        "source_table": "tradingweb_events.company_event_timeline",
        "source_count": len(rows),
        "limit": limit,
        "jsonl_path": str(jsonl_path),
        "csv_path": str(csv_path),
        "languages_required": ["en", "cn", "tw"],
    }
    write_json(manifest_path, manifest)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Export event titles from VPS PostgreSQL for local translation.")
    parser.add_argument("--output-dir", default="output/event_title_i18n")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    limit = args.limit if args.limit > 0 else None
    rows, db_info = fetch_event_titles(limit=limit)
    manifest = write_export(Path(args.output_dir), rows, db_info, limit)
    print(f"exported {manifest['source_count']} event titles from {manifest['source_table']}")
    print(f"jsonl: {manifest['jsonl_path']}")
    print(f"csv: {manifest['csv_path']}")


if __name__ == "__main__":
    main()

