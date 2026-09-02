"""Read-only structured facts for extended deterministic Chat capabilities."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from clawdata.db import structured_connection

from clawdata.financial_facts import fetch_financial_facts


def _decimal_string(value: Any) -> str | None:
    if value is None:
        return None
    return format(Decimal(str(value)), "f")


def _normalize_valuation_values(item: dict[str, Any]) -> dict[str, Any]:
    """Map CLAW storage units to explicit Chat-domain semantics.

    The source column named ``ps`` is sales per share (VND), not the P/S
    multiple.  Percentage fields are stored as fractions in the canonical
    snapshot.  Normalize both at the adapter boundary so renderers cannot
    accidentally attach financially incorrect labels or units.
    """

    normalized = dict(item)
    sales_per_share = normalized.pop("ps", None)
    if sales_per_share is not None:
        normalized["sales_per_share"] = _decimal_string(sales_per_share)
    for key in ("free_float_rate", "foreign_pct"):
        value = normalized.get(key)
        if value is not None:
            decimal = Decimal(str(value))
            normalized[key] = _decimal_string(decimal * 100 if abs(decimal) <= 1 else decimal)
    return normalized


def fetch_financial_performance_summary(ticker: str, as_of: str) -> dict[str, Any]:
    payload = fetch_financial_facts(
        ticker,
        ["operating_revenue", "profit_before_tax", "net_income_after_tax", "net_margin", "operating_cash_flow"],
        as_of,
    )
    return {**payload, "source": "equity_core.stock_statements,equity_ratios.stock_ratios"}


def fetch_valuation_snapshot(ticker: str, as_of: str) -> dict[str, Any]:
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '8s'")
        cursor.execute(
            f"""
            SELECT symbol, trading_date, market_cap, pe_ttm, pb, ps,
                   book_value_per_share, outstanding_shares, free_float_rate,
                   foreign_pct
            FROM market_daily.valuation_snapshot
            WHERE symbol = %s AND trading_date <= %s
            ORDER BY trading_date DESC
            LIMIT 1
            """,
            [ticker.upper(), as_of],
        )
        row = cursor.fetchone()
        columns = [col[0] for col in cursor.description] if cursor.description else []
    if row is None:
        return {"ok": False, "ticker": ticker.upper(), "requested_date": as_of, "error": "VALUATION_NOT_FOUND"}
    item = dict(zip(columns, row))
    trading_date = item.pop("trading_date")
    item = _normalize_valuation_values(item)
    for key in tuple(item):
        if key != "symbol" and item[key] is not None:
            item[key] = _decimal_string(item[key])
    return {
        "ok": True,
        "ticker": ticker.upper(),
        "requested_date": as_of,
        "trading_date": trading_date.isoformat(),
        "values": item,
        "source": "market_daily.valuation_snapshot",
    }


def fetch_company_profile(ticker: str) -> dict[str, Any] | None:
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '8s'")
        cursor.execute(
            """
            SELECT sp.symbol, sp.organ_name, sp.organ_short_name,
                   COALESCE(ci.name_vi, sp.organ_short_name, sp.organ_name) AS company_name_vi,
                   ci.name_en AS company_name_en, ci.name_zh_cn AS company_name_zh_cn,
                   ci.name_zh_tw AS company_name_zh_tw,
                   ci.source_name AS company_i18n_source, ci.updated_at AS company_i18n_updated_at,
                   sp.com_type,
                   sp.com_group_code, sp.organ_type_code, sp.icb_code,
                   sp.icb_code_l3, sp.growth_grade, sp.value_grade,
                   sp.momentum_grade, sp.vgm_grade, sp.control_status,
                   i.icb_name, i.icb_short_name, i.icb_code_path, i.icb_name_path,
                   COALESCE(ii.name_vi, i.icb_name) AS industry_name_vi,
                   ii.name_en AS industry_name_en, ii.name_zh_cn AS industry_name_zh_cn,
                   ii.name_zh_tw AS industry_name_zh_tw, ii.updated_at AS industry_i18n_updated_at,
                   sp.updated_at
            FROM equity_core.stock_profile sp
            LEFT JOIN equity_core.icb_industry i ON i.icb_code = sp.icb_code_l3
            LEFT JOIN tradingweb_ref.company_i18n ci
              ON ci.ticker = sp.symbol AND ci.is_active = true
            LEFT JOIN tradingweb_ref.icb_i18n ii
              ON ii.icb_code = sp.icb_code_l3 AND ii.is_active = true
            WHERE sp.symbol = %s
            LIMIT 1
            """,
            [ticker.upper()],
        )
        row = cursor.fetchone()
        columns = [col[0] for col in cursor.description] if cursor.description else []
    if row is None:
        return None
    item = dict(zip(columns, row))
    for key in ("updated_at", "company_i18n_updated_at", "industry_i18n_updated_at"):
        if item.get(key) is not None:
            item[key] = item[key].isoformat()
    item["company_name_i18n"] = {
        "vi": item.pop("company_name_vi", None), "en": item.pop("company_name_en", None),
        "zh-CN": item.pop("company_name_zh_cn", None), "zh-TW": item.pop("company_name_zh_tw", None),
    }
    item["industry_name_i18n"] = {
        "vi": item.pop("industry_name_vi", None), "en": item.pop("industry_name_en", None),
        "zh-CN": item.pop("industry_name_zh_cn", None), "zh-TW": item.pop("industry_name_zh_tw", None),
    }
    item["source"] = "equity_core.stock_profile,equity_core.icb_industry,tradingweb_ref.company_i18n,tradingweb_ref.icb_i18n"
    return item


def fetch_corporate_action_history(ticker: str, as_of: str, limit: int = 20, *, action_types: tuple[str, ...] = (), fetch_all: bool = False) -> dict[str, Any]:
    limit = max(1, min(int(limit), 500))
    type_clause = "AND ca.action_type = ANY(%s)" if action_types else ""
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '8s'")
        cursor.execute(
            f"""
            SELECT ca.action_id, ca.action_type, ca.event_code, ca.event_name, ca.event_title,
                   ti.event_title_vi, ti.title_en, ti.title_zh_cn, ti.title_zh_tw,
                   ti.translation_id, ti.confidence AS translation_confidence,
                   ti.verification_status AS translation_status,
                   ca.exright_date, ca.record_date, ca.payment_or_issue_date, ca.public_date,
                   ca.cash_amount_vnd, ca.stock_ratio, ca.rights_ratio,
                   ca.rights_issue_price_vnd, ca.is_price_adjusting, ca.source,
                   ca.parser_version, ca.parse_confidence, ca.parse_status
            FROM tradingweb_events.corporate_action_normalized ca
            LEFT JOIN LATERAL (
                SELECT event_title_vi, title_en, title_zh_cn, title_zh_tw,
                       translation_id, confidence, verification_status
                FROM tradingweb_ref.company_event_title_i18n
                WHERE action_id = ca.action_id
                  AND is_active = true
                  AND verification_status = 'verified'
                ORDER BY updated_at DESC, translation_id DESC
                LIMIT 1
            ) ti ON true
            WHERE ca.symbol = %s
              AND ca.parse_status = 'parsed'
              AND COALESCE(ca.exright_date, ca.public_date, ca.record_date, ca.payment_or_issue_date) <= %s
              {type_clause}
            ORDER BY COALESCE(ca.exright_date, ca.public_date, ca.record_date, ca.payment_or_issue_date) DESC,
                     ca.action_id DESC
            LIMIT %s
            """,
            ([ticker.upper(), as_of, list(action_types), limit] if action_types else [ticker.upper(), as_of, limit]),
        )
        columns = [col[0] for col in cursor.description]
        raw_rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    rows = []
    for row in raw_rows:
        item = dict(row)
        for key in ("exright_date", "record_date", "payment_or_issue_date", "public_date"):
            if item.get(key) is not None:
                item[key] = item[key].isoformat()
        for key in ("cash_amount_vnd", "stock_ratio", "rights_ratio", "rights_issue_price_vnd", "parse_confidence", "translation_confidence"):
            item[key] = _decimal_string(item.get(key))
        item["event_title_i18n"] = {
            "vi": item.pop("event_title_vi", None) or item.get("event_title"),
            "en": item.pop("title_en", None) or item.get("event_title"),
            "zh-CN": item.pop("title_zh_cn", None) or item.get("event_title"),
            "zh-TW": item.pop("title_zh_tw", None) or item.get("event_title"),
        }
        rows.append(item)
    return {
        "ok": bool(rows), "ticker": ticker.upper(), "as_of": as_of, "rows": rows,
        "source": "tradingweb_events.corporate_action_normalized,tradingweb_ref.company_event_title_i18n",
        "future_events_included": False,
        "complete": bool(fetch_all and len(rows) < limit),
    }


def fetch_factor_ranking_snapshot(as_of: str, limit: int = 10) -> dict[str, Any]:
    limit = max(1, min(int(limit), 30))
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '8s'")
        cursor.execute(
            """
            WITH target AS (
                SELECT max(trading_date) AS trading_date
                FROM tradingweb_ref.factor_stock_rank
                WHERE trading_date <= %s
            )
            SELECT r.trading_date, r.symbol, r.ic_score, r.rank, r.quintile,
                   r.top_factors, r.eval_horizon, r.computed_at
            FROM tradingweb_ref.factor_stock_rank r
            JOIN target t ON t.trading_date = r.trading_date
            ORDER BY r.rank ASC, r.symbol ASC
            LIMIT %s
            """,
            [as_of, limit],
        )
        columns = [col[0] for col in cursor.description]
        raw_rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    rows = []
    for row in raw_rows:
        item = dict(row)
        item["trading_date"] = item["trading_date"].isoformat()
        item["ic_score"] = _decimal_string(item.get("ic_score"))
        if item.get("computed_at") is not None:
            item["computed_at"] = item["computed_at"].isoformat()
        rows.append(item)
    return {
        "ok": bool(rows), "requested_date": as_of,
        "trading_date": rows[0]["trading_date"] if rows else None,
        "rows": rows, "universe_size": 100, "eval_horizon": 20,
        "source": "tradingweb_ref.factor_stock_rank",
    }
