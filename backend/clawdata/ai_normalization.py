"""Pure CLAW normalization shared by Chatbot and Trading Agents.

No product lifecycle, model, cache, database model, or network dependency is
allowed here. Both products may consume these deterministic transformations.
"""

from __future__ import annotations

from typing import Any


FIXED_INDICATORS = (
    "close_10_ema", "close_50_sma", "close_200_sma", "macd", "macdh",
    "rsi", "boll", "boll_ub", "boll_lb", "atr", "vwma",
)
KEY_FIELD_HINTS = (
    "revenue", "net_income", "profit", "equity", "cfo", "cash", "margin",
    "debt", "asset", "doanh thu", "lợi nhuận", "vốn chủ", "lưu chuyển", "nợ",
)
CASHFLOW_TOTAL_CODES = ("cfa18", "cfa26", "cfa34", "cfa35", "cfa38")
CASHFLOW_DEFINITIONS = {
    "cfa18": {"label": "CFO", "measurement_type": "period_flow"},
    "cfa26": {"label": "CFI", "measurement_type": "period_flow"},
    "cfa34": {"label": "CFF", "measurement_type": "period_flow"},
    "cfa35": {"label": "Net cash change", "measurement_type": "period_flow"},
    "cfa38": {"label": "Ending cash", "measurement_type": "point_in_time"},
}


def safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        if isinstance(value, str) and not value.strip():
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def pick_field(row: dict[str, Any], *keys: str):
    """Return the first present key, preserving legitimate falsy values."""

    lowered = {str(key).lower(): value for key, value in row.items()}
    for key in keys:
        if key in row:
            return row[key]
        if key.lower() in lowered:
            return lowered[key.lower()]
    return None


def slim_statement_reports(reports: list[dict], max_periods: int) -> list[dict]:
    slim: list[dict] = []
    for report in (reports or [])[:max_periods]:
        values = report.get("values") or []
        kept = []
        for value in values:
            label = str(value.get("label") or value.get("label_en") or value.get("field_code") or "").lower()
            code = str(value.get("field_code") or "").lower()
            if any(hint in label or hint in code for hint in KEY_FIELD_HINTS):
                kept.append({
                    "field_code": value.get("field_code"),
                    "label": value.get("label") or value.get("label_en"),
                    "value": value.get("value"),
                    "unit": value.get("unit"),
                })
        if not kept and values:
            kept = [
                {
                    "field_code": value.get("field_code"),
                    "label": value.get("label") or value.get("label_en"),
                    "value": value.get("value"),
                    "unit": value.get("unit"),
                }
                for value in values[:12]
            ]
        slim.append({
            "report_type": report.get("report_type"),
            "year": report.get("year"),
            "period": report.get("period"),
            "unit": report.get("unit") or "million VND",
            "values": kept,
        })
    return slim


def cashflow_summary(reports: list[dict], max_periods: int, frequency: str = "") -> list[dict]:
    summary: list[dict] = []
    for report in (reports or [])[:max_periods]:
        totals = {
            str(value.get("field_code")): value.get("value")
            for value in (report.get("values") or [])
            if str(value.get("field_code") or "").lower() in CASHFLOW_TOTAL_CODES
        }
        if totals:
            summary.append({
                "year": report.get("year"),
                "period": report.get("period"),
                "frequency": report.get("frequency") or frequency,
                "unit": "raw VND" if report.get("unit") in (None, 1, "1") else report.get("unit"),
                "totals": totals,
            })
    return summary


def slim_fundamentals(payload: dict[str, Any], max_periods: int) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    out = {key: value for key, value in payload.items() if key != "metrics"}
    out["years"] = list(payload.get("years") or [])[-max_periods:]
    periods = list(payload.get("periods") or [])
    if periods:
        out["periods"] = periods[-max_periods:]
    metrics: dict[str, Any] = {}
    for key, metric in (payload.get("metrics") or {}).items():
        if not isinstance(metric, dict):
            continue
        item = dict(metric)
        if isinstance(item.get("company"), list):
            item["company"] = item["company"][-max_periods:]
        if isinstance(item.get("industry"), list):
            item["industry"] = item["industry"][-max_periods:]
        metrics[str(key)] = item
    out["metrics"] = metrics
    return out


def compute_indicators_from_ohlcv(rows: list[dict[str, Any]], curr_date: str) -> dict[str, Any]:
    if not rows:
        return {"latest": {}, "series_tail": {}, "error": "no_ohlcv"}
    try:
        import pandas as pd
        from stockstats import wrap
    except Exception as exc:
        return {"latest": {}, "series_tail": {}, "error": f"indicator_deps:{exc}"}

    frame_rows = [{
        "Date": pick_field(row, "Date", "date", "trading_date", "tradingDate", "time"),
        "Open": pick_field(row, "Open", "open", "o"),
        "High": pick_field(row, "High", "high", "h"),
        "Low": pick_field(row, "Low", "low", "l"),
        "Close": pick_field(row, "Close", "close", "c", "price"),
        "Volume": pick_field(row, "Volume", "volume", "v", "total_volume"),
    } for row in rows]
    data = pd.DataFrame(frame_rows)
    data["Date"] = pd.to_datetime(data["Date"], errors="coerce")
    for column in ("Open", "High", "Low", "Close", "Volume"):
        data[column] = pd.to_numeric(data[column], errors="coerce")
    data = data.dropna(subset=["Date", "Close"]).sort_values("Date")
    if data.empty:
        return {"latest": {}, "series_tail": {}, "error": "empty_ohlcv"}
    data = data[data["Date"] <= pd.to_datetime(curr_date)]
    if data.empty:
        return {"latest": {}, "series_tail": {}, "error": "no_rows_on_or_before_date"}

    frame = wrap(data.copy())
    latest_row = frame.iloc[-1]
    latest: dict[str, Any] = {
        "date": pd.to_datetime(latest_row["Date"]).strftime("%Y-%m-%d"),
        "open": safe_float(latest_row.get("Open")),
        "high": safe_float(latest_row.get("High")),
        "low": safe_float(latest_row.get("Low")),
        "close": safe_float(latest_row.get("Close")),
        "volume": safe_float(latest_row.get("Volume")),
    }
    for indicator in FIXED_INDICATORS:
        try:
            _ = frame[indicator]
            latest[indicator] = safe_float(frame.iloc[-1][indicator])
        except Exception:
            latest[indicator] = None

    tail = frame.tail(min(15, len(frame)))
    series_tail: dict[str, list] = {"date": [], "close": []}
    selected = ("close_10_ema", "close_50_sma", "close_200_sma", "rsi", "macd")
    for indicator in selected:
        series_tail[indicator] = []
    for _, row in tail.iterrows():
        series_tail["date"].append(pd.to_datetime(row["Date"]).strftime("%Y-%m-%d"))
        series_tail["close"].append(safe_float(row.get("Close")))
        for indicator in selected:
            series_tail[indicator].append(safe_float(row.get(indicator)))
    return {"latest": latest, "series_tail": series_tail, "error": None}

