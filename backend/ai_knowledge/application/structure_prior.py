from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Callable, TypeVar

from ai_knowledge.application.query_policy import RetrievalRoute


FORMAL_STATEMENT_STRUCTURE_PRIOR_VERSION = "formal-statement-structure-prior/v1"
DEFAULT_PROBE_CHAR_LIMIT = 1800

T = TypeVar("T")


_FORMAL_TITLE_PATTERNS: dict[RetrievalRoute, tuple[str, ...]] = {
    RetrievalRoute.BALANCE_SHEET: (
        "BANG CAN DOI KE TOAN",
        "BAO CAO TINH HINH TAI CHINH",
    ),
    RetrievalRoute.INCOME_STATEMENT: (
        "BAO CAO KET QUA HOAT DONG",
        "BAO CAO KET QUA KINH DOANH",
    ),
    RetrievalRoute.CASH_FLOW: ("BAO CAO LUU CHUYEN TIEN TE",),
    RetrievalRoute.FINANCIAL_NOTES: (),
}


def _ascii_upper(value: str) -> str:
    translated = value.translate({0x0110: "D", 0x0111: "d"}).upper()
    return "".join(
        character
        for character in unicodedata.normalize("NFD", translated)
        if unicodedata.category(character) != "Mn"
    )


@dataclass(frozen=True)
class FinancialStatementStructurePriorV1:
    """Stable-partition formal statement pages ahead of structurally weak hits.

    This is a deterministic document-structure signal, not a relevance model.
    It never removes candidates and leaves financial-note routes unchanged.
    """

    probe_char_limit: int = DEFAULT_PROBE_CHAR_LIMIT
    version: str = FORMAL_STATEMENT_STRUCTURE_PRIOR_VERSION

    def matches(self, route: RetrievalRoute | str, content: str) -> bool:
        resolved_route = RetrievalRoute(route)
        patterns = _FORMAL_TITLE_PATTERNS[resolved_route]
        if not patterns:
            return False
        normalized = _ascii_upper(str(content)[: self.probe_char_limit])
        return any(pattern in normalized for pattern in patterns)

    def apply(
        self,
        candidates: tuple[T, ...],
        route: RetrievalRoute | str,
        *,
        content: Callable[[T], str],
    ) -> tuple[T, ...]:
        resolved_route = RetrievalRoute(route)
        if not _FORMAL_TITLE_PATTERNS[resolved_route]:
            return candidates
        return tuple(
            candidate
            for _, candidate in sorted(
                enumerate(candidates),
                key=lambda item: (
                    not self.matches(resolved_route, content(item[1])),
                    item[0],
                ),
            )
        )
