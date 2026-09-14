from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from unittest import TestCase

from ai_chat.application.answer_composition import compose_answer, guard_presentation
from ai_chat.application.answer_delivery import validate_postcompose_delivery
from ai_chat.domain.contracts import (
    Answer,
    AnswerRequirements,
    EvidenceReceipt,
    Obligation,
    OutputRequirement,
)


def _receipt(
    evidence_id: str,
    *,
    claim_scope: str,
    cell_id: str = "cell-1",
    document_version_id: str = "doc-v1",
    period: str = "2025-12-31",
    period_kind: str = "annual",
    scope: str = "consolidated",
    ticker: str = "HDC",
    table_title: str = "Báo cáo kết quả kinh doanh hợp nhất",
) -> EvidenceReceipt:
    return EvidenceReceipt(
        evidence_id=evidence_id,
        source_type="typed_financial_table_cell",
        source_ref=f"fixture:{evidence_id}",
        claim_scope=claim_scope,
        metadata={
            "cell_id": cell_id,
            "document_version_id": document_version_id,
            "period": period,
            "period_end": period,
            "period_kind": period_kind,
            "scope": scope,
            "ticker": ticker,
            "table_title": table_title,
            "page_start": 10,
        },
    )


def _component(goal_id: str, kind: str, clause: str | None = None) -> OutputRequirement:
    return OutputRequirement(
        requirement_id=f"{goal_id}:{kind}",
        goal_id=goal_id,
        component_kind=kind,  # type: ignore[arg-type]
        originating_clause=clause or kind,
    )


def _calculation_obligation(
    goal_id: str,
    *,
    components: tuple[str, ...] = ("result", "formula", "operands", "sources"),
    operation: str = "percentage_change",
) -> Obligation:
    return Obligation(
        goal_id,
        "comparison",
        entities=("HDC",),
        operation=operation,
        requirements=AnswerRequirements(
            metric_keys=("net_revenue",),
            operation=operation,
            output_requirements=tuple(_component(goal_id, kind) for kind in components),
        ),
    )


