"""Bounded lender-balance extraction and ranking regressions."""

from types import SimpleNamespace
from datetime import date

from django.test import SimpleTestCase

from ai_chat.application.financial_document_discovery import (
    FinancialDocumentObservation,
    FinancialDocumentTopic,
    extract_financial_document_observation,
)
from ai_chat.application.qualitative_documents import ExtractiveDocumentAdapter
from ai_chat.application.answer_composition import compose_answer
from ai_chat.application.answer_validation import reconcile_answer_obligations, validate_answer_obligations
from ai_chat.domain.contracts import AnswerRequirements, AuthorizationContext, Obligation, TurnRequest


class _LenderRepo:
    def __init__(self, chunks):
        self.chunks = tuple(chunks)

    def search_text(self, query, filters, *, limit=20):
        return self.chunks


class _ConflictingLenderAdapter(ExtractiveDocumentAdapter):
    """Feed one complete-looking source with a disputed lender cell."""

    def _financial_topic_candidates(
        self,
        text,
        *,
        topic,
        ticker,
        auth,
        retrieval_filter=None,
    ):
        filters = self._financial_topic_filters(
            text,
            topic=topic,
            ticker=ticker,
            auth=auth,
            retrieval_filter=retrieval_filter,
        )
        chunk = _chunk("conflict-table", "", version="sha256:complete-looking")
        common = {
            "kind": "lender_debt",
            "amount_unit": "vnd",
            "balance_role": "row",
            "source_shape": "table",
            "source_table_line": 4,
            "source_line": 5,
            "source_column": 1,
            "debt_type": "short_term",
            "period": "2025-12-31",
        }
        facts = (
            {**common, "lender": "Ngân hàng A", "amount": "1200"},
            {**common, "lender": "Ngân hàng A", "amount": "900"},
            {**common, "lender": "Ngân hàng B", "amount": "800", "source_line": 6},
        )
        observation = FinancialDocumentObservation(
            topic,
            "| Bên cho vay | 31/12/2025 |\n|---|---|\n| Ngân hàng A | 1200 |",
            facts=facts,
            direct=True,
            complete=True,
            score=10,
        )
        return filters, ((chunk, observation),), True


def _chunk(chunk_id, content, *, period="2025-12-31", version="v-lender"):
    return SimpleNamespace(
        chunk_id=chunk_id,
        document_version_id=version,
        ticker="NVL",
        period_end=period,
        page_start=70,
        page_end=70,
        source_file="NVL-2025.pdf",
        source_uri="urn:nvl-2025",
        content=content,
    )


