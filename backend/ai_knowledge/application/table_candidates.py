from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from ai_knowledge.application.typed_query import (
    FinancialOperation,
    FinancialQueryPlanV2,
    QueryConstraint,
)
from ai_knowledge.application.typed_tables import (
    TypedFinancialCell,
    TypedFinancialTable,
    TypedValueStatus,
)
from ai_knowledge.domain.financial_vocabulary import fold_financial_text
from ai_knowledge.application.source_temporal import column_matches_period_kind


TABLE_CANDIDATE_BUILDER_VERSION = "hierarchical-table-candidates/v2"

_INELIGIBLE_STATUSES = frozenset(
    {
        TypedValueStatus.MISSING,
        TypedValueStatus.NOT_APPLICABLE,
        TypedValueStatus.REFERENCE_ONLY,
    }
)
_FAMILY_COMPATIBILITY = {
    "cash_and_cash_equivalents": {
        "customer_deposits",
        "other_financial_note",
    },
    "inventory": {"other_financial_note"},
    "segment_information": {"revenue", "other_financial_note"},
    "securities_portfolio": {
        "loans_and_credit_quality",
        "other_financial_note",
    },
    "equity_and_eps": {"other_financial_note"},
    "receivables": {"related_parties", "other_financial_note"},
    "loans_and_credit_quality": {
        "securities_portfolio",
        "other_financial_note",
    },
    "tax": {"receivables", "other_financial_note"},
    # A few legacy published contracts classified borrowings tables as a
    # securities portfolio.  Keep them searchable through the governed
    # compatibility boundary until those immutable documents are re-ingested.
    "borrowings_and_debt": {
        "securities_portfolio",
        "other_financial_note",
    },
}
_CONSTRAINT_VALUE_SYNONYMS = {
    "san pham do dang": (
        "chi phi san xuat do dang",
        "chi phi san xuat kinh doanh do dang",
    ),
    "hang hoa": ("goods",),
    "san pham": ("products", "finished goods"),
    "khac": ("others", "other"),
    "total": (
        "cong",
        "tong",
        "tong cong",
        "total",
    ),
    "no xau da xu ly": ("no kho doi da xu ly",),
    "von co phan uu dai": (
        "von cp uu dai",
        "co phieu uu dai",
    ),
    "tai san co dinh vo hinh khac": (
        "tscd vo hinh khac",
    ),
    "chuyen tu xay dung co ban do dang": (
        "chuyen tu sang chi phi xay dung co ban do dang",
    ),
}
_MEASURE_COMPATIBILITY = {
    "gross_amount": {"inventory_amount"},
}


def candidate_table_families(
    requested: tuple[str, ...],
) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(
            family
            for requested_family in requested
            for family in (
                requested_family,
                *_FAMILY_COMPATIBILITY.get(requested_family, ()),
            )
        )
    )


_fold = fold_financial_text


def _contains_folded_phrase(haystack: str, needle: str) -> bool:
    return bool(
        needle
        and re.search(
            rf"(?:^| ){re.escape(needle)}(?: |$)",
            haystack,
        )
    )


