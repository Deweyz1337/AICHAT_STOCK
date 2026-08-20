from __future__ import annotations

import json

import psycopg


SQL = """
SELECT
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
    g.event_count,
    g.action_ids,
    n.action_id,
    n.action_type,
    n.event_code,
    n.event_title,
    n.cash_amount_vnd AS n_cash,
    n.stock_ratio AS n_stock,
    n.rights_ratio AS n_rights,
    n.rights_issue_price_vnd AS n_rights_price,
    n.parse_status,
    r.value_text,
    r.ratio_text,
    r.raw_event_description
FROM tradingweb_events.price_adjustment_factor f
JOIN tradingweb_events.corporate_action_group g
  ON g.group_id = f.group_id
LEFT JOIN tradingweb_events.corporate_action_normalized n
  ON n.action_id = ANY(g.action_ids)
LEFT JOIN tradingweb_events.corporate_action_raw r
  ON r.raw_id = n.raw_id
WHERE f.formula_version = 'ssi_inferred_v1'
  AND f.audit_status IN ('failed', 'needs_review')
ORDER BY f.symbol, f.exright_date DESC, n.action_id
"""


def main() -> None:
    with psycopg.connect("dbname=openclaw user=ubuntu") as conn:
        with conn.cursor() as cursor:
            cursor.execute(SQL)
            columns = [column.name for column in cursor.description]
            rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    print(json.dumps(rows, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
