from __future__ import annotations

import json
from pathlib import Path

from django.test import SimpleTestCase
from jsonschema import validate

from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2
from ai_knowledge.application.typed_query import (
    AnswerShape,
    FinancialOperation,
    QueryPlanningContext,
)


class FinancialQueryPlannerV2Tests(SimpleTestCase):
    def setUp(self):
        self.planner = FinancialQueryPlannerV2()

    def test_classifies_investor_questions_by_answer_shape(self):
        cases = (
            (
                "Phương tiện vận tải, truyền dẫn của ANV cuối quý 1/2026 là bao nhiêu?",
                FinancialOperation.MATRIX_LOOKUP,
                "fixed_assets",
            ),
            (
                "Doanh thu theo bộ phận của FPT được trình bày thế nào?",
                FinancialOperation.TABLE_SUMMARY,
                "segment_information",
            ),
            (
                "So sánh tiền mặt cuối kỳ và đầu kỳ của BWE",
                FinancialOperation.COMPARISON,
                "cash_and_cash_equivalents",
            ),
            (
                "Tổng thành phẩm và sản phẩm dở dang của PNJ",
                FinancialOperation.AGGREGATION,
                "inventory",
            ),
        )

        for query, operation, family in cases:
            with self.subTest(query=query):
                plan = self.planner.plan(query, QueryPlanningContext())
                self.assertEqual(plan.operation, operation)
                self.assertIn(family, plan.table_families)

    def test_requests_measure_for_fixed_asset_matrix_when_missing(self):
        plan = self.planner.plan(
            "Máy móc và thiết bị của BAF quý 1/2026 là bao nhiêu?",
            QueryPlanningContext(),
        )

        self.assertEqual(plan.operation, FinancialOperation.MATRIX_LOOKUP)
        self.assertTrue(plan.clarification_required)
        self.assertEqual(plan.missing_dimensions, ("measure",))
        self.assertEqual(
            plan.clarification_prompt,
            "Bạn muốn tra nguyên giá, hao mòn lũy kế hay giá trị còn lại?",
        )

    def test_explicit_measure_and_period_produce_executable_matrix_plan(self):
        plan = self.planner.plan(
            "Giá trị còn lại cuối kỳ của máy móc thiết bị ANV quý 1/2026",
            QueryPlanningContext(),
        )

        self.assertFalse(plan.clarification_required)
        self.assertEqual(plan.measure, "carrying_amount")
        self.assertEqual(plan.position, "closing")
        self.assertEqual(plan.periods, ("2026-03-31",))
        self.assertEqual(plan.ticker, "ANV")
        self.assertEqual(plan.answer_shape, AnswerShape.SCALAR)

        schema_path = (
            Path(__file__).resolve().parents[2]
            / "contracts"
            / "ai_knowledge"
            / "v2"
            / "financial_query_plan.schema.json"
        )
        validate(
            instance=plan.as_dict(),
            schema=json.loads(schema_path.read_text("utf-8")),
        )

    def test_rejects_invalid_structured_planner_output(self):
        class InvalidPlanner:
            def plan(self, query, deterministic_plan):
                return {
                    **deterministic_plan.as_dict(),
                    "operation": "invent_financial_fact",
                }

        planner = FinancialQueryPlannerV2(structured_planner=InvalidPlanner())
        plan = planner.plan(
            "Khoản mục liên quan của ACB là bao nhiêu?",
            QueryPlanningContext(),
        )

        self.assertIn("structured_planner_rejected", plan.reasons)

    def test_comparison_of_opening_and_closing_does_not_collapse_to_one_position(self):
        plan = self.planner.plan(
            (
                "So sánh giá trị còn lại đầu kỳ và cuối kỳ của "
                "máy móc thiết bị ANV quý 1/2026"
            ),
            QueryPlanningContext(),
        )

        self.assertEqual(plan.operation, FinancialOperation.COMPARISON)
        self.assertEqual(plan.position, "")
        self.assertEqual(
            {
                constraint.value
                for constraint in plan.column_dimensions
                if constraint.dimension == "position"
            },
            {"opening", "closing"},
        )

    def test_compiles_derived_questions_to_explicit_decimal_operators(self):
        cases = (
            (
                "Doanh thu FPT năm 2025 tăng bao nhiêu phần trăm so với năm trước?",
                "growth_rate",
            ),
            (
                "CFO trên LNST của FPT năm 2025 là bao nhiêu?",
                "ratio",
            ),
            (
                "Tiền cuối kỳ có khớp với tiền đầu kỳ cộng lưu chuyển tiền thuần không?",
                "reconciliation",
            ),
            (
                "Công ty nào có tỷ lệ cao nhất?",
                "maximum",
            ),
        )

        for query, operator in cases:
            with self.subTest(query=query):
                plan = self.planner.plan(
                    query,
                    QueryPlanningContext(ticker="FPT"),
                )
                self.assertEqual(
                    plan.operation,
                    FinancialOperation.AGGREGATION,
                )
                self.assertEqual(plan.aggregation, operator)

    def test_named_ratio_metric_remains_a_lookup(self):
        plan = self.planner.plan(
            "ROE của TCB năm 2025 là bao nhiêu?",
            QueryPlanningContext(ticker="TCB"),
        )

        self.assertNotEqual(plan.operation, FinancialOperation.AGGREGATION)
        self.assertEqual(plan.aggregation, "")

    def test_maps_common_vn100_note_topics_and_keeps_generic_row_query(self):
        cases = (
            ("Tiền mặt của BWE quý 1/2026", "cash_and_cash_equivalents"),
            ("Chứng khoán kinh doanh của HDB", "securities_portfolio"),
            ("Vốn điều lệ của HCM", "equity_and_eps"),
            ("Tiền gửi khách hàng của LPB", "customer_deposits"),
            (
                "Đầu tư nắm giữ đến ngày đáo hạn của HT1",
                "securities_portfolio",
            ),
        )
        for query, family in cases:
            with self.subTest(query=query):
                plan = self.planner.plan(
                    query,
                    QueryPlanningContext(ticker="AAA"),
                )
                self.assertIn(family, plan.table_families)
                self.assertTrue(
                    any(
                        constraint.dimension == "query_row"
                        for constraint in plan.row_dimensions
                    )
                )

    def test_short_term_bank_borrowing_is_a_hierarchical_note_lookup(self):
        plan = self.planner.plan(
            "Số cuối năm vay ngân hàng ngắn hạn của VNG trong 2025 như thế nào?",
            QueryPlanningContext(ticker="VNG"),
        )

        self.assertIn("borrowings_and_debt", plan.table_families)
        self.assertEqual(plan.position, "closing")
        self.assertEqual(plan.periods, ("2025-12-31",))
        self.assertTrue(any(
            constraint.dimension == "financing_source"
            and constraint.value == "vay ngan hang"
            and constraint.required
            for constraint in plan.row_dimensions
        ))
        self.assertTrue(any(
            constraint.dimension == "maturity"
            and constraint.value == "ngan han"
            and constraint.required
            for constraint in plan.row_dimensions
        ))
        self.assertNotIn("vay ngan hang", plan.table_title_terms)

    def test_plans_multiple_requested_inventory_rows_without_summing(self):
        plan = self.planner.plan(
            (
                "Thành phẩm và sản phẩm dở dang của PNJ trong "
                "thuyết minh hàng tồn kho quý 1/2026 là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="PNJ"),
        )

        self.assertEqual(plan.operation, FinancialOperation.ROW_LOOKUP)
        self.assertEqual(
            {
                constraint.value
                for constraint in plan.row_dimensions
                if constraint.dimension == "inventory_item"
            },
            {"thanh pham", "san pham do dang"},
        )

    def test_maps_capital_and_sbv_reserve_rate_rows(self):
        capital = self.planner.plan(
            "Vốn điều lệ của HCM quý 1/2026 là bao nhiêu?",
            QueryPlanningContext(ticker="HCM"),
        )
        reserve = self.planner.plan(
            (
                "Tiền gửi VND không kỳ hạn và dưới 12 tháng tại "
                "Ngân hàng Nhà nước của LPB quý 1/2026 là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="LPB"),
        )

        self.assertTrue(
            any(
                constraint.dimension == "capital_item"
                for constraint in capital.row_dimensions
            )
        )
        self.assertIn("customer_deposits", reserve.table_families)
        self.assertTrue(
            any(
                constraint.dimension == "deposit_item"
                for constraint in reserve.row_dimensions
            )
        )
