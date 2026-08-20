from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from clawdata.macro_queries import MacroHeatmapParams, fetch_macro_heatmap
from clawdata.moneyflow_queries import fetch_foreign_moneyflow, fetch_moneyflow_overview, fetch_proprietary_moneyflow
from clawdata.queries import (
    CompanyEventParams,
    DailyCandleParams,
    FinancialReportParams,
    FundamentalParams,
    fetch_company_detail,
    fetch_company_dividends,
    fetch_company_events,
    fetch_daily_candles,
    fetch_financial_reports,
    fetch_fundamental_analysis,
    fetch_company_peers,
)


def _symbol(value: str) -> str:
    return value.strip().upper()


def _iso_date(value: str | date | datetime) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _lookback_start(curr_date: str, lookback_days: int) -> str:
    end_date = datetime.fromisoformat(curr_date).date()
    return (end_date - timedelta(days=lookback_days)).isoformat()


def get_ai_ohlcv(symbol: str, start_date: str, end_date: str) -> list[dict[str, Any]]:
    params = DailyCandleParams(from_date=_iso_date(start_date), to_date=_iso_date(end_date), limit=500)
    return fetch_daily_candles(_symbol(symbol), params)


def get_ai_company_profile(symbol: str) -> dict[str, Any]:
    return fetch_company_detail(_symbol(symbol)) or {}


def get_ai_company_peers(symbol: str, limit: int = 5) -> list[dict[str, Any]]:
    return fetch_company_peers(_symbol(symbol), limit=limit)


def get_ai_fundamentals(symbol: str, curr_date: str) -> dict[str, Any]:
    return fetch_fundamental_analysis(_symbol(symbol), FundamentalParams(frequency="quarter"))


def get_ai_financial_statements(
    symbol: str,
    statement_type: str,
    frequency: str,
    curr_date: str,
) -> list[dict[str, Any]]:
    # ``curr_date`` comes from a verified user time reference.  The underlying
    # report query supports exact year/period filters; silently ignoring this
    # value caused a request for (for example) 2026 Q1 to return whichever
    # latest quarters happened to be available instead.
    as_of = datetime.fromisoformat(_iso_date(curr_date)).date()
    period = ((as_of.month - 1) // 3) + 1
    params = FinancialReportParams(
        ticker=_symbol(symbol),
        report_type=statement_type.upper(),
        frequency=frequency,
        limit=12,
        year=as_of.year,
        period=period if frequency == "quarter" else None,
    )
    return fetch_financial_reports(params)


def get_ai_corporate_events(symbol: str, curr_date: str, lookback_days: int = 30) -> list[dict[str, Any]]:
    params = CompanyEventParams(
        from_date=_lookback_start(curr_date, lookback_days),
        to_date=_iso_date(curr_date),
        limit=200,
        language="vi",
    )
    ticker = _symbol(symbol)
    return [*fetch_company_events(ticker, params), *fetch_company_dividends(ticker, params)]


def get_ai_money_flow(symbol: str, curr_date: str, lookback_days: int = 30) -> dict[str, Any]:
    return {
        "overview": fetch_moneyflow_overview(curr_date),
        "foreign": fetch_foreign_moneyflow(curr_date, limit=10),
        "proprietary": fetch_proprietary_moneyflow(curr_date, limit=10),
        "symbol": _symbol(symbol),
        "lookback_days": lookback_days,
    }


def get_ai_market_context(curr_date: str) -> dict[str, Any]:
    return {
        "moneyflow": fetch_moneyflow_overview(curr_date),
        "macro": fetch_macro_heatmap(MacroHeatmapParams(period="latest_complete")),
    }


def get_ai_benchmark(symbol: str, benchmark_code: str, start_date: str, end_date: str) -> list[dict[str, Any]]:
    return get_ai_ohlcv(benchmark_code, start_date, end_date)
