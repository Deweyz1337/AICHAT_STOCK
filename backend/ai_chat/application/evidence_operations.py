from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Iterable


class OperationStatus(StrEnum):
    READY = "ready"
    MISSING_OPERAND = "missing_operand"
    AMBIGUOUS_PERIOD = "ambiguous_period"
    INCOMPATIBLE_UNIT = "incompatible_unit"
    INCOMPLETE_SET = "incomplete_set"
    DIVISION_BY_ZERO = "division_by_zero"
    UNSUPPORTED_OPERATION = "unsupported_operation"
    NON_NUMERIC_OPERAND = "non_numeric_operand"


@dataclass(frozen=True)
class NumericOperand:
    operand_id: str
    label: str
    value: Decimal
    unit: str
    period: str
    evidence_ids: tuple[str, ...]
    scope: str = ""

    @classmethod
    def create(
        cls,
        operand_id: str,
        label: str,
        value: str | int | Decimal,
        *,
        unit: str,
        period: str,
        evidence_ids: Iterable[str],
        scope: str = "",
    ) -> NumericOperand:
        return cls(
            operand_id=operand_id,
            label=label,
            value=Decimal(str(value)),
            unit=unit,
            period=period,
            evidence_ids=tuple(dict.fromkeys(evidence_ids)),
            scope=scope,
        )


@dataclass(frozen=True)
class SetOperand:
    operand_id: str
    label: str
    members: tuple[str, ...]
    period: str
    evidence_ids: tuple[str, ...]
    complete: bool


@dataclass(frozen=True)
class OperationResult:
    status: OperationStatus
    operation: str
    value: Decimal | None = None
    members: tuple[str, ...] = ()
    selected_operand_ids: tuple[str, ...] = ()
    source_operand_ids: tuple[str, ...] = ()
    evidence_ids: tuple[str, ...] = ()
    unit: str = ""
    period: str = ""
    reason: str = ""
    formula: str = ""

    @property
    def ready(self) -> bool:
        return self.status == OperationStatus.READY


def execute_numeric_operation(
    operation: str,
    operands: Iterable[NumericOperand],
    *,
    tolerance: Decimal = Decimal("0"),
) -> OperationResult:
    values = tuple(operands)
    operation = str(operation or "").strip().casefold()
    minimum = 2 if operation in {
        "ratio",
        "percentage_change",
        "reconciliation",
        "temporal_diff",
    } else 1
    if len(values) < minimum:
        return _numeric_failure(
            operation,
            values,
            OperationStatus.MISSING_OPERAND,
            "missing_operand",
        )
    if operation not in {
        "maximum",
        "minimum",
        "ratio",
        "percentage_change",
        "reconciliation",
        "temporal_diff",
    }:
        return _numeric_failure(
            operation,
            values,
            OperationStatus.UNSUPPORTED_OPERATION,
            "unsupported_operation",
        )
    if operation in {"maximum", "minimum", "reconciliation", "temporal_diff"}:
        if len({item.unit for item in values}) > 1 or len({item.scope for item in values}) > 1:
            return _numeric_failure(
                operation,
                values,
                OperationStatus.INCOMPATIBLE_UNIT,
                "incompatible_unit_or_scope",
            )
    if operation in {"ratio", "percentage_change"} and len(values) != 2:
        return _numeric_failure(
            operation,
            values,
            OperationStatus.MISSING_OPERAND,
            "operation_requires_exactly_two_operands",
        )
    if operation == "percentage_change" and (
        values[0].unit != values[1].unit or values[0].scope != values[1].scope
    ):
        return _numeric_failure(
            operation,
            values,
            OperationStatus.INCOMPATIBLE_UNIT,
            "percentage_change_requires_compatible_operands",
        )
    if operation == "temporal_diff":
        periods = {item.period for item in values}
        if "" in periods or len(periods) != len(values):
            return _numeric_failure(
                operation,
                values,
                OperationStatus.AMBIGUOUS_PERIOD,
                "temporal_diff_requires_distinct_periods",
            )

    evidence_ids = tuple(
        dict.fromkeys(
            evidence_id
            for operand in values
            for evidence_id in operand.evidence_ids
        )
    )
    source_ids = tuple(item.operand_id for item in values)
    period = values[-1].period
    try:
        if operation in {"maximum", "minimum"}:
            chooser = max if operation == "maximum" else min
            selected_value = chooser(item.value for item in values)
            selected = tuple(
                item.operand_id for item in values if item.value == selected_value
            )
            return OperationResult(
                status=OperationStatus.READY,
                operation=operation,
                value=selected_value,
                selected_operand_ids=selected,
                source_operand_ids=source_ids,
                evidence_ids=evidence_ids,
                unit=values[0].unit,
                period=period,
                formula=f"{operation.upper()}(operands)",
            )
        if operation == "ratio":
            if values[1].value == 0:
                return _numeric_failure(
                    operation,
                    values,
                    OperationStatus.DIVISION_BY_ZERO,
                    "division_by_zero",
                )
            result = values[0].value / values[1].value
            return _numeric_ready(operation, values, result, "ratio", evidence_ids)
        if operation == "percentage_change":
            if values[0].value == 0:
                return _numeric_failure(
                    operation,
                    values,
                    OperationStatus.DIVISION_BY_ZERO,
                    "division_by_zero",
                )
            result = ((values[1].value - values[0].value) / abs(values[0].value)) * Decimal("100")
            return _numeric_ready(
                operation,
                values,
                result,
                "percentage",
                evidence_ids,
                formula="((current-prior)/ABS(prior))*100",
            )
        if operation == "temporal_diff":
            result = values[-1].value - values[0].value
            return _numeric_ready(
                operation,
                values,
                result,
                values[-1].unit,
                evidence_ids,
                formula="current-prior",
            )
        expected = sum((item.value for item in values[1:]), Decimal("0"))
        residual = values[0].value - expected
        return _numeric_ready(
            operation,
            values,
            residual,
            values[0].unit,
            evidence_ids,
            formula="reported-SUM(components)",
            reason=("reconciled" if abs(residual) <= tolerance else "not_reconciled"),
        )
    except (InvalidOperation, ArithmeticError):
        return _numeric_failure(
            operation,
            values,
            OperationStatus.NON_NUMERIC_OPERAND,
            "non_numeric_operand",
        )


