from dataclasses import replace
from pathlib import Path

from django.test import SimpleTestCase

from ai_knowledge.application.canonical_table_parser import (
    CanonicalFinancialTableParserV2,
)
from ai_knowledge.application.note_tables import FinancialNoteTable
from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2
from ai_knowledge.application.table_candidates import (
    HierarchicalTableCandidateBuilder,
)
from ai_knowledge.application.table_execution import (
    ExecutionStatus,
    FinancialTableExecutor,
)
from ai_knowledge.application.typed_query import (
    FinancialOperation,
    QueryConstraint,
    QueryPlanningContext,
)
from ai_knowledge.application.typed_tables import TypedValueStatus


class Fresh50PlanningRegressionTests(SimpleTestCase):
    def setUp(self):
        self.planner = FinancialQueryPlannerV2()

    def plan(self, query: str, ticker: str):
        return self.planner.plan(
            query,
            QueryPlanningContext(ticker=ticker),
        )

    def test_published_total_is_a_total_row_lookup_not_an_aggregation(self):
        plan = self.plan(
            "Tổng tiền và các khoản tương đương tiền cuối quý 1/2026 "
            "của CII là bao nhiêu?",
            "CII",
        )

        self.assertEqual(plan.operation, FinancialOperation.POINT_LOOKUP)
        self.assertIn(
            ("row_role", "total", True),
            tuple(
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            ),
        )

    def test_fixed_asset_movement_keeps_full_hierarchical_target(self):
        plan = self.plan(
            "Hao mòn lũy kế do thanh lý phần mềm vi tính của TCB "
            "trong quý 1/2026 là bao nhiêu?",
            "TCB",
        )

        self.assertEqual(plan.operation, FinancialOperation.MATRIX_LOOKUP)
        self.assertIn(
            ("movement", "thanh ly", True),
            tuple(
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            ),
        )
        self.assertEqual(plan.measure, "accumulated_depreciation")
        self.assertIn(
            ("asset_class", "phan mem vi tinh", True),
            {
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            },
        )

    def test_explicit_dash_question_requires_a_dash_status(self):
        plan = self.plan(
            "Lợi nhuận trong năm phân bổ vào quỹ khác thuộc vốn chủ sở hữu "
            "của BSR là dấu gạch; có được hiểu là 0 không?",
            "BSR",
        )

        self.assertIn(
            ("value_status", "dash_ambiguous", True),
            {
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            },
        )

    def test_natural_change_question_is_planned_as_comparison(self):
        plan = self.plan(
            "Hàng hóa tồn kho của DGW tăng hay giảm từ đầu năm "
            "đến cuối quý 1/2026?",
            "DGW",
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
        self.assertEqual(plan.table_families, ("inventory",))
        self.assertIn(
            ("inventory_item", "hang hoa", True),
            tuple(
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            ),
        )

    def test_explicit_table_summary_phrase_is_not_a_point_lookup(self):
        plan = self.plan(
            "Tóm tắt bảng hàng tồn kho quý 1/2026 của FPT và dẫn "
            "nguồn cho các số được công bố.",
            "FPT",
        )

        self.assertEqual(plan.operation, FinancialOperation.TABLE_SUMMARY)

    def test_opening_date_creates_a_hard_opening_position(self):
        plan = self.plan(
            "Hàng hóa tồn kho của GAS tại ngày 01/01/2026 là bao nhiêu?",
            "GAS",
        )

        self.assertEqual(plan.position, "opening")
        self.assertIn(
            ("position", "opening", True),
            tuple(
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.column_dimensions
            ),
        )

    def test_named_opening_year_maps_to_first_day_of_that_year(self):
        plan = self.plan(
            "Giá gốc hàng hóa tồn kho của CTR tại đầu năm 2026 là bao nhiêu?",
            "CTR",
        )

        self.assertEqual(plan.position, "opening")
        self.assertEqual(plan.periods, ("2026-01-01",))

    def test_opening_year_inside_quarter_query_uses_year_start(self):
        plan = self.plan(
            "Trong thuyết minh hàng tồn kho quý 1/2026 của BCM, dấu gạch "
            "tại dự phòng tổng hàng tồn kho đầu năm có phải bằng 0 không?",
            "BCM",
        )

        self.assertEqual(plan.position, "opening")
        self.assertEqual(plan.periods, ("2026-01-01",))

    def test_quarter_end_date_is_exact_without_assuming_report_position(self):
        plan = self.plan(
            "Tổng tiền và các khoản tương đương tiền của FRT tại "
            "ngày 31/03/2026 là bao nhiêu?",
            "FRT",
        )

        self.assertEqual(plan.position, "")
        self.assertNotIn(
            "position",
            {
                constraint.dimension
                for constraint in plan.column_dimensions
            },
        )

    def test_total_inventory_comparison_keeps_total_role_and_two_positions(self):
        plan = self.plan(
            "So sánh tổng hàng tồn kho của PNJ tại ngày 31/12/2025 "
            "và 31/03/2026.",
            "PNJ",
        )

        self.assertEqual(plan.operation, FinancialOperation.COMPARISON)
        self.assertIn(
            ("row_role", "total", True),
            tuple(
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            ),
        )
        self.assertEqual(
            {
                constraint.value
                for constraint in plan.column_dimensions
                if constraint.dimension == "position"
            },
            {"opening", "closing"},
        )

    def test_other_loans_is_a_required_row_target(self):
        plan = self.plan(
            "Cho vay khác của CTG tại ngày 31/12/2025 là bao nhiêu "
            "theo thuyết minh cho vay khách hàng?",
            "CTG",
        )

        self.assertEqual(
            plan.table_families,
            ("loans_and_credit_quality",),
        )
        self.assertIn(
            ("loan_item", "cho vay khac", True),
            tuple(
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            ),
        )

    def test_named_inventory_items_make_total_an_aggregation(self):
        plan = self.plan(
            "Tổng nguyên liệu vật liệu và thành phẩm tồn kho cuối quý 1/2026 "
            "của ANV là bao nhiêu?",
            "ANV",
        )

        self.assertEqual(plan.operation, FinancialOperation.AGGREGATION)
        self.assertEqual(
            {
                constraint.value
                for constraint in plan.row_dimensions
                if constraint.dimension == "inventory_item"
                and constraint.required
            },
            {"nguyen lieu vat lieu", "thanh pham"},
        )

    def test_cong_two_named_inventory_items_is_an_aggregation(self):
        plan = self.plan(
            "Cộng nguyên liệu vật liệu với hàng hóa tồn kho của VNM "
            "tại 31/03/2026.",
            "VNM",
        )

        self.assertEqual(plan.operation, FinancialOperation.AGGREGATION)

    def test_investor_summary_phrases_are_table_summaries(self):
        for query in (
            "Trình bày ngắn gọn toàn bộ bảng hàng tồn kho quý 1/2026 "
            "của VNM kèm dấu vết nguồn.",
            "Tóm lược bảng tồn kho MWG tại cuối quý 1/2026 và gắn nguồn.",
        ):
            with self.subTest(query=query):
                plan = self.plan(query, "VNM")
                self.assertEqual(
                    plan.operation,
                    FinancialOperation.TABLE_SUMMARY,
                )

    def test_bien_dong_giua_opening_and_quarter_end_is_comparison(self):
        plan = self.plan(
            "Hàng hóa tồn kho MSN biến động thế nào giữa đầu năm "
            "và hết quý 1/2026?",
            "MSN",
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
        self.assertEqual(plan.measure, "gross_amount")

    def test_inventory_item_lookup_defaults_to_gross_amount(self):
        plan = self.plan(
            "Hàng hóa tồn kho VNM tại 31/03/2026 là bao nhiêu?",
            "VNM",
        )

        self.assertEqual(plan.measure, "gross_amount")

    def test_end_of_month_comparison_resolves_opening_and_closing_dates(self):
        plan = self.plan(
            "Đối chiếu tổng tồn kho SAB đầu năm 2026 và cuối tháng 3/2026.",
            "SAB",
        )

        self.assertEqual(plan.operation, FinancialOperation.COMPARISON)
        self.assertEqual(
            plan.periods,
            ("2026-03-31", "2026-01-01"),
        )
        self.assertEqual(plan.position, "")

    def test_fixed_asset_transfer_targets_movement_and_asset_class(self):
        plan = self.plan(
            "Nguyên giá máy móc thiết bị MSN chuyển từ xây dựng cơ bản "
            "dở dang trong quý 1/2026 là bao nhiêu?",
            "MSN",
        )

        self.assertEqual(plan.operation, FinancialOperation.MATRIX_LOOKUP)
        self.assertEqual(plan.table_families, ("fixed_assets",))
        required = {
            (
                constraint.dimension,
                constraint.value,
                constraint.required,
            )
            for constraint in plan.row_dimensions
        }
        self.assertIn(
            ("asset_class", "may moc va thiet bi", True),
            required,
        )
        self.assertIn(
            (
                "movement",
                "chuyen tu xay dung co ban do dang",
                True,
            ),
            required,
        )

    def test_fixed_asset_completed_construction_targets_both_axes(self):
        plan = self.plan(
            "Nguyên giá nhà cửa vật kiến trúc MWG tăng do đầu tư xây dựng "
            "cơ bản hoàn thành trong quý 1/2026 là bao nhiêu?",
            "MWG",
        )

        required = {
            (
                constraint.dimension,
                constraint.value,
                constraint.required,
            )
            for constraint in plan.row_dimensions
        }
        self.assertIn(
            ("asset_class", "nha cua vat kien truc", True),
            required,
        )
        self.assertIn(
            (
                "movement",
                "dau tu xay dung co ban hoan thanh",
                True,
            ),
            required,
        )

    def test_explicit_dash_movement_does_not_require_measure_clarification(self):
        plan = self.plan(
            "Dấu gạch ở phương tiện vận tải thuộc dòng đầu tư xây dựng "
            "cơ bản hoàn thành của MWG có đồng nghĩa số 0 không?",
            "MWG",
        )

        self.assertEqual(plan.operation, FinancialOperation.MATRIX_LOOKUP)
        self.assertFalse(plan.clarification_required)
        self.assertIn(
            ("value_status", "dash_ambiguous", True),
            {
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            },
        )

    def test_written_vietnamese_date_is_exact_without_assuming_position(self):
        plan = self.plan(
            "Tổng tiền và tương đương tiền của MWG tại ngày 31 tháng 3 "
            "năm 2026 là bao nhiêu?",
            "MWG",
        )

        self.assertEqual(
            plan.table_families,
            ("cash_and_cash_equivalents",),
        )
        self.assertEqual(plan.periods, ("2026-03-31",))
        self.assertEqual(plan.position, "")

    def test_hang_hoa_khac_is_one_composite_inventory_row(self):
        plan = self.plan(
            "Hàng hóa khác trong tồn kho MWG cuối quý 1/2026 có giá trị "
            "bao nhiêu?",
            "MWG",
        )

        self.assertEqual(plan.operation, FinancialOperation.POINT_LOOKUP)
        self.assertEqual(
            {
                constraint.value
                for constraint in plan.row_dimensions
                if constraint.dimension == "inventory_item"
                and constraint.required
            },
            {"hang hoa khac"},
        )

    def test_customer_loan_total_does_not_mean_other_loans(self):
        plan = self.plan(
            "Tổng dư nợ cho vay khách hàng OCB cuối ngày 31/03/2026 "
            "là bao nhiêu?",
            "OCB",
        )

        self.assertNotIn(
            ("loan_item", "cho vay khac", True),
            {
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            },
        )

    def test_loan_industry_is_a_required_row_coordinate(self):
        plan = self.plan(
            "Dư nợ cho vay ngành xây dựng tại VPB ngày 31/03/2026 "
            "đạt bao nhiêu?",
            "VPB",
        )

        self.assertIn(
            ("loan_industry", "xay dung", True),
            {
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            },
        )
        self.assertEqual(plan.unit_preference, "monetary")

    def test_fixed_asset_total_column_is_not_a_required_row(self):
        plan = self.plan(
            "Nguyên giá tài sản cố định hữu hình thanh lý trong kỳ của BSI, "
            "tính ở cột tổng cộng, là bao nhiêu?",
            "BSI",
        )

        self.assertEqual(plan.operation, FinancialOperation.MATRIX_LOOKUP)
        self.assertNotIn(
            ("row_role", "total", True),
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
            ("row_role", "total", True),
            {
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.column_dimensions
            },
        )

    def test_project_inventory_extracts_a_required_project_name(self):
        plan = self.plan(
            "Giá trị tồn kho của dự án Khu đô thị Phúc Ninh tại ngày "
            "31/12/2025 của KBC là bao nhiêu?",
            "KBC",
        )

        self.assertEqual(plan.table_families, ("inventory",))
        self.assertIn(
            ("project", "khu do thi phuc ninh", True),
            {
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            },
        )

    def test_tax_payable_query_requires_tax_and_maturity_coordinates(self):
        plan = self.plan(
            "Khoản thuế và các khoản phải nộp Nhà nước ngắn hạn đầu năm "
            "của DBC là bao nhiêu?",
            "DBC",
        )

        self.assertEqual(plan.table_families, ("tax",))
        required = {
            (constraint.dimension, constraint.value)
            for constraint in plan.row_dimensions
            if constraint.required
        }
        self.assertIn(
            ("tax_item", "thue va cac khoan phai nop nha nuoc"),
            required,
        )
        self.assertIn(("maturity", "ngan han"), required)

    def test_processed_bad_debt_query_is_receivables_total(self):
        plan = self.plan(
            "Tổng nợ xấu đã xử lý của FTS tại số dư đầu năm là bao nhiêu?",
            "FTS",
        )

        self.assertEqual(plan.table_families, ("receivables",))
        self.assertIn(
            ("debt_item", "no xau da xu ly", True),
            {
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            },
        )

    def test_computer_software_phrase_targets_fixed_assets(self):
        plan = self.plan(
            "Nguyên giá phần mềm máy vi tính của LPB tại số dư đầu kỳ "
            "là bao nhiêu?",
            "LPB",
        )

        self.assertEqual(plan.table_families, ("fixed_assets",))
        self.assertIn(
            ("asset_class", "phan mem may vi tinh", True),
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
            ("balance_label", "so du dau ky", True),
            {
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            },
        )

    def test_other_intangible_asset_is_a_required_asset_class(self):
        plan = self.plan(
            "Hao mòn lũy kế đầu kỳ của tài sản cố định vô hình khác "
            "tại EVF là bao nhiêu?",
            "EVF",
        )

        self.assertIn(
            ("asset_class", "tai san co dinh vo hinh khac", True),
            {
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            },
        )

    def test_preferred_share_dash_is_an_equity_matrix_target(self):
        plan = self.plan(
            "Vốn cổ phần ưu đãi của BID tại ngày 31/03/2026 đang là "
            "dấu gạch; có thể kết luận bằng 0 không?",
            "BID",
        )

        self.assertEqual(plan.table_families, ("equity_and_eps",))
        self.assertEqual(plan.operation, FinancialOperation.MATRIX_LOOKUP)
        self.assertIn(
            ("equity_item", "von co phan uu dai", True),
            {
                (
                    constraint.dimension,
                    constraint.value,
                    constraint.required,
                )
                for constraint in plan.row_dimensions
            },
        )

    def test_borrowing_decrease_dash_is_a_total_matrix_target(self):
        plan = self.plan(
            "Khoản giảm vay và nợ thuê tài chính của BMP quý 1/2026 "
            "được ghi dấu gạch; dấu này có phải số 0 không?",
            "BMP",
        )

        self.assertEqual(plan.table_families, ("borrowings_and_debt",))
        self.assertEqual(plan.operation, FinancialOperation.MATRIX_LOOKUP)
        required = {
            (constraint.dimension, constraint.value)
            for constraint in plan.row_dimensions
            if constraint.required
        }
        self.assertIn(("movement", "giam"), required)
        self.assertIn(("row_role", "total"), required)


class Fresh50CandidateRegressionTests(SimpleTestCase):
    fixtures = Path(__file__).resolve().parent / "test_fixtures" / "typed_tables"

    def setUp(self):
        self.planner = FinancialQueryPlannerV2()
        self.builder = HierarchicalTableCandidateBuilder()
        self.executor = FinancialTableExecutor()

    def test_inventory_gross_amount_accepts_inventory_amount_measure(self):
        table = self._table("inventory_items.md", ticker="CTR")
        target = replace(
            table.cells[0],
            cell_id="ctr-goods-opening",
            row_path=("- Hàng hóa",),
            column_path=("01/01/2026",),
            raw_value="63.289.875.129",
            normalized_value="63289875129",
            scaled_value="63289875129",
            measure="inventory_amount",
            period="2026-01-01",
            position="opening",
        )
        table = replace(
            table,
            table_family="inventory",
            cells=(target,),
        )
        plan = self.planner.plan(
            "Giá gốc hàng hóa tồn kho của CTR tại đầu năm 2026 là bao nhiêu?",
            QueryPlanningContext(ticker="CTR"),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table,)),
        )

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(result.cells, (target,))

    def test_matrix_coordinates_can_span_row_and_column_axes(self):
        table = self._table("fixed_assets_matrix.md", ticker="LPB")
        target = replace(
            table.cells[0],
            cell_id="lpb-software-opening",
            row_path=("Nguyên giá", "Số dư đầu kỳ"),
            column_path=("Phần mềm máy vi tính Triệu VND",),
            raw_value="839.103",
            normalized_value="839103",
            scaled_value="839103000000",
            measure="cost",
            period="",
            position="opening",
        )
        table = replace(
            table,
            table_family="fixed_assets",
            cells=(target,),
        )
        plan = self.planner.plan(
            "Nguyên giá phần mềm máy vi tính của LPB tại số dư đầu kỳ "
            "là bao nhiêu?",
            QueryPlanningContext(ticker="LPB"),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table,)),
        )

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(result.cells, (target,))

    def test_full_intangible_asset_name_matches_tscd_abbreviation(self):
        table = self._table("fixed_assets_matrix.md", ticker="EVF")
        target = replace(
            table.cells[0],
            cell_id="evf-other-intangible-opening",
            row_path=("Giá trị hao mòn lũy kế", "Tại ngày đầu kỳ"),
            column_path=("TSCĐ vô hình khác",),
            raw_value="(5.045)",
            normalized_value="-5045",
            scaled_value="-5045000000",
            measure="accumulated_depreciation",
            period="",
            position="opening",
        )
        table = replace(
            table,
            table_family="fixed_assets",
            cells=(target,),
        )
        plan = self.planner.plan(
            "Hao mòn lũy kế đầu kỳ của tài sản cố định vô hình khác "
            "tại EVF là bao nhiêu?",
            QueryPlanningContext(ticker="EVF"),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table,)),
        )

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(result.cells, (target,))

    def test_bad_debt_wording_matches_doubtful_debt_table_title(self):
        table = self._table("inventory_items.md", ticker="FTS")
        target = replace(
            table.cells[0],
            cell_id="fts-processed-bad-debt-opening",
            row_path=("Cộng",),
            column_path=("Đầu năm",),
            raw_value="172.000.000",
            normalized_value="172000000",
            scaled_value="172000000",
            measure="value",
            period="2026-01-01",
            position="opening",
            status=TypedValueStatus.SUBTOTAL,
        )
        table = replace(
            table,
            table_family="receivables",
            table_title="A.7.12. Nợ khó đòi đã xử lý",
            cells=(target,),
        )
        plan = self.planner.plan(
            "Tổng nợ xấu đã xử lý của FTS tại số dư đầu năm là bao nhiêu?",
            QueryPlanningContext(ticker="FTS"),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table,)),
        )

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(result.cells, (target,))

    def test_dash_question_never_publishes_neighboring_numeric_cell(self):
        table = self._table("inventory_items.md", ticker="BSR")
        dash = replace(
            table.cells[0],
            cell_id="bsr-target-dash",
            row_path=("Lợi nhuận trong năm",),
            column_path=("Quỹ khác thuộc vốn chủ sở hữu",),
            raw_value="-",
            normalized_value="",
            scaled_value="",
            status=TypedValueStatus.DASH_AMBIGUOUS,
        )
        numeric_neighbor = replace(
            table.cells[1],
            cell_id="bsr-neighbor-numeric",
            row_path=("Các cổ đông khác",),
            column_path=("Đầu năm",),
            raw_value="3.942.558.880.000",
            normalized_value="3942558880000",
            scaled_value="3942558880000",
            status=TypedValueStatus.NUMERIC,
        )
        table = replace(
            table,
            table_family="equity_and_eps",
            cells=(numeric_neighbor, dash),
        )
        plan = self.planner.plan(
            "Lợi nhuận trong năm phân bổ vào quỹ khác thuộc vốn chủ sở hữu "
            "của BSR là dấu gạch; có được hiểu là 0 không?",
            QueryPlanningContext(ticker="BSR"),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table,)),
        )

        self.assertEqual(result.status, ExecutionStatus.REVIEW_REQUIRED)
        self.assertNotIn(numeric_neighbor, result.cells)

    def test_total_role_matches_published_vietnamese_total_not_child_row(self):
        table = self._table("inventory_items.md", ticker="CII")
        total = replace(
            table.cells[0],
            cell_id="cii-total",
            row_path=("Cộng",),
            raw_value="704.349.494.282",
            normalized_value="704349494282",
            scaled_value="704349494282",
            status=TypedValueStatus.SUBTOTAL,
        )
        child = replace(
            table.cells[1],
            cell_id="cii-cash-equivalents",
            row_path=("Các khoản tương đương tiền",),
            raw_value="235.246.753.106",
            normalized_value="235246753106",
            scaled_value="235246753106",
        )
        table = replace(table, cells=(total, child))
        plan = self.planner.plan(
            "Tổng hàng tồn kho cuối quý 1/2026 của CII là bao nhiêu?",
            QueryPlanningContext(ticker="CII"),
        )

        candidates = self.builder.build(plan, (table,))

        self.assertTrue(candidates.cell_candidates)
        self.assertEqual(
            candidates.cell_candidates[0].cell.row_path,
            ("Cộng",),
        )
        self.assertEqual(
            candidates.cell_candidates[0].cell.normalized_value,
            "704349494282",
        )
        result = self.executor.execute(plan, candidates)
        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(result.cells[0].row_path, ("Cộng",))

    def test_explicit_closing_coordinate_ignores_neighboring_opening_dash(self):
        table = self._table("inventory_items.md", ticker="FRT")
        closing = replace(
            table.cells[0],
            cell_id="frt-closing-total",
            row_path=("Cộng",),
            column_path=("31/03/2026",),
            position="closing",
            period="2026-03-31",
            raw_value="644.900.672.025",
            normalized_value="644900672025",
            scaled_value="644900672025",
            status=TypedValueStatus.SUBTOTAL,
        )
        opening_dash = replace(
            table.cells[1],
            cell_id="frt-opening-dash",
            row_path=("Cộng",),
            column_path=("01/01/2026",),
            position="opening",
            period="2026-01-01",
            raw_value="-",
            normalized_value="",
            scaled_value="",
            status=TypedValueStatus.DASH_AMBIGUOUS,
        )
        table = replace(table, cells=(opening_dash, closing))
        plan = self.planner.plan(
            "Tổng hàng tồn kho của FRT tại ngày 31/03/2026 là bao nhiêu?",
            QueryPlanningContext(ticker="FRT"),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table,)),
        )

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(result.cells, (closing,))

    def test_opening_cell_date_can_match_a_later_report_document(self):
        table = self._table("inventory_items.md", ticker="CTG")
        opening = replace(
            table.cells[0],
            cell_id="ctg-other-loans-opening",
            row_path=("Cho vay khác",),
            column_path=("31/12/2025",),
            period="2025-12-31",
            position="opening",
            raw_value="27.838",
            normalized_value="27838",
            scaled_value="27838000000",
        )
        table = replace(
            table,
            table_family="loans_and_credit_quality",
            report_period="2026-03-31",
            cells=(opening,),
        )
        plan = self.planner.plan(
            "Cho vay khác của CTG tại ngày 31/12/2025 là bao nhiêu?",
            QueryPlanningContext(ticker="CTG"),
        )
        plan = replace(
            plan,
            position="opening",
            column_dimensions=tuple(
                QueryConstraint(
                    constraint.dimension,
                    (
                        "opening"
                        if constraint.dimension == "position"
                        else constraint.value
                    ),
                    constraint.required,
                )
                for constraint in plan.column_dimensions
            ),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table,)),
        )

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(result.cells, (opening,))

    def test_table_summary_locks_one_table_identity(self):
        primary = self._table("inventory_items.md", ticker="FPT")
        secondary = replace(
            primary,
            table_id="fpt-inventory-secondary",
            cells=tuple(
                replace(cell, cell_id=f"secondary:{cell.cell_id}")
                for cell in primary.cells
            ),
        )
        plan = self.planner.plan(
            "Tóm tắt bảng hàng tồn kho quý 1/2026 của FPT và dẫn nguồn.",
            QueryPlanningContext(ticker="FPT"),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (primary, secondary)),
        )

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(
            {evidence.table_id for evidence in result.evidence},
            {primary.table_id},
        )

    def test_table_summary_prefers_richer_composition_over_movement_schedule(
        self,
    ):
        primary = self._table("inventory_items.md", ticker="VNM")
        total = replace(
            primary.cells[0],
            cell_id="vnm-total",
            row_path=("Tổng cộng",),
            raw_value="3.000",
            normalized_value="3000",
            scaled_value="3000",
        )
        primary = replace(primary, cells=primary.cells + (total,))
        movement_cells = (
            replace(
                primary.cells[0],
                cell_id="vnm-opening-provision",
                row_path=("Số dư đầu kỳ",),
            ),
            replace(
                primary.cells[1],
                cell_id="vnm-used-provision",
                row_path=("Sử dụng dự phòng trong kỳ",),
            ),
        )
        movement = replace(
            primary,
            table_id="vnm-inventory-provision-movement",
            cells=movement_cells,
        )
        plan = self.planner.plan(
            "Trình bày ngắn gọn toàn bộ bảng hàng tồn kho quý 1/2026 "
            "của VNM kèm nguồn.",
            QueryPlanningContext(ticker="VNM"),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (primary, movement)),
        )

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(
            {evidence.table_id for evidence in result.evidence},
            {primary.table_id},
        )

    def _table(self, fixture_name: str, *, ticker: str):
        source = FinancialNoteTable(
            table_id=f"{ticker.casefold()}-inventory",
            group_key=f"{ticker.casefold()}-inventory-group",
            page_start=10,
            page_end=10,
            table_ordinal_on_page=1,
            note_number="9",
            note_title="Hàng tồn kho",
            table_title="Hàng tồn kho",
            table_family="inventory",
            industry_profile="enterprise",
            unit="VND",
            unit_source="table",
            column_labels=(),
            row_labels=(),
            source_line_start=100,
            source_line_end=110,
            row_count=0,
            column_count=0,
            raw_markdown=(self.fixtures / fixture_name).read_text("utf-8"),
        )
        return CanonicalFinancialTableParserV2().parse(
            source,
            document_version_id=f"{ticker.casefold()}-q1-2026",
            ticker=ticker,
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
        )
