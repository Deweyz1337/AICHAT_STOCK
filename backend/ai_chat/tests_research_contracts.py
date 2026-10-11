"""Independent contract acceptance tests for the R4 pure research foundation."""

from __future__ import annotations

import json
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from jsonschema import Draft202012Validator, FormatChecker, ValidationError

from ai_chat.application.research.budget import charge_usage
from ai_chat.domain.research_contracts import (
    ResearchBudget,
    ResearchContractError,
    ResearchGap,
    ResearchPlan,
    ResearchRequest,
    ResearchCheckpoint,
    ResearchRunSnapshot,
    ResearchStep,
    ResearchUsage,
    canonical_request_hash,
    check_request_identity,
)


ROOT = Path(__file__).resolve().parents[2]
CONTRACT_DIR = ROOT / "contracts" / "ai_chat" / "research" / "v1"
SCHEMA_PATH = CONTRACT_DIR / "research_contracts.schema.json"
VALID_FIXTURE_PATH = CONTRACT_DIR / "fixtures" / "valid_foundation.json"
INVALID_FIXTURE_PATH = CONTRACT_DIR / "fixtures" / "invalid_foundation.json"
HASH_A = "a" * 64
HASH_B = "b" * 64
NOW = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)


def make_request(**overrides: object) -> ResearchRequest:
    fields: dict[str, object] = {
        "request_id": "request-001",
        "idempotency_key": "idem-001",
        "question": "Summarize the reported revenue for the selected period.",
        "entity_ids": ("VCB",),
        "as_of": date(2026, 10, 5),
        "period_start": date(2025, 1, 1),
        "period_end": date(2025, 12, 31),
        "answer_kind": "factual_memo",
        "horizon_months": None,
        "locale": "vi",
        "timezone": "Asia/Ho_Chi_Minh",
    }
    fields.update(overrides)
    return ResearchRequest(**fields)  # type: ignore[arg-type]


def make_budget(**overrides: object) -> ResearchBudget:
    fields: dict[str, object] = {
        "policy_version": "r4-internal-hard-caps/v1",
        "max_steps": 8,
        "max_tool_calls": 4,
        "max_search_calls": 2,
        "max_llm_calls": 3,
        "max_input_tokens": 1000,
        "max_output_tokens": 500,
        "deadline": NOW + timedelta(hours=2),
        "finalization_llm_calls": 1,
        "finalization_input_tokens": 100,
        "finalization_output_tokens": 50,
    }
    fields.update(overrides)
    return ResearchBudget(**fields)  # type: ignore[arg-type]


