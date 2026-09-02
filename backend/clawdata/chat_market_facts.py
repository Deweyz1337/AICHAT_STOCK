"""Read-only, date-explicit market facts for the chat product."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from clawdata.db import structured_connection


def _rows(cursor) -> list[dict[str, Any]]:
    columns = [col[0] for col in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def _decimal_string(value: Any) -> str | None:
    if value is None:
        return None
    return format(Decimal(str(value)), "f")


def fetch_market_daily_summary(requested_date: str) -> dict[str, Any]:
    """Return the most recent completed market session on/before a user date."""
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '8s'")
        cursor.execute(
            """
            WITH target AS (
                SELECT max(trading_date) AS trading_date
                FROM market_daily.equity_trading_stats
                WHERE trading_date <= %s
            ), index_row AS (
                SELECT p.trading_date, p.close_price,
                       prev.close_price AS previous_close
                FROM market_daily.price_history p
                JOIN target t ON t.trading_date = p.trading_date
                LEFT JOIN LATERAL (
                    SELECT close_price
                    FROM market_daily.price_history prior
                    WHERE prior.symbol = p.symbol AND prior.trading_date < p.trading_date
                    ORDER BY prior.trading_date DESC LIMIT 1
                ) prev ON true
                WHERE p.symbol = 'VNINDEX'
            ), breadth AS (
                SELECT e.trading_date,
                       count(*) FILTER (WHERE e.pct_price_change > 0) AS advances,
                       count(*) FILTER (WHERE e.pct_price_change < 0) AS declines,
                       count(*) FILTER (WHERE e.pct_price_change = 0) AS unchanged,
                       sum(e.total_value) AS total_value,
                       sum(e.total_volume) AS total_volume,
                       sum(e.foreign_buy_value - e.foreign_sell_value) AS foreign_net
                FROM market_daily.equity_trading_stats e
                JOIN target t ON t.trading_date = e.trading_date
                GROUP BY e.trading_date
            )
            SELECT t.trading_date, i.close_price, i.previous_close,
                   b.advances, b.declines, b.unchanged, b.total_value,
                   b.total_volume, b.foreign_net
            FROM target t
            LEFT JOIN index_row i ON i.trading_date = t.trading_date
            LEFT JOIN breadth b ON b.trading_date = t.trading_date
            """,
            [requested_date],
        )
        rows = _rows(cursor)
    if not rows or rows[0].get("trading_date") is None:
        return {"ok": False, "error": "MARKET_SESSION_NOT_FOUND", "requested_date": requested_date}
    row = rows[0]
    close, previous = row.get("close_price"), row.get("previous_close")
    change_pct = (
        (Decimal(str(close)) / Decimal(str(previous)) - Decimal("1")) * Decimal("100")
        if close is not None and previous not in (None, 0)
        else None
    )
    session_date = row["trading_date"].isoformat()
    return {
        "ok": True,
        "requested_date": requested_date,
        "trading_date": session_date,
        "used_previous_trading_session": session_date != requested_date,
        "vn_index": {"close": _decimal_string(close), "change_pct": _decimal_string(change_pct)},
        "breadth": {key: int(row[key] or 0) for key in ("advances", "declines", "unchanged")},
        "liquidity": {
            "total_value": _decimal_string(row.get("total_value")),
            "total_volume": _decimal_string(row.get("total_volume")),
        },
        "foreign_net": _decimal_string(row.get("foreign_net")),
        "source": "market_daily.price_history,equity_trading_stats",
    }


def rank_cash_dividend_yield(*, as_of_date: str, limit: int = 10) -> dict[str, Any]:
    """Rank trailing cash dividends against the as-of close; never a forecast.

    `cash_dividend_yield.yield_pct` is an event-time yield, calculated from the
    close immediately before each ex-right date.  Summing those percentages is
    not a current TTM yield.  This query instead sums recorded cash per share
    for the trailing window and divides it by the requested session's close.
    """
    limit = max(1, min(int(limit), 30))
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '8s'")
        cursor.execute(
            """
            WITH target AS (
                SELECT max(trading_date) AS trading_date
                FROM market_daily.equity_trading_stats
                WHERE trading_date <= %s
            )
            SELECT y.symbol AS ticker,
                   (sum(y.cash_amount_vnd) / NULLIF(p.close_price * 1000, 0)) * 100
                       AS cash_dividend_yield_ttm_pct,
                   sum(y.cash_amount_vnd) AS cash_dividend_ttm_per_share,
                   p.close_price * 1000 AS reference_close_vnd,
                   count(*) AS cash_dividend_events,
                   max(y.exright_date) AS latest_exright_date
            FROM tradingweb_events.cash_dividend_yield y
            JOIN target t ON y.exright_date BETWEEN t.trading_date - interval '365 days' AND t.trading_date
            JOIN market_daily.price_history p
              ON p.symbol = y.symbol AND p.trading_date = t.trading_date
            WHERE y.cash_amount_vnd IS NOT NULL AND y.cash_amount_vnd > 0
              AND p.close_price IS NOT NULL AND p.close_price > 0
            GROUP BY y.symbol, p.close_price
            ORDER BY (sum(y.cash_amount_vnd) / NULLIF(p.close_price * 1000, 0)) DESC, y.symbol ASC
            LIMIT %s
            """,
            [as_of_date, limit],
        )
        rows = _rows(cursor)
        cursor.execute(
            "SELECT max(trading_date) FROM market_daily.equity_trading_stats WHERE trading_date <= %s",
            [as_of_date],
        )
        target = cursor.fetchone()[0]
    if target is None:
        return {"ok": False, "error": "MARKET_SESSION_NOT_FOUND", "requested_date": as_of_date, "rows": []}
    return {
        "ok": True,
        "requested_date": as_of_date,
        "as_of_date": target.isoformat(),
        "used_previous_trading_session": target.isoformat() != as_of_date,
        "methodology": "trailing_12_month_recorded_cash_dividend_per_as_of_close",
        "rows": [
            {
                **row,
                "cash_dividend_yield_ttm_pct": _decimal_string(row["cash_dividend_yield_ttm_pct"]),
                "cash_dividend_ttm_per_share": _decimal_string(row["cash_dividend_ttm_per_share"] or 0),
                "reference_close_vnd": _decimal_string(row["reference_close_vnd"]),
                "cash_dividend_events": int(row["cash_dividend_events"]),
                "latest_exright_date": row["latest_exright_date"].isoformat() if row.get("latest_exright_date") else None,
            }
            for row in rows
        ],
        "source": "tradingweb_events.cash_dividend_yield",
    }