def _path_match_score(
    path: tuple[str, ...],
    constraints: tuple[QueryConstraint, ...],
    *,
    source_annual_basis: bool = False,
) -> tuple[float, bool, tuple[str, ...]]:
    folded_path = tuple(
        _fold(str(value).replace("%", " percentage "))
        for value in path
        if value
    )
    joined = " ".join(folded_path)
    score = 0.0
    matched = []
    required_match = True
    groups: dict[str, list[QueryConstraint]] = {}
    for constraint in constraints:
        groups.setdefault(constraint.dimension, []).append(constraint)
    for dimension, group in groups.items():
        hits = []
        for constraint in group:
            meaningful_values = tuple(
                value
                for value in folded_path
                if any(
                    token.isalpha() and len(token) >= 2
                    for token in value.split()
                )
            )
            constraint_hits = []
            folded_constraint = _fold(
                str(constraint.value).replace("%", " percentage ")
            )
            expected_values = (
                folded_constraint,
                *_CONSTRAINT_VALUE_SYNONYMS.get(
                    folded_constraint,
                    (),
                ),
            )
            if dimension == "period_kind":
                if (
                    column_matches_period_kind(path, constraint.value)
                    or (
                        source_annual_basis
                        and _fold(str(constraint.value)) == "annual"
                    )
                ):
                    hits.append(3.0)
                continue
            if dimension == "row_role" and folded_constraint == "total":
                leaf = folded_path[-1].strip() if folded_path else ""
                if leaf in {"cong", "tong", "tong cong", "total"}:
                    hits.append(3.0)
                continue
            for expected in expected_values:
                expected_tokens = set(expected.split())
                if constraint.dimension in {
                    "hierarchical_row",
                    "hierarchical_column",
                }:
                    hit = bool(
                        expected
                        and joined
                        and (
                            expected == joined
                            or _contains_folded_phrase(joined, expected)
                            or _contains_folded_phrase(expected, joined)
                        )
                    )
                else:
                    hit = bool(
                    expected
                    and (
                        (
                            _contains_folded_phrase(joined, expected)
                            and any(
                                token.isalpha() and len(token) >= 2
                                for token in joined.split()
                            )
                        )
                        or any(
                            _contains_folded_phrase(expected, value)
                            for value in meaningful_values
                            if value
                        )
                        or any(
                            {
                                token
                                for token in value.split()
                                if not token.isdigit()
                            }
                            <= expected_tokens
                            for value in meaningful_values
                            if value
                            and {
                                token
                                for token in value.split()
                                if not token.isdigit()
                            }
                        )
                    )
                    )
                if hit:
                    specificity = min(
                        max(
                            (len(value) for value in folded_path),
                            default=0,
                        )
                        / 100,
                        1.0,
                    )
                    constraint_hits.append(
                        3.0
                        if expected == joined
                        else 2.0 + specificity
                    )
            if constraint_hits:
                hits.append(max(constraint_hits))
        if hits:
            matched.append(dimension)
            score += max(hits)
        elif any(constraint.required for constraint in group):
            required_match = False
    return score, required_match, tuple(matched)


def _has_verified_runtime_annual_basis(
    table: TypedFinancialTable,
    cell: TypedFinancialCell,
) -> bool:
    """Check the ephemeral same-source basis before annual path matching."""

    if (
        not table.table_id.startswith("runtime-statement:")
        or not table.parser_version.startswith("canonical-financial-table-parser/")
        or str(table.report_type).strip().lower()
        != "annual_audited_financial_statement"
        or not table.report_period.endswith("-12-31")
        or cell.period != table.report_period
        or not table.runtime_period_basis_evidence
    ):
        return False
    year = table.report_period[:4]
    column_text = _fold(" ".join(str(part) for part in cell.column_path))
    if (
        not year.isdigit()
        or not any(year in str(path_part) for path_part in cell.column_path)
        or re.search(
            r"\b(?:q[1-4]|quy|quarter|ytd|year to date|luy ke|thang|month|months)\b",
            column_text,
        )
    ):
        return False
    for evidence in table.runtime_period_basis_evidence:
        excerpt = _fold(str(evidence.get("excerpt") or ""))
        try:
            page = int(evidence.get("page"))
            line_start = int(evidence.get("line_start"))
            line_end = int(evidence.get("line_end"))
        except (TypeError, ValueError):
            continue
        explicit_basis = (
            excerpt.startswith("cho nam ket thuc ngay 31 thang 12 nam")
            or "for the year ended 31 december" in excerpt
            or "for the year ended december 31" in excerpt
        )
        if (
            evidence.get("basis_kind") == "explicit_year_ended_annual_period"
            and evidence.get("document_version_id") == table.document_version_id
            and evidence.get("period") == table.report_period
            and evidence.get("basis_year") == int(year)
            and evidence.get("report_type") == "annual_audited_financial_statement"
            and bool(re.fullmatch(r"[0-9a-f]{64}", str(evidence.get("source_sha256") or "")))
            and bool(re.fullmatch(r"[0-9a-f]{64}", str(evidence.get("content_sha256") or "")))
            and 1 <= page <= 8
            and line_start == line_end
            and explicit_basis
            and year in excerpt
        ):
            return True
    return False


