"""Bounded cross-issuer borrower retrieval and presentation regressions."""

from __future__ import annotations

from django.test import SimpleTestCase

from ai_chat.application.financial_document_discovery import FinancialDocumentTopic
from ai_chat.application.qualitative_documents import ExtractiveDocumentAdapter
from ai_chat.domain.contracts import AuthorizationContext
from ai_knowledge.application.ports import RetrievedChunk


def _chunk(
    chunk_id: str,
    ticker: str,
    content: str,
    *,
    period: str = "2026-03-31",
) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk_id,
        document_version_id=f"{ticker}-version",
        ticker=ticker,
        period_end=period,
        report_type="quarterly_financial_statement",
        consolidated=True,
        page_start=1,
        page_end=1,
        section_path="24. VAY",
        section_type="financial_note",
        content=content,
        rank=1.0,
        source_uri=f"urn:{ticker}",
        source_file=f"{ticker}.pdf",
        metadata={},
    )


def _loan_content(company: str) -> str:
    return (
        f"Công ty Cổ phần {company}\n"
        "### 24. VAY\n"
        "Chi tiết khoản vay ngân hàng được trình bày như sau:\n"
        "| Bên cho vay | Số cuối kỳ | | Kỳ hạn trả gốc |\n"
        "|---|---|---|---|\n"
        "| | Nguyên tệ | Triệu VND | |\n"
        "| Ngân hàng TMCP Quân đội | VND | 2.717 | Tháng 4 năm 2026 |\n"
    )


class _ComplementRepository:
    def __init__(self, cross_rows: tuple[RetrievedChunk, ...], bank_rows=()):
        self.cross_rows = tuple(cross_rows)
        self.bank_rows = tuple(bank_rows)
        self.calls: list[tuple[str, object, int]] = []

    def search_text(self, query, filters, *, limit=10):
        self.calls.append((str(query), filters, limit))
        if filters.ticker:
            return self.bank_rows
        if "Bên cho vay" in str(query):
            # The source-shaped complement is intentionally a separate
            # result stream.  The production adapter must not let the first
            # 50-row stream suppress this stream or the issuer lane.
            return tuple(row for row in self.cross_rows if row.ticker == "VHM")
        return tuple(row for row in self.cross_rows if row.ticker == "VPI")


class _IndustryRowsRepository:
    def __init__(self, rows: tuple[RetrievedChunk, ...]):
        self.rows = tuple(rows)

    def search_text(self, query, filters, *, limit=10):
        # The test isolates the activity-enrichment budget.  The issuer lane
        # does not add a second copy of the relation rows.
        return () if filters.ticker else self.rows[:limit]


class _IndustryBudgetAdapter(ExtractiveDocumentAdapter):
    def __init__(self, repository, *, corpus_id: str):
        super().__init__(repository, corpus_id=corpus_id)
        self.industry_calls: list[str] = []

    def _relation_industry_evidence(self, chunk, *, filters, borrower_names=()):
        self.industry_calls.append(str(getattr(chunk, "ticker", "")))
        return chunk, {
            "matched_entity": borrower_names[0] if borrower_names else "",
            "industry": "real_estate",
            "quote": "Hoạt động chính là kinh doanh bất động sản.",
        }


