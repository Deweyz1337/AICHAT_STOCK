from __future__ import annotations

from dataclasses import dataclass

from ai_knowledge.application.financial_coordinates import (
    CoordinateResolution,
    ResolvedOperand,
    ResolutionStatus,
)
from ai_knowledge.application.typed_query import FinancialOperation


@dataclass(frozen=True)
class ResolvedExecutionRequest:
    operation: FinancialOperation
    operands: tuple[ResolvedOperand, ...]
    aggregation: str = ""

    @classmethod
    def from_resolution(
        cls,
        *,
        operation: FinancialOperation,
        aggregation: str,
        resolution: CoordinateResolution,
    ) -> ResolvedExecutionRequest:
        if resolution.status != ResolutionStatus.RESOLVED:
            raise ValueError("coordinate resolution is not executable")
        return cls(
            operation=operation,
            operands=resolution.resolved,
            aggregation=aggregation,
        )

