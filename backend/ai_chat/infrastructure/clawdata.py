from __future__ import annotations

from clawdata.factor_ic_queries import fetch_factor_ic_summary
from clawdata.financial_facts import fetch_financial_facts, resolve_metric_keys
from clawdata.chat_macro_facts import fetch_macro_series_snapshot
from clawdata.chat_market_facts import fetch_market_daily_summary
from clawdata.chat_extended_facts import (
    fetch_company_profile,
    fetch_corporate_action_history,
    fetch_factor_ranking_snapshot,
    fetch_financial_performance_summary,
    fetch_valuation_snapshot,
)
from clawdata.queries import DailyCandleParams, StockOverviewParams, fetch_chat_stock_screen, fetch_daily_candles


class ClawdataFinancialRepository:
    """Adapter around the governed CLAW read-only financial port."""

    def resolve_metric_keys(self, text: str) -> tuple[list[str], list[str]]:
        return resolve_metric_keys(None, user_message=text)

    def fetch_facts(self, ticker: str, metric_keys: list[str], as_of: str) -> dict:
        return fetch_financial_facts(ticker, metric_keys, as_of)


class ClawdataMarketRepository:
    def fetch_candles(self, ticker: str, limit: int = 60) -> list[dict]:
        return fetch_daily_candles(ticker, DailyCandleParams(limit=max(2, min(limit, 300))))


class ClawdataMarketSnapshotRepository:
    def fetch_daily_summary(self, as_of: str) -> dict:
        return fetch_market_daily_summary(as_of)


class ClawdataMacroRepository:
    def fetch_snapshot(self, observation_as_of: str, knowledge_as_of: str, metric_codes: list[str]) -> dict:
        return fetch_macro_series_snapshot(
            observation_as_of=observation_as_of,
            knowledge_as_of=knowledge_as_of,
            metric_codes=metric_codes,
        )


class ClawdataFactorRepository:
    def fetch_summary(self, horizon: int | None = None, family: str | None = None) -> dict:
        return fetch_factor_ic_summary(horizon=horizon, family=family)


class ClawdataScreenerRepository:
    def screen(self, filters: dict) -> dict:
        query = {**filters, "limit": min(int(filters.get("limit") or 10), 20)}
        return fetch_chat_stock_screen(StockOverviewParams.from_query(query))


class ClawdataPerformanceRepository:
    def fetch_summary(self, ticker: str, as_of: str) -> dict:
        return fetch_financial_performance_summary(ticker, as_of)


class ClawdataValuationRepository:
    def fetch_snapshot(self, ticker: str, as_of: str) -> dict:
        return fetch_valuation_snapshot(ticker, as_of)


class ClawdataProfileRepository:
    def fetch_profile(self, ticker: str) -> dict | None:
        return fetch_company_profile(ticker)


class ClawdataCorporateActionRepository:
    def fetch_history(self, ticker: str, as_of: str, limit: int = 20, *, action_types: tuple[str, ...] = (), fetch_all: bool = False) -> dict:
        payload = fetch_corporate_action_history(ticker, as_of, limit)
        rows = payload.get("rows") or []
        if action_types:
            rows = [row for row in rows if row.get("action_type") in action_types]
        payload["rows"] = rows
        payload["complete"] = bool(fetch_all and len(rows) < limit)
        return payload


class ClawdataFactorRankingRepository:
    def fetch_ranking(self, as_of: str, limit: int = 10) -> dict:
        return fetch_factor_ranking_snapshot(as_of, limit)
