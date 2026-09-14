"""Pure decimal arithmetic shared by execution and publication verification."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Context, Decimal, DecimalException, InvalidOperation, ROUND_HALF_EVEN, localcontext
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


# Decimal's process-wide context is mutable and is often changed by a caller
# that is doing unrelated financial work.  Arithmetic in the answer contract
# must be reproducible regardless of that ambient state.  Twenty-eight
# significant digits preserves the existing division behavior for ordinary
# claims; the operand-derived part below expands the context for exact large
# integer/scaled operations.
_MIN_ARITHMETIC_PRECISION = 28
_CONTEXT_GUARD_DIGITS = 8


@dataclass(frozen=True)
class _UnitDefinition:
    dimension: str
    scale: Decimal
    canonical: str


_UNIT_REGISTRY: dict[str, _UnitDefinition] = {
    # Monetary values are represented in their base dimension plus a scale.
    "vnd": _UnitDefinition("VND", Decimal(1), "VND"),
    "dong": _UnitDefinition("VND", Decimal(1), "VND"),
    "million vnd": _UnitDefinition("VND", Decimal(1000000), "million VND"),
    "trieu dong": _UnitDefinition("VND", Decimal(1000000), "million VND"),
    "trieu vnd": _UnitDefinition("VND", Decimal(1000000), "million VND"),
    "billion vnd": _UnitDefinition("VND", Decimal(1000000000), "billion VND"),
    "ty dong": _UnitDefinition("VND", Decimal(1000000000), "billion VND"),
    "ty vnd": _UnitDefinition("VND", Decimal(1000000000), "billion VND"),
    "thousand vnd": _UnitDefinition("VND", Decimal(1000), "thousand VND"),
    "nghin dong": _UnitDefinition("VND", Decimal(1000), "thousand VND"),
    # Percent and percentage points are distinct semantic dimensions.  Both
    # have scale one, but treating them as interchangeable would allow a
    # percentage value to be silently relabelled as a point (or vice versa).
    "%": _UnitDefinition("%", Decimal(1), "%"),
    "percent": _UnitDefinition("%", Decimal(1), "%"),
    "percentage": _UnitDefinition("%", Decimal(1), "%"),
    "percentage point": _UnitDefinition("percentage points", Decimal(1), "percentage points"),
    "percentage points": _UnitDefinition("percentage points", Decimal(1), "percentage points"),
    "percentage_point": _UnitDefinition("percentage points", Decimal(1), "percentage points"),
    "percentage_points": _UnitDefinition("percentage points", Decimal(1), "percentage points"),
    "pp": _UnitDefinition("percentage points", Decimal(1), "percentage points"),
    "diem phan tram": _UnitDefinition("percentage points", Decimal(1), "percentage points"),
    "diem %": _UnitDefinition("percentage points", Decimal(1), "percentage points"),
    # Non-monetary dimensions.
    "shares": _UnitDefinition("shares", Decimal(1), "shares"),
    "co phieu": _UnitDefinition("shares", Decimal(1), "shares"),
    "usd": _UnitDefinition("USD", Decimal(1), "USD"),
    "vnd/share": _UnitDefinition("VND/share", Decimal(1), "VND/share"),
    "ratio": _UnitDefinition("ratio", Decimal(1), "ratio"),
    "x": _UnitDefinition("ratio", Decimal(1), "ratio"),
    "times": _UnitDefinition("ratio", Decimal(1), "ratio"),
}


def decimal_value(value) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def decimal_string(value: Decimal) -> str:
    if value.is_zero():
        return "0"
    rendered = format(value, "f")
    return rendered.rstrip("0").rstrip(".") if "." in rendered else rendered


def _normalize_unit(unit) -> str:
    value = str(unit or "").translate({0x0111: "d", 0x0110: "D"})
    value = "".join(
        c
        for c in unicodedata.normalize("NFD", value).casefold()
        if unicodedata.category(c) != "Mn"
    )
    value = re.sub(r"[_-]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def unit_spec(unit) -> tuple[str, Decimal] | None:
    definition = _UNIT_REGISTRY.get(_normalize_unit(unit))
    return (definition.dimension, definition.scale) if definition else None


def canonical_unit(unit) -> str | None:
    """Return the stable display/contract spelling for a known unit.

    ``unit_spec`` intentionally retains its historical tuple return shape for
    existing callers.  This helper exposes the registry's canonical label to
    composition and validation code without making callers duplicate aliases.
    """

    definition = _UNIT_REGISTRY.get(_normalize_unit(unit))
    return definition.canonical if definition else None


def display_unit(unit) -> str | None:
    """Return the user-facing label for a known semantic unit.

    Arithmetic and validation use the canonical contract labels. A single
    registry-owned mapping keeps presentation callers from duplicating the
    percentage-point distinction in each composer.
    """

    definition = _UNIT_REGISTRY.get(_normalize_unit(unit))
    if definition is None:
        return None if unit is None else str(unit)
    if definition.canonical == "percentage points":
        return "điểm phần trăm"
    # Preserve the caller's established spelling for ordinary units.  The
    # percentage-point label is the one semantic distinction that needs a
    # shared Vietnamese rendering; aliases such as ``percent`` remain
    # backwards-compatible in legacy text.
    return str(unit)


def is_percentage_unit(unit) -> bool:
    definition = _UNIT_REGISTRY.get(_normalize_unit(unit))
    return bool(definition and definition.canonical == "%")


def is_percentage_point_unit(unit) -> bool:
    definition = _UNIT_REGISTRY.get(_normalize_unit(unit))
    return bool(definition and definition.canonical == "percentage points")


def _precision_for(values: Sequence[Decimal]) -> int:
    """Choose enough precision for exact finite operand normalization.

    Division remains at least the historical 28 significant digits.  For an
    integer with more digits, or a value whose decimal point is far to the
    right, the context expands so addition/subtraction/scaling cannot silently
    round the accepted source value.
    """

    precision = _MIN_ARITHMETIC_PRECISION
    positions: list[tuple[int, int]] = []
    for value in values:
        if not value.is_finite() or value.is_zero():
            continue
        exponent = value.as_tuple().exponent
        digits = max(1, len(value.as_tuple().digits))
        most_significant = value.adjusted()
        least_significant = exponent
        positions.append((most_significant, least_significant))
        precision = max(
            precision,
            digits + _CONTEXT_GUARD_DIGITS,
        )
    if positions:
        # Addition/subtraction of widely separated decimal places needs a
        # context spanning every retained position (e.g. 1e30 - 0.1).
        highest = max(item[0] for item in positions)
        lowest = min(item[1] for item in positions)
        precision = max(precision, highest - lowest + 1 + _CONTEXT_GUARD_DIGITS)
    return precision


def _arithmetic_context(values: Sequence[Decimal]) -> Context:
    """Build an explicit context so ambient traps/exponents cannot leak in."""

    return Context(
        prec=_precision_for(values),
        rounding=ROUND_HALF_EVEN,
        Emin=-999_999_999,
        Emax=999_999_999,
        capitals=1,
        clamp=0,
    )


def _percentage_difference_target(target_unit: str | None) -> bool:
    return target_unit is not None and is_percentage_point_unit(target_unit)


def convert_value(value, source_unit: str, target_unit: str) -> ConversionResult:
    parsed = decimal_value(value)
    if parsed is None:
        raise ArithmeticError("invalid_numeric_operand")
    source, target = unit_spec(source_unit), unit_spec(target_unit)
    if source is None or target is None or source[0] != target[0]:
        raise ArithmeticError("incompatible_conversion_units")
    try:
        with localcontext(_arithmetic_context((parsed, source[1], target[1]))):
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
        with localcontext(_arithmetic_context(tuple(values) + tuple(unit[1] for unit in units))):
            first, second = (value * unit[1] for value, unit in zip(values, units))
            if operation in {"percentage_change", "ratio"} and second == 0:
                raise ArithmeticError("zero_denominator")
            first_text, second_text = decimal_string(first), decimal_string(second)
            if operation == "difference":
                value, unit = first - second, (
                    "percentage points"
                    if units[0][0] in {"%", "percentage points"}
                    else units[0][0]
                )
                formula = f"{first_text} - {second_text}"
            elif operation == "percentage_change":
                value, unit = (first - second) / second * 100, "%"
                formula = f"({first_text} - {second_text}) / {second_text} × 100"
            else:
                value, unit = first / second, "ratio"
                formula = f"{first_text} / {second_text}"
    except DecimalException as exc:
        raise ArithmeticError("non_finite_result") from exc
    except ArithmeticError:
        raise
    if not value.is_finite():
        raise ArithmeticError("non_finite_result")
    if target_unit is not None:
        # A difference between percentages is measured in percentage points.
        # Letting a caller relabel it as ``%`` would make an old, semantically
        # wrong claim pass validation.  Explicit point aliases are accepted
        # and normalized by the registry.
        if operation == "difference" and unit == "percentage points" and not _percentage_difference_target(target_unit):
            raise ArithmeticError("incompatible_conversion_units")
        conversion = convert_value(value, unit, target_unit)
        value, unit = conversion.value, (
            canonical_unit(target_unit) if operation == "difference" and unit == "percentage points"
            else target_unit
        )
        if conversion.factor != 1:
            formula = f"({formula}) × {decimal_string(conversion.factor)}"
    return ArithmeticResult(value, unit, formula)
