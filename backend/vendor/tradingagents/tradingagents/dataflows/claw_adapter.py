from __future__ import annotations

import json
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import pandas as pd
from stockstats import wrap

from .errors import NoMarketDataError, VendorNotConfiguredError
from .vn_news_adapter import get_vn_news


INDICATOR_DESCRIPTIONS = {
    "close_50_sma": "50 SMA: medium-term trend indicator.",
    "close_200_sma": "200 SMA: long-term trend benchmark.",
    "close_10_ema": "10 EMA: short-term trend indicator.",
    "macd": "MACD: momentum indicator based on moving-average convergence/divergence.",
    "macds": "MACD Signal: smoothed signal line for MACD crossovers.",
    "macdh": "MACD Histogram: difference between MACD and signal line.",
    "rsi": "RSI: momentum indicator for overbought/oversold conditions.",
    "boll": "Bollinger Middle: moving average used as Bollinger basis.",
    "boll_ub": "Bollinger Upper Band: upper volatility band.",
    "boll_lb": "Bollinger Lower Band: lower volatility band.",
    "atr": "ATR: average true range volatility indicator.",
    "vwma": "VWMA: volume-weighted moving average.",
    "mfi": "MFI: money-flow momentum indicator using price and volume.",
}


def _import_claw_services():
    try:
        from clawdata.ai_services import (
            get_ai_company_profile,
            get_ai_financial_statements,
            get_ai_fundamentals,
            get_ai_ohlcv,
        )
    except Exception as exc:
        raise VendorNotConfiguredError(
            "CLAW data services are unavailable. Run TradingAgents inside TradingWeb "
            "with Django configured, or choose another data vendor."
        ) from exc
    return {
        "company_profile": get_ai_company_profile,
        "financial_statements": get_ai_financial_statements,
        "fundamentals": get_ai_fundamentals,
        "ohlcv": get_ai_ohlcv,
    }


def _json_default(value: Any):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, pd.Timestamp)):
        return value.isoformat()
    return str(value)


def _pick(row: dict[str, Any], *keys: str):
    lowered = {str(key).lower(): value for key, value in row.items()}
    for key in keys:
        if key in row:
            return row[key]
        lower_key = key.lower()
        if lower_key in lowered:
            return lowered[lower_key]
    return None


def _rows_from_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("results", "data", "items", "rows"):
            value = payload.get(key)
            if isinstance(value, list):
                return [row for row in value if isinstance(row, dict)]
    return []


def normalize_claw_ohlcv(symbol: str, payload: Any) -> pd.DataFrame:
    rows = []
    for row in _rows_from_payload(payload):
        rows.append(
            {
                "Date": _pick(row, "Date", "date", "trading_date", "tradingDate", "time"),
                "Open": _pick(row, "Open", "open", "o"),
                "High": _pick(row, "High", "high", "h"),
                "Low": _pick(row, "Low", "low", "l"),
                "Close": _pick(row, "Close", "close", "c", "price"),
                "Volume": _pick(row, "Volume", "volume", "v", "total_volume"),
            }
        )

    data = pd.DataFrame(rows)
    if data.empty:
        raise NoMarketDataError(symbol, symbol, "CLAW returned no OHLCV rows")

    data["Date"] = pd.to_datetime(data["Date"], errors="coerce")
    price_cols = ["Open", "High", "Low", "Close", "Volume"]
    data[price_cols] = data[price_cols].apply(pd.to_numeric, errors="coerce")
    data = data.dropna(subset=["Date", "Close"]).sort_values("Date")
    data[price_cols] = data[price_cols].ffill().bfill()
    if data.empty:
        raise NoMarketDataError(symbol, symbol, "CLAW returned no usable OHLCV rows")
    return data


def fetch_ohlcv_for_adapter(symbol: str, start_date: str, end_date: str):
    services = _import_claw_services()
    return services["ohlcv"](symbol, start_date, end_date)


def load_ohlcv_from_claw(symbol: str, curr_date: str, look_back_days: int = 260) -> pd.DataFrame:
    end_dt = datetime.strptime(curr_date, "%Y-%m-%d")
    start_date = (end_dt - timedelta(days=look_back_days)).strftime("%Y-%m-%d")
    payload = fetch_ohlcv_for_adapter(symbol, start_date, curr_date)
    data = normalize_claw_ohlcv(symbol, payload)
    return data[data["Date"] <= pd.to_datetime(curr_date)]


def get_claw_stock_data(symbol: str, start_date: str, end_date: str) -> str:
    datetime.strptime(start_date, "%Y-%m-%d")
    datetime.strptime(end_date, "%Y-%m-%d")
    payload = fetch_ohlcv_for_adapter(symbol, start_date, end_date)
    data = normalize_claw_ohlcv(symbol, payload)
    data = data[
        (data["Date"] >= pd.to_datetime(start_date))
        & (data["Date"] <= pd.to_datetime(end_date))
    ]
    if data.empty:
        raise NoMarketDataError(symbol, symbol, f"no CLAW rows between {start_date} and {end_date}")
    rounded = data.copy()
    for col in ["Open", "High", "Low", "Close"]:
        rounded[col] = rounded[col].round(2)
    header = f"# Stock data for {symbol.upper()} from {start_date} to {end_date}\n"
    header += f"# Source: TradingWeb CLAW database\n"
    header += f"# Total records: {len(rounded)}\n\n"
    return header + rounded.to_csv(index=False)


