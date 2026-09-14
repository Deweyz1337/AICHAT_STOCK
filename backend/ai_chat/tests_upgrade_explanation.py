from __future__ import annotations

from types import SimpleNamespace
from unittest import TestCase

from django.test import SimpleTestCase

from ai_chat.application.answer_composition import compose_answer, guard_presentation
from ai_chat.application.qualitative_documents import (
    EXPLANATION_CLAIM_TYPE,
    EXPLANATION_CONCEPT_ID,
    ExtractiveDocumentAdapter,
    _qualitative_evidence_matches_request,
    is_supported_qualitative_request,
    resolve_explanation_metric,
    resolve_intent,
)
from ai_chat.domain.contracts import Answer, AnswerRequirements, AuthorizationContext, EvidenceReceipt, Obligation


AUTH = AuthorizationContext("public", "upgrade-explanation-tests")


def _chunk(
    *,
    ticker: str,
    content: str,
    chunk_id: str,
    page: int,
    period_end: str = "2026-03-31",
    consolidated: bool = True,
) -> SimpleNamespace:
    return SimpleNamespace(
        chunk_id=chunk_id,
        document_version_id=f"sha256:{chunk_id}-version",
        ticker=ticker,
        period_end=period_end,
        report_type="quarterly_financial_statement",
        consolidated=consolidated,
        page_start=page,
        page_end=page,
        section_path="Giải trình biến động kết quả kinh doanh",
        section_type="document_page",
        content=content,
        rank=1.0,
        source_uri=f"urn:test:{chunk_id}",
        source_file=f"{ticker}_BCTC_HN_Q1_2026.pdf",
        metadata={"audit_status": "audited"},
    )


class _Repo:
    def __init__(self, *chunks: SimpleNamespace):
        self.chunks = chunks

    def search_text(self, query, filters, *, limit=20):
        return self.chunks


HDC_CONTENT = (
    "## 5. Giải trình tăng giảm doanh thu - lợi nhuận\n"
    "| Nội dung | Quý 1 năm 2025 | Quý 1 năm 2026 | Chênh lệch |\n"
    "|---|---|---|---|\n"
    "| Doanh thu thuần | 98.970.808.366 | 248.696.847.347 | 149.726.038.981 |\n"
    "| Lợi nhuận sau thuế TNDN | 13.653.461.314 | 58.365.227.362 | 44.711.766.048 |\n\n"
    "Doanh thu thuần hợp nhất quý 1 năm 2026 tăng 151,28%; lợi nhuận hợp nhất sau thuế TNDN quý 1 năm 2026 tăng 327,48% so với cùng kỳ liền năm trước, nguyên nhân: hoạt động kinh doanh trong quý 1 năm 2026 của Công ty có khởi sắc do thị trường bất động sản tại Tp. Hồ Chí Minh sôi động trở lại.\n"
)


VIC_CONTENT = (
    "## Giải trình nguyên nhân biến động trong trường hợp KQKD giữa hai kỳ báo cáo biến động từ 10% trở lên:\n\n"
    "Doanh thu thuần tăng 24% so với cùng kỳ năm trước chủ yếu do tăng doanh thu bất động sản và doanh thu hoạt động sản xuất. Giá vốn hàng bán tăng tương ứng với doanh thu.\n"
)


HPG_CONTENT = (
    "## 2. Giải trình biến động kết quả kinh doanh\n\n"
    "Lợi nhuận sau thuế toàn Tập đoàn Quý I năm 2026 là 9.056 tỷ đồng, tăng 170% so với cùng kỳ năm 2025 tương ứng 5.706 tỷ đồng (Quý I năm 2025 là 3.350 tỷ đồng). Lợi nhuận quý I năm 2026 tăng mạnh do doanh thu từ chuyển nhượng vốn góp tại một số công ty con của Tập đoàn; đồng thời, lợi nhuận từ hoạt động chính tăng do sản lượng thép thô tiêu thụ tăng mạnh, giá vốn tốt, giá bán tốt.\n"
)


