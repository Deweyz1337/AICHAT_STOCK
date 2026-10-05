"""Bounded hybrid recall checks for lender anchored borrower discovery."""

from __future__ import annotations

from dataclasses import replace

from django.test import SimpleTestCase

from ai_knowledge.application.hybrid import (
    HybridKnowledgeSearchService,
    _relation_structural_priority,
)
from ai_knowledge.application.ports import RetrievalFilter, RetrievedChunk


def _chunk(chunk_id: str, ticker: str, rank: float = 1.0) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk_id,
        document_version_id=f"{ticker}-version",
        ticker=ticker,
        period_end="2026-03-31",
        report_type="quarterly_financial_statement",
        consolidated=True,
        page_start=1,
        page_end=1,
        section_path="24. VAY",
        section_type="financial_note",
        content=f"{ticker} khoản vay tại MBB",
        rank=rank,
        source_uri=f"urn:{ticker}",
        source_file=f"{ticker}.pdf",
        metadata={},
    )


class _Lexical:
    def __init__(self, rows: tuple[RetrievedChunk, ...]):
        self.rows = rows

    def search_text(self, query, filters, *, limit=10):
        return self.rows[:limit]


class _Vector:
    def __init__(self, rows: tuple[RetrievedChunk, ...]):
        self.rows = rows

    def search_vector(self, query_embedding, filters, *, index_id, limit=10):
        return self.rows[:limit]


class RelationHybridDiversityTests(SimpleTestCase):
    def test_opt_in_relation_cutoff_keeps_issuers_seen_in_either_channel(self):
        # The first 49 lexical/vector candidates are intentionally from one
        # issuer.  VPI occurs only at the lexical tail and VHM only at the
        # vector tail, matching the observed failure mode without hardcoding
        # either issuer in the production path.
        lexical = tuple(_chunk(f"lex-{index}", "AAA") for index in range(49)) + (
            _chunk("lex-vpi", "VPI"),
        )
        vector = tuple(_chunk(f"vec-{index}", "AAA", 0.9 - index / 1000) for index in range(49)) + (
            _chunk("vec-vhm", "VHM", 0.4),
        )
        service = HybridKnowledgeSearchService(_Lexical(lexical), _Vector(vector))
        filters = RetrievalFilter(
            "public",
            "corpus",
            required_text_anchors=("MBB",),
            excluded_tickers=("MBB",),
            issuer_diversity=True,
        )

        result = service.search(
            "MBB khoản vay dư nợ cho vay",
            [0.0] * 1024,
            filters,
            index_id="idx",
            limit=50,
            channel_limit=50,
        )

        tickers = {row.chunk.ticker for row in result.chunks}
        self.assertLessEqual(len(result.chunks), 50)
        self.assertIn("VPI", tickers)
        self.assertIn("VHM", tickers)

    def test_diversity_is_explicit_and_does_not_change_default_hybrid_order(self):
        lexical = tuple(_chunk(f"lex-{index}", "AAA") for index in range(49)) + (
            _chunk("lex-vpi", "VPI"),
        )
        vector = tuple(_chunk(f"vec-{index}", "AAA", 0.9 - index / 1000) for index in range(49)) + (
            _chunk("vec-vhm", "VHM", 0.4),
        )
        service = HybridKnowledgeSearchService(_Lexical(lexical), _Vector(vector))
        filters = RetrievalFilter(
            "public",
            "corpus",
            required_text_anchors=("MBB",),
            excluded_tickers=("MBB",),
        )

        result = service.search(
            "ordinary anchored query",
            [0.0] * 1024,
            filters,
            index_id="idx",
            limit=50,
            channel_limit=50,
        )
        diversified = HybridKnowledgeSearchService(_Lexical(lexical), _Vector(vector)).search(
            "ordinary anchored query",
            [0.0] * 1024,
            RetrievalFilter(
                "public",
                "corpus",
                required_text_anchors=("MBB",),
                excluded_tickers=("MBB",),
                issuer_diversity=True,
            ),
            index_id="idx",
            limit=50,
            channel_limit=50,
        )
        diverse_tickers = {row.chunk.ticker for row in diversified.chunks}
        self.assertIn("VPI", diverse_tickers)
        self.assertIn("VHM", diverse_tickers)
        self.assertNotEqual(
            [row.chunk.chunk_id for row in result.chunks],
            [row.chunk.chunk_id for row in diversified.chunks],
        )

    def test_relation_lane_promotes_typed_loan_table_before_same_issuer_page(self):
        # The page chunk is scored ahead of the table chunk in the ordinary
        # union.  The table is still inside the bounded lexical channel, but
        # it must win the relation lane's issuer reservation so extraction can
        # see the lender rows.
        generic_page = _chunk("vpi-page", "VPI", rank=0.9)
        typed_table = replace(
            _chunk("vpi-loan-table", "VPI", rank=0.01),
            section_path="Các khoản vay dài hạn ngân hàng",
            section_type="financial_note_table",
            content=(
                "## Các khoản vay dài hạn ngân hàng\n"
                "| Ngân hàng | Ngày 31 tháng 03 năm 2026 | Số dư |\n"
                "|---|---|---|\n"
                "| Ngân hàng TMCP Quân Đội | 123 | |\n"
            ),
            metadata={
                "table_family": "borrowings_and_debt",
                "table_title": "Các khoản vay dài hạn ngân hàng",
                "column_labels": ["Ngân hàng", "Số dư"],
            },
        )
        lexical = tuple(_chunk(f"lex-{index}", "AAA") for index in range(48)) + (
            generic_page,
            typed_table,
        )
        vector = tuple(_chunk(f"vec-{index}", "AAA", 0.9 - index / 1000) for index in range(50))
        service = HybridKnowledgeSearchService(_Lexical(lexical), _Vector(vector))
        filters = RetrievalFilter(
            "public",
            "corpus",
            required_text_anchors=("MBB",),
            excluded_tickers=("MBB",),
            issuer_diversity=True,
        )

        result = service.search(
            "MBB khoản vay dư nợ cho vay",
            [0.0] * 1024,
            filters,
            index_id="idx",
            limit=50,
            channel_limit=50,
        )

        positions = {row.chunk.chunk_id: index for index, row in enumerate(result.chunks)}
        self.assertIn("vpi-loan-table", positions)
        if "vpi-page" in positions:
            self.assertLess(positions["vpi-loan-table"], positions["vpi-page"])

    def test_relation_structural_hint_ignores_deposit_and_interest_rate_tables(self):
        deposit = replace(
            _chunk("deposit", "AAA"),
            section_path="Tiền gửi ngân hàng",
            content="| Ngân hàng | Số dư tiền gửi |\n|---|---|\n| MBB | 123 |",
            metadata={"table_family": "cash_and_cash_equivalents"},
        )
        interest_rate = replace(
            _chunk("rate", "AAA"),
            section_path="Lãi suất khoản vay",
            content="| Ngân hàng | Lãi suất |\n|---|---|\n| MBB | 9% |",
            metadata={"table_family": "interest_rates"},
        )

        self.assertIsNone(_relation_structural_priority(deposit))
        self.assertIsNone(_relation_structural_priority(interest_rate))
