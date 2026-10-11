"""Independent lifecycle, plan, budget, and checkpoint policy tests for R4."""

from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from ai_chat.application.research.budget import charge_usage
from ai_chat.application.research.checkpoints import validate_checkpoint
from ai_chat.application.research.lifecycle import advance_run, request_cancellation
from ai_chat.domain.research_contracts import (
    ResearchAnswerState,
    ResearchBudget,
    ResearchCheckpoint,
    ResearchContractError,
    ResearchGap,
    ResearchPlan,
    ResearchRequest,
    ResearchRunSnapshot,
    ResearchRunState,
    ResearchStep,
    ResearchUsage,
)


HASH = "a" * 64
NOW = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)


def state(value: str) -> ResearchRunState:
    return ResearchRunState(value)


def answer(value: str) -> ResearchAnswerState:
    return ResearchAnswerState(value)


def make_budget(**overrides: object) -> ResearchBudget:
    fields: dict[str, object] = {
        "policy_version": "r4-internal-hard-caps/v1",
        "max_steps": 4,
        "max_tool_calls": 2,
        "max_search_calls": 1,
        "max_llm_calls": 2,
        "max_input_tokens": 200,
        "max_output_tokens": 100,
        "deadline": NOW + timedelta(hours=1),
        "finalization_llm_calls": 1,
        "finalization_input_tokens": 80,
        "finalization_output_tokens": 40,
    }
    fields.update(overrides)
    return ResearchBudget(**fields)  # type: ignore[arg-type]


def make_retrieve(*, step_id: str = "retrieve", deps: tuple[str, ...] = (), roots: tuple[str, ...] = ("root-1",), allocation: ResearchUsage | None = None) -> ResearchStep:
    return ResearchStep(
        step_id=step_id,
        kind="retrieve",
        obligation_ids=roots,
        depends_on=deps,
        allocation=allocation or ResearchUsage(tool_calls=1),
    )


def make_finalize(*, step_id: str = "finalize", deps: tuple[str, ...] = ("retrieve",), roots: tuple[str, ...] = ("root-1",), budget: ResearchBudget | None = None) -> ResearchStep:
    budget = budget or make_budget()
    return ResearchStep(
        step_id=step_id,
        kind="finalize",
        obligation_ids=roots,
        depends_on=deps,
        allocation=ResearchUsage(
            llm_calls=budget.finalization_llm_calls,
            input_tokens=budget.finalization_input_tokens,
            output_tokens=budget.finalization_output_tokens,
        ),
    )


def make_plan(
    *,
    budget: ResearchBudget | None = None,
    roots: tuple[str, ...] = ("root-1",),
    steps: tuple[ResearchStep, ...] | None = None,
    gaps: tuple[ResearchGap, ...] = (),
    request_hash: str = HASH,
) -> ResearchPlan:
    budget = budget or make_budget()
    if steps is None:
        steps = (make_retrieve(roots=roots), make_finalize(roots=roots, budget=budget))
    return ResearchPlan(
        plan_id="plan-1",
        version=1,
        request_hash=request_hash,
        policy_version="r4-internal-hard-caps/v1",
        budget=budget,
        root_obligation_ids=roots,
        steps=steps,
        unmet_obligations=gaps,
    )


def make_run(
    state_value: str = "accepted",
    *,
    request_hash: str = HASH,
    plan_version: int = 1,
    cancellation_epoch: int = 0,
    cancel_requested: bool = False,
    answer_state: str | None = None,
) -> ResearchRunSnapshot:
    return ResearchRunSnapshot(
        run_id="run-1",
        request_hash=request_hash,
        plan_version=plan_version,
        state=state(state_value),
        cancellation_epoch=cancellation_epoch,
        cancel_requested=cancel_requested,
        answer_state=answer(answer_state) if answer_state else None,
    )


def make_checkpoint(
    *,
    completed: tuple[str, ...] = (),
    usage: ResearchUsage | None = None,
    run_id: str = "run-1",
    request_hash: str = HASH,
    plan_version: int = 1,
    cancellation_epoch: int = 0,
) -> ResearchCheckpoint:
    return ResearchCheckpoint(
        run_id=run_id,
        request_hash=request_hash,
        plan_version=plan_version,
        cancellation_epoch=cancellation_epoch,
        completed_step_ids=completed,
        usage=usage or ResearchUsage(),
    )


