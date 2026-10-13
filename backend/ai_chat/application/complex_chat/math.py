"""Deterministic decimal operations and bounded evidence derivation."""

from __future__ import annotations

import hashlib
from decimal import Decimal, InvalidOperation

from ...domain.complex_chat import (
    AcceptedSourceEvidence,
    ComplexChatPlan,
    DerivedEvidence,
)


def decimal_delta(old: Decimal, new: Decimal) -> Decimal:
    return new - old


def decimal_percent_change(old: Decimal, new: Decimal) -> Decimal:
    if old == 0:
        raise ZeroDivisionError("percentage change is undefined when the baseline is zero")
    return ((new - old) / old) * Decimal("100")


def decimal_ratio(numerator: Decimal, denominator: Decimal) -> Decimal:
    if denominator == 0:
        raise ZeroDivisionError("ratio is undefined when the denominator is zero")
    return numerator / denominator


def decimal_sum(values: tuple[Decimal, ...]) -> Decimal:
    if not values:
        raise ValueError("sum requires at least one operand")
    return sum(values, Decimal("0"))


def _period_matches(item: AcceptedSourceEvidence, period: str) -> bool:
    candidate = item.candidate
    observed = candidate.period_end or candidate.period_start
    if observed is None:
        return False
    if len(period) == 4 and period.isdigit():
        return observed.year == int(period)
    if len(period) == 7 and period[4:6] == "-Q" and period[:4].isdigit():
        quarter = int(period[-1])
        return observed.year == int(period[:4]) and (observed.month - 1) // 3 + 1 == quarter
    return False


def _parse_value(item: AcceptedSourceEvidence) -> Decimal | None:
    value = item.candidate.value
    if not isinstance(value, str) or len(value) > 128:
        return None
    try:
        parsed = Decimal(value)
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def derive_comparisons(
    plan: ComplexChatPlan,
    accepted: tuple[AcceptedSourceEvidence, ...],
) -> tuple[DerivedEvidence, ...]:
    """Derive requested period deltas only from one exact R1 value per axis."""

    if len(plan.periods) < 2:
        return ()
    ordered_periods = tuple(sorted(plan.periods))
    derived: list[DerivedEvidence] = []
    metric_obligations = {item.obligation_id: item for item in plan.obligations if item.kind == "metric"}
    for calculation in (item for item in plan.obligations if item.kind == "calculation"):
        if len(calculation.depends_on) != 2 or len(calculation.entities) != 1:
            continue
        if len(ordered_periods) != 2:
            continue
        metric_axes = [metric_obligations.get(key) for key in calculation.depends_on]
        if any(item is None for item in metric_axes):
            continue
        first_axis, second_axis = metric_axes
        entity = calculation.entities[0]
        if (
            first_axis is None or second_axis is None
            or first_axis.entities != (entity,) or second_axis.entities != (entity,)
            or not first_axis.metric_key or first_axis.metric_key != second_axis.metric_key
            or len(first_axis.periods) != 1 or len(second_axis.periods) != 1
            or first_axis.periods[0] != ordered_periods[0]
            or second_axis.periods[0] != ordered_periods[1]
            or first_axis.query_text != second_axis.query_text
        ):
            continue
        values: list[tuple[AcceptedSourceEvidence, Decimal]] = []
        for metric_axis, period in zip(metric_axes, ordered_periods):
            candidates = [
                item for item in accepted
                if item.candidate.obligation_id == metric_axis.obligation_id
                and item.candidate.source_kind == "R1"
                and item.candidate.entity_id == entity
                and item.candidate.coverage == "exact"
                and _period_matches(item, period)
                and _parse_value(item) is not None
            ]
            # Duplicate observations are ambiguous; do not choose by ordering.
            if len(candidates) != 1:
                values = []
                continue
            values.append((candidates[0], _parse_value(candidates[0])))  # type: ignore[arg-type]
        if len(values) != 2:
            continue
        metric_key = first_axis.metric_key
        old_item, old = values[0]
        new_item, new = values[1]
        old_unit = (old_item.candidate.unit or "").strip()
        new_unit = (new_item.candidate.unit or "").strip()
        if not old_unit or old_unit != new_unit:
            continue
        delta = decimal_delta(old, new)
        identity = "|".join((calculation.obligation_id, entity, *ordered_periods,
                             old_item.candidate.evidence_id, new_item.candidate.evidence_id))
        evidence_id = "calc:" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]
        derived.append(DerivedEvidence(
            evidence_id=evidence_id,
            obligation_id=calculation.obligation_id,
            entity_id=entity,
            operation="delta",
            operand_evidence_ids=(old_item.candidate.evidence_id, new_item.candidate.evidence_id),
            formula=f"{new} - {old}",
            value=str(delta),
            unit=old_unit,
            text=f"{entity} {metric_key} change from {ordered_periods[0]} to {ordered_periods[1]}: {delta} {old_unit}",
        ))
    return tuple(derived)
