from __future__ import annotations

import csv
import json
from pathlib import Path

import psycopg


OUTPUT_DIR = Path("/home/ubuntu/tradingweb_backfill/output/raw_field_audit_20260607")


SUMMARY_SQL = """
WITH raw AS (
    SELECT
        event_list_code,
        provider_event_code,
        nullif(btrim(coalesce(event_name, '')), '') AS event_name,
        nullif(btrim(coalesce(event_title, '')), '') AS event_title,
        nullif(btrim(coalesce(value_text, '')), '') AS value_text,
        nullif(btrim(coalesce(ratio_text, '')), '') AS ratio_text,
        nullif(btrim(coalesce(raw_event_description, '')), '') AS raw_event_description,
        public_date,
        issue_date,
        exright_date,
        record_date,
        raw_payload
    FROM tradingweb_events.corporate_action_raw
)
SELECT
    coalesce(event_list_code, '<null>') AS event_list_code,
    count(*) AS rows,
    count(*) FILTER (WHERE event_name IS NOT NULL) AS event_name_present,
    count(*) FILTER (WHERE event_title IS NOT NULL) AS event_title_present,
    count(*) FILTER (WHERE raw_event_description IS NOT NULL) AS description_present,
    count(*) FILTER (WHERE value_text IS NOT NULL) AS value_present,
    count(*) FILTER (WHERE value_text IS NOT NULL AND value_text <> '0') AS value_nonzero,
    count(*) FILTER (WHERE ratio_text IS NOT NULL) AS ratio_present,
    count(*) FILTER (WHERE ratio_text IS NOT NULL AND ratio_text <> '0') AS ratio_nonzero,
    count(*) FILTER (WHERE public_date IS NOT NULL) AS public_date_present,
    count(*) FILTER (WHERE issue_date IS NOT NULL) AS issue_date_present,
    count(*) FILTER (WHERE exright_date IS NOT NULL) AS exright_date_present,
    count(*) FILTER (WHERE record_date IS NOT NULL) AS record_date_present,
    count(*) FILTER (WHERE raw_payload ? 'value') AS raw_has_value_key,
    count(*) FILTER (WHERE raw_payload ? 'ratio') AS raw_has_ratio_key,
    count(*) FILTER (WHERE raw_payload ? 'eventDescription') AS raw_has_description_key
FROM raw
GROUP BY coalesce(event_list_code, '<null>')
ORDER BY rows DESC, event_list_code
"""


PRICE_ADJUSTING_SQL = """
WITH raw AS (
    SELECT
        event_list_code,
        event_title,
        value_text,
        ratio_text,
        raw_event_description
    FROM tradingweb_events.corporate_action_raw
    WHERE event_list_code IN ('DIV', 'ISS')
)
SELECT
    event_list_code,
    count(*) AS rows,
    count(*) FILTER (WHERE nullif(btrim(coalesce(value_text, '')), '') IS NOT NULL AND value_text <> '0') AS value_nonzero,
    count(*) FILTER (WHERE nullif(btrim(coalesce(ratio_text, '')), '') IS NOT NULL AND ratio_text <> '0') AS ratio_nonzero,
    count(*) FILTER (WHERE nullif(btrim(coalesce(raw_event_description, '')), '') IS NOT NULL) AS description_present,
    count(*) FILTER (
        WHERE (coalesce(value_text, '') = '' OR value_text = '0')
          AND (coalesce(ratio_text, '') = '' OR ratio_text = '0')
          AND nullif(btrim(coalesce(raw_event_description, '')), '') IS NOT NULL
    ) AS economic_terms_likely_text_only
FROM raw
GROUP BY event_list_code
ORDER BY event_list_code
"""


SAMPLES_SQL = """
SELECT
    symbol,
    exright_date,
    event_list_code,
    event_title,
    value_text,
    ratio_text,
    left(regexp_replace(coalesce(raw_event_description, ''), '\\s+', ' ', 'g'), 400) AS description_sample
FROM tradingweb_events.corporate_action_raw
WHERE event_list_code IN ('DIV', 'ISS')
  AND (coalesce(value_text, '') = '' OR value_text = '0')
  AND (coalesce(ratio_text, '') = '' OR ratio_text = '0')
  AND nullif(btrim(coalesce(raw_event_description, '')), '') IS NOT NULL
ORDER BY symbol, exright_date NULLS LAST
LIMIT 80
"""


KEYS_SQL = """
SELECT key, count(*) AS rows
FROM tradingweb_events.corporate_action_raw r
CROSS JOIN LATERAL jsonb_object_keys(r.raw_payload) AS key
GROUP BY key
ORDER BY rows DESC, key
"""


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with psycopg.connect("dbname=openclaw user=ubuntu") as conn:
        summary = fetch_dicts(conn, SUMMARY_SQL)
        price_adjusting = fetch_dicts(conn, PRICE_ADJUSTING_SQL)
        samples = fetch_dicts(conn, SAMPLES_SQL)
        keys = fetch_dicts(conn, KEYS_SQL)

    payload = {
        "summary_by_event_code": summary,
        "price_adjusting_summary": price_adjusting,
        "raw_payload_keys": keys,
    }
    (OUTPUT_DIR / "raw_field_audit_summary.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    write_csv(OUTPUT_DIR / "raw_field_summary_by_event_code.csv", summary)
    write_csv(OUTPUT_DIR / "raw_price_adjusting_summary.csv", price_adjusting)
    write_csv(OUTPUT_DIR / "raw_text_only_samples.csv", samples)
    write_csv(OUTPUT_DIR / "raw_payload_keys.csv", keys)
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def fetch_dicts(conn: psycopg.Connection, sql: str) -> list[dict[str, object]]:
    with conn.cursor() as cursor:
        cursor.execute(sql)
        columns = [column.name for column in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
