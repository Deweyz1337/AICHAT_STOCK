from __future__ import annotations

from dataclasses import replace

from django.test import SimpleTestCase

from ai_chat.domain.contracts import AnswerRequirements
from ai_chat.infrastructure.canonical_retrieval import canonical_table_plan
from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2
from ai_knowledge.application.coordinate_resolver import FinancialCoordinateResolver
from ai_knowledge.application.financial_coordinates import ResolutionStatus
from ai_knowledge.application.table_candidates import HierarchicalTableCandidateBuilder
from ai_knowledge.application.typed_query import FinancialOperation
from ai_knowledge.application.typed_tables import CellRole, TypedFinancialCell, TypedFinancialTable, TypedValueStatus
from ai_knowledge.application.source_temporal import explicit_quarter_period


HDC_TABLE_ID = "2b92ec48d4cb8a6173b5de413c9f84e5f8a9b2eeabaa6ac2ce70514dccc5ef55"
HDC_DOCUMENT = "sha256:0d4d730bb9720d76327778dbd8459eb4befb5613456e9d9a16562f7ec6d1b459"
HDC_LOCATOR = f"{HDC_DOCUMENT}:page:48:lines:21-24"


def _cell(
    cell_id: str,
    row: str,
    column: str,
    value: str,
    *,
    period: str = "2026-03-31",
) -> TypedFinancialCell:
    return TypedFinancialCell(
        cell_id=cell_id,
        row_index=1 if row == "Doanh thu thuần" else 2,
        column_index=1,
        row_path=(row,),
        column_path=(column,),
        role=CellRole.DATA,
        raw_value=value,
        normalized_value=value.replace(".", ""),
        scaled_value=value.replace(".", ""),
        status=TypedValueStatus.NUMERIC,
        measure="revenue",
        period=period,
        position="",
        unit="VND",
        currency="VND",
        source_line=22,
        confidence=1.0,
    )


def _hdc_revenue_table(
    *,
    consolidated: bool | None = True,
    row: str = "Doanh thu thuần",
    period: str = "2026-03-31",
) -> TypedFinancialTable:
    values = (
        ("q1-2025", "Quý 1 năm 2025", "98.970.808.366"),
        ("q1-2026", "Quý 1 năm 2026", "248.696.847.347"),
        # The source also publishes this derived column.  A period-constrained
        # candidate plan must leave it out and select the two source operands.
        ("difference", "Chênh lệch", "149.726.038.981"),
    )
    return TypedFinancialTable(
        schema_version="typed-financial-table/v2",
        parser_version="canonical-financial-table-parser/v2",
        table_id=HDC_TABLE_ID,
        document_version_id=HDC_DOCUMENT,
        source_locator=HDC_LOCATOR,
        ticker="HDC",
        report_period="2026-03-31",
        report_type="quarterly_financial_statement",
        consolidated=consolidated,
        note_number="",
        note_title="Giải trình tăng giảm doanh thu - lợi nhuận",
        table_title="Giải trình tăng giảm doanh thu - lợi nhuận",
        table_family="revenue",
        industry_profile="unknown",
        currency="VND",
        unit="VND",
        unit_source="explicit_near_table",
        header_depth=1,
        row_axis=(),
        column_axis=(),
        cells=tuple(_cell(cell_id, row, column, value, period=period) for cell_id, column, value in values),
        validation_issues=(),
        searchable=True,
    )


