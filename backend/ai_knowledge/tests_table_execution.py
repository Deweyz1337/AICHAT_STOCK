from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from django.test import SimpleTestCase
from jsonschema import validate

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
from ai_knowledge.application.financial_coordinates import (
    CoordinateIdentity,
    CoordinateResolution,
    ResolvedCoordinate,
    ResolvedOperand,
    ResolutionStatus,
)
from ai_knowledge.application.typed_query import (
    FinancialOperation,
    QueryPlanningContext,
)
from ai_knowledge.application.typed_tables import TypedValueStatus


class FinancialLookupExecutorTests(SimpleTestCase):
    fixtures = Path(__file__).resolve().parent / "test_fixtures" / "typed_tables"

    def setUp(self):
        self.planner = FinancialQueryPlannerV2()
        self.builder = HierarchicalTableCandidateBuilder()
        self.executor = FinancialTableExecutor()

    def test_matrix_lookup_returns_one_traced_cell(self):
        table = self._table(
            "fixed_assets_matrix.md",
            table_id="anv-fixed-assets",
            ticker="ANV",
            family="fixed_assets",
        )
        plan = self.planner.plan(
            (
                "Giá trị còn lại cuối kỳ của phương tiện vận tải, "
                "truyền dẫn ANV quý 1/2026"
            ),
            QueryPlanningContext(),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table,)),
        )

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(len(result.cells), 1)
        self.assertEqual(result.trace.steps[-1].operator, "select_cells")
        self.assertTrue(result.trace.input_cell_ids)
        self.assertTrue(result.trace.output_value_ids)
        schema_path = (
            Path(__file__).resolve().parents[2]
            / "contracts"
            / "ai_knowledge"
            / "v2"
            / "financial_execution_trace.schema.json"
        )
        validate(
            instance=result.trace.as_dict(),
            schema=json.loads(schema_path.read_text("utf-8")),
        )

    def test_row_lookup_returns_requested_row_slice(self):
        table = self._table(
            "fixed_assets_matrix.md",
            table_id="anv-fixed-assets",
            ticker="ANV",
            family="fixed_assets",
        )
        base = self.planner.plan(
            "Phương tiện vận tải, truyền dẫn ANV quý 1/2026",
            QueryPlanningContext(),
        )
        plan = replace(
            base,
            operation=FinancialOperation.ROW_LOOKUP,
            measure="",
            position="",
            clarification_required=False,
            missing_dimensions=(),
            clarification_prompt="",
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table,)),
        )

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(
            {cell.row_path[-1] for cell in result.cells},
            {"Phương tiện vận tải, truyền dẫn"},
        )
        self.assertEqual(len(result.cells), 4)

    def test_row_lookup_returns_one_current_cell_per_requested_item(self):
        table = self._table(
            "inventory_items.md",
            table_id="pnj-inventory-items",
            ticker="PNJ",
            family="inventory",
        )
        plan = self.planner.plan(
            (
                "Thành phẩm và sản phẩm dở dang của PNJ "
                "quý 1/2026 là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="PNJ"),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table,)),
        )

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(
            {cell.row_path[-1] for cell in result.cells},
            {"Thành phẩm", "Sản phẩm dở dang"},
        )
        self.assertEqual(len(result.cells), 2)

    def test_row_lookup_fails_closed_when_one_requested_item_is_missing(self):
        table = self._table(
            "inventory_items.md",
            table_id="pnj-inventory-items",
            ticker="PNJ",
            family="inventory",
        )
        table = replace(
            table,
            cells=tuple(
                cell
                for cell in table.cells
                if cell.row_path[-1] != "Sản phẩm dở dang"
            ),
        )
        plan = self.planner.plan(
            (
                "Thành phẩm và sản phẩm dở dang của PNJ "
                "quý 1/2026 là bao nhiêu?"
            ),
            QueryPlanningContext(ticker="PNJ"),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table,)),
        )

        self.assertEqual(
            result.status,
            ExecutionStatus.CLARIFICATION_REQUIRED,
        )
        self.assertEqual(result.reason, "requested_row_dimension_missing")

    def test_material_tie_requires_clarification(self):
        table = self._table(
            "fixed_assets_matrix.md",
            table_id="anv-fixed-assets",
            ticker="ANV",
            family="fixed_assets",
        )
        changed_cells = tuple(
            replace(
                cell,
                cell_id=f"changed:{cell.cell_id}",
                raw_value="3.300",
                normalized_value="3300",
                scaled_value="3300000000",
            )
            if (
                cell.row_path[-1] == "Phương tiện vận tải, truyền dẫn"
                and cell.measure == "carrying_amount"
                and cell.position == "closing"
            )
            else replace(cell, cell_id=f"changed:{cell.cell_id}")
            for cell in table.cells
        )
        conflicting = replace(
            table,
            table_id="anv-fixed-assets-conflict",
            cells=changed_cells,
        )
        plan = self.planner.plan(
            (
                "Giá trị còn lại cuối kỳ của phương tiện vận tải, "
                "truyền dẫn ANV quý 1/2026"
            ),
            QueryPlanningContext(),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table, conflicting)),
        )

        self.assertEqual(
            result.status,
            ExecutionStatus.CLARIFICATION_REQUIRED,
        )
        self.assertEqual(result.reason, "materially_different_top_candidates")

    def test_duplicate_empty_coordinate_does_not_create_false_ambiguity(self):
        table = self._table(
            "inventory_items.md",
            table_id="pnj-inventory-items",
            ticker="PNJ",
            family="inventory",
        )
        target = next(
            cell
            for cell in table.cells
            if cell.row_path[-1] == "Thành phẩm"
            and cell.position == "closing"
        )
        duplicate = replace(
            target,
            cell_id=f"duplicate:{target.cell_id}",
            column_path=(),
        )
        table = replace(table, cells=table.cells + (duplicate,))
        plan = self.planner.plan(
            "Thành phẩm của PNJ quý 1/2026 là bao nhiêu?",
            QueryPlanningContext(ticker="PNJ"),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table,)),
        )

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(len(result.cells), 1)
        self.assertTrue(result.cells[0].column_path)

    def test_ambiguous_dash_requires_review(self):
        table = self._table(
            "inventory_dash.md",
            table_id="pnj-inventory",
            ticker="PNJ",
            family="inventory",
        )
        base = self.planner.plan(
            "Công cụ dụng cụ cuối kỳ của PNJ quý 1/2026",
            QueryPlanningContext(),
        )
        plan = replace(base, position="closing")

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table,)),
        )

        self.assertEqual(result.status, ExecutionStatus.REVIEW_REQUIRED)
        self.assertEqual(result.cells[0].status, TypedValueStatus.DASH_AMBIGUOUS)

    def test_empty_candidates_return_insufficient_evidence(self):
        plan = self.planner.plan(
            "Giá trị còn lại cuối kỳ của máy móc thiết bị ANV quý 1/2026",
            QueryPlanningContext(),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, ()),
        )

        self.assertEqual(
            result.status,
            ExecutionStatus.INSUFFICIENT_EVIDENCE,
        )

    def _table(
        self,
        fixture_name: str,
        *,
        table_id: str,
        ticker: str,
        family: str,
    ):
        raw = (self.fixtures / fixture_name).read_text("utf-8")
        source = FinancialNoteTable(
            table_id=table_id,
            group_key=f"{table_id}-group",
            page_start=10,
            page_end=10,
            table_ordinal_on_page=1,
            note_number="12",
            note_title="Thuyết minh",
            table_title=fixture_name.removesuffix(".md").replace("_", " "),
            table_family=family,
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
            document_version_id=f"{ticker.casefold()}-q1-2026",
            ticker=ticker,
            report_period="2026-03-31",
            report_type="quarterly_financial_statement",
            consolidated=True,
        )


