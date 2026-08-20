from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ai_knowledge.application.typed_tables import (
    TypedFinancialCell,
    TypedFinancialTable,
)


class ResolutionStatus(StrEnum):
    RESOLVED = "resolved"
    AMBIGUOUS = "ambiguous"
    INSUFFICIENT = "insufficient"
    REVIEW_REQUIRED = "review_required"


@dataclass(frozen=True)
class CoordinateIdentity:
    document_version_id: str
    table_id: str
    row_path: tuple[str, ...]
    column_path: tuple[str, ...]
    period: str
    position: str
    measure: str
    unit: str
    value_status: str

    @classmethod
    def from_table_cell(
        cls,
        table: TypedFinancialTable,
        cell: TypedFinancialCell,
    ) -> CoordinateIdentity:
        return cls(
            document_version_id=table.document_version_id,
            table_id=table.table_id,
            row_path=cell.row_path,
            column_path=cell.column_path,
            period=cell.period,
            position=cell.position,
            measure=cell.measure,
            unit=cell.currency or cell.unit or table.currency or table.unit,
            value_status=cell.status.value,
        )


@dataclass(frozen=True)
class ResolvedCoordinate:
    identity: CoordinateIdentity
    table: TypedFinancialTable
    cell: TypedFinancialCell
    score: float = 0.0
    matched_dimensions: tuple[str, ...] = ()


@dataclass(frozen=True)
class ResolvedOperand:
    operand_id: str
    coordinate: ResolvedCoordinate


@dataclass(frozen=True)
class CoordinateResolution:
    status: ResolutionStatus
    resolved: tuple[ResolvedOperand, ...] = ()
    conflicting_dimensions: tuple[str, ...] = ()
    missing_dimensions: tuple[str, ...] = ()
    alternatives: tuple[ResolvedCoordinate, ...] = ()
    reason: str = ""

