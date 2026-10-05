"""Focused borrower-side relation discovery checks.

The fixtures are source-shaped excerpts.  They exercise role, period, and
same-version industry guards without relying on a ticker-specific success
branch or mutating the knowledge corpus.
"""

from __future__ import annotations

from datetime import date

from django.test import SimpleTestCase

from ai_chat.application.financial_document_discovery import (
    FinancialDocumentTopic,
    extract_financial_document_observation,
    extract_financial_document_relation_observation,
    extract_relation_industry_evidence,
    relation_lender_aliases,
    relation_lender_key,
)
from ai_chat.application.qualitative_documents import ExtractiveDocumentAdapter
from ai_chat.domain.contracts import AuthorizationContext
from ai_knowledge.application.ports import RetrievedChunk, RetrievalFilter


def _vhm_loan_content() -> str:
    return (
        "Công ty Cổ phần Vinhomes\n"
        "THUYẾT MINH BÁO CÁO TÀI CHÍNH HỢP NHẤT\n"
        "### 24. VAY\n"
        "Chi tiết khoản vay ngắn hạn từ ngân hàng được trình bày như sau:\n"
        "| Bên cho vay | Số cuối kỳ | | Kỳ hạn trả gốc |\n"
        "|---|---|---|---|\n"
        "| | Nguyên tệ | Triệu VND | |\n"
        "| Ngân hàng TMCP Quân đội | VND | 2.717.199 | Tháng 4 năm 2026 |\n"
        "| Ngân hàng TMCP Việt Nam Thịnh Vượng | VND | 10.854.150 | Tháng 4 năm 2026 |\n"
    )


def _chunk(
    chunk_id: str,
    content: str,
    *,
    ticker: str = "VHM",
    version: str = "vhm-2026",
    period: str = "2026-03-31",
    consolidated: bool = True,
) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk_id,
        document_version_id=version,
        ticker=ticker,
        period_end=period,
        report_type="quarterly_financial_statement",
        consolidated=consolidated,
        page_start=126,
        page_end=126,
        section_path="24. VAY",
        section_type="financial_note",
        content=content,
        rank=1.0,
        source_uri=f"urn:{version}",
        source_file=f"{ticker}_report.pdf",
        metadata={},
    )


class _RelationRepository:
    def __init__(self, loan: RetrievedChunk, activity: RetrievedChunk | None = None):
        self.loan = loan
        self.activity = activity
        self.calls: list[tuple[str, RetrievalFilter, int]] = []

    def search_text(self, query, filters, *, limit=10):
        self.calls.append((str(query), filters, limit))
        folded = str(query).casefold()
        if self.activity is not None and (
            "bất động sản" in folded
            or "real estate" in folded
            or "hoạt động" in folded
            or "lĩnh vực" in folded
        ):
            return (self.activity,)
        return (self.loan,)


class _MultiChunkRelationRepository:
    def __init__(self, chunks: tuple[RetrievedChunk, ...], activity: RetrievedChunk):
        self.chunks = chunks
        self.activity = activity
        self.calls: list[tuple[str, RetrievalFilter, int]] = []

    def search_text(self, query, filters, *, limit=10):
        self.calls.append((str(query), filters, limit))
        if filters.ticker == self.activity.ticker:
            return (self.activity,)
        if filters.ticker:
            return ()
        return self.chunks


