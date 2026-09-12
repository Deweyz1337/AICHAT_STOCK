from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from ai_chat.domain.contracts import Answer, AuthorizationContext, Obligation, TurnRequest


class TurnRepository(Protocol):
    """Persistence port owned by the application layer.

    Concrete Django models deliberately stay behind the infrastructure adapter.
    ``Any`` represents the persistence-owned turn aggregate until the domain
    model is separated from Django in a later release.
    """

    def get_or_create(self, auth: AuthorizationContext, request: TurnRequest) -> tuple[Any, bool]: ...

    def mark_running(self, turn: Any) -> tuple[Any, bool]: ...

    def conversation_context(self, turn: Any) -> dict[str, Any]: ...

    def save_intent_context(self, turn: Any, intent: dict[str, Any]) -> Any: ...

    def request_cancel(self, turn: Any) -> Any: ...

    def publish(self, turn: Any, answer: Answer) -> Any: ...

    def fail(
        self,
        turn: Any,
        code: str,
        detail: str,
        *,
        retryable: bool = False,
    ) -> Any: ...


class SemanticPlanner(Protocol):
    """Optional language-model port used only to compile natural language.

    Implementations must return typed obligations; they never select a release
    train or produce an answer.
    """

    def plan(self, request: TurnRequest, *, tickers: tuple[str, ...]): ...


class FinancialRepository(Protocol):
    def resolve_metric_keys(self, text: str) -> tuple[list[str], list[str]]: ...

    def fetch_facts(
        self, ticker: str, metric_keys: list[str], as_of: str, *,
        knowledge_as_of: str | None = None, scope: str | None = None,
        period_kind: str | None = None,
    ) -> dict[str, Any]: ...


class MarketRepository(Protocol):
    def fetch_candles(self, ticker: str, limit: int = 60) -> list[dict[str, Any]]: ...


class MarketSnapshotRepository(Protocol):
    def fetch_daily_summary(self, as_of: str) -> dict[str, Any]: ...


class MacroRepository(Protocol):
    def fetch_snapshot(
        self,
        observation_as_of: str,
        knowledge_as_of: str,
        metric_codes: list[str],
    ) -> dict[str, Any]: ...


class FactorRepository(Protocol):
    def fetch_summary(self, horizon: int | None = None, family: str | None = None) -> dict[str, Any]: ...


class ScreenerRepository(Protocol):
    def screen(self, filters: dict[str, Any]) -> dict[str, Any]: ...


class PerformanceRepository(Protocol):
    def fetch_summary(self, ticker: str, as_of: str) -> dict[str, Any]: ...


class ValuationRepository(Protocol):
    def fetch_snapshot(self, ticker: str, as_of: str) -> dict[str, Any]: ...


class ProfileRepository(Protocol):
    def fetch_profile(self, ticker: str) -> dict[str, Any] | None: ...


class CorporateActionRepository(Protocol):
    def fetch_history(self, ticker: str, as_of: str, limit: int = 20, *, action_types: tuple[str, ...] = (), fetch_all: bool = False) -> dict[str, Any]: ...


class FactorRankingRepository(Protocol):
    def fetch_ranking(self, as_of: str, limit: int = 10) -> dict[str, Any]: ...


class DocumentKnowledgeRepository(Protocol):
    def answer(
        self,
        text: str,
        *,
        ticker: str,
        auth: AuthorizationContext,
        obligation: Obligation | None = None,
    ) -> Answer | None: ...


class RelationshipKnowledgeRepository(Protocol):
    corpus_id: str

    def probe_coverage(
        self,
        obligation: Obligation,
        *,
        tenant_key: str = "public",
    ) -> bool | None: ...

    def answer(
        self,
        text: str,
        *,
        ticker: str,
        auth: AuthorizationContext,
        obligation: Obligation,
    ) -> Answer | None: ...


@dataclass(frozen=True)
class ExecutionContext:
    tenant_key: str
    principal_id: str
    locale: str