def path_matches_constraint(
    path: tuple[str, ...],
    constraint: QueryConstraint,
) -> bool:
    score, _, _ = _path_match_score(path, (constraint,))
    return score > 0


def contextual_row_path(
    table: TypedFinancialTable,
    cell: TypedFinancialCell,
) -> tuple[str, ...]:
    """Recover a bounded parent path from common ``-``/``+`` note rows.

    Older typed contracts retained row order and list markers but flattened
    the hierarchy.  For a child ``+`` row, the nearest preceding ``-`` row is
    its parent; an optional ``a)``/``b)`` group is its grandparent.  This is
    used only for matching constraints and never mutates source evidence.
    """
    if not cell.row_path:
        return cell.row_path
    label = str(cell.row_path[0])
    is_child = re.match(r"^\s*\+", label) is not None
    is_parent = re.match(r"^\s*[-–—]", label) is not None
    if not (is_child or is_parent):
        return cell.row_path

    prior_rows: dict[int, str] = {}
    for candidate in table.cells:
        if candidate.row_index >= cell.row_index or not candidate.row_path:
            continue
        prior_rows.setdefault(candidate.row_index, str(candidate.row_path[0]))
    ordered = [prior_rows[index] for index in sorted(prior_rows, reverse=True)]
    ancestors: list[str] = []
    if is_child:
        parent = next(
            (value for value in ordered if re.match(r"^\s*[-–—]", value)),
            None,
        )
        if parent:
            ancestors.append(parent)
            parent_index = ordered.index(parent)
            ordered = ordered[parent_index + 1 :]
    group = next(
        (value for value in ordered if re.match(r"^\s*[a-zA-Z]\s*[.)]", value)),
        None,
    )
    if group:
        ancestors.append(group)
    return (*tuple(reversed(ancestors)), *cell.row_path)


def _canonical_label(value: str) -> str:
    """Ignore statement numbering and footnote markers, not financial qualifiers."""
    value = re.sub(r"\s*\((?:\*+|\d+[a-z]?)\)\s*$", "", value, flags=re.I)
    value = re.sub(r"^\s*(?:\d+[.)]?|[IVX]+[.)])\s+", "", value)
    return _fold(value)


def _canonical_metric_match(
    table: TypedFinancialTable,
    cell: TypedFinancialCell,
    constraints: tuple[QueryConstraint, ...],
) -> tuple[float, bool, tuple[str, ...]]:
    """Bind named metrics to complete source labels or a proven table total.

    Bidirectional substring matching can turn cash equivalents into cash and
    cash equivalents. A generic total is meaningful only with its own table
    title and an unambiguous terminal total row; a neighbouring subtotal or a
    total in an unrelated note does not inherit the requested metric.
    """
    if not constraints:
        return 0.0, True, ()
    aliases = {_canonical_label(item.value) for item in constraints if item.value}
    path = contextual_row_path(table, cell)
    leaf = _canonical_label(path[-1]) if path else ""
    match = leaf in aliases or _canonical_label(" ".join(path)) in aliases
    if not match and len(path) == 1 and leaf in {"cong", "tong", "tong cong", "total"}:
        title = _canonical_label(table.table_title or table.note_title)
        total_rows = {
            item.row_index for item in table.cells
            if item.row_path and _canonical_label(item.row_path[-1])
            in {"cong", "tong", "tong cong", "total"}
        }
        final_row = max((item.row_index for item in table.cells), default=-1)
        match = title in aliases and total_rows == {cell.row_index} and cell.row_index == final_row
    return (
        3.0 if match else 0.0,
        match or not any(item.required for item in constraints),
        ("canonical_metric",) if match else (),
    )


@dataclass(frozen=True)
class TableCandidate:
    table: TypedFinancialTable
    score: float
    score_components: tuple[tuple[str, float], ...]


