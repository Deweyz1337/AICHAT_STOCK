"""Independent P2-01 pure lease, authority, and accounting acceptance tests."""

from __future__ import annotations

import unittest
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext
from zoneinfo import ZoneInfo

from ai_chat.application.research.execution import reconcile_costs, validate_execution_lease
from ai_chat.domain.research_contracts import (
    ResearchAnswerState,
    ResearchBudget,
    ResearchContractError,
    ResearchPlan,
    ResearchRunSnapshot,
    ResearchRunState,
    ResearchStep,
    ResearchUsage,
)
from ai_chat.domain.research_execution import (
    ResearchAttemptCost,
    ResearchAuthority,
    ResearchCostReconciliation,
    ResearchExecutionLease,
    ResearchReservation,
)


HASH = "a" * 64
OTHER_HASH = "b" * 64
NOW = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)
INTERNAL_CURRENCY = "internal_credit"
INTERNAL_POLICY = "r4-internal-credit-simulation/v1"


def run_state(value: str) -> ResearchRunState:
    return ResearchRunState(value)


def answer_state(value: str) -> ResearchAnswerState:
    return ResearchAnswerState(value)


def make_budget(**overrides: object) -> ResearchBudget:
    fields: dict[str, object] = {
        "policy_version": "r4-internal-hard-caps/v1",
        "max_steps": 2,
        "max_tool_calls": 1,
        "max_search_calls": 0,
        "max_llm_calls": 1,
        "max_input_tokens": 100,
        "max_output_tokens": 50,
        "deadline": NOW + timedelta(hours=1),
        "finalization_llm_calls": 1,
        "finalization_input_tokens": 100,
        "finalization_output_tokens": 50,
    }
    fields.update(overrides)
    return ResearchBudget(**fields)  # type: ignore[arg-type]


def make_plan(*, budget: ResearchBudget | None = None, request_hash: str = HASH, version: int = 1) -> ResearchPlan:
    budget = budget or make_budget()
    retrieve = ResearchStep(
        step_id="retrieve",
        kind="retrieve",
        obligation_ids=("root-1",),
        depends_on=(),
        allocation=ResearchUsage(tool_calls=1),
    )
    finalize = ResearchStep(
        step_id="finalize",
        kind="finalize",
        obligation_ids=("root-1",),
        depends_on=("retrieve",),
        allocation=ResearchUsage(
            llm_calls=budget.finalization_llm_calls,
            input_tokens=budget.finalization_input_tokens,
            output_tokens=budget.finalization_output_tokens,
        ),
    )
    return ResearchPlan(
        plan_id="plan-1",
        version=version,
        request_hash=request_hash,
        policy_version="r4-internal-hard-caps/v1",
        budget=budget,
        root_obligation_ids=("root-1",),
        steps=(retrieve, finalize),
        unmet_obligations=(),
    )


def make_run(
    state: str = "running",
    *,
    request_hash: str = HASH,
    plan_version: int = 1,
    cancellation_epoch: int = 0,
    cancel_requested: bool = False,
) -> ResearchRunSnapshot:
    return ResearchRunSnapshot(
        run_id="run-1",
        request_hash=request_hash,
        plan_version=plan_version,
        state=run_state(state),
        cancellation_epoch=cancellation_epoch,
        cancel_requested=cancel_requested,
        answer_state=answer_state("full") if state == "completed" else None,
    )


def make_authority(**overrides: object) -> ResearchAuthority:
    fields: dict[str, object] = {
        "tenant_id": "tenant-1",
        "principal_id": "principal-1",
        "authorization_epoch": 0,
        "policy_epoch": 0,
        "allowed": True,
    }
    fields.update(overrides)
    return ResearchAuthority(**fields)  # type: ignore[arg-type]