class DeliveryCompositionTests(TestCase):
    def test_q207_component_variants_render_verified_formula_inputs_and_source(self):
        formula = "(248696847347 - 98970808366) / 98970808366 × 100"
        derived = {
            "claim_id": "growth",
            "obligation_id": "growth",
            "claim_type": "derived",
            "operation": "percentage_change",
            "metric": "net_revenue",
            "label": "Thay đổi phần trăm doanh thu thuần",
            "ticker": "HDC",
            "value": "151.2830312826",
            "unit": "%",
            "scope": "consolidated",
            "formula": formula,
            "operands": [
                {"metric": "net_revenue", "label": "Doanh thu thuần", "value": "248696847347", "unit": "VND", "period": "2026-03-31", "scope": "consolidated", "ticker": "HDC"},
                {"metric": "net_revenue", "label": "Doanh thu thuần", "value": "98970808366", "unit": "VND", "period": "2025-03-31", "scope": "consolidated", "ticker": "HDC"},
            ],
            "evidence_ids": ["e-growth"],
        }
        evidence = (_receipt("e-growth", claim_scope="growth", period="2026-03-31"),)
        for clause in ("nêu công thức", "ghi cách tính"):
            with self.subTest(clause=clause):
                obligation = _calculation_obligation("growth")
                requirements = tuple(
                    replace(component, originating_clause=clause)
                    for component in obligation.output_requirements
                )
                obligation = replace(
                    obligation,
                    requirements=replace(obligation.requirements, output_requirements=requirements),
                )
                answer = Answer(
                    "full", "legacy text", "financial_fact",
                    claims=(derived,), evidence=evidence,
                )
                final = compose_answer(answer, (obligation,))
                self.assertIn(formula, final.text)
                self.assertIn("Số liệu đầu vào", final.text)
                self.assertIn("248,7 tỷ VND", final.text)
                self.assertIn("99 tỷ VND", final.text)
                self.assertIn("Nguồn dữ liệu", final.text)
                self.assertTrue(guard_presentation(answer, final))

    def test_output_components_are_bound_to_their_goal(self):
        formula = "300 - 200"
        growth = {
            "claim_id": "growth",
            "obligation_id": "growth",
            "claim_type": "derived",
            "operation": "difference",
            "metric": "net_revenue",
            "label": "Chênh lệch doanh thu thuần",
            "ticker": "HDC",
            "value": "100",
            "unit": "VND",
            "period": "2025-12-31",
            "scope": "consolidated",
            "formula": formula,
            "operands": [{"value": "300", "unit": "VND"}, {"value": "200", "unit": "VND"}],
            "evidence_ids": ["e-growth"],
        }
        neighboring = dict(growth, claim_id="lookup", obligation_id="lookup", evidence_ids=["e-lookup"])
        result_only = _calculation_obligation("lookup", components=("result",), operation="difference")
        answer = Answer(
            "full", "legacy text", "financial_fact",
            claims=(growth, neighboring),
            evidence=(_receipt("e-growth", claim_scope="growth"), _receipt("e-lookup", claim_scope="lookup", cell_id="cell-2")),
        )
        final = compose_answer(answer, (_calculation_obligation("growth", operation="difference"), result_only))
        blocks = final.routing_metadata["presentation"]["blocks"]
        self.assertIn(formula, next(block["text"] for block in blocks if block["claim_indices"] == [0]))
        self.assertNotIn(formula, next(block["text"] for block in blocks if block["claim_indices"] == [1]))
        self.assertTrue(guard_presentation(answer, final))

    def test_guard_and_independent_acceptance_catch_removed_formula(self):
        obligation = _calculation_obligation("growth")
        claim = {
            "claim_id": "growth",
            "obligation_id": "growth",
            "claim_type": "derived",
            "operation": "percentage_change",
            "metric": "net_revenue",
            "label": "Thay đổi phần trăm doanh thu thuần",
            "ticker": "HDC",
            "value": "10",
            "unit": "%",
            "scope": "consolidated",
            "formula": "(110 - 100) / 100 × 100",
            "operands": [{"value": "110", "unit": "VND"}, {"value": "100", "unit": "VND"}],
            "evidence_ids": ["e-growth"],
        }
        answer = Answer(
            "full", "legacy text", "financial_fact",
            claims=(claim,), evidence=(_receipt("e-growth", claim_scope="growth"),),
        )
        final = compose_answer(answer, (obligation,))
        routing = deepcopy(final.routing_metadata)
        block = routing["presentation"]["blocks"][0]
        block["text"] = block["text"].replace(" Công thức: (110 - 100) / 100 × 100.", "")
        mutated = replace(final, text="\n\n".join(item["text"] for item in routing["presentation"]["blocks"]), routing_metadata=routing)
        self.assertFalse(guard_presentation(answer, mutated))
        acceptance = validate_postcompose_delivery(mutated, (obligation,))
        self.assertFalse(acceptance.valid)
        self.assertIn("delivery_missing_formula", acceptance.delivery_missing_reasons)

    def test_q203_same_receipt_fact_is_presented_once_as_reference(self):
        claims = (
            {
                "claim_id": "r1",
                "obligation_id": "lookup",
                "claim_type": "direct",
                "metric": "net_revenue",
                "label": "Doanh thu thuần",
                "ticker": "DGW",
                "value": "26631545770247",
                "unit": "VND",
                "period": "FY",
                "year": 2025,
                "period_end": "2025-12-31",
                "scope": "consolidated",
                "evidence_ids": ["e-r1"],
            },
            {
                "claim_id": "r2",
                "obligation_id": "comparison",
                "claim_type": "observed",
                "metric": "net_revenue",
                "subject": "10 / 3. Doanh thu thuần về bán hàng",
                "predicate": "value",
                "ticker": "DGW",
                "value": "26631545770247",
                "unit": "VND",
                "period": "2025-12-31",
                "scope": "consolidated",
                "source_cell_ids": ["6ad9"],
                "evidence_ids": ["e-r2"],
            },
        )
        authority = {
            "reference_claim_indices": [0, 1],
            "residual_reasons": ["operation_incomplete", "calculation_requires_two_operands:difference:net_revenue", "comparison_period_unresolved", "obligation_unanswered", "entities_incomplete"],
            "unresolved_obligation_ids": ["explanation"],
            "obligations": [
                {"obligation_id": "lookup", "operation": "difference", "reference_claim_indices": [0], "reasons": ["operation_incomplete", "calculation_requires_two_operands:difference:net_revenue"]},
                {"obligation_id": "comparison", "operation": "period_comparison", "reference_claim_indices": [1], "reasons": ["comparison_period_unresolved"]},
                {"obligation_id": "explanation", "kind": "document_fact", "qualitative_concept": "issuer_performance_explanation", "operation": "lookup", "reference_claim_indices": [], "reasons": ["obligation_unanswered", "entities_incomplete"]},
            ],
        }
        answer = Answer(
            "insufficient", "legacy text", "financial_fact",
            claims=claims,
            evidence=(_receipt("e-r1", claim_scope="r1", cell_id="6ad9", ticker="DGW"), _receipt("e-r2", claim_scope="r2", cell_id="6ad9", ticker="DGW")),
            routing_metadata={"answer_authority": authority},
        )
        obligations = (
            Obligation("lookup", "structured_fact", entities=("DGW",), operation="difference", requirements=AnswerRequirements(metric_keys=("net_revenue",), operation="difference")),
            Obligation("comparison", "document_fact", entities=("DGW",), operation="period_comparison", requirements=AnswerRequirements(metric_keys=("net_revenue",), operation="period_comparison")),
            Obligation("explanation", "document_fact", entities=("DGW",), requirements=AnswerRequirements()),
        )
        final = compose_answer(answer, obligations)
        blocks = [block for block in final.routing_metadata["presentation"]["blocks"] if block.get("claim_ids")]
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["claim_indices"], [0, 1])
        self.assertEqual(blocks[0]["evidence_ids"], ["e-r1", "e-r2"])
        self.assertIn("Dữ liệu tham khảo", blocks[0]["text"])
        limitation = next(block for block in final.routing_metadata["presentation"]["blocks"] if block["kind"] == "limitation")
        self.assertEqual(3, len(limitation["reason_groups"]))
        self.assertTrue(guard_presentation(answer, final))

    def test_mixed_direct_reference_keeps_direct_role_and_marks_reference_scope(self):
        common = {
            "metric": "net_revenue", "label": "Doanh thu thuần", "ticker": "DGW",
            "value": "100", "unit": "VND", "period": "2025-12-31", "scope": "consolidated",
        }
        claims = (
            dict(common, claim_id="lookup", obligation_id="lookup", claim_type="direct", evidence_ids=["e-direct"]),
            dict(common, claim_id="comparison", obligation_id="comparison", claim_type="observed", source_cell_ids=["cell-shared"], evidence_ids=["e-reference"]),
        )
        authority = {
            "reference_claim_indices": [1],
            "residual_reasons": ["comparison_period_unresolved"],
            "unresolved_obligation_ids": ["comparison"],
            "obligations": [
                {"obligation_id": "lookup", "operation": "lookup", "direct_claim_indices": [0], "reference_claim_indices": [], "reasons": []},
                {"obligation_id": "comparison", "operation": "period_comparison", "direct_claim_indices": [], "reference_claim_indices": [1], "reasons": ["comparison_period_unresolved"]},
            ],
        }
        answer = Answer(
            "partial", "legacy text", "financial_fact", claims=claims,
            evidence=(_receipt("e-direct", claim_scope="lookup", cell_id="cell-shared"), _receipt("e-reference", claim_scope="comparison", cell_id="cell-shared")),
            routing_metadata={"answer_authority": authority},
        )
        obligations = (
            Obligation("lookup", "structured_fact", entities=("DGW",), requirements=AnswerRequirements(metric_keys=("net_revenue",))),
            Obligation("comparison", "document_fact", entities=("DGW",), operation="period_comparison", requirements=AnswerRequirements(metric_keys=("net_revenue",), operation="period_comparison")),
        )
        final = compose_answer(answer, obligations)
        block = next(block for block in final.routing_metadata["presentation"]["blocks"] if block.get("claim_ids"))
        self.assertEqual("result", block["kind"])
        self.assertEqual([1], block["reference_claim_indices"])
        self.assertIn("chỉ dùng để tham khảo", block["text"])
        self.assertIn("comparison_period_unresolved", final.routing_metadata["answer_authority"]["residual_reasons"])
        self.assertTrue(guard_presentation(answer, final))

    def test_equal_values_with_different_financial_identity_stay_separate(self):
        claims = (
            {"claim_id": "annual", "obligation_id": "o", "metric": "net_revenue", "ticker": "DGW", "value": "100", "unit": "VND", "period": "2025-12-31", "scope": "consolidated", "evidence_ids": ["e-a"], "source_cell_ids": ["same-cell"]},
            {"claim_id": "quarter", "obligation_id": "o", "metric": "net_revenue", "ticker": "DGW", "value": "100", "unit": "VND", "period": "2025-09-30", "scope": "consolidated", "evidence_ids": ["e-q"], "source_cell_ids": ["same-cell"]},
        )
        answer = Answer(
            "full", "legacy text", "financial_fact", claims=claims,
            evidence=(_receipt("e-a", claim_scope="annual", cell_id="same-cell", period="2025-12-31"), _receipt("e-q", claim_scope="quarter", cell_id="same-cell", period="2025-09-30", period_kind="quarter")),
        )
        obligation = Obligation("o", "structured_fact", entities=("DGW",), requirements=AnswerRequirements(metric_keys=("net_revenue",)))
        final = compose_answer(answer, (obligation,))
        blocks = [block for block in final.routing_metadata["presentation"]["blocks"] if block.get("claim_ids")]
        self.assertEqual([[0], [1]], [block["claim_indices"] for block in blocks])
        self.assertTrue(guard_presentation(answer, final))

    def test_explicit_shared_dependency_collapses_only_comparison_consequences(self):
        authority = {
            "residual_reasons": [
                "operation_incomplete",
                "calculation_requires_two_operands:difference:net_revenue",
                "comparison_period_unresolved",
                "obligation_unanswered",
                "entities_incomplete",
            ],
            "unresolved_obligation_ids": ["explanation"],
            "obligations": [
                {
                    "obligation_id": "lookup",
                    "operation": "difference",
                    "dependency_id": "comparison-root",
                    "reasons": [
                        "operation_incomplete",
                        "calculation_requires_two_operands:difference:net_revenue",
                    ],
                },
                {
                    "obligation_id": "comparison",
                    "operation": "period_comparison",
                    "dependency_id": "comparison-root",
                    "reasons": ["comparison_period_unresolved"],
                },
                {
                    "obligation_id": "explanation",
                    "kind": "document_fact",
                    "qualitative_concept": "issuer_performance_explanation",
                    "operation": "lookup",
                    "reasons": ["obligation_unanswered", "entities_incomplete"],
                },
            ],
        }
        answer = Answer(
            "insufficient", "legacy text", "financial_fact",
            routing_metadata={"answer_authority": authority},
        )
        obligations = (
            Obligation("lookup", "comparison", operation="difference"),
            Obligation("comparison", "comparison", operation="period_comparison"),
            Obligation("explanation", "document_fact"),
        )
        final = compose_answer(answer, obligations)
        limitation = next(
            block for block in final.routing_metadata["presentation"]["blocks"]
            if block["kind"] == "limitation"
        )
        groups = limitation["reason_groups"]
        self.assertEqual(2, len(groups))
        comparison = next(group for group in groups if group["group_id"] == "dependency:comparison-root")
        self.assertEqual(
            {
                "operation_incomplete",
                "calculation_requires_two_operands:difference:net_revenue",
                "comparison_period_unresolved",
            },
            set(comparison["reason_codes"]),
        )
        explanation = next(group for group in groups if "explanation" in group["group_id"])
        self.assertEqual({"obligation_unanswered", "entities_incomplete"}, set(explanation["reason_codes"]))
        self.assertIn("hai kỳ", limitation["text"].casefold())
        self.assertIn("giải trình", limitation["text"].casefold())
        self.assertTrue(guard_presentation(answer, final))

    def test_same_residual_reason_keeps_independent_goal_scopes_and_labels(self):
        authority = {
            "residual_reasons": [
                "obligation_unanswered",
                "missing_known_period_value",
                "explanation_claim_missing",
            ],
            "obligations": [
                {
                    "obligation_id": "growth",
                    "goal_id": "growth",
                    "goal_label": "tăng trưởng doanh thu",
                    "reasons": ["obligation_unanswered"],
                },
                {
                    "obligation_id": "profit",
                    "goal_id": "profit",
                    "goal_label": "chênh lệch lợi nhuận",
                    "reasons": ["obligation_unanswered"],
                },
                {
                    "obligation_id": "known-period",
                    "goal_id": "growth",
                    "goal_label": "tăng trưởng doanh thu",
                    "reasons": ["missing_known_period_value"],
                },
                {
                    "obligation_id": "explanation",
                    "goal_id": "explanation",
                    "goal_label": "giải trình của công ty",
                    "reasons": ["explanation_claim_missing"],
                },
            ],
        }
        answer = Answer(
            "insufficient", "legacy text", "financial_fact",
            routing_metadata={"answer_authority": authority},
        )
        final = compose_answer(answer, ())
        limitation = next(
            block for block in final.routing_metadata["presentation"]["blocks"]
            if block["kind"] == "limitation"
        )
        groups = limitation["reason_groups"]
        self.assertEqual(4, len(groups))
        unanswered = [group for group in groups if group["reason_codes"] == ["obligation_unanswered"]]
        self.assertEqual({"reason:goal:growth:obligation_unanswered", "reason:goal:profit:obligation_unanswered"}, {group["group_id"] for group in unanswered})
        self.assertIn("tăng trưởng doanh thu", limitation["text"])
        self.assertIn("chênh lệch lợi nhuận", limitation["text"])
        self.assertEqual(1, limitation["text"].casefold().count("kỳ báo cáo đã xác định"))
        self.assertEqual(1, limitation["text"].casefold().count("tuyên bố giải trình"))
        self.assertTrue(guard_presentation(answer, final))
