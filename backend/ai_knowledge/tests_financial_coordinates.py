from dataclasses import replace

from django.test import SimpleTestCase

from ai_knowledge.application.financial_coordinates import CoordinateIdentity
from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2
from ai_knowledge.application.typed_query import (
    AnswerShape,
    FinancialOperandSpec,
    FinancialOperation,
    FinancialQueryPlanV2,
    QueryConstraint,
    QueryPlanningContext,
)
from ai_knowledge.application.typed_tables import (
    CellRole,
    TypedFinancialCell,
    TypedFinancialTable,
    TypedValueStatus,
)


class FinancialCoordinateContractTests(SimpleTestCase):
    def test_coordinate_identity_includes_every_material_dimension(self):
        table = self._table()
        cell = table.cells[0]

        identity = CoordinateIdentity.from_table_cell(table, cell)

        self.assertEqual(identity.document_version_id, "doc-v1")
        self.assertEqual(identity.table_id, "table-1")
        self.assertEqual(identity.row_path, ("Cộng",))
        self.assertEqual(identity.column_path, ("31/03/2026",))
        self.assertEqual(identity.position, "closing")
        self.assertEqual(identity.measure, "gross_amount")
        self.assertEqual(identity.unit, "VND")
        self.assertNotEqual(identity, replace(identity, position="opening"))

    def test_multi_cell_plan_serializes_every_operand(self):
        opening = FinancialOperandSpec(
            operand_id="opening",
            table_families=("inventory",),
            table_title_terms=("hàng tồn kho",),
            row_dimensions=(QueryConstraint("row_role", "total"),),
            column_dimensions=(QueryConstraint("position", "opening"),),
            measure="gross_amount",
            position="opening",
            periods=("2026-01-01",),
        )
        closing = replace(
            opening,
            operand_id="closing",
            column_dimensions=(QueryConstraint("position", "closing"),),
            position="closing",
            periods=("2026-03-31",),
        )
        plan = self._plan(operands=(opening, closing))

        restored = FinancialQueryPlanV2.from_dict(plan.as_dict())

        self.assertEqual(restored.operands, (opening, closing))

    def test_legacy_scalar_plan_projects_one_typed_operand(self):
        plan = self._plan(
            row_dimensions=(QueryConstraint("row_role", "total"),),
            column_dimensions=(QueryConstraint("position", "closing"),),
            operands=(),
        )

        self.assertEqual(len(plan.effective_operands), 1)
        operand = plan.effective_operands[0]
        self.assertEqual(operand.operand_id, "target")
        self.assertEqual(operand.row_dimensions, plan.row_dimensions)
        self.assertEqual(operand.position, "closing")

    def test_planner_emits_opening_and_closing_comparison_operands(self):
        plan = FinancialQueryPlannerV2().plan(
            "So sánh tổng hàng tồn kho đầu kỳ và cuối kỳ PNJ quý 1/2026",
            QueryPlanningContext(ticker="PNJ"),
        )

        self.assertEqual(plan.operation, FinancialOperation.COMPARISON)
        self.assertEqual(
            tuple(operand.operand_id for operand in plan.operands),
            ("opening", "closing"),
        )
        self.assertEqual(
            tuple(operand.position for operand in plan.operands),
            ("opening", "closing"),
        )

    def test_planner_emits_one_aggregation_operand_per_named_row(self):
        plan = FinancialQueryPlannerV2().plan(
            "Cộng hàng hóa và sản phẩm dở dang của PNJ quý 1/2026",
            QueryPlanningContext(ticker="PNJ"),
        )

        self.assertEqual(plan.operation, FinancialOperation.AGGREGATION)
        self.assertEqual(len(plan.operands), 2)
        self.assertTrue(
            all(len(operand.row_dimensions) == 1 for operand in plan.operands)
        )

    def test_summary_of_named_rows_is_a_table_summary(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Tóm tắt ba dòng Doanh thu tài chính, Chênh lệch tỷ giá "
                "và Lãi tiền gửi của DIG trong bảng Doanh thu tài chính"
            ),
            QueryPlanningContext(ticker="DIG"),
        )

        self.assertEqual(plan.operation, FinancialOperation.TABLE_SUMMARY)

    def test_explicit_calculated_total_is_not_a_published_total_lookup(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Hãy tính tổng Vay ngân hàng thuyết minh 22.1 và "
                "Vay ngân hàng thuyết minh 22.2 của KDH"
            ),
            QueryPlanningContext(ticker="KDH"),
        )

        self.assertEqual(plan.operation, FinancialOperation.AGGREGATION)

    def test_hierarchical_row_path_is_a_matrix_lookup_for_any_table_family(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Trong bảng Cho vay khách hàng của MBB, "
                "Dư nợ cho vay > Giáo dục và Đào tạo "
                "tại 31/03/2026 là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="MBB"),
        )

        self.assertEqual(plan.operation, FinancialOperation.MATRIX_LOOKUP)

    def test_explicit_row_and_column_wording_is_a_matrix_lookup(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Trong 5. PHẢI THU VỀ CHO VAY NGẮN HẠN của HHV, "
                "giá trị tại dòng Bên khác > Cộng và cột "
                "01.01.2025 VND là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="HHV"),
        )

        self.assertEqual(plan.operation, FinancialOperation.MATRIX_LOOKUP)

    def test_total_of_two_named_material_rows_is_an_aggregation(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Tổng cộng của Cho vay chiết khấu thương phiếu và "
                "các giấy tờ có giá và Nợ cho vay được khoanh "
                "của STB tại cuối kỳ"
            ),
            QueryPlanningContext(ticker="STB"),
        )

        self.assertEqual(plan.operation, FinancialOperation.AGGREGATION)

    def test_column_unit_separator_after_date_remains_a_point_lookup(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Tiền gửi có kỳ hạn của SHB tại "
                "31/12/2025 > Triệu đồng là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="SHB"),
        )

        self.assertEqual(plan.operation, FinancialOperation.POINT_LOOKUP)

    def test_equity_balance_without_movement_is_a_point_lookup(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Theo thuyết minh Tình hình thay đổi vốn chủ sở hữu "
                "của ACB, Lợi nhuận chưa phân phối tại "
                "Số dư 31/03/2026 là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="ACB"),
        )

        self.assertEqual(plan.operation, FinancialOperation.POINT_LOOKUP)

    def test_exact_date_does_not_assume_document_relative_position(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Theo thuyết minh Cho vay khách hàng của CTG, "
                "Cho vay đối với các tổ chức nước ngoài tại 31/12/2025 "
                "là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="CTG"),
        )

        self.assertEqual(plan.periods, ("2025-12-31",))
        self.assertEqual(plan.position, "")
        self.assertNotIn(
            "position",
            {
                constraint.dimension
                for constraint in plan.column_dimensions
            },
        )

    def test_iso_date_in_evaluation_context_is_a_hard_cell_period(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Trong 2a. Chứng khoán kinh doanh của GMD, giá trị tại "
                "dòng Cổ phiếu > Cộng và cột Số đầu năm Giá gốc là "
                "bao nhiêu (mốc dữ liệu 2024-01-01)?"
            ),
            QueryPlanningContext(ticker="GMD"),
        )

        self.assertEqual(plan.periods, ("2024-01-01",))

    def test_explicit_numbered_table_reference_becomes_a_retrieval_anchor(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Số liệu công bố tại 17. CÁC KHOẢN NỢ CHÍNH PHỦ VÀ NHNN "
                "của VIB, Vay NHNN tại 31/12/2025 là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="VIB"),
        )

        self.assertEqual(
            plan.table_title_terms,
            ("17 cac khoan no chinh phu va nhnn",),
        )

    def test_simple_numbered_note_reference_becomes_retrieval_anchor(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Theo 2. Báo cáo bộ phận của CII, "
                "Giá vốn > Cộng tại Cộng là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="CII"),
        )

        self.assertEqual(
            plan.explicit_table_title_terms,
            ("2 bao cao bo phan",),
        )
        self.assertEqual(plan.operation, FinancialOperation.MATRIX_LOOKUP)

    def test_two_hierarchical_total_rows_are_aggregation_operands(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Trong 25. PHẢI TRẢ KHÁC của VCG, tổng "
                "Dài hạn > TỔNG CỘNG và Ngắn hạn > TỔNG CỘNG "
                "tại Số đầu năm là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="VCG"),
        )

        self.assertEqual(plan.operation, FinancialOperation.AGGREGATION)
        self.assertEqual(len(plan.operands), 2)
        self.assertEqual(
            {
                operand.row_dimensions[0].value
                for operand in plan.operands
            },
            {"dai han tong cong", "ngan han tong cong"},
        )

    def test_numbered_safety_coordinate_keeps_exact_table_anchor(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Trong 11. INTANGIBLE ASSETS của NT2, "
                "COST > Additions tại Total VND là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="NT2"),
        )

        self.assertEqual(
            plan.explicit_table_title_terms,
            ("11 intangible assets",),
        )
        self.assertEqual(plan.operation, FinancialOperation.MATRIX_LOOKUP)

    def test_non_numbered_note_title_is_an_explicit_table_anchor(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Theo Danh sách các bên liên quan có giao dịch và số dư "
                "chủ yếu trong năm: của GEX, Cho vay > Cộng tại "
                "Năm nay > VND là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="GEX"),
        )

        self.assertEqual(
            plan.explicit_table_title_terms,
            (
                "danh sach cac ben lien quan co giao dich va so du "
                "chu yeu trong nam",
            ),
        )

    def test_simple_point_lookup_keeps_explicit_percentage_column(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Theo 27. VỐN CHỦ SỞ HỮU của GEE, Cộng tại % "
                "là bao nhiêu (mốc dữ liệu 2024-12-31)?"
            ),
            QueryPlanningContext(ticker="GEE"),
        )

        self.assertEqual(plan.operation, FinancialOperation.POINT_LOOKUP)
        self.assertIn(
            ("hierarchical_column", "percentage", True),
            {
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.column_dimensions
            },
        )

    def test_matrix_coordinate_has_independent_hard_row_and_column_paths(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Theo Annex 2 : TANGIBLE FIXED ASSETS của VTP, "
                "Cost > Increase tại Total > VND là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="VTP"),
        )

        self.assertIn(
            ("hierarchical_row", "cost increase", True),
            {
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            },
        )
        self.assertIn(
            ("hierarchical_column", "total vnd", True),
            {
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.column_dimensions
            },
        )

    def test_comparison_keeps_the_requested_hierarchical_row(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Trong 16.2.1 Tài sản thuế thu nhập doanh nghiệp hoãn "
                "lại của BVH, Trong đó: > - Khác thay đổi bao nhiêu "
                "từ Ngày 31 tháng 12 năm 2024 VND sang Ngày 31 tháng "
                "12 năm 2025 VND?"
            ),
            QueryPlanningContext(ticker="BVH"),
        )

        self.assertEqual(plan.operation, FinancialOperation.COMPARISON)
        self.assertIn(
            ("hierarchical_row", "trong do khac", True),
            {
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            },
        )
        self.assertEqual(
            tuple(operand.periods for operand in plan.operands),
            (("2024-12-31",), ("2025-12-31",)),
        )

    def test_trailing_in_table_reference_becomes_a_retrieval_anchor(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Theo bảng nguồn, cộng hai dòng của EIB "
                "trong bảng 26.3. Rủi ro thanh khoản."
            ),
            QueryPlanningContext(ticker="EIB"),
        )

        self.assertEqual(
            plan.table_title_terms,
            ("26 3 rui ro thanh khoan",),
        )

    def test_table_title_semantics_do_not_become_required_row_dimensions(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Trong bảng 10. TÀI SẢN NGẮN HẠN KHÁC của VCI, "
                "Tiền ký quỹ giao dịch chứng khoán phái sinh "
                "tại 31/03/2026 là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="VCI"),
        )

        self.assertNotIn(
            ("maturity", "ngan han"),
            {
                (constraint.dimension, constraint.value)
                for constraint in plan.row_dimensions
                if constraint.required
            },
        )

    def test_calculated_aggregation_does_not_require_a_published_total_row(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Hãy tính tổng Vay ngân hàng thuyết minh 22.1 và "
                "Vay ngân hàng thuyết minh 22.2 của KDH "
                "trong bảng 22. VAY."
            ),
            QueryPlanningContext(ticker="KDH"),
        )

        self.assertEqual(plan.operation, FinancialOperation.AGGREGATION)
        self.assertNotIn(
            ("row_role", "total"),
            {
                (constraint.dimension, constraint.value)
                for constraint in plan.row_dimensions
                if constraint.required
            },
        )

    def test_audited_comparative_column_does_not_set_document_report_type(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Tiền gửi của VCB thay đổi từ 31/12/2025 "
                "(đã kiểm toán) sang 31/03/2026 thế nào?"
            ),
            QueryPlanningContext(ticker="VCB"),
        )

        self.assertEqual(plan.report_type, "")

    def test_value_label_rieng_le_does_not_set_separate_scope(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Trong 41.2.1 Rủi ro tín dụng của BVH, giá trị tại dòng "
                "TÀI SẢN > TỔNG CỘNG và cột Bị giảm giá trị riêng lẻ (*) "
                "là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="BVH"),
        )

        self.assertIsNone(plan.consolidated)

    def test_comparison_word_inside_table_title_does_not_change_operation(self):
        plan = FinancialQueryPlannerV2().plan(
            (
                "Ô Phải thu về cho vay ngắn hạn của DXG tại 31/12/2025 "
                "trong bảng 36. SỐ LIỆU SO SÁNH được ghi dấu gạch."
            ),
            QueryPlanningContext(ticker="DXG"),
        )

        self.assertEqual(plan.operation, FinancialOperation.POINT_LOOKUP)

    @staticmethod
    def _plan(**overrides):
        payload = {
            "schema_version": "financial-query-plan/v2",
            "planner_version": "test",
            "operation": FinancialOperation.COMPARISON,
            "answer_shape": AnswerShape.COMPARISON,
            "ticker": "AAA",
            "periods": ("2026-03-31",),
            "report_type": "",
            "consolidated": True,
            "table_families": ("inventory",),
            "table_title_terms": ("hàng tồn kho",),
            "row_dimensions": (),
            "column_dimensions": (),
            "measure": "gross_amount",
            "position": "closing",
            "unit_preference": "monetary",
            "aggregation": "",
            "required_fields": ("ticker", "table_family"),
            "missing_dimensions": (),
            "clarification_required": False,
            "clarification_prompt": "",
            "confidence": 1.0,
            "reasons": ("test",),
            "operands": (),
        }
        payload.update(overrides)
        return FinancialQueryPlanV2(**payload)

    @staticmethod
    def _table():
        cell = TypedFinancialCell(
            cell_id="cell-1",
            row_index=1,
            column_index=1,
            row_path=("Cộng",),
            column_path=("31/03/2026",),
            role=CellRole.DATA,
            raw_value="1.000",
            normalized_value="1000",
            scaled_value="1000",
            status=TypedValueStatus.NUMERIC,
            measure="gross_amount",
            period="2026-03-31",
            position="closing",
            unit="VND",
            currency="VND",
            source_line=42,
            confidence=1.0,
        )
        return TypedFinancialTable(
            schema_version="typed-financial-table/v2",
            parser_version="test",
            table_id="table-1",
            document_version_id="doc-v1",
            source_locator="AAA.md",
            ticker="AAA",
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
            note_number="7",
            note_title="Hàng tồn kho",
            table_title="Hàng tồn kho",
            table_family="inventory",
            industry_profile="general",
            currency="VND",
            unit="VND",
            unit_source="explicit",
            header_depth=1,
            row_axis=(),
            column_axis=(),
            cells=(cell,),
            validation_issues=(),
            searchable=True,
        )