def make_lease(**overrides: object) -> ResearchExecutionLease:
    fields: dict[str, object] = {
        "run_id": "run-1",
        "request_hash": HASH,
        "plan_version": 1,
        "tenant_id": "tenant-1",
        "principal_id": "principal-1",
        "lease_epoch": 1,
        "authorization_epoch": 0,
        "policy_epoch": 0,
        "cancellation_epoch": 0,
        "valid_until": NOW + timedelta(minutes=30),
    }
    fields.update(overrides)
    return ResearchExecutionLease(**fields)  # type: ignore[arg-type]


def make_reservation(amount: object = "10.000000", **overrides: object) -> ResearchReservation:
    if type(amount) is str:
        amount = Decimal(amount)
    fields: dict[str, object] = {
        "reservation_id": "reservation-1",
        "run_id": "run-1",
        "amount": amount,
        "currency": INTERNAL_CURRENCY,
        "policy_version": INTERNAL_POLICY,
    }
    fields.update(overrides)
    return ResearchReservation(**fields)  # type: ignore[arg-type]


def make_attempt(
    attempt_id: str = "attempt-1",
    *,
    allowance: object = "1.000000",
    outcome: str = "confirmed",
    actual_cost: Decimal | None = Decimal("0.500000"),
) -> ResearchAttemptCost:
    if type(allowance) is str:
        allowance = Decimal(allowance)
    return ResearchAttemptCost(
        attempt_id=attempt_id,
        allowance=allowance,  # type: ignore[arg-type]
        outcome=outcome,
        actual_cost=actual_cost,
    )


