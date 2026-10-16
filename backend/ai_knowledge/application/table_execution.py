from __future__ import annotations

import hashlib
from dataclasses import dataclass
from decimal import Decimal, DivisionByZero, InvalidOperation
from enum import StrEnum

from ai_knowledge.application.table_candidates import (
    CellCandidate,
    HierarchicalCandidateResult,
    path_matches_constraint,
)
from ai_knowledge.application.execution_requests import ResolvedExecutionRequest
from ai_knowledge.application.financial_coordinates import (
    CoordinateResolution,
    ResolvedOperand,
    ResolutionStatus,
)
from ai_knowledge.application.typed_query import (
    FinancialOperation,
    FinancialQueryPlanV2,
)
from ai_knowledge.application.typed_tables import (
    TypedFinancialCell,
    TypedValueStatus,
)


FINANCIAL_TABLE_EXECUTOR_VERSION = "financial-table-executor/v2"


class ExecutionStatus(StrEnum):
    READY = "ready"
    CLARIFICATION_REQUIRED = "clarification_required"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    REVIEW_REQUIRED = "review_required"
    UNSUPPORTED_OPERATION = "unsupported_operation"
    EXECUTION_FAILED = "execution_failed"


@dataclass(frozen=True)
class ExecutionStep:
    operator: str
    input_ids: tuple[str, ...]
    output_ids: tuple[str, ...]
    detail: str

    def as_dict(self) -> dict:
        return {
            "operator": self.operator,
            "input_ids": list(self.input_ids),
            "output_ids": list(self.output_ids),
            "detail": self.detail,
        }


@dataclass(frozen=True)
class ExecutionValue:
    value_id: str
    normalized_value: str
    unit: str
    period: str
    scope: str
    measure: str
    source_cell_ids: tuple[str, ...]
    derived: bool = False

    def as_dict(self) -> dict:
        return {
            "value_id": self.value_id,
            "normalized_value": self.normalized_value,
            "unit": self.unit,
            "period": self.period,
            "scope": self.scope,
            "measure": self.measure,
            "source_cell_ids": list(self.source_cell_ids),
            "derived": self.derived,
        }


@dataclass(frozen=True)
class FinancialExecutionTrace:
    trace_id: str
    operation: FinancialOperation
    input_table_ids: tuple[str, ...]
    input_cell_ids: tuple[str, ...]
    steps: tuple[ExecutionStep, ...]
    output_value_ids: tuple[str, ...]
    status: ExecutionStatus
    failure_reason: str
    executor_version: str = FINANCIAL_TABLE_EXECUTOR_VERSION

    def as_dict(self) -> dict:
        return {
            "trace_id": self.trace_id,
            "operation": self.operation.value,
            "input_table_ids": list(self.input_table_ids),
            "input_cell_ids": list(self.input_cell_ids),
            "steps": [step.as_dict() for step in self.steps],
            "output_value_ids": list(self.output_value_ids),
            "status": self.status.value,
            "failure_reason": self.failure_reason,
            "executor_version": self.executor_version,
        }


@dataclass(frozen=True)
class ExecutionResult:
    status: ExecutionStatus
    cells: tuple[TypedFinancialCell, ...]
    values: tuple[ExecutionValue, ...]
    reason: str
    trace: FinancialExecutionTrace
    evidence: tuple[ExecutionCellEvidence, ...] = ()


@dataclass(frozen=True)
class ExecutionCellEvidence:
    cell_id: str
    table_id: str
    document_version_id: str
    source_locator: str
    parser_version: str
    source_line: int
    row_path: tuple[str, ...]
    column_path: tuple[str, ...]
    table_title: str = ""
    period: str = ""
    position: str = ""
    source_report_type: str = ""
    runtime_period_basis_evidence: tuple[dict, ...] = ()