@dataclass(frozen=True)
class AxisCandidate:
    path: tuple[str, ...]
    score: float
    matched_dimensions: tuple[str, ...]
    measure: str = ""
    position: str = ""


@dataclass(frozen=True)
class CellCandidate:
    table: TypedFinancialTable
    cell: TypedFinancialCell
    table_score: float
    row_match: AxisCandidate
    column_match: AxisCandidate
    score: float
    matches_required_dimensions: bool
    matches_measure: bool
    matches_period: bool
    matches_scope: bool
    score_components: tuple[tuple[str, float], ...]


@dataclass(frozen=True)
class HierarchicalCandidateResult:
    table_candidates: tuple[TableCandidate, ...]
    cell_candidates: tuple[CellCandidate, ...]
    builder_version: str = TABLE_CANDIDATE_BUILDER_VERSION


class HierarchicalTableCandidateBuilder:
    version = TABLE_CANDIDATE_BUILDER_VERSION
    max_tables = 10
    # Table summaries and multi-row operations must not lose a lower-ranked
    # requested row merely because repeated comparative tables occupy the
    # first 50 candidate slots. Candidate construction already scans all
    # eligible cells, so this only raises the bounded result window.
    max_cells = 250

    def build(
        self,
        plan: FinancialQueryPlanV2,
        tables: tuple[TypedFinancialTable, ...],
    ) -> HierarchicalCandidateResult:
        table_candidates = []
        cell_candidates = []
        for table in tables:
            eligibility = self._table_eligibility(plan, table)
            if eligibility is None:
                continue
            table_score, table_components = eligibility
            table_candidate = TableCandidate(
                table=table,
                score=table_score,
                score_components=table_components,
            )
            table_candidates.append(table_candidate)
            for cell in table.cells:
                if cell.status in _INELIGIBLE_STATUSES:
                    continue
                source_annual_basis = _has_verified_runtime_annual_basis(
                    table, cell
                )
                canonical_constraints = tuple(
                    constraint for constraint in plan.row_dimensions
                    if constraint.dimension == "canonical_metric"
                )
                canonical_score, canonical_required, canonical_dimensions = (
                    _canonical_metric_match(table, cell, canonical_constraints)
                )
                if not canonical_required:
                    continue
                status_constraints = tuple(
                    constraint
                    for constraint in (
                        *plan.row_dimensions,
                        *plan.column_dimensions,
                    )
                    if constraint.dimension == "value_status"
                )
                matches_status = (
                    not status_constraints
                    or any(
                        cell.status.value == constraint.value
                        for constraint in status_constraints
                    )
                )
                if (
                    not matches_status
                    and any(
                        constraint.required
                        for constraint in status_constraints
                    )
                ):
                    continue
                path_column_constraints = tuple(
                    constraint
                    for constraint in plan.column_dimensions
                    if constraint.dimension
                    not in {"position", "value_status"}
                )
                position_constraints = tuple(
                    constraint
                    for constraint in plan.column_dimensions
                    if constraint.dimension == "position"
                )
                if plan.operation == FinancialOperation.MATRIX_LOOKUP:
                    hierarchical_row_constraints = tuple(
                        constraint
                        for constraint in plan.row_dimensions
                        if constraint.dimension == "hierarchical_row"
                    )
                    hierarchical_column_constraints = tuple(
                        constraint
                        for constraint in path_column_constraints
                        if constraint.dimension == "hierarchical_column"
                    )
                    coordinate_constraints = {}
                    for constraint in (
                        *plan.row_dimensions,
                        *path_column_constraints,
                    ):
                        if constraint.dimension in {
                            "value_status",
                            "hierarchical_row",
                            "hierarchical_column",
                            "canonical_metric",
                        }:
                            continue
                        key = (constraint.dimension, constraint.value)
                        coordinate_constraints[key] = QueryConstraint(
                            constraint.dimension,
                            constraint.value,
                            (
                                coordinate_constraints.get(
                                    key,
                                    constraint,
                                ).required
                                or constraint.required
                            ),
                        )
                    (
                        row_score,
                        row_required,
                        row_dimensions,
                    ) = _path_match_score(
                        (*cell.row_path, *cell.column_path),
                        tuple(coordinate_constraints.values()),
                        source_annual_basis=source_annual_basis,
                    )
                    (
                        hierarchical_row_score,
                        hierarchical_row_required,
                        hierarchical_row_dimensions,
                    ) = _path_match_score(
                        cell.row_path,
                        hierarchical_row_constraints,
                    )
                    (
                        column_score,
                        column_required,
                        column_dimensions,
                    ) = _path_match_score(
                        cell.column_path,
                        hierarchical_column_constraints,
                        source_annual_basis=source_annual_basis,
                    )
                    row_score += hierarchical_row_score
                    row_required = (
                        row_required and hierarchical_row_required
                    )
                    row_dimensions += hierarchical_row_dimensions
                else:
                    table_context_dimensions = {
                        "debt_item",
                        "maturity",
                        "financing_source",
                    }
                    table_context_constraints = tuple(
                        constraint
                        for constraint in plan.row_dimensions
                        if constraint.dimension in table_context_dimensions
                    )
                    direct_row_constraints = tuple(
                        constraint
                        for constraint in plan.row_dimensions
                        if constraint.dimension
                        not in {*table_context_dimensions, "value_status", "canonical_metric"}
                    )
                    (
                        row_score,
                        row_required,
                        row_dimensions,
                    ) = _path_match_score(
                        contextual_row_path(table, cell),
                        direct_row_constraints,
                    )
                    if table_context_constraints:
                        (
                            context_score,
                            context_required,
                            context_dimensions,
                        ) = _path_match_score(
                            (
                                table.note_title,
                                table.table_title,
                                *contextual_row_path(table, cell),
                            ),
                            table_context_constraints,
                        )
                        row_score += context_score
                        row_required = (
                            row_required and context_required
                        )
                        row_dimensions += context_dimensions
                    (
                        column_score,
                        column_required,
                        column_dimensions,
                    ) = _path_match_score(
                        cell.column_path,
                        path_column_constraints,
                        source_annual_basis=source_annual_basis,
                    )
                row_score += canonical_score
                row_dimensions += canonical_dimensions
                if position_constraints:
                    position_values = {
                        constraint.value for constraint in position_constraints
                    }
                    if cell.position in position_values:
                        column_score += 2.0
                        column_dimensions += ("position",)
                    elif any(
                        constraint.required
                        for constraint in position_constraints
                    ) and cell.position:
                        column_required = False
                matches_measure = (
                    not plan.measure
                    or cell.measure == plan.measure
                    or cell.measure
                    in _MEASURE_COMPATIBILITY.get(plan.measure, set())
                    or cell.measure in {"", "value"}
                )
                matches_position = (
                    not plan.position
                    or not cell.position
                    or cell.position == plan.position
                )
                matches_period = (
                    not plan.periods
                    or (
                        plan.position == "opening"
                        and cell.period in plan.periods
                    )
                    or (
                        plan.operation
                        in {
                            FinancialOperation.ROW_LOOKUP,
                            FinancialOperation.COLUMN_LOOKUP,
                            FinancialOperation.COMPARISON,
                            FinancialOperation.AGGREGATION,
                            FinancialOperation.TABLE_SUMMARY,
                            FinancialOperation.MULTI_TABLE_COMPOSITION,
                        }
                        and plan.position != "opening"
                    )
                    or cell.period in plan.periods
                )
                matches_scope = (
                    plan.consolidated is None
                    or table.consolidated == plan.consolidated
                )
                matches_unit_preference = (
                    not plan.unit_preference
                    or (
                        plan.unit_preference == "monetary"
                        and cell.unit != "%"
                        and bool(cell.currency)
                    )
                    or (
                        plan.unit_preference == "percentage"
                        and cell.unit == "%"
                    )
                )
                required = row_required and column_required
                if not (
                    required
                    and matches_measure
                    and matches_position
                    and matches_period
                    and matches_scope
                    and matches_unit_preference
                ):
                    continue
                measure_score = (
                    3.0
                    if plan.measure and cell.measure == plan.measure
                    else 2.0
                    if (
                        plan.measure
                        and cell.measure
                        in _MEASURE_COMPATIBILITY.get(plan.measure, set())
                    )
                    else 1.0
                    if plan.measure and cell.measure in {"", "value"}
                    else 0.0
                )
                position_score = (
                    2.0
                    if plan.position
                    else 0.5
                    if (
                        plan.periods
                        and plan.operation != FinancialOperation.COMPARISON
                        and cell.position == "closing"
                    )
                    else 0.0
                )
                period_score = 2.0 if plan.periods else 0.0
                total = (
                    table_score
                    + row_score
                    + column_score
                    + measure_score
                    + position_score
                    + period_score
                )
                cell_candidates.append(
                    CellCandidate(
                        table=table,
                        cell=cell,
                        table_score=table_score,
                        row_match=AxisCandidate(
                            path=cell.row_path,
                            score=row_score,
                            matched_dimensions=row_dimensions,
                        ),
                        column_match=AxisCandidate(
                            path=cell.column_path,
                            score=(
                                column_score
                                + measure_score
                                + position_score
                            ),
                            matched_dimensions=column_dimensions,
                            measure=cell.measure,
                            position=cell.position,
                        ),
                        score=total,
                        matches_required_dimensions=required,
                        matches_measure=matches_measure,
                        matches_period=matches_period,
                        matches_scope=matches_scope,
                        score_components=(
                            ("table", table_score),
                            ("row", row_score),
                            ("column", column_score),
                            ("measure", measure_score),
                            ("position", position_score),
                        ("period", period_score),
                        (
                            "value_status",
                            2.0 if status_constraints else 0.0,
                        ),
                    ),
                )
                )

        table_candidates.sort(
            key=lambda candidate: (-candidate.score, candidate.table.table_id)
        )
        cell_candidates.sort(
            key=lambda candidate: (-candidate.score, candidate.cell.cell_id)
        )
        return HierarchicalCandidateResult(
            table_candidates=tuple(table_candidates[: self.max_tables]),
            cell_candidates=tuple(cell_candidates[: self.max_cells]),
        )

    @staticmethod
    def _table_eligibility(
        plan: FinancialQueryPlanV2,
        table: TypedFinancialTable,
    ) -> tuple[float, tuple[tuple[str, float], ...]] | None:
        if not table.searchable:
            return None
        if plan.ticker and table.ticker.upper() != plan.ticker.upper():
            return None
        if plan.report_type and table.report_type != plan.report_type:
            return None
        if (
            plan.consolidated is not None
            and table.consolidated != plan.consolidated
        ):
            return None
        exact_family = table.table_family in plan.table_families
        compatible_families = {
            compatible
            for family in plan.table_families
            for compatible in _FAMILY_COMPATIBILITY.get(family, ())
        }
        compatible_family = table.table_family in compatible_families
        title = _fold(f"{table.note_title} {table.table_title}")
        explicit_title_match = any(
            _fold(term) and _fold(term) in title
            for term in plan.explicit_table_title_terms
        )
        if plan.explicit_table_title_terms and not explicit_title_match:
            return None
        if (
            plan.table_families
            and not explicit_title_match
            and not (exact_family or compatible_family)
        ):
            return None

        family_score = (
            0.0
            if explicit_title_match
            else 5.0
            if exact_family
            else 1.0
            if compatible_family
            else 0.0
        )
        title_score = float(
            sum(
                1
                for term in plan.table_title_terms
                if _fold(term) and _fold(term) in title
            )
        )
        metadata_score = 0.0
        metadata_score += 2.0 if plan.ticker else 0.0
        metadata_score += 2.0 if plan.periods else 0.0
        metadata_score += 1.0 if plan.report_type else 0.0
        metadata_score += 1.0 if plan.consolidated is not None else 0.0
        components = (
            ("family", family_score),
            ("title", title_score),
            ("metadata", metadata_score),
        )
        return sum(value for _, value in components), components
