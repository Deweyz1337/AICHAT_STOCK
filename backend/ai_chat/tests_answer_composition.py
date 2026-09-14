from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from datetime import date
from unittest import TestCase

from django.test import TestCase as DjangoTestCase

from ai_chat.application.answer_composition import compose_answer, guard_presentation
from ai_chat.application.answer_validation import reconcile_answer_obligations, validate_answer_obligations
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.application.service import ChatApplicationService
from ai_chat.domain.contracts import Answer, AnswerRequirements, EvidenceReceipt, Obligation, TurnRequest
from ai_chat.domain.contracts import AuthorizationContext
from ai_chat.infrastructure.repository import ChatTurnRepository
from ai_chat.application.executor import DeterministicExecutor

from ai_chat.tests_request_pipeline import _Financial as _PipelineFinancial


def _receipt(evidence_id: str, scope: str = "consolidated", **metadata) -> EvidenceReceipt:
    return EvidenceReceipt(
        evidence_id=evidence_id,
        source_type="document_chunk",
        source_ref=f"urn:{evidence_id}",
        claim_scope=metadata.pop("claim_scope", evidence_id),
        metadata={"scope": scope, **metadata},
    )


class FinalAnswerCompositionTests(TestCase):
    def test_roster_intent_survives_coordinate_or_list_planner_variants(self):
        cases = (
            ("ABC có những cổ đông lớn nào?", "coordinate"),
            ("Liệt kê cổ đông lớn của ABC.", "list"),
        )
        for query, planner_operation in cases:
            with self.subTest(query=query):
                normalized = normalize_obligations(
                    TurnRequest(query, "roster-variant", ticker="ABC"),
                    (Obligation(
                        "semantic-1", "document_fact", entities=("ABC",),
                        operation=planner_operation, query_text=query,
                    ),),
                )
                item = normalized[0]
                self.assertEqual(item.requirements.qualitative_concept, "ownership_shareholders")
                self.assertEqual(item.requirements.operation, "list")
                self.assertTrue(item.requirements.completeness_required)

        explanation = normalize_obligations(
            TurnRequest("Cổ đông lớn thay đổi thế nào trong năm 2025?", "roster-explanation", ticker="ABC"),
            (Obligation(
                "semantic-1", "document_fact", entities=("ABC",),
                operation="coordinate", query_text="Cổ đông lớn thay đổi thế nào trong năm 2025?",
            ),),
        )[0]
        self.assertNotEqual(explanation.requirements.operation, "list")

    def test_implicit_roster_quote_only_is_reference_even_when_source_validator_passed(self):
        query = "ABC có những cổ đông lớn nào?"
        normalized = normalize_obligations(
            TurnRequest(query, "implicit-roster-authority", ticker="ABC"),
            (Obligation(
                "semantic-1", "document_fact", entities=("ABC",),
                operation="coordinate", query_text=query,
            ),),
        )
        answer = Answer(
            "full", "Tài liệu ghi nhận cổ đông của ABC.", "document_explanation",
            claims=({
                "claim_id": "shareholder-quote", "obligation_id": "semantic-1",
                "concept_id": "ownership_shareholders", "ticker": "ABC",
                "quote": "SK không còn là cổ đông lớn của Công ty.",
                "evidence_ids": ["e-shareholder-quote"],
            },),
            evidence=(_receipt(
                "e-shareholder-quote", claim_scope="shareholder-quote",
                period_end="2025-12-31",
            ),),
            routing_metadata={
                "semantic_validation": {"obligations": [{
                    "obligation_id": "semantic-1", "passed": True, "failures": [],
                }]},
            },
        )
        final = reconcile_answer_obligations(answer, normalized)
        authority = final.routing_metadata["answer_authority"]
        self.assertEqual(final.state, "insufficient")
        self.assertEqual(authority["reference_claim_indices"], [0])
        self.assertEqual(authority["direct_obligation_ids"], [])

    def test_maximum_quote_only_is_reference_and_typed_ranking_can_answer(self):
        query = "Công ty liên kết nào có giá trị đầu tư lớn nhất của ABC?"
        obligation = Obligation(
            "associates-max", "relationship", entities=("ABC",), operation="maximum",
            relation_predicates=("HAS_ASSOCIATE",), query_text=query,
        )
        normalized = normalize_obligations(
            TurnRequest(query, "maximum-reference", ticker="ABC"), (obligation,),
        )
        quote_answer = Answer(
            "full", "", "document_explanation",
            claims=({
                "claim_id": "associate-table", "obligation_id": "associates-max",
                "concept_id": "associates", "ticker": "ABC",
                "quote": "| Techcombank | 100 | Cholimex | 20 |",
                "evidence_ids": ["e-associate-table"],
            },),
            evidence=(_receipt("e-associate-table", claim_scope="associate-table"),),
            routing_metadata={
                "semantic_validation": {"obligations": [{
                    "obligation_id": "associates-max", "passed": True, "failures": [],
                }]},
            },
        )
        quote_final = reconcile_answer_obligations(quote_answer, normalized)
        self.assertEqual(quote_final.state, "insufficient")
        self.assertEqual(quote_final.routing_metadata["answer_authority"]["reference_claim_indices"], [0])

        ranked_answer = replace(
            quote_answer,
            claims=({
                **quote_answer.claims[0], "claim_type": "ranking", "operation": "maximum",
                "winner_name": "Techcombank", "value": "100",
            },),
        )
        ranked_final = reconcile_answer_obligations(ranked_answer, normalized)
        self.assertEqual(ranked_final.state, "full")
        self.assertEqual(ranked_final.routing_metadata["answer_authority"]["direct_obligation_ids"], ["associates-max"])

    def test_contribution_synonym_keeps_associate_lookup_as_support(self):
        query = "Công ty liên kết nào đang tạo ra phần lớn lợi nhuận từ công ty liên kết của ABC?"
        normalized = normalize_obligations(
            TurnRequest(query, "contribution-synonym", ticker="ABC"),
            (
                Obligation(
                    "semantic-1", "relationship", entities=("ABC",), operation="maximum",
                    relation_predicates=("HAS_ASSOCIATE",), query_text=query,
                ),
                Obligation(
                    "semantic-2", "structured_fact", entities=("ABC",),
                    concept_id="share_of_profit_from_associates", operation="breakdown",
                    query_text=query,
                ),
            ),
        )
        source = next(item for item in normalized if item.obligation_id == "semantic-1")
        self.assertEqual(source.answer_role, "support")
        data_step = next(item for item in normalized if item.obligation_id == "semantic-2")
        self.assertEqual(data_step.answer_role, "support")
        residual = next(item for item in normalized if item.obligation_id == "unexecuted-analysis")
        self.assertEqual(residual.requirements.unresolved, ("entity_contribution_analysis_unsupported",))

        answer = Answer(
            "partial", "", "document_explanation",
            claims=({
                "claim_id": "associate-source", "obligation_id": "semantic-1",
                "concept_id": "associates", "quote": "| Techcombank | 100 |",
                "evidence_ids": ["e-associate-source"],
            },),
            evidence=(_receipt("e-associate-source", claim_scope="associate-source"),),
            routing_metadata={
                "semantic_validation": {"obligations": [{
                    "obligation_id": "semantic-1", "passed": True, "failures": [],
                }]},
            },
        )
        final = reconcile_answer_obligations(answer, normalized)
        source_authority = next(
            item for item in final.routing_metadata["answer_authority"]["obligations"]
            if item["obligation_id"] == "semantic-1"
        )
        self.assertTrue(source_authority["reference_only"])
        self.assertNotIn("obligation_unanswered", final.routing_metadata["answer_authority"]["residual_reasons"])
        self.assertEqual(
            final.routing_metadata["answer_authority"]["residual_reasons"],
            ["entity_contribution_analysis_unsupported"],
        )

        explicit_amount_query = (
            "Công ty liên kết nào tạo ra phần lớn lợi nhuận và lợi nhuận là bao nhiêu của ABC?"
        )
        explicit_amount = normalize_obligations(
            TurnRequest(explicit_amount_query, "contribution-amount", ticker="ABC"),
            (
                Obligation(
                    "semantic-1", "relationship", entities=("ABC",), operation="maximum",
                    relation_predicates=("HAS_ASSOCIATE",), query_text=explicit_amount_query,
                ),
                Obligation(
                    "semantic-2", "structured_fact", entities=("ABC",),
                    concept_id="share_of_profit_from_associates", operation="lookup",
                    query_text=explicit_amount_query,
                ),
            ),
        )
        self.assertEqual(
            next(item for item in explicit_amount if item.obligation_id == "semantic-2").answer_role,
            "direct",
        )

    def test_research_gap_does_not_promote_empty_execution_reasons(self):
        research = Obligation(
            "research", "research", entities=("ABC",), evidence_requirement="research",
            requirements=AnswerRequirements(
                required_concepts=("associates",), qualitative_concept="associates",
                unresolved=("entity_contribution_analysis_unsupported",),
            ),
        )
        independent = Obligation(
            "revenue", "structured_fact", entities=("ABC",),
            requirements=AnswerRequirements(
                metric_keys=("net_revenue",),
                unresolved=("financial_requirement_unresolved",),
            ),
        )
        answer = Answer(
            "partial", "", "document_explanation",
            routing_metadata={
                "semantic_validation": {"obligations": [
                    {
                        "obligation_id": "research", "passed": False,
                        "failures": [
                            "obligation_unanswered", "financial_requirement_unresolved",
                            "entities_incomplete",
                        ],
                    },
                    {
                        "obligation_id": "revenue", "passed": False,
                        "failures": ["financial_requirement_unresolved"],
                    },
                ]},
            },
        )
        final = reconcile_answer_obligations(answer, (research, independent))
        authority = final.routing_metadata["answer_authority"]
        by_id = {item["obligation_id"]: item for item in authority["obligations"]}

        self.assertEqual(
            by_id["research"]["reasons"],
            ["entity_contribution_analysis_unsupported"],
        )
        self.assertEqual(
            by_id["revenue"]["reasons"],
            ["financial_requirement_unresolved"],
        )
        self.assertIn("entity_contribution_analysis_unsupported", authority["residual_reasons"])
        self.assertIn("financial_requirement_unresolved", authority["residual_reasons"])
        self.assertNotIn("entities_incomplete", authority["residual_reasons"])

    def test_normalization_marks_relation_roster_as_support_only_without_list_deliverable(self):
        roster = (
            Obligation(
                "semantic-1:subsidiaries", "relationship", entities=("MSN",),
                concept_id="subsidiaries", operation="list", fetch_all=True,
                requirements=AnswerRequirements(
                    required_concepts=("subsidiaries",),
                    qualitative_concept="subsidiaries", operation="list",
                ),
            ),
            Obligation(
                "semantic-1:associates", "relationship", entities=("MSN",),
                concept_id="associates", operation="list", fetch_all=True,
                requirements=AnswerRequirements(
                    required_concepts=("associates",),
                    qualitative_concept="associates", operation="list",
                ),
            ),
        )
        source_only = normalize_obligations(
            TurnRequest(
                "MSN có những công ty con và công ty liên kết nào đóng góp lớn vào kết quả kinh doanh?",
                "normalize-source-only",
            ),
            roster,
        )
        self.assertEqual(
            {item.concept_id: item.answer_role for item in source_only if item.concept_id in {"subsidiaries", "associates"}},
            {"subsidiaries": "support", "associates": "support"},
        )

        explicit_list = normalize_obligations(
            TurnRequest(
                "Liệt kê các công ty con và công ty liên kết của MSN, đồng thời cho biết mức đóng góp vào kết quả kinh doanh.",
                "normalize-list-and-analysis",
            ),
            roster,
        )
        self.assertEqual(
            {item.concept_id: item.answer_role for item in explicit_list if item.concept_id in {"subsidiaries", "associates"}},
            {"subsidiaries": "direct", "associates": "direct"},
        )

    def test_contribution_gap_stays_named_with_or_without_planner_research_step(self):
        query = "MSN có những công ty con và công ty liên kết nào đóng góp lớn vào kết quả kinh doanh?"
        roster = (
            Obligation("subsidiaries", "relationship", entities=("MSN",),
                concept_id="subsidiaries", operation="list", answer_role="support",
                requirements=AnswerRequirements(
                    required_concepts=("subsidiaries",), qualitative_concept="subsidiaries",
                    operation="list", completeness_required=True,
                )),
            Obligation("associates", "relationship", entities=("MSN",),
                concept_id="associates", operation="list", answer_role="support",
                requirements=AnswerRequirements(
                    required_concepts=("associates",), qualitative_concept="associates",
                    operation="list", completeness_required=True,
                )),
        )
        without_research = normalize_obligations(
            TurnRequest(query, "contribution-without-research"), roster,
        )
        residual = next(item for item in without_research if item.obligation_id == "unexecuted-analysis")
        self.assertEqual(
            residual.requirements.unresolved,
            ("entity_contribution_analysis_unsupported",),
        )

        with_research = normalize_obligations(
            TurnRequest(query, "contribution-with-research"),
            roster + (
                Obligation("analysis", "research", entities=("MSN",),
                    operation="lookup", evidence_requirement="research"),
            ),
        )
        self.assertFalse(any(item.obligation_id == "unexecuted-analysis" for item in with_research))
        research = next(item for item in with_research if item.obligation_id == "analysis")
        self.assertEqual(
            research.requirements.unresolved,
            ("entity_contribution_analysis_unsupported",),
        )

    def test_related_roster_is_insufficient_but_keeps_source_scope_and_gap(self):
        subsidiaries = Obligation(
            "subsidiaries", "relationship", concept_id="subsidiaries", fetch_all=True,
            operation="list", answer_role="support",
            requirements=AnswerRequirements(
                required_concepts=("subsidiaries",), qualitative_concept="subsidiaries",
                operation="list", completeness_required=True,
            ),
        )
        associates = Obligation(
            "associates", "relationship", concept_id="associates", fetch_all=True,
            operation="list", answer_role="support",
            requirements=AnswerRequirements(
                required_concepts=("associates",), qualitative_concept="associates",
                operation="list", completeness_required=True,
            ),
        )
        contribution = Obligation(
            "unexecuted-analysis", "document_fact",
            requirements=AnswerRequirements(unresolved=("entity_contribution_analysis_unsupported",)),
        )
        answer = Answer(
            "partial",
            "Chỉ xác nhận được các phần có bằng chứng phù hợp; yêu cầu chưa được đáp ứng đầy đủ.\n| raw table |",
            "document_explanation",
            claims=(
                {
                    "claim_id": "subsidiary-roster",
                    "obligation_id": "subsidiaries",
                    "concept_id": "subsidiaries",
                    "ticker": "MSN",
                    "quote": "| Công ty con | SHERPA |",
                    "evidence_ids": ["e-subs"],
                },
                {
                    "claim_id": "associate-roster",
                    "obligation_id": "associates",
                    "concept_id": "associates",
                    "ticker": "MSN",
                    "quote": "| Công ty liên kết | Techcombank |",
                    "evidence_ids": ["e-assoc"],
                },
            ),
            evidence=(
                _receipt("e-subs", claim_scope="subsidiary-roster", period_end="2026-03-31"),
                _receipt("e-assoc", claim_scope="associate-roster", period_end="2026-03-31"),
            ),
            routing_metadata={
                "semantic_validation": {
                    "obligations": [
                        {"obligation_id": "subsidiaries", "passed": False, "failures": ["completeness_unverified"]},
                        {"obligation_id": "associates", "passed": False, "failures": ["completeness_unverified"]},
                    ],
                },
            },
        )
        final = compose_answer(
            reconcile_answer_obligations(answer, (subsidiaries, associates, contribution)),
            (subsidiaries, associates, contribution),
        )
        presentation = final.routing_metadata["presentation"]

        self.assertEqual(final.state, "insufficient")
        self.assertIn("công ty con", final.text)
        self.assertIn("công ty liên kết", final.text)
        self.assertIn("mức đóng góp", final.text)
        self.assertNotIn("|", final.text)
        self.assertNotIn("Chưa hoàn thành:", final.text)
        self.assertEqual({"e-subs", "e-assoc"}, set(presentation["evidence_ids"]))
        self.assertEqual({"reference"}, {block["kind"] for block in presentation["blocks"] if block["claim_ids"]})
        self.assertTrue(guard_presentation(final, final))

    def test_direct_qualitative_quote_remains_a_full_answer(self):
        obligation = Obligation(
            "policy", "document_fact", concept_id="accounting_policies",
            requirements=AnswerRequirements(
                required_concepts=("accounting_policies",), qualitative_concept="accounting_policies",
            ),
        )
        answer = Answer(
            "full", "Kỳ báo cáo 2025: Theo chính sách, doanh thu được ghi nhận khi chuyển giao.",
            "document_explanation",
            claims=({
                "claim_id": "policy-1", "obligation_id": "policy",
                "concept_id": "accounting_policies", "ticker": "MSN",
                "quote": "Theo chính sách, doanh thu được ghi nhận khi chuyển giao.",
                "attribution": "BCTC MSN",
                "evidence_ids": ["e-policy"],
            },),
            evidence=(_receipt("e-policy", claim_scope="policy-1", period_end="2025-12-31"),),
            routing_metadata={"semantic_validation": {"obligations": [{"obligation_id": "policy", "passed": True, "failures": []}]}},
        )
        final = compose_answer(reconcile_answer_obligations(answer, (obligation,)), (obligation,))

        self.assertEqual(final.state, "full")
        self.assertIn("doanh thu được ghi nhận", final.text)
        self.assertNotIn("Kết quả truy xuất", final.text)
        self.assertTrue(guard_presentation(final, final))

    def test_explicit_list_goal_remains_partial_when_contribution_is_unavailable(self):
        list_obligation = Obligation(
            "list-subsidiaries", "relationship", operation="list", concept_id="subsidiaries",
            fetch_all=True,
            requirements=AnswerRequirements(
                required_concepts=("subsidiaries",), qualitative_concept="subsidiaries",
                operation="list", completeness_required=True,
            ),
        )
        residual = Obligation(
            "unexecuted-analysis", "document_fact",
            requirements=AnswerRequirements(unresolved=("entity_contribution_analysis_unsupported",)),
        )
        answer = Answer(
            "full", "", "document_explanation",
            claims=({
                "claim_id": "list-1", "obligation_id": "list-subsidiaries", "concept_id": "subsidiaries",
                "ticker": "MSN", "members": ["SHERPA", "CrownX"], "complete": True,
                "evidence_ids": ["e-list"],
            },),
            evidence=(_receipt("e-list", claim_scope="list-1", period_end="2026-03-31"),),
            routing_metadata={"semantic_validation": {"obligations": [{"obligation_id": "list-subsidiaries", "passed": True}]}},
        )
        final = compose_answer(reconcile_answer_obligations(answer, (list_obligation, residual)), (list_obligation, residual))

        self.assertEqual(final.state, "partial")
        self.assertIn("SHERPA", final.text)
        self.assertIn("mức đóng góp", final.text)
        self.assertEqual("result", next(block["kind"] for block in final.routing_metadata["presentation"]["blocks"] if block["claim_ids"]))
        self.assertTrue(guard_presentation(final, final))

    def test_mixed_education_claim_is_preserved_when_financial_part_is_partial(self):
        education = Obligation("education", "education", concept_id="pe_ratio")
        financial = Obligation(
            "revenue", "structured_fact",
            requirements=AnswerRequirements(metric_keys=("net_revenue",)),
        )
        answer = Answer(
            "partial", "Định nghĩa P/E\nDoanh thu thuần: chưa đủ kỳ", "financial_fact",
            claims=(
                {"claim_id": "edu-1", "output_type": "education", "topic_id": "pe_ratio", "evidence_ids": ["e-edu"]},
                {"claim_id": "rev-1", "obligation_id": "revenue", "metric": "net_revenue", "label": "Doanh thu thuần", "value": "100", "unit": "VND", "period": "2025-12-31", "evidence_ids": ["e-rev"]},
            ),
            evidence=(
                _receipt("e-edu", claim_scope="edu-1"),
                _receipt("e-rev", claim_scope="rev-1", period_end="2025-12-31"),
            ),
            routing_metadata={"semantic_validation": {"obligations": [{"obligation_id": "revenue", "passed": False, "failures": ["period_not_exact"]}]}},
        )
        final = compose_answer(reconcile_answer_obligations(answer, (education, financial)), (education, financial), locale="en")

        self.assertEqual(final.state, "partial")
        self.assertIn("education", final.routing_metadata["answer_authority"]["direct_obligation_ids"])
        self.assertIn("P/E", final.text)
        self.assertEqual(2, len(final.routing_metadata["presentation"]["claim_refs"]))
        self.assertTrue(guard_presentation(final, final))

    def test_missing_operand_cannot_remain_conditional(self):
        obligation = Obligation(
            "growth", "comparison", operation="percentage_change",
            requirements=AnswerRequirements(
                metric_keys=("net_revenue",), operation="percentage_change",
                requested_periods=(date(2024, 12, 31), date(2025, 12, 31)),
            ),
        )
        answer = Answer(
            "conditional", "Doanh thu thuần: 1.000.000.000 VND",
            "financial_fact",
            claims=({
                "claim_id": "revenue-2024", "obligation_id": "growth", "metric": "net_revenue",
                "label": "Doanh thu thuần", "ticker": "MSN", "value": "1000000000", "unit": "VND",
                "period": "2024-12-31", "evidence_ids": ["e-revenue"],
            },),
            evidence=(_receipt("e-revenue", claim_scope="revenue-2024", period_end="2024-12-31"),),
            routing_metadata={
                "semantic_validation": {"obligations": [{"obligation_id": "growth", "passed": False, "failures": ["operation_incomplete"]}]},
                "operation_failures": ["calculation_requires_two_operands:percentage_change:net_revenue"],
            },
        )
        final = compose_answer(reconcile_answer_obligations(answer, (obligation,)), (obligation,))

        self.assertEqual(final.state, "insufficient")
        self.assertNotIn("conditional", final.text.casefold())
        self.assertIn("Chưa đủ hai số liệu", final.text)
        self.assertIn("1 tỷ VND", final.text)
        self.assertTrue(guard_presentation(final, final))

    def test_explicit_amount_plus_growth_keeps_amount_direct_when_growth_is_missing(self):
        query = "Doanh thu thuần DGW năm 2025 là bao nhiêu và tăng bao nhiêu phần trăm so với năm 2024?"
        normalized = normalize_obligations(
            TurnRequest(query, "amount-growth-normalize", ticker="DGW"),
            (Obligation(
                "growth", "structured_fact", ("DGW",), concept_id="net_revenue",
                period="2025", operation="percentage_change", query_text=query,
            ),),
        )
        growth = next(item for item in normalized if item.obligation_id == "growth")
        amount = next(item for item in normalized if item.obligation_id == "growth:amount")
        self.assertEqual(growth.requirements.operation, "percentage_change")
        self.assertEqual(amount.requirements.operation, "lookup")
        self.assertEqual(amount.requirements.requested_periods, (date(2025, 12, 31),))

        answer = Answer(
            "partial", "Doanh thu thuần DGW: 250 tỷ VND", "financial_fact",
            claims=(
                {
                    "claim_id": "growth-current", "obligation_id": "growth",
                    "metric": "net_revenue", "label": "Doanh thu thuần", "ticker": "DGW",
                    "value": "250000000000", "unit": "VND", "period": "2025-12-31",
                    "evidence_ids": ["e-growth-current"],
                },
                {
                    "claim_id": "amount-current", "obligation_id": "growth:amount",
                    "metric": "net_revenue", "label": "Doanh thu thuần", "ticker": "DGW",
                    "value": "250000000000", "unit": "VND", "period": "2025-12-31",
                    "evidence_ids": ["e-amount-current"],
                },
            ),
            evidence=(
                _receipt("e-growth-current", claim_scope="growth-current", period_end="2025-12-31"),
                _receipt("e-amount-current", claim_scope="amount-current", period_end="2025-12-31"),
            ),
            routing_metadata={
                "semantic_validation": {
                    "obligations": [
                        {"obligation_id": "growth", "passed": False, "failures": ["operation_incomplete"]},
                        {"obligation_id": "growth:amount", "passed": True, "failures": []},
                    ],
                },
                "operation_failures": ["calculation_requires_two_operands:percentage_change:net_revenue"],
            },
        )
        final = compose_answer(reconcile_answer_obligations(answer, normalized), normalized)

        self.assertEqual(final.state, "partial")
        authority = final.routing_metadata["answer_authority"]
        self.assertIn("growth:amount", authority["direct_obligation_ids"])
        self.assertIn(0, authority["reference_claim_indices"])
        self.assertIn("250 tỷ VND", final.text)
        self.assertIn("Chưa đủ hai số liệu", final.text)

    def test_amount_period_follows_the_amount_clause_for_either_requested_year(self):
        cases = (
            (
                "Doanh thu DGW năm 2024 là bao nhiêu và năm 2025 tăng bao nhiêu % so với 2024?",
                date(2024, 12, 31),
            ),
            (
                "Doanh thu DGW năm 2025 là bao nhiêu và tăng bao nhiêu % so với năm 2024?",
                date(2025, 12, 31),
            ),
        )
        for query, expected_period in cases:
            with self.subTest(query=query):
                normalized = normalize_obligations(
                    TurnRequest(query, "amount-period-normalize", ticker="DGW"),
                    (Obligation(
                        "growth", "structured_fact", ("DGW",), concept_id="net_revenue",
                        period="2025", operation="percentage_change", query_text=query,
                    ),),
                )
                amount = next(item for item in normalized if item.obligation_id == "growth:amount")
                self.assertEqual(amount.period, expected_period.isoformat())
                self.assertEqual(amount.requirements.requested_periods, (expected_period,))
                self.assertNotIn("amount_period_unresolved", amount.requirements.unresolved)

    def test_amount_period_stays_unresolved_without_an_amount_clause_period(self):
        query = "Doanh thu DGW là bao nhiêu và tăng bao nhiêu % so với năm 2024 và năm 2025?"
        normalized = normalize_obligations(
            TurnRequest(query, "amount-period-ambiguous", ticker="DGW"),
            (Obligation(
                "growth", "structured_fact", ("DGW",), concept_id="net_revenue",
                period="2025", operation="percentage_change", query_text=query,
            ),),
        )
        amount = next(item for item in normalized if item.obligation_id == "growth:amount")
        self.assertIsNone(amount.period)
        self.assertEqual(amount.requirements.requested_periods, ())
        self.assertIn("amount_period_unresolved", amount.requirements.unresolved)

    def test_pure_cause_marks_numeric_steps_as_support_but_amount_cause_keeps_amount_direct(self):
        pure_query = "Vì sao doanh thu thuần DGW năm 2025 tăng so với năm 2024?"
        pure_items = normalize_obligations(
            TurnRequest(pure_query, "cause-support"),
            (
                Obligation("current", "structured_fact", ("DGW",), concept_id="net_revenue",
                    period="2025", operation="lookup", query_text=pure_query),
                Obligation("prior", "structured_fact", ("DGW",), concept_id="net_revenue",
                    period="2024", operation="lookup", query_text=pure_query),
                Obligation("cause", "research", ("DGW",), period="2025",
                    evidence_requirement="research", query_text=pure_query),
            ),
        )
        self.assertEqual(
            {item.obligation_id: item.answer_role for item in pure_items
             if item.kind == "structured_fact"},
            {"current": "support", "prior": "support"},
        )
        research = next(item for item in pure_items if item.kind == "research")
        self.assertIn("causal_analysis_unsupported", research.requirements.unresolved)

        amount_query = "Doanh thu thuần DGW năm 2025 là bao nhiêu và vì sao tăng so với năm 2024?"
        amount_items = normalize_obligations(
            TurnRequest(amount_query, "cause-amount"),
            (
                Obligation("growth", "comparison", ("DGW",), concept_id="net_revenue",
                    period="2025", operation="percentage_change", query_text=amount_query),
                Obligation("cause", "research", ("DGW",), period="2025",
                    evidence_requirement="research", query_text=amount_query),
            ),
        )
        amount = next(item for item in amount_items if item.obligation_id == "growth:amount")
        self.assertEqual(amount.answer_role, "direct")
        self.assertEqual(amount.requirements.requested_periods, (date(2025, 12, 31),))
        self.assertNotIn("causal_analysis_unsupported", amount.requirements.unresolved)
        self.assertIn(
            "causal_analysis_unsupported",
            next(item for item in amount_items if item.obligation_id == "cause").requirements.unresolved,
        )

    def test_pure_cause_authority_keeps_numeric_claims_as_references(self):
        query = "Vì sao doanh thu thuần DGW năm 2025 tăng so với năm 2024?"
        items = normalize_obligations(
            TurnRequest(query, "cause-authority"),
            (
                Obligation("current", "structured_fact", ("DGW",), concept_id="net_revenue",
                    period="2025", operation="lookup", query_text=query),
                Obligation("prior", "structured_fact", ("DGW",), concept_id="net_revenue",
                    period="2024", operation="lookup", query_text=query),
                Obligation("cause", "research", ("DGW",), period="2025",
                    evidence_requirement="research", query_text=query),
            ),
        )
        answer = Answer(
            "partial",
            "Doanh thu thuần DGW: 26.631,5 tỷ VND; 22.078,8 tỷ VND.",
            "financial_fact",
            claims=(
                {
                    "claim_id": "revenue-current", "obligation_id": "current",
                    "metric": "net_revenue", "label": "Doanh thu thuần", "ticker": "DGW",
                    "value": "26631545770247", "unit": "VND", "period": "2025-12-31",
                    "evidence_ids": ["e-current"],
                },
                {
                    "claim_id": "revenue-prior", "obligation_id": "prior",
                    "metric": "net_revenue", "label": "Doanh thu thuần", "ticker": "DGW",
                    "value": "22078832142166", "unit": "VND", "period": "2024-12-31",
                    "evidence_ids": ["e-prior"],
                },
            ),
            evidence=(
                _receipt("e-current", claim_scope="revenue-current", period_end="2025-12-31"),
                _receipt("e-prior", claim_scope="revenue-prior", period_end="2024-12-31"),
            ),
        )
        final = reconcile_answer_obligations(answer, items)
        authority = final.routing_metadata["answer_authority"]
        self.assertEqual(final.state, "insufficient")
        self.assertEqual(authority["direct_obligation_ids"], [])
        self.assertEqual(authority["reference_claim_indices"], [0, 1])
        self.assertIn("causal_analysis_unsupported", authority["residual_reasons"])

        supported_cause = reconcile_answer_obligations(
            replace(
                answer,
                state="full",
                claims=answer.claims + ({
                    "claim_id": "cause-result", "obligation_id": "cause",
                    "claim_type": "research", "cause": "Mở rộng kênh phân phối",
                    "evidence_ids": ["e-cause"],
                },),
                evidence=answer.evidence + (
                    _receipt("e-cause", claim_scope="cause-result"),
                ),
            ),
            items,
        )
        self.assertEqual(supported_cause.state, "full")
        self.assertIn("cause", supported_cause.routing_metadata["answer_authority"]["direct_obligation_ids"])

    def test_incomplete_quote_only_roster_is_reference_but_typed_members_stay_partial(self):
        obligation = Obligation(
            "shareholders", "document_fact", concept_id="ownership_shareholders",
            operation="list", fetch_all=True,
            requirements=AnswerRequirements(
                required_concepts=("ownership_shareholders",),
                qualitative_concept="ownership_shareholders",
                operation="list", completeness_required=True,
            ),
        )

        def reconcile(claim):
            answer = Answer(
                "partial", "", "document_explanation",
                claims=(claim,),
                evidence=(_receipt("e-shareholders", claim_scope="shareholders"),),
                routing_metadata={
                    "semantic_validation": {
                        "obligations": [{
                            "obligation_id": "shareholders",
                            "passed": False,
                            "failures": ["operation_incomplete"],
                        }],
                    },
                },
            )
            return reconcile_answer_obligations(answer, (obligation,))

        quote_only = reconcile({
            "claim_id": "shareholders-quote",
            "obligation_id": "shareholders",
            "concept_id": "ownership_shareholders",
            "quote": "SK không còn là cổ đông lớn của Công ty.",
            "evidence_ids": ["e-shareholders"],
        })
        quote_authority = quote_only.routing_metadata["answer_authority"]
        self.assertEqual(quote_only.state, "insufficient")
        self.assertEqual(quote_authority["direct_obligation_ids"], [])
        self.assertEqual(quote_authority["reference_claim_indices"], [0])
        self.assertTrue(quote_authority["obligations"][0]["reference_only"])

        structured = reconcile({
            "claim_id": "shareholders-roster",
            "obligation_id": "shareholders",
            "concept_id": "ownership_shareholders",
            "members": ["SK", "Norges Bank"],
            "complete": False,
            "evidence_ids": ["e-shareholders"],
        })
        structured_authority = structured.routing_metadata["answer_authority"]
        self.assertEqual(structured.state, "partial")
        self.assertEqual(structured_authority["direct_obligation_ids"], [])
        self.assertEqual(structured_authority["partial_obligation_ids"], ["shareholders"])
        self.assertEqual(structured_authority["reference_claim_indices"], [])

    def test_relation_role_validator_rejects_wrong_or_mixed_canonical_predicates(self):
        obligation = Obligation(
            "associates", "relationship", concept_id="associates",
            relation_predicates=("HAS_ASSOCIATE",),
            requirements=AnswerRequirements(
                required_concepts=("associates",), qualitative_concept="associates",
            ),
        )

        def validate(predicate):
            receipt = _receipt("e-role", claim_scope="role-1", predicate=predicate)
            answer = Answer(
                "full", "", "document_explanation",
                claims=({
                    "claim_id": "role-1", "obligation_id": "associates",
                    "concept_id": "associates", "predicate": predicate,
                    "evidence_ids": ["e-role"],
                },),
                evidence=(receipt,),
            )
            return validate_answer_obligations(
                TurnRequest("công ty liên kết", "role-validation"),
                answer,
                obligations=(obligation,),
            )

        wrong = validate("HAS_SHAREHOLDER")
        self.assertEqual(wrong.state, "insufficient")
        self.assertIn("role_mismatch", wrong.routing_metadata["semantic_validation"]["rejected_claims"][0]["reasons"])

        mixed = validate(["HAS_ASSOCIATE", "HAS_SHAREHOLDER"])
        self.assertEqual(mixed.state, "insufficient")
        self.assertIn("role_mismatch", mixed.routing_metadata["semantic_validation"]["rejected_claims"][0]["reasons"])

        financial_field = validate("carrying_amount")
        rejected = financial_field.routing_metadata["semantic_validation"].get("rejected_claims", ())
        self.assertFalse(rejected)

    def test_percentage_difference_uses_percentage_points_dimension(self):
        obligation = Obligation(
            "margin-difference", "comparison", operation="difference",
            entities=("MSN",),
            requirements=AnswerRequirements(
                metric_keys=("gross_margin",), operation="difference",
                requested_periods=(date(2024, 12, 31), date(2025, 12, 31)),
                requested_unit="pp",
            ),
        )
        operands = [
            {
                "claim_type": "source", "metric": "gross_margin", "ticker": "MSN",
                "value": "5", "unit": "%", "period": "2024-12-31",
                "evidence_ids": ["e-margin-2024"],
            },
            {
                "claim_type": "source", "metric": "gross_margin", "ticker": "MSN",
                "value": "3", "unit": "%", "period": "2025-12-31",
                "evidence_ids": ["e-margin-2025"],
            },
        ]
        evidence = (
            _receipt("e-margin-2024", claim_scope="margin-2024", period_end="2024-12-31", metric="gross_margin", unit="%", ticker="MSN"),
            _receipt("e-margin-2025", claim_scope="margin-2025", period_end="2025-12-31", metric="gross_margin", unit="%", ticker="MSN"),
        )

        def answer(unit):
            return Answer(
                "full", "", "financial_fact",
                claims=({
                    "claim_id": "margin-difference-1", "obligation_id": "margin-difference",
                    "claim_type": "derived", "operation": "difference", "metric": "gross_margin",
                    "ticker": "MSN", "value": "2", "unit": unit, "operands": operands,
                    "evidence_ids": ["e-margin-2024", "e-margin-2025"],
                },),
                evidence=evidence,
            )

        valid = validate_answer_obligations(
            TurnRequest("Biên lợi nhuận gộp năm 2024 trừ năm 2025", "pp-valid"),
            answer("điểm phần trăm"), obligations=(obligation,),
        )
        self.assertEqual(valid.state, "full")
        self.assertTrue(valid.routing_metadata["semantic_validation"]["passed"])

        wrong_dimension = validate_answer_obligations(
            TurnRequest("Biên lợi nhuận gộp năm 2024 trừ năm 2025", "pp-wrong"),
            answer("%"), obligations=(obligation,),
        )
        self.assertEqual(wrong_dimension.state, "insufficient")
        self.assertIn(
            "claims_rejected",
            wrong_dimension.routing_metadata["semantic_validation"]["failures"],
        )

    def test_guard_rejects_mutated_text_state_unit_sign_and_extra_number(self):
        obligation = Obligation(
            "loss", "structured_fact", operation="lookup",
            requirements=AnswerRequirements(metric_keys=("net_income_after_tax",)),
        )
        answer = Answer(
            "full", "",
            "financial_fact",
            claims=({
                "claim_id": "loss-1", "obligation_id": "loss", "metric": "net_income_after_tax",
                "label": "Lợi nhuận sau thuế", "ticker": "MSN", "value": "-500000000",
                "unit": "VND", "period": "2025-12-31", "scope": "consolidated",
                "evidence_ids": ["e-loss"],
            },),
            evidence=(_receipt("e-loss", claim_scope="loss-1", period_end="2025-12-31"),),
            routing_metadata={"semantic_validation": {"obligations": [{"obligation_id": "loss", "passed": True}]}},
        )
        final = compose_answer(reconcile_answer_obligations(answer, (obligation,)), (obligation,))
        self.assertTrue(guard_presentation(final, final))

        for label, mutate in (
            ("sign", lambda block: block.update(text=block["text"].replace("-", ""))),
            ("unit", lambda block: block.update(text=block["text"].replace("VND", ""))),
            ("period", lambda block: block.update(text=block["text"].replace("2025-12-31", ""))),
            ("extra", lambda block: block.update(text=block["text"] + " 999")),
        ):
            with self.subTest(label=label):
                routing = deepcopy(final.routing_metadata)
                mutate(routing["presentation"]["blocks"][0])
                mutated_text = "\n\n".join(
                    block["text"] for block in routing["presentation"]["blocks"] if block.get("text")
                )
                mutated = replace(final, text=mutated_text, routing_metadata=routing)
                self.assertFalse(guard_presentation(final, mutated), msg=f"original={final.text!r}; mutated={mutated.text!r}")

        state_mutation = replace(final, state="insufficient")
        self.assertFalse(guard_presentation(final, state_mutation))


