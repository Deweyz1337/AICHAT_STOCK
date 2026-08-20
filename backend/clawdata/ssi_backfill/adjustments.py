from __future__ import annotations

from decimal import Decimal

from .models import AdjustmentComputation, NormalizedCorporateAction

ZERO = Decimal("0")
ONE = Decimal("1")


def compute_group_adjustment(
    *,
    prev_adjusted_close_vnd: Decimal | int | float | str,
    cash_amount_vnd: Decimal | int | float | str | None = None,
    stock_ratio: Decimal | int | float | str | None = None,
    rights_ratio: Decimal | int | float | str | None = None,
    rights_issue_price_vnd: Decimal | int | float | str | None = None,
    future_cumulative_factor: Decimal | int | float | str = ONE,
) -> AdjustmentComputation:
    prev_adjusted = _decimal(prev_adjusted_close_vnd)
    cash = _decimal(cash_amount_vnd, ZERO)
    stock = _decimal(stock_ratio, ZERO)
    rights = _decimal(rights_ratio, ZERO)
    future_factor = _decimal(future_cumulative_factor)
    issue_price = _decimal(rights_issue_price_vnd) if rights_issue_price_vnd is not None else None

    if prev_adjusted <= ZERO:
        raise ValueError("prev_adjusted_close_vnd must be positive")
    if future_factor <= ZERO:
        raise ValueError("future_cumulative_factor must be positive")
    if rights > ZERO and issue_price is None:
        raise ValueError("rights_issue_price_vnd is required when rights_ratio is positive")

    adjusted_reference = prev_adjusted / future_factor
    effective_rights = rights
    if issue_price is not None and issue_price >= adjusted_reference:
        effective_rights = ZERO

    prev_unadjusted = adjusted_reference * (ONE + stock + effective_rights) + cash
    if issue_price is not None:
        prev_unadjusted -= issue_price * effective_rights
    if prev_unadjusted <= ZERO:
        raise ValueError("computed prev_unadjusted_close_vnd must be positive")

    single_event_factor = adjusted_reference / prev_unadjusted
    cumulative_factor_after_event = future_factor * single_event_factor
    return AdjustmentComputation(
        prev_adjusted_close_vnd=prev_adjusted,
        future_cumulative_factor=future_factor,
        prev_adjusted_reference_vnd=adjusted_reference,
        prev_unadjusted_close_vnd=prev_unadjusted,
        cash_amount_vnd=cash,
        stock_ratio=stock,
        rights_ratio=rights,
        rights_issue_price_vnd=issue_price,
        single_event_factor=single_event_factor,
        cumulative_factor_after_event=cumulative_factor_after_event,
    )


def aggregate_price_adjusting_terms(actions: list[NormalizedCorporateAction]) -> dict[str, Decimal | None]:
    cash = ZERO
    stock = ZERO
    rights = ZERO
    rights_value = ZERO
    rights_weight = ZERO
    for action in actions:
        if action.parse_status != "parsed":
            continue
        if action.action_type == "cash_dividend" and action.cash_amount_vnd is not None:
            cash += action.cash_amount_vnd
        elif action.action_type in {"stock_dividend", "bonus_issue"} and action.stock_ratio is not None:
            stock += action.stock_ratio
        elif action.action_type == "rights_issue" and action.rights_ratio is not None:
            rights += action.rights_ratio
            if action.rights_issue_price_vnd is not None:
                rights_value += action.rights_issue_price_vnd * action.rights_ratio
                rights_weight += action.rights_ratio

    weighted_price = rights_value / rights_weight if rights_weight > ZERO else None
    return {
        "cash_amount_vnd": cash,
        "stock_ratio": stock,
        "rights_ratio": rights,
        "rights_issue_price_vnd": weighted_price,
    }


def cash_dividend_yield(cash_amount_vnd: Decimal | int | float | str, prev_unadjusted_close_vnd: Decimal | int | float | str) -> Decimal:
    cash = _decimal(cash_amount_vnd)
    previous = _decimal(prev_unadjusted_close_vnd)
    if previous <= ZERO:
        raise ValueError("prev_unadjusted_close_vnd must be positive")
    return cash / previous


def _decimal(value: Decimal | int | float | str | None, default: Decimal | None = None) -> Decimal:
    if value is None:
        if default is not None:
            return default
        raise ValueError("decimal value is required")
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))