class ExplanationIntentTests(SimpleTestCase):
    def test_explanation_is_a_closed_intent_with_one_explicit_metric(self):
        query = "HDC doanh thu thuần hợp nhất quý 1 năm 2026 tăng vì sao, công ty giải trình nguyên nhân gì?"
        self.assertEqual(resolve_intent(query).concept_id, EXPLANATION_CONCEPT_ID)
        self.assertEqual(resolve_explanation_metric(query), "net_revenue")
        self.assertTrue(is_supported_qualitative_request(query))

    def test_hdc_source_line_becomes_typed_company_claim(self):
        chunk = _chunk(ticker="HDC", content=HDC_CONTENT, chunk_id="hdc-explanation", page=48)
        answer = ExtractiveDocumentAdapter(_Repo(chunk), corpus_id="upgrade-corpus").answer(
            "HDC doanh thu thuần hợp nhất quý 1 năm 2026 tăng vì sao, công ty giải trình nguyên nhân gì?",
            ticker="HDC",
            auth=AUTH,
            concept_id=EXPLANATION_CONCEPT_ID,
        )
        self.assertEqual(answer.state, "full")
        self.assertEqual(answer.claims[0]["claim_type"], EXPLANATION_CLAIM_TYPE)
        self.assertEqual(answer.claims[0]["metric"], "net_revenue")
        self.assertEqual(answer.claims[0]["scope"], "consolidated")
        self.assertIn("Doanh thu thuần hợp nhất", answer.claims[0]["quote"])
        self.assertIn("nguyên nhân", answer.claims[0]["quote"])
        self.assertNotIn("| Nội dung |", answer.claims[0]["quote"])
        self.assertEqual(answer.evidence[0].metadata["source_kind"], "company_published")
        self.assertEqual(answer.evidence[0].metadata["metric"], "net_revenue")
        self.assertEqual(answer.evidence[0].metadata["offset_end"], answer.evidence[0].metadata["offset_start"] + len(answer.evidence[0].metadata["quote"]))

    def test_vic_source_line_is_attributed_and_period_scoped(self):
        chunk = _chunk(ticker="VIC", content=VIC_CONTENT, chunk_id="vic-explanation", page=71)
        answer = ExtractiveDocumentAdapter(_Repo(chunk), corpus_id="upgrade-corpus").answer(
            "VIC doanh thu thuần hợp nhất quý 1 năm 2026 so với cùng kỳ năm 2025 công ty giải trình nguyên nhân gì?",
            ticker="VIC",
            auth=AUTH,
            concept_id=EXPLANATION_CONCEPT_ID,
        )
        self.assertEqual(answer.state, "full")
        self.assertEqual(answer.claims[0]["claim_type"], EXPLANATION_CLAIM_TYPE)
        self.assertEqual(answer.claims[0]["period_end"], "2026-03-31")
        self.assertIn("VIC công bố trong BCTC hợp nhất", answer.text)
        self.assertIn("chủ yếu do tăng doanh thu bất động sản", answer.claims[0]["quote"])

    def test_profit_explanation_cannot_answer_revenue_question(self):
        chunk = _chunk(ticker="HPG", content=HPG_CONTENT, chunk_id="hpg-profit", page=37)
        query = "HPG doanh thu thuần hợp nhất quý 1 năm 2026 tăng vì sao?"
        answer = ExtractiveDocumentAdapter(_Repo(chunk), corpus_id="upgrade-corpus").answer(
            query,
            ticker="HPG",
            auth=AUTH,
            concept_id=EXPLANATION_CONCEPT_ID,
        )
        self.assertEqual(answer.state, "insufficient")
        self.assertEqual(answer.degradation, "explanation_metric_mismatch")
        self.assertFalse(answer.claims)
        self.assertFalse(_qualitative_evidence_matches_request(query, resolve_intent("giải trình nguyên nhân HPG"), HPG_CONTENT))

    def test_metric_specific_cause_guard_rejects_cause_attached_only_to_profit(self):
        from ai_chat.application.qualitative_documents import _explanation_metric_cause_supported

        quote = "Doanh thu thuần tăng 2%; lợi nhuận sau thuế tăng 10% do bán tài sản."
        self.assertFalse(_explanation_metric_cause_supported(quote, "net_revenue"))
        self.assertTrue(_explanation_metric_cause_supported(quote, "net_income_after_tax"))

    def test_generic_cause_marker_cannot_attach_other_metric_cause_to_revenue(self):
        from ai_chat.application.qualitative_documents import _explanation_metric_cause_supported

        quote = "Doanh thu thuần tăng 10%. Nguyên nhân lợi nhuận sau thuế tăng là giảm chi phí lãi vay."
        self.assertFalse(_explanation_metric_cause_supported(quote, "net_revenue"))
        metric_specific = "Doanh thu thuần tăng 10%; lợi nhuận sau thuế tăng 10%, nguyên nhân do giảm chi phí lãi vay."
        self.assertFalse(_explanation_metric_cause_supported(metric_specific, "net_revenue"))
        self.assertTrue(_explanation_metric_cause_supported(metric_specific, "net_income_after_tax"))

        content = "## Giải trình biến động kết quả kinh doanh\n\n" + quote
        chunk = _chunk(ticker="HDC", content=content, chunk_id="hdc-profit-cause", page=48)
        answer = ExtractiveDocumentAdapter(_Repo(chunk), corpus_id="upgrade-corpus").answer(
            "HDC doanh thu thuần hợp nhất quý 1 năm 2026 tăng vì sao, công ty giải trình nguyên nhân gì?",
            ticker="HDC",
            auth=AUTH,
            concept_id=EXPLANATION_CONCEPT_ID,
        )
        self.assertEqual(answer.state, "insufficient")
        self.assertEqual(answer.degradation, "explanation_cause_unverified")
        self.assertFalse(answer.claims)


