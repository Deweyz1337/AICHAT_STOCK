from __future__ import annotations

from unittest.mock import patch

from django.test import SimpleTestCase

from ai_chat.application.evidence_followup import answer_evidence_followup
from ai_chat.application.routing import AutomaticRoutePlanner, CoverageResolver
from ai_chat.application.verification import bind_verified_claims
from ai_chat.domain.contracts import TurnRequest
from ai_chat.domain.intent import narrow_metric_obligations
from clawdata.financial_facts import fetch_financial_facts, resolve_metric_keys


class GovernedMetricOntologyTests(SimpleTestCase):
    def test_broad_financial_statement_wording_maps_to_verified_fields(self):
        cases = {
            "Phải trả người bán của HPG": "trade_payables",
            "Dự phòng giảm giá hàng tồn kho của DGC": "inventory_allowance",
            "Chi phí thuế thu nhập hoãn lại của VNM": "deferred_income_tax_expense",
            "Tiền trả nợ gốc vay của MWG": "repayments_of_borrowings",
            "Khả năng thanh toán nhanh của REE": "quick_ratio",
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                metrics, unknown = resolve_metric_keys(None, user_message=query)
                self.assertIn(expected, metrics)
                self.assertEqual(unknown, [])

    def test_formula_metrics_are_canonical_concepts_not_question_cases(self):
        metrics, _unknown = resolve_metric_keys(
            None,
            user_message="FCF và chu kỳ chuyển đổi tiền mặt của FPT",
        )
        self.assertIn("free_cash_flow", metrics)
        self.assertIn("cash_conversion_cycle", metrics)


class _Cursor:
    def __init__(self, row):
        self.row = row
        self.sql = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql, params=None):
        self.sql.append((sql, params))

    def fetchone(self):
        return self.row


class _Connection:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self):
        return self._cursor


class DerivedFinancialFactTests(SimpleTestCase):
    def test_fcf_uses_same_period_verified_operands_and_records_formula(self):
        cursor = _Cursor((2025, 4, "100", "-30"))
        with patch("clawdata.financial_facts.structured_connection", return_value=_Connection(cursor)):
            payload = fetch_financial_facts("FPT", ["free_cash_flow"], "2025-12-31")
        fact = payload["facts"][0]
        self.assertEqual(fact["value"], "70")
        self.assertEqual(fact["claim_type"], "derived")
        self.assertEqual(
            fact["operands"],
            {"operating_cash_flow": "100", "capital_expenditure_cash_outflow": "-30"},
        )
        self.assertIn("cfa18", cursor.sql[-1][0])
        self.assertIn("cfa23", cursor.sql[-1][0])

    def test_cash_conversion_cycle_uses_three_ratio_operands(self):
        cursor = _Cursor((2025, 4, "40", "70", "25"))
        with patch("clawdata.financial_facts.structured_connection", return_value=_Connection(cursor)):
            payload = fetch_financial_facts(
                "HPG", ["cash_conversion_cycle"], "2025-12-31"
            )
        fact = payload["facts"][0]
        self.assertEqual(fact["value"], "85")
        self.assertEqual(
            fact["formula"],
            "receivables_days + inventory_days - payables_days",
        )

    def test_debt_to_assets_is_calculated_from_same_period_balance_sheet(self):
        cursor = _Cursor((2025, 4, "45", "100"))
        with patch("clawdata.financial_facts.structured_connection", return_value=_Connection(cursor)):
            payload = fetch_financial_facts("VNM", ["debt_to_assets"], "2025-12-31")
        fact = payload["facts"][0]
        self.assertEqual(fact["value"], "45.00")
        self.assertEqual(
            fact["operands"], {"total_liabilities": "45", "total_assets": "100"}
        )

    def test_ratio_wording_does_not_publish_adjacent_raw_balances(self):
        query = "Tỷ lệ nợ phải trả trên tổng tài sản của VNM là bao nhiêu?"
        metrics, _unknown = resolve_metric_keys(None, user_message=query)
        self.assertEqual(narrow_metric_obligations(query, metrics), ["debt_to_assets"])


