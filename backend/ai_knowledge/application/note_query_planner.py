from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum


NOTE_QUERY_PLANNER_VERSION = "financial-note-query-planner/v1"


class NoteQueryIntent(StrEnum):
    POINT_LOOKUP = "point_lookup"
    COMPOSITION = "composition"
    COMPARISON = "comparison"
    SOURCE_TRACE = "source_trace"
    ANALYSIS_INPUT = "analysis_input"


class NoteEvidenceObligation(StrEnum):
    CELL = "cell"
    ROW = "row"
    TABLE = "table"
    MULTI_TABLE = "multi_table"
    SOURCE = "source"


_SOURCE_PATTERNS = ("nguon", "so trang", "trang nao", "o dau", "truy nguoc", "citation")
_COMPOSITION_PATTERNS = ("gom nhung", "gom cac", "co cau", "cac khoan muc", "bao gom")
_ANALYSIS_PATTERNS = ("danh gia", "phan tich", "rui ro", "lam du lieu dau vao", "nha dau tu")
_FINANCIAL_LANGUAGE_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("chi phi lai vay", ("tien lai vay phai chiu",)),
    ("loi nhuan sau thue", ("lai rong sau thue",)),
    ("hang ton kho", ("ton kho",)),
    ("phai thu khach hang", ("cong no phai thu tu khach hang",)),
    ("phai tra nguoi ban", ("cong no nha cung cap",)),
    ("tien gui co ky han", ("tien gui ky han",)),
    ("du phong", ("khoan du phong",)),
    ("vay ngan han", ("no vay ngan han",)),
    ("vay dai han", ("no vay dai han",)),
)
_GENERIC_ROW_TERMS = frozenset(
    {
        "tong",
        "tong cong",
        "total",
        "so cuoi nam",
        "so dau nam",
        "so du cuoi nam",
    }
)
_FAMILY_ALIASES: dict[str, tuple[str, ...]] = {
    "inventory": ("hang ton kho", "du phong giam gia hang ton kho"),
    "customer_deposits": ("tien gui khach hang", "co cau tien gui"),
    "loans_and_credit_quality": ("cho vay", "du no", "no xau", "chat luong tin dung"),
    "securities_portfolio": ("fvtpl", "afs", "htm", "danh muc chung khoan"),
    "receivables": ("phai thu", "tuoi no"),
    "payables": ("phai tra",),
    "borrowings_and_debt": ("vay no", "lich dao han", "no vay"),
    "fixed_assets": ("tai san co dinh",),
    "construction_in_progress": ("xay dung co ban do dang", "cip"),
    "revenue": ("doanh thu",),
    "expenses": ("chi phi", "gia von"),
    "tax": ("thue",),
    "equity_and_eps": ("von chu so huu", "eps", "lai tren co phieu"),
    "related_parties": ("ben lien quan",),
    "segment_information": ("phan khuc", "bo phan"),
    "commitments_and_contingencies": ("cam ket", "nghia vu tiem tang"),
    "financial_risk": ("rui ro tai chinh", "rui ro thanh khoan", "rui ro lai suat"),
}


def _fold(value: str) -> str:
    translated = value.translate({0x0110: "D", 0x0111: "d"})
    normalized = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


def _contains_phrase(text: str, phrase: str) -> bool:
    return re.search(
        rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])",
        text,
    ) is not None


def canonicalize_financial_language(value: str) -> str:
    folded = _fold(value)
    for canonical, aliases in _FINANCIAL_LANGUAGE_GROUPS:
        for alias in aliases:
            folded = re.sub(
                rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])",
                canonical,
                folded,
            )
    return re.sub(r"\s+", " ", folded).strip()


@dataclass(frozen=True)
class FinancialNoteQueryPlan:
    planner_version: str
    intent: NoteQueryIntent
    obligations: tuple[NoteEvidenceObligation, ...]
    inferred_table_families: tuple[str, ...]
    retrieval_queries: tuple[str, ...]
    underspecified: bool
    clarification_required: bool
    reasons: tuple[str, ...]

    def as_dict(self, *, include_queries: bool = False) -> dict:
        payload = {
            "planner_version": self.planner_version,
            "intent": self.intent.value,
            "obligations": [value.value for value in self.obligations],
            "inferred_table_families": list(self.inferred_table_families),
            "variant_count": len(self.retrieval_queries),
            "underspecified": self.underspecified,
            "clarification_required": self.clarification_required,
            "reasons": list(self.reasons),
        }
        if include_queries:
            payload["retrieval_queries"] = list(self.retrieval_queries)
        return payload


