from __future__ import annotations

from dataclasses import replace
from datetime import date
from unittest import TestCase

from ai_chat.application.answer_composition import compose_answer, guard_presentation
from ai_chat.application.answer_validation import reconcile_answer_obligations, validate_answer_obligations
from ai_chat.domain.contracts import Answer, AnswerRequirements, AuthorizationContext, EvidenceReceipt, Obligation, TurnRequest


QUERY = "DGW doanh thu thuần năm 2025 theo hai nguồn đã đối chiếu."


def _comparison_obligation(query: str = QUERY) -> Obligation:
    return Obligation(
        obligation_id="comparison-1",
        kind="structured_fact",
        entities=("DGW",),
        concept_id="net_revenue",
        operation="source_arbitration",
        query_text=query,
        requirements=AnswerRequirements(
            metric_keys=("net_revenue",),
            operation="source_arbitration",
            requested_period=date(2025, 12, 31),
            requested_scope="consolidated",
        ),
    )


def _claim(index: int, evidence_id: str, *, value: str = "1000000", operation: str | None = None) -> dict:
    claim = {
        "claim_id": f"claim-{index}",
        "claim_type": "direct" if index == 0 else "observed",
        "evidence_ids": [evidence_id],
        "metric": "net_revenue",
        "period": "FY" if index == 0 else "2025-12-31",
        "period_end": "2025-12-31",
        "period_kind": "annual" if index == 0 else None,
        "scope": "consolidated",
        "ticker": "DGW",
        "unit": "VND",
        "value": value,
        "verification_status": "verified",
        "verified": True,
        "obligation_id": "comparison-1",
    }
    if operation:
        claim["operation"] = operation
        claim["source_comparison_source"] = True
    return claim


def _receipt(evidence_id: str, source_ref: str, *, value: str = "1000000") -> EvidenceReceipt:
    return EvidenceReceipt(
        evidence_id=evidence_id,
        source_type="typed_financial_table_cell",
        source_ref=source_ref,
        claim_scope="net_revenue",
        metadata={
            "metric": "net_revenue",
            "ticker": "DGW",
            "period": "2025-12-31",
            "period_end": "2025-12-31",
            "period_kind": "annual",
            "scope": "consolidated",
            "unit": "VND",
            "value": value,
            "verification_status": "verified",
        },
    )


def _compose(source_refs: tuple[str, str], *, values: tuple[str, str] = ("1000000", "1000000")) -> Answer:
    claims = (
        _claim(0, "evidence-0", value=values[0]),
        _claim(1, "evidence-1", value=values[1], operation="source_arbitration"),
    )
    receipts = (
        _receipt("evidence-0", source_refs[0], value=values[0]),
        _receipt("evidence-1", source_refs[1], value=values[1]),
    )
    answer = Answer(
        state="full",
        text="",
        capability_id="document_explanation",
        claims=claims,
        evidence=receipts,
        routing_metadata={"source_comparison_query": QUERY},
    )
    obligation = _comparison_obligation()
    request = TurnRequest(QUERY, "source-presentation-test", ticker="DGW", locale="vi")
    validated = validate_answer_obligations(request, answer, obligations=(obligation,))
    reconciled = reconcile_answer_obligations(validated, (obligation,))
    return compose_answer(reconciled, (obligation,))