class BorrowerCrossIssuerRecallTests(SimpleTestCase):
    def test_source_heading_complement_keeps_two_sources_and_bank_lane(self):
        vpi = _chunk("vpi-loan", "VPI", _loan_content("VPI"))
        vhm = _chunk("vhm-loan", "VHM", _loan_content("VHM"))
        repository = _ComplementRepository(
            (vpi, vhm),
            (_chunk("mbb-roster", "MBB", "Ngân hàng TMCP Quân Đội\n### Cho vay khách hàng\n"),),
        )
        adapter = ExtractiveDocumentAdapter(repository, corpus_id="test-corpus")

        filters, observations, searched = adapter._financial_topic_candidates(
            "MBB cho những doanh nghiệp nào vay vốn tại ngày 31/03/2026?",
            topic=FinancialDocumentTopic.BORROWER_COMPANIES,
            ticker="MBB",
            auth=AuthorizationContext("tenant-a", "recall-test"),
        )

        self.assertTrue(searched)
        self.assertIsNone(filters.ticker)
        self.assertEqual(
            [call[0] for call in repository.calls],
            [
                "Ngân hàng TMCP Quân Đội",
                "Ngân hàng TMCP Quân Đội Bên cho vay",
                "Ngân hàng TMCP Quân Đội",
            ],
        )
        self.assertEqual([call[2] for call in repository.calls], [50, 50, 50])
        self.assertTrue(repository.calls[0][1].issuer_diversity)
        self.assertEqual(repository.calls[2][1].ticker, "MBB")
        self.assertFalse(repository.calls[2][1].required_text_anchors)
        source_tickers = {
            getattr(chunk, "ticker", "")
            for chunk, observation in observations
            if observation.facts
        }
        self.assertEqual(source_tickers, {"VPI", "VHM"})


class BorrowerPresentationBudgetTests(SimpleTestCase):
    def test_twelve_source_distinct_observations_are_bounded_and_marked(self):
        rows = tuple(
            _chunk(f"loan-{index}", f"C{index:02d}", _loan_content(f"Borrower {index}"))
            for index in range(13)
        )

        class Repository(_ComplementRepository):
            def search_text(self, query, filters, *, limit=10):
                self.calls.append((str(query), filters, limit))
                return self.cross_rows

        adapter = ExtractiveDocumentAdapter(Repository(rows), corpus_id="test-corpus")
        answer = adapter._answer_financial_topic(
            "MBB cho những doanh nghiệp nào vay vốn tại ngày 31/03/2026?",
            topic=FinancialDocumentTopic.BORROWER_COMPANIES,
            ticker="MBB",
            auth=AuthorizationContext("tenant-a", "budget-test"),
        )

        self.assertTrue(answer.claims)
        metadata = answer.routing_metadata
        self.assertEqual(metadata["selected_observation_count"], 12)
        self.assertTrue(metadata["selected_observation_truncated"])
        self.assertEqual(metadata["selection_budget"], 12)

    def test_duplicate_source_chunks_do_not_fake_truncation(self):
        row = _chunk("loan-one", "VPI", _loan_content("VPI"))
        repository = _ComplementRepository((row, row))
        adapter = ExtractiveDocumentAdapter(repository, corpus_id="test-corpus")
        answer = adapter._answer_financial_topic(
            "MBB cho những doanh nghiệp nào vay vốn tại ngày 31/03/2026?",
            topic=FinancialDocumentTopic.BORROWER_COMPANIES,
            ticker="MBB",
            auth=AuthorizationContext("tenant-a", "budget-test"),
        )

        self.assertTrue(answer.claims)
        self.assertEqual(answer.routing_metadata["eligible_observation_count"], 1)
        self.assertFalse(answer.routing_metadata["selected_observation_truncated"])


class BorrowerIndustryEnrichmentBudgetTests(SimpleTestCase):
    def test_industry_enrichment_uses_bounded_twelve_source_budget(self):
        rows = tuple(
            _chunk(f"industry-loan-{index}", f"C{index:02d}", _loan_content(f"Borrower {index}"))
            for index in range(13)
        )
        adapter = _IndustryBudgetAdapter(
            _IndustryRowsRepository(rows),
            corpus_id="industry-budget-test",
        )

        _, observations, searched = adapter._financial_topic_candidates(
            "MBB cho những doanh nghiệp bất động sản nào vay vốn tại ngày 31/03/2026?",
            topic=FinancialDocumentTopic.BORROWER_COMPANIES,
            ticker="MBB",
            auth=AuthorizationContext("tenant-a", "industry-budget"),
        )

        self.assertTrue(searched)
        self.assertEqual(len(adapter.industry_calls), 12)
        supported = {
            chunk.ticker
            for chunk, observation in observations
            if observation.supports_requested_fields
        }
        self.assertEqual(supported, {f"C{index:02d}" for index in range(12)})
        self.assertNotIn("C12", supported)