class ResearchExecutionLeaseTests(unittest.TestCase):
    def assertCode(self, expected: str, operation) -> ResearchContractError:
        with self.assertRaises(ResearchContractError) as caught:
            operation()
        self.assertEqual(expected, caught.exception.code)
        return caught.exception

    def validate(
        self,
        *,
        lease: ResearchExecutionLease | None = None,
        run: ResearchRunSnapshot | None = None,
        plan: ResearchPlan | None = None,
        authority: ResearchAuthority | None = None,
        now: datetime = NOW,
        current_lease_epoch: int = 1,
        operation: str = "paid_io",
    ) -> None:
        validate_execution_lease(
            lease or make_lease(),
            run or make_run(),
            plan or make_plan(),
            authority or make_authority(),
            now=now,
            current_lease_epoch=current_lease_epoch,
            operation=operation,
        )

    def test_all_operations_accept_only_their_documented_run_stages(self) -> None:
        self.validate(operation="paid_io", run=make_run("running"))
        self.validate(operation="admit_evidence", run=make_run("running"))
        self.validate(operation="resume", run=make_run("queued"))
        self.validate(operation="resume", run=make_run("running"))
        self.validate(operation="publish", run=make_run("publishing"))

        for operation, allowed_states in (
            ("paid_io", {"running"}),
            ("admit_evidence", {"running"}),
            ("resume", {"queued", "running"}),
            ("publish", {"publishing"}),
        ):
            for invalid_state in {"accepted", "budget_reserved", "validating", "publishing", "completed", "failed", "cancelled", "expired", "queued", "running"} - allowed_states:
                with self.subTest(operation=operation, run_state=invalid_state):
                    code = "terminal_run" if invalid_state in {"completed", "failed", "cancelled", "expired"} else "invalid_transition"
                    self.assertCode(
                        code,
                        lambda operation=operation, invalid_state=invalid_state: self.validate(
                            operation=operation,
                            run=make_run(invalid_state),
                        ),
                    )

    def test_run_plan_and_lease_identity_fields_are_bound_together(self) -> None:
        mismatched_leases = (
            make_lease(run_id="run-other"),
            make_lease(request_hash=OTHER_HASH),
            make_lease(plan_version=2),
        )
        for lease in mismatched_leases:
            with self.subTest(lease=lease):
                self.assertCode("lease_mismatch", lambda lease=lease: self.validate(lease=lease))

        self.assertCode(
            "lease_mismatch",
            lambda: self.validate(run=make_run(request_hash=OTHER_HASH)),
        )
        self.assertCode(
            "lease_mismatch",
            lambda: self.validate(run=make_run(plan_version=2)),
        )
        other_plan = make_plan(request_hash=OTHER_HASH)
        self.assertCode("lease_mismatch", lambda: self.validate(plan=other_plan))

    def test_current_owner_authorization_and_policy_epochs_must_match(self) -> None:
        for lease in (
            make_lease(tenant_id="tenant-other"),
            make_lease(principal_id="principal-other"),
            make_lease(authorization_epoch=1),
            make_lease(policy_epoch=1),
        ):
            with self.subTest(lease=lease):
                self.assertCode("authorization_changed", lambda lease=lease: self.validate(lease=lease))

        for authority in (
            make_authority(allowed=False),
            make_authority(tenant_id="tenant-other"),
            make_authority(principal_id="principal-other"),
            make_authority(authorization_epoch=1),
            make_authority(policy_epoch=1),
        ):
            with self.subTest(authority=authority):
                self.assertCode("authorization_changed", lambda authority=authority: self.validate(authority=authority))

    def test_lease_and_cancellation_epochs_fence_replaced_workers(self) -> None:
        self.assertCode(
            "stale_lease",
            lambda: self.validate(current_lease_epoch=2),
        )
        self.assertCode(
            "stale_lease",
            lambda: self.validate(lease=make_lease(lease_epoch=2), current_lease_epoch=1),
        )
        self.assertCode(
            "stale_cancellation_epoch",
            lambda: self.validate(lease=make_lease(cancellation_epoch=1)),
        )

        cancelled = make_run(cancellation_epoch=1, cancel_requested=True)
        self.assertCode(
            "cancellation_requested",
            lambda: self.validate(lease=make_lease(cancellation_epoch=1), run=cancelled),
        )
        self.assertCode(
            "terminal_run",
            lambda: self.validate(run=make_run("completed")),
        )

    def test_lease_expiry_and_plan_deadline_boundaries_are_exact(self) -> None:
        lease = make_lease(valid_until=NOW + timedelta(minutes=30))
        plan = make_plan(budget=make_budget(deadline=NOW + timedelta(minutes=30)))
        self.validate(lease=lease, plan=plan, now=NOW + timedelta(minutes=1))

        self.assertCode(
            "lease_expired",
            lambda: self.validate(lease=lease, now=lease.valid_until),
        )
        self.assertCode(
            "deadline_exceeded",
            lambda: self.validate(
                lease=make_lease(valid_until=NOW + timedelta(hours=1)),
                plan=make_plan(budget=make_budget(deadline=NOW + timedelta(hours=1))),
                now=NOW + timedelta(hours=1),
            ),
        )
        self.assertCode(
            "invalid_execution",
            lambda: self.validate(
                lease=make_lease(valid_until=NOW + timedelta(hours=2)),
                plan=make_plan(budget=make_budget(deadline=NOW + timedelta(hours=1))),
            ),
        )

        new_york = ZoneInfo("America/New_York")
        fold_expiry = datetime(2026, 11, 1, 1, 45, tzinfo=new_york, fold=0)
        fold_late_now = datetime(2026, 11, 1, 1, 15, tzinfo=new_york, fold=1)
        after_fold_deadline = datetime(2026, 11, 1, 4, 0, tzinfo=new_york)
        fold_plan = make_plan(budget=make_budget(deadline=after_fold_deadline))
        self.assertCode(
            "lease_expired",
            lambda: self.validate(
                lease=make_lease(valid_until=fold_expiry),
                plan=fold_plan,
                now=fold_late_now,
            ),
        )

    def test_invalid_types_and_utc_underflow_are_domain_errors(self) -> None:
        with self.assertRaises(ResearchContractError):
            validate_execution_lease(
                object(),  # type: ignore[arg-type]
                make_run(),
                make_plan(),
                make_authority(),
                now=NOW,
                current_lease_epoch=1,
                operation="paid_io",
            )
        with self.assertRaises(ResearchContractError):
            self.validate(now=datetime(2026, 10, 5, 12, 0))
        for bad_epoch in (0, -1, True, 1.5):
            with self.subTest(current_lease_epoch=bad_epoch):
                with self.assertRaises(ResearchContractError):
                    self.validate(current_lease_epoch=bad_epoch)  # type: ignore[arg-type]
        with self.assertRaises(ResearchContractError):
            self.validate(operation="unknown")

        underflow = datetime(1, 1, 1, 0, 0, tzinfo=timezone(timedelta(hours=1)))
        with self.assertRaises(ResearchContractError):
            self.validate(lease=make_lease(valid_until=underflow))
        with self.assertRaises(ResearchContractError):
            self.validate(now=underflow)

    def test_authority_and_lease_records_validate_strict_fields_and_are_frozen(self) -> None:
        for fields in (
            {"tenant_id": " "},
            {"principal_id": " principal "},
            {"authorization_epoch": True},
            {"policy_epoch": -1},
            {"allowed": 1},
        ):
            with self.subTest(fields=fields):
                with self.assertRaises(ResearchContractError):
                    make_authority(**fields)

        for fields in (
            {"run_id": " "},
            {"request_hash": "A" * 64},
            {"plan_version": True},
            {"lease_epoch": 0},
            {"authorization_epoch": -1},
            {"policy_epoch": False},
            {"cancellation_epoch": -1},
            {"valid_until": datetime(2026, 10, 5, 12, 0)},
        ):
            with self.subTest(fields=fields):
                with self.assertRaises(ResearchContractError):
                    make_lease(**fields)

        with self.assertRaises(FrozenInstanceError):
            make_authority().allowed = False  # type: ignore[misc]