class FinancialReasoningExecutorTests(FinancialLookupExecutorTests):
    def test_comparison_returns_inputs_and_deterministic_difference(self):
        table = self._table(
            "fixed_assets_matrix.md",
            table_id="anv-fixed-assets",
            ticker="ANV",
            family="fixed_assets",
        )
        plan = self.planner.plan(
            (
                "So sánh giá trị còn lại đầu kỳ và cuối kỳ của "
                "phương tiện vận tải, truyền dẫn ANV quý 1/2026"
            ),
            QueryPlanningContext(),
        )

        candidates = self.builder.build(plan, (table,))
        self.assertEqual(
            [
                (
                    candidate.cell.row_path[-1],
                    candidate.cell.measure,
                    candidate.cell.position,
                )
                for candidate in candidates.cell_candidates[:2]
            ],
            [
                (
                    "Phương tiện vận tải, truyền dẫn",
                    "carrying_amount",
                    "closing",
                ),
                (
                    "Phương tiện vận tải, truyền dẫn",
                    "carrying_amount",
                    "opening",
                ),
            ],
        )
        result = self.executor.execute(plan, candidates)

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(len(result.cells), 2)
        self.assertEqual(len(result.values), 3)
        self.assertEqual(result.values[-1].normalized_value, "200000000")
        self.assertTrue(result.values[-1].derived)
        self.assertEqual(result.trace.steps[-1].operator, "difference")

    def test_aggregation_sums_multiple_values_of_same_dimension(self):
        table = self._table(
            "inventory_items.md",
            table_id="pnj-inventory-items",
            ticker="PNJ",
            family="inventory",
        )
        plan = self.planner.plan(
            (
                "Tổng thành phẩm và sản phẩm dở dang cuối kỳ "
                "của PNJ quý 1/2026"
            ),
            QueryPlanningContext(),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table,)),
        )

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(len(result.cells), 2)
        self.assertEqual(result.values[-1].normalized_value, "3000000000")
        self.assertEqual(result.trace.steps[-1].operator, "sum")

    def test_table_summary_returns_verified_cells_without_generation(self):
        table = self._table(
            "inventory_items.md",
            table_id="pnj-inventory-items",
            ticker="PNJ",
            family="inventory",
        )
        base = self.planner.plan(
            "Hàng tồn kho của PNJ được trình bày thế nào?",
            QueryPlanningContext(),
        )
        plan = replace(
            base,
            operation=FinancialOperation.TABLE_SUMMARY,
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table,)),
        )

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(len(result.cells), 2)
        self.assertTrue(all(not value.derived for value in result.values))

    def test_targeted_table_summary_excludes_unmatched_rows_and_columns(self):
        table = self._table(
            "fixed_assets_matrix.md",
            table_id="anv-fixed-assets",
            ticker="ANV",
            family="fixed_assets",
        )
        plan = self.planner.plan(
            (
                "Phương tiện vận tải, truyền dẫn của ANV "
                "được ghi nhận thế nào "
                "trong thuyết minh tài sản cố định quý 1/2026?"
            ),
            QueryPlanningContext(ticker="ANV"),
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, (table,)),
        )

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertTrue(result.cells)
        self.assertTrue(
            all(
                "Phương tiện vận tải, truyền dẫn"
                in " ".join((*cell.row_path, *cell.column_path))
                for cell in result.cells
            )
        )

    def test_multi_table_composition_fails_closed_above_table_budget(self):
        table = self._table(
            "inventory_items.md",
            table_id="pnj-inventory-items",
            ticker="PNJ",
            family="inventory",
        )
        tables = tuple(
            replace(
                table,
                table_id=f"pnj-inventory-items-{index}",
                cells=tuple(
                    replace(cell, cell_id=f"{cell.cell_id}-{index}")
                    for cell in table.cells
                ),
            )
            for index in range(6)
        )
        base = self.planner.plan(
            "Hàng tồn kho của PNJ gồm những gì?",
            QueryPlanningContext(),
        )
        plan = replace(
            base,
            operation=FinancialOperation.MULTI_TABLE_COMPOSITION,
        )

        result = self.executor.execute(
            plan,
            self.builder.build(plan, tables),
        )

        self.assertEqual(result.status, ExecutionStatus.REVIEW_REQUIRED)
        self.assertEqual(result.reason, "composition_table_budget_exceeded")

    def test_resolved_comparison_preserves_both_named_operands(self):
        table = self._table(
            "inventory_items.md",
            table_id="inventory",
            ticker="PNJ",
            family="inventory",
        )
        closing_cell = next(
            cell
            for cell in table.cells
            if cell.status == TypedValueStatus.NUMERIC
        )
        closing_cell = replace(
            closing_cell,
            cell_id="closing-cell",
            period="2026-03-31",
            position="closing",
            normalized_value="120",
            scaled_value="120",
        )
        opening_cell = replace(
            closing_cell,
            cell_id="opening-cell",
            period="2026-01-01",
            position="opening",
            normalized_value="100",
            scaled_value="100",
        )
        plan = self.planner.plan(
            "So sánh hàng tồn kho đầu kỳ và cuối kỳ PNJ quý 1/2026",
            QueryPlanningContext(ticker="PNJ"),
        )
        resolution = CoordinateResolution(
            status=ResolutionStatus.RESOLVED,
            resolved=(
                self._resolved("opening", table, opening_cell),
                self._resolved("closing", table, closing_cell),
            ),
        )

        result = self.executor.execute_resolved(plan, resolution)

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(
            result.trace.input_cell_ids,
            (opening_cell.cell_id, closing_cell.cell_id),
        )
        self.assertEqual(
            result.values[-1].source_cell_ids,
            (opening_cell.cell_id, closing_cell.cell_id),
        )

    def test_missing_operand_never_falls_back_to_scalar(self):
        plan = self.planner.plan(
            "Cộng hàng hóa và sản phẩm dở dang PNJ quý 1/2026",
            QueryPlanningContext(ticker="PNJ"),
        )
        resolution = CoordinateResolution(
            status=ResolutionStatus.INSUFFICIENT,
            missing_dimensions=("operand-2",),
            reason="operand_has_no_eligible_coordinate",
        )

        result = self.executor.execute_resolved(plan, resolution)

        self.assertEqual(
            result.status,
            ExecutionStatus.INSUFFICIENT_EVIDENCE,
        )
        self.assertEqual(result.cells, ())
        self.assertIn("operand", result.reason)

    def test_resolved_percentage_change_is_decimal_safe_and_evidence_bound(self):
        table = self._table(
            "inventory_items.md",
            table_id="inventory-growth",
            ticker="PNJ",
            family="inventory",
        )
        cell = next(
            item for item in table.cells
            if item.status == TypedValueStatus.NUMERIC
        )
        prior = replace(
            cell,
            cell_id="growth-prior",
            period="2024-12-31",
            normalized_value="100",
            scaled_value="100",
        )
        current = replace(
            cell,
            cell_id="growth-current",
            period="2025-12-31",
            normalized_value="125",
            scaled_value="125",
        )
        plan = replace(
            self.planner.plan(
                "Hàng tồn kho PNJ năm 2025",
                QueryPlanningContext(ticker="PNJ"),
            ),
            operation=FinancialOperation.AGGREGATION,
            aggregation="growth_rate",
        )
        resolution = CoordinateResolution(
            status=ResolutionStatus.RESOLVED,
            resolved=(
                self._resolved("prior", table, prior),
                self._resolved("current", table, current),
            ),
        )

        result = self.executor.execute_resolved(plan, resolution)

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(result.values[-1].normalized_value, "25.00")
        self.assertEqual(result.values[-1].unit, "percentage")
        self.assertEqual(
            result.values[-1].source_cell_ids,
            ("growth-prior", "growth-current"),
        )
        self.assertEqual(result.trace.steps[-1].operator, "growth_rate")

    def test_resolved_ratio_allows_distinct_metric_units(self):
        table = self._table(
            "inventory_items.md",
            table_id="ratio-table",
            ticker="PNJ",
            family="inventory",
        )
        cell = next(
            item for item in table.cells
            if item.status == TypedValueStatus.NUMERIC
        )
        numerator = replace(
            cell,
            cell_id="ratio-numerator",
            measure="operating_cash_flow",
            normalized_value="300",
            scaled_value="300",
        )
        denominator = replace(
            cell,
            cell_id="ratio-denominator",
            measure="net_income_after_tax",
            normalized_value="200",
            scaled_value="200",
        )
        plan = replace(
            self.planner.plan(
                "CFO trên LNST của PNJ",
                QueryPlanningContext(ticker="PNJ"),
            ),
            operation=FinancialOperation.AGGREGATION,
            aggregation="ratio",
        )
        resolution = CoordinateResolution(
            status=ResolutionStatus.RESOLVED,
            resolved=(
                self._resolved("numerator", table, numerator),
                self._resolved("denominator", table, denominator),
            ),
        )

        result = self.executor.execute_resolved(plan, resolution)

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(result.values[-1].normalized_value, "1.5")
        self.assertEqual(result.values[-1].unit, "ratio")

    def test_reconciliation_returns_residual_not_a_boolean_guess(self):
        table = self._table(
            "inventory_items.md",
            table_id="reconciliation-table",
            ticker="PNJ",
            family="inventory",
        )
        cell = next(
            item for item in table.cells
            if item.status == TypedValueStatus.NUMERIC
        )
        values = ("100", "60", "40")
        operands = tuple(
            self._resolved(
                f"operand-{index}",
                table,
                replace(
                    cell,
                    cell_id=f"reconciliation-{index}",
                    normalized_value=value,
                    scaled_value=value,
                ),
            )
            for index, value in enumerate(values, start=1)
        )
        plan = replace(
            self.planner.plan(
                "Đối chiếu tổng hàng tồn kho PNJ",
                QueryPlanningContext(ticker="PNJ"),
            ),
            operation=FinancialOperation.AGGREGATION,
            aggregation="reconciliation",
        )

        result = self.executor.execute_resolved(
            plan,
            CoordinateResolution(
                status=ResolutionStatus.RESOLVED,
                resolved=operands,
            ),
        )

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(result.values[-1].normalized_value, "0")
        self.assertEqual(result.trace.steps[-1].operator, "reconciliation")

    def test_resolved_table_summary_publishes_bounded_same_table_cells(self):
        table = self._table(
            "inventory_items.md",
            table_id="inventory",
            ticker="PNJ",
            family="inventory",
        )
        numeric = tuple(
            cell
            for cell in table.cells
            if cell.status == TypedValueStatus.NUMERIC
        )[:2]
        base = self.planner.plan(
            "Tóm tắt hai dòng hàng tồn kho PNJ quý 1/2026",
            QueryPlanningContext(ticker="PNJ"),
        )
        plan = replace(
            base,
            operation=FinancialOperation.TABLE_SUMMARY,
        )
        resolution = CoordinateResolution(
            status=ResolutionStatus.RESOLVED,
            resolved=tuple(
                self._resolved(f"summary-{index}", table, cell)
                for index, cell in enumerate(numeric, start=1)
            ),
        )

        result = self.executor.execute_resolved(plan, resolution)

        self.assertEqual(result.status, ExecutionStatus.READY)
        self.assertEqual(len(result.values), 2)
        self.assertEqual(result.trace.input_table_ids, ("inventory",))

    @staticmethod
    def _resolved(operand_id, table, cell):
        return ResolvedOperand(
            operand_id=operand_id,
            coordinate=ResolvedCoordinate(
                identity=CoordinateIdentity.from_table_cell(table, cell),
                table=table,
                cell=cell,
            ),
        )