class RelationScopeDiscoveryTests(SimpleTestCase):
    def test_registry_resolves_mbb_and_vpb_but_rejects_bare_mb(self):
        self.assertEqual(relation_lender_key("MBB"), "MBB")
        self.assertEqual(relation_lender_key("VPBank"), "VPB")
        self.assertIsNone(relation_lender_key("MB"))
        self.assertIn("Ngân hàng TMCP Quân Đội", relation_lender_aliases("MBB"))
        self.assertIn(
            "Ngân hàng Thương mại Cổ phần Quân Đội",
            relation_lender_aliases("MBB"),
        )

    def test_admitted_bank_ticker_is_still_a_bank_source(self):
        observation = extract_financial_document_relation_observation(
            _vhm_loan_content(),
            lender_aliases=relation_lender_aliases("MBB", "MBB"),
            requested_text="MBB cho công ty vay",
            source_issuer="MBB",
            source_ticker="MBB",
            consolidated=True,
            period_end="2026-03-31",
            lender_ticker="MBB",
        )

        self.assertIsNotNone(observation)
        self.assertFalse(observation.direct)
        self.assertFalse(observation.facts)
        self.assertEqual(observation.reason, "source_bank_report_not_borrower_evidence")

    def test_explicit_lender_identity_does_not_widen_from_other_query_bank(self):
        self.assertEqual(relation_lender_key("MBB và VPBank", "VPB"), "VPB")
        self.assertNotIn("MBB", relation_lender_aliases("MBB và VPBank", "VPB"))
        self.assertIsNone(relation_lender_key("MBB và VPBank", "MB"))
        self.assertIsNone(relation_lender_key("MBB và VPBank"))
        self.assertEqual(relation_lender_aliases("MBB và VPBank"), ())

    def test_generic_borrower_request_keeps_named_non_real_estate_rows(self):
        content = (
            "### Cho vay khách hàng doanh nghiệp\n"
            "| Tên khách hàng | Ngành nghề |\n"
            "|---|---|\n"
            "| Công ty Cổ phần Alpha | Bất động sản |\n"
            "| Công ty Cổ phần Beta | Sản xuất |\n"
        )
        observation = extract_financial_document_observation(
            content,
            FinancialDocumentTopic.BORROWER_COMPANIES,
            requested_text="những doanh nghiệp nào đang vay ngân hàng",
        )

        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        self.assertEqual(
            [fact["borrower"] for fact in observation.facts],
            ["Công ty Cổ phần Alpha", "Công ty Cổ phần Beta"],
        )
        self.assertNotIn("industry_filter", observation.facts[1])

    def test_ambiguous_amount_columns_do_not_publish_current_relation(self):
        content = (
            "Công ty Cổ phần Ví dụ\n### VAY\n"
            "| Bên cho vay | Số cuối kỳ (Triệu VND) | Số cuối kỳ (Triệu VND) |\n"
            "|---|---|---|\n"
            "| Ngân hàng TMCP Quân đội | 0 | 8.000 |\n"
        )
        observation = extract_financial_document_relation_observation(
            content,
            lender_aliases=relation_lender_aliases("MBB", "MBB"),
            requested_text="MBB cho công ty vay",
            source_ticker="ABC",
            consolidated=False,
            period_end=None,
            lender_ticker="MBB",
        )

        self.assertIsNotNone(observation)
        self.assertFalse(observation.direct)
        self.assertFalse(observation.facts)
        self.assertEqual(observation.reason, "relation_period_unverified")

    def test_single_amount_column_without_source_period_does_not_publish_current_relation(self):
        content = (
            "Công ty Cổ phần Ví dụ\n### VAY\n"
            "| Bên cho vay | Số cuối kỳ (Triệu VND) |\n"
            "|---|---|\n"
            "| Ngân hàng TMCP Quân đội | 8.000 |\n"
        )
        observation = extract_financial_document_relation_observation(
            content,
            lender_aliases=relation_lender_aliases("MBB", "MBB"),
            requested_text="MBB cho công ty vay",
            source_ticker="ABC",
            consolidated=False,
            period_end=None,
            lender_ticker="MBB",
        )

        self.assertIsNotNone(observation)
        self.assertFalse(observation.direct)
        self.assertFalse(observation.facts)
        self.assertEqual(observation.reason, "relation_period_unverified")

    def test_single_prior_period_amount_column_does_not_become_requested_current_relation(self):
        content = (
            "Công ty Cổ phần Ví dụ\n### VAY\n"
            "| Bên cho vay | Số cuối kỳ 31/12/2025 (Triệu VND) |\n"
            "|---|---|\n"
            "| Ngân hàng TMCP Quân đội | 8.000 |\n"
        )
        observation = extract_financial_document_relation_observation(
            content,
            lender_aliases=relation_lender_aliases("MBB", "MBB"),
            requested_text="MBB cho công ty vay",
            source_ticker="ABC",
            consolidated=False,
            period_end="2026-03-31",
            lender_ticker="MBB",
        )

        self.assertIsNotNone(observation)
        self.assertFalse(observation.direct)
        self.assertFalse(observation.facts)
        self.assertEqual(observation.reason, "relation_period_unverified")

    def test_empty_lender_heading_and_table_header_do_not_prove_borrower_relation(self):
        content = (
            "# 24 VAY\n"
            "## (c) Vay ngắn hạn Ngân hàng TMCP Quân Đội - Chi nhánh Tiền Giang\n"
            "Đơn vị VND\n"
            "| Hợp đồng vay | Số cuối năm (VND) |\n"
            "|---|---|\n"
        )
        observation = extract_financial_document_relation_observation(
            content,
            lender_aliases=relation_lender_aliases("MBB", "MBB"),
            requested_text="MBB cho các công ty vay",
            source_issuer="THG",
            source_ticker="THG",
            consolidated=True,
            period_end="2024-12-31",
            lender_ticker="MBB",
        )

        self.assertIsNotNone(observation)
        self.assertFalse(observation.direct)
        self.assertEqual(observation.facts, ())
        self.assertEqual(observation.reason, "lender_to_borrower_direction_unverified")

    def test_affirmative_lender_narrative_remains_supported(self):
        content = "Công ty Cổ phần Ví dụ có khoản vay tại Ngân hàng TMCP Quân Đội."
        observation = extract_financial_document_relation_observation(
            content,
            lender_aliases=relation_lender_aliases("MBB", "MBB"),
            requested_text="MBB cho các công ty vay",
            source_issuer="Công ty Cổ phần Ví dụ",
            source_ticker="ABC",
            consolidated=False,
            period_end="2024-12-31",
            lender_ticker="MBB",
        )

        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        self.assertEqual(observation.facts[0]["relationship"], "lender_to_borrower")

    def test_vhm_table_is_group_reference_with_explicit_lender_and_amount(self):
        observation = extract_financial_document_relation_observation(
            _vhm_loan_content(),
            lender_aliases=relation_lender_aliases("MBB", "MBB"),
            requested_text="các công ty bất động sản đang được MBB cho vay",
            source_ticker="VHM",
            consolidated=True,
            period_end="2026-03-31",
            lender_ticker="MBB",
        )

        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        self.assertFalse(observation.complete)
        fact = observation.facts[0]
        self.assertEqual(fact["kind"], "borrower_company")
        self.assertEqual(fact["borrower"], "Công ty Cổ phần Vinhomes")
        self.assertEqual(fact["borrower_scope"], "consolidated_group_reference")
        self.assertFalse(fact["exact_legal_borrower_confirmed"])
        self.assertEqual(fact["relationship"], "lender_to_borrower")
        self.assertEqual(fact["amount"], "2717199")
        self.assertEqual(fact["amount_unit"], "trieu vnd")

    def test_industry_activity_does_not_promote_unrelated_subsidiary_roster(self):
        content = (
            "Công ty Cổ phần Tập đoàn ASG\n"
            "### Công ty con, công ty liên kết\n"
            "| Tên công ty | Hoạt động kinh doanh chính |\n"
            "|---|---|\n"
            "| Công ty TNHH Bất động sản Hoàng Gia Trang | Kinh doanh bất động sản |\n"
        )

        evidence = extract_relation_industry_evidence(
            content,
            entity_names=("ASG",),
        )

        self.assertIsNone(evidence)

    def test_issuer_principal_activity_remains_valid_industry_evidence(self):
        content = (
            "Công ty Cổ phần Tập đoàn ASG\n"
            "Hoạt động kinh doanh chính của Tập đoàn là logistics và kinh doanh bất động sản.\n"
        )

        evidence = extract_relation_industry_evidence(content, entity_names=("ASG",))

        self.assertIsNotNone(evidence)
        self.assertEqual(evidence["industry"], "real_estate")
        self.assertEqual(evidence["industry_evidence_scope"], "issuer_activity")
        self.assertNotIn("matched_entity", evidence)

    def test_group_activity_with_company_subsidiary_prose_is_not_roster_context(self):
        # NVL's issuer activity page mentions both the group and its
        # subsidiaries, then states the group's principal real-estate
        # activity.  The prose is outside the later subsidiary table and must
        # remain usable as issuer-level industry evidence.
        content = (
            "Công ty Cổ phần Tập đoàn Đầu tư Địa ốc No Va\n"
            "### 1. ĐẶC ĐIỂM HOẠT ĐỘNG CỦA CÔNG TY\n"
            "Lĩnh vực kinh doanh của Công ty và các công ty con là kinh doanh bất động sản.\n"
            "Hoạt động chính của Tập đoàn là phát triển các dự án dân cư; kinh doanh bất động sản; xây dựng dân dụng.\n"
            "Tại ngày 31 tháng 03 năm 2026, Tập đoàn có 79 công ty con và 10 công ty liên kết như sau:\n"
        )

        evidence = extract_relation_industry_evidence(
            content,
            entity_names=("Công ty Cổ phần Tập đoàn Đầu tư Địa ốc No Va",),
        )

        self.assertIsNotNone(evidence)
        self.assertEqual(evidence["industry_evidence_scope"], "issuer_activity")
        self.assertIn("Hoạt động chính của Tập đoàn", evidence["quote"])
        self.assertIn("kinh doanh bất động sản", evidence["quote"])

    def test_principal_activity_bullet_quote_excludes_prior_negated_bullet(self):
        content = (
            "**Lĩnh vực và ngành nghề kinh doanh chính**\n"
            "- Kho bãi và lưu giữ hàng hóa (không bao gồm kinh doanh bất động sản).\n"
            "- Kinh doanh bất động sản, quyền sử dụng đất thuộc chủ sở hữu, chủ sử dụng hoặc đi thuê.\n"
        )

        evidence = extract_relation_industry_evidence(content, entity_names=("ASG",))

        self.assertIsNotNone(evidence)
        self.assertEqual(evidence["industry_evidence_scope"], "issuer_activity")
        self.assertNotIn("không bao gồm", evidence["quote"])

    def test_adapter_does_not_attach_subsidiary_industry_to_reporting_issuer(self):
        activity = _chunk(
            "asg-subsidiary-roster",
            (
                "Công ty Cổ phần Tập đoàn ASG\n"
                "### Công ty con, công ty liên kết\n"
                "| Tên công ty | Hoạt động kinh doanh chính |\n"
                "|---|---|\n"
                "| Công ty TNHH Bất động sản Hoàng Gia Trang | Kinh doanh bất động sản |\n"
            ),
            ticker="ASG",
            version="asg-2026",
        )
        loan = _chunk(
            "asg-loan",
            _vhm_loan_content().replace("Công ty Cổ phần Vinhomes", "Công ty Cổ phần Tập đoàn ASG"),
            ticker="ASG",
            version="asg-2026",
        )
        repository = _RelationRepository(loan, activity)
        adapter = ExtractiveDocumentAdapter(repository, corpus_id="test-corpus")

        _filters, observations, searched = adapter._financial_topic_candidates(
            "các công ty bất động sản đang được MBB cho vay",
            topic="borrower_companies",
            ticker="MBB",
            auth=AuthorizationContext("tenant-a", "relation-test"),
        )

        self.assertTrue(searched)
        relation_observations = [item for _chunk_value, item in observations if item.facts]
        self.assertTrue(relation_observations)
        self.assertTrue(all(not item.supports_requested_fields for item in relation_observations))
        self.assertTrue(all("industry" not in fact for item in relation_observations for fact in item.facts))

    def test_activity_row_requires_exact_named_borrower_when_used(self):
        content = (
            "### Danh sách công ty con\n"
            "| Tên công ty | Hoạt động kinh doanh chính |\n"
            "|---|---|\n"
            "| Công ty Cổ phần Vinhomes | Kinh doanh bất động sản |\n"
        )

        evidence = extract_relation_industry_evidence(
            content,
            entity_names=("Công ty Cổ phần Vinhomes",),
        )

        self.assertIsNotNone(evidence)
        self.assertEqual(evidence["industry_evidence_scope"], "borrower_row")
        self.assertEqual(evidence["matched_entity"], "Công ty Cổ phần Vinhomes")

    def test_adapter_uses_admitted_chunk_ticker_when_table_drops_issuer_heading(self):
        content = _vhm_loan_content().replace("Công ty Cổ phần Vinhomes\n", "")
        repository = _RelationRepository(
            _chunk("typed-loan", content, ticker="VHM", version="vhm-2026")
        )
        adapter = ExtractiveDocumentAdapter(repository, corpus_id="test-corpus")

        _filters, observations, searched = adapter._financial_topic_candidates(
            "các công ty bất động sản đang được MBB cho vay",
            topic="borrower_companies",
            ticker="MBB",
            auth=AuthorizationContext("tenant-a", "relation-test"),
        )

        self.assertTrue(searched)
        observation = next(item for _chunk_value, item in observations if item.facts)
        self.assertEqual(observation.facts[0]["source_issuer"], "VHM")
        self.assertEqual(observation.facts[0]["borrower"], "VHM")
        self.assertEqual(observation.facts[0]["borrower_scope"], "consolidated_group_reference")

    def test_control_lender_alias_uses_the_same_row_binding_for_vpb(self):
        content = _vhm_loan_content().replace(
            "Ngân hàng TMCP Quân đội | VND | 2.717.199",
            "Ngân hàng TMCP Việt Nam Thịnh Vượng | VND | 2.717.199",
        )
        observation = extract_financial_document_relation_observation(
            content,
            lender_aliases=relation_lender_aliases("VPBank", "VPB"),
            requested_text="các công ty bất động sản đang được VPBank cho vay",
            source_ticker="VHM",
            consolidated=True,
            period_end="2026-03-31",
            lender_ticker="VPB",
        )
        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        self.assertEqual(observation.facts[0]["lender_ticker"], "VPB")
        self.assertIn("Thịnh Vượng", observation.facts[0]["lender"])

    def test_non_loan_bank_mentions_are_not_borrower_relations(self):
        base = "Công ty Cổ phần Ví dụ\n"
        cases = (
            base + "Lãi suất tham chiếu MBB được dùng để định giá khoản vay.",
            base + "Trái phiếu phát hành cho MBB đã tất toán.",
            base + "Tiền gửi có kỳ hạn tại MBB được dùng làm tài sản bảo đảm.",
            base + "Nghĩa vụ bảo lãnh của MBB được thuyết minh riêng.",
        )
        for content in cases:
            with self.subTest(content=content):
                observation = extract_financial_document_relation_observation(
                    content,
                    lender_aliases=relation_lender_aliases("MBB", "MBB"),
                    requested_text="các công ty bất động sản đang được MBB cho vay",
                    source_ticker="ABC",
                    consolidated=True,
                    period_end="2026-03-31",
                    lender_ticker="MBB",
                )
                self.assertFalse(observation and observation.direct)
                self.assertFalse(observation and observation.facts)

    def test_guarantee_for_another_company_loan_is_not_issuer_borrowing(self):
        content = (
            "Công ty Cổ phần Ví dụ\n"
            "Cam kết bảo lãnh khoản vay của Công ty B tại MBB.\n"
            "| Ngân hàng | Số tiền |\n"
            "|---|---|\n"
            "| MBB | 10.000 |\n"
        )
        observation = extract_financial_document_relation_observation(
            content,
            lender_aliases=relation_lender_aliases("MBB", "MBB"),
            requested_text="các công ty bất động sản đang được MBB cho vay",
            source_ticker="ABC",
            consolidated=False,
            period_end="2026-03-31",
            lender_ticker="MBB",
        )
        self.assertFalse(observation and observation.direct)
        self.assertFalse(observation and observation.facts)

    def test_zero_or_dash_current_row_does_not_use_adjacent_positive_row(self):
        content = (
            "Công ty Cổ phần Ví dụ\n### VAY\n"
            "| Bên cho vay | Số cuối kỳ | |\n|---|---|---|\n"
            "| | Nguyên tệ | Triệu VND |\n"
            "| Ngân hàng TMCP Quân đội | VND | - |\n"
            "| Ngân hàng TMCP Việt Nam Thịnh Vượng | VND | 10.000 |\n"
        )
        observation = extract_financial_document_relation_observation(
            content,
            lender_aliases=relation_lender_aliases("MBB", "MBB"),
            requested_text="MBB cho công ty bất động sản vay",
            source_ticker="ABC",
            consolidated=False,
            period_end="2026-03-31",
            lender_ticker="MBB",
        )
        self.assertIsNotNone(observation)
        self.assertFalse(observation.direct)
        self.assertEqual(observation.facts, ())

    def test_dated_lender_columns_bind_to_report_period_before_positive_row_check(self):
        content = (
            "Công ty Cổ phần Ví dụ\n### VAY\n"
            "| Bên cho vay | 31/03/2026 (Triệu VND) | 31/12/2025 (Triệu VND) |\n"
            "|---|---|---|\n"
            "| Ngân hàng TMCP Quân đội | - | 8.000 |\n"
        )
        observation = extract_financial_document_relation_observation(
            content,
            lender_aliases=relation_lender_aliases("MBB", "MBB"),
            requested_text="MBB cho công ty bất động sản vay",
            source_ticker="ABC",
            consolidated=False,
            period_end="2026-03-31",
            lender_ticker="MBB",
        )
        self.assertIsNotNone(observation)
        self.assertFalse(observation.direct)
        self.assertEqual(observation.facts, ())

    def test_explicit_topic_keeps_cross_issuer_filter_when_paraphrase_has_no_classifier_terms(self):
        activity = _chunk(
            "activity-1",
            "Công ty Cổ phần Vinhomes\nHoạt động kinh doanh chính của Tập đoàn là phát triển và kinh doanh bất động sản.",
        )
        repository = _RelationRepository(_chunk("loan-1", _vhm_loan_content()), activity)
        adapter = ExtractiveDocumentAdapter(repository, corpus_id="test-corpus")
        filters, observations, _searched = adapter._financial_topic_candidates(
            "các bên liên quan của ngân hàng này",
            topic="borrower_companies",
            ticker="MBB",
            auth=AuthorizationContext("tenant-a", "relation-test"),
        )
        self.assertIsNone(filters.ticker)
        self.assertTrue(any(observation.facts for _chunk_value, observation in observations))

    def test_adapter_relaxes_only_issuer_for_borrower_discovery_and_enriches_same_version(self):
        activity = _chunk(
            "activity-1",
            "Công ty Cổ phần Vinhomes\nHoạt động kinh doanh chính của Tập đoàn là phát triển và kinh doanh bất động sản.",
            version="vhm-2026",
            period="2026-03-31",
        )
        repository = _RelationRepository(_chunk("loan-1", _vhm_loan_content()), activity)
        adapter = ExtractiveDocumentAdapter(repository, corpus_id="test-corpus")
        requested = "các công ty bất động sản đang được MBB cho vay"
        filters, observations, searched = adapter._financial_topic_candidates(
            requested,
            topic="borrower_companies",
            ticker="MBB",
            auth=AuthorizationContext("tenant-a", "relation-test"),
            retrieval_filter=RetrievalFilter(
                tenant_key="tenant-a",
                corpus_id="test-corpus",
                ticker="MBB",
                period_end=date(2026, 3, 31),
                consolidated=True,
                answer_eligible_only=True,
                knowledge_as_of=date(2026, 9, 1),
            ),
        )

        self.assertTrue(searched)
        self.assertIsNone(filters.ticker)
        self.assertTrue(observations)
        observation = next(observation for _chunk_value, observation in observations if observation.facts)
        fact = observation.facts[0]
        self.assertTrue(observation.supports_requested_fields)
        self.assertEqual(fact["source_ticker"], "VHM")
        self.assertEqual(fact["industry"], "real_estate")
        self.assertEqual(fact["industry_evidence_status"], "same_document_version_activity")
        self.assertEqual(fact["industry_evidence"]["document_version_id"], "vhm-2026")
        self.assertTrue(any(call[1].ticker is None for call in repository.calls))
        anchor_filters = [call[1] for call in repository.calls if call[1].ticker is None]
        self.assertEqual(anchor_filters[0].required_text_anchors, relation_lender_aliases("MBB", "MBB"))
        self.assertTrue(anchor_filters[0].issuer_diversity)
        context_calls = [call for call in repository.calls if call[1].ticker == "VHM"]
        self.assertTrue(context_calls)
        self.assertTrue(all(call[1].tenant_key == "tenant-a" for call in context_calls))
        self.assertTrue(all(call[1].knowledge_as_of == date(2026, 9, 1) for call in context_calls))

    def test_relation_discovery_uses_two_bounded_source_shaped_anchors_and_caches_probe(self):
        activity = _chunk(
            "activity-1",
            "Công ty Cổ phần Vinhomes\nHoạt động kinh doanh chính của Tập đoàn là phát triển và kinh doanh bất động sản.",
        )
        repository = _RelationRepository(_chunk("loan-1", _vhm_loan_content()), activity)
        adapter = ExtractiveDocumentAdapter(repository, corpus_id="test-corpus")
        requested = "các công ty bất động sản đang được MBB cho vay"
        kwargs = {
            "topic": "borrower_companies",
            "ticker": "MBB",
            "auth": AuthorizationContext("tenant-a", "relation-test"),
        }

        _filters, observations, searched = adapter._financial_topic_candidates(requested, **kwargs)
        self.assertTrue(searched)
        self.assertTrue(any(item[1].facts for item in observations))
        anchor_calls = [call for call in repository.calls if call[1].ticker is None]
        context_calls = [call for call in repository.calls if call[1].ticker == "VHM"]
        self.assertEqual(len(anchor_calls), 2)
        self.assertEqual(anchor_calls[0][0], "Ngân hàng TMCP Quân Đội")
        self.assertEqual(
            anchor_calls[1][0],
            "Ngân hàng TMCP Quân Đội Bên cho vay",
        )
        self.assertTrue(all(call[2] == 50 for call in anchor_calls))
        self.assertEqual(len(context_calls), 1)

        calls_after_first_pass = len(repository.calls)
        _filters, observations, searched = adapter._financial_topic_candidates(requested, **kwargs)
        self.assertTrue(searched)
        self.assertTrue(any(item[1].facts for item in observations))
        self.assertEqual(len(repository.calls), calls_after_first_pass)

    def test_generic_borrower_discovery_does_not_enrich_each_source_version(self):
        repository = _RelationRepository(_chunk("loan-1", _vhm_loan_content()))
        adapter = ExtractiveDocumentAdapter(repository, corpus_id="test-corpus")
        _filters, observations, searched = adapter._financial_topic_candidates(
            "MBB cho những doanh nghiệp nào vay vốn",
            topic="borrower_companies",
            ticker="MBB",
            auth=AuthorizationContext("tenant-a", "relation-test"),
        )
        self.assertTrue(searched)
        self.assertTrue(any(item[1].facts for item in observations))
        # Cross-issuer discovery and the bank-side compatibility lane are
        # both bounded; no same-version activity enrichment is needed for a
        # generic borrower list.
        self.assertEqual(len(repository.calls), 3)
        self.assertIsNone(repository.calls[0][1].ticker)
        self.assertIsNone(repository.calls[1][1].ticker)
        self.assertEqual(repository.calls[2][1].ticker, "MBB")
        self.assertFalse(repository.calls[2][1].required_text_anchors)

    def test_bank_side_named_borrowers_with_one_source_are_all_retained(self):
        content = (
            "Ngân hàng TMCP Quân Đội\n"
            "### Cho vay khách hàng bất động sản\n"
            "| Tên công ty | Ngành nghề |\n"
            "|---|---|\n"
            "| Công ty TNHH Đầu tư A | Bất động sản |\n"
            "| Công ty CP Phát triển B | Bất động sản |\n"
        )
        repository = _RelationRepository(
            _chunk("bank-roster", content, ticker="MBB", version="mbb-2026")
        )
        adapter = ExtractiveDocumentAdapter(repository, corpus_id="test-corpus")

        answer = adapter.answer(
            "MBB các công ty bất động sản đang được MBB cho vay là những ai",
            ticker="MBB",
            auth=AuthorizationContext("tenant-a", "relation-test"),
        )

        self.assertTrue(answer.claims)
        borrowers = {
            fact["borrower"]
            for fact in answer.claims[0].get("facts", ())
            if fact.get("borrower")
        }
        self.assertEqual(
            borrowers,
            {"Công ty TNHH Đầu tư A", "Công ty CP Phát triển B"},
        )

    def test_bank_side_industry_and_cashflow_rows_are_not_borrowers_without_name_column(self):
        samples = (
            (
                "industry",
                "Ngân hàng TMCP Quân Đội\n"
                "### Cho vay khách hàng theo ngành nghề\n"
                "| Ngành nghề | Số dư cho vay (tỷ đồng) |\n"
                "|---|---|\n"
                "| Nông Lâm nghiệp, Thủy sản | 100 |\n"
                "| Khai khoáng | 200 |\n",
            ),
            (
                "cashflow",
                "Ngân hàng TMCP Quân Đội\n"
                "### Cho vay khách hàng\n"
                "| Nội dung | Số tiền (tỷ đồng) |\n"
                "|---|---|\n"
                "| Mua sắm tài sản cố định | 100 |\n",
            ),
        )

        for label, content in samples:
            with self.subTest(label=label):
                observation = extract_financial_document_observation(
                    content,
                    FinancialDocumentTopic.BORROWER_COMPANIES,
                    requested_text="các doanh nghiệp nào đang vay ngân hàng",
                )

                self.assertIsNotNone(observation)
                self.assertFalse(observation.direct)
                self.assertEqual(observation.reason, "relation_borrower_unverified")
                self.assertEqual(observation.facts, ())

    def test_bank_side_customer_name_column_still_rejects_category_labels(self):
        content = (
            "Ngân hàng TMCP Quân Đội\n"
            "### Cho vay khách hàng theo ngành nghề\n"
            "| Tên khách hàng | Ngành nghề | Số dư (tỷ đồng) |\n"
            "|---|---|---|\n"
            "| Nông Lâm nghiệp, Thủy sản | Nông Lâm nghiệp, Thủy sản | 100 |\n"
            "| Khai khoáng | Khai khoáng | 200 |\n"
        )

        observation = extract_financial_document_observation(
            content,
            FinancialDocumentTopic.BORROWER_COMPANIES,
            requested_text="các doanh nghiệp nào đang vay ngân hàng",
        )

        self.assertIsNotNone(observation)
        self.assertFalse(observation.direct)
        self.assertEqual(observation.reason, "relation_borrower_unverified")
        self.assertEqual(observation.facts, ())

    def test_bank_side_exact_breakdown_shape_does_not_publish_category_rows(self):
        content = (
            "Ngân hàng TMCP Quân Đội\n"
            "| | 31/03/2026 | 31/12/2025 |\n"
            "|---|---|---|\n"
            "| **Dư nợ cho vay khách hàng của Ngân hàng** | 100 | 90 |\n"
            "| Nông Lâm nghiệp, Thủy sản | 20 | 18 |\n"
            "| Công ty Nhà nước | 30 | 25 |\n"
            "| Mua sắm tài sản cố định | 40 | 35 |\n"
        )

        observation = extract_financial_document_observation(
            content,
            FinancialDocumentTopic.BORROWER_COMPANIES,
            requested_text="các doanh nghiệp nào đang vay ngân hàng",
        )

        self.assertIsNotNone(observation)
        self.assertFalse(observation.direct)
        self.assertEqual(observation.reason, "relation_borrower_unverified")
        self.assertEqual(observation.facts, ())

    def test_cross_issuer_customer_table_is_not_relabelled_as_query_lender(self):
        customer_table = (
            "Công ty Cổ phần Vinhomes\n"
            "### Cho vay khách hàng\n"
            "| Tên khách hàng | Ngành nghề |\n"
            "|---|---|\n"
            "| Công ty Cổ phần Alpha | Bất động sản |\n"
        )
        repository = _RelationRepository(_chunk("customer-1", customer_table, ticker="VHM"))
        adapter = ExtractiveDocumentAdapter(repository, corpus_id="test-corpus")

        _filters, observations, searched = adapter._financial_topic_candidates(
            "MBB cho những doanh nghiệp nào vay vốn",
            topic="borrower_companies",
            ticker="MBB",
            auth=AuthorizationContext("tenant-a", "relation-test"),
        )

        self.assertTrue(searched)
        self.assertFalse(any(observation.facts for _chunk_value, observation in observations))

    def test_industry_from_different_document_version_is_not_attached(self):
        activity = _chunk(
            "activity-old",
            "Công ty Cổ phần Vinhomes\nHoạt động kinh doanh chính là kinh doanh bất động sản.",
            version="vhm-2025",
            period="2025-12-31",
        )
        repository = _RelationRepository(_chunk("loan-1", _vhm_loan_content()), activity)
        adapter = ExtractiveDocumentAdapter(repository, corpus_id="test-corpus")
        _filters, observations, _searched = adapter._financial_topic_candidates(
            "các công ty bất động sản đang được MBB cho vay",
            topic="borrower_companies",
            ticker="MBB",
            auth=AuthorizationContext("tenant-a", "relation-test"),
        )
        observation = next(observation for _chunk_value, observation in observations if observation.facts)
        self.assertFalse(observation.supports_requested_fields)
        self.assertNotIn("industry", observation.facts[0])
        self.assertEqual(observation.facts[0]["industry_evidence_status"], "unverified")

    def test_answer_keeps_query_anchor_separate_from_source_issuer(self):
        activity = _chunk(
            "activity-1",
            "Công ty Cổ phần Vinhomes\nHoạt động kinh doanh chính của Tập đoàn là phát triển và kinh doanh bất động sản.",
        )
        repository = _RelationRepository(_chunk("loan-1", _vhm_loan_content()), activity)
        adapter = ExtractiveDocumentAdapter(repository, corpus_id="test-corpus")
        answer = adapter.answer(
            "các công ty bất động sản đang được MBB cho vay",
            ticker="MBB",
            auth=AuthorizationContext("tenant-a", "relation-test"),
        )
        self.assertEqual(answer.state, "partial")
        self.assertTrue(answer.claims)
        claim = answer.claims[0]
        self.assertEqual(claim["ticker"], "MBB")
        self.assertEqual(claim["query_anchor"], "MBB")
        self.assertEqual(claim["source_ticker"], "VHM")
        self.assertEqual(answer.evidence[0].metadata["ticker"], "VHM")
        self.assertEqual(answer.evidence[0].metadata["query_anchor"], "MBB")
        self.assertIn("financial-document:borrower-industry:activity-1", claim["evidence_ids"])
        loan_receipt = next(
            item for item in answer.evidence
            if item.metadata.get("chunk_id") == "loan-1"
        )
        self.assertEqual(loan_receipt.metadata.get("chunk_id"), "loan-1")
        self.assertIn("nhóm hợp nhất", answer.text)
        self.assertIn("chưa xác định pháp nhân vay", answer.text)
        self.assertTrue(any(item.metadata.get("industry_evidence_scope") == "same_document_version_activity" for item in answer.evidence))

    def test_answer_does_not_aggregate_unqualified_cross_issuer_rows(self):
        activity = _chunk(
            "vhm-activity",
            "Công ty Cổ phần Vinhomes\n"
            "Hoạt động kinh doanh chính của Tập đoàn là phát triển và kinh doanh bất động sản.",
            ticker="VHM",
            version="vhm-2026",
        )
        supported = _chunk(
            "vhm-loan",
            _vhm_loan_content(),
            ticker="VHM",
            version="vhm-2026",
        )
        unsupported = _chunk(
            "dxs-loan",
            _vhm_loan_content().replace("Công ty Cổ phần Vinhomes", "Công ty Cổ phần DXS"),
            ticker="DXS",
            version="dxs-2026",
        )
        repository = _MultiChunkRelationRepository((supported, unsupported), activity)
        adapter = ExtractiveDocumentAdapter(repository, corpus_id="test-corpus")

        answer = adapter.answer(
            "các công ty bất động sản đang được MBB cho vay",
            ticker="MBB",
            auth=AuthorizationContext("tenant-a", "relation-test"),
        )

        self.assertTrue(answer.claims)
        facts = answer.claims[0]["facts"]
        self.assertTrue(facts)
        self.assertTrue(all(fact.get("industry") == "real_estate" for fact in facts))
        self.assertEqual({fact.get("source_ticker") for fact in facts}, {"VHM"})
        self.assertNotIn("DXS", {fact.get("borrower") for fact in facts})