class LenderRecallExtractionTests(SimpleTestCase):
    def test_dated_table_binds_bare_vnd_preamble_and_keeps_partial_status(self):
        quote = (
            "## Các khoản vay ngân hàng\n"
            "Đơn vị: Đồng Việt Nam\n"
            "| Bên cho vay | 31/12/2025 | 01/01/2025 |\n"
            "|---|---|---|\n"
            "| Ngân hàng A | 100 | 80 |\n"
            "| Ngân hàng Công Thương | 200 | 180 |\n"
            "| Tổng cộng | 300 | 260 |\n"
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.LENDER_DEBT_RANKING,
            requested_text="NVL đang vay ngân hàng nào ngày 31/12/2025?",
        )

        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        self.assertFalse(observation.complete)
        self.assertEqual(
            [(fact["lender"], fact["amount"], fact["period"], fact["amount_unit"]) for fact in observation.facts],
            [
                ("Ngân hàng A", "100", "2025-12-31", "vnd"),
                ("Ngân hàng Công Thương", "200", "2025-12-31", "vnd"),
            ],
        )

    def test_two_header_rows_bind_dates_and_units_by_column(self):
        quote = (
            "## Các khoản vay ngân hàng\n"
            "| Bên cho vay | | |\n"
            "|---|---|---|\n"
            "| | 31/12/2025 | 01/01/2025 |\n"
            "| | VND | VND |\n"
            "| Ngân hàng A | 100 | 80 |\n"
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.LENDER_DEBT_RANKING,
            requested_text="Ngân hàng nào có dư nợ ngày 31/12/2025?",
        )

        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        self.assertEqual(observation.facts[0]["amount"], "100")
        self.assertEqual(observation.facts[0]["period"], "2025-12-31")
        self.assertEqual(observation.facts[0]["amount_unit"], "vnd")

    def test_explicit_total_sentence_binds_date_and_does_not_accept_disbursement(self):
        quote = (
            "Khoản vay Ngân hàng TMCP Tiên Phong có tổng dư nợ tại ngày "
            "31/12/2025 là 3.608 tỷ Đồng (Ngày 31/12/2024 là 1.545 tỷ Đồng) "
            "như sau. Khoản vay đã được giải ngân là 3.900 tỷ Đồng."
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.LENDER_DEBT_RANKING,
            requested_text="Ngân hàng nào có dư nợ ngày 31/12/2025?",
        )

        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        self.assertEqual(len(observation.facts), 1)
        self.assertEqual(observation.facts[0]["amount"], "3608")
        self.assertEqual(observation.facts[0]["period"], "2025-12-31")
        self.assertEqual(observation.facts[0]["balance_role"], "total")

    def test_contract_limit_and_collateral_toan_bo_do_not_unlock_lender_ranking(self):
        quote = (
            "Khoản vay Ngân hàng A có hạn mức 10 tỷ Đồng và đã giải ngân 8 tỷ Đồng.\n"
            "Tài sản thế chấp là toàn bộ cổ phần của công ty."
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.LENDER_DEBT_RANKING,
            requested_text="Ngân hàng nào có dư nợ lớn nhất?",
        )

        self.assertIsNotNone(observation)
        self.assertFalse(observation.direct)
        self.assertFalse(observation.complete)
        self.assertEqual(observation.facts, ())

    def test_rate_and_arranger_mentions_are_not_lender_balances(self):
        quote = (
            "## Vay ngân hàng\n"
            "Ngân hàng TMCP Quân Đội công bố áp dụng lãi suất tham chiếu tại ngày "
            "31/12/2025 là 100 tỷ Đồng.\n"
            "TPBank cộng (+) biên độ 1%/năm tại ngày 31/12/2025 là 200 tỷ Đồng.\n"
            "Ngân hàng Công Thương Việt Nam làm đại lý phát hành tại ngày "
            "31/12/2025 là 300 tỷ Đồng."
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.LENDER_DEBT_RANKING,
            requested_text="Ngân hàng nào có dư nợ lớn nhất ngày 31/12/2025?",
        )

        self.assertIsNotNone(observation)
        self.assertFalse(observation.direct)
        self.assertEqual(observation.facts, ())

    def test_lender_completeness_marker_is_bound_to_balance_list(self):
        quote = (
            "## Vay ngân hàng\n"
            "Khoản vay Ngân hàng A có tổng dư nợ tại ngày 31/12/2025 là 100 tỷ Đồng.\n"
            "Tất cả các ngân hàng yêu cầu thế chấp toàn bộ cổ phần của công ty."
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.LENDER_DEBT_RANKING,
            requested_text="Ngân hàng nào có dư nợ lớn nhất ngày 31/12/2025?",
        )

        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        self.assertFalse(observation.complete)

    def test_explicit_short_term_scope_does_not_read_long_term_rows(self):
        quote = (
            "## Vay ngân hàng\n"
            "Đơn vị: Đồng Việt Nam\n"
            "| Bên cho vay | 31/03/2026 |\n"
            "|---|---|\n"
            "| Vay ngắn hạn ngân hàng | 900 |\n"
            "| Ngân hàng A | 600 |\n"
            "| Vay dài hạn ngân hàng | 1.500 |\n"
            "| Ngân hàng B | 1.500 |\n"
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.LENDER_DEBT_RANKING,
            requested_text="Trong các khoản vay ngắn hạn, ngân hàng nào có số dư lớn nhất?",
        )

        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        self.assertEqual([fact["lender"] for fact in observation.facts], ["Ngân hàng A"])
        self.assertEqual(observation.facts[0]["debt_type"], "short_term")

    def test_equal_short_and_long_rows_keep_coordinates_before_same_bank_sum(self):
        quote = (
            "## Vay ngân hàng\n"
            "Đơn vị: Đồng Việt Nam\n"
            "| Bên cho vay | 31/12/2025 |\n"
            "|---|---|\n"
            "| Vay ngắn hạn ngân hàng | 100 |\n"
            "| Ngân hàng H | 100 |\n"
            "| Vay dài hạn ngân hàng | 200 |\n"
            "| Ngân hàng H | 100 |\n"
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.LENDER_DEBT_RANKING,
            requested_text="Ngân hàng nào có dư nợ lớn nhất?",
        )

        self.assertIsNotNone(observation)
        self.assertEqual(
            [(fact["lender"], fact["amount"], fact["source_line"]) for fact in observation.facts],
            [("Ngân hàng H", "100", 5), ("Ngân hàng H", "100", 7)],
        )
        enriched = tuple(
            {
                **fact,
                "document_version_id": "sha256:real-document",
                "chunk_id": "chunk-table",
            }
            for fact in observation.facts
        )
        aggregated = ExtractiveDocumentAdapter._aggregate_lender_facts(enriched)
        self.assertEqual(len(aggregated), 1)
        self.assertEqual(aggregated[0]["amount"], "200")
        self.assertEqual(aggregated[0]["aggregated_from"], 2)

    def test_lender_coordinate_dedups_receipt_alias_but_keeps_chunk_and_debt_section(self):
        common = {
            "kind": "lender_debt",
            "lender": "HDBank Hội sở",
            "amount": "100",
            "amount_unit": "vnd",
            "balance_role": "row",
            "source_shape": "table",
            "document_version_id": "sha256:nvl-2025",
            "source_table_line": 4,
            "source_line": 5,
            "source_column": 1,
            "period": "2025-12-31",
        }
        facts = (
            {**common, "chunk_id": "chunk-a", "debt_type": "short_term", "source_evidence_ids": ["receipt-a"]},
            # A second receipt alias for the same verified cell must not add
            # another 100m to the lender total.
            {**common, "chunk_id": "chunk-a", "debt_type": "short_term", "source_evidence_ids": ["receipt-b"]},
            # The same local line in a different chunk is a distinct bounded
            # observation and remains available to the source aggregation.
            {**common, "chunk_id": "chunk-b", "debt_type": "short_term", "source_evidence_ids": ["receipt-c"]},
            # Equal value in another debt section is a separate facility.
            {**common, "chunk_id": "chunk-a", "debt_type": "long_term", "source_evidence_ids": ["receipt-d"]},
        )

        aggregated = ExtractiveDocumentAdapter._aggregate_lender_facts(facts)

        self.assertEqual(len(aggregated), 1)
        self.assertEqual(aggregated[0]["amount"], "300")
        self.assertEqual(aggregated[0]["aggregated_from"], 3)
        self.assertEqual(
            set(aggregated[0]["source_evidence_ids"]),
            {"receipt-a", "receipt-b", "receipt-c", "receipt-d"},
        )

    def test_lender_same_cell_conflicting_values_are_not_added(self):
        common = {
            "kind": "lender_debt",
            "lender": "Ngân hàng H",
            "amount_unit": "vnd",
            "balance_role": "row",
            "source_shape": "table",
            "document_version_id": "sha256:one-document",
            "chunk_id": "chunk-a",
            "source_table_line": 4,
            "source_line": 5,
            "source_column": 1,
            "debt_type": "short_term",
            "period": "2025-12-31",
        }

        aggregated = ExtractiveDocumentAdapter._aggregate_lender_facts(
            (
                {**common, "amount": "100"},
                {**common, "amount": "120"},
            )
        )

        self.assertEqual({fact["amount"] for fact in aggregated}, {"100", "120"})
        self.assertTrue(all(fact.get("balance_conflict") for fact in aggregated))

    def test_complete_lender_list_with_conflict_cannot_publish_remaining_bank_winner(self):
        answer = _ConflictingLenderAdapter(None, corpus_id="c").answer(
            "NVL đang vay ngân hàng nào có dư nợ lớn nhất ngày 31/12/2025?",
            ticker="NVL",
            auth=AuthorizationContext("tenant-a", "user-a"),
        )

        self.assertEqual(answer.state, "partial")
        self.assertFalse(answer.claims[0]["complete"])
        self.assertTrue(any(fact.get("balance_conflict") for fact in answer.claims[0]["facts"]))
        self.assertNotIn("Ngân hàng có dư nợ lớn nhất trong tập nguồn được đánh dấu đầy đủ", answer.text)
        self.assertNotEqual(answer.claims[0].get("ranking_result"), "Ngân hàng A")

    def test_explicit_prior_period_is_read_from_parenthetical_total(self):
        quote = (
            "Khoản vay Ngân hàng TMCP Tiên Phong có tổng dư nợ tại ngày "
            "31/12/2025 là 3.608 tỷ Đồng (Ngày 31/12/2024 là 1.545 tỷ Đồng)."
        )

        observation = extract_financial_document_observation(
            quote,
            FinancialDocumentTopic.LENDER_DEBT_RANKING,
            requested_text="Ngân hàng nào có dư nợ ngày 31/12/2024?",
        )

        self.assertIsNotNone(observation)
        self.assertTrue(observation.direct)
        self.assertEqual(len(observation.facts), 1)
        self.assertEqual(observation.facts[0]["amount"], "1545")
        self.assertEqual(observation.facts[0]["period"], "2024-12-31")

    def test_mixed_currency_lender_rows_are_not_summed_as_one_balance(self):
        facts = (
            {
                "kind": "lender_debt",
                "lender": "Ngân hàng H",
                "amount": "100",
                "amount_unit": "ty dong",
                "balance_role": "row",
                "source_shape": "table",
                "source_line": 10,
                "period": "2025-12-31",
            },
            {
                "kind": "lender_debt",
                "lender": "Ngân hàng H",
                "amount": "5",
                "amount_unit": "usd",
                "balance_role": "row",
                "source_shape": "table",
                "source_line": 11,
                "period": "2025-12-31",
            },
        )

        aggregated = ExtractiveDocumentAdapter._aggregate_lender_facts(facts)

        self.assertEqual(len(aggregated), 2)
        self.assertEqual({fact["amount_unit"] for fact in aggregated}, {"ty dong", "usd"})

    def test_same_bank_branch_rows_aggregate_but_answer_remains_partial(self):
        repo = _LenderRepo(
            (
                _chunk(
                    "c-a",
                    "Khoản vay Ngân hàng A có dư nợ tại ngày 31/12/2025 là 100 tỷ Đồng.",
                ),
                _chunk(
                    "c-b",
                    "Khoản vay Ngân hàng A - Chi nhánh Bắc có dư nợ tại ngày 31/12/2025 là 50 tỷ Đồng.",
                ),
                _chunk(
                    "c-c",
                    "Khoản vay Ngân hàng B có tổng dư nợ tại ngày 31/12/2025 là 120 tỷ Đồng.",
                ),
            )
        )

        answer = ExtractiveDocumentAdapter(repo, corpus_id="c").answer(
            "NVL đang vay ngân hàng nào nhiều nhất ngày 31/12/2025?",
            ticker="NVL",
            auth=AuthorizationContext("tenant-a", "user-a"),
        )

        self.assertEqual(answer.state, "partial")
        self.assertIn("Ngân hàng A: 150 tỷ đồng", answer.text)
        self.assertIn("Ngân hàng B: 120 tỷ đồng", answer.text)
        self.assertNotIn("Ngân hàng có dư nợ lớn nhất trong tập nguồn được đánh dấu đầy đủ", answer.text)
        self.assertEqual(len(answer.claims), 1)
        self.assertFalse(answer.claims[0]["complete"])
        self.assertGreaterEqual(len(answer.evidence), 3)

    def test_partial_lender_facts_survive_validation_and_presentation(self):
        repo = _LenderRepo(
            (
                _chunk(
                    "c-total",
                    "Khoản vay Ngân hàng A có tổng dư nợ tại ngày 31/12/2025 là 100 tỷ Đồng.",
                ),
            )
        )
        answer = ExtractiveDocumentAdapter(repo, corpus_id="c").answer(
            "NVL đang vay ngân hàng nào nhiều nhất ngày 31/12/2025?",
            ticker="NVL",
            auth=AuthorizationContext("tenant-a", "user-a"),
        )
        obligation = Obligation(
            "lender-ranking",
            "document_fact",
            entities=("NVL",),
            concept_id="lender_debt_ranking",
            operation="ranking",
            requirements=AnswerRequirements(
                required_concepts=("lender_debt_ranking",),
                qualitative_concept="lender_debt_ranking",
                operation="ranking",
                requested_period=date(2025, 12, 31),
            ),
        )

        validated = validate_answer_obligations(
            TurnRequest("NVL đang vay ngân hàng nào nhiều nhất ngày 31/12/2025?", "lender-validation", ticker="NVL"),
            answer,
            obligations=(obligation,),
        )
        reconciled = reconcile_answer_obligations(validated, (obligation,))
        presented = compose_answer(reconciled, (obligation,))

        self.assertIn("Ngân hàng A", presented.text)
        self.assertIn("100 tỷ đồng", presented.text)
        self.assertIn("chưa đủ cơ sở", presented.text)
        # The ranking obligation remains unresolved, but the typed lender
        # observation must survive as a referenced table rather than being
        # replaced by a generic no-result notice.
        self.assertIn(presented.state, {"partial", "insufficient"})
        self.assertEqual(
            presented.routing_metadata["presentation"]["blocks"][0]["kind"],
            "reference",
        )
        self.assertFalse(presented.claims[0]["complete"])

    def test_large_vnd_lender_aggregate_is_grouped_without_changing_claim_value(self):
        repo = _LenderRepo(
            (
                _chunk(
                    "c-total",
                    "Khoản vay Ngân hàng A có tổng dư nợ tại ngày 31/12/2025 là "
                    "8046875692610 Đồng Việt Nam.",
                ),
            )
        )

        answer = ExtractiveDocumentAdapter(repo, corpus_id="c").answer(
            "NVL đang vay ngân hàng nào nhiều nhất ngày 31/12/2025?",
            ticker="NVL",
            auth=AuthorizationContext("tenant-a", "user-a"),
        )

        obligation = Obligation(
            "lender-ranking-format",
            "document_fact",
            entities=("NVL",),
            concept_id="lender_debt_ranking",
            operation="ranking",
            requirements=AnswerRequirements(
                required_concepts=("lender_debt_ranking",),
                qualitative_concept="lender_debt_ranking",
                operation="ranking",
                requested_period=date(2025, 12, 31),
            ),
        )
        validated = validate_answer_obligations(
            TurnRequest(
                "NVL đang vay ngân hàng nào nhiều nhất ngày 31/12/2025?",
                "lender-format-validation",
                ticker="NVL",
            ),
            answer,
            obligations=(obligation,),
        )
        presented = compose_answer(
            reconcile_answer_obligations(validated, (obligation,)),
            (obligation,),
        )

        self.assertIn("8.046.875.692.610 VND", presented.text)
        fact = answer.claims[0]["facts"][0]
        self.assertEqual(fact["amount"], "8046875692610")
        self.assertEqual(fact["amount_unit"], "vnd")