class FinalPublishContractTests(DjangoTestCase):
    def test_publish_snapshot_and_token_share_composed_answer_text_and_protocol(self):
        repository = ChatTurnRepository()
        financial = _PipelineFinancial()
        service = ChatApplicationService(repository, DeterministicExecutor(financial))
        auth = AuthorizationContext("public", "composition-publish-test", "internal")
        request = TurnRequest(
            "Tổng tài sản ACB năm 2025 là bao nhiêu?",
            "composition-publish-1",
            capability_id="financial_fact",
        )
        turn, created = service.admit(auth, request)
        self.assertTrue(created)
        published = service.run(auth, turn)
        published.refresh_from_db()

        self.assertEqual(published.status, "completed", (published.status, published.error_code, published.error_message, published.answer_payload))
        token = published.events.get(event_type="token")
        self.assertEqual(published.answer_text, token.payload["text"])
        self.assertEqual(published.answer_payload["state"], published.answer_payload["routing"]["presentation"]["state"])
        self.assertEqual("answer-content-v1", published.answer_payload["routing"]["presentation"]["version"])
        self.assertEqual(
            published.answer_text,
            "\n\n".join(
                block["text"]
                for block in published.answer_payload["routing"]["presentation"]["blocks"]
                if block.get("text")
            ),
        )

    def test_running_pipeline_marks_missing_metric_partial_and_retains_available_result(self):
        class PartialFinancial(_PipelineFinancial):
            def fetch_facts(self, ticker, metric_keys, as_of, **kwargs):
                payload = super().fetch_facts(ticker, metric_keys, as_of, **kwargs)
                payload["facts"] = payload["facts"][:1]
                payload["missing_metrics"] = list(metric_keys[1:])
                return payload

        repository = ChatTurnRepository()
        service = ChatApplicationService(repository, DeterministicExecutor(PartialFinancial()))
        auth = AuthorizationContext("public", "composition-partial-test", "internal")
        request = TurnRequest(
            "ROE và ROA của FPT năm 2025 là bao nhiêu?",
            "composition-publish-partial-1",
        )
        turn, _ = service.admit(auth, request)
        published = service.run(auth, turn)
        published.refresh_from_db()

        self.assertEqual(published.status, "completed", (published.status, published.error_code, published.error_message, published.answer_payload))
        self.assertEqual(published.answer_payload["state"], "partial")
        self.assertNotIn("conditional", published.answer_text.casefold())
        self.assertIn("ROE", published.answer_text)
        self.assertEqual(published.answer_text, published.events.get(event_type="token").payload["text"])
