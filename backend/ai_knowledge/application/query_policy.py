from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


QUERY_POLICY_VERSION = "vn-financial-query-policy/v2"


class RetrievalRoute(StrEnum):
    INCOME_STATEMENT = "income_statement"
    BALANCE_SHEET = "balance_sheet"
    CASH_FLOW = "cash_flow"
    FINANCIAL_NOTES = "financial_notes"


_VI_ROUTE_ALIASES: dict[RetrievalRoute, tuple[str, ...]] = {
    RetrievalRoute.INCOME_STATEMENT: (
        "báo cáo kết quả hoạt động kinh doanh",
        "báo cáo kết quả hoạt động",
    ),
    RetrievalRoute.BALANCE_SHEET: (
        "bảng cân đối kế toán",
        "báo cáo tình hình tài chính",
    ),
    RetrievalRoute.CASH_FLOW: ("lưu chuyển tiền", "lưu chuyển tiền tệ"),
    RetrievalRoute.FINANCIAL_NOTES: (),
}


@dataclass(frozen=True)
class RetrievalQueryPlan:
    policy_version: str
    route: RetrievalRoute
    locale: str
    original_query: str
    retrieval_query: str
    retrieval_queries: tuple[str, ...]
    aliases: tuple[str, ...]

    def as_dict(self, *, include_query_text: bool = False) -> dict:
        payload = {
            "policy_version": self.policy_version,
            "route": self.route.value,
            "locale": self.locale,
            "aliases": list(self.aliases),
            "variant_count": len(self.retrieval_queries),
        }
        if include_query_text:
            payload["original_query"] = self.original_query
            payload["retrieval_query"] = self.retrieval_query
            payload["retrieval_queries"] = list(self.retrieval_queries)
        return payload


class FinancialStatementQueryPolicyV2:
    """Bounded query expansion owned by the retrieval route, not keyword inference."""

    version = QUERY_POLICY_VERSION

    def plan(
        self,
        query: str,
        route: RetrievalRoute | str,
        *,
        locale: str = "vi",
    ) -> RetrievalQueryPlan:
        normalized_query = " ".join(str(query).split())
        if not normalized_query:
            raise ValueError("query must not be empty")
        resolved_route = RetrievalRoute(route)
        normalized_locale = str(locale).strip().casefold()
        aliases = (
            _VI_ROUTE_ALIASES[resolved_route]
            if normalized_locale == "vi" or normalized_locale.startswith("vi-")
            else ()
        )
        query_terms = normalized_query.casefold()
        appended = tuple(alias for alias in aliases if alias.casefold() not in query_terms)
        retrieval_queries = tuple(
            " ".join((normalized_query, alias))
            for alias in appended
        ) or (normalized_query,)
        return RetrievalQueryPlan(
            policy_version=self.version,
            route=resolved_route,
            locale=normalized_locale,
            original_query=normalized_query,
            retrieval_query=retrieval_queries[0],
            retrieval_queries=retrieval_queries,
            aliases=appended,
        )
