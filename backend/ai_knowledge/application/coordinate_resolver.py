from __future__ import annotations

import re
from dataclasses import replace

from ai_knowledge.application.financial_coordinates import (
    CoordinateIdentity,
    CoordinateResolution,
    ResolvedCoordinate,
    ResolvedOperand,
    ResolutionStatus,
)
from ai_knowledge.application.table_candidates import (
    HierarchicalTableCandidateBuilder,
    _fold,
)
from ai_knowledge.application.typed_query import (
    FinancialOperandSpec,
    FinancialOperation,
    FinancialQueryPlanV2,
)
from ai_knowledge.application.typed_tables import (
    TypedFinancialTable,
    TypedValueStatus,
)
from ai_knowledge.domain.financial_vocabulary import (
    financial_terms,
    fold_financial_text,
)


class FinancialCoordinateResolver:
    """Resolve typed operands before deterministic financial execution."""

    def __init__(
        self,
        candidate_builder: HierarchicalTableCandidateBuilder | None = None,
    ):
        self.candidate_builder = (
            candidate_builder or HierarchicalTableCandidateBuilder()
        )

    def resolve(
        self,
        plan: FinancialQueryPlanV2,
        tables: tuple[TypedFinancialTable, ...],
    ) -> CoordinateResolution:
        if (
            plan.operation == FinancialOperation.AGGREGATION
            and len(plan.operands) <= 1
        ):
            implicit = self._resolve_implicit_aggregation(plan, tables)
            if implicit is not None:
                return implicit
        resolved = []
        for operand in plan.effective_operands:
            eligible_tables = self._eligible_tables(operand, tables)
            candidate_operand = (
                self._discovery_operand(operand)
                if plan.operation == FinancialOperation.TABLE_SUMMARY
                else operand
            )
            operand_plan = replace(
                plan,
                table_families=candidate_operand.table_families,
                table_title_terms=candidate_operand.table_title_terms,
                row_dimensions=candidate_operand.row_dimensions,
                column_dimensions=candidate_operand.column_dimensions,
                measure=candidate_operand.measure,
                position=candidate_operand.position,
                periods=candidate_operand.periods,
                unit_preference=candidate_operand.unit_preference,
                operands=(candidate_operand,),
            )
            candidates = tuple(
                candidate
                for candidate in self.candidate_builder.build(
                    operand_plan,
                    eligible_tables,
                ).cell_candidates
                if self._satisfies_hard_coordinate_constraints(
                    operand,
                    candidate.cell,
                )
            )
            if not candidates:
                return CoordinateResolution(
                    status=ResolutionStatus.INSUFFICIENT,
                    resolved=tuple(resolved),
                    missing_dimensions=(operand.operand_id,),
                    reason=(
                        "no_eligible_cells"
                        if not tables
                        else "operand_has_no_eligible_coordinate"
                    ),
                )

            unique = {}
            for candidate in candidates:
                identity = CoordinateIdentity.from_table_cell(
                    candidate.table,
                    candidate.cell,
                )
                unique.setdefault(
                    identity,
                    ResolvedCoordinate(
                        identity=identity,
                        table=candidate.table,
                        cell=candidate.cell,
                        score=(
                            candidate.score
                            + self._semantic_coordinate_score(
                                operand,
                                candidate.table,
                                candidate.cell,
                            )
                            + self._document_recency_score(
                                candidate.table,
                                eligible_tables,
                            )
                        ),
                        matched_dimensions=tuple(
                            dict.fromkeys(
                                (
                                    *candidate.row_match.matched_dimensions,
                                    *candidate.column_match.matched_dimensions,
                                )
                            )
                        ),
                    ),
                )
            if plan.operation == FinancialOperation.TABLE_SUMMARY:
                return self._resolve_table_summary(
                    operand,
                    tuple(unique.values()),
                )
            ranked = sorted(
                unique.values(),
                key=lambda item: (-item.score, item.identity.table_id),
            )
            top_score = ranked[0].score
            top = tuple(
                item
                for item in ranked
                if abs(item.score - top_score) < 1e-9
            )
            top = self._collapse_equivalent_coordinates(top)
            top = self._prefer_primary_value_column(top, operand)
            top = self._prefer_same_period_disclosure(top, operand)
            if any(
                item.cell.status == TypedValueStatus.DASH_AMBIGUOUS
                for item in top
            ):
                return CoordinateResolution(
                    status=ResolutionStatus.REVIEW_REQUIRED,
                    resolved=tuple(resolved),
                    alternatives=top,
                    reason="dash_is_ambiguous_zero_or_missing",
                )
            if len(top) > 1:
                return CoordinateResolution(
                    status=ResolutionStatus.AMBIGUOUS,
                    resolved=tuple(resolved),
                    conflicting_dimensions=self._conflicting_dimensions(top),
                    alternatives=top,
                    reason="multiple_material_coordinates",
                )
            resolved.append(
                ResolvedOperand(
                    operand_id=operand.operand_id,
                    coordinate=top[0],
                )
            )
        return CoordinateResolution(
            status=ResolutionStatus.RESOLVED,
            resolved=tuple(resolved),
        )

    @staticmethod
    def _prefer_same_period_disclosure(coordinates, operand):
        """Use the period's own filing when a later comparative repeats it.

        This is restricted to canonical point operands with identical values
        and accounting dimensions. A restatement with a different value stays
        ambiguous; neither score nor document recency can hide that conflict.
        """
        if len(coordinates) < 2 or len(operand.periods) != 1 or not any(
            item.dimension == "canonical_metric" for item in operand.row_dimensions
        ):
            return coordinates
        dimensions = {
            (item.table.ticker, item.table.consolidated, item.table.report_type,
             item.cell.row_path, item.cell.period, item.cell.position,
             item.cell.measure, item.identity.unit, item.cell.status,
             item.cell.scaled_value)
            for item in coordinates
        }
        if len(dimensions) != 1:
            return coordinates
        primary = tuple(item for item in coordinates if item.table.report_period == item.cell.period == operand.periods[0])
        return primary if len(primary) == 1 else coordinates

    @staticmethod
    def _collapse_equivalent_coordinates(
        coordinates: tuple[ResolvedCoordinate, ...],
    ) -> tuple[ResolvedCoordinate, ...]:
        """Collapse duplicate disclosures without hiding real conflicts.

        Some filings repeat the same total across adjacent typed subtables.
        Table ids and source lines differ, but the material coordinate and
        normalized value are identical. Treating those copies as conflicting
        makes a source-verified answer impossible. Values, periods, paths,
        units, statuses, or document versions that differ remain separate and
        therefore continue to fail closed as ambiguous.
        """

        equivalent: dict[tuple, ResolvedCoordinate] = {}
        for coordinate in coordinates:
            cell = coordinate.cell
            identity = coordinate.identity
            key = (
                identity.document_version_id,
                identity.row_path,
                identity.column_path,
                identity.period,
                identity.position,
                identity.measure,
                identity.unit,
                identity.value_status,
                cell.normalized_value,
                cell.scaled_value,
            )
            current = equivalent.get(key)
            if (
                current is None
                or coordinate.table.source_locator
                < current.table.source_locator
            ):
                equivalent[key] = coordinate
        return tuple(equivalent.values())

    @staticmethod
    def _prefer_primary_value_column(
        coordinates: tuple[ResolvedCoordinate, ...],
        operand: FinancialOperandSpec,
    ) -> tuple[ResolvedCoordinate, ...]:
        """Use the statement's primary value column when no submeasure is named.

        Borrowing movement notes commonly disclose both ``Giá trị`` and
        ``Số có khả năng trả nợ`` for the same row and date.  A question that
        only asks for the amount of the row means the primary ``Giá trị``
        coordinate; treating both columns as equally material creates a false
        ambiguity.  Keep fail-closed behaviour for different rows, periods,
        measures, or explicitly requested repayment-capacity coordinates.
        """

        if len(coordinates) <= 1:
            return coordinates
        query = fold_financial_text(
            " ".join(
                constraint.value
                for constraint in (
                    *operand.row_dimensions,
                    *operand.column_dimensions,
                )
                if constraint.dimension == "query_row"
            )
        )
        if any(
            phrase in query
            for phrase in (
                "so co kha nang tra no",
                "kha nang tra no",
                "repayment capacity",
            )
        ):
            return coordinates

        material_axes = {
            (
                item.identity.document_version_id,
                item.identity.row_path,
                item.identity.period,
                item.identity.position,
                item.identity.measure,
                item.identity.unit,
                item.identity.value_status,
            )
            for item in coordinates
        }
        if len(material_axes) != 1:
            return coordinates

        primary = tuple(
            item
            for item in coordinates
            if fold_financial_text(item.cell.column_path[-1])
            in {"gia tri", "gia tri vnd", "value", "value vnd"}
        )
        return primary if len(primary) == 1 else coordinates

    def _resolve_implicit_aggregation(
        self,
        plan: FinancialQueryPlanV2,
        tables: tuple[TypedFinancialTable, ...],
    ) -> CoordinateResolution | None:
        operand = plan.effective_operands[0]
        discovery_operand = self._discovery_operand(operand)
        discovery_plan = replace(
            plan,
            row_dimensions=discovery_operand.row_dimensions,
            column_dimensions=discovery_operand.column_dimensions,
            operands=(discovery_operand,),
        )
        candidates = tuple(
            candidate
            for candidate in self.candidate_builder.build(
                discovery_plan,
                self._eligible_tables(operand, tables),
            ).cell_candidates
            if self._satisfies_hard_coordinate_constraints(
                operand,
                candidate.cell,
            )
        )
        query = fold_financial_text(
            " ".join(
                constraint.value
                for constraint in (
                    *operand.row_dimensions,
                    *operand.column_dimensions,
                )
                if constraint.dimension == "query_row"
            )
        )
        if not query:
            return None
        total_labels = {"cong", "tong", "tong cong", "total"}
        selected: dict[CoordinateIdentity, ResolvedCoordinate] = {}
        for candidate in candidates:
            leaf = (
                fold_financial_text(candidate.cell.row_path[-1])
                if candidate.cell.row_path
                else ""
            )
            if (
                not leaf
                or leaf in total_labels
                or not self._phrase_in_query(leaf, query)
            ):
                continue
            identity = CoordinateIdentity.from_table_cell(
                candidate.table,
                candidate.cell,
            )
            selected.setdefault(
                identity,
                ResolvedCoordinate(
                    identity=identity,
                    table=candidate.table,
                    cell=candidate.cell,
                    score=(
                        candidate.score
                        + self._semantic_coordinate_score(
                            operand,
                            candidate.table,
                            candidate.cell,
                        )
                        + self._document_recency_score(
                            candidate.table,
                            tables,
                        )
                    ),
                    matched_dimensions=tuple(
                        dict.fromkeys(
                            (
                                *candidate.row_match.matched_dimensions,
                                *candidate.column_match.matched_dimensions,
                            )
                        )
                    ),
                ),
            )
        coordinates = tuple(
            sorted(
                selected.values(),
                key=lambda item: (
                    item.identity.table_id,
                    item.identity.row_path,
                ),
            )
        )
        if len(coordinates) < 2:
            return None
        if any(
            coordinate.cell.status == TypedValueStatus.DASH_AMBIGUOUS
            for coordinate in coordinates
        ):
            return CoordinateResolution(
                status=ResolutionStatus.REVIEW_REQUIRED,
                alternatives=coordinates,
                reason="dash_is_ambiguous_zero_or_missing",
            )
        return CoordinateResolution(
            status=ResolutionStatus.RESOLVED,
            resolved=tuple(
                ResolvedOperand(
                    operand_id=f"aggregate-{index}",
                    coordinate=coordinate,
                )
                for index, coordinate in enumerate(coordinates, start=1)
            ),
        )

    @staticmethod
    def _phrase_in_query(phrase: str, query: str) -> bool:
        return bool(
            phrase
            and re.search(
                rf"(?:^| ){re.escape(phrase)}(?: |$)",
                query,
            )
        )

    @staticmethod
    def _discovery_operand(
        operand: FinancialOperandSpec,
    ) -> FinancialOperandSpec:
        return replace(
            operand,
            row_dimensions=tuple(
                constraint
                for constraint in operand.row_dimensions
                if constraint.dimension in {"query_row", "value_status"}
            ),
            column_dimensions=tuple(
                constraint
                for constraint in operand.column_dimensions
                if constraint.dimension in {"position", "value_status"}
            ),
            measure="",
        )

    @staticmethod
    def _satisfies_hard_coordinate_constraints(
        operand: FinancialOperandSpec,
        cell,
    ) -> bool:
        if operand.periods and cell.period not in operand.periods:
            return False
        if (
            operand.position
            and cell.position
            and cell.position != operand.position
        ):
            return False
        return True

    @staticmethod
    def _resolve_table_summary(
        operand: FinancialOperandSpec,
        coordinates: tuple[ResolvedCoordinate, ...],
    ) -> CoordinateResolution:
        by_table: dict[str, list[ResolvedCoordinate]] = {}
        for coordinate in coordinates:
            by_table.setdefault(
                coordinate.identity.table_id,
                [],
            ).append(coordinate)
        ranked_tables = sorted(
            by_table.values(),
            key=lambda group: (
                -max(item.score for item in group),
                group[0].identity.table_id,
            ),
        )
        if not ranked_tables:
            return CoordinateResolution(
                status=ResolutionStatus.INSUFFICIENT,
                missing_dimensions=(operand.operand_id,),
                reason="no_eligible_cells",
            )
        if (
            len(ranked_tables) > 1
            and abs(
                max(item.score for item in ranked_tables[0])
                - max(item.score for item in ranked_tables[1])
            )
            < 1e-9
        ):
            alternatives = tuple(
                item
                for group in ranked_tables[:2]
                for item in group
            )
            return CoordinateResolution(
                status=ResolutionStatus.AMBIGUOUS,
                conflicting_dimensions=("table_id",),
                alternatives=alternatives,
                reason="multiple_material_tables",
            )
        group = ranked_tables[0]
        query = fold_financial_text(
            " ".join(
                constraint.value
                for constraint in (
                    *operand.row_dimensions,
                    *operand.column_dimensions,
                )
                if constraint.dimension == "query_row"
            )
        )
        named = tuple(
            coordinate
            for coordinate in group
            if (
                (
                    folded_path := fold_financial_text(
                        " ".join(coordinate.cell.row_path)
                    )
                )
                and len(financial_terms(folded_path)) >= 1
                and FinancialCoordinateResolver._phrase_in_query(
                    folded_path,
                    query,
                )
            )
        )
        selected = named or tuple(
            sorted(
                group,
                key=lambda item: (-item.score, item.identity.row_path),
            )[:8]
        )
        best_by_row = {}
        for coordinate in selected:
            row_key = coordinate.identity.row_path
            current = best_by_row.get(row_key)
            if current is None or coordinate.score > current.score:
                best_by_row[row_key] = coordinate
        selected = tuple(
            sorted(
                best_by_row.values(),
                key=lambda item: (
                    item.identity.row_path,
                    -item.score,
                ),
            )
        )
        return CoordinateResolution(
            status=ResolutionStatus.RESOLVED,
            resolved=tuple(
                ResolvedOperand(
                    operand_id=f"{operand.operand_id}-{index}",
                    coordinate=coordinate,
                )
                for index, coordinate in enumerate(selected, start=1)
            ),
        )

    @staticmethod
    def _eligible_tables(
        operand: FinancialOperandSpec,
        tables: tuple[TypedFinancialTable, ...],
    ) -> tuple[TypedFinancialTable, ...]:
        if not operand.table_title_terms:
            return tables
        terms = tuple(
            folded
            for term in operand.table_title_terms
            if (folded := _fold(term))
        )
        if not terms:
            return tables
        matched = tuple(
            table
            for table in tables
            if any(
                term in _fold(f"{table.note_title} {table.table_title}")
                for term in terms
            )
        )
        return matched or tables

    @staticmethod
    def _semantic_coordinate_score(
        operand: FinancialOperandSpec,
        table,
        cell,
    ) -> float:
        query_values = tuple(
            constraint.value
            for constraint in (
                *operand.row_dimensions,
                *operand.column_dimensions,
            )
            if constraint.dimension == "query_row"
        )
        if not query_values:
            return 0.0
        folded_query = fold_financial_text(" ".join(query_values))
        query_terms = set(financial_terms(folded_query))
        if not query_terms:
            return 0.0

        def component_score(value: str, weight: float) -> float:
            folded = fold_financial_text(value)
            terms = set(financial_terms(folded))
            if not terms:
                return 0.0
            overlap = terms & query_terms
            coverage = len(overlap) / len(terms)
            exact = (
                10.0 + min(len(terms), 8)
                if folded and folded in folded_query
                else 0.0
            )
            return weight * (
                exact + coverage * 6.0 + len(overlap) * 0.25
            )

        full_row_path = fold_financial_text(" ".join(cell.row_path))
        full_row_bonus = (
            20.0
            if FinancialCoordinateResolver._phrase_in_query(
                full_row_path,
                folded_query,
            )
            else 0.0
        )
        return full_row_bonus + sum(
            (
                component_score(table.note_title, 0.6),
                component_score(table.table_title, 1.0),
                *(
                    component_score(value, 1.2)
                    for value in cell.row_path
                ),
                *(
                    component_score(value, 1.0)
                    for value in cell.column_path
                ),
            )
        ) - max(0, len(cell.row_path) - 1) * 0.05

    @staticmethod
    def _document_recency_score(
        table: TypedFinancialTable,
        tables: tuple[TypedFinancialTable, ...],
    ) -> float:
        latest = max(
            (
                candidate.report_period
                for candidate in tables
                if candidate.report_period
            ),
            default="",
        )
        return 20.0 if latest and table.report_period == latest else 0.0

    @staticmethod
    def _conflicting_dimensions(
        coordinates: tuple[ResolvedCoordinate, ...],
    ) -> tuple[str, ...]:
        fields = (
            "document_version_id",
            "table_id",
            "row_path",
            "column_path",
            "period",
            "position",
            "measure",
            "unit",
            "value_status",
        )
        return tuple(
            field
            for field in fields
            if len(
                {
                    getattr(coordinate.identity, field)
                    for coordinate in coordinates
                }
            )
            > 1
        )