def _stable_id(*parts: object) -> str:
    payload = "\x1f".join(str(part) for part in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _scope(candidate: CellCandidate) -> str:
    if candidate.table.consolidated is True:
        return "consolidated"
    if candidate.table.consolidated is False:
        return "separate"
    return ""


def _value(
    candidate: CellCandidate,
    *,
    fallback_measure: str = "",
) -> ExecutionValue:
    cell = candidate.cell
    return ExecutionValue(
        value_id=_stable_id(
            "execution-value",
            cell.cell_id,
            cell.scaled_value,
            cell.unit,
            cell.period,
        ),
        normalized_value=cell.scaled_value or cell.normalized_value,
        unit=cell.currency or cell.unit,
        period=cell.period,
        scope=_scope(candidate),
        measure=(
            fallback_measure
            if fallback_measure and cell.measure in {"", "value"}
            else cell.measure
        ),
        source_cell_ids=(cell.cell_id,),
    )


class FinancialTableExecutor:
    version = FINANCIAL_TABLE_EXECUTOR_VERSION
    supported_lookup_operations = frozenset(
        {
            FinancialOperation.POINT_LOOKUP,
            FinancialOperation.ROW_LOOKUP,
            FinancialOperation.COLUMN_LOOKUP,
            FinancialOperation.MATRIX_LOOKUP,
            FinancialOperation.SOURCE_TRACE,
        }
    )
    supported_reasoning_operations = frozenset(
        {
            FinancialOperation.COMPARISON,
            FinancialOperation.AGGREGATION,
            FinancialOperation.TABLE_SUMMARY,
            FinancialOperation.MULTI_TABLE_COMPOSITION,
        }
    )

    def execute_resolved(
        self,
        plan: FinancialQueryPlanV2,
        resolution: CoordinateResolution,
    ) -> ExecutionResult:
        if resolution.status != ResolutionStatus.RESOLVED:
            status = {
                ResolutionStatus.AMBIGUOUS: (
                    ExecutionStatus.CLARIFICATION_REQUIRED
                ),
                ResolutionStatus.INSUFFICIENT: (
                    ExecutionStatus.INSUFFICIENT_EVIDENCE
                ),
                ResolutionStatus.REVIEW_REQUIRED: (
                    ExecutionStatus.REVIEW_REQUIRED
                ),
            }[resolution.status]
            return self._resolved_result(
                plan,
                status=status,
                operands=resolution.resolved,
                values=(),
                reason=resolution.reason or resolution.status.value,
                steps=(),
            )
        request = ResolvedExecutionRequest.from_resolution(
            operation=plan.operation,
            aggregation=plan.aggregation,
            resolution=resolution,
        )
        if request.operation == FinancialOperation.MULTI_TABLE_COMPOSITION:
            direct = tuple(self._resolved_value(operand) for operand in request.operands)
            return self._resolved_result(
                plan, status=ExecutionStatus.READY, operands=request.operands,
                values=direct, reason="",
                steps=(ExecutionStep(
                    operator="select_resolved_operands",
                    input_ids=tuple(operand.coordinate.cell.cell_id for operand in request.operands),
                    output_ids=tuple(value.value_id for value in direct),
                    detail="Selected one verified coordinate for every canonical metric operand.",
                ),),
            )
        if request.operation in self.supported_lookup_operations:
            if len(request.operands) != 1:
                return self._resolved_result(
                    plan,
                    status=ExecutionStatus.EXECUTION_FAILED,
                    operands=request.operands,
                    values=(),
                    reason="lookup_requires_one_operand",
                    steps=(),
                )
            direct = tuple(
                self._resolved_value(operand)
                for operand in request.operands
            )
            return self._resolved_result(
                plan,
                status=ExecutionStatus.READY,
                operands=request.operands,
                values=direct,
                reason="",
                steps=(
                    ExecutionStep(
                        operator="select_resolved_operands",
                        input_ids=tuple(
                            operand.coordinate.cell.cell_id
                            for operand in request.operands
                        ),
                        output_ids=tuple(
                            value.value_id for value in direct
                        ),
                        detail="Selected one verified coordinate per operand.",
                    ),
                ),
            )
        if request.operation == FinancialOperation.TABLE_SUMMARY:
            table_ids = {
                operand.coordinate.table.table_id
                for operand in request.operands
            }
            if len(table_ids) != 1 or len(request.operands) > 8:
                return self._resolved_result(
                    plan,
                    status=ExecutionStatus.REVIEW_REQUIRED,
                    operands=request.operands,
                    values=(),
                    reason="summary_requires_one_bounded_table",
                    steps=(),
                )
            direct = tuple(
                self._resolved_value(operand)
                for operand in request.operands
            )
            return self._resolved_result(
                plan,
                status=ExecutionStatus.READY,
                operands=request.operands,
                values=direct,
                reason="",
                steps=(
                    ExecutionStep(
                        operator="summarize_resolved_table",
                        input_ids=tuple(
                            operand.coordinate.cell.cell_id
                            for operand in request.operands
                        ),
                        output_ids=tuple(
                            value.value_id for value in direct
                        ),
                        detail=(
                            "Published a bounded set of verified cells "
                            "from one resolved table."
                        ),
                    ),
                ),
            )
        if request.operation == FinancialOperation.COMPARISON:
            return self._execute_resolved_comparison(plan, request)
        if request.operation == FinancialOperation.AGGREGATION:
            return self._execute_resolved_aggregation(plan, request)
        return self._resolved_result(
            plan,
            status=ExecutionStatus.UNSUPPORTED_OPERATION,
            operands=request.operands,
            values=(),
            reason="resolved_operation_not_supported",
            steps=(),
        )

    def _execute_resolved_comparison(
        self,
        plan: FinancialQueryPlanV2,
        request: ResolvedExecutionRequest,
    ) -> ExecutionResult:
        if len(request.operands) < 2:
            return self._resolved_result(
                plan,
                status=ExecutionStatus.INSUFFICIENT_EVIDENCE,
                operands=request.operands,
                values=(),
                reason="comparison_missing_operand",
                steps=(),
            )
        direct = tuple(
            self._resolved_value(operand)
            for operand in request.operands
        )
        if not self._compatible_values(direct):
            return self._resolved_result(
                plan,
                status=ExecutionStatus.REVIEW_REQUIRED,
                operands=request.operands,
                values=direct,
                reason="comparison_incompatible_operands",
                steps=(),
            )
        try:
            difference = Decimal(direct[-1].normalized_value) - Decimal(
                direct[0].normalized_value
            )
        except (InvalidOperation, ValueError):
            return self._resolved_result(
                plan,
                status=ExecutionStatus.EXECUTION_FAILED,
                operands=request.operands,
                values=direct,
                reason="comparison_non_numeric_operand",
                steps=(),
            )
        derived = ExecutionValue(
            value_id=_stable_id(
                "comparison",
                *(value.value_id for value in direct),
            ),
            normalized_value=str(difference),
            unit=direct[-1].unit,
            period=direct[-1].period,
            scope=direct[-1].scope,
            measure=direct[-1].measure,
            source_cell_ids=tuple(
                operand.coordinate.cell.cell_id
                for operand in request.operands
            ),
            derived=True,
        )
        return self._resolved_result(
            plan,
            status=ExecutionStatus.READY,
            operands=request.operands,
            values=(*direct, derived),
            reason="",
            steps=(
                ExecutionStep(
                    operator="subtract",
                    input_ids=derived.source_cell_ids,
                    output_ids=(derived.value_id,),
                    detail="Compared the final operand with the first operand.",
                ),
            ),
        )

    def _execute_resolved_aggregation(
        self,
        plan: FinancialQueryPlanV2,
        request: ResolvedExecutionRequest,
    ) -> ExecutionResult:
        operator = request.aggregation or "sum"
        if len(request.operands) < 2:
            return self._resolved_result(
                plan,
                status=ExecutionStatus.INSUFFICIENT_EVIDENCE,
                operands=request.operands,
                values=(),
                reason=f"{operator}_missing_operand",
                steps=(),
            )
        direct = tuple(
            self._resolved_value(operand)
            for operand in request.operands
        )
        if not self._compatible_for_operator(operator, direct):
            return self._resolved_result(
                plan,
                status=ExecutionStatus.REVIEW_REQUIRED,
                operands=request.operands,
                values=direct,
                reason=f"{operator}_incompatible_operands",
                steps=(),
            )
        divisor = (
            direct[1]
            if operator == "ratio" and len(direct) == 2
            else direct[0]
            if operator == "growth_rate" and len(direct) == 2
            else None
        )
        if divisor is not None:
            try:
                zero_divisor = Decimal(divisor.normalized_value) == 0
            except InvalidOperation:
                zero_divisor = False
            if zero_divisor:
                return self._resolved_result(
                    plan,
                    status=ExecutionStatus.INSUFFICIENT_EVIDENCE,
                    operands=request.operands,
                    values=direct,
                    reason="division_by_zero",
                    steps=(),
                )
        try:
            result_number = self._calculate(
                operator,
                tuple(
                    Decimal(value.normalized_value)
                    for value in direct
                ),
            )
        except (
            DivisionByZero,
            InvalidOperation,
            ValueError,
            ZeroDivisionError,
        ):
            return self._resolved_result(
                plan,
                status=ExecutionStatus.REVIEW_REQUIRED,
                operands=request.operands,
                values=direct,
                reason=f"{operator}_non_numeric_operand",
                steps=(),
            )
        output_unit = (
            "percentage"
            if operator == "growth_rate"
            else "ratio"
            if operator == "ratio"
            else direct[0].unit
        )
        derived = ExecutionValue(
            value_id=_stable_id(
                operator,
                *(value.value_id for value in direct),
            ),
            normalized_value=str(result_number),
            unit=output_unit,
            period=direct[-1].period,
            scope=direct[0].scope,
            measure=operator,
            source_cell_ids=tuple(
                operand.coordinate.cell.cell_id
                for operand in request.operands
            ),
            derived=True,
        )
        return self._resolved_result(
            plan,
            status=ExecutionStatus.READY,
            operands=request.operands,
            values=(*direct, derived),
            reason="",
            steps=(
                ExecutionStep(
                    operator=operator,
                    input_ids=derived.source_cell_ids,
                    output_ids=(derived.value_id,),
                    detail=(
                        "Executed a Decimal-safe operation over the complete "
                        "resolved operand set."
                    ),
                ),
            ),
        )

    @staticmethod
    def _compatible_for_operator(
        operator: str,
        values: tuple[ExecutionValue, ...],
    ) -> bool:
        if len({value.scope for value in values}) > 1:
            return False
        if operator == "ratio":
            return True
        if len({value.unit for value in values}) > 1:
            return False
        if operator == "growth_rate":
            return len({value.measure for value in values}) <= 1
        return True

    @staticmethod
    def _compatible_values(values: tuple[ExecutionValue, ...]) -> bool:
        return all(
            len({getattr(value, field) for value in values}) <= 1
            for field in ("unit", "scope", "measure")
        )

    @staticmethod
    def _resolved_value(operand: ResolvedOperand) -> ExecutionValue:
        coordinate = operand.coordinate
        cell = coordinate.cell
        table = coordinate.table
        scope = (
            "consolidated"
            if table.consolidated is True
            else "separate"
            if table.consolidated is False
            else ""
        )
        return ExecutionValue(
            value_id=_stable_id(
                "execution-value",
                cell.cell_id,
                cell.scaled_value,
                cell.unit,
                cell.period,
            ),
            normalized_value=cell.scaled_value or cell.normalized_value,
            unit=cell.currency or cell.unit,
            period=cell.period,
            scope=scope,
            measure=cell.measure,
            source_cell_ids=(cell.cell_id,),
        )

    def _resolved_result(
        self,
        plan: FinancialQueryPlanV2,
        *,
        status: ExecutionStatus,
        operands: tuple[ResolvedOperand, ...],
        values: tuple[ExecutionValue, ...],
        reason: str,
        steps: tuple[ExecutionStep, ...],
    ) -> ExecutionResult:
        cells = tuple(
            operand.coordinate.cell for operand in operands
        )
        trace = FinancialExecutionTrace(
            trace_id=_stable_id(
                "execution-trace",
                plan.operation.value,
                *(cell.cell_id for cell in cells),
                status.value,
                reason,
            ),
            operation=plan.operation,
            input_table_ids=tuple(
                dict.fromkeys(
                    operand.coordinate.table.table_id
                    for operand in operands
                )
            ),
            input_cell_ids=tuple(cell.cell_id for cell in cells),
            steps=steps,
            output_value_ids=tuple(
                value.value_id for value in values
            ),
            status=status,
            failure_reason=reason,
        )
        return ExecutionResult(
            status=status,
            cells=cells,
            values=values,
            reason=reason,
            trace=trace,
            evidence=tuple(
                ExecutionCellEvidence(
                    cell_id=operand.coordinate.cell.cell_id,
                    table_id=operand.coordinate.table.table_id,
                    document_version_id=(
                        operand.coordinate.table.document_version_id
                    ),
                    source_locator=operand.coordinate.table.source_locator,
                    parser_version=operand.coordinate.table.parser_version,
                    source_line=operand.coordinate.cell.source_line,
                    row_path=operand.coordinate.cell.row_path,
                    column_path=operand.coordinate.cell.column_path,
                    table_title=operand.coordinate.table.table_title,
                    period=operand.coordinate.cell.period,
                    position=operand.coordinate.cell.position,
                    source_report_type=operand.coordinate.table.report_type,
                    runtime_period_basis_evidence=(
                        operand.coordinate.table.runtime_period_basis_evidence
                    ),
                )
                for operand in operands
            ),
        )

    def execute(
        self,
        plan: FinancialQueryPlanV2,
        candidates: HierarchicalCandidateResult,
    ) -> ExecutionResult:
        if plan.clarification_required:
            return self._result(
                plan,
                candidates,
                ExecutionStatus.CLARIFICATION_REQUIRED,
                (),
                (),
                "query_plan_requires_clarification",
            )
        if (
            plan.operation not in self.supported_lookup_operations
            and plan.operation not in self.supported_reasoning_operations
        ):
            return self._result(
                plan,
                candidates,
                ExecutionStatus.UNSUPPORTED_OPERATION,
                (),
                (),
                "unsupported_operation",
            )
        eligible = tuple(candidates.cell_candidates)
        if not eligible:
            return self._result(
                plan,
                candidates,
                ExecutionStatus.INSUFFICIENT_EVIDENCE,
                (),
                (),
                "no_eligible_cells",
            )
        if plan.operation in self.supported_reasoning_operations:
            return self._execute_reasoning(plan, candidates, eligible)

        if plan.operation == FinancialOperation.ROW_LOOKUP:
            semantic_constraints = tuple(
                constraint
                for constraint in plan.row_dimensions
                if constraint.dimension != "query_row"
            )
            if len(semantic_constraints) > 1:
                selected_by_cell = {}
                for constraint in semantic_constraints:
                    matching = tuple(
                        candidate
                        for candidate in eligible
                        if (
                            path_matches_constraint(
                                candidate.cell.row_path,
                                constraint,
                            )
                            or path_matches_constraint(
                                candidate.cell.column_path,
                                constraint,
                            )
                        )
                    )
                    if not matching:
                        return self._result(
                            plan,
                            candidates,
                            ExecutionStatus.CLARIFICATION_REQUIRED,
                            (),
                            (),
                            "requested_row_dimension_missing",
                        )
                    selected_by_cell.setdefault(
                        matching[0].cell.cell_id,
                        matching[0],
                    )
                selected_candidates = tuple(selected_by_cell.values())
            else:
                best_row_score = max(
                    candidate.row_match.score for candidate in eligible
                )
                best_path = next(
                    candidate.row_match.path
                    for candidate in eligible
                    if candidate.row_match.score == best_row_score
                )
                selected_candidates = tuple(
                    candidate
                    for candidate in eligible
                    if candidate.row_match.path == best_path
                )
        elif plan.operation == FinancialOperation.COLUMN_LOOKUP:
            best_column_score = max(
                candidate.column_match.score for candidate in eligible
            )
            best_path = next(
                candidate.column_match.path
                for candidate in eligible
                if candidate.column_match.score == best_column_score
            )
            selected_candidates = tuple(
                candidate
                for candidate in eligible
                if candidate.column_match.path == best_path
            )
        elif plan.operation == FinancialOperation.SOURCE_TRACE:
            selected_candidates = (eligible[0],)
        else:
            top_score = eligible[0].score
            tied = tuple(
                candidate
                for candidate in eligible
                if abs(candidate.score - top_score) < 1e-9
            )
            coordinate_groups = {}
            for candidate in tied:
                key = (
                    candidate.table.table_id,
                    candidate.cell.row_path,
                    candidate.cell.scaled_value,
                    candidate.cell.unit,
                    candidate.cell.period,
                    candidate.cell.position,
                    candidate.cell.measure,
                    candidate.cell.status,
                )
                coordinate_groups.setdefault(key, []).append(candidate)
            normalized_ties = []
            for group in coordinate_groups.values():
                if len(group) > 1 and any(
                    not candidate.cell.column_path
                    for candidate in group
                ):
                    normalized_ties.append(
                        max(
                            group,
                            key=lambda candidate: (
                                bool(candidate.cell.column_path),
                                len(candidate.cell.column_path),
                                len(candidate.cell.row_path),
                            ),
                        )
                    )
                else:
                    normalized_ties.extend(group)
            tied = tuple(normalized_ties)
            material_signatures = {
                (
                    candidate.cell.scaled_value,
                    candidate.cell.unit,
                    candidate.cell.period,
                    candidate.cell.measure,
                    candidate.cell.row_path,
                    candidate.cell.column_path,
                    candidate.cell.status,
                )
                for candidate in tied
            }
            if len(material_signatures) > 1:
                return self._result(
                    plan,
                    candidates,
                    ExecutionStatus.CLARIFICATION_REQUIRED,
                    (),
                    (),
                    "materially_different_top_candidates",
                )
            selected_candidates = (tied[0],)

        selected_candidates = tuple(
            sorted(
                selected_candidates,
                key=lambda candidate: (
                    candidate.cell.row_index,
                    candidate.cell.column_index,
                    candidate.cell.cell_id,
                ),
            )
        )
        selected_cells = tuple(
            candidate.cell for candidate in selected_candidates
        )
        selected_values = tuple(
            _value(candidate, fallback_measure=plan.measure)
            for candidate in selected_candidates
        )
        if any(
            cell.status == TypedValueStatus.DASH_AMBIGUOUS
            for cell in selected_cells
        ):
            return self._result(
                plan,
                candidates,
                ExecutionStatus.REVIEW_REQUIRED,
                selected_cells,
                (),
                "dash_is_ambiguous_zero_or_missing",
            )
        return self._result(
            plan,
            candidates,
            ExecutionStatus.READY,
            selected_cells,
            selected_values,
            "",
        )

    def _execute_reasoning(
        self,
        plan: FinancialQueryPlanV2,
        candidates: HierarchicalCandidateResult,
        eligible: tuple[CellCandidate, ...],
    ) -> ExecutionResult:
        if plan.operation == FinancialOperation.MULTI_TABLE_COMPOSITION:
            table_count = len(
                {
                    candidate.table.table_id
                    for candidate in eligible
                }
            )
            if table_count > 5:
                return self._result(
                    plan,
                    candidates,
                    ExecutionStatus.REVIEW_REQUIRED,
                    (),
                    (),
                    "composition_table_budget_exceeded",
                )
        reasoning_pool = eligible
        if plan.operation == FinancialOperation.AGGREGATION:
            semantic_dimensions = {
                constraint.dimension
                for constraint in plan.row_dimensions
                if constraint.dimension != "query_row"
            }
            if semantic_dimensions:
                reasoning_pool = tuple(
                    candidate
                    for candidate in eligible
                    if semantic_dimensions
                    & set(candidate.row_match.matched_dimensions)
                )
            else:
                top_score = eligible[0].score
                reasoning_pool = tuple(
                    candidate
                    for candidate in eligible
                    if abs(candidate.score - top_score) < 1e-9
                )
        elif plan.operation == FinancialOperation.COMPARISON:
            top_score = eligible[0].score
            reasoning_pool = tuple(
                candidate
                for candidate in eligible
                if abs(candidate.score - top_score) < 1e-9
            )
        elif plan.operation in {
            FinancialOperation.TABLE_SUMMARY,
            FinancialOperation.MULTI_TABLE_COMPOSITION,
        }:
            semantic_dimensions = {
                constraint.dimension
                for constraint in plan.row_dimensions
                if constraint.dimension != "query_row"
            }
            semantic_matches = tuple(
                candidate
                for candidate in eligible
                if semantic_dimensions
                & (
                    set(candidate.row_match.matched_dimensions)
                    | set(candidate.column_match.matched_dimensions)
                )
            )
            lexical_matches = tuple(
                candidate
                for candidate in eligible
                if candidate.row_match.score > 0
                or candidate.column_match.score > 0
            )
            if semantic_matches:
                reasoning_pool = semantic_matches
            elif lexical_matches:
                reasoning_pool = lexical_matches
        if plan.operation == FinancialOperation.TABLE_SUMMARY:
            by_table: dict[str, list[CellCandidate]] = {}
            for candidate in reasoning_pool:
                by_table.setdefault(
                    candidate.table.table_id,
                    [],
                ).append(candidate)
            best_table_score = max(
                candidate.table_score for candidate in reasoning_pool
            )
            top_tables = {
                table_id: table_candidates
                for table_id, table_candidates in by_table.items()
                if table_candidates[0].table_score == best_table_score
            }
            richest_row_count = max(
                len(
                    {
                        candidate.cell.row_path
                        for candidate in table_candidates
                    }
                )
                for table_candidates in top_tables.values()
            )
            top_tables = {
                table_id: table_candidates
                for table_id, table_candidates in top_tables.items()
                if len(
                    {
                        candidate.cell.row_path
                        for candidate in table_candidates
                    }
                )
                == richest_row_count
            }
            material_signatures = {
                tuple(
                    sorted(
                        (
                            candidate.cell.row_path,
                            candidate.cell.column_path,
                            candidate.cell.scaled_value,
                            candidate.cell.period,
                            candidate.cell.position,
                            candidate.cell.measure,
                            candidate.cell.status,
                        )
                        for candidate in table_candidates
                    )
                )
                for table_candidates in top_tables.values()
            }
            if len(material_signatures) > 1:
                return self._result(
                    plan,
                    candidates,
                    ExecutionStatus.CLARIFICATION_REQUIRED,
                    (),
                    (),
                    "materially_different_summary_tables",
                )
            selected_table_id = min(top_tables)
            reasoning_pool = tuple(top_tables[selected_table_id])
        selected = tuple(
            sorted(
                reasoning_pool[:50],
                key=lambda candidate: (
                    candidate.cell.row_index,
                    candidate.cell.column_index,
                    candidate.cell.cell_id,
                ),
            )
        )
        if plan.operation in {
            FinancialOperation.TABLE_SUMMARY,
            FinancialOperation.MULTI_TABLE_COMPOSITION,
        }:
            selected = tuple(
                candidate
                for candidate in selected
                if candidate.cell.status
                in {
                    TypedValueStatus.NUMERIC,
                    TypedValueStatus.ZERO_EXPLICIT,
                    TypedValueStatus.SUBTOTAL,
                    TypedValueStatus.DERIVED,
                }
            )
            if not selected:
                return self._result(
                    plan,
                    candidates,
                    ExecutionStatus.REVIEW_REQUIRED,
                    (),
                    (),
                    "summary_has_no_publishable_numeric_cells",
                )
        cells = tuple(candidate.cell for candidate in selected)
        if any(
            cell.status == TypedValueStatus.DASH_AMBIGUOUS
            for cell in cells
        ):
            return self._result(
                plan,
                candidates,
                ExecutionStatus.REVIEW_REQUIRED,
                cells,
                (),
                "dash_is_ambiguous_zero_or_missing",
            )
        values = tuple(
            _value(candidate, fallback_measure=plan.measure)
            for candidate in selected
        )
        if plan.operation in {
            FinancialOperation.TABLE_SUMMARY,
            FinancialOperation.MULTI_TABLE_COMPOSITION,
        }:
            return self._result(
                plan,
                candidates,
                ExecutionStatus.READY,
                cells,
                values,
                "",
            )
        compatibility = {
            (value.unit, value.scope, value.measure)
            for value in values
        }
        if len(compatibility) != 1:
            return self._result(
                plan,
                candidates,
                ExecutionStatus.REVIEW_REQUIRED,
                cells,
                (),
                "incompatible_units_scope_or_measure",
            )
        try:
            if plan.operation == FinancialOperation.COMPARISON:
                by_position = {
                    candidate.cell.position: _value(
                        candidate,
                        fallback_measure=plan.measure,
                    )
                    for candidate in selected
                    if candidate.cell.position
                }
                if not {"opening", "closing"} <= set(by_position):
                    return self._result(
                        plan,
                        candidates,
                        ExecutionStatus.INSUFFICIENT_EVIDENCE,
                        cells,
                        (),
                        "comparison_requires_opening_and_closing",
                    )
                opening = by_position["opening"]
                closing = by_position["closing"]
                derived = self._derived(
                    "difference",
                    Decimal(closing.normalized_value)
                    - Decimal(opening.normalized_value),
                    (opening, closing),
                    closing.unit,
                    closing.period,
                    closing.scope,
                    closing.measure,
                )
                step = ExecutionStep(
                    operator="difference",
                    input_ids=(opening.value_id, closing.value_id),
                    output_ids=(derived.value_id,),
                    detail="closing_minus_opening",
                )
                return self._result(
                    plan,
                    candidates,
                    ExecutionStatus.READY,
                    cells,
                    values + (derived,),
                    "",
                    operation_steps=(step,),
                )

            operator = plan.aggregation or "sum"
            numbers = tuple(
                Decimal(value.normalized_value) for value in values
            )
            result_number = self._calculate(operator, numbers)
            first = values[0]
            unit = "%" if operator in {
                "ratio",
                "growth_rate",
                "percentage_point_change",
            } else first.unit
            derived = self._derived(
                operator,
                result_number,
                values,
                unit,
                first.period,
                first.scope,
                first.measure,
            )
            step = ExecutionStep(
                operator=operator,
                input_ids=tuple(value.value_id for value in values),
                output_ids=(derived.value_id,),
                detail="decimal_safe_operator",
            )
            return self._result(
                plan,
                candidates,
                ExecutionStatus.READY,
                cells,
                values + (derived,),
                "",
                operation_steps=(step,),
            )
        except (InvalidOperation, DivisionByZero, ZeroDivisionError):
            return self._result(
                plan,
                candidates,
                ExecutionStatus.REVIEW_REQUIRED,
                cells,
                (),
                "invalid_deterministic_arithmetic",
            )

    @staticmethod
    def _calculate(
        operator: str,
        numbers: tuple[Decimal, ...],
    ) -> Decimal:
        if operator == "sum":
            return sum(numbers, Decimal(0))
        if operator == "maximum":
            if not numbers:
                raise InvalidOperation
            return max(numbers)
        if operator == "minimum":
            if not numbers:
                raise InvalidOperation
            return min(numbers)
        if operator == "reconciliation":
            if len(numbers) < 2:
                raise InvalidOperation
            return numbers[0] - sum(numbers[1:], Decimal(0))
        if len(numbers) != 2:
            raise InvalidOperation
        first, second = numbers
        if operator == "difference":
            return second - first
        if operator == "ratio":
            return first / second
        if operator == "growth_rate":
            return ((second - first) / abs(first)) * Decimal("100")
        if operator == "percentage_point_change":
            return second - first
        raise InvalidOperation

    @staticmethod
    def _derived(
        operator: str,
        result: Decimal,
        inputs: tuple[ExecutionValue, ...],
        unit: str,
        period: str,
        scope: str,
        measure: str,
    ) -> ExecutionValue:
        normalized = format(result, "f")
        source_cell_ids = tuple(
            dict.fromkeys(
                cell_id
                for value in inputs
                for cell_id in value.source_cell_ids
            )
        )
        return ExecutionValue(
            value_id=_stable_id(
                "derived",
                operator,
                normalized,
                unit,
                *source_cell_ids,
            ),
            normalized_value=normalized,
            unit=unit,
            period=period,
            scope=scope,
            measure=measure,
            source_cell_ids=source_cell_ids,
            derived=True,
        )

    def _result(
        self,
        plan: FinancialQueryPlanV2,
        candidates: HierarchicalCandidateResult,
        status: ExecutionStatus,
        cells: tuple[TypedFinancialCell, ...],
        values: tuple[ExecutionValue, ...],
        reason: str,
        *,
        operation_steps: tuple[ExecutionStep, ...] = (),
    ) -> ExecutionResult:
        input_table_ids = tuple(
            dict.fromkeys(
                candidate.table.table_id
                for candidate in candidates.cell_candidates
            )
        )
        input_cell_ids = tuple(
            candidate.cell.cell_id
            for candidate in candidates.cell_candidates
        )
        output_ids = tuple(value.value_id for value in values)
        steps = ()
        if cells:
            steps = (
                ExecutionStep(
                    operator="select_cells",
                    input_ids=tuple(cell.cell_id for cell in cells),
                    output_ids=output_ids,
                    detail=plan.operation.value,
                ),
            )
        steps += operation_steps
        trace_id = _stable_id(
            self.version,
            plan.operation.value,
            status.value,
            *input_cell_ids,
            *output_ids,
            reason,
        )
        trace = FinancialExecutionTrace(
            trace_id=trace_id,
            operation=plan.operation,
            input_table_ids=input_table_ids,
            input_cell_ids=input_cell_ids,
            steps=steps,
            output_value_ids=output_ids,
            status=status,
            failure_reason=reason,
        )
        return ExecutionResult(
            status=status,
            cells=cells,
            values=values,
            reason=reason,
            trace=trace,
            evidence=tuple(
                ExecutionCellEvidence(
                    cell_id=candidate.cell.cell_id,
                    table_id=candidate.table.table_id,
                    document_version_id=(
                        candidate.table.document_version_id
                    ),
                    source_locator=candidate.table.source_locator,
                    parser_version=candidate.table.parser_version,
                    source_line=candidate.cell.source_line,
                    row_path=candidate.cell.row_path,
                    column_path=candidate.cell.column_path,
                    table_title=candidate.table.table_title,
                    period=candidate.cell.period,
                    position=candidate.cell.position,
                    source_report_type=candidate.table.report_type,
                    runtime_period_basis_evidence=(
                        candidate.table.runtime_period_basis_evidence
                    ),
                )
                for candidate in candidates.cell_candidates
                if candidate.cell.cell_id in {
                    cell.cell_id for cell in cells
                }
            ),
        )
