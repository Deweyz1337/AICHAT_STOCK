"""Pure decimal arithmetic shared by execution and publication verification."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from decimal import Decimal, DecimalException, InvalidOperation
from typing import Mapping, Sequence


class ArithmeticError(ValueError):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class ArithmeticResult:
    value: Decimal
    unit: str
    formula: str


@dataclass(frozen=True)
class ConversionResult:
    value: Decimal
    factor: Decimal


def decimal_value(value) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def decimal_string(value: Decimal) -> str:
    rendered = format(value, "f")
    return rendered.rstrip("0").rstrip(".") if "." in rendered else rendered


def unit_spec(unit) -> tuple[str, Decimal] | None:
    value = str(unit or "").translate({0x0111: "d", 0x0110: "D"})
    value = "".join(c for c in unicodedata.normalize("NFD", value).casefold() if unicodedata.category(c) != "Mn").strip()
    return {
        "vnd": ("VND", Decimal(1)), "dong": ("VND", Decimal(1)),
        "million vnd": ("VND", Decimal(1000000)), "trieu dong": ("VND", Decimal(1000000)), "trieu vnd": ("VND", Decimal(1000000)),
        "billion vnd": ("VND", Decimal(1000000000)), "ty dong": ("VND", Decimal(1000000000)), "ty vnd": ("VND", Decimal(1000000000)),
        "thousand vnd": ("VND", Decimal(1000)), "nghin dong": ("VND", Decimal(1000)),
        "%": ("%", Decimal(1)), "percent": ("%", Decimal(1)),
        "shares": ("shares", Decimal(1)), "co phieu": ("shares", Decimal(1)),
        "usd": ("USD", Decimal(1)), "vnd/share": ("VND/share", Decimal(1)),
        "ratio": ("ratio", Decimal(1)), "x": ("ratio", Decimal(1)),
    }.get(value)


def convert_value(value, source_unit: str, target_unit: str) -> ConversionResult:
    parsed = decimal_value(value)
    if parsed is None:
        raise ArithmeticError("invalid_numeric_operand")
    source, target = unit_spec(source_unit), unit_spec(target_unit)
    if source is None or target is None or source[0] != target[0]:
        raise ArithmeticError("incompatible_conversion_units")
    try:
        factor = source[1] / target[1]
        result = parsed * factor
    except DecimalException as exc:
        raise ArithmeticError("non_finite_result") from exc
    if not result.is_finite():
        raise ArithmeticError("non_finite_result")
    return ConversionResult(result, factor)


def evaluate_binary(operation: str, operands: Sequence[Mapping], target_unit: str | None = None) -> ArithmeticResult:
    """Evaluate two already ordered operands; this function never infers intent."""
    if operation not in {"difference", "percentage_change", "ratio"}:
        raise ArithmeticError("unsupported_operation")
    if not isinstance(operands, (list, tuple)) or len(operands) != 2 or any(not isinstance(item, Mapping) for item in operands):
        raise ArithmeticError("calculation_requires_two_operands")
    values = [decimal_value(item.get("value") if item.get("value") is not None else item.get("value_scaled")) for item in operands]
    if any(value is None for value in values):
        raise ArithmeticError("invalid_numeric_operand")
    units = [unit_spec(item.get("unit")) for item in operands]
    if any(unit is None for unit in units) or units[0][0] != units[1][0]:
        raise ArithmeticError("incompatible_operand_units")
    try:
        first, second = (value * unit[1] for value, unit in zip(values, units))
    except DecimalException as exc:
        raise ArithmeticError("non_finite_result") from exc
    if operation in {"percentage_change", "ratio"} and second == 0:
        raise ArithmeticError("zero_denominator")
    first_text, second_text = decimal_string(first), decimal_string(second)
    try:
        if operation == "difference":
            value, unit = first - second, units[0][0]
            formula = f"{first_text} - {second_text}"
        elif operation == "percentage_change":
            value, unit = (first - second) / second * 100, "%"
            formula = f"({first_text} - {second_text}) / {second_text} × 100"
        else:
            value, unit = first / second, "ratio"
            formula = f"{first_text} / {second_text}"
    except DecimalException as exc:
        raise ArithmeticError("non_finite_result") from exc
    if not value.is_finite():
        raise ArithmeticError("non_finite_result")
    if target_unit is not None:
        conversion = convert_value(value, unit, target_unit)
        value, unit = conversion.value, target_unit
        if conversion.factor != 1:
            formula = f"({formula}) × {decimal_string(conversion.factor)}"
    return ArithmeticResult(value, unit, formula)