class ResearchPlanPolicyTests(unittest.TestCase):
    def assertPolicyError(self, code: str, operation) -> ResearchContractError:
        with self.assertRaises(ResearchContractError) as caught:
            operation()
        self.assertEqual(code, caught.exception.code)
        return caught.exception

    def test_minimal_retrieve_then_finalize_plan_needs_only_one_llm_call(self) -> None:
        budget = make_budget(
            max_steps=2,
            max_llm_calls=1,
            max_input_tokens=80,
            max_output_tokens=40,
            finalization_llm_calls=1,
            finalization_input_tokens=80,
            finalization_output_tokens=40,
        )
        plan = make_plan(
            budget=budget,
            steps=(make_retrieve(), make_finalize(budget=budget)),
        )
        self.assertEqual(["retrieve", "finalize"], [step.kind for step in plan.steps])
        self.assertEqual(1, budget.max_llm_calls)
        self.assertEqual(1, sum(step.allocation.llm_calls for step in plan.steps))

    def test_plan_rejects_missing_dependencies_cycles_and_work_after_finalizer(self) -> None:
        budget = make_budget()
        finalize = make_finalize(budget=budget)

        missing = make_retrieve(deps=("absent",))
        self.assertPolicyError(
            "invalid_plan",
            lambda: make_plan(steps=(missing, finalize)),
        )

        cycle_retrieve = make_retrieve(deps=("finalize",))
        cycle_finalize = make_finalize(deps=("retrieve",), budget=budget)
        self.assertPolicyError(
            "invalid_plan",
            lambda: make_plan(steps=(cycle_retrieve, cycle_finalize)),
        )

        retrieve_after_finalize = make_retrieve(deps=("finalize",))
        self.assertPolicyError(
            "invalid_plan",
            lambda: make_plan(steps=(finalize, retrieve_after_finalize)),
        )

        disconnected_retrieve = make_retrieve(deps=())
        disconnected_finalize = make_finalize(deps=(), budget=budget)
        self.assertPolicyError(
            "invalid_plan",
            lambda: make_plan(steps=(disconnected_retrieve, disconnected_finalize)),
        )

    def test_every_root_needs_work_or_an_explicit_nonoverlapping_gap(self) -> None:
        budget = make_budget()
        self.assertPolicyError(
            "invalid_plan",
            lambda: make_plan(
                roots=("root-1", "root-2"),
                steps=(
                    make_retrieve(roots=("root-1",)),
                    make_finalize(roots=("root-1", "root-2"), budget=budget),
                ),
            ),
        )

        gap_for_second = ResearchGap(obligation_id="root-2", reason_code="unavailable_source")
        plan = make_plan(
            roots=("root-1", "root-2"),
            steps=(make_retrieve(roots=("root-1",)), make_finalize(roots=("root-1", "root-2"), budget=budget)),
            gaps=(gap_for_second,),
        )
        self.assertEqual((gap_for_second,), plan.unmet_obligations)

        overlapping = ResearchGap(obligation_id="root-1", reason_code="insufficient_evidence")
        self.assertPolicyError(
            "invalid_plan",
            lambda: make_plan(gaps=(overlapping,)),
        )

        unknown_gap = ResearchGap(obligation_id="root-x", reason_code="dependency_error")
        self.assertPolicyError(
            "invalid_plan",
            lambda: make_plan(gaps=(unknown_gap,)),
        )

    def test_plan_allocations_obey_caps_reserve_and_step_kind_rules(self) -> None:
        budget = make_budget(max_tool_calls=1)
        too_many_tools = make_retrieve(allocation=ResearchUsage(tool_calls=2))
        self.assertPolicyError(
            "invalid_plan",
            lambda: make_plan(budget=budget, steps=(too_many_tools, make_finalize(budget=budget))),
        )

        missing_final_reserve = ResearchStep(
            step_id="finalize",
            kind="finalize",
            obligation_ids=("root-1",),
            depends_on=("retrieve",),
            allocation=ResearchUsage(llm_calls=1, input_tokens=1, output_tokens=1),
        )
        self.assertPolicyError(
            "invalid_plan",
            lambda: make_plan(
                budget=budget,
                steps=(make_retrieve(), missing_final_reserve),
            ),
        )

        retrieval_with_llm = make_retrieve(allocation=ResearchUsage(tool_calls=1, llm_calls=1))
        one_call_budget = make_budget(max_llm_calls=1)
        self.assertPolicyError(
            "invalid_plan",
            lambda: make_plan(
                budget=one_call_budget,
                steps=(retrieval_with_llm, make_finalize(budget=budget)),
            ),
        )

        with self.assertRaises(ResearchContractError):
            synthesize_without_llm = ResearchStep(
                step_id="synthesize",
                kind="synthesize",
                obligation_ids=("root-1",),
                depends_on=("retrieve",),
                allocation=ResearchUsage(),
            )

        with self.assertRaises(ResearchContractError):
            ResearchRequest(
                request_id="request-1",
                idempotency_key="idem-1",
                question="question",
                entity_ids=("VCB", "ACB"),
                as_of=date(2026, 10, 5),
                period_start=date(2025, 1, 1),
                period_end=date(2025, 12, 31),
                answer_kind="directional_outlook",
                horizon_months=3,
                locale="vi",
                timezone="Asia/Ho_Chi_Minh",
            )


