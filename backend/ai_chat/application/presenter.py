"""Deterministic user-facing formatting for governed financial claims.

The presenter owns display policy only.  Claims retain their source Decimal
string and arithmetic is never performed on a rounded display value.
"""

from __future__ import annotations

from decimal import Context, Decimal, DecimalException, ROUND_HALF_EVEN, localcontext
from typing import Any

from ai_chat.application.financial_arithmetic import (
    ArithmeticError as NumericArithmeticError,
    convert_value,
    decimal_value,
    display_unit,
    unit_spec,
)


_DISPLAY_PRECISION = 28
_DISPLAY_GUARD_DIGITS = 8
_DISPLAY_EMIN = -999_999_999
_DISPLAY_EMAX = 999_999_999
_VND_SCALE = Decimal("1000000000")
_VND_BASE_UNIT = "VND"
_VND_DISPLAY_UNIT = "tỷ VND"


def _precision_for(value: Decimal, places: int = 0) -> int:
    """Return enough local precision for a finite value and its quantizer."""

    if not value.is_finite():
        return _DISPLAY_PRECISION
    digits = max(1, len(value.as_tuple().digits))
    integer_digits = max(0, value.adjusted() + 1)
    return max(
        _DISPLAY_PRECISION,
        digits + _DISPLAY_GUARD_DIGITS,
        integer_digits + places + _DISPLAY_GUARD_DIGITS,
    )


def _display_context(value: Decimal, places: int = 0) -> Context:
    return Context(
        prec=_precision_for(value, places),
        rounding=ROUND_HALF_EVEN,
        Emin=_DISPLAY_EMIN,
        Emax=_DISPLAY_EMAX,
        capitals=1,
        clamp=0,
    )


def _format_exact(value: Decimal) -> str:
    """Render a finite Decimal without rounding or losing a negative sign."""

    if value.is_zero():
        return "0"
    rendered = format(value.copy_abs(), "f")
    integer, dot, fraction = rendered.partition(".")
    # Group the digit string directly.  Converting the integer part through
    # ``int`` is subject to Python's max-str-digits guard and can reject a
    # perfectly valid, very large Decimal before it reaches the UI.
    first_group_length = len(integer) % 3 or 3
    groups = [integer[:first_group_length]]
    groups.extend(
        integer[index:index + 3]
        for index in range(first_group_length, len(integer), 3)
    )
    grouped = ".".join(groups)
    fraction = fraction.rstrip("0")
    body = f"{grouped},{fraction}" if dot and fraction else grouped
    return f"-{body}" if value.is_signed() else body


def format_claim_value(value: Any, unit: str | None) -> str:
    """Format one finite claim with stable Vietnamese separators and scale.

    The Decimal context belongs to the caller, so all rounding and VND scaling
    run inside an isolated HALF_EVEN context.  Invalid, missing, boolean and
    non-finite inputs remain their original string representation instead of
    becoming a fabricated numeric zero.
    """

    number = decimal_value(value)
    if number is None:
        return str(value)

    unit_details = unit_spec(unit)
    is_base_vnd = bool(
        unit_details
        and unit_details[0] == _VND_BASE_UNIT
        and unit_details[1] == Decimal(1)
    )
    if is_base_vnd and number.copy_abs() >= _VND_SCALE:
        try:
            # Keep the display scale on the same checked conversion path used
            # by execution. The returned factor remains available to callers
            # that trace presentation without changing the accepted claim.
            billions = convert_value(number, _VND_BASE_UNIT, "billion VND").value
            return f"{_rounded(billions, 1)} {_VND_DISPLAY_UNIT}"
        except (DecimalException, NumericArithmeticError):
            # A finite value with an exponent outside Decimal's configured
            # range still deserves a safe source-preserving rendering.
            return f"{_format_exact(number)} {unit}".rstrip()

    display_label = display_unit(unit)
    suffix = f" {display_label}" if display_label else ""
    return f"{_rounded(number, 2)}{suffix}"


def _rounded(value: Decimal, places: int) -> str:
    """Round with a fixed policy while preserving signs and tiny nonzero data."""

    if not value.is_finite():
        return str(value)
    places = max(0, int(places))
    # Tuple construction avoids consulting the caller's ambient context
    # before the isolated display context is entered.
    quantizer = Decimal((0, (1,), -places))
    try:
        with localcontext(_display_context(value, places)):
            rounded = value.quantize(quantizer, rounding=ROUND_HALF_EVEN)
    except DecimalException:
        # Keep a finite source value renderable even when quantization would
        # exceed the ambient Decimal implementation's coefficient capacity.
        return _format_exact(value)

    # A nonzero claim must never be presented as an exact zero.  Retaining its
    # exact decimal detail is clearer and avoids adding an unsupported
    # approximation claim to the answer.
    if not value.is_zero() and rounded.is_zero():
        return _format_exact(value)
    return _format_exact(rounded)