class ResearchMoneyRecordTests(unittest.TestCase):
    def assertCode(self, expected: str, operation) -> ResearchContractError:
        with self.assertRaises(ResearchContractError) as caught:
            operation()
        self.assertEqual(expected, caught.exception.code)
        return caught.exception

    def test_reservation_requires_positive_bounded_exact_decimal_and_simulation_labels(self) -> None:
        self.assertEqual(Decimal("1000000000000"), make_reservation("1000000000000").amount)
        for amount in (
            Decimal("0"),
            Decimal("-0.000001"),
            Decimal("NaN"),
            Decimal("Infinity"),
            Decimal("1000000000000.000001"),
            Decimal("0.0000001"),
            1.0,
            1,
            True,
        ):
            with self.subTest(amount=amount):
                self.assertCode("invalid_cost", lambda amount=amount: make_reservation(amount=amount))
        self.assertCode("invalid_cost", lambda: make_reservation(currency="USD"))
        self.assertCode("invalid_cost", lambda: make_reservation(policy_version="real-pricing/v1"))
        with self.assertRaises(ResearchContractError):
            ResearchReservation(
                reservation_id="reservation-1",
                run_id="run-1",
                amount="1.000000",  # type: ignore[arg-type]
            )
        with self.assertRaises(FrozenInstanceError):
            make_reservation().amount = Decimal("1")  # type: ignore[misc]

    def test_provider_attempt_outcome_controls_explicit_cost_resolution(self) -> None:
        not_sent = make_attempt(outcome="not_sent", actual_cost=Decimal("0"))
        self.assertEqual(Decimal("0"), not_sent.actual_cost)
        confirmed_zero = make_attempt(outcome="confirmed", actual_cost=Decimal("0"))
        self.assertEqual(Decimal("0"), confirmed_zero.actual_cost)
        self.assertIsNone(make_attempt(outcome="in_flight", actual_cost=None).actual_cost)
        self.assertIsNone(make_attempt(outcome="unknown", actual_cost=None).actual_cost)

        invalid = (
            {"outcome": "not_sent", "actual_cost": None},
            {"outcome": "not_sent", "actual_cost": Decimal("0.000001")},
            {"outcome": "in_flight", "actual_cost": Decimal("0")},
            {"outcome": "unknown", "actual_cost": Decimal("0")},
            {"outcome": "confirmed", "actual_cost": None},
            {"outcome": "confirmed", "actual_cost": Decimal("1.000001")},
            {"outcome": "provider_maybe_succeeded", "actual_cost": None},
        )
        for fields in invalid:
            with self.subTest(fields=fields):
                self.assertCode("invalid_cost", lambda fields=fields: make_attempt(**fields))  # type: ignore[arg-type]

        for amount in (
            1.0,
            Decimal("NaN"),
            Decimal("Infinity"),
            Decimal("-0.000001"),
            Decimal("0.0000001"),
            Decimal("1000000000000.000001"),
            True,
        ):
            with self.subTest(actual_cost=amount):
                self.assertCode(
                    "invalid_cost",
                    lambda amount=amount: make_attempt(actual_cost=amount),  # type: ignore[arg-type]
                )

        for amount in (Decimal("0"), Decimal("1.0000001"), 1.0, 1, True):
            with self.subTest(allowance=amount):
                self.assertCode(
                    "invalid_cost",
                    lambda amount=amount: make_attempt(allowance=amount),
                )

    def test_reconciliation_counts_confirmed_charge_and_holds_unresolved_allowances(self) -> None:
        reservation = make_reservation("10.000000")
        attempts = (
            make_attempt("confirmed-1", allowance="2.000000", outcome="confirmed", actual_cost=Decimal("0.750000")),
            make_attempt("not-sent-1", allowance="1.000000", outcome="not_sent", actual_cost=Decimal("0")),
            make_attempt("unknown-1", allowance="3.000000", outcome="unknown", actual_cost=None),
            make_attempt("flight-1", allowance="1.500000", outcome="in_flight", actual_cost=None),
        )
        result = reconcile_costs(reservation, attempts, attempt_set_closed=True)
        self.assertEqual(Decimal("0.750000"), result.confirmed_charge)
        self.assertEqual(Decimal("4.500000"), result.pending_hold)
        self.assertFalse(result.settlement_ready)
        self.assertIsNone(result.refundable_amount)

        unknown_only = reconcile_costs(
            make_reservation("1.000000"),
            (make_attempt("unknown-only", allowance="0.300000", outcome="unknown", actual_cost=None),),
            attempt_set_closed=True,
        )
        self.assertEqual(Decimal("0"), unknown_only.confirmed_charge)
        self.assertEqual(Decimal("0.300000"), unknown_only.pending_hold)
        self.assertFalse(unknown_only.settlement_ready)
        self.assertIsNone(unknown_only.refundable_amount)

    def test_only_closed_fully_resolved_attempt_sets_can_refund_unspent_allowance(self) -> None:
        reservation = make_reservation("3.000000")
        resolved = (
            make_attempt("confirmed-a", allowance="1.000000", outcome="confirmed", actual_cost=Decimal("0.400000")),
            make_attempt("confirmed-b", allowance="0.500000", outcome="confirmed", actual_cost=Decimal("0.250000")),
            make_attempt("not-sent", allowance="0.500000", outcome="not_sent", actual_cost=Decimal("0")),
        )

        open_set = reconcile_costs(reservation, resolved, attempt_set_closed=False)
        self.assertFalse(open_set.settlement_ready)
        self.assertIsNone(open_set.refundable_amount)
        self.assertEqual(Decimal("0.650000"), open_set.confirmed_charge)

        closed_set = reconcile_costs(reservation, resolved, attempt_set_closed=True)
        self.assertTrue(closed_set.settlement_ready)
        self.assertEqual(Decimal("0"), closed_set.pending_hold)
        self.assertEqual(Decimal("2.350000"), closed_set.refundable_amount)

        empty_closed = reconcile_costs(make_reservation("1.000000"), (), attempt_set_closed=True)
        self.assertTrue(empty_closed.settlement_ready)
        self.assertEqual(Decimal("1.000000"), empty_closed.refundable_amount)

    def test_reconciliation_rejects_mutable_duplicate_over_reserved_and_129_attempt_inputs(self) -> None:
        reservation = make_reservation("1.000000")
        self.assertCode(
            "invalid_cost",
            lambda: reconcile_costs(reservation, [], attempt_set_closed=True),  # type: ignore[arg-type]
        )
        self.assertCode(
            "invalid_cost",
            lambda: reconcile_costs(reservation, (object(),), attempt_set_closed=True),  # type: ignore[arg-type]
        )
        self.assertCode(
            "invalid_cost",
            lambda: reconcile_costs(reservation, (), attempt_set_closed=1),  # type: ignore[arg-type]
        )

        duplicate = make_attempt("same-id", allowance="0.100000", outcome="unknown", actual_cost=None)
        self.assertCode(
            "duplicate_attempt",
            lambda: reconcile_costs(reservation, (duplicate, duplicate), attempt_set_closed=False),
        )

        self.assertCode(
            "reservation_exceeded",
            lambda: reconcile_costs(
                reservation,
                (
                    make_attempt("over-a", allowance="0.600000", outcome="unknown", actual_cost=None),
                    make_attempt("over-b", allowance="0.600000", outcome="unknown", actual_cost=None),
                ),
                attempt_set_closed=False,
            ),
        )

        max_count = tuple(
            make_attempt(
                f"attempt-{index:03d}",
                allowance="0.000001",
                outcome="not_sent",
                actual_cost=Decimal("0"),
            )
            for index in range(128)
        )
        self.assertTrue(reconcile_costs(reservation, max_count, attempt_set_closed=True).settlement_ready)
        too_many = (*max_count, make_attempt("attempt-128", allowance="0.000001", outcome="not_sent", actual_cost=Decimal("0")))
        self.assertCode(
            "invalid_cost",
            lambda: reconcile_costs(reservation, too_many, attempt_set_closed=True),
        )

    def test_money_arithmetic_is_exact_with_a_low_global_decimal_precision(self) -> None:
        reservation = make_reservation("3.000000")
        attempts = (
            make_attempt("six-a", allowance="0.700000", outcome="confirmed", actual_cost=Decimal("0.123456")),
            make_attempt("six-b", allowance="0.600000", outcome="confirmed", actual_cost=Decimal("0.333333")),
            make_attempt("six-c", allowance="0.500000", outcome="not_sent", actual_cost=Decimal("0")),
        )

        with localcontext() as context:
            context.prec = 2
            result = reconcile_costs(reservation, attempts, attempt_set_closed=True)
        self.assertEqual(Decimal("0.456789"), result.confirmed_charge)
        self.assertEqual(Decimal("0"), result.pending_hold)
        self.assertEqual(Decimal("2.543211"), result.refundable_amount)

    def test_cost_reconciliation_record_enforces_ready_and_unready_shapes(self) -> None:
        self.assertCode(
            "invalid_cost",
            lambda: ResearchCostReconciliation(
                reservation_id="reservation-1",
                confirmed_charge=Decimal("0"),
                pending_hold=Decimal("0.000001"),
                refundable_amount=Decimal("1"),
                settlement_ready=True,
            ),
        )
        self.assertCode(
            "invalid_cost",
            lambda: ResearchCostReconciliation(
                reservation_id="reservation-1",
                confirmed_charge=Decimal("0"),
                pending_hold=Decimal("0"),
                refundable_amount=Decimal("0"),
                settlement_ready=False,
            ),
        )
        self.assertCode(
            "invalid_cost",
            lambda: ResearchCostReconciliation(
                reservation_id="reservation-1",
                confirmed_charge=Decimal("0"),
                pending_hold=Decimal("0"),
                refundable_amount=None,
                settlement_ready=1,  # type: ignore[arg-type]
            ),
        )
        for field_name, invalid in (
            ("confirmed_charge", 0.0),
            ("pending_hold", Decimal("0.0000001")),
            ("refundable_amount", Decimal("NaN")),
        ):
            values: dict[str, object] = {
                "reservation_id": "reservation-1",
                "confirmed_charge": Decimal("0"),
                "pending_hold": Decimal("0"),
                "refundable_amount": None,
                "settlement_ready": False,
            }
            values[field_name] = invalid
            with self.subTest(field=field_name, invalid=invalid):
                self.assertCode("invalid_cost", lambda values=values: ResearchCostReconciliation(**values))  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