class ExplanationCompositionTests(TestCase):
    def test_computed_change_and_company_statement_are_distinct_blocks(self):
        revenue_2025 = {
            "claim_type": "observed",
            "claim_id": "revenue-2025",
            "obligation_id": "change",
            "ticker": "HDC",
            "metric": "net_revenue",
            "value": "98970808366",
            "unit": "VND",
            "period": "2025-03-31",
            "evidence_ids": ["e-revenue-2025"],
        }
        revenue_2026 = {
            "claim_type": "observed",
            "claim_id": "revenue-2026",
            "obligation_id": "change",
            "ticker": "HDC",
            "metric": "net_revenue",
            "value": "248696847347",
            "unit": "VND",
            "period": "2026-03-31",
            "evidence_ids": ["e-revenue-2026"],
        }
        derived = {
            "claim_type": "derived",
            "claim_id": "revenue-difference",
            "obligation_id": "change",
            "ticker": "HDC",
            "metric": "net_revenue",
            "value": "149726038981",
            "unit": "VND",
            "period": "2026-03-31",
            "operation": "difference",
            "operands": [revenue_2025, revenue_2026],
            "evidence_ids": ["e-revenue-2025", "e-revenue-2026"],
        }
        explanation = {
            "claim_type": EXPLANATION_CLAIM_TYPE,
            "claim_id": "revenue-explanation",
            "obligation_id": "explanation",
            "concept_id": EXPLANATION_CONCEPT_ID,
            "ticker": "HDC",
            "metric": "net_revenue",
            "period_end": "2026-03-31",
            "scope": "consolidated",
            "attribution": "HDC công bố trong BCTC hợp nhất",
            "quote": "Doanh thu thuần hợp nhất quý 1 năm 2026 tăng 151,28%; nguyên nhân: thị trường bất động sản tại Tp. Hồ Chí Minh sôi động trở lại.",
            "evidence_ids": ["e-explanation"],
        }
        evidence = (
            EvidenceReceipt("e-revenue-2025", "financial_note_cell", "urn:revenue-2025", "revenue-2025", {"ticker": "HDC", "period_end": "2025-03-31", "scope": "consolidated"}),
            EvidenceReceipt("e-revenue-2026", "financial_note_cell", "urn:revenue-2026", "revenue-2026", {"ticker": "HDC", "period_end": "2026-03-31", "scope": "consolidated"}),
            EvidenceReceipt("e-explanation", "document_chunk", "urn:explanation", "revenue-explanation", {"ticker": "HDC", "period_end": "2026-03-31", "scope": "consolidated", "source_kind": "company_published"}),
        )
        answer = Answer(
            "full",
            "",
            "document_explanation",
            claims=(revenue_2025, revenue_2026, derived, explanation),
            evidence=evidence,
        )
        obligation = Obligation(
            "change",
            "comparison",
            entities=("HDC",),
            requirements=AnswerRequirements(metric_keys=("net_revenue",), operation="difference"),
        )
        explanation_obligation = Obligation(
            "explanation",
            "document_fact",
            entities=("HDC",),
            requirements=AnswerRequirements(
                required_concepts=(EXPLANATION_CONCEPT_ID,),
                qualitative_concept=EXPLANATION_CONCEPT_ID,
            ),
        )
        rendered = compose_answer(answer, (obligation, explanation_obligation))
        self.assertTrue(guard_presentation(answer, rendered))
        blocks = rendered.routing_metadata["presentation"]["blocks"]
        self.assertTrue(any(block["kind"] == "result" and "Chênh lệch doanh thu thuần" in block["text"] for block in blocks))
        self.assertTrue(any(block["kind"] == "result" and "HDC công bố trong BCTC hợp nhất" in block["text"] for block in blocks))
        self.assertIn("151,28%", rendered.text)
        self.assertIn("149,7 tỷ VND", rendered.text)