class ResearchLifecyclePolicyTests(unittest.TestCase):
    def assertPolicyError(self, code: str, operation) -> ResearchContractError:
        with self.assertRaises(ResearchContractError) as caught:
            operation()
        self.assertEqual(code, caught.exception.code)
        return caught.exception

    def advance(self, run: ResearchRunSnapshot, target: str, budget: ResearchBudget, *, now: datetime = NOW, answer_state: str | None = None) -> ResearchRunSnapshot:
        return advance_run(
            run,
            state(target),
            budget=budget,
            now=now,
            expected_cancellation_epoch=run.cancellation_epoch,
            answer_state=answer(answer_state) if answer_state else None,
        )

    def test_normal_run_lifecycle_keeps_answer_state_until_completion(self) -> None:
        budget = make_budget()
        run = make_run()
        for next_state in ("budget_reserved", "queued", "running", "validating", "publishing"):
            run = self.advance(run, next_state, budget)
            self.assertIsNone(run.answer_state)
        run = self.advance(run, "completed", budget, answer_state="partial")
        self.assertEqual(state("completed"), run.state)
        self.assertEqual(answer("partial"), run.answer_state)

    def test_invalid_forward_backward_same_and_terminal_transitions_are_rejected(self) -> None:
        budget = make_budget()
        self.assertPolicyError(
            "invalid_transition",
            lambda: self.advance(make_run("accepted"), "running", budget),
        )
        self.assertPolicyError(
            "invalid_transition",
            lambda: self.advance(make_run("running"), "queued", budget),
        )
        self.assertPolicyError(
            "invalid_transition",
            lambda: self.advance(make_run("queued"), "queued", budget),
        )
        self.assertPolicyError(
            "terminal_run",
            lambda: self.advance(make_run("failed"), "completed", budget),
        )
        self.assertPolicyError(
            "terminal_run",
            lambda: self.advance(make_run("completed", answer_state="full"), "failed", budget),
        )

        for target in ("failed", "cancelled", "expired"):
            with self.subTest(target=target):
                result = self.advance(make_run("accepted"), target, budget)
                self.assertEqual(state(target), result.state)

    def test_complete_ten_by_ten_transition_matrix(self) -> None:
        budget = make_budget()
        ordered = (
            "accepted",
            "budget_reserved",
            "queued",
            "running",
            "validating",
            "publishing",
            "completed",
            "failed",
            "cancelled",
            "expired",
        )
        next_state = {
            "accepted": "budget_reserved",
            "budget_reserved": "queued",
            "queued": "running",
            "running": "validating",
            "validating": "publishing",
            "publishing": "completed",
        }
        terminal = {"completed", "failed", "cancelled", "expired"}
        for source in ordered:
            source_run = make_run(
                source,
                answer_state="full" if source == "completed" else None,
            )
            for target in ordered:
                allowed = source not in terminal and (
                    target in {"failed", "cancelled", "expired"}
                    or next_state.get(source) == target
                )
                with self.subTest(source=source, target=target):
                    if allowed:
                        result = self.advance(
                            source_run,
                            target,
                            budget,
                            answer_state="full" if target == "completed" else None,
                        )
                        self.assertEqual(state(target), result.state)
                    else:
                        code = "terminal_run" if source in terminal else "invalid_transition"
                        self.assertPolicyError(
                            code,
                            lambda source_run=source_run, target=target: self.advance(
                                source_run,
                                target,
                                budget,
                                answer_state="full" if target == "completed" else None,
                            ),
                        )

    def test_cancellation_is_idempotent_and_fences_stale_epochs(self) -> None:
        requested = request_cancellation(make_run("running"))
        self.assertTrue(requested.cancel_requested)
        self.assertEqual(1, requested.cancellation_epoch)
        self.assertEqual(state("running"), requested.state)

        repeated = request_cancellation(requested)
        self.assertEqual(requested, repeated)
        self.assertEqual(1, repeated.cancellation_epoch)

        budget = make_budget()
        self.assertPolicyError(
            "stale_cancellation_epoch",
            lambda: advance_run(
                requested,
                state("cancelled"),
                budget=budget,
                now=NOW,
                expected_cancellation_epoch=0,
            ),
        )
        self.assertPolicyError(
            "cancellation_requested",
            lambda: advance_run(
                requested,
                state("completed"),
                budget=budget,
                now=NOW,
                expected_cancellation_epoch=1,
                answer_state=answer("full"),
            ),
        )
        self.assertEqual(
            state("cancelled"),
            advance_run(
                requested,
                state("cancelled"),
                budget=budget,
                now=NOW,
                expected_cancellation_epoch=1,
            ).state,
        )

        self.assertPolicyError(
            "terminal_run",
            lambda: request_cancellation(make_run("cancelled")),
        )

    def test_deadline_is_exact_and_only_expired_can_advance_at_the_boundary(self) -> None:
        budget = make_budget(deadline=NOW)
        self.assertPolicyError(
            "deadline_exceeded",
            lambda: self.advance(make_run("accepted"), "budget_reserved", budget, now=NOW),
        )
        expired = self.advance(make_run("accepted"), "expired", budget, now=NOW)
        self.assertEqual(state("expired"), expired.state)

        new_york = ZoneInfo("America/New_York")
        fold_deadline = datetime(2026, 11, 1, 1, 45, tzinfo=new_york, fold=0)
        fold_late_now = datetime(2026, 11, 1, 1, 15, tzinfo=new_york, fold=1)
        fold_budget = make_budget(deadline=fold_deadline)
        self.assertPolicyError(
            "deadline_exceeded",
            lambda: self.advance(make_run("accepted"), "budget_reserved", fold_budget, now=fold_late_now),
        )
        self.assertEqual(
            state("expired"),
            self.advance(make_run("accepted"), "expired", fold_budget, now=fold_late_now).state,
        )

        underflow = datetime(1, 1, 1, 0, 0, tzinfo=timezone(timedelta(hours=1)))
        with self.assertRaises(ResearchContractError):
            self.advance(make_run("accepted"), "budget_reserved", make_budget(), now=underflow)

    def test_run_and_answer_states_are_separate_and_direct_values_are_enums(self) -> None:
        with self.assertRaises(ResearchContractError):
            make_run("accepted", answer_state="partial")
        with self.assertRaises(ResearchContractError):
            ResearchRunSnapshot(
                run_id="run-1",
                request_hash=HASH,
                plan_version=1,
                state="accepted",  # type: ignore[arg-type]
                cancellation_epoch=0,
                cancel_requested=False,
                answer_state=None,
            )
        with self.assertRaises(ResearchContractError):
            ResearchRunSnapshot(
                run_id="run-1",
                request_hash=HASH,
                plan_version=1,
                state=state("completed"),
                cancellation_epoch=0,
                cancel_requested=False,
                answer_state="full",  # type: ignore[arg-type]
            )


