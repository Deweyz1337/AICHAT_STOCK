"""Hard-cap accounting for the isolated R4 internal budget policy."""

from __future__ import annotations

from datetime import datetime, timezone

from ...domain.research_contracts import (
    ResearchBudget,
    ResearchUsage,
    _aware_datetime,
    _bool,
    _fail,
    _require,
)


def charge_usage(
    budget: ResearchBudget,
    used: ResearchUsage,
    delta: ResearchUsage,
    *,
    now: datetime,
    finalizing: bool = False,
) -> ResearchUsage:
    """Add planned usage while preserving the finalization reserve.

    The reserve is included in the total budget. Finalization may use that
    protected portion, but cannot perform evidence-producing tool or search
    calls.
    """

    _require(type(budget) is ResearchBudget, "invalid_field", "budget must be ResearchBudget")
    _require(type(used) is ResearchUsage, "invalid_field", "used must be ResearchUsage")
    _require(type(delta) is ResearchUsage, "invalid_field", "delta must be ResearchUsage")
    _aware_datetime(now, "now")
    _bool(finalizing, "finalizing")
    if now.astimezone(timezone.utc) >= budget.deadline.astimezone(timezone.utc):
        _fail("deadline_exceeded", "research budget deadline has passed")
    if finalizing and (delta.tool_calls != 0 or delta.search_calls != 0):
        _fail("finalization_tools_forbidden", "finalization cannot produce evidence with tools or search")

    combined = ResearchUsage(
        tool_calls=used.tool_calls + delta.tool_calls,
        search_calls=used.search_calls + delta.search_calls,
        llm_calls=used.llm_calls + delta.llm_calls,
        input_tokens=used.input_tokens + delta.input_tokens,
        output_tokens=used.output_tokens + delta.output_tokens,
    )

    if (
        combined.tool_calls > budget.max_tool_calls
        or combined.search_calls > budget.max_search_calls
        or combined.llm_calls > budget.max_llm_calls
        or combined.input_tokens > budget.max_input_tokens
        or combined.output_tokens > budget.max_output_tokens
    ):
        _fail("budget_exceeded", "research usage exceeds a hard budget cap")

    if not finalizing and (
        combined.llm_calls > budget.max_llm_calls - budget.finalization_llm_calls
        or combined.input_tokens > budget.max_input_tokens - budget.finalization_input_tokens
        or combined.output_tokens > budget.max_output_tokens - budget.finalization_output_tokens
    ):
        _fail("finalization_reserve", "usage would consume the protected finalization reserve")

    return combined
