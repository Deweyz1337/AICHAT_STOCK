from __future__ import annotations

import json

import psycopg


def main() -> None:
    symbol = "SSI"
    checks = {
        "daily_default": """
            SELECT trading_date, open_price, high_price, low_price, close_price, volume
            FROM market_daily.price_history
            WHERE symbol = %s
            ORDER BY trading_date DESC
            LIMIT 5
        """,
        "daily_unadjusted": """
            SELECT
                trading_date,
                unadjusted_open_price,
                unadjusted_high_price,
                unadjusted_low_price,
                unadjusted_close_price,
                adjustment_factor,
                adjustment_policy,
                adjustment_quality,
                adjustment_version
            FROM market_daily.price_history
            WHERE symbol = %s
            ORDER BY trading_date DESC
            LIMIT 5
        """,
        "events": """
            SELECT timeline_id, event_type, event_date, event_title, marker_label
            FROM tradingweb_events.company_event_timeline
            WHERE symbol = %s
            ORDER BY event_date DESC NULLS LAST, timeline_id DESC
            LIMIT 5
        """,
        "dividends": """
            SELECT action_id, exright_date, cash_amount_vnd, yield_pct, audit_status
            FROM tradingweb_events.cash_dividend_yield
            WHERE symbol = %s
            ORDER BY exright_date DESC
            LIMIT 5
        """,
        "status": """
            SELECT
                COUNT(*) AS price_rows_total,
                COUNT(*) FILTER (
                    WHERE adjustment_policy = 'ssi_adjusted_to_unadjusted_v1'
                      AND adjustment_version = 'ssi_inferred_v1'
                      AND unadjusted_close_price IS NOT NULL
                ) AS price_rows_materialized,
                (
                    SELECT COUNT(*)
                    FROM tradingweb_events.price_adjustment_factor af
                    WHERE af.symbol = %s AND af.formula_version = 'ssi_inferred_v1'
                ) AS factor_count,
                (
                    SELECT COUNT(*)
                    FROM tradingweb_events.price_adjustment_factor afr
                    WHERE afr.symbol = %s AND afr.audit_status IN ('needs_review', 'failed')
                ) AS factor_review_count,
                (
                    SELECT MAX(af.exright_date)
                    FROM tradingweb_events.price_adjustment_factor af
                    WHERE af.symbol = %s AND af.formula_version = 'ssi_inferred_v1'
                ) AS latest_factor_date,
                (
                    SELECT MAX(ph2.trading_date)
                    FROM market_daily.price_history ph2
                    WHERE ph2.symbol = %s
                      AND ph2.adjustment_policy = 'ssi_adjusted_to_unadjusted_v1'
                      AND ph2.adjustment_version = 'ssi_inferred_v1'
                      AND ph2.unadjusted_close_price IS NOT NULL
                ) AS latest_materialized_date
            FROM market_daily.price_history ph
            WHERE ph.symbol = %s
        """,
    }
    with psycopg.connect("dbname=openclaw user=ubuntu") as conn:
        with conn.cursor() as cur:
            for name, sql in checks.items():
                params = [symbol] * sql.count("%s")
                cur.execute(sql, params)
                rows = cur.fetchall()
                print(f"## {name}")
                print(json.dumps([tuple(map(str, row)) for row in rows], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
