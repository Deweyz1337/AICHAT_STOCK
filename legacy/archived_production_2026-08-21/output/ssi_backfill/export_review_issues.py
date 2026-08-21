from __future__ import annotations

import csv
from pathlib import Path

from clawdata.ssi_backfill.psycopg_writers import connect


OUTPUT_DIR = Path("/home/ubuntu/tradingweb_backfill/output")


EXPORTS = {
    "review_parse_issues_20260607.csv": """
        select
          n.symbol,
          n.exright_date,
          n.action_type,
          n.event_code,
          n.event_title,
          n.parse_status,
          n.parse_confidence,
          i.issue_type,
          i.severity,
          i.message,
          r.provider_event_id,
          r.provider_event_code,
          r.event_list_code,
          r.value_text,
          r.ratio_text,
          r.raw_event_description,
          r.payload_hash
        from tradingweb_events.corporate_action_normalized n
        join tradingweb_events.corporate_action_raw r on r.raw_id = n.raw_id
        left join tradingweb_events.parse_issue i on i.action_id = n.action_id
        where n.parse_status <> 'parsed'
        order by n.symbol, n.exright_date nulls last, n.action_type, n.action_id
    """,
    "review_factor_issues_20260607.csv": """
        select
          f.symbol,
          f.exright_date,
          f.audit_status,
          f.audit_notes,
          f.prev_trading_date,
          f.prev_adjusted_close_vnd,
          f.future_cumulative_factor,
          f.cash_amount_vnd,
          f.stock_ratio,
          f.rights_ratio,
          f.rights_issue_price_vnd,
          f.single_event_factor,
          f.cumulative_factor_after_event,
          g.event_count,
          g.action_ids,
          g.source_summary
        from tradingweb_events.price_adjustment_factor f
        join tradingweb_events.corporate_action_group g on g.group_id = f.group_id
        where f.formula_version = 'ssi_inferred_v1'
          and f.audit_status in ('failed', 'needs_review')
        order by f.symbol, f.exright_date desc
    """,
}


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with connect(None) as conn:
        for filename, sql in EXPORTS.items():
            path = OUTPUT_DIR / filename
            with path.open("w", newline="", encoding="utf-8") as handle:
                cursor = conn.execute(sql)
                writer = csv.writer(handle)
                writer.writerow([column.name for column in cursor.description])
                rows = cursor.fetchall()
                writer.writerows(rows)
            print(f"{path} rows={len(rows)}")


if __name__ == "__main__":
    main()
