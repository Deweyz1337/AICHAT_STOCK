"""Adversarial contract checks for bounded loan-document extraction.

These tests use small source-shaped excerpts rather than asserting an
implementation detail of the live runner.  They protect the acceptance
boundary: a lexical mention must not become a relationship, a full list, or a
typed monetary fact without the corresponding source cue.
"""

from django.test import SimpleTestCase

from ai_chat.application.financial_document_discovery import (
    FinancialDocumentTopic,
    extract_financial_document_observation,
)


class FinancialDocumentDiscoveryAdversarialTests(SimpleTestCase):
    def test_mixed_industry_table_keeps_the_real_estate_filter_row_scoped(self):
        quote = (
            "## Cho vay khách hàng\n"
            "| Tên khách hàng | Ngành nghề | Dư nợ (triệu đồng) |\n"
            "|---|---|---|\n"
            "| Công ty TNHH Bất động sản X | Bất động sản | 100 |\n"
            "| Công ty TNHH Sản xuất Y | Sản xuất | 200 |\n"
            "Ghi chú: báo cáo cũng đề cập đến các khách hàng bất động sản khác."
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.BORROWER_COMPANIES,
            requested_text="MBB cho các công ty bất động sản nào vay vốn?",
        )

        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        self.assertEqual([fact["borrower"] for fact in observation.facts], ["Công ty TNHH Bất động sản X"])
        self.assertNotIn("Công ty TNHH Sản xuất Y", {fact["borrower"] for fact in observation.facts})

    def test_generic_borrowing_language_does_not_prove_lender_to_borrower_direction(self):
        quote = (
            "## Bất động sản: công ty đang vay vốn\n"
            "| Tên công ty | Ngành nghề | Số tiền |\n"
            "|---|---|---|\n"
            "| Công ty TNHH Đầu tư A | Bất động sản | 100 |\n"
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.BORROWER_COMPANIES,
            requested_text="Công ty bất động sản nào có khoản vay?",
        )

        self.assertIsNotNone(observation)
        self.assertFalse(observation.direct)
        self.assertEqual(observation.reason, "lender_to_borrower_direction_unverified")
        self.assertEqual(observation.facts, ())

    def test_total_row_does_not_unlock_a_complete_lender_set_or_ranking(self):
        quote = (
            "## Các khoản vay ngân hàng\n"
            "| Ngân hàng | Dư nợ (tỷ đồng) |\n"
            "|---|---|\n"
            "| Ngân hàng A | 100 |\n"
            "| Tổng cộng | 100 |\n"
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.LENDER_DEBT_RANKING,
            requested_text="NVL đang vay ngân hàng nào nhiều nhất?",
        )

        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        self.assertFalse(observation.complete)
        self.assertEqual([fact["lender"] for fact in observation.facts], ["Ngân hàng A"])

    def test_money_fact_requires_explicit_source_scale_and_percentage_cue(self):
        quote = (
            "## Phân tích dư nợ cho vay theo ngành nghề\n"
            "Đơn vị: triệu đồng; %\n"
            "| Ngành nghề | Dư nợ (triệu đồng) | Tỷ lệ (%) |\n"
            "|---|---|---|\n"
            "| Công nghiệp | 1.234 | 12,5 |\n"
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN,
            requested_text="Tỷ lệ và giá trị dư nợ theo ngành là bao nhiêu?",
        )

        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        fact = observation.facts[0]
        amount_unit = str(fact["amount_unit"] or "")
        self.assertNotEqual(amount_unit.casefold(), "amount")
        normalized_unit = amount_unit.casefold().replace("đ", "d")
        self.assertTrue(
            any(currency in normalized_unit for currency in ("vnd", "usd", "eur", "dong")),
            amount_unit,
        )
        self.assertTrue(
            any(scale in normalized_unit for scale in ("nghin", "trieu", "ty", "thousand", "million", "billion")),
            amount_unit,
        )
        self.assertEqual(fact["percentage_unit"], "%")
        self.assertEqual(fact["amount"], "1234")
        self.assertEqual(fact["percentage"], "12.5")

    def test_missing_money_unit_does_not_produce_a_direct_numeric_fact(self):
        quote = (
            "## Phân tích dư nợ cho vay theo ngành nghề\n"
            "| Ngành nghề | Dư nợ | Tỷ lệ (%) |\n"
            "|---|---|---|\n"
            "| Công nghiệp | 1.234 | 12,5 |\n"
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN,
            requested_text="Tỷ lệ và giá trị dư nợ theo ngành là bao nhiêu?",
        )

        self.assertIsNotNone(observation)
        self.assertFalse(observation.direct)
        self.assertEqual(observation.reason, "industry_amount_or_percentage_unverified")
        self.assertFalse(
            any(
                fact.get("amount") is not None and fact.get("amount_unit")
                for fact in observation.facts
            )
        )

    def test_ambiguous_dated_columns_do_not_select_a_year_without_period_binding(self):
        quote = (
            "## Phân tích dư nợ cho vay theo ngành nghề\n"
            "Đơn vị: triệu đồng; %\n"
            "| Ngành nghề | Dư nợ | Dư nợ | Tỷ lệ | Tỷ lệ |\n"
            "|---|---|---|---|---|\n"
            "| Công nghiệp | 900 | 1.234 | 9,0 | 12,5 |\n"
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN,
            requested_text="Theo báo cáo ngày 31/12/2025, tỷ lệ và giá trị dư nợ theo ngành là bao nhiêu?",
        )

        self.assertIsNotNone(observation)
        self.assertFalse(observation.direct)
        self.assertIn("unverified", observation.reason)

    def test_vcb_amount_only_loan_industry_table_keeps_loan_facts(self):
        """VCB's dated industry schedule may publish amounts without ratios."""

        quote = (
            "Phân tích dư nợ cho vay theo ngành như sau:\n"
            "\n"
            "| | 31/12/2025 | 31/12/2024 |\n"
            "| :--- | :---: | :---: |\n"
            "| | Triệu VND | Triệu VND |\n"
            "| Sản xuất và gia công chế biến | 361.087.402 | 340.501.488 |\n"
            "| Thương mại, dịch vụ | 240.272.006 | 214.488.774 |\n"
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN,
            requested_text="VCB giá trị dư nợ cho vay theo ngành là bao nhiêu?",
        )

        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        self.assertEqual(
            observation.facts[0],
            {
                "kind": "industry_breakdown",
                "industry": "Sản xuất và gia công chế biến",
                "amount": "361087402",
                "amount_raw": "361.087.402",
                "amount_unit": "trieu vnd",
                "period": "2025-12-31",
                "percentage": None,
                "percentage_raw": None,
                "percentage_unit": None,
            },
        )

    def test_vcb_full_amount_only_table_does_not_treat_data_label_as_header(self):
        """A row named ``Các ngành khác`` must not displace the date header."""

        quote = (
            "Phân tích dư nợ cho vay theo ngành như sau:\n"
            "\n"
            "| | 31/12/2025 | 31/12/2024 |\n"
            "| :--- | :---: | :---: |\n"
            "| | Triệu VND | Triệu VND |\n"
            "| Sản xuất và gia công chế biến | 361.087.402 | 340.501.488 |\n"
            "| Thương mại, dịch vụ | 240.272.006 | 214.488.774 |\n"
            "| Xây dựng | 155.288.015 | 90.512.980 |\n"
            "| Nông, lâm, thủy hải sản | 44.473.164 | 42.722.982 |\n"
            "| Các ngành khác | 721.750.223 | 610.618.154 |\n"
            "| | **1.673.525.675** | **1.449.198.899** |\n"
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN,
            requested_text="VCB giá trị dư nợ cho vay theo ngành là bao nhiêu?",
        )

        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        self.assertEqual(len(observation.facts), 5)
        self.assertEqual(observation.facts[-1]["industry"], "Các ngành khác")
        self.assertEqual(observation.facts[-1]["period"], "2025-12-31")
        self.assertEqual(observation.facts[-1]["amount"], "721750223")

    def test_industry_label_alone_does_not_authorize_investment_schedule_facts(self):
        """Investment ``Ngành kinh doanh`` is not a loan-industry table."""

        quote = (
            "## (c) Đầu tư dài hạn khác\n"
            "Đơn vị: %; Triệu VND\n"
            "| | Ngành kinh doanh | Tỷ lệ vốn góp % | Giá gốc Triệu VND |\n"
            "|---|---|---|---|\n"
            "| Ngân hàng TMCP Xuất Nhập khẩu Việt Nam | Ngân hàng | 4,51% | 319.908 |\n"
            "| Công ty Cổ phần Bảo hiểm Petrolimex | Bảo hiểm | 8,03% | 67.900 |\n"
            "| Dự phòng giảm giá đầu tư dài hạn khác | | | (75.000) |\n"
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.LOAN_INDUSTRY_BREAKDOWN,
            requested_text="VCB tỷ lệ và giá trị dư nợ cho vay theo ngành là bao nhiêu?",
        )

        self.assertIsNotNone(observation)
        self.assertFalse(observation.direct)
        self.assertEqual(observation.reason, "industry_loan_source_anchor_unverified")
        self.assertEqual(observation.facts, ())

    def test_collateral_narrative_uses_asset_noun_without_pledge_predicate(self):
        quote = (
            "Tại ngày 31 tháng 03 năm 2026 giá trị bất động sản đầu tư được "
            "thế chấp để đảm bảo cho các khoản tiền vay ngân hàng của Tập đoàn "
            "là 1.000 tỷ đồng (tại ngày 31 tháng 12 năm 2025: 1.008 tỷ đồng)."
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.COLLATERAL_ASSETS,
            requested_text="NVL tài sản nào đang được thế chấp?",
        )

        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        self.assertEqual(observation.facts[0]["asset_or_project"], "bất động sản đầu tư")
        self.assertEqual(observation.facts[0]["period"], "2026-03-31")
        self.assertNotIn("được thế chấp", observation.facts[0]["asset_or_project"])

    def test_collateral_mid_bullet_keeps_descriptor_and_source_period(self):
        # The extracted source starts after the bullet marker.  Accent folding
        # must not turn the source slice into ``ủa tài sản ...``.
        quote = (
            r"\* Giá trị còn lại của tài sản cố định hữu hình đã dùng để thế "
            "chấp, cầm cố đảm bảo các khoản vay tại ngày 31/12/2025 là "
            "1.176,2 tỷ Đồng (Tại ngày 31/12/2024 là 413 tỷ Đồng)."
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.COLLATERAL_ASSETS,
            requested_text="NVL tài sản nào đang được thế chấp?",
        )

        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        self.assertEqual(observation.facts[0]["asset_or_project"], "tài sản cố định hữu hình")
        self.assertEqual(observation.facts[0]["amount"], "1176.2")
        self.assertEqual(observation.facts[0]["period"], "2025-12-31")
