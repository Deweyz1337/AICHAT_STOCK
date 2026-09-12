"""Regression coordinates copied from the REE/VNM browser-run source traces."""
import json
from dataclasses import replace
from pathlib import Path

from django.test import SimpleTestCase

from ai_knowledge.application.coordinate_resolver import FinancialCoordinateResolver
from ai_knowledge.application.financial_coordinates import ResolutionStatus
from ai_knowledge.application.table_execution import FinancialTableExecutor
from ai_knowledge.application.typed_query import FinancialQueryPlanV2, QueryConstraint
from ai_knowledge.application.typed_tables import TypedFinancialTable
from ai_knowledge.application.verified_claims import VerifiedClaimLedger


class CanonicalMetricCoordinateRegressionTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        fixture = Path(__file__).parent / "test_fixtures/typed_tables/canonical_cash_totals_live_20260912.json"
        cls.cases = json.loads(fixture.read_text(encoding="utf-8"))

    def resolve(self, case=0, *, table=None, plan=None):
        fixture = self.cases[case]
        plan = plan or FinancialQueryPlanV2.from_dict(fixture["plan"])
        table = table or TypedFinancialTable.from_dict(fixture["table"])
        return FinancialCoordinateResolver().resolve(plan, (table,))

    def test_live_cash_totals_keep_original_cell_and_requested_comparative_period(self):
        for index, value in enumerate(("1794879718871", "3045832588034")):
            with self.subTest(case=self.cases[index]["case"]):
                result = self.resolve(index)
                self.assertEqual(result.status, ResolutionStatus.RESOLVED)
                coordinate = result.resolved[0].coordinate
                self.assertEqual(coordinate.cell.scaled_value, value)
                self.assertEqual(coordinate.cell.period, "2025-12-31")
                self.assertEqual(coordinate.cell.row_path[-1].casefold(), "tổng cộng")
                self.assertIn(coordinate.cell, TypedFinancialTable.from_dict(self.cases[index]["table"]).cells)
                execution = FinancialTableExecutor().execute_resolved(
                    FinancialQueryPlanV2.from_dict(self.cases[index]["plan"]), result)
                claims = VerifiedClaimLedger.from_execution(execution).publishable
                self.assertEqual(len(claims), 1)
                self.assertIn("tiền và các khoản tương đương tiền", claims[0].subject.casefold())
                self.assertEqual(claims[0].source_cell_ids, (coordinate.cell.cell_id,))

    def test_cash_equivalent_component_cannot_replace_missing_total(self):
        table = TypedFinancialTable.from_dict(self.cases[0]["table"])
        table = replace(table, cells=tuple(cell for cell in table.cells if cell.row_index != 5))
        self.assertEqual(self.resolve(table=table).status, ResolutionStatus.INSUFFICIENT)

    def test_total_requires_exact_own_table_title_not_parent_note_or_substring(self):
        table = TypedFinancialTable.from_dict(self.cases[0]["table"])
        for title in ("Tiền gửi ngân hàng", "Chi tiết tiền và các khoản tương đương tiền bị hạn chế sử dụng"):
            with self.subTest(title=title):
                self.assertEqual(self.resolve(table=replace(table, table_title=title)).status,
                                 ResolutionStatus.INSUFFICIENT)

    def test_multiple_total_rows_do_not_infer_a_grand_total(self):
        table = TypedFinancialTable.from_dict(self.cases[0]["table"])
        extra = replace(table.cells[-2], cell_id="earlier-total", row_index=4)
        self.assertEqual(self.resolve(table=replace(table, cells=(*table.cells, extra))).status,
                         ResolutionStatus.INSUFFICIENT)

    def test_nonterminal_total_does_not_inherit_table_metric(self):
        table = TypedFinancialTable.from_dict(self.cases[0]["table"])
        later = replace(table.cells[0], cell_id="later-component", row_index=6)
        self.assertEqual(self.resolve(table=replace(table, cells=(*table.cells, later))).status,
                         ResolutionStatus.INSUFFICIENT)

    def test_total_of_nested_group_does_not_inherit_table_metric(self):
        table = TypedFinancialTable.from_dict(self.cases[0]["table"])
        cells = tuple(replace(cell, row_path=("Tiền gửi bị hạn chế", *cell.row_path))
                      if cell.row_index == 5 else cell for cell in table.cells)
        self.assertEqual(self.resolve(table=replace(table, cells=cells)).status,
                         ResolutionStatus.INSUFFICIENT)

    def test_conflicting_values_for_same_total_remain_ambiguous(self):
        table = TypedFinancialTable.from_dict(self.cases[0]["table"])
        conflicting = replace(table.cells[-2], cell_id="conflicting-total", normalized_value="999",
                              scaled_value="999")
        other_table = replace(table, table_id="conflicting-disclosure", cells=(conflicting,))
        plan = FinancialQueryPlanV2.from_dict(self.cases[0]["plan"])
        result = FinancialCoordinateResolver().resolve(plan, (table, other_table))
        self.assertEqual(result.status, ResolutionStatus.AMBIGUOUS)

    def test_requested_cash_equivalent_component_still_resolves_its_own_row(self):
        plan = FinancialQueryPlanV2.from_dict(self.cases[0]["plan"])
        operand = replace(plan.operands[0], operand_id="cash_equivalents_only",
                          row_dimensions=(QueryConstraint("canonical_metric", "Các khoản tương đương tiền"),))
        plan = replace(plan, operands=(operand,), row_dimensions=operand.row_dimensions)
        result = self.resolve(plan=plan)
        self.assertEqual(result.status, ResolutionStatus.RESOLVED)
        self.assertEqual(result.resolved[0].coordinate.cell.scaled_value, "164000000000")

    def test_exact_statement_metric_label_remains_eligible_with_number_and_footnote(self):
        table = TypedFinancialTable.from_dict(self.cases[0]["table"])
        cell = replace(table.cells[-2], row_path=("110. Tiền và các khoản tương đương tiền (*)",))
        table = replace(table, table_title="Bảng cân đối kế toán", cells=(cell,))
        result = self.resolve(table=table)
        self.assertEqual(result.status, ResolutionStatus.RESOLVED)
        self.assertEqual(result.resolved[0].coordinate.cell, cell)
