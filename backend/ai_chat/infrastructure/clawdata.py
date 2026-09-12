from __future__ import annotations

from django.db import transaction

from ai_chat.domain.intent import narrow_metric_obligations
from clawdata.factor_ic_queries import fetch_factor_ic_summary
from clawdata.financial_facts import METRICS, fetch_financial_facts, resolve_metric_keys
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
from clawdata.db import structured_connection


class ClawdataFinancialRepository:
    """Adapter around the governed CLAW read-only financial port."""

    def resolve_metric_keys(self, text: str) -> tuple[list[str], list[str]]:
        return resolve_metric_keys(None, user_message=text)

    def fetch_facts(self, ticker: str, metric_keys: list[str], as_of: str, *, knowledge_as_of: str | None = None, scope: str | None = None, period_kind: str | None = None) -> dict:
        duration_requested = period_kind and any(metric.key in metric_keys and metric.statement_type in {"income_statement", "cash_flow"} for metric in METRICS)
        if knowledge_as_of is not None or scope is not None or duration_requested:
            # The governed CLAW port does not expose official publication
            # versions or a statement-scope selector. Do not ignore either.
            return {
                "ok": False, "ticker": ticker.upper(), "facts": [],
                "missing_metrics": list(metric_keys),
                "error": "source_constraints_unsupported",
                "knowledge_as_of": knowledge_as_of, "scope": scope,
                "period_kind": period_kind,
            }
        return fetch_financial_facts(ticker, metric_keys, as_of)

    def probe_coverage(self, obligation) -> bool:
        requirements = getattr(obligation, "requirements", None)
        if requirements is not None:
            if requirements.knowledge_as_of is not None or requirements.requested_scope is not None or requirements.unresolved or (requirements.period_kind and any(metric.key in requirements.metric_keys and metric.statement_type in {"income_statement", "cash_flow"} for metric in METRICS)):
                return False
            return bool(requirements.metric_keys)
        query = str(getattr(obligation, "query_text", "") or "")
        metrics, _unknown = resolve_metric_keys(
            None,
            user_message=query,
        )
        metrics = narrow_metric_obligations(query, metrics)
        return bool(metrics)

    def ticker_universe(self) -> set[str]:
        """Read the live symbol universe; no application-level ticker list."""
        connection = structured_connection()
        # Universe lookup is optional enrichment and callers deliberately
        # degrade to an empty universe when CLAW is unavailable.  Isolate the
        # raw query in its own savepoint so a caught ProgrammingError cannot
        # leave a surrounding PostgreSQL request/test transaction aborted.
        with transaction.atomic(using=connection.alias):
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT DISTINCT symbol "
                    "FROM equity_core.stock_profile "
                    "WHERE symbol IS NOT NULL"
                )
                return {str(row[0]).upper() for row in cursor.fetchall()}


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
        return fetch_corporate_action_history(
            ticker,
            as_of,
            limit,
            action_types=action_types,
            fetch_all=fetch_all,
        )


class ClawdataFactorRankingRepository:
    def fetch_ranking(self, as_of: str, limit: int = 10) -> dict:
        return fetch_factor_ranking_snapshot(as_of, limit)