class FinancialNoteQueryPlannerV1:
    version = NOTE_QUERY_PLANNER_VERSION

    def plan(
        self,
        query: str,
        *,
        exact_row_match_count: int | None = None,
        candidate_table_count: int | None = None,
    ) -> FinancialNoteQueryPlan:
        normalized = " ".join(str(query).split())
        if not normalized:
            raise ValueError("query must not be empty")
        folded = _fold(normalized)
        intent = NoteQueryIntent.POINT_LOOKUP
        if folded.startswith("so sanh ") or (
            " so sanh " in f" {folded} " and " giua " in f" {folded} "
        ) or folded.startswith("doi chieu ") or (
            " thay doi " in f" {folded} "
            and " tu " in f" {folded} "
            and " sang " in f" {folded} "
        ):
            intent = NoteQueryIntent.COMPARISON
        elif any(_contains_phrase(folded, pattern) for pattern in _SOURCE_PATTERNS):
            intent = NoteQueryIntent.SOURCE_TRACE
        elif any(_contains_phrase(folded, pattern) for pattern in _COMPOSITION_PATTERNS):
            intent = NoteQueryIntent.COMPOSITION
        elif any(_contains_phrase(folded, pattern) for pattern in _ANALYSIS_PATTERNS):
            intent = NoteQueryIntent.ANALYSIS_INPUT
        obligations = {
            NoteQueryIntent.POINT_LOOKUP: (
                NoteEvidenceObligation.CELL,
                NoteEvidenceObligation.SOURCE,
            ),
            NoteQueryIntent.COMPOSITION: (
                NoteEvidenceObligation.MULTI_TABLE,
                NoteEvidenceObligation.ROW,
                NoteEvidenceObligation.SOURCE,
            ),
            NoteQueryIntent.COMPARISON: (
                NoteEvidenceObligation.CELL,
                NoteEvidenceObligation.ROW,
                NoteEvidenceObligation.SOURCE,
            ),
            NoteQueryIntent.SOURCE_TRACE: (
                NoteEvidenceObligation.SOURCE,
                NoteEvidenceObligation.TABLE,
            ),
            NoteQueryIntent.ANALYSIS_INPUT: (
                NoteEvidenceObligation.MULTI_TABLE,
                NoteEvidenceObligation.SOURCE,
            ),
        }[intent]
        families = tuple(
            family
            for family, aliases in _FAMILY_ALIASES.items()
            if any(_contains_phrase(folded, alias) for alias in aliases)
        )
        generic_row = any(
            folded.startswith(f"{term} cua ")
            or f" cho {term} cua " in f" {folded} "
            or folded.startswith(f"so sanh {term} cua ")
            or folded.startswith(f"doi chieu {term} cua ")
            for term in _GENERIC_ROW_TERMS
        )
        generic_row = generic_row or re.search(
            r"(?:^|[^a-z0-9])\d+[.)-]?\s+tien\s+cua\b",
            folded,
        ) is not None
        has_period_cue = re.search(r"\b(?:19|20)\d{2}\b", folded) is not None
        reasons = []
        if generic_row:
            reasons.append("generic_row_term")
        if (
            exact_row_match_count is not None
            and exact_row_match_count > 1
            and not has_period_cue
        ):
            reasons.append("multiple_exact_row_matches")
        if (
            candidate_table_count is not None
            and candidate_table_count > 1
            and not families
            and not has_period_cue
        ):
            reasons.append("multiple_tables_without_topic")
        underspecified = bool(reasons)
        clarification_required = generic_row and intent in {
            NoteQueryIntent.POINT_LOOKUP,
            NoteQueryIntent.SOURCE_TRACE,
            NoteQueryIntent.COMPARISON,
        }
        expansions = [normalized]
        canonical_query = canonicalize_financial_language(normalized)
        if canonical_query != folded:
            expansions.append(canonical_query)
        for family in families:
            for alias in _FAMILY_ALIASES[family][:2]:
                if alias not in folded:
                    expansions.append(f"{normalized} {alias}")
        return FinancialNoteQueryPlan(
            planner_version=self.version,
            intent=intent,
            obligations=obligations,
            inferred_table_families=families,
            retrieval_queries=tuple(dict.fromkeys(expansions))[:3],
            underspecified=underspecified,
            clarification_required=clarification_required,
            reasons=tuple(reasons),
        )
