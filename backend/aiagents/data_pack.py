"""Deterministic CLAW data pack for TradingAgents runs (single source of truth)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from clawdata import ai_normalization as shared_normalization

logger = logging.getLogger(__name__)

FIXED_INDICATORS = (
    "close_10_ema",
    "close_50_sma",
    "close_200_sma",
    "macd",
    "macdh",
    "rsi",
    "boll",
    "boll_ub",
    "boll_lb",
    "atr",
    "vwma",
)

# Common VN report field codes / labels to keep in slim statements (best-effort).
KEY_FIELD_HINTS = (
    "revenue",
    "net_income",
    "profit",
    "equity",
    "cfo",
    "cash",
    "margin",
    "debt",
    "asset",
    "doanh thu",
    "lợi nhuận",
    "vốn chủ",
    "lưu chuyển",
    "nợ",
)

CASHFLOW_TOTAL_CODES = ("cfa18", "cfa26", "cfa34", "cfa35", "cfa38")
CASHFLOW_DEFINITIONS = {
    "cfa18": {"label": "CFO", "measurement_type": "period_flow"},
    "cfa26": {"label": "CFI", "measurement_type": "period_flow"},
    "cfa34": {"label": "CFF", "measurement_type": "period_flow"},
    "cfa35": {"label": "Net cash change", "measurement_type": "period_flow"},
    "cfa38": {"label": "Ending cash", "measurement_type": "point_in_time"},
}


def _json_default(value: Any):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime,)):
        return value.isoformat()
    return str(value)


def _safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        if isinstance(value, str) and not value.strip():
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _pick(row: dict[str, Any], *keys: str):
    lowered = {str(k).lower(): v for k, v in row.items()}
    for key in keys:
        if key in row:
            return row[key]
        if key.lower() in lowered:
            return lowered[key.lower()]
    return None


def _slim_statement_reports(reports: list[dict], max_quarters: int) -> list[dict]:
    slim: list[dict] = []
    for report in (reports or [])[:max_quarters]:
        values = report.get("values") or []
        kept = []
        for value in values:
            label = str(value.get("label") or value.get("label_en") or value.get("field_code") or "").lower()
            code = str(value.get("field_code") or "").lower()
            if any(h in label or h in code for h in KEY_FIELD_HINTS):
                kept.append(
                    {
                        "field_code": value.get("field_code"),
                        "label": value.get("label") or value.get("label_en"),
                        "value": value.get("value"),
                        "unit": value.get("unit"),
                    }
                )
        # Always keep a small head if nothing matched (avoid empty quarter)
        if not kept and values:
            for value in values[:12]:
                kept.append(
                    {
                        "field_code": value.get("field_code"),
                        "label": value.get("label") or value.get("label_en"),
                        "value": value.get("value"),
                        "unit": value.get("unit"),
                    }
                )
        slim.append(
            {
                "report_type": report.get("report_type"),
                "year": report.get("year"),
                "period": report.get("period"),
                "unit": report.get("unit") or "million VND",
                "values": kept,
            }
        )
    return slim


def _cashflow_summary(reports: list[dict], max_periods: int, frequency: str = "") -> list[dict]:
    """Keep audited cash-flow totals without carrying full statements."""
    summary: list[dict] = []
    for report in (reports or [])[:max_periods]:
        values = report.get("values") or []
        totals = {
            str(value.get("field_code")): value.get("value")
            for value in values
            if str(value.get("field_code") or "").lower() in CASHFLOW_TOTAL_CODES
        }
        if totals:
            summary.append(
                {
                    "year": report.get("year"),
                    "period": report.get("period"),
                    "frequency": report.get("frequency") or frequency,
                    "unit": "raw VND" if report.get("unit") in (None, 1, "1") else report.get("unit"),
                    "totals": totals,
                }
            )
    return summary


def _slim_fundamentals(payload: dict[str, Any], max_periods: int) -> dict[str, Any]:
    """Trim aligned ratio/industry series to the tier period budget."""
    if not isinstance(payload, dict):
        return {}
    out = {key: value for key, value in payload.items() if key != "metrics"}
    years = list(payload.get("years") or [])
    periods = list(payload.get("periods") or [])
    out["years"] = years[-max_periods:]
    if periods:
        out["periods"] = periods[-max_periods:]
    metrics: dict[str, Any] = {}
    for key, metric in (payload.get("metrics") or {}).items():
        if not isinstance(metric, dict):
            continue
        item = dict(metric)
        company = item.get("company")
        industry = item.get("industry")
        if isinstance(company, list):
            item["company"] = company[-max_periods:]
        if isinstance(industry, list):
            item["industry"] = industry[-max_periods:]
        metrics[str(key)] = item
    out["metrics"] = metrics
    return out


def _compute_indicators_from_ohlcv(rows: list[dict[str, Any]], curr_date: str) -> dict[str, Any]:
    """Compute fixed indicator pack once from OHLCV rows."""
    if not rows:
        return {"latest": {}, "series_tail": {}, "error": "no_ohlcv"}
    try:
        import pandas as pd
        from stockstats import wrap
    except Exception as exc:
        return {"latest": {}, "series_tail": {}, "error": f"indicator_deps:{exc}"}

    frame_rows = []
    for row in rows:
        frame_rows.append(
            {
                "Date": _pick(row, "Date", "date", "trading_date", "tradingDate", "time"),
                "Open": _pick(row, "Open", "open", "o"),
                "High": _pick(row, "High", "high", "h"),
                "Low": _pick(row, "Low", "low", "l"),
                "Close": _pick(row, "Close", "close", "c", "price"),
                "Volume": _pick(row, "Volume", "volume", "v", "total_volume"),
            }
        )
    data = pd.DataFrame(frame_rows)
    data["Date"] = pd.to_datetime(data["Date"], errors="coerce")
    for col in ("Open", "High", "Low", "Close", "Volume"):
        data[col] = pd.to_numeric(data[col], errors="coerce")
    data = data.dropna(subset=["Date", "Close"]).sort_values("Date")
    if data.empty:
        return {"latest": {}, "series_tail": {}, "error": "empty_ohlcv"}

    data = data[data["Date"] <= pd.to_datetime(curr_date)]
    if data.empty:
        return {"latest": {}, "series_tail": {}, "error": "no_rows_on_or_before_date"}

    df = wrap(data.copy())
    latest_row = df.iloc[-1]
    latest: dict[str, Any] = {
        "date": pd.to_datetime(latest_row["Date"]).strftime("%Y-%m-%d"),
        "open": _safe_float(latest_row.get("Open")),
        "high": _safe_float(latest_row.get("High")),
        "low": _safe_float(latest_row.get("Low")),
        "close": _safe_float(latest_row.get("Close")),
        "volume": _safe_float(latest_row.get("Volume")),
    }
    for ind in FIXED_INDICATORS:
        try:
            _ = df[ind]
            latest[ind] = _safe_float(df.iloc[-1][ind])
        except Exception:
            latest[ind] = None

    # Short tail for context (last 15 trading rows of close + key indicators)
    tail_n = min(15, len(df))
    tail_df = df.tail(tail_n)
    series_tail: dict[str, list] = {"date": [], "close": []}
    for ind in ("close_10_ema", "close_50_sma", "close_200_sma", "rsi", "macd"):
        series_tail[ind] = []
    for _, row in tail_df.iterrows():
        series_tail["date"].append(pd.to_datetime(row["Date"]).strftime("%Y-%m-%d"))
        series_tail["close"].append(_safe_float(row.get("Close")))
        for ind in ("close_10_ema", "close_50_sma", "close_200_sma", "rsi", "macd"):
            try:
                series_tail[ind].append(_safe_float(row.get(ind)))
            except Exception:
                series_tail[ind].append(None)

    return {"latest": latest, "series_tail": series_tail, "error": None}


# ---------------------------------------------------------------------------
# Public pure helpers (shared by analysis packs and chat tools — K25)
# ---------------------------------------------------------------------------


def pick_field(row: dict[str, Any], *keys: str):
    """Pick first present key (including falsy values like 0); None if all missing."""
    return shared_normalization.pick_field(row, *keys)


def slim_fundamentals_for_chat(payload: dict[str, Any], max_periods: int) -> dict[str, Any]:
    return shared_normalization.slim_fundamentals(payload, max_periods)


def slim_statement_reports_for_chat(reports: list[dict], max_quarters: int) -> list[dict]:
    return shared_normalization.slim_statement_reports(reports, max_quarters)


def compute_indicators_from_ohlcv_for_chat(rows: list[dict[str, Any]], curr_date: str) -> dict[str, Any]:
    return shared_normalization.compute_indicators_from_ohlcv(rows, curr_date)


def _render_market_pack_markdown(ticker: str, pack: dict[str, Any]) -> str:
    snap = pack.get("verified_snapshot") or {}
    lines = [
        f"## Prefetched market pack for {ticker.upper()}",
        "",
        "Source of truth: TradingWeb CLAW OHLCV + single indicator computation.",
        "Do not re-fetch indicators unless this pack is missing critical fields.",
        "",
        "### Verified snapshot (use these numbers)",
        "```json",
        json.dumps(snap, ensure_ascii=False, default=_json_default, indent=2),
        "```",
        "",
        f"OHLCV rows: {pack.get('ohlcv_count', 0)}",
        f"Lookback start: {pack.get('ohlcv_start')} → end: {pack.get('ohlcv_end')}",
    ]
    if pack.get("ohlcv_csv_tail"):
        lines.extend(["", "### Recent OHLCV (tail)", "```csv", pack["ohlcv_csv_tail"], "```"])
    return "\n".join(lines)


def _render_fundamentals_pack_markdown(ticker: str, pack: dict[str, Any]) -> str:
    lines = [
        f"## Prefetched fundamentals pack for {ticker.upper()}",
        "",
        "Use only fields below. Do not invent line items not present here.",
        f"Quarters included (max): {pack.get('max_quarters')}",
        "",
        "### Profile",
        "```json",
        json.dumps(pack.get("profile") or {}, ensure_ascii=False, default=_json_default, indent=2),
        "```",
        "",
        "### Ratios / fundamentals",
        "```json",
        json.dumps(pack.get("fundamentals") or {}, ensure_ascii=False, default=_json_default, indent=2),
        "```",
        "",
        "### Slim income (KQKD)",
        "```json",
        json.dumps(pack.get("income_slim") or [], ensure_ascii=False, default=_json_default, indent=2),
        "```",
        "",
        "### Slim balance sheet (CDKT)",
        "```json",
        json.dumps(pack.get("balance_slim") or [], ensure_ascii=False, default=_json_default, indent=2),
        "```",
        "",
        "### Slim cash flow (LCTT)",
        "```json",
        json.dumps(pack.get("cashflow_slim") or [], ensure_ascii=False, default=_json_default, indent=2),
        "```",
    ]
    return "\n".join(lines)


def _render_macro_pack_markdown(pack: dict[str, Any]) -> str:
    return "\n".join(
        [
            "## Prefetched VN market context (CLAW)",
            "",
            "Prefer this over empty FRED macros for Vietnam equities.",
            "```json",
            json.dumps(pack.get("market_context") or {}, ensure_ascii=False, default=_json_default, indent=2),
            "```",
        ]
    )


def build_data_pack(
    ticker: str,
    analysis_date: str,
    *,
    model_tier: str = "low",
    lookback_days: int = 260,
    max_quarters: int | None = None,
) -> dict[str, Any]:
    """
    Build a deterministic pack for one analysis run.

    Safe to call when CLAW is unavailable: returns structured errors in data_quality.
    """
    symbol = (ticker or "").strip().upper()
    curr_date = str(analysis_date)
    tier = (model_tier or "low").lower()
    if max_quarters is None:
        max_quarters = 8 if tier == "premium" else 4

    data_quality: dict[str, str] = {
        "ohlcv": "missing",
        "indicators": "missing",
        "fundamentals": "missing",
        "macro": "missing",
        "profile": "missing",
        "cashflow_quarter": "missing",
        "cashflow_annual": "missing",
        "peers": "missing",
    }
    pack: dict[str, Any] = {
        "ticker": symbol,
        "analysis_date": curr_date,
        "model_tier": tier,
        "max_quarters": max_quarters,
        "data_quality": data_quality,
        "fixed_indicators": list(FIXED_INDICATORS),
    }

    try:
        from clawdata.ai_services import (
            get_ai_company_profile,
            get_ai_company_peers,
            get_ai_financial_statements,
            get_ai_fundamentals,
            get_ai_market_context,
            get_ai_ohlcv,
        )
    except Exception as exc:
        logger.warning("CLAW services unavailable for data pack: %s", exc)
        pack["error"] = f"claw_unavailable:{exc}"
        pack["market_markdown"] = f"## Prefetched market pack\n\nCLAW unavailable: {exc}"
        pack["fundamentals_markdown"] = f"## Prefetched fundamentals pack\n\nCLAW unavailable: {exc}"
        pack["macro_markdown"] = f"## Prefetched VN macro\n\nCLAW unavailable: {exc}"
        return pack

    end_dt = datetime.strptime(curr_date, "%Y-%m-%d")
    start_date = (end_dt - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    pack["ohlcv_start"] = start_date
    pack["ohlcv_end"] = curr_date

    from aiagents.db_safety import safe_db_call_ex

    # Each CLAW section uses a savepoint so a missing schema on CI (or a single
    # failed query) does not abort the outer Django transaction and cascade to
    # later packs / ORM writes (InFailedSqlTransaction).

    # Profile
    profile, profile_exc = safe_db_call_ex(lambda: get_ai_company_profile(symbol) or {}, {})
    pack["profile"] = profile
    if profile_exc is not None:
        logger.warning("profile pack failed %s: %s", symbol, profile_exc)
        data_quality["profile"] = "error"
    else:
        data_quality["profile"] = "ok" if profile else "missing"

    peer_limit = 5 if tier == "premium" else 2
    peers, peer_exc = safe_db_call_ex(lambda: get_ai_company_peers(symbol, limit=peer_limit) or [], [])
    pack["peers"] = peers[:peer_limit]
    if peer_exc is not None:
        data_quality["peers"] = "error"
    else:
        data_quality["peers"] = "ok" if peers else "missing"

    # OHLCV + indicators (single path)
    ohlcv, ohlcv_exc = safe_db_call_ex(lambda: get_ai_ohlcv(symbol, start_date, curr_date) or [], [])
    if ohlcv_exc is not None:
        logger.warning("ohlcv/indicator pack failed %s: %s", symbol, ohlcv_exc)
        pack["ohlcv_count"] = 0
        pack["verified_snapshot"] = {}
        data_quality["ohlcv"] = "error"
        data_quality["indicators"] = "error"
    else:
        pack["ohlcv_count"] = len(ohlcv)
        data_quality["ohlcv"] = "ok" if ohlcv else "missing"
        ind = shared_normalization.compute_indicators_from_ohlcv(ohlcv, curr_date)
        pack["verified_snapshot"] = ind.get("latest") or {}
        pack["indicator_series_tail"] = ind.get("series_tail") or {}
        if ind.get("error"):
            data_quality["indicators"] = "error"
            pack["indicator_error"] = ind["error"]
        else:
            data_quality["indicators"] = "ok" if pack["verified_snapshot"] else "missing"
        try:
            import pandas as pd

            frame_rows = []
            for row in ohlcv:
                frame_rows.append(
                    {
                        "Date": shared_normalization.pick_field(row, "Date", "date", "trading_date", "tradingDate", "time"),
                        "Open": shared_normalization.pick_field(row, "Open", "open", "o"),
                        "High": shared_normalization.pick_field(row, "High", "high", "h"),
                        "Low": shared_normalization.pick_field(row, "Low", "low", "l"),
                        "Close": shared_normalization.pick_field(row, "Close", "close", "c", "price"),
                        "Volume": shared_normalization.pick_field(row, "Volume", "volume", "v", "total_volume"),
                    }
                )
            df = pd.DataFrame(frame_rows)
            df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
            df = df.dropna(subset=["Date"]).sort_values("Date").tail(40)
            pack["ohlcv_csv_tail"] = df.to_csv(index=False)
        except Exception:
            pack["ohlcv_csv_tail"] = ""

    # Fundamentals slim
    fundamentals, fund_exc = safe_db_call_ex(lambda: get_ai_fundamentals(symbol, curr_date) or {}, {})
    income, _ = safe_db_call_ex(
        lambda: get_ai_financial_statements(symbol, "KQKD", "quarter", curr_date) or [],
        [],
    )
    balance, _ = safe_db_call_ex(
        lambda: get_ai_financial_statements(symbol, "CDKT", "quarter", curr_date) or [],
        [],
    )
    cashflow, _ = safe_db_call_ex(
        lambda: get_ai_financial_statements(symbol, "LCTT", "quarter", curr_date) or [],
        [],
    )
    cashflow_annual, annual_cf_exc = safe_db_call_ex(
        lambda: get_ai_financial_statements(symbol, "LCTT", "annual", curr_date) or [],
        [],
    )
    if fund_exc is not None:
        logger.warning("fundamentals pack failed %s: %s", symbol, fund_exc)
        pack["fundamentals"] = {}
        pack["income_slim"] = []
        pack["balance_slim"] = []
        pack["cashflow_slim"] = []
        pack["cashflow_annual_slim"] = []
        pack["cashflow_summary"] = {"quarter": [], "annual": []}
        data_quality["fundamentals"] = "error"
    else:
        pack["fundamentals"] = shared_normalization.slim_fundamentals(fundamentals, max_quarters)
        pack["income_slim"] = shared_normalization.slim_statement_reports(income, max_quarters)
        pack["balance_slim"] = shared_normalization.slim_statement_reports(balance, max_quarters)
        pack["cashflow_slim"] = shared_normalization.slim_statement_reports(cashflow, max_quarters)
        annual_limit = 5 if tier == "premium" else 3
        pack["cashflow_annual_slim"] = shared_normalization.slim_statement_reports(cashflow_annual, annual_limit)
        pack["cashflow_summary"] = {
            "quarter": shared_normalization.cashflow_summary(cashflow, max_quarters, "quarter"),
            "annual": shared_normalization.cashflow_summary(cashflow_annual, annual_limit, "annual"),
            "definitions": shared_normalization.CASHFLOW_DEFINITIONS,
            "policy": "prefer latest quarter; use annual as completeness fallback",
        }
        data_quality["cashflow_quarter"] = "ok" if cashflow else "missing"
        if annual_cf_exc is not None:
            data_quality["cashflow_annual"] = "error"
        else:
            data_quality["cashflow_annual"] = "ok" if cashflow_annual else "missing"
        if fundamentals or pack["income_slim"]:
            data_quality["fundamentals"] = "ok"
        else:
            data_quality["fundamentals"] = "missing"

    # VN macro / market context
    ctx, macro_exc = safe_db_call_ex(lambda: get_ai_market_context(curr_date) or {}, {})
    if macro_exc is not None:
        logger.warning("macro pack failed: %s", macro_exc)
        pack["market_context"] = {}
        data_quality["macro"] = "error"
    else:
        pack["market_context"] = ctx
        if ctx.get("macro") or ctx.get("moneyflow"):
            data_quality["macro"] = "ok"
        else:
            data_quality["macro"] = "partial"

    pack["data_quality"] = data_quality
    pack["market_markdown"] = _render_market_pack_markdown(symbol, pack)
    pack["fundamentals_markdown"] = _render_fundamentals_pack_markdown(symbol, pack)
    pack["macro_markdown"] = _render_macro_pack_markdown(pack)
    return pack


def data_pack_for_run(run) -> dict[str, Any]:
    tier = getattr(run, "model_tier", None) or (run.config_snapshot or {}).get("model_tier") or "low"
    tier_s = str(tier)
    ticker = run.ticker
    analysis_date = str(run.analysis_date)

    try:
        from aiagents.pack_cache import get_cached_data_pack, set_cached_data_pack
    except Exception:
        get_cached_data_pack = None  # type: ignore
        set_cached_data_pack = None  # type: ignore

    if get_cached_data_pack is not None:
        cached = get_cached_data_pack(ticker, analysis_date, tier_s)
        if cached is not None:
            cached = dict(cached)
            cached.setdefault("data_quality", {})
            if isinstance(cached["data_quality"], dict):
                cached["data_quality"] = {**cached["data_quality"], "cache": "hit"}
            return cached

    pack = build_data_pack(
        ticker,
        analysis_date,
        model_tier=tier_s,
    )
    if set_cached_data_pack is not None and pack:
        try:
            # set_cached_data_pack enforces is_pack_cacheable (no error/poison packs).
            set_cached_data_pack(ticker, analysis_date, pack, model_tier=tier_s)
        except Exception:
            logger.debug("pack cache write skipped", exc_info=True)
    return pack