class ResearchCheckpointPolicyTests(unittest.TestCase):
    def assertPolicyError(self, code: str, operation) -> ResearchContractError:
        with self.assertRaises(ResearchContractError) as caught:
            operation()
        self.assertEqual(code, caught.exception.code)
        return caught.exception

    def test_matching_empty_checkpoint_is_valid(self) -> None:
        plan = make_plan()
        run = make_run("running")
        validate_checkpoint(make_checkpoint(), run, plan, now=NOW)

        with self.assertRaises(ResearchContractError):
            make_checkpoint(completed=["retrieve"])  # type: ignore[arg-type]
        with self.assertRaises(ResearchContractError):
            ResearchCheckpoint(
                run_id="run-1",
                request_hash=HASH,
                plan_version=1,
                cancellation_epoch=0,
                completed_step_ids=(),
                usage={},  # type: ignore[arg-type]
            )

    def test_checkpoint_identity_mismatches_are_rejected(self) -> None:
        run = make_run("running")
        plan = make_plan()
        for checkpoint in (
            make_checkpoint(run_id="run-other"),
            make_checkpoint(request_hash="b" * 64),
            make_checkpoint(plan_version=2),
            make_checkpoint(cancellation_epoch=1),
        ):
            with self.subTest(checkpoint=checkpoint):
                self.assertPolicyError(
                    "checkpoint_mismatch",
                    lambda checkpoint=checkpoint: validate_checkpoint(checkpoint, run, plan, now=NOW),
                )

    def test_checkpoint_requires_known_steps_and_completed_dependencies(self) -> None:
        run = make_run("running")
        plan = make_plan()
        self.assertPolicyError(
            "checkpoint_unknown_step",
            lambda: validate_checkpoint(
                make_checkpoint(completed=("invented-step",)), run, plan, now=NOW
            ),
        )
        self.assertPolicyError(
            "checkpoint_dependencies",
            lambda: validate_checkpoint(
                make_checkpoint(completed=("finalize",)), run, plan, now=NOW
            ),
        )

    def test_checkpoint_rejects_cancelled_terminal_and_expired_runs(self) -> None:
        checkpoint = make_checkpoint()
        plan = make_plan()
        self.assertPolicyError(
            "cancellation_requested",
            lambda: validate_checkpoint(
                make_checkpoint(cancellation_epoch=1),
                make_run("running", cancellation_epoch=1, cancel_requested=True),
                plan,
                now=NOW,
            ),
        )
        self.assertPolicyError(
            "terminal_run",
            lambda: validate_checkpoint(
                checkpoint,
                make_run("failed"),
                plan,
                now=NOW,
            ),
        )
        self.assertPolicyError(
            "deadline_exceeded",
            lambda: validate_checkpoint(
                checkpoint,
                make_run("running"),
                make_plan(budget=make_budget(deadline=NOW)),
                now=NOW,
            ),
        )

        new_york = ZoneInfo("America/New_York")
        fold_deadline = datetime(2026, 11, 1, 1, 45, tzinfo=new_york, fold=0)
        fold_late_now = datetime(2026, 11, 1, 1, 15, tzinfo=new_york, fold=1)
        self.assertPolicyError(
            "deadline_exceeded",
            lambda: validate_checkpoint(
                checkpoint,
                make_run("running"),
                make_plan(budget=make_budget(deadline=fold_deadline)),
                now=fold_late_now,
            ),
        )

        underflow = datetime(1, 1, 1, 0, 0, tzinfo=timezone(timedelta(hours=1)))
        with self.assertRaises(ResearchContractError):
            validate_checkpoint(
                checkpoint,
                make_run("running"),
                plan,
                now=underflow,
            )

    def test_checkpoint_usage_respects_budget_and_protected_finalization_reserve(self) -> None:
        budget = make_budget(
            max_llm_calls=1,
            max_input_tokens=100,
            max_output_tokens=50,
            finalization_llm_calls=1,
            finalization_input_tokens=80,
            finalization_output_tokens=40,
        )
        plan = make_plan(budget=budget)
        run = make_run("running")

        self.assertPolicyError(
            "budget_exceeded",
            lambda: validate_checkpoint(
                make_checkpoint(usage=ResearchUsage(tool_calls=3)), run, plan, now=NOW
            ),
        )
        self.assertPolicyError(
            "finalization_reserve",
            lambda: validate_checkpoint(
                make_checkpoint(completed=("retrieve",), usage=ResearchUsage(llm_calls=1)),
                run,
                plan,
                now=NOW,
            ),
        )

        finalized = make_checkpoint(
            completed=("retrieve", "finalize"),
            usage=ResearchUsage(tool_calls=1, llm_calls=1, input_tokens=80, output_tokens=40),
        )
        validate_checkpoint(finalized, make_run("publishing"), plan, now=NOW)


if __name__ == "__main__":
    unittest.main()