def execute_set_intersection(operands: Iterable[SetOperand]) -> OperationResult:
    values = tuple(operands)
    if len(values) < 2:
        return OperationResult(
            OperationStatus.MISSING_OPERAND,
            "set_intersection",
            source_operand_ids=tuple(item.operand_id for item in values),
            reason="missing_operand",
        )
    if not all(item.complete for item in values):
        return OperationResult(
            OperationStatus.INCOMPLETE_SET,
            "set_intersection",
            source_operand_ids=tuple(item.operand_id for item in values),
            evidence_ids=_set_evidence_ids(values),
            reason="incomplete_set",
        )
    periods = {item.period for item in values}
    if "" in periods or len(periods) != 1:
        return OperationResult(
            OperationStatus.AMBIGUOUS_PERIOD,
            "set_intersection",
            source_operand_ids=tuple(item.operand_id for item in values),
            evidence_ids=_set_evidence_ids(values),
            reason="ambiguous_period",
        )
    normalized_sets = [
        {normalize_member(member): member for member in operand.members}
        for operand in values
    ]
    shared = set(normalized_sets[0])
    for members in normalized_sets[1:]:
        shared &= set(members)
    rendered = tuple(
        normalized_sets[0][key] for key in sorted(shared)
    )
    return OperationResult(
        OperationStatus.READY,
        "set_intersection",
        members=rendered,
        source_operand_ids=tuple(item.operand_id for item in values),
        evidence_ids=_set_evidence_ids(values),
        period=next(iter(periods)),
        formula="INTERSECTION(sets)",
    )


def normalize_member(value: str) -> str:
    import unicodedata

    folded = "".join(
        char
        for char in unicodedata.normalize("NFD", str(value or "").casefold())
        if unicodedata.category(char) != "Mn"
    )
    return " ".join(folded.replace("đ", "d").split())


def _numeric_ready(
    operation: str,
    operands: tuple[NumericOperand, ...],
    value: Decimal,
    unit: str,
    evidence_ids: tuple[str, ...],
    *,
    formula: str | None = None,
    reason: str = "",
) -> OperationResult:
    return OperationResult(
        OperationStatus.READY,
        operation,
        value=value,
        source_operand_ids=tuple(item.operand_id for item in operands),
        evidence_ids=evidence_ids,
        unit=unit,
        period=operands[-1].period,
        reason=reason,
        formula=formula or operation.upper(),
    )


def _numeric_failure(
    operation: str,
    operands: tuple[NumericOperand, ...],
    status: OperationStatus,
    reason: str,
) -> OperationResult:
    return OperationResult(
        status,
        operation,
        source_operand_ids=tuple(item.operand_id for item in operands),
        evidence_ids=tuple(
            dict.fromkeys(
                evidence_id
                for operand in operands
                for evidence_id in operand.evidence_ids
            )
        ),
        reason=reason,
    )


def _set_evidence_ids(operands: tuple[SetOperand, ...]) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(
            evidence_id
            for operand in operands
            for evidence_id in operand.evidence_ids
        )
    )
