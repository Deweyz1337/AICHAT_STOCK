"""Pure run transition and cancellation guards for R4."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

from ...domain.research_contracts import (
    ResearchAnswerState,
    ResearchBudget,
    ResearchRunSnapshot,
    ResearchRunState,
    _TERMINAL_STATES,
    _aware_datetime,
    _enum,
    _fail,
    _integer,
    _require,
)


_NORMAL_NEXT = {
    ResearchRunState.ACCEPTED: ResearchRunState.BUDGET_RESERVED,
    ResearchRunState.BUDGET_RESERVED: ResearchRunState.QUEUED,
    ResearchRunState.QUEUED: ResearchRunState.RUNNING,
    ResearchRunState.RUNNING: ResearchRunState.VALIDATING,
    ResearchRunState.VALIDATING: ResearchRunState.PUBLISHING,
    ResearchRunState.PUBLISHING: ResearchRunState.COMPLETED,
}
_CANCELLATION_TERMINALS = frozenset({
    ResearchRunState.CANCELLED,
    ResearchRunState.FAILED,
    ResearchRunState.EXPIRED,
})


def request_cancellation(run: ResearchRunSnapshot) -> ResearchRunSnapshot:
    """Request cancellation once, incrementing the fencing epoch once."""

    _require(type(run) is ResearchRunSnapshot, "invalid_field", "run must be ResearchRunSnapshot")
    if run.state in _TERMINAL_STATES:
        _fail("terminal_run", "terminal research run cannot be cancelled")
    if run.cancel_requested:
        return run
    return replace(run, cancellation_epoch=run.cancellation_epoch + 1, cancel_requested=True)


def advance_run(
    run: ResearchRunSnapshot,
    target: ResearchRunState,
    *,
    budget: ResearchBudget,
    now: datetime,
    expected_cancellation_epoch: int,
    answer_state: ResearchAnswerState | None = None,
) -> ResearchRunSnapshot:
    """Apply one allowed in-memory run transition.

    This is a local policy guard; it does not provide database fencing or
    prove that evidence has been accepted.
    """

    _require(type(run) is ResearchRunSnapshot, "invalid_field", "run must be ResearchRunSnapshot")
    _enum(target, ResearchRunState, "target", "invalid_transition")
    _require(type(budget) is ResearchBudget, "invalid_field", "budget must be ResearchBudget")
    _aware_datetime(now, "now")
    _integer(expected_cancellation_epoch, "expected_cancellation_epoch", minimum=0)
    if answer_state is not None:
        _enum(answer_state, ResearchAnswerState, "answer_state", "invalid_transition")

    if run.state in _TERMINAL_STATES:
        _fail("terminal_run", "terminal research run cannot transition")
    if expected_cancellation_epoch != run.cancellation_epoch:
        _fail("stale_cancellation_epoch", "cancellation epoch is stale")
    if (
        now.astimezone(timezone.utc) >= budget.deadline.astimezone(timezone.utc)
        and target is not ResearchRunState.EXPIRED
    ):
        _fail("deadline_exceeded", "only expiry may advance a run at or after its deadline")
    if run.cancel_requested and target not in _CANCELLATION_TERMINALS:
        _fail("cancellation_requested", "cancel-requested run may only cancel, fail or expire")

    if target is ResearchRunState.COMPLETED:
        _require(answer_state is not None, "invalid_transition", "completed run requires answer_state")
    else:
        _require(answer_state is None, "invalid_transition", "only completed run may carry answer_state")

    allowed = target in _CANCELLATION_TERMINALS or _NORMAL_NEXT.get(run.state) is target
    _require(allowed, "invalid_transition", f"transition {run.state.value} -> {target.value} is not allowed")
    return replace(run, state=target, answer_state=answer_state)
