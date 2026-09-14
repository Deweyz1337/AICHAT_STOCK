"""Independent delivery-contract acceptance tests.

The fixture in ``scripts/fixtures`` is semantic gold built from the reviewed
questions, recorded plans, and accepted source receipts.  These tests do not
call a planner, normalizer, source service, or LLM.  They pass accepted claim
data through the production composer/guard, then score the resulting payload
with the independent audit module.
"""

from __future__ import annotations

import copy
import json
import re
import sys
from dataclasses import replace
from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import audit_delivery_acceptance as audit  # noqa: E402
import audit_delivery_acceptance_live as live_audit  # noqa: E402
from ai_chat.application.answer_composition import compose_answer, guard_presentation  # noqa: E402
from ai_chat.application.answer_delivery import validate_postcompose_delivery  # noqa: E402
from ai_chat.domain.contracts import (  # noqa: E402
    Answer,
    AnswerRequirements,
    EvidenceReceipt,
    Obligation,
    OutputRequirement,
    TurnRequest,
)
from ai_chat.application.request_normalization import normalize_obligations  # noqa: E402


class DeliveryAcceptanceTests(SimpleTestCase):
    """Question-derived gold and adversarial publication probes."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.fixture_path = ROOT / "scripts" / "fixtures" / "delivery_acceptance.v1.json"
        cls.fixture = audit.load_fixture(cls.fixture_path)

    def case(self, case_id: str) -> dict:
        return audit.resolve_case(
            self.fixture,
            next(item for item in self.fixture["cases"] if item["id"] == case_id),
        )

    @staticmethod
    def _requirements(obligation_id: str, components: tuple[str, ...], clause: str) -> AnswerRequirements:
        output = tuple(
            OutputRequirement(
                requirement_id=f"{obligation_id}:{component}",
                goal_id=obligation_id,
                component_kind=component,  # type: ignore[arg-type]
                originating_clause=clause,
            )
            for component in components
        )
        return AnswerRequirements(output_requirements=output)

    def obligations(self, case: dict) -> tuple[Obligation, ...]:
        """Materialize reviewed raw plans without invoking normalization."""
        specs = list((case.get("recorded_plan") or {}).get("obligations") or ())
        if not specs:
            gold = case.get("gold") or {}
            goals = {str(goal.get("goal_id")): goal for goal in gold.get("goals") or ()}
            specs = [
                {
                    "obligation_id": obligation_id,
                    "kind": "structured_fact",
                    "entities": [goals.get(obligation_id, {}).get("ticker") or "DGW"],
                    "concept_id": goals.get(obligation_id, {}).get("metric"),
                    "operation": goals.get(obligation_id, {}).get("operation", "lookup"),
                }
                for obligation_id in (gold.get("answer_authority") or {}).get("direct_obligation_ids") or ()
            ]
        if str(case.get("id")) == "Q203-equal-values-dimensions":
            gold = case.get("gold") or {}
            goals = {str(goal.get("goal_id")): goal for goal in gold.get("goals") or ()}
            specs = [
                {
                    "obligation_id": obligation_id,
                    "kind": "structured_fact",
                    "entities": [goals.get(obligation_id, {}).get("ticker") or "DGW"],
                    "concept_id": goals.get(obligation_id, {}).get("metric"),
                    "operation": goals.get(obligation_id, {}).get("operation", "lookup"),
                }
                for obligation_id in (gold.get("answer_authority") or {}).get("direct_obligation_ids") or ()
            ]
        component_map: dict[str, tuple[str, ...]] = {}
        case_id = str(case.get("id"))
        if case_id in {"Q207-plan-a", "Q207-plan-b", "Q207-paraphrase-formula", "Q207-paraphrase-substitution"}:
            component_map["semantic-3"] = ("result", "formula", "operands", "sources")
        elif case_id == "Q207-education-plus-numeric":
            component_map["numeric"] = ("result", "formula", "operands", "sources")
            component_map["education"] = ("education",)
        elif case_id == "Q207-multigoal-binding":
            component_map["growth"] = ("result", "formula", "operands", "sources")
            component_map["profit-difference"] = ("result", "sources")

        output: list[Obligation] = []
        for spec in specs:
            obligation_id = str(spec.get("obligation_id"))
            concept = spec.get("concept_id")
            kind = str(spec.get("kind") or "structured_fact")
            requirements = self._requirements(obligation_id, component_map.get(obligation_id, ()), case.get("question", ""))
            if concept and kind == "education":
                requirements = replace(requirements, qualitative_concept=str(concept))
            output.append(
                Obligation(
                    obligation_id=obligation_id,
                    kind=kind,  # type: ignore[arg-type]
                    entities=tuple(str(value) for value in spec.get("entities") or ()),
                    concept_id=str(concept) if concept else None,
                    period=str(spec.get("period")) if spec.get("period") else None,
                    operation=str(spec.get("operation") or "lookup"),
                    action_types=tuple(str(value) for value in spec.get("action_types") or ()),
                    requirements=requirements,
                    answer_role=str(spec.get("answer_role") or "direct"),  # type: ignore[arg-type]
                )
            )
        return tuple(output)

    @staticmethod
    def authority(case: dict, claims: list[dict]) -> dict:
        authority = copy.deepcopy((case.get("gold") or {}).get("answer_authority") or {})
        case_id = str(case.get("id"))
        if case_id in {"Q203-r1r2-reference"}:
            return authority
        if case_id in {"Q207-plan-a", "Q207-plan-b", "Q207-paraphrase-formula", "Q207-paraphrase-substitution"}:
            ids = ["semantic-1", "semantic-2", "semantic-3"]
        elif case_id == "Q207-education-plus-numeric":
            ids = ["numeric", "education"]
        elif case_id == "Q207-multigoal-binding":
            ids = ["growth", "profit-difference"]
        elif case_id == "Q203-equal-values-dimensions":
            ids = ["dim-period-2025", "dim-period-2024", "dim-scope-separate", "dim-basis-restated"]
        else:
            ids = []

        indexes: dict[str, list[int]] = {item: [] for item in ids}
        if case_id in {"Q207-plan-a", "Q207-plan-b", "Q207-paraphrase-formula", "Q207-paraphrase-substitution"}:
            indexes = {"semantic-1": [0], "semantic-2": [1], "semantic-3": [2]}
        elif case_id == "Q207-education-plus-numeric":
            indexes = {"numeric": [0, 1, 2], "education": [3]}
        elif case_id == "Q207-multigoal-binding":
            indexes = {"growth": [0, 1, 4], "profit-difference": [2, 3, 5]}
        elif case_id == "Q203-equal-values-dimensions":
            indexes = {item: [index] for index, item in enumerate(ids)}
        authority["obligations"] = [
            {"obligation_id": obligation_id, "direct_claim_indices": claim_indexes}
            for obligation_id, claim_indexes in indexes.items()
        ]
        return authority

    @staticmethod
    def answer_from_observation(observation: dict) -> Answer:
        receipts = tuple(
            EvidenceReceipt(
                evidence_id=str(item.get("evidence_id")),
                source_type=str(item.get("source_type") or "reviewed_control"),
                source_ref=str(item.get("source_ref") or "fixture"),
                claim_scope=str(item.get("claim_scope") or "fixture"),
                metadata=dict(item.get("metadata") or {}),
            )
            for item in observation.get("evidence") or ()
        )
        routing = dict(observation.get("routing") or {})
        return Answer(
            state=str(observation.get("state") or "full"),  # type: ignore[arg-type]
            text=str(observation.get("text") or ""),
            capability_id="document_explanation",
            claims=tuple(observation.get("claims") or ()),
            evidence=receipts,
            routing_metadata=routing,
        )

    @staticmethod
    def scored(case: dict, answer: Answer) -> dict:
        evidence = [
            {
                "evidence_id": receipt.evidence_id,
                "source_type": receipt.source_type,
                "source_ref": receipt.source_ref,
                "claim_scope": receipt.claim_scope,
                "metadata": receipt.metadata,
            }
            for receipt in answer.evidence
        ]
        return audit.score_case(
            case,
            {
                "answer": {
                    "state": answer.state,
                    "text": answer.text,
                    "claims": list(answer.claims),
                    "routing": answer.routing_metadata,
                },
                "evidence": evidence,
            },
        )

    def compose(self, case_id: str) -> tuple[dict, Answer, Answer]:
        case = self.case(case_id)
        observation = audit.accepted_observation(case, self.fixture)
        claims = list(observation.get("claims") or ())
        # The source bundle contains semantic facts without planner ownership.
        # Attach the reviewed raw-plan owner only for this test adapter; the
        # fixture's gold remains independent of this mapping.
        if case_id in {"Q207-plan-a", "Q207-plan-b", "Q207-paraphrase-formula", "Q207-paraphrase-substitution"}:
            for index, obligation_id in enumerate(("semantic-1", "semantic-2", "semantic-3")):
                if index < len(claims):
                    claims[index]["obligation_id"] = obligation_id
        elif case_id == "Q207-education-plus-numeric":
            for index in range(min(3, len(claims))):
                claims[index]["obligation_id"] = "numeric"
            if len(claims) > 3:
                claims[3]["obligation_id"] = "education"
        elif case_id == "Q207-multigoal-binding":
            for index, obligation_id in enumerate(("growth", "growth", "profit-difference", "profit-difference", "growth", "profit-difference")):
                if index < len(claims):
                    claims[index]["obligation_id"] = obligation_id
        elif case_id == "Q203-equal-values-dimensions":
            for index, obligation_id in enumerate(("dim-period-2025", "dim-period-2024", "dim-scope-separate", "dim-basis-restated")):
                if index < len(claims):
                    claims[index]["obligation_id"] = obligation_id
        if case_id == "Q207-education-plus-numeric" and len(claims) > 3:
            # Education is accepted from the local reviewed registry, so the
            # mixed answer also has an explicit non-financial provenance
            # receipt.  This keeps the production guard's provenance rule
            # meaningful without pretending the HDC cells source the ROE text.
            claims[3]["evidence_ids"] = ["education-registry:roe"]
            observation.setdefault("evidence", []).append({
                "evidence_id": "education-registry:roe",
                "source_type": "reviewed_education_registry",
                "source_ref": "registry:roe",
                "claim_scope": "roe",
                "metadata": {"topic_id": "roe", "verification_status": "verified"},
            })
        observation["claims"] = claims
        observation.setdefault("routing", {})["answer_authority"] = self.authority(case, claims)
        answer = self.answer_from_observation(observation)
        rendered = compose_answer(answer, self.obligations(case), locale="vi")
        return case, answer, rendered

    def test_fixture_has_semantic_gold_and_reserved_slots(self):
        self.assertFalse(self.fixture["normalizer_is_gold"])
        self.assertFalse(self.fixture["renderer_is_gold"])
        self.assertEqual(sum(item["status"] == "active" for item in self.fixture["cases"]), 12)
        self.assertEqual(sum(item["status"] == "withheld" for item in self.fixture["cases"]), 3)
        self.assertEqual(
            {item["id"] for item in self.fixture["cases"] if item["status"] == "withheld"},
            {"WITHHELD-Q207-01", "WITHHELD-Q207-02", "WITHHELD-Q203-01"},
        )

    def test_saved_matching_grades_only_exact_recorded_turns(self):
        # The saved baseline is an ignored evidence artifact.  Exercise its
        # identity rule with portable fixture data so a clean checkout does
        # not depend on local runner logs.
        plan_a = self.case("Q207-plan-a")
        plan_b = self.case("Q207-plan-b")
        exact_a = {
            "input_text": plan_a["question"],
            "turn_id": plan_a["recorded_plan"]["turn_id"],
        }
        self.assertTrue(audit._case_matches_artifact(plan_a, exact_a))
        self.assertFalse(
            audit._case_matches_artifact(
                plan_a,
                {**exact_a, "input_text": plan_a["question"] + " sai"},
            )
        )
        self.assertFalse(
            audit._case_matches_artifact(
                plan_a,
                {**exact_a, "turn_id": plan_b["recorded_plan"]["turn_id"]},
            )
        )

        # An empty candidate set is the clean-checkout equivalent of having no
        # saved evidence: every recorded case must remain explicitly
        # not-gradable rather than being matched by source_case_id or filename.
        report = audit.audit_saved_outputs(
            self.fixture,
            saved_artifacts={"portable-no-evidence": ROOT / "does-not-exist.json"},
        )
        self.assertEqual(report["metrics"]["case_denominator"], 0)
        self.assertEqual(report["metrics"]["not_gradable_count"], 15)

    def test_q207_recorded_plans_have_equivalent_numeric_signature(self):
        plan_a = self.case("Q207-plan-a")["recorded_plan"]
        plan_b = self.case("Q207-plan-b")["recorded_plan"]
        self.assertNotEqual(plan_a["turn_id"], plan_b["turn_id"])
        self.assertEqual(plan_a["provider"], plan_b["provider"])
        self.assertEqual(plan_a["model"], plan_b["model"])

        def numeric_signature(plan):
            return sorted(
                (
                    str(item.get("kind")),
                    tuple(str(value) for value in item.get("entities") or ()),
                    str(item.get("concept_id")),
                    str(item.get("period")),
                    str(item.get("operation")),
                )
                for item in plan["obligations"]
                if str(item.get("concept_id")) == "net_revenue"
            )

        self.assertEqual(numeric_signature(plan_a), numeric_signature(plan_b))
        self.assertTrue(
            any(
                item.get("kind") == "education"
                and item.get("concept_id") == "revenue_growth_rate_formula"
                for item in plan_b["obligations"]
            )
        )

    def test_fresh_live_matching_requires_catalog_id_and_exact_question(self):
        catalog_path = ROOT / "scripts" / "fixtures" / "delivery_acceptance_live_catalog.v1.jsonl"
        catalog = [
            json.loads(line)
            for line in catalog_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        q301 = next(item for item in catalog if item["id"] == "Q301")
        exact = {
            "path": "Q301.json",
            "identity": {
                "catalog_id": "Q301",
                "input_text": q301["question"],
                "turn_id": "fresh-turn-301",
                "known_as_of": q301["known_as_of"],
            },
        }
        matches, unmatched = live_audit._match_candidates([q301], [exact])
        self.assertEqual(set(matches), {"Q301"})
        self.assertFalse(unmatched)

        wrong_question = {
            **exact,
            "identity": {**exact["identity"], "input_text": q301["question"] + " sai"},
        }
        matches, unmatched = live_audit._match_candidates([q301], [wrong_question])
        self.assertFalse(matches)
        self.assertEqual(unmatched[0]["match_error"], "catalog_id_question_mismatch")

        historical_id = {
            **exact,
            "identity": {**exact["identity"], "catalog_id": "Q207"},
        }
        matches, unmatched = live_audit._match_candidates([q301], [historical_id])
        self.assertFalse(matches)
        self.assertEqual(unmatched[0]["match_error"], "unknown_catalog_id")

    def test_live_q203_adjudication_separates_two_root_gaps_from_extra_notice(self):
        case = self.case("Q203-original")
        observation = audit.accepted_observation(case, self.fixture)
        observation["state"] = "insufficient"
        observation["text"] = (
            "Chưa có đủ hai kỳ báo cáo để xác định mức thay đổi. "
            "Chưa có tuyên bố giải trình do chính công ty công bố phù hợp với chỉ tiêu được hỏi. "
            "Chưa đủ bằng chứng đã kiểm chứng cho doanh nghiệp hoặc phạm vi được yêu cầu."
        )
        observation.setdefault("routing", {})["presentation"] = {
            "blocks": [
                {
                    "kind": "limitation",
                    "text": observation["text"],
                    "reason_groups": [
                        {"group_id": "comparison_period:obligation:comparison"},
                        {"group_id": "company_explanation:obligation:explanation"},
                        {"group_id": "entities:obligation:document"},
                    ],
                }
            ]
        }
        scored = audit.score_case(case, observation)
        live_audit._adjudicate_q203_limitations(scored, case, observation)
        self.assertEqual(scored["required_components"], {"delivered": 2, "total": 2})
        self.assertEqual(scored["missing_gaps"], [])
        self.assertEqual(scored["duplicate_gaps"], [])
        self.assertEqual(scored["extra_unmapped_limitations"], 1)
        self.assertFalse(scored["passed"])

    def test_public_normalization_preserves_numeric_goal_across_both_recorded_plans(self):
        normalized = []
        for case_id in ("Q207-plan-a", "Q207-plan-b"):
            case = self.case(case_id)
            raw = tuple(
                Obligation(
                    obligation_id=str(spec.get("obligation_id")),
                    kind=str(spec.get("kind") or "structured_fact"),  # type: ignore[arg-type]
                    entities=tuple(str(value) for value in spec.get("entities") or ()),
                    concept_id=str(spec.get("concept_id")) if spec.get("concept_id") else None,
                    period=str(spec.get("period")) if spec.get("period") else None,
                    operation=str(spec.get("operation") or "lookup"),
                    answer_role=str(spec.get("answer_role") or "direct"),  # type: ignore[arg-type]
                )
                for spec in (case.get("recorded_plan") or {}).get("obligations") or ()
            )
            result = normalize_obligations(
                TurnRequest(case["question"], f"delivery:{case_id}", known_as_of="2026-09-14", locale="vi"),
                raw,
            )
            calculations = [
                item for item in result
                if item.requirements and str(item.requirements.operation or item.operation) == "percentage_change"
            ]
            self.assertTrue(calculations, result)
            calculation = calculations[-1]
            self.assertIn("net_revenue", calculation.requirements.metric_keys)
            self.assertIn("formula", {component.component_kind for component in calculation.output_requirements})
            normalized.append(calculation)
        self.assertEqual(
            normalized[0].requirements.metric_keys,
            normalized[1].requirements.metric_keys,
        )
        # The extra provider node is a plan-shape difference.  Gold asserts
        # the direct numeric deliverable; it does not promote that node into a
        # second education requirement.
        self.assertNotIn("semantic-4", self.case("Q207-plan-b")["gold"]["answer_authority"]["direct_obligation_ids"])

    def test_q207_both_recorded_plans_require_formula_operands_and_source(self):
        for case_id in ("Q207-plan-a", "Q207-plan-b"):
            with self.subTest(case_id=case_id):
                case, source, rendered = self.compose(case_id)
                self.assertTrue(guard_presentation(source, rendered))
                result = self.scored(case, rendered)
                self.assertTrue(result["passed"], result)
                delivery = validate_postcompose_delivery(rendered, self.obligations(case))
                self.assertTrue(delivery.valid, delivery.as_dict())
                self.assertIn("Công thức", rendered.text)

    def test_education_plus_numeric_keeps_both_direct_goals(self):
        case, source, rendered = self.compose("Q207-education-plus-numeric")
        self.assertTrue(guard_presentation(source, rendered))
        result = self.scored(case, rendered)
        self.assertTrue(result["passed"], result)
        delivery = validate_postcompose_delivery(rendered, self.obligations(case))
        self.assertTrue(delivery.valid, delivery.as_dict())
        self.assertIn("ROE", rendered.text)
        self.assertIn("Công thức", rendered.text)

    def test_multigoal_formula_is_bound_to_growth_goal(self):
        case, source, rendered = self.compose("Q207-multigoal-binding")
        self.assertTrue(guard_presentation(source, rendered))
        result = self.scored(case, rendered)
        self.assertTrue(result["passed"], result)
        delivery = validate_postcompose_delivery(rendered, self.obligations(case))
        self.assertTrue(delivery.valid, delivery.as_dict())
        formula_blocks = [
            block for block in rendered.routing_metadata["presentation"]["blocks"]
            if "công thức" in str(block.get("text") or "").casefold()
        ]
        self.assertTrue(formula_blocks)
        self.assertTrue(any("growth" in block.get("obligation_ids", ()) for block in formula_blocks))
        self.assertFalse(any("profit-difference" in block.get("obligation_ids", ()) for block in formula_blocks))

    def test_q203_same_cell_reference_is_one_display_with_two_receipts(self):
        case, source, rendered = self.compose("Q203-r1r2-reference")
        self.assertTrue(guard_presentation(source, rendered))
        result = self.scored(case, rendered)
        self.assertTrue(result["passed"], result)
        references = [block for block in rendered.routing_metadata["presentation"]["blocks"] if block.get("kind") == "reference"]
        self.assertEqual(len(references), 1)
        self.assertEqual(set(references[0].get("claim_indices") or ()), {0, 1})
        self.assertEqual(len(references[0].get("evidence_ids") or ()), 2)

    def test_equal_values_with_different_dimensions_stay_separate(self):
        case, source, rendered = self.compose("Q203-equal-values-dimensions")
        self.assertTrue(guard_presentation(source, rendered))
        result = self.scored(case, rendered)
        self.assertTrue(result["passed"], result)
        blocks = [block for block in rendered.routing_metadata["presentation"]["blocks"] if block.get("kind") == "result"]
        self.assertEqual(len(blocks), 4)
        self.assertTrue(all(len(block.get("claim_indices") or ()) == 1 for block in blocks))

    def test_independent_gaps_remain_independent(self):
        case, source, rendered = self.compose("Q203-independent-gaps")
        self.assertTrue(guard_presentation(source, rendered))
        result = self.scored(case, rendered)
        self.assertTrue(result["passed"], result)
        presentation = rendered.routing_metadata["presentation"]
        groups = [
            group.get("group_id")
            for block in presentation["blocks"]
            if block.get("kind") == "limitation"
            for group in block.get("reason_groups") or ()
        ]
        self.assertGreaterEqual(len(set(groups)), 2)

    def test_one_failure_with_multiple_consequences_has_one_root_gap_each(self):
        case, source, rendered = self.compose("Q203-one-failure-multiple-consequences")
        self.assertTrue(guard_presentation(source, rendered))
        result = self.scored(case, rendered)
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["missing_gaps"], [])
        self.assertEqual(result["duplicate_gaps"], [])

    def test_source_unavailable_is_not_gradable(self):
        case = self.case("Q207-source-unavailable")
        observation = audit.accepted_observation(case, self.fixture)
        result = audit.score_case(case, observation)
        self.assertEqual(result["grade_status"], "not_gradable")
        self.assertEqual(result["reason"], "fixture_source_unavailable")

    def test_guard_rejects_operator_mutation_and_formula_removal(self):
        case, source, rendered = self.compose("Q207-plan-a")
        original_presentation = rendered.routing_metadata["presentation"]

        mutated = copy.deepcopy(original_presentation)
        formula_block = next(block for block in mutated["blocks"] if "công thức" in str(block.get("text") or "").casefold())
        formula_block["text"] = formula_block["text"].replace(" - ", " + ", 1)
        self.assertNotEqual(formula_block["text"], next(block for block in original_presentation["blocks"] if "công thức" in str(block.get("text") or "").casefold())["text"])
        mutated_text = "\n\n".join(block.get("text", "") for block in mutated["blocks"] if block.get("text"))
        operator_answer = replace(rendered, text=mutated_text, routing_metadata={**rendered.routing_metadata, "presentation": mutated})
        self.assertFalse(guard_presentation(source, operator_answer))
        operator_observation = {
            "answer": {
                "state": operator_answer.state,
                "text": operator_answer.text,
                "claims": list(operator_answer.claims),
                "routing": operator_answer.routing_metadata,
            },
            "evidence": [receipt.__dict__ for receipt in operator_answer.evidence],
        }
        self.assertFalse(self.scored(case, operator_answer)["passed"])
        self.assertIn("formula_not_visible", audit.score_case(case, operator_observation)["goal_results"]["growth"]["failures"])

        removed = copy.deepcopy(original_presentation)
        removed_block = next(block for block in removed["blocks"] if "công thức" in str(block.get("text") or "").casefold())
        removed_block["text"] = re.sub(r"Công thức:[^.]+\.\s*", "", removed_block["text"], flags=re.IGNORECASE)
        removed_text = "\n\n".join(block.get("text", "") for block in removed["blocks"] if block.get("text"))
        self.assertNotEqual(removed_text, rendered.text)
        self.assertNotIn("248696847347 - 98970808366", removed_text)
        self.assertTrue(any("Số liệu đầu vào" in block.get("text", "") for block in removed["blocks"]))
        no_formula_answer = replace(rendered, text=removed_text, routing_metadata={**rendered.routing_metadata, "presentation": removed})
        self.assertFalse(guard_presentation(source, no_formula_answer))
        no_formula_delivery = validate_postcompose_delivery(no_formula_answer, self.obligations(case))
        self.assertFalse(no_formula_delivery.valid)
        self.assertIn("delivery_missing_formula", no_formula_delivery.delivery_missing_reasons)
        no_formula_result = self.scored(case, no_formula_answer)
        self.assertTrue(any(value.endswith(":formula") for value in no_formula_result["component_failures"]))
        operator_delivery = validate_postcompose_delivery(operator_answer, self.obligations(case))
        self.assertFalse(operator_delivery.valid)
        self.assertIn("delivery_missing_formula", operator_delivery.delivery_missing_reasons)

    def test_postcompose_gate_rejects_formula_bound_to_unrelated_goal(self):
        case, source, rendered = self.compose("Q207-multigoal-binding")
        obligations = self.obligations(case)
        mutated_claims = tuple(
            dict(
                claim,
                obligation_id="profit-difference",
                goal_id="profit-difference",
            ) if claim.get("goal_id") == "growth" else claim
            for claim in rendered.claims
        )
        self.assertNotEqual(mutated_claims, rendered.claims)
        mutated = replace(rendered, claims=mutated_claims)
        acceptance = validate_postcompose_delivery(mutated, obligations)
        self.assertFalse(acceptance.valid)
        self.assertTrue(any(value.startswith("growth:formula") for value in acceptance.missing_components))

    def test_independent_scorer_rejects_removed_goal_reference_wording_and_wrong_merge(self):
        case, source, rendered = self.compose("Q207-plan-a")
        answer_observation = {
            "answer": {
                "state": rendered.state,
                "text": rendered.text,
                "claims": [claim for claim in rendered.claims if claim.get("claim_type") != "derived"],
                "routing": rendered.routing_metadata,
            },
            "evidence": [receipt.__dict__ for receipt in rendered.evidence],
        }
        self.assertLess(len(answer_observation["answer"]["claims"]), len(rendered.claims))
        removed_goal = audit.score_case(case, answer_observation)
        self.assertFalse(removed_goal["passed"])
        self.assertTrue(any("result" in value for value in removed_goal["component_failures"]))

        reference_case, reference_source, reference_rendered = self.compose("Q203-r1r2-reference")
        changed_reference_text = re.sub(
            r"(?:Dữ liệu tham khảo:|Tài liệu có thông tin(?: liên quan)? về|tham khảo|related information)",
            "Số liệu",
            reference_rendered.text,
            flags=re.IGNORECASE,
        )
        self.assertNotEqual(changed_reference_text, reference_rendered.text)
        reference_mutation = {
            "answer": {
                "state": reference_rendered.state,
                "text": changed_reference_text,
                "claims": list(reference_rendered.claims),
                "routing": reference_rendered.routing_metadata,
            },
            "evidence": [receipt.__dict__ for receipt in reference_rendered.evidence],
        }
        reference_result = audit.score_case(reference_case, reference_mutation)
        self.assertFalse(reference_result["passed"])
        self.assertIn("reference_role_not_visible", reference_result["goal_results"]["reference"]["failures"])

        dimension_case, dimension_source, dimension_rendered = self.compose("Q203-equal-values-dimensions")
        blocks = copy.deepcopy(dimension_rendered.routing_metadata["presentation"]["blocks"])
        result_blocks = [block for block in blocks if block.get("kind") == "result"]
        first = result_blocks[0]
        for block in result_blocks[1:]:
            first["claim_ids"].extend(block.get("claim_ids") or ())
            first["claim_indices"].extend(block.get("claim_indices") or ())
            first["evidence_ids"].extend(block.get("evidence_ids") or ())
        self.assertEqual(set(first.get("claim_indices") or ()), {0, 1, 2, 3})
        merged = [block for block in blocks if block is first or block.get("kind") != "result"]
        merged_presentation = {**dimension_rendered.routing_metadata["presentation"], "blocks": merged}
        merged_observation = {
            "answer": {
                "state": dimension_rendered.state,
                "text": "\n\n".join(block.get("text", "") for block in merged if block.get("text")),
                "claims": list(dimension_rendered.claims),
                "routing": {**dimension_rendered.routing_metadata, "presentation": merged_presentation},
            },
            "evidence": [receipt.__dict__ for receipt in dimension_rendered.evidence],
        }
        merged_result = audit.score_case(dimension_case, merged_observation)
        self.assertTrue(merged_result["wrong_merge"])
        self.assertIn("wrong_merge", " ".join(merged_result["failures"]))

    def test_independent_scorer_rejects_deleted_independent_gap(self):
        case, source, rendered = self.compose("Q203-independent-gaps")
        presentation = copy.deepcopy(rendered.routing_metadata["presentation"])
        limitation = next(block for block in presentation["blocks"] if block.get("kind") == "limitation")
        limitation["text"] = "Thông tin còn thiếu."
        limitation["reason_groups"] = [group for group in limitation.get("reason_groups") or () if "explanation" not in json.dumps(group, ensure_ascii=False).casefold()]
        mutated = {
            "answer": {
                "state": rendered.state,
                "text": "\n\n".join(block.get("text", "") for block in presentation["blocks"] if block.get("text")),
                "claims": list(rendered.claims),
                "routing": {**rendered.routing_metadata, "presentation": presentation},
            },
            "evidence": [receipt.__dict__ for receipt in rendered.evidence],
        }
        self.assertNotEqual(mutated["answer"]["text"], rendered.text)
        result = audit.score_case(case, mutated)
        self.assertFalse(result["passed"])
        self.assertIn("missing_gap:explanation-root", result["failures"])
