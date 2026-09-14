"""Focused tests for the bounded request-to-publication contract."""

from __future__ import annotations

from dataclasses import replace

from django.test import SimpleTestCase

from ai_chat.application.answer_delivery import DeliveryAcceptance, validate_postcompose_delivery
from ai_chat.application.output_requirements import attach_output_requirements
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.application.answer_validation import apply_delivery_acceptance, reconcile_answer_obligations
from ai_chat.domain.contracts import (
    Answer,
    AnswerRequirements,
    EvidenceReceipt,
    Obligation,
    OutputRequirement,
    TurnRequest,
)


class DeliveryContractTests(SimpleTestCase):
    """Keep request scope, source readiness, and publication evidence separate."""

    _FORMULA = "(248696847347 - 98970808366) / 98970808366 × 100"

    @classmethod
    def requirement_set(cls, goal_id: str, *components: str) -> AnswerRequirements:
        return AnswerRequirements(
            metric_keys=("net_revenue",),
            operation="percentage_change",
            output_requirements=tuple(
                OutputRequirement(
                    requirement_id=f"{goal_id}:{component}",
                    goal_id=goal_id,
                    component_kind=component,  # type: ignore[arg-type]
                    originating_clause="Tính tăng trưởng và nêu công thức cùng nguồn.",
                )
                for component in components
            ),
        )

    @classmethod
    def calculation(cls, goal_id: str = "growth", ticker: str = "HDC") -> Obligation:
        return Obligation(
            obligation_id=goal_id,
            kind="structured_fact",
            entities=(ticker,),
            concept_id="net_revenue",
            operation="percentage_change",
            requirements=cls.requirement_set(
                goal_id,
                "result",
                "formula",
                "operands",
                "sources",
            ),
        )

    @classmethod
    def raw_calculation(cls, goal_id: str = "growth", ticker: str = "HDC") -> Obligation:
        """Planner-shaped calculation before publication components are attached."""
        return Obligation(
            obligation_id=goal_id,
            kind="structured_fact",
            entities=(ticker,),
            concept_id="net_revenue",
            operation="percentage_change",
            requirements=AnswerRequirements(
                metric_keys=("net_revenue",),
                operation="percentage_change",
            ),
        )

    @classmethod
    def receipts(cls) -> tuple[EvidenceReceipt, ...]:
        return (
            EvidenceReceipt("current", "structured", "fixture", "HDC/net_revenue"),
            EvidenceReceipt("prior", "structured", "fixture", "HDC/net_revenue"),
        )

    @classmethod
    def derived_claim(cls, goal_id: str = "growth", ticker: str = "HDC") -> dict:
        return {
            "claim_id": f"{goal_id}-derived",
            "claim_type": "derived",
            "obligation_id": goal_id,
            "goal_id": goal_id,
            "ticker": ticker,
            "metric": "net_revenue",
            "operation": "percentage_change",
            "value": "151.2830312826223521440809003",
            "unit": "%",
            "formula": cls._FORMULA,
            "operands": [
                {
                    "claim_id": "current",
                    "ticker": ticker,
                    "metric": "net_revenue",
                    "value": "248696847347",
                    "unit": "VND",
                    "period": "2026-03-31",
                },
                {
                    "claim_id": "prior",
                    "ticker": ticker,
                    "metric": "net_revenue",
                    "value": "98970808366",
                    "unit": "VND",
                    "period": "2025-03-31",
                },
            ],
            "evidence_ids": ["current", "prior"],
            "verification_status": "verified",
        }

    @classmethod
    def valid_text(cls) -> str:
        return (
            "Mức thay đổi doanh thu thuần của HDC là 151,28 %. "
            f"Công thức: {cls._FORMULA}. "
            "Số liệu đầu vào: Doanh thu thuần: 248,7 tỷ VND; "
            "Doanh thu thuần: 99 tỷ VND. Nguồn dữ liệu: bằng chứng đã kiểm chứng."
        )

    @classmethod
    def answer(cls, text: str | None = None, *, claims: tuple[dict, ...] | None = None, receipts=None) -> Answer:
        return Answer(
            state="full",
            text=text if text is not None else cls.valid_text(),
            capability_id="financial_fact",
            claims=claims if claims is not None else (cls.derived_claim(),),
            evidence=receipts if receipts is not None else cls.receipts(),
        )

    def test_all_requested_components_pass_with_independent_goal_binding(self):
        acceptance = validate_postcompose_delivery(self.answer(), (self.calculation(),))
        self.assertTrue(acceptance.valid, acceptance.as_dict())
        self.assertTrue(acceptance.evidence_complete)
        self.assertEqual(acceptance.missing_components, ())

    def test_paraphrased_formula_requests_are_finite_and_scoped(self):
        for phrase in ("nêu công thức", "ghi cách tính", "thay số vào phép tính"):
            with self.subTest(phrase=phrase):
                text = f"Tính tăng trưởng doanh thu HDC, {phrase}, kèm nguồn."
                items = attach_output_requirements(text, (self.calculation(),))
                kinds = {component.component_kind for component in items[0].output_requirements}
                self.assertIn("result", kinds)
                self.assertIn("sources", kinds)
                self.assertIn("formula", kinds)
                if phrase == "thay số vào phép tính":
                    self.assertIn("operands", kinds)

    def test_formula_negation_does_not_create_formula_requirement(self):
        text = "Tính tăng trưởng doanh thu HDC, không cần nêu công thức, kèm nguồn."
        items = attach_output_requirements(text, (self.raw_calculation(),))
        self.assertNotIn("formula", {item.component_kind for item in items[0].output_requirements})

    def test_lookup_goal_does_not_inherit_global_formula_cue(self):
        item = replace(self.calculation(), operation="lookup", requirements=AnswerRequirements(metric_keys=("net_revenue",)))
        items = attach_output_requirements("Tra doanh thu HDC và nêu công thức của phép tính khác.", (item,))
        self.assertEqual(
            {component.component_kind for component in items[0].output_requirements},
            {"result"},
        )

    def test_formula_scope_stays_with_metric_and_ticker_goal(self):
        growth = self.raw_calculation()
        profit = replace(
            self.raw_calculation("profit-difference"),
            concept_id="gross_profit",
            requirements=AnswerRequirements(
                metric_keys=("gross_profit",),
                operation="difference",
            ),
            operation="difference",
        )
        fpt = self.raw_calculation("fpt-growth", "FPT")
        text = (
            "Tính tăng trưởng doanh thu thuần HDC, chỉ nêu công thức cho HDC; "
            "đồng thời tính chênh lệch lợi nhuận gộp HDC và tăng trưởng doanh thu FPT."
        )
        items = attach_output_requirements(text, (growth, profit, fpt))
        by_id = {item.obligation_id: {part.component_kind for part in item.output_requirements} for item in items}
        self.assertIn("formula", by_id["growth"])
        self.assertNotIn("formula", by_id["profit-difference"])
        self.assertNotIn("formula", by_id["fpt-growth"])

    def test_true_education_survives_beside_numeric_goal(self):
        education = Obligation("education", "education", concept_id="roe")
        numeric = self.calculation("numeric")
        text = "Giải thích ngắn gọn ROE là gì, đồng thời tính tăng trưởng doanh thu HDC và nêu công thức."
        items = attach_output_requirements(text, (numeric, education))
        by_id = {item.obligation_id: {part.component_kind for part in item.output_requirements} for item in items}
        self.assertIn("formula", by_id["numeric"])
        self.assertEqual(by_id["education"], {"education"})

    def test_unsupported_education_is_explicit_only_when_requested(self):
        unknown = Obligation(
            "education",
            "education",
            concept_id="revenue_growth_rate_formula",
        )
        formula_only = attach_output_requirements(
            "Tính tăng trưởng doanh thu HDC và nêu công thức.",
            (self.raw_calculation(), unknown),
        )
        self.assertEqual([item.obligation_id for item in formula_only], ["growth"])
        self.assertIn(
            "formula",
            {item.component_kind for item in formula_only[0].output_requirements},
        )

        explicit = attach_output_requirements(
            "Giải thích revenue_growth_rate_formula là gì.",
            (unknown,),
        )
        self.assertEqual(len(explicit), 1)
        self.assertIn("education", {item.component_kind for item in explicit[0].output_requirements})
        self.assertIn("education_concept_unsupported", explicit[0].requirements.unresolved)

    def test_plan_b_extra_education_node_is_absorbed_after_dedupe(self):
        request = TurnRequest(
            "Hãy tính tỷ lệ tăng trưởng doanh thu thuần hợp nhất của HDC quý 1 năm 2026 "
            "so với quý 1 năm 2025 từ hai số liệu doanh thu, và nêu công thức cùng nguồn.",
            "plan-b-contract",
            known_as_of="2026-09-14",
            locale="vi",
        )
        raw = (
            Obligation("semantic-1", "structured_fact", ("HDC",), "net_revenue", "2026-03-31"),
            Obligation("semantic-2", "structured_fact", ("HDC",), "net_revenue", "2025-03-31"),
            Obligation("semantic-3", "structured_fact", ("HDC",), "net_revenue", operation="percentage_change"),
            Obligation("semantic-4", "education", concept_id="revenue_growth_rate_formula", operation="define"),
        )
        normalized = normalize_obligations(request, raw)
        self.assertEqual([item.obligation_id for item in normalized], ["semantic-1"])
        self.assertNotIn("education_concept_unsupported", normalized[0].requirements.unresolved)
        self.assertEqual(
            {part.component_kind for part in normalized[0].output_requirements},
            {"result", "formula", "operands", "sources"},
        )

    def test_dedupe_happens_before_goal_specific_component_ids(self):
        item = self.calculation()
        duplicate = self.raw_calculation("duplicate")
        normalized = attach_output_requirements(
            "Tính tăng trưởng doanh thu HDC và nêu công thức.",
            (item, duplicate),
        )
        # This adapter intentionally keeps distinct goals.  Each goal gets
        # its own component ids rather than being merged by the renderer.
        self.assertEqual(
            {part.requirement_id for goal in normalized for part in goal.output_requirements},
            {"growth:result", "growth:formula", "growth:operands", "growth:sources", "duplicate:result", "duplicate:formula"},
        )

    def test_formula_removal_and_precedence_mutation_are_delivery_failures(self):
        no_formula = self.answer(text=self.valid_text().replace(f"Công thức: {self._FORMULA}. ", ""))
        missing = validate_postcompose_delivery(no_formula, (self.calculation(),))
        self.assertFalse(missing.valid)
        self.assertIn("delivery_missing_formula", missing.delivery_missing_reasons)
        self.assertTrue(missing.retryable)

        wrong_precedence = self.answer(
            text=self.valid_text().replace(
                f"Công thức: {self._FORMULA}",
                "Công thức: 248696847347 - 98970808366 / 98970808366 × 100",
            ),
        )
        rejected = validate_postcompose_delivery(wrong_precedence, (self.calculation(),))
        self.assertFalse(rejected.valid)
        self.assertIn("delivery_missing_formula", rejected.delivery_missing_reasons)

    def test_wrong_goal_claim_cannot_discharge_formula(self):
        claim = self.derived_claim()
        claim["obligation_id"] = "other-goal"
        claim["goal_id"] = "other-goal"
        answer = self.answer(claims=(claim,))
        acceptance = validate_postcompose_delivery(answer, (self.calculation(),))
        self.assertFalse(acceptance.valid)
        self.assertIn("growth:formula", acceptance.missing_components)
        self.assertIn("component_blocked_by_source", acceptance.source_missing_reasons)

    def test_rounded_scaled_operands_keep_units_and_sign(self):
        text = (
            "Tăng trưởng doanh thu thuần HDC là 151,28 %. "
            f"Công thức: {self._FORMULA}. "
            "Số liệu đầu vào: 248,7 tỷ VND và 99 tỷ VND."
        )
        self.assertTrue(validate_postcompose_delivery(self.answer(text=text), (self.calculation(),)).valid)

        negative = self.answer(text=text.replace("151,28 %", "-151,28 %"))
        rejected = validate_postcompose_delivery(negative, (self.calculation(),))
        self.assertIn("growth:result", rejected.missing_components)

    def test_missing_source_blocks_components_without_render_failure(self):
        current = {
            "claim_id": "current",
            "claim_type": "observed",
            "obligation_id": "growth",
            "ticker": "HDC",
            "metric": "net_revenue",
            "value": "248696847347",
            "unit": "VND",
            "evidence_ids": ["missing-receipt"],
        }
        answer = self.answer(
            text="Doanh thu thuần HDC là 248,7 tỷ VND.",
            claims=(current,),
            receipts=(),
        )
        acceptance = validate_postcompose_delivery(answer, (self.calculation(),))
        self.assertFalse(acceptance.valid)
        self.assertFalse(acceptance.retryable)
        self.assertFalse(acceptance.evidence_complete)
        self.assertNotIn("delivery_missing_formula", acceptance.delivery_missing_reasons)
        self.assertTrue(acceptance.blocked_components)

    def test_comparison_dependency_context_is_explicit_but_statuses_stay_separate(self):
        comparison = Obligation(
            "comparison",
            "comparison",
            entities=("DGW",),
            concept_id="net_revenue",
            operation="difference",
            requirements=AnswerRequirements(
                metric_keys=("net_revenue",),
                operation="difference",
                requested_periods=("2025-12-31",),  # type: ignore[arg-type]
                requested_scope="consolidated",
                period_kind="annual",
            ),
        )
        period = replace(
            comparison,
            obligation_id="period",
            kind="document_fact",
            operation="period_comparison",
            requirements=replace(comparison.requirements, operation="period_comparison"),
        )
        explanation = Obligation(
            "explanation",
            "document_fact",
            entities=("DGW",),
            requirements=AnswerRequirements(
                required_concepts=("issuer_performance_explanation",),
                qualitative_concept="issuer_performance_explanation",
            ),
        )
        answer = Answer(
            state="partial",
            text="",
            capability_id="financial_fact",
            routing_metadata={
                "semantic_validation": {
                    "obligations": [
                        {
                            "obligation_id": "comparison",
                            "passed": False,
                            "failures": [
                                "operation_incomplete",
                                "calculation_requires_two_operands:difference:net_revenue",
                            ],
                        },
                        {
                            "obligation_id": "period",
                            "passed": False,
                            "failures": ["comparison_period_unresolved"],
                        },
                        {
                            "obligation_id": "explanation",
                            "passed": False,
                            "failures": ["explanation_claim_missing"],
                        },
                    ],
                },
            },
        )
        reconciled = reconcile_answer_obligations(answer, (comparison, period, explanation))
        authority = reconciled.routing_metadata["answer_authority"]
        entries = {item["obligation_id"]: item for item in authority["obligations"]}
        self.assertEqual(entries["comparison"]["dependency_id"], entries["period"]["dependency_id"])
        self.assertEqual(set(entries), {"comparison", "period", "explanation"})
        self.assertIsNot(entries["comparison"], entries["period"])
        self.assertIn("operation_incomplete", entries["comparison"]["reasons"])
        self.assertIn("comparison_period_unresolved", entries["period"]["reasons"])
        self.assertEqual(entries["comparison"]["goal_id"], "comparison")
        self.assertIn("chênh lệch", entries["comparison"]["goal_label"])
        self.assertNotIn("dependency_id", entries["explanation"])

    def test_known_period_missing_does_not_share_unknown_comparison_dependency(self):
        unknown = self.calculation("unknown")
        unknown = replace(
            unknown,
            requirements=replace(
                unknown.requirements,
                requested_periods=("2025-12-31",),  # type: ignore[arg-type]
                requested_scope="consolidated",
                period_kind="annual",
            ),
        )
        known = replace(
            unknown,
            obligation_id="known",
            requirements=replace(unknown.requirements, operation="period_comparison"),
            operation="period_comparison",
        )
        answer = Answer(
            state="partial",
            text="",
            capability_id="financial_fact",
            routing_metadata={
                "semantic_validation": {
                    "obligations": [
                        {
                            "obligation_id": "unknown",
                            "passed": False,
                            "failures": ["comparison_period_unresolved"],
                        },
                        {
                            "obligation_id": "known",
                            "passed": False,
                            "failures": ["missing_known_period_value"],
                        },
                    ],
                },
            },
        )
        reconciled = reconcile_answer_obligations(answer, (unknown, known))
        entries = {item["obligation_id"]: item for item in reconciled.routing_metadata["answer_authority"]["obligations"]}
        self.assertNotIn("dependency_id", entries["unknown"])
        self.assertNotIn("dependency_id", entries["known"])

    def test_delivery_acceptance_recomputes_from_source_authority_after_retry(self):
        source_authority = {
            "source_state": "full",
            "final_state": "full",
            "passed": True,
            "residual_reasons": [],
            "direct_obligation_ids": ["growth"],
            "partial_obligation_ids": [],
            "unresolved_obligation_ids": [],
        }
        answer = Answer(
            state="full",
            text="verified result",
            capability_id="financial_fact",
            claims=(self.derived_claim(),),
            evidence=self.receipts(),
            routing_metadata={"answer_authority": source_authority},
        )
        omitted = apply_delivery_acceptance(
            answer,
            DeliveryAcceptance(
                valid=False,
                missing_components=("growth:formula",),
                delivery_missing_reasons=("delivery_missing_formula",),
                evidence_complete=True,
            ),
        )
        self.assertEqual(omitted.state, "partial")
        self.assertNotIn("independent_source_gap", omitted.routing_metadata["answer_authority"]["residual_reasons"])
        self.assertIn("delivery_missing_formula", omitted.routing_metadata["answer_authority"]["residual_reasons"])

        restored = apply_delivery_acceptance(
            omitted,
            DeliveryAcceptance(valid=True, evidence_complete=True),
        )
        self.assertEqual(restored.state, "full")

        partial_authority = {
            "source_state": "partial",
            "final_state": "partial",
            "passed": False,
            "residual_reasons": ["independent_source_gap"],
            "direct_obligation_ids": ["growth"],
            "partial_obligation_ids": ["growth"],
            "unresolved_obligation_ids": [],
        }
        partial = replace(
            answer,
            state="partial",
            routing_metadata={"answer_authority": partial_authority},
        )
        partial_omitted = apply_delivery_acceptance(
            partial,
            DeliveryAcceptance(
                valid=False,
                missing_components=("growth:formula",),
                delivery_missing_reasons=("delivery_missing_formula",),
                evidence_complete=True,
            ),
        )
        partial_restored = apply_delivery_acceptance(
            partial_omitted,
            DeliveryAcceptance(valid=True, evidence_complete=True),
        )
        self.assertEqual(partial_restored.state, "partial")
        self.assertEqual(
            partial_restored.routing_metadata["answer_authority"]["residual_reasons"],
            ["independent_source_gap"],
        )
        self.assertNotIn(
            "delivery_missing_reasons",
            restored.routing_metadata["answer_authority"],
        )

    @staticmethod
    def _recorded_null_calculation_plan(*, source_arbitration: bool = False) -> tuple[Obligation, ...]:
        operation = "source_arbitration" if source_arbitration else "define"
        return (
            Obligation(
                "semantic-1",
                "structured_fact",
                ("HDC",),
                "net_revenue",
                "2026-03-31",
            ),
            Obligation(
                "semantic-2",
                "structured_fact",
                ("HDC",),
                "net_revenue",
                "2025-03-31",
            ),
            Obligation(
                "semantic-3",
                "structured_fact",
                ("HDC",),
                None,
                operation="percentage_change",
            ),
            Obligation(
                "semantic-4",
                "document_fact",
                ("HDC",),
                None,
                operation=operation,
            ),
        )

    def test_recorded_null_calculation_nodes_cannot_own_formula_components(self):
        text = (
            "Hãy tính tỷ lệ tăng trưởng doanh thu thuần hợp nhất của HDC quý 1 năm 2026 "
            "so với quý 1 năm 2025 từ hai số liệu doanh thu, và nêu công thức cùng nguồn."
        )
        normalized = normalize_obligations(
            TurnRequest(text, "recorded-null-calc", locale="vi"),
            self._recorded_null_calculation_plan(),
        )
        target = next(item for item in normalized if item.concept_id == "net_revenue")
        self.assertEqual(target.answer_role, "direct")
        self.assertEqual(
            {component.component_kind for component in target.output_requirements},
            {"result", "formula", "operands", "sources"},
        )
        auxiliary = [item for item in normalized if item.concept_id is None]
        self.assertTrue(auxiliary)
        self.assertTrue(all(item.answer_role == "support" for item in auxiliary))
        self.assertTrue(all(not item.output_requirements for item in auxiliary))

    def test_recorded_source_arbitration_auxiliary_stays_support(self):
        text = (
            "Hãy tính tỷ lệ tăng trưởng doanh thu thuần hợp nhất của HDC quý 1 năm 2026 "
            "so với quý 1 năm 2025 từ hai số liệu doanh thu, và nêu công thức cùng nguồn."
        )
        normalized = normalize_obligations(
            TurnRequest(text, "recorded-source-aux", locale="vi"),
            self._recorded_null_calculation_plan(source_arbitration=True),
        )
        target = next(item for item in normalized if item.concept_id == "net_revenue")
        self.assertIn("formula", {component.component_kind for component in target.output_requirements})
        source_auxiliary = next(
            item for item in normalized if item.obligation_id == "semantic-4"
        )
        self.assertEqual(source_auxiliary.answer_role, "support")
        self.assertEqual(source_auxiliary.requirements.operation, "source_arbitration")
        self.assertEqual(source_auxiliary.output_requirements, ())

    def test_source_action_auxiliary_binds_to_calc_without_formula_requirement(self):
        text = (
            "Tính tăng trưởng doanh thu thuần HDC quý 1 năm 2026 so với quý 1 năm 2025, "
            "không cần nêu công thức, và dẫn nguồn."
        )
        calculation = Obligation(
            "semantic-1",
            "structured_fact",
            ("HDC",),
            "net_revenue",
            operation="percentage_change",
        )
        source_auxiliary = Obligation(
            "semantic-2",
            "document_fact",
            ("HDC",),
            None,
            operation="lookup",
            action_types=("source",),
            evidence_requirement="document",
        )
        normalized = normalize_obligations(
            TurnRequest(text, "source-action-auxiliary", locale="vi"),
            (calculation, source_auxiliary),
        )
        target = next(item for item in normalized if item.obligation_id == "semantic-1")
        auxiliary = next(item for item in normalized if item.obligation_id == "semantic-2")
        self.assertEqual(target.answer_role, "direct")
        component_kinds = {component.component_kind for component in target.output_requirements}
        self.assertIn("result", component_kinds)
        self.assertIn("sources", component_kinds)
        self.assertNotIn("formula", component_kinds)
        self.assertEqual(auxiliary.answer_role, "support")
        self.assertEqual(auxiliary.output_requirements, ())
        acceptance = validate_postcompose_delivery(
            self.answer(text=self.valid_text(), claims=(self.derived_claim("semantic-1"),), receipts=self.receipts()),
            normalized,
        )
        self.assertTrue(acceptance.valid, acceptance.as_dict())

    def test_source_action_without_source_cue_stays_direct(self):
        text = (
            "Tính tăng trưởng doanh thu thuần HDC quý 1 năm 2026 so với quý 1 năm 2025 "
            "và nêu công thức."
        )
        calculation = Obligation(
            "semantic-1",
            "structured_fact",
            ("HDC",),
            "net_revenue",
            operation="percentage_change",
        )
        source_action = Obligation(
            "semantic-2",
            "document_fact",
            ("HDC",),
            None,
            operation="lookup",
            action_types=("source",),
            evidence_requirement="document",
        )
        normalized = normalize_obligations(
            TurnRequest(text, "source-action-without-cue", locale="vi"),
            (calculation, source_action),
        )
        auxiliary = next(item for item in normalized if item.obligation_id == "semantic-2")
        self.assertEqual(auxiliary.answer_role, "direct")

    def test_null_document_goal_with_independent_source_request_is_preserved(self):
        text = (
            "Tính tăng trưởng doanh thu thuần HDC và chọn nguồn nào nên được ưu tiên "
            "cho báo cáo kiểm toán."
        )
        numeric = self.raw_calculation("growth")
        document = Obligation(
            "source-goal",
            "document_fact",
            ("HDC",),
            None,
            operation="source_arbitration",
        )
        normalized = normalize_obligations(
            TurnRequest(text, "independent-source-goal", locale="vi"),
            (numeric, document),
        )
        source_goal = next(item for item in normalized if item.obligation_id == "source-goal")
        self.assertEqual(source_goal.answer_role, "direct")
        self.assertTrue(source_goal.output_requirements)

    def test_null_document_goal_for_different_entity_is_not_absorbed(self):
        text = "Tính tăng trưởng doanh thu thuần HDC và nêu công thức cùng nguồn."
        numeric = self.raw_calculation("growth", "HDC")
        unrelated = Obligation(
            "other-document",
            "document_fact",
            ("FPT",),
            None,
            operation="define",
        )
        normalized = normalize_obligations(
            TurnRequest(text, "different-entity-aux", locale="vi"),
            (numeric, unrelated),
        )
        other = next(item for item in normalized if item.obligation_id == "other-document")
        self.assertEqual(other.answer_role, "direct")

    def test_null_document_without_component_cue_stays_explicit(self):
        """A planner null node needs a positive cue before it becomes support."""
        text = "Đối chiếu doanh thu thuần HDC giữa quý 1 năm 2026 và quý 1 năm 2025."
        numeric = replace(
            self.raw_calculation("growth"),
            operation="period_comparison",
            requirements=AnswerRequirements(
                metric_keys=("net_revenue",),
                operation="period_comparison",
            ),
        )
        document = Obligation(
            "unbound-document",
            "document_fact",
            ("HDC",),
            None,
            operation="define",
        )
        normalized = normalize_obligations(
            TurnRequest(text, "unbound-document", locale="vi"),
            (numeric, document),
        )
        unbound = next(item for item in normalized if item.obligation_id == "unbound-document")
        self.assertEqual(unbound.answer_role, "direct")
        self.assertEqual(
            {component.component_kind for component in unbound.output_requirements},
            {"result"},
        )

    def test_q326_growth_and_gross_profit_keep_separate_operations(self):
        text = (
            "Tính tăng trưởng doanh thu thuần HDC giữa quý 1/2026 và quý 1/2025, nêu công thức; "
            "đồng thời cho biết chênh lệch lợi nhuận gộp giữa hai kỳ."
        )
        raw = (
            Obligation("semantic-1", "education", ("HDC",), "net_revenue", operation="define"),
            Obligation("semantic-2", "structured_fact", ("HDC",), "net_revenue", "2026-03-31", operation="period_comparison"),
            Obligation("semantic-3", "structured_fact", ("HDC",), "gross_profit", "2026-03-31", operation="difference"),
        )
        normalized = normalize_obligations(
            TurnRequest(text, "q326-contract", locale="vi"),
            raw,
        )
        growth = next(item for item in normalized if item.concept_id == "net_revenue")
        gross = next(item for item in normalized if item.concept_id == "gross_profit")
        self.assertEqual(growth.operation, "percentage_change")
        self.assertEqual(growth.requirements.operation, "percentage_change")
        self.assertEqual(gross.operation, "difference")
        self.assertEqual(gross.requirements.operation, "difference")
        self.assertIn("formula", {component.component_kind for component in growth.output_requirements})
        self.assertNotIn("formula", {component.component_kind for component in gross.output_requirements})
        self.assertEqual(
            tuple(period.isoformat() for period in growth.requirements.requested_periods),
            ("2026-03-31", "2025-03-31"),
        )

    def test_q326_synthetic_source_claims_satisfy_only_their_bound_goals(self):
        text = (
            "Tăng trưởng doanh thu thuần HDC là 151,28 %. "
            f"Công thức: {self._FORMULA}. "
            "Chênh lệch lợi nhuận gộp HDC là 50 tỷ VND. Nguồn dữ liệu: synthetic fixture."
        )
        raw = (
            Obligation("semantic-2", "structured_fact", ("HDC",), "net_revenue", "2026-03-31", operation="period_comparison"),
            Obligation("semantic-3", "structured_fact", ("HDC",), "gross_profit", "2026-03-31", operation="difference"),
        )
        request_text = (
            "Tính tăng trưởng doanh thu thuần HDC giữa quý 1/2026 và quý 1/2025, nêu công thức; "
            "đồng thời cho biết chênh lệch lợi nhuận gộp giữa hai kỳ."
        )
        normalized = normalize_obligations(TurnRequest(request_text, "q326-synthetic", locale="vi"), raw)
        growth = next(item for item in normalized if item.concept_id == "net_revenue")
        gross = next(item for item in normalized if item.concept_id == "gross_profit")
        gross_claim = {
            "claim_id": "gross-derived",
            "claim_type": "derived",
            "obligation_id": "semantic-3",
            "goal_id": "semantic-3",
            "ticker": "HDC",
            "metric": "gross_profit",
            "operation": "difference",
            "value": "50000000000",
            "unit": "VND",
            "formula": "50000000000 - 0",
            "operands": [
                {"claim_id": "gross-current", "metric": "gross_profit", "value": "50000000000", "unit": "VND", "period": "2026-03-31"},
                {"claim_id": "gross-prior", "metric": "gross_profit", "value": "0", "unit": "VND", "period": "2025-03-31"},
            ],
            "evidence_ids": ["gross-current", "gross-prior"],
            "verification_status": "verified",
        }
        answer = self.answer(text=text, claims=(self.derived_claim("semantic-2"), gross_claim), receipts=(
            *self.receipts(),
            EvidenceReceipt("gross-current", "structured", "synthetic", "HDC/gross_profit"),
            EvidenceReceipt("gross-prior", "structured", "synthetic", "HDC/gross_profit"),
        ))
        acceptance = validate_postcompose_delivery(answer, (growth, gross))
        self.assertTrue(acceptance.valid, acceptance.as_dict())

    def test_mixed_education_fallback_does_not_leak_roe_into_revenue_goal(self):
        text = (
            "Giải thích ngắn gọn ROE là gì, đồng thời tính tăng trưởng doanh thu thuần hợp nhất "
            "HDC quý 1 năm 2026 so với quý 1 năm 2025, nêu công thức và nguồn."
        )
        raw = (
            Obligation("education-1", "education", concept_id="roe", operation="define", query_text=text),
            Obligation(
                "document-1",
                "document_fact",
                ("HDC",),
                concept_id="roe",
                period="2026",
                operation="coordinate",
                evidence_requirement="document",
                query_text=text,
                requirements=AnswerRequirements(
                    metric_keys=("net_revenue", "roe"),
                    operation="percentage_change",
                ),
            ),
        )
        normalized = normalize_obligations(TurnRequest(text, "mixed-education", locale="vi"), raw)
        document = next(item for item in normalized if item.obligation_id == "document-1")
        self.assertEqual(document.requirements.metric_keys, ("net_revenue",))
        self.assertEqual(
            {component.component_kind for component in document.output_requirements},
            {"result", "formula", "sources"},
        )
        self.assertEqual(
            {component.component_kind for item in normalized if item.obligation_id == "education-1" for component in item.output_requirements},
            {"education"},
        )

    def test_numeric_roe_clause_remains_a_numeric_roe_goal(self):
        text = "Giải thích ROE là gì và ROE của HDC năm 2025 là bao nhiêu?"
        raw = (
            Obligation("education-1", "education", concept_id="roe", operation="define", query_text=text),
            Obligation(
                "numeric-roe",
                "document_fact",
                ("HDC",),
                concept_id="roe",
                period="2025",
                operation="coordinate",
                evidence_requirement="document",
                query_text=text,
                requirements=AnswerRequirements(metric_keys=("roe",), operation="lookup"),
            ),
        )
        normalized = normalize_obligations(TurnRequest(text, "numeric-roe", locale="vi"), raw)
        numeric = next(item for item in normalized if item.obligation_id == "numeric-roe")
        self.assertEqual(numeric.requirements.metric_keys, ("roe",))
        self.assertEqual(numeric.requirements.operation, "lookup")