class SourceComparisonPresentationTests(TestCase):
    def test_borrower_topic_id_dispatches_to_document_adapter_before_typed_planner(self):
        from ai_chat.infrastructure.knowledge import DjangoFinancialNoteKnowledgeRepositoryV2

        class FakeQualitativeAdapter:
            def __init__(self):
                self.called = None

            def answer(self, text, *, ticker, auth, retrieval_filter, concept_id, operation):
                self.called = {
                    "text": text,
                    "ticker": ticker,
                    "concept_id": concept_id,
                    "operation": operation,
                    "filter": retrieval_filter,
                }
                return Answer("partial", "Đã đọc nguồn tài liệu.", "document_explanation")

        obligation = Obligation(
            obligation_id="borrower-1",
            kind="document_fact",
            entities=("MBB",),
            concept_id="borrower_companies",
            operation="list",
            query_text="MBB cho những doanh nghiệp nào vay vốn tại ngày 31/03/2026?",
            requirements=AnswerRequirements(
                required_concepts=("borrower_companies",),
                operation="list",
                requested_period=date(2026, 3, 31),
                completeness_required=True,
            ),
        )
        adapter = FakeQualitativeAdapter()
        repository = object.__new__(DjangoFinancialNoteKnowledgeRepositoryV2)
        repository.corpus_id = "test-corpus"
        repository.qualitative = adapter
        result = repository.answer(
            obligation.query_text,
            ticker="MBB",
            auth=AuthorizationContext("public", "dispatch-test"),
            obligation=obligation,
        )
        self.assertEqual(result.text, "Đã đọc nguồn tài liệu.")
        self.assertIsNotNone(adapter.called)
        self.assertEqual(adapter.called["concept_id"], "borrower_companies")
        self.assertEqual(adapter.called["operation"], "list")

    def test_same_publication_r1_r2_duplicate_is_one_visible_block_with_all_refs(self):
        final = _compose((
            "https://issuer.example/report.pdf#page=10",
            "https://issuer.example/report.pdf#page=11",
        ))
        presentation = final.routing_metadata["presentation"]
        result_blocks = [block for block in presentation["blocks"] if block.get("kind") in {"result", "reference"}]
        self.assertEqual(len(result_blocks), 1)
        block = result_blocks[0]
        self.assertEqual(block["claim_indices"], [0, 1])
        self.assertEqual(block["evidence_ids"], ["evidence-0", "evidence-1"])
        self.assertEqual(block["provenance"]["claim_indices"], [0, 1])
        self.assertEqual(final.text.count("1000000"), 0)  # Vietnamese display scales the VND value.
        self.assertTrue(guard_presentation(final, final))

    def test_distinct_publications_are_retained_for_source_comparison(self):
        final = _compose((
            "https://issuer.example/report.pdf",
            "https://exchange.example/report.pdf",
        ))
        presentation = final.routing_metadata["presentation"]
        result_blocks = [block for block in presentation["blocks"] if block.get("kind") in {"result", "reference"}]
        self.assertEqual(len(result_blocks), 2)
        self.assertEqual(sorted(index for block in result_blocks for index in block["claim_indices"]), [0, 1])
        self.assertTrue(guard_presentation(final, final))

    def test_same_publication_conflicting_values_are_not_coalesced(self):
        final = _compose((
            "https://issuer.example/report.pdf#page=10",
            "https://issuer.example/report.pdf#page=11",
        ), values=("1000000", "2000000"))
        presentation = final.routing_metadata["presentation"]
        result_blocks = [block for block in presentation["blocks"] if block.get("kind") in {"result", "reference"}]
        self.assertEqual(len(result_blocks), 2)
        self.assertIn("source_comparison_same_publication_conflict", presentation["residual_reasons"])
        self.assertTrue(guard_presentation(final, final))

    def test_non_source_comparison_operation_difference_keeps_normal_blocks_separate(self):
        obligation = Obligation(
            obligation_id="lookup-1",
            kind="structured_fact",
            entities=("DGW",),
            concept_id="net_revenue",
            operation="lookup",
            query_text="DGW doanh thu thuần năm 2025.",
            requirements=AnswerRequirements(
                metric_keys=("net_revenue",),
                requested_period=date(2025, 12, 31),
                requested_scope="consolidated",
            ),
        )
        first = _claim(0, "normal-0")
        second = _claim(1, "normal-1")
        second["operation"] = "period_comparison"
        second["obligation_id"] = "lookup-1"
        first["obligation_id"] = "lookup-1"
        receipts = (
            _receipt("normal-0", "https://issuer.example/report.pdf"),
            _receipt("normal-1", "https://issuer.example/report.pdf"),
        )
        answer = Answer(
            state="full", text="", capability_id="financial_fact",
            claims=(first, second), evidence=receipts,
        )
        request = TurnRequest("DGW doanh thu thuần năm 2025.", "normal-operation-test", ticker="DGW", locale="vi")
        validated = validate_answer_obligations(request, answer, obligations=(obligation,))
        final = compose_answer(reconcile_answer_obligations(validated, (obligation,)), (obligation,))
        result_blocks = [block for block in final.routing_metadata["presentation"]["blocks"] if block.get("kind") in {"result", "reference"}]
        self.assertEqual(len(result_blocks), 2)
        self.assertTrue(guard_presentation(final, final))