class ResearchContractValidationTests(unittest.TestCase):
    def assertContractError(self, operation, code: str | None = None) -> ResearchContractError:
        with self.assertRaises(ResearchContractError) as caught:
            operation()
        if code is not None:
            self.assertEqual(code, caught.exception.code)
        return caught.exception

    def test_request_scope_horizon_and_period_semantics(self) -> None:
        with self.assertRaises(ResearchContractError):
            make_request(period_end=date(2026, 10, 6))
        with self.assertRaises(ResearchContractError):
            make_request(period_start=date(2026, 1, 1), period_end=date(2025, 12, 31))
        with self.assertRaises(ResearchContractError):
            make_request(answer_kind="factual_memo", horizon_months=6)
        with self.assertRaises(ResearchContractError):
            make_request(answer_kind="directional_outlook", horizon_months=None)
        with self.assertRaises(ResearchContractError):
            make_request(answer_kind="directional_outlook", horizon_months=6, entity_ids=("VCB", "ACB"))
        with self.assertRaises(ResearchContractError):
            make_request(answer_kind="directional_outlook", horizon_months=25)

        scoped = make_request(answer_kind="directional_outlook", horizon_months=24)
        self.assertEqual("directional_outlook", scoped.answer_kind)
        self.assertEqual(24, scoped.horizon_months)

    def test_request_identity_ignores_request_ids_and_entity_order_only(self) -> None:
        original = make_request(entity_ids=("VCB", "ACB"))
        reordered = make_request(
            request_id="request-002",
            idempotency_key="idem-002",
            entity_ids=("ACB", "VCB"),
        )
        self.assertEqual(canonical_request_hash(original), canonical_request_hash(reordered))
        self.assertEqual("duplicate", check_request_identity(canonical_request_hash(original), reordered))

        changed_question = make_request(question="Use a different question.")
        with self.assertRaises(ResearchContractError) as caught:
            check_request_identity(canonical_request_hash(original), changed_question)
        self.assertEqual("request_conflict", caught.exception.code)

        changed_period = make_request(period_start=date(2025, 2, 1))
        with self.assertRaises(ResearchContractError) as caught_period:
            check_request_identity(canonical_request_hash(original), changed_period)
        self.assertEqual("request_conflict", caught_period.exception.code)

    def test_every_other_request_scope_field_remains_semantic_identity(self) -> None:
        original = make_request()
        variants = {
            "question": make_request(question="A different question."),
            "entity identity": make_request(entity_ids=("ACB",)),
            "as_of": make_request(as_of=date(2026, 10, 6)),
            "period start": make_request(period_start=date(2025, 2, 1)),
            "period end": make_request(period_end=date(2025, 11, 30)),
            "answer kind and horizon": make_request(
                answer_kind="directional_outlook", horizon_months=6
            ),
            "locale": make_request(locale="en"),
            "timezone": make_request(timezone="UTC"),
        }
        for field_name, variant in variants.items():
            with self.subTest(field=field_name):
                self.assertNotEqual(canonical_request_hash(original), canonical_request_hash(variant))
                with self.assertRaises(ResearchContractError) as caught:
                    check_request_identity(canonical_request_hash(original), variant)
                self.assertEqual("request_conflict", caught.exception.code)

    def test_budget_bounds_and_usage_reserve(self) -> None:
        with self.assertRaises(ResearchContractError):
            make_budget(max_steps=0)
        with self.assertRaises(ResearchContractError):
            make_budget(max_llm_calls=True)
        with self.assertRaises(ResearchContractError):
            make_budget(max_tool_calls=-1)
        with self.assertRaises(ResearchContractError):
            make_budget(finalization_llm_calls=4)
        with self.assertRaises(ResearchContractError):
            make_budget(policy_version="unapproved-policy/v9")

        budget = make_budget(
            max_llm_calls=2,
            max_input_tokens=200,
            max_output_tokens=100,
            finalization_llm_calls=1,
            finalization_input_tokens=100,
            finalization_output_tokens=50,
        )
        empty = ResearchUsage()
        first_stage = ResearchUsage(llm_calls=1, input_tokens=80, output_tokens=40)
        self.assertEqual(first_stage, charge_usage(budget, empty, first_stage, now=NOW))

        reserve_breach = ResearchUsage(llm_calls=2)
        with self.assertRaises(ResearchContractError) as caught:
            charge_usage(budget, empty, reserve_breach, now=NOW)
        self.assertEqual("finalization_reserve", caught.exception.code)

        cap_breach = ResearchUsage(llm_calls=3)
        with self.assertRaises(ResearchContractError) as caught_cap:
            charge_usage(budget, empty, cap_breach, now=NOW)
        self.assertEqual("budget_exceeded", caught_cap.exception.code)

        with self.assertRaises(ResearchContractError) as caught_deadline:
            charge_usage(budget, empty, ResearchUsage(), now=budget.deadline)
        self.assertEqual("deadline_exceeded", caught_deadline.exception.code)

        new_york = ZoneInfo("America/New_York")
        fold_deadline = datetime(2026, 11, 1, 1, 45, tzinfo=new_york, fold=0)
        fold_late_now = datetime(2026, 11, 1, 1, 15, tzinfo=new_york, fold=1)
        fold_budget = make_budget(deadline=fold_deadline)
        with self.assertRaises(ResearchContractError) as caught_fold:
            charge_usage(fold_budget, empty, ResearchUsage(), now=fold_late_now)
        self.assertEqual("deadline_exceeded", caught_fold.exception.code)

        with self.assertRaises(ResearchContractError) as caught_final_tools:
            charge_usage(
                budget,
                empty,
                ResearchUsage(tool_calls=1),
                now=NOW,
                finalizing=True,
            )
        self.assertEqual("finalization_tools_forbidden", caught_final_tools.exception.code)

        final_usage = ResearchUsage(llm_calls=1, input_tokens=100, output_tokens=50)
        self.assertEqual(final_usage, charge_usage(budget, empty, final_usage, now=NOW, finalizing=True))

    def test_aware_datetimes_outside_utc_range_raise_domain_errors(self) -> None:
        underflow = datetime(1, 1, 1, 0, 0, tzinfo=timezone(timedelta(hours=1)))
        budget = make_budget()
        with self.assertRaises(ResearchContractError):
            charge_usage(budget, ResearchUsage(), ResearchUsage(), now=underflow)

    def test_usage_and_budget_counts_are_strict_integers(self) -> None:
        for value in (True, -1, 1.5, "1"):
            with self.subTest(value=value):
                with self.assertRaises(ResearchContractError):
                    ResearchUsage(tool_calls=value)  # type: ignore[arg-type]
        with self.assertRaises(ResearchContractError):
            make_budget(max_input_tokens=1.0)

    def test_direct_constructors_require_domain_collections_dates_and_nested_types(self) -> None:
        with self.assertRaises(ResearchContractError):
            make_request(entity_ids=["VCB"])  # type: ignore[arg-type]
        with self.assertRaises(ResearchContractError):
            make_request(as_of=datetime(2026, 10, 5, tzinfo=timezone.utc))
        with self.assertRaises(ResearchContractError):
            make_request(entity_ids=("VCB", "VCB"))
        with self.assertRaises(ResearchContractError):
            make_request(entity_ids=("VCB", {"unhashable": "member"}))
        with self.assertRaises(ResearchContractError):
            make_request(entity_ids=("VCB", 2, "VCB"))
        with self.assertRaises(ResearchContractError):
            make_request(request_id=" request-001 ")
        with self.assertRaises(ResearchContractError):
            make_budget(deadline=datetime(2026, 10, 5, 12, 0))

        budget = make_budget()
        with self.assertRaises(ResearchContractError):
            ResearchStep(
                step_id="retrieve",
                kind="retrieve",
                obligation_ids=("root-1",),
                depends_on=(),
                allocation={},  # type: ignore[arg-type]
            )
        with self.assertRaises(ResearchContractError):
            ResearchStep(
                step_id="retrieve",
                kind="retrieve",
                obligation_ids=(),
                depends_on=(),
                allocation=ResearchUsage(),
            )
        with self.assertRaises(ResearchContractError):
            ResearchPlan(
                plan_id="plan-1",
                version=1,
                request_hash=HASH_A,
                policy_version="r4-internal-hard-caps/v1",
                budget={},  # type: ignore[arg-type]
                root_obligation_ids=("root-1",),
                steps=(),
                unmet_obligations=(),
            )
        with self.assertRaises(ResearchContractError):
            ResearchGap(obligation_id="root-1", reason_code="invented_reason")

    def test_wire_parsers_reject_unknown_missing_wrong_version_and_invalid_values(self) -> None:
        valid_request = make_request().to_dict()
        with self.assertRaises(ResearchContractError):
            ResearchRequest.from_dict({**valid_request, "surprise": 1})
        missing_question = dict(valid_request)
        missing_question.pop("question")
        with self.assertRaises(ResearchContractError):
            ResearchRequest.from_dict(missing_question)
        with self.assertRaises(ResearchContractError):
            ResearchRequest.from_dict({**valid_request, "schema_version": "research-request/v2"})

        for malformed in (
            {**valid_request, "entity_ids": "VCB"},
            {**valid_request, "entity_ids": ["VCB", 2]},
            {**valid_request, "entity_ids": ["VCB", {"nested": "object"}]},
            {**valid_request, "as_of": "2026-02-30"},
            {**valid_request, "as_of": "20261005"},
            {**valid_request, "period_end": "2025-12-31T00:00:00Z"},
        ):
            with self.subTest(malformed=malformed):
                with self.assertRaises(ResearchContractError):
                    ResearchRequest.from_dict(malformed)

        parsed = ResearchRequest.from_dict(valid_request)
        self.assertIsInstance(parsed.entity_ids, tuple)

        valid_budget = make_budget().to_dict()
        for malformed_budget in (
            {**valid_budget, "max_steps": True},
            {**valid_budget, "max_steps": 1.5},
            {**valid_budget, "max_tool_calls": -1},
            {**valid_budget, "unknown": "field"},
        ):
            with self.subTest(malformed_budget=malformed_budget):
                with self.assertRaises(ResearchContractError):
                    ResearchBudget.from_dict(malformed_budget)

        with self.assertRaises(ResearchContractError) as caught:
            ResearchBudget.from_dict({**valid_budget, "deadline": "2026-10-05T12:00:00"})
        self.assertIn(caught.exception.code, {"invalid_budget", "invalid_field", "invalid_shape"})

        for malformed_deadline in (
            "20261005T120000+07:00",
            "2026-10-05 12:00:00+07:00",
            "2026-10-05T12:00:00+0700",
            "2026-10-05T12:00:00+07:00:00",
            "2026-10-05T12:00:00.1234567Z",
        ):
            with self.subTest(deadline=malformed_deadline):
                with self.assertRaises(ResearchContractError):
                    ResearchBudget.from_dict({**valid_budget, "deadline": malformed_deadline})

        valid_plan = {
            "schema_version": "research-plan/v1",
            "plan_id": "plan-1",
            "version": 1,
            "request_hash": HASH_A,
            "policy_version": "r4-internal-hard-caps/v1",
            "budget": make_budget().to_dict(),
            "root_obligation_ids": ["root-1"],
            "steps": [
                {
                    "step_id": "retrieve",
                    "kind": "retrieve",
                    "obligation_ids": ["root-1"],
                    "depends_on": [],
                    "allocation": {
                        "tool_calls": 1,
                        "search_calls": 0,
                        "llm_calls": 0,
                        "input_tokens": 0,
                        "output_tokens": 0,
                    },
                },
                {
                    "step_id": "finalize",
                    "kind": "finalize",
                    "obligation_ids": ["root-1"],
                    "depends_on": ["retrieve"],
                    "allocation": {
                        "tool_calls": 0,
                        "search_calls": 0,
                        "llm_calls": 1,
                        "input_tokens": 100,
                        "output_tokens": 50,
                    },
                },
            ],
            "unmet_obligations": [],
        }
        self.assertIsInstance(ResearchPlan.from_dict(valid_plan).steps, tuple)
        for malformed_plan in (
            {**valid_plan, "schema_version": "research-plan/v2"},
            {key: value for key, value in valid_plan.items() if key != "steps"},
            {
                **valid_plan,
                "steps": [
                    {**valid_plan["steps"][0], "allocation": {**valid_plan["steps"][0]["allocation"], "unknown": 0}},
                    valid_plan["steps"][1],
                ],
            },
            {
                **valid_plan,
                "steps": [
                    {**valid_plan["steps"][0], "obligation_ids": ["root-1", {"bad": "member"}]},
                    valid_plan["steps"][1],
                ],
            },
        ):
            with self.subTest(malformed_plan=malformed_plan):
                with self.assertRaises(ResearchContractError):
                    ResearchPlan.from_dict(malformed_plan)

        valid_run = {
            "schema_version": "research-run/v1",
            "run_id": "run-1",
            "request_hash": HASH_A,
            "plan_version": 1,
            "state": "accepted",
            "cancellation_epoch": 0,
            "cancel_requested": False,
            "answer_state": None,
        }
        self.assertEqual("accepted", ResearchRunSnapshot.from_dict(valid_run).state.value)
        for malformed_run in (
            {**valid_run, "schema_version": "research-run/v2"},
            {**valid_run, "cancellation_epoch": True},
            {key: value for key, value in valid_run.items() if key != "cancel_requested"},
        ):
            with self.subTest(malformed_run=malformed_run):
                with self.assertRaises(ResearchContractError):
                    ResearchRunSnapshot.from_dict(malformed_run)

        valid_checkpoint = {
            "schema_version": "research-checkpoint/v1",
            "run_id": "run-1",
            "request_hash": HASH_A,
            "plan_version": 1,
            "cancellation_epoch": 0,
            "completed_step_ids": [],
            "usage": {"tool_calls": 0, "search_calls": 0, "llm_calls": 0, "input_tokens": 0, "output_tokens": 0},
        }
        self.assertIsInstance(ResearchCheckpoint.from_dict(valid_checkpoint).completed_step_ids, tuple)
        for malformed_checkpoint in (
            {**valid_checkpoint, "schema_version": "research-checkpoint/v2"},
            {**valid_checkpoint, "usage": {**valid_checkpoint["usage"], "unknown": 0}},
            {key: value for key, value in valid_checkpoint.items() if key != "usage"},
        ):
            with self.subTest(malformed_checkpoint=malformed_checkpoint):
                with self.assertRaises(ResearchContractError):
                    ResearchCheckpoint.from_dict(malformed_checkpoint)

    def test_aware_wire_datetimes_accept_rfc3339_offsets_and_serialize_as_utc(self) -> None:
        wire = make_budget(deadline=datetime(2026, 10, 5, 19, 0, tzinfo=timezone(timedelta(hours=7)))).to_dict()
        parsed_offset = ResearchBudget.from_dict(wire)
        self.assertEqual("2026-10-05T12:00:00Z", parsed_offset.to_dict()["deadline"])

        for deadline in (
            "2026-10-05T12:00:00Z",
            "2026-10-05t12:00:00z",
            "2026-10-05T12:00:00.123456+00:00",
        ):
            with self.subTest(deadline=deadline):
                parsed = ResearchBudget.from_dict({**wire, "deadline": deadline})
                self.assertEqual(timezone.utc, parsed.deadline.tzinfo)


class ResearchSchemaParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(cls.schema)
        cls.validator = Draft202012Validator(cls.schema, format_checker=FormatChecker())
        cls.valid_bundle = json.loads(VALID_FIXTURE_PATH.read_text(encoding="utf-8"))
        cls.invalid_catalog = json.loads(INVALID_FIXTURE_PATH.read_text(encoding="utf-8"))

    def _validate_invalid_catalog(self) -> None:
        catalog_schema = {
            "$schema": self.schema["$schema"],
            "$id": self.schema["$id"],
            "$defs": self.schema["$defs"],
            "$ref": "#/$defs/invalid_foundation_catalog",
        }
        Draft202012Validator(
            catalog_schema,
            format_checker=FormatChecker(),
        ).validate(self.invalid_catalog)

    def test_schema_is_draft_2020_12_and_valid_fixture_has_all_contract_shapes(self) -> None:
        self.validator.validate(self.valid_bundle)

        request = ResearchRequest.from_dict(self.valid_bundle["request"])
        budget = ResearchBudget.from_dict(self.valid_bundle["budget"])
        plan = ResearchPlan.from_dict(self.valid_bundle["plan"])
        run = ResearchRunSnapshot.from_dict(self.valid_bundle["run"])
        checkpoint = ResearchCheckpoint.from_dict(self.valid_bundle["checkpoint"])

        self.assertEqual(self.valid_bundle["request"], request.to_dict())
        self.assertEqual(self.valid_bundle["budget"], budget.to_dict())
        self.assertEqual(self.valid_bundle["plan"], plan.to_dict())
        self.assertEqual(self.valid_bundle["run"], run.to_dict())
        self.assertEqual(self.valid_bundle["checkpoint"], checkpoint.to_dict())
        self.assertEqual(budget.to_dict(), plan.budget.to_dict())
        canonical_hash = canonical_request_hash(request)
        self.assertEqual(canonical_hash, plan.request_hash)
        self.assertEqual(canonical_hash, run.request_hash)
        self.assertEqual(canonical_hash, checkpoint.request_hash)
        from ai_chat.application.research.checkpoints import validate_checkpoint

        validate_checkpoint(checkpoint, run, plan, now=NOW)

        with_nested_unknown = json.loads(json.dumps(self.valid_bundle))
        with_nested_unknown["plan"]["steps"][0]["allocation"]["unreviewed"] = 0
        with self.assertRaises(ValidationError):
            self.validator.validate(with_nested_unknown)

        for value in (
            request.to_dict(),
            budget.to_dict(),
            plan.to_dict(),
            run.to_dict(),
            checkpoint.to_dict(),
        ):
            self.validator.validate(value)

    def test_invalid_fixture_catalog_distinguishes_wire_shape_from_domain_policy(self) -> None:
        self._validate_invalid_catalog()
        parsers = {
            "request": ResearchRequest.from_dict,
            "budget": ResearchBudget.from_dict,
            "plan": ResearchPlan.from_dict,
        }
        parsers.update(
            {
                "run": ResearchRunSnapshot.from_dict,
                "checkpoint": ResearchCheckpoint.from_dict,
            }
        )

        stable_ids = [case["stable_id"] for case in self.invalid_catalog["cases"]]
        self.assertEqual(len(stable_ids), len(set(stable_ids)))
        for case in self.invalid_catalog["cases"]:
            with self.subTest(case=case["stable_id"]):
                if case["schema_valid"]:
                    self.validator.validate(case["payload"])
                    with self.assertRaises(ResearchContractError) as caught:
                        parsers[case["contract_type"]](case["payload"])
                    self.assertEqual(case["expected_domain_error"], caught.exception.code)
                else:
                    with self.assertRaises(ValidationError):
                        self.validator.validate(case["payload"])

    def test_format_checker_rejects_invalid_calendar_dates_and_naive_datetimes(self) -> None:
        bad_date = json.loads(json.dumps(self.valid_bundle))
        bad_date["request"]["as_of"] = "2026-02-30"
        with self.assertRaises(ValidationError):
            self.validator.validate(bad_date)

        naive_deadline = json.loads(json.dumps(self.valid_bundle))
        naive_deadline["budget"]["deadline"] = "2026-10-05T12:00:00"
        with self.assertRaises(ValidationError):
            self.validator.validate(naive_deadline)

        for malformed_deadline in (
            "20261005T120000+07:00",
            "2026-10-05 12:00:00+07:00",
            "2026-10-05T12:00:00+0700",
            "2026-10-05T12:00:00+07:00:00",
            "2026-10-05T12:00:00.1234567Z",
        ):
            with self.subTest(deadline=malformed_deadline):
                bad = json.loads(json.dumps(self.valid_bundle))
                bad["budget"]["deadline"] = malformed_deadline
                with self.assertRaises(ValidationError):
                    self.validator.validate(bad)

        for accepted_deadline in (
            "2026-10-05T12:00:00Z",
            "2026-10-05t12:00:00z",
            "2026-10-05T12:00:00.123456+00:00",
        ):
            with self.subTest(deadline=accepted_deadline):
                good = json.loads(json.dumps(self.valid_bundle))
                good["budget"]["deadline"] = accepted_deadline
                self.validator.validate(good)


if __name__ == "__main__":
    unittest.main()
