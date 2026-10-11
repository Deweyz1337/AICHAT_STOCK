"""Pure authority, lease and cost records for bounded research execution.

These values validate their local shape only. They do not prove that a lease
was committed, that a source is currently authorized, or that settlement was
applied to a ledger.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Context, Decimal, DecimalException, ROUND_DOWN, localcontext

from .research_contracts import ResearchContractError


_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_INTERNAL_CURRENCY = "internal_credit"
_INTERNAL_POLICY = "r4-internal-credit-simulation/v1"
_ATTEMPT_OUTCOMES = frozenset({"not_sent", "in_flight", "confirmed", "unknown"})
_MAX_AMOUNT = Decimal("1000000000000")
_MONEY_QUANTUM = Decimal("0.000001")
_MONEY_PRECISION = 32


def _fail(code: str, message: str) -> None:
    raise ResearchContractError(code, message)


def _identifier(value: object, field_name: str, code: str) -> None:
    if type(value) is not str:
        _fail(code, f"{field_name} must be a string")
    if not value.strip():
        _fail(code, f"{field_name} must not be blank")
    if value != value.strip():
        _fail(code, f"{field_name} must not have surrounding whitespace")
    if len(value) > 128:
        _fail(code, f"{field_name} must be at most 128 characters")


def _hash(value: object, field_name: str, code: str) -> None:
    if type(value) is not str or _HASH_RE.fullmatch(value) is None:
        _fail(code, f"{field_name} must be 64 lowercase hexadecimal characters")


def _integer(value: object, field_name: str, *, minimum: int, code: str) -> None:
    if type(value) is not int:
        _fail(code, f"{field_name} must be an integer")
    if value < minimum:
        _fail(code, f"{field_name} must be at least {minimum}")


def _aware_datetime(value: object, field_name: str, code: str) -> None:
    if type(value) is not datetime:
        _fail(code, f"{field_name} must be a datetime")
    try:
        offset = value.utcoffset()
    except (TypeError, ValueError, OverflowError) as exc:
        raise ResearchContractError(code, f"{field_name} must have a valid UTC offset") from exc
    if offset is None:
        _fail(code, f"{field_name} must be timezone-aware")


def _money(value: object, field_name: str, *, strictly_positive: bool, code: str) -> None:
    if type(value) is not Decimal:
        _fail(code, f"{field_name} must be a Decimal")
    if not value.is_finite():
        _fail(code, f"{field_name} must be finite")
    if value > _MAX_AMOUNT:
        _fail(code, f"{field_name} cannot exceed {_MAX_AMOUNT} internal credits")
    if strictly_positive and value <= 0:
        _fail(code, f"{field_name} must be positive")
    if not strictly_positive and value < 0:
        _fail(code, f"{field_name} must be nonnegative")
    try:
        with localcontext(Context(prec=_MONEY_PRECISION, rounding=ROUND_DOWN, Emin=-999, Emax=999)):
            quantized = value.quantize(_MONEY_QUANTUM)
    except DecimalException as exc:
        raise ResearchContractError(code, f"{field_name} is outside the supported decimal precision") from exc
    if quantized != value:
        _fail(code, f"{field_name} must be exactly representable in millionths")


@dataclass(frozen=True)
class ResearchAuthority:
    """Current server-derived owner and authorization epochs for a run."""

    tenant_id: str
    principal_id: str
    authorization_epoch: int
    policy_epoch: int
    allowed: bool

    def __post_init__(self) -> None:
        code = "invalid_execution"
        _identifier(self.tenant_id, "tenant_id", code)
        _identifier(self.principal_id, "principal_id", code)
        _integer(self.authorization_epoch, "authorization_epoch", minimum=0, code=code)
        _integer(self.policy_epoch, "policy_epoch", minimum=0, code=code)
        if type(self.allowed) is not bool:
            _fail(code, "allowed must be a boolean")


@dataclass(frozen=True)
class ResearchExecutionLease:
    """A description of a lease token; it is not proof of durable acquisition."""

    run_id: str
    request_hash: str
    plan_version: int
    tenant_id: str
    principal_id: str
    lease_epoch: int
    authorization_epoch: int
    policy_epoch: int
    cancellation_epoch: int
    valid_until: datetime

    def __post_init__(self) -> None:
        code = "invalid_execution"
        _identifier(self.run_id, "run_id", code)
        _hash(self.request_hash, "request_hash", code)
        _integer(self.plan_version, "plan_version", minimum=1, code=code)
        _identifier(self.tenant_id, "tenant_id", code)
        _identifier(self.principal_id, "principal_id", code)
        _integer(self.lease_epoch, "lease_epoch", minimum=1, code=code)
        _integer(self.authorization_epoch, "authorization_epoch", minimum=0, code=code)
        _integer(self.policy_epoch, "policy_epoch", minimum=0, code=code)
        _integer(self.cancellation_epoch, "cancellation_epoch", minimum=0, code=code)
        _aware_datetime(self.valid_until, "valid_until", code)


@dataclass(frozen=True)
class ResearchReservation:
    """A bounded internal simulation allowance, not an applied debit."""

    reservation_id: str
    run_id: str
    amount: Decimal
    currency: str = _INTERNAL_CURRENCY
    policy_version: str = _INTERNAL_POLICY

    def __post_init__(self) -> None:
        code = "invalid_cost"
        _identifier(self.reservation_id, "reservation_id", code)
        _identifier(self.run_id, "run_id", code)
        _money(self.amount, "amount", strictly_positive=True, code=code)
        if type(self.currency) is not str or self.currency != _INTERNAL_CURRENCY:
            _fail(code, f"currency must be {_INTERNAL_CURRENCY!r}")
        if type(self.policy_version) is not str or self.policy_version != _INTERNAL_POLICY:
            _fail(code, f"policy_version must be {_INTERNAL_POLICY!r}")


@dataclass(frozen=True)
class ResearchAttemptCost:
    """Cost resolution for one provider attempt, separate from token usage."""

    attempt_id: str
    allowance: Decimal
    outcome: str
    actual_cost: Decimal | None = None

    def __post_init__(self) -> None:
        code = "invalid_cost"
        _identifier(self.attempt_id, "attempt_id", code)
        _money(self.allowance, "allowance", strictly_positive=True, code=code)
        if type(self.outcome) is not str or self.outcome not in _ATTEMPT_OUTCOMES:
            _fail(code, "outcome must be not_sent, in_flight, confirmed or unknown")

        if self.outcome == "not_sent":
            _money(self.actual_cost, "actual_cost", strictly_positive=False, code=code)
            if self.actual_cost != Decimal("0"):
                _fail(code, "not_sent requires an explicit Decimal zero actual_cost")
        elif self.outcome == "confirmed":
            _money(self.actual_cost, "actual_cost", strictly_positive=False, code=code)
            if self.actual_cost > self.allowance:
                _fail(code, "confirmed actual_cost cannot exceed allowance")
        elif self.actual_cost is not None:
            _fail(code, f"{self.outcome} requires actual_cost=None")


@dataclass(frozen=True)
class ResearchCostReconciliation:
    """A pure cost calculation, not a durable settlement or refund event."""

    reservation_id: str
    confirmed_charge: Decimal
    pending_hold: Decimal
    refundable_amount: Decimal | None
    settlement_ready: bool

    def __post_init__(self) -> None:
        code = "invalid_cost"
        _identifier(self.reservation_id, "reservation_id", code)
        _money(self.confirmed_charge, "confirmed_charge", strictly_positive=False, code=code)
        _money(self.pending_hold, "pending_hold", strictly_positive=False, code=code)
        if self.refundable_amount is not None:
            _money(self.refundable_amount, "refundable_amount", strictly_positive=False, code=code)
        if type(self.settlement_ready) is not bool:
            _fail(code, "settlement_ready must be a boolean")
        if self.settlement_ready:
            if self.pending_hold != Decimal("0") or self.refundable_amount is None:
                _fail(code, "ready settlement requires zero pending_hold and a refund amount")
        elif self.refundable_amount is not None:
            _fail(code, "unready settlement cannot include a refund amount")
