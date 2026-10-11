"""Validation guards for untrusted in-memory research checkpoint records."""

from __future__ import annotations

from datetime import datetime, timezone

from ...domain.research_contracts import (
    _TERMINAL_STATES,
    ResearchBudget,
    ResearchCheckpoint,
    ResearchPlan,
    ResearchRunSnapshot,
    _aware_datetime,
    _fail,
    _require,
)
from ...domain.research_prepared_job import ResearchPreparedPlan


def validate_checkpoint(
    checkpoint: ResearchCheckpoint,
    run: ResearchRunSnapshot,
    plan: ResearchPlan,
    *,
    now: datetime,
) -> None:
    """Reject stale, mismatched or incomplete checkpoint snapshots."""

    _require(type(checkpoint) is ResearchCheckpoint,
             "invalid_checkpoint", "checkpoint must be ResearchCheckpoint")
    _require(type(run) is ResearchRunSnapshot,
             "invalid_checkpoint", "run must be ResearchRunSnapshot")
    _require(
        type(plan) in {ResearchPlan, ResearchPreparedPlan},
        "invalid_checkpoint",
        "plan must be a known research plan version",
    )
    _aware_datetime(now, "now", "invalid_checkpoint")

    if (
        checkpoint.run_id != run.run_id
        or checkpoint.request_hash != run.request_hash
        or checkpoint.plan_version != run.plan_version
        or checkpoint.cancellation_epoch != run.cancellation_epoch
        or run.request_hash != plan.request_hash
        or run.plan_version != plan.version
    ):
        _fail("checkpoint_mismatch", "checkpoint, run and plan identities do not match")
    if run.state in _TERMINAL_STATES:
        _fail("terminal_run", "terminal research run cannot resume from a checkpoint")
    if run.cancel_requested:
        _fail("cancellation_requested", "cancel-requested research run cannot resume")
    if now.astimezone(timezone.utc) >= plan.budget.deadline.astimezone(timezone.utc):
        _fail("deadline_exceeded", "checkpoint deadline has passed")

    step_by_id = {step.step_id: step for step in plan.steps}
    completed = set(checkpoint.completed_step_ids)
    unknown = completed - set(step_by_id)
    if unknown:
        _fail("checkpoint_unknown_step", "checkpoint contains an unknown completed step")
    for step_id in completed:
        if not set(step_by_id[step_id].depends_on).issubset(completed):
            _fail("checkpoint_dependencies", "completed checkpoint steps must include all dependencies")

    usage = checkpoint.usage
    budget: ResearchBudget = plan.budget
    if (
        usage.tool_calls > budget.max_tool_calls
        or usage.search_calls > budget.max_search_calls
        or usage.llm_calls > budget.max_llm_calls
        or usage.input_tokens > budget.max_input_tokens
        or usage.output_tokens > budget.max_output_tokens
    ):
        _fail("budget_exceeded", "checkpoint usage exceeds a hard budget cap")

    finalizer = next(step for step in plan.steps if step.kind == "finalize")
    finalization_completed = finalizer.step_id in completed
    if not finalization_completed and (
        usage.llm_calls > budget.max_llm_calls - budget.finalization_llm_calls
        or usage.input_tokens > budget.max_input_tokens - budget.finalization_input_tokens
        or usage.output_tokens > budget.max_output_tokens - budget.finalization_output_tokens
    ):
        _fail("finalization_reserve", "checkpoint usage does not preserve the finalization reserve")
