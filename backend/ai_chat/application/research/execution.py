"""Pure lease fencing and cost reconciliation guards for R4 execution."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import ROUND_DOWN, Context, Decimal, localcontext

from ...domain.research_contracts import (
    ResearchContractError,
    ResearchPlan,
    ResearchRunSnapshot,
    ResearchRunState,
)
from ...domain.research_execution import (
    ResearchAttemptCost,
    ResearchAuthority,
    ResearchCostReconciliation,
    ResearchExecutionLease,
    ResearchReservation,
)
from ...domain.research_prepared_job import ResearchPreparedPlan

_LEASE_OPERATIONS = frozenset({"paid_io", "admit_evidence", "resume", "publish"})
_TERMINAL_STATES = frozenset({
    ResearchRunState.COMPLETED,
    ResearchRunState.FAILED,
    ResearchRunState.CANCELLED,
    ResearchRunState.EXPIRED,
})
_MAX_ATTEMPTS = 128
_MONEY_PRECISION = 32
_MAX_AMOUNT = Decimal("1000000000000")


def _fail(code: str, message: str) -> None:
    raise ResearchContractError(code, message)


def _aware_datetime(value: object, field_name: str) -> None:
    if type(value) is not datetime:
        _fail("invalid_execution", f"{field_name} must be a datetime")
    try:
        offset = value.utcoffset()
    except (TypeError, ValueError, OverflowError) as exc:
        raise ResearchContractError("invalid_execution", f"{field_name} must have a valid UTC offset") from exc
    if offset is None:
        _fail("invalid_execution", f"{field_name} must be timezone-aware")


def _utc(value: datetime, field_name: str) -> datetime:
    try:
        return value.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ResearchContractError("invalid_execution", f"{field_name} must have a valid UTC instant") from exc


def validate_execution_lease(
    lease: ResearchExecutionLease,
    run: ResearchRunSnapshot,
    plan: ResearchPlan,
    authority: ResearchAuthority,
    *,
    now: datetime,
    current_lease_epoch: int,
    operation: str,
) -> None:
    """Validate a lease against current pure snapshots for one operation.

    This guard does not establish that a lease was acquired or renewed with a
    database compare-and-swap, and it does not prove source or publication
    authorization.
    """

    if type(lease) is not ResearchExecutionLease:
        _fail("invalid_execution", "lease must be ResearchExecutionLease")
    if type(run) is not ResearchRunSnapshot:
        _fail("invalid_execution", "run must be ResearchRunSnapshot")
    if type(plan) not in {ResearchPlan, ResearchPreparedPlan}:
        _fail("invalid_execution", "plan must be a known research plan version")
    if type(authority) is not ResearchAuthority:
        _fail("invalid_execution", "authority must be ResearchAuthority")

    _aware_datetime(now, "now")
    if type(current_lease_epoch) is not int or current_lease_epoch <= 0:
        _fail("invalid_execution", "current_lease_epoch must be a positive integer")
    if type(operation) is not str or operation not in _LEASE_OPERATIONS:
        _fail("invalid_execution", "operation must be paid_io, admit_evidence, resume or publish")

    # Compare instants in UTC so repeated local wall-clock times at a DST fold
    # cannot make an expired lease appear current.
    now_utc = _utc(now, "now")
    lease_until_utc = _utc(lease.valid_until, "valid_until")
    deadline_utc = _utc(plan.budget.deadline, "plan.budget.deadline")

    if lease.run_id != run.run_id \
            or lease.request_hash != run.request_hash \
            or run.request_hash != plan.request_hash \
            or lease.plan_version != run.plan_version \
            or run.plan_version != plan.version:
        _fail("lease_mismatch", "lease identity does not match the run and plan")

    if not authority.allowed \
            or lease.tenant_id != authority.tenant_id \
            or lease.principal_id != authority.principal_id \
            or lease.authorization_epoch != authority.authorization_epoch \
            or lease.policy_epoch != authority.policy_epoch:
        _fail("authorization_changed", "current authority does not match the lease")

    if lease.lease_epoch != current_lease_epoch:
        _fail("stale_lease", "lease has been replaced")

    if run.state in _TERMINAL_STATES:
        _fail("terminal_run", "terminal research run cannot execute")
    if run.cancel_requested:
        _fail("cancellation_requested", "cancel-requested run cannot perform this operation")
    if lease.cancellation_epoch != run.cancellation_epoch:
        _fail("stale_cancellation_epoch", "lease cancellation epoch is stale")

    if lease_until_utc > deadline_utc:
        _fail("invalid_execution", "lease cannot remain valid beyond the plan deadline")
    if now_utc >= deadline_utc:
        _fail("deadline_exceeded", "research plan deadline has passed")
    if now_utc >= lease_until_utc:
        _fail("lease_expired", "execution lease has expired")

    if operation in {"paid_io", "admit_evidence"}:
        allowed_states = {ResearchRunState.RUNNING}
    elif operation == "resume":
        allowed_states = {ResearchRunState.QUEUED, ResearchRunState.RUNNING}
    else:
        allowed_states = {ResearchRunState.PUBLISHING}
    if run.state not in allowed_states:
        _fail("invalid_transition", f"run state {run.state.value} does not allow {operation}")


def reconcile_costs(
    reservation: ResearchReservation,
    attempts: tuple[ResearchAttemptCost, ...],
    *,
    attempt_set_closed: bool,
) -> ResearchCostReconciliation:
    """Calculate confirmed charges, unresolved holds and a safe refund amount."""

    if type(reservation) is not ResearchReservation:
        _fail("invalid_cost", "reservation must be ResearchReservation")
    if type(attempts) is not tuple:
        _fail("invalid_cost", "attempts must be an immutable tuple")
    if type(attempt_set_closed) is not bool:
        _fail("invalid_cost", "attempt_set_closed must be a boolean")
    if len(attempts) > _MAX_ATTEMPTS:
        _fail("invalid_cost", f"at most {_MAX_ATTEMPTS} attempts may be reconciled")
    if any(type(attempt) is not ResearchAttemptCost for attempt in attempts):
        _fail("invalid_cost", "attempts must contain ResearchAttemptCost values")

    attempt_ids = tuple(attempt.attempt_id for attempt in attempts)
    if len(set(attempt_ids)) != len(attempt_ids):
        _fail("duplicate_attempt", "attempt ids must be unique")

    # Every validated amount is bounded by 1e12 and has at most six meaningful
    # fractional digits. A 32-digit local context is ample for the bounded
    # 128-attempt sums and does not inherit the caller's Decimal context.
    with localcontext(Context(prec=_MONEY_PRECISION, rounding=ROUND_DOWN, Emin=-999, Emax=999)):
        allowance_total = sum((attempt.allowance for attempt in attempts), Decimal("0"))
        if allowance_total > reservation.amount:
            _fail("reservation_exceeded", "attempt allowances exceed the reservation")

        confirmed_charge = sum(
            (
                attempt.actual_cost
                for attempt in attempts
                if attempt.outcome in {"not_sent", "confirmed"}
            ),
            Decimal("0"),
        )
        pending_hold = sum(
            (
                attempt.allowance
                for attempt in attempts
                if attempt.outcome in {"in_flight", "unknown"}
            ),
            Decimal("0"),
        )

        settlement_ready = attempt_set_closed and pending_hold == 0
        refundable_amount = reservation.amount - confirmed_charge if settlement_ready else None

    return ResearchCostReconciliation(
        reservation_id=reservation.reservation_id,
        confirmed_charge=confirmed_charge,
        pending_hold=pending_hold,
        refundable_amount=refundable_amount,
        settlement_ready=settlement_ready,
    )
