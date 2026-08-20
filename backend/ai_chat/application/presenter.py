"""Deterministic user-facing formatting for governed financial claims."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any


def format_claim_value(value: Any, unit: str | None) -> str:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return str(value)
    if not number.is_finite():
        return str(value)
    if unit == "VND" and abs(number) >= Decimal("1000000000"):
        billions = number / Decimal("1000000000")
        return f"{_rounded(billions, 1)} tỷ VND"
    suffix = f" {unit}" if unit else ""
    return f"{_rounded(number, 2)}{suffix}"


def _rounded(value: Decimal, places: int) -> str:
    rendered = format(value.quantize(Decimal(1).scaleb(-places)), "f")
    integer, dot, fraction = rendered.partition(".")
    grouped = format(int(integer), ",").replace(",", ".")
    fraction = fraction.rstrip("0")
    return f"{grouped},{fraction}" if dot and fraction else grouped