class MultiCandidateRouterTests(SimpleTestCase):
    def test_exact_structured_coverage_keeps_r1_without_document_probe(self):
        document_calls = []
        resolver = CoverageResolver(
            lambda obligation: document_calls.append(obligation) or True,
            "corpus-p1",
            structured_probe=lambda _obligation: True,
        )
        decision = AutomaticRoutePlanner(resolver).plan(
            TurnRequest("ROE của FPT", "structured-covered", ticker="FPT"),
            has_ticker=True,
        )
        self.assertEqual(decision.route_id, "R1")
        self.assertEqual(document_calls, [])

    def test_unresolved_structured_metric_can_select_exact_r2_candidate(self):
        resolver = CoverageResolver(
            lambda _obligation: True,
            "corpus-p1",
            structured_probe=lambda _obligation: False,
        )
        decision = AutomaticRoutePlanner(resolver).plan(
            TurnRequest("Thông tin quản trị chuyên biệt của FPT", "r2-covered", ticker="FPT"),
            has_ticker=True,
        )
        self.assertEqual(decision.route_id, "R2")
        self.assertEqual(
            [(item.route_id, item.coverage) for item in decision.execution_plan.candidates],
            [("R1", "none"), ("R2", "exact")],
        )

    def test_obligation_carries_original_query_for_provider_coverage(self):
        seen = []
        resolver = CoverageResolver(
            structured_probe=lambda obligation: seen.append(obligation.query_text) or True
        )
        AutomaticRoutePlanner(resolver).plan(
            TurnRequest("Phải trả người bán của HPG", "query-contract", ticker="HPG"),
            has_ticker=True,
        )
        self.assertEqual(seen, ["Phải trả người bán của HPG"])


class EvidenceAwareFollowupTests(SimpleTestCase):
    def _context(self, metadata):
        return {
            "source_turn_id": "turn-previous",
            "capability_id": "document_explanation",
            "evidence": [{
                "evidence_id": "evidence-1",
                "source_type": "document_chunk",
                "source_ref": "chunk-1",
                "claim_scope": "board_of_directors",
                "metadata": metadata,
            }],
        }

    def test_page_scope_and_file_are_answered_from_previous_ledger(self):
        answer = answer_evidence_followup(
            "Nguồn ở trang nào và là hợp nhất hay riêng lẻ?",
            self._context({
                "source_file": "FPT_BCTN_2025.pdf",
                "page_start": 42,
                "page_end": 43,
                "scope": "consolidated",
                "period_end": "2025-12-31",
            }),
        )
        self.assertIsNotNone(answer)
        answer = bind_verified_claims(answer)
        self.assertEqual(answer.state, "full")
        self.assertIn("FPT_BCTN_2025.pdf", answer.text)
        self.assertIn("trang 42-43", answer.text)
        self.assertIn("phạm vi consolidated", answer.text)
        self.assertEqual(answer.claims[0]["evidence_ids"], ["evidence-1"])

    def test_requested_missing_audit_metadata_is_explicitly_partial(self):
        answer = answer_evidence_followup(
            "Báo cáo kiểm toán hay soát xét?",
            self._context({"source_file": "HPG_2025.pdf", "page_start": 1}),
        )
        self.assertEqual(answer.state, "partial")
        self.assertEqual(answer.degradation, "requested_provenance_metadata_missing")
        self.assertIn("trạng thái kiểm toán/soát xét", answer.text)

    def test_no_previous_evidence_fails_closed(self):
        answer = answer_evidence_followup(
            "Nguồn ở đâu?",
            {"capability_id": "financial_fact", "evidence": []},
        )
        self.assertEqual(answer.state, "insufficient")
        self.assertEqual(answer.degradation, "previous_turn_evidence_unavailable")