class HDCRevenueFamilyUpgradeTests(SimpleTestCase):
    def _plan(self, operation: str = "percentage_change", periods: tuple[str, ...] = ("2026-03-31", "2025-03-31")):
        return canonical_table_plan(
            FinancialQueryPlannerV2(),
            "HDC doanh thu thuần hợp nhất quý 1 năm 2026 tăng bao nhiêu so với quý 1 năm 2025",
            ticker="HDC",
            locale="vi",
            requirements=AnswerRequirements(
                metric_keys=("net_revenue",),
                operation=operation,
                period_kind="quarter",
                requested_scope="consolidated",
            ),
            periods=periods,
        )

    def test_gold_revenue_table_supplies_both_source_operands_and_skips_difference_column(self):
        table = _hdc_revenue_table()
        plan = self._plan()

        self.assertEqual(plan.operation, FinancialOperation.MULTI_TABLE_COMPOSITION)
        self.assertEqual(plan.table_families, ("income_statement", "revenue"))
        self.assertTrue(all(operand.table_families == ("income_statement", "revenue") for operand in plan.operands))
        result = HierarchicalTableCandidateBuilder().build(plan, (table,))

        self.assertEqual(len(result.table_candidates), 1)
        self.assertEqual(result.table_candidates[0].table.source_locator, HDC_LOCATOR)
        self.assertEqual(
            {candidate.cell.normalized_value for candidate in result.cell_candidates},
            {"98970808366", "248696847347"},
        )
        self.assertEqual(
            {candidate.cell.column_path[0] for candidate in result.cell_candidates},
            {"Quý 1 năm 2025", "Quý 1 năm 2026"},
        )
        self.assertNotIn("149726038981", {candidate.cell.normalized_value for candidate in result.cell_candidates})

    def test_family_compatibility_does_not_admit_gross_revenue_row(self):
        plan = self._plan()
        gross_table = _hdc_revenue_table(row="Doanh thu")

        result = HierarchicalTableCandidateBuilder().build(plan, (gross_table,))

        self.assertEqual(result.cell_candidates, ())

    def test_full_resolver_requires_correct_source_period_metadata(self):
        plan = self._plan()
        stale_table = _hdc_revenue_table()
        stale_resolution = FinancialCoordinateResolver().resolve(plan, (stale_table,))
        self.assertNotEqual(stale_resolution.status, ResolutionStatus.RESOLVED)

        # The source column labels provide an exact period for the comparative
        # cells.  This is a test fixture projection of the pending typed-table
        # metadata repair; production persistence is intentionally outside this
        # change.  The resolver then returns the two source operands and leaves
        # the source's already-computed difference column out of the result.
        corrected_table = replace(
            stale_table,
            cells=tuple(
                replace(
                    cell,
                    period=(
                        explicit_quarter_period(cell.column_path).isoformat()
                        if explicit_quarter_period(cell.column_path)
                        else cell.period
                    ),
                )
                for cell in stale_table.cells
            ),
        )
        resolution = FinancialCoordinateResolver().resolve(plan, (corrected_table,))

        self.assertEqual(resolution.status, ResolutionStatus.RESOLVED)
        self.assertEqual(
            [operand.operand_id for operand in resolution.resolved],
            ["net_revenue:1", "net_revenue:2"],
        )
        self.assertEqual(
            [operand.coordinate.cell.normalized_value for operand in resolution.resolved],
            ["248696847347", "98970808366"],
        )
        self.assertEqual(
            [operand.coordinate.cell.column_path[0] for operand in resolution.resolved],
            ["Quý 1 năm 2026", "Quý 1 năm 2025"],
        )
        self.assertNotIn(
            "149726038981",
            {operand.coordinate.cell.normalized_value for operand in resolution.resolved},
        )

    def test_wrong_period_is_rejected_for_point_lookup(self):
        plan = self._plan(operation="lookup", periods=("2026-03-31",))
        wrong_period = _hdc_revenue_table(period="2025-03-31")

        result = HierarchicalTableCandidateBuilder().build(plan, (wrong_period,))

        self.assertEqual(result.cell_candidates, ())

    def test_wrong_consolidation_scope_is_rejected(self):
        plan = self._plan()
        separate = _hdc_revenue_table(consolidated=False)

        result = HierarchicalTableCandidateBuilder().build(plan, (separate,))

        self.assertEqual(result.table_candidates, ())
        self.assertEqual(result.cell_candidates, ())
