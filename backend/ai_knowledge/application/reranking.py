from __future__ import annotations

from typing import Protocol


class RerankerPort(Protocol):
    """Optional R2 worker boundary; ranking remains valid when unavailable."""

    def score(self, query: str, passages: tuple[str, ...]) -> tuple[float, ...]:
        """Return one relevance score per passage in input order."""


class NullReranker:
    """Explicit no-op fallback used by the base R2 retrieval path."""

    def score(self, query: str, passages: tuple[str, ...]) -> tuple[float, ...]:
        return ()
