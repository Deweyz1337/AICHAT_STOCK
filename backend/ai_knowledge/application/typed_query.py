from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


FINANCIAL_QUERY_PLAN_SCHEMA_VERSION = "financial-query-plan/v2"
FINANCIAL_QUERY_PLANNER_VERSION = "financial-query-planner/v2"


class FinancialOperation(StrEnum):
    POINT_LOOKUP = "point_lookup"
    ROW_LOOKUP = "row_lookup"
    COLUMN_LOOKUP = "column_lookup"
    MATRIX_LOOKUP = "matrix_lookup"
    COMPARISON = "comparison"
    AGGREGATION = "aggregation"
    TABLE_SUMMARY = "table_summary"
    MULTI_TABLE_COMPOSITION = "multi_table_composition"
    SOURCE_TRACE = "source_trace"


class AnswerShape(StrEnum):
    SCALAR = "scalar"
    ROW = "row"
    COLUMN = "column"
    MATRIX = "matrix"
    COMPARISON = "comparison"
    AGGREGATE = "aggregate"
    TABLE = "table"
    COMPOSITION = "composition"
    SOURCE = "source"


@dataclass(frozen=True)
class QueryConstraint:
    dimension: str
    value: str
    required: bool = True

    def as_dict(self) -> dict:
        return {
            "dimension": self.dimension,
            "value": self.value,
            "required": self.required,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> QueryConstraint:
        return cls(
            dimension=str(payload["dimension"]),
            value=str(payload["value"]),
            required=bool(payload.get("required", True)),
        )


@dataclass(frozen=True)
class QueryPlanningContext:
    ticker: str = ""
    report_type: str = ""
    consolidated: bool | None = None
    available_table_families: tuple[str, ...] = ()
    locale: str = "vi"


@dataclass(frozen=True)
class FinancialOperandSpec:
    operand_id: str
    table_families: tuple[str, ...]
    table_title_terms: tuple[str, ...]
    row_dimensions: tuple[QueryConstraint, ...]
    column_dimensions: tuple[QueryConstraint, ...]
    measure: str = ""
    position: str = ""
    periods: tuple[str, ...] = ()
    unit_preference: str = ""

    def as_dict(self) -> dict:
        return {
            "operand_id": self.operand_id,
            "table_families": list(self.table_families),
            "table_title_terms": list(self.table_title_terms),
            "row_dimensions": [
                constraint.as_dict() for constraint in self.row_dimensions
            ],
            "column_dimensions": [
                constraint.as_dict() for constraint in self.column_dimensions
            ],
            "measure": self.measure,
            "position": self.position,
            "periods": list(self.periods),
            "unit_preference": self.unit_preference,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> FinancialOperandSpec:
        return cls(
            operand_id=str(payload["operand_id"]),
            table_families=tuple(payload.get("table_families") or ()),
            table_title_terms=tuple(payload.get("table_title_terms") or ()),
            row_dimensions=tuple(
                QueryConstraint.from_dict(item)
                for item in payload.get("row_dimensions") or ()
            ),
            column_dimensions=tuple(
                QueryConstraint.from_dict(item)
                for item in payload.get("column_dimensions") or ()
            ),
            measure=str(payload.get("measure") or ""),
            position=str(payload.get("position") or ""),
            periods=tuple(payload.get("periods") or ()),
            unit_preference=str(payload.get("unit_preference") or ""),
        )


@dataclass(frozen=True)
class FinancialQueryPlanV2:
    schema_version: str
    planner_version: str
    operation: FinancialOperation
    answer_shape: AnswerShape
    ticker: str
    periods: tuple[str, ...]
    report_type: str
    consolidated: bool | None
    table_families: tuple[str, ...]
    table_title_terms: tuple[str, ...]
    row_dimensions: tuple[QueryConstraint, ...]
    column_dimensions: tuple[QueryConstraint, ...]
    measure: str
    position: str
    unit_preference: str
    aggregation: str
    required_fields: tuple[str, ...]
    missing_dimensions: tuple[str, ...]
    clarification_required: bool
    clarification_prompt: str
    confidence: float
    reasons: tuple[str, ...]
    operands: tuple[FinancialOperandSpec, ...] = ()
    explicit_table_title_terms: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.schema_version != FINANCIAL_QUERY_PLAN_SCHEMA_VERSION:
            raise ValueError("unsupported financial query plan schema")
        if not 0 <= self.confidence <= 1:
            raise ValueError("query plan confidence must be between zero and one")
        if self.clarification_required and not self.clarification_prompt:
            raise ValueError("clarification prompt is required")

    def as_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "planner_version": self.planner_version,
            "operation": self.operation.value,
            "answer_shape": self.answer_shape.value,
            "ticker": self.ticker,
            "periods": list(self.periods),
            "report_type": self.report_type,
            "consolidated": self.consolidated,
            "table_families": list(self.table_families),
            "table_title_terms": list(self.table_title_terms),
            "explicit_table_title_terms": list(
                self.explicit_table_title_terms
            ),
            "row_dimensions": [
                constraint.as_dict() for constraint in self.row_dimensions
            ],
            "column_dimensions": [
                constraint.as_dict() for constraint in self.column_dimensions
            ],
            "measure": self.measure,
            "position": self.position,
            "unit_preference": self.unit_preference,
            "aggregation": self.aggregation,
            "required_fields": list(self.required_fields),
            "missing_dimensions": list(self.missing_dimensions),
            "clarification_required": self.clarification_required,
            "clarification_prompt": self.clarification_prompt,
            "confidence": self.confidence,
            "reasons": list(self.reasons),
            "operands": [operand.as_dict() for operand in self.operands],
        }

    @property
    def effective_operands(self) -> tuple[FinancialOperandSpec, ...]:
        if self.operands:
            return self.operands
        return (
            FinancialOperandSpec(
                operand_id="target",
                table_families=self.table_families,
                table_title_terms=self.table_title_terms,
                row_dimensions=self.row_dimensions,
                column_dimensions=self.column_dimensions,
                measure=self.measure,
                position=self.position,
                periods=self.periods,
                unit_preference=self.unit_preference,
            ),
        )

    @classmethod
    def from_dict(cls, payload: dict) -> FinancialQueryPlanV2:
        return cls(
            schema_version=str(payload["schema_version"]),
            planner_version=str(payload["planner_version"]),
            operation=FinancialOperation(payload["operation"]),
            answer_shape=AnswerShape(payload["answer_shape"]),
            ticker=str(payload.get("ticker") or ""),
            periods=tuple(payload.get("periods") or ()),
            report_type=str(payload.get("report_type") or ""),
            consolidated=payload.get("consolidated"),
            table_families=tuple(payload.get("table_families") or ()),
            table_title_terms=tuple(payload.get("table_title_terms") or ()),
            explicit_table_title_terms=tuple(
                payload.get("explicit_table_title_terms") or ()
            ),
            row_dimensions=tuple(
                QueryConstraint.from_dict(item)
                for item in payload.get("row_dimensions") or ()
            ),
            column_dimensions=tuple(
                QueryConstraint.from_dict(item)
                for item in payload.get("column_dimensions") or ()
            ),
            measure=str(payload.get("measure") or ""),
            position=str(payload.get("position") or ""),
            unit_preference=str(payload.get("unit_preference") or ""),
            aggregation=str(payload.get("aggregation") or ""),
            required_fields=tuple(payload.get("required_fields") or ()),
            missing_dimensions=tuple(payload.get("missing_dimensions") or ()),
            clarification_required=bool(payload.get("clarification_required")),
            clarification_prompt=str(payload.get("clarification_prompt") or ""),
            confidence=float(payload.get("confidence") or 0),
            reasons=tuple(payload.get("reasons") or ()),
            operands=tuple(
                FinancialOperandSpec.from_dict(item)
                for item in payload.get("operands") or ()
            ),
        )


class StructuredPlannerPort(Protocol):
    def plan(
        self,
        query: str,
        deterministic_plan: FinancialQueryPlanV2,
    ) -> dict: ...
