from __future__ import annotations

from pathlib import Path

from django.test import SimpleTestCase

from ai_knowledge.application.canonical_table_parser import (
    CanonicalFinancialTableParserV2,
)
from ai_knowledge.application.note_tables import FinancialNoteTable
from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2
from ai_knowledge.application.table_candidates import (
    HierarchicalTableCandidateBuilder,
    _path_match_score,
    path_matches_constraint,
)
from ai_knowledge.application.typed_query import (
    QueryConstraint,
    QueryPlanningContext,
)
from ai_knowledge.application.typed_tables import (
    CellRole,
    TypedFinancialCell,
    TypedValueStatus,
)


class HierarchicalTableCandidateBuilderTests(SimpleTestCase):
    fixtures = Path(__file__).resolve().parent / "test_fixtures" / "typed_tables"

    def setUp(self):
        self.builder = HierarchicalTableCandidateBuilder()
        self.planner = FinancialQueryPlannerV2()

    def test_intersects_row_and_column_constraints_for_matrix_lookup(self):
        table = self._fixed_assets_table()
        plan = self.planner.plan(
            (
                "Giá trị còn lại cuối kỳ của phương tiện vận tải, "
                "truyền dẫn ANV quý 1/2026"
            ),
            QueryPlanningContext(),
        )

        result = self.builder.build(plan, (table,))
        candidate = result.cell_candidates[0]

        self.assertEqual(
            candidate.row_match.path[-1],
            "Phương tiện vận tải, truyền dẫn",
        )
        self.assertEqual(candidate.column_match.measure, "carrying_amount")
        self.assertEqual(candidate.column_match.position, "closing")
        self.assertEqual(candidate.cell.status, TypedValueStatus.NUMERIC)
        self.assertGreater(candidate.row_match.score, 0)
        self.assertGreater(candidate.column_match.score, 0)

    def test_hard_metadata_constraints_remove_wrong_report_type_and_ticker(self):
        table = self._fixed_assets_table()
        wrong_report_type = self._replace(
            table,
            table_id="wrong-report-type",
            report_type="annual_audited_financial_statement",
        )
        wrong_ticker = self._replace(
            table,
            table_id="wrong-ticker",
            ticker="BAF",
        )
        plan = self.planner.plan(
            "Giá trị còn lại cuối kỳ của máy móc thiết bị ANV quý 1/2026",
            QueryPlanningContext(
                report_type="quarterly_financial_statement",
            ),
        )

        result = self.builder.build(
            plan,
            (wrong_report_type, wrong_ticker, table),
        )

        self.assertEqual(
            {candidate.table.table_id for candidate in result.table_candidates},
            {table.table_id},
        )

    def test_explicit_table_title_is_a_hard_retrieval_constraint(self):
        matching = self._replace(
            self._fixed_assets_table(),
            table_id="matching-title",
            note_title="11. Tangible fixed assets",
            table_title="11. Tangible fixed assets",
        )
        same_family_wrong_title = self._replace(
            matching,
            table_id="wrong-title",
            note_title="22. Borrowings",
            table_title="22. Borrowings",
        )
        plan = self.planner.plan(
            (
                "Trong 11. Tangible fixed assets của ANV, "
                "Cost > Additions tại Total VND là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="ANV"),
        )

        result = self.builder.build(
            plan,
            (same_family_wrong_title, matching),
        )

        self.assertEqual(
            {candidate.table.table_id for candidate in result.table_candidates},
            {"matching-title"},
        )

    def test_reference_only_cells_never_enter_candidate_set(self):
        table = self._fixed_assets_table()
        reference = TypedFinancialCell(
            **(
                table.cells[0].__dict__
                | {
                    "cell_id": "reference-cell",
                    "role": CellRole.REFERENCE,
                    "status": TypedValueStatus.REFERENCE_ONLY,
                    "raw_value": "12",
                    "normalized_value": "",
                    "scaled_value": "",
                }
            )
        )
        table = self._replace(table, cells=table.cells + (reference,))
        plan = self.planner.plan(
            "Giá trị còn lại cuối kỳ của máy móc thiết bị ANV quý 1/2026",
            QueryPlanningContext(),
        )

        result = self.builder.build(plan, (table,))

        self.assertNotIn(
            "reference-cell",
            {candidate.cell.cell_id for candidate in result.cell_candidates},
        )

    def test_numeric_reference_path_does_not_match_query_year(self):
        score, required, dimensions = _path_match_score(
            ("20",),
            (
                QueryConstraint(
                    "query_row",
                    "khoan muc cua cong ty quy 1 2026",
                    False,
                ),
            ),
        )

        self.assertEqual(score, 0)
        self.assertTrue(required)
        self.assertEqual(dimensions, ())

    def test_explicit_report_period_prefers_closing_cell_without_hard_filter(self):
        table = self._fixed_assets_table()
        plan = self.planner.plan(
            (
                "Giá trị còn lại của phương tiện vận tải, "
                "truyền dẫn ANV quý 1/2026"
            ),
            QueryPlanningContext(),
        )

        result = self.builder.build(plan, (table,))

        self.assertEqual(result.cell_candidates[0].cell.position, "closing")

    def test_inventory_work_in_progress_synonyms_match_same_constraint(self):
        constraint = QueryConstraint(
            "inventory_item",
            "san pham do dang",
            False,
        )

        self.assertTrue(
            path_matches_constraint(
                ("Chi phí sản xuất dở dang",),
                constraint,
            )
        )
        self.assertTrue(
            path_matches_constraint(
                ("Chi phí sản xuất kinh doanh dở dang",),
                constraint,
            )
        )

    def test_fixed_asset_transfer_phrase_matches_canonical_movement_row(self):
        self.assertTrue(
            path_matches_constraint(
                (
                    "Nguyên giá",
                    "Chuyển từ/(sang) chi phí xây dựng cơ bản dở dang",
                ),
                QueryConstraint(
                    "movement",
                    "chuyen tu xay dung co ban do dang",
                    True,
                ),
            )
        )

    def test_monetary_unit_preference_excludes_percentage_neighbor(self):
        source = FinancialNoteTable(
            table_id="vpb-loans-by-industry",
            group_key="vpb-loans-by-industry-group",
            page_start=82,
            page_end=82,
            table_ordinal_on_page=1,
            note_number="10.4",
            note_title="Phân tích dư nợ cho vay theo ngành",
            table_title="10.4 Phân tích dư nợ cho vay theo ngành",
            table_family="loans_and_credit_quality",
            industry_profile="bank",
            unit="Triệu đồng",
            unit_source="explicit_near_table",
            column_labels=(),
            row_labels=("Xây dựng",),
            source_line_start=100,
            source_line_end=104,
            row_count=1,
            column_count=3,
            raw_markdown=(
                "| Chỉ tiêu | 31/03/2026<br>Triệu đồng | "
                "31/03/2026<br>% |\n"
                "|---|---:|---:|\n"
                "| Xây dựng | 60.019.424 | 5,77 |\n"
            ),
        )
        table = CanonicalFinancialTableParserV2().parse(
            source,
            document_version_id="vpb-q1-2026",
            ticker="VPB",
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
        )
        plan = self.planner.plan(
            "Dư nợ cho vay ngành xây dựng tại VPB ngày 31/03/2026 "
            "đạt bao nhiêu?",
            QueryPlanningContext(ticker="VPB"),
        )

        result = self.builder.build(plan, (table,))

        self.assertEqual(len(result.cell_candidates), 1)
        self.assertEqual(result.cell_candidates[0].cell.unit, "Triệu VND")

    def _fixed_assets_table(self):
        raw = (self.fixtures / "fixed_assets_matrix.md").read_text("utf-8")
        source = FinancialNoteTable(
            table_id="anv-fixed-assets",
            group_key="anv-fixed-assets-group",
            page_start=10,
            page_end=10,
            table_ordinal_on_page=1,
            note_number="12",
            note_title="Tài sản cố định hữu hình",
            table_title="Tình hình tăng giảm tài sản cố định hữu hình",
            table_family="fixed_assets",
            industry_profile="enterprise",
            unit="Triệu VND",
            unit_source="table",
            column_labels=(),
            row_labels=(),
            source_line_start=100,
            source_line_end=110,
            row_count=0,
            column_count=0,
            raw_markdown=raw,
        )
        return CanonicalFinancialTableParserV2().parse(
            source,
            document_version_id="anv-q1-2026",
            ticker="ANV",
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
        )

    @staticmethod
    def _replace(table, **changes):
        return type(table)(**(table.__dict__ | changes))