def get_claw_indicators(symbol: str, indicator: str, curr_date: str, look_back_days: int) -> str:
    if indicator not in INDICATOR_DESCRIPTIONS:
        raise ValueError(
            f"Indicator {indicator} is not supported. Please choose from: {list(INDICATOR_DESCRIPTIONS.keys())}"
        )

    curr_dt = datetime.strptime(curr_date, "%Y-%m-%d")
    start_dt = curr_dt - timedelta(days=look_back_days)
    data = load_ohlcv_from_claw(symbol, curr_date, max(look_back_days + 260, 260))
    df = wrap(data)
    df["Date"] = pd.to_datetime(df["Date"]).dt.strftime("%Y-%m-%d")
    df[indicator]

    values = {}
    for _, row in df.iterrows():
        value = row[indicator]
        values[row["Date"]] = "N/A" if pd.isna(value) else str(value)

    lines = []
    current = curr_dt
    while current >= start_dt:
        date_str = current.strftime("%Y-%m-%d")
        lines.append(f"{date_str}: {values.get(date_str, 'N/A: Not a trading day (weekend or holiday)')}")
        current -= timedelta(days=1)

    return (
        f"## {indicator} values from {start_dt.strftime('%Y-%m-%d')} to {curr_date}:\n\n"
        + "\n".join(lines)
        + "\n\n"
        + INDICATOR_DESCRIPTIONS[indicator]
    )


def get_claw_fundamentals(ticker: str, curr_date: str = None) -> str:
    services = _import_claw_services()
    profile = services["company_profile"](ticker)
    fundamentals = services["fundamentals"](ticker, curr_date)
    if not profile and not fundamentals:
        raise NoMarketDataError(ticker, ticker, "CLAW returned no fundamentals")
    payload = {"profile": profile or {}, "fundamentals": fundamentals or {}}
    header = f"# Company Fundamentals for {ticker.upper()}\n# Source: TradingWeb CLAW database\n\n"
    return header + json.dumps(payload, ensure_ascii=False, default=_json_default, indent=2)


def get_ai_financial_statements_for_adapter(
    symbol: str,
    report_type: str,
    curr_date: str | None = None,
    frequency: str = "quarter",
):
    services = _import_claw_services()
    return services["financial_statements"](
        symbol.upper(),
        report_type,
        frequency,
        curr_date or datetime.utcnow().strftime("%Y-%m-%d"),
    )


def render_claw_financial_statement(symbol: str, report_type: str, curr_date: str | None = None) -> str:
    rows = get_ai_financial_statements_for_adapter(symbol, report_type, curr_date)
    if not rows:
        raise NoMarketDataError(symbol, symbol, f"CLAW returned no {report_type} rows")

    lines = [
        f"## CLAW {report_type} financial statement for {symbol.upper()}",
        "",
        "Currency: VND",
        "Default scale: preserve CLAW unit field, commonly million VND.",
        "Ratio methodology: use CLAW-provided ratios without re-deriving P/E or P/B.",
        "",
    ]
    for report in rows:
        report_unit = report.get("unit") or "million VND"
        lines.append(f"### {report.get('report_type', report_type)} {report.get('year')} {report.get('period')}")
        lines.append(f"Unit: {report_unit}")
        lines.append("| Field code | Label | Value | Unit |")
        lines.append("|---|---|---:|---|")
        for value in report.get("values", []):
            lines.append(
                "| {field_code} | {label} | {amount} | {unit} |".format(
                    field_code=value.get("field_code") or "",
                    label=value.get("label") or value.get("label_en") or "",
                    amount=value.get("value"),
                    unit=value.get("unit") or report_unit,
                )
            )
        lines.append("")
    return "\n".join(lines).strip()


def get_claw_balance_sheet(ticker: str, freq: str = "quarterly", curr_date: str = None):
    return render_claw_financial_statement(ticker, "CDKT", curr_date)


def get_claw_cashflow(ticker: str, freq: str = "quarterly", curr_date: str = None):
    return render_claw_financial_statement(ticker, "LCTT", curr_date)


def get_claw_income_statement(ticker: str, freq: str = "quarterly", curr_date: str = None):
    return render_claw_financial_statement(ticker, "KQKD", curr_date)


def get_claw_news(symbol: str, start_date: str | None = None, end_date: str | None = None) -> str:
    curr_date = end_date or start_date or datetime.now().strftime("%Y-%m-%d")
    return get_vn_news(symbol, curr_date, look_back_days=14)


def get_claw_global_news(
    curr_date: str | None = None,
    look_back_days: int | None = None,
    limit: int | None = None,
) -> str:
    date_value = curr_date or datetime.now().strftime("%Y-%m-%d")
    return "\n".join(
        [
            "## VN market context",
            "",
            f"Date: {date_value}",
            "Source: TradingWeb CLAW market snapshot and Vietnamese market news where available.",
            "Use this as Vietnam market context only. Do not infer company-specific catalysts from generic market news.",
        ]
    )
