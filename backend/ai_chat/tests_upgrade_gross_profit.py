"""Regression coverage for the DGW audited income-statement row alias."""

from django.test import SimpleTestCase

from ai_chat.domain.contracts import AnswerRequirements
from ai_chat.infrastructure.canonical_retrieval import canonical_table_plan
from ai_chat.infrastructure.local_structured import _metric_for_row
from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2
from ai_knowledge.application.table_candidates import (
    HierarchicalTableCandidateBuilder,
    _canonical_metric_match,
)
from ai_knowledge.application.typed_query import QueryConstraint
from ai_knowledge.application.typed_tables import (
    CellRole,
    TypedFinancialCell,
    TypedFinancialTable,
    TypedValueStatus,
)
from clawdata.financial_facts import METRICS, resolve_metric_keys


DGW_GROSS_ROW_LABEL = "Lợi nhuận gộp về bán hàng và cung cấp dịch vụ"
DGW_GROSS_ROW = f"5. {DGW_GROSS_ROW_LABEL}"


def _dgw_audited_income_table() -> TypedFinancialTable:
    return TypedFinancialTable(
        schema_version="typed-financial-table/v2",
        parser_version="canonical-financial-table-parser/v2",
        table_id="8f719793be092bcd2d67164153c83a1250c5dba3b863f3b39a1eb5635f532116",
        document_version_id=(
            "sha256:42b0c44748816bac2686be9600afa49713b94d184a0c3580f2780e2835a552c1"
        ),
        source_locator=(
            "sha256:42b0c44748816bac2686be9600afa49713b94d184a0c3580f2780e2835a552c1:"
            "page:10:lines:11-31"
        ),
        ticker="DGW",
        report_period="2025-12-31",
        report_type="annual_audited_financial_statement",
        consolidated=True,
        note_number="",
        note_title="BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT",
        table_title="BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT",
        table_family="income_statement",
        industry_profile="unknown",
        currency="VND",
        unit="VND",
        unit_source="explicit_near_table",
        header_depth=1,
        row_axis=(),
        column_axis=(),
        cells=(
            TypedFinancialCell(
                cell_id="dgw-gross-2025",
                row_index=6,
                column_index=3,
                row_path=("20", DGW_GROSS_ROW),
                column_path=("Năm nay",),
                role=CellRole.DATA,
                raw_value="2.310.995.057.427",
                normalized_value="2310995057427",
                scaled_value="2310995057427",
                status=TypedValueStatus.NUMERIC,
                measure="value",
                period="2025-12-31",
                position="",
                unit="VND",
                currency="VND",
                source_line=17,
                confidence=1.0,
            ),
        ),
        validation_issues=(),
        searchable=True,
    )


class GrossProfitAliasTests(SimpleTestCase):
    query = "Lợi nhuận gộp DGW năm 2025 theo BCTC hợp nhất là bao nhiêu?"

    def test_official_long_row_alias_resolves_without_metric_expansion(self):
        self.assertEqual(
            resolve_metric_keys(
                None,
                user_message="DGW có lợi nhuận gộp về bán hàng và cung cấp dịch vụ năm 2025",
            )[0],
            ["gross_profit"],
        )
        metric = next(item for item in METRICS if item.key == "gross_profit")
        self.assertIn(DGW_GROSS_ROW_LABEL.casefold(), metric.aliases)

    def test_r1_mapper_accepts_leading_statement_code_and_keeps_nearby_rows_distinct(self):
        mapped = _metric_for_row(
            f"20 / {DGW_GROSS_ROW}",
            "income_statement",
        )
        self.assertIsNotNone(mapped)
        self.assertEqual(mapped.key, "gross_profit")
        self.assertEqual(
            _metric_for_row(
                "10 / 3. Doanh thu thuần về bán hàng và cung cấp dịch vụ",
                "income_statement",
            ).key,
            "net_revenue",
        )

    def test_r2_canonical_candidate_matches_gold_cell_exactly(self):
        table = _dgw_audited_income_table()
        metric = next(item for item in METRICS if item.key == "gross_profit")
        constraints = tuple(
            QueryConstraint("canonical_metric", alias, True)
            for alias in (metric.label, *metric.aliases)
        )
        cell = table.cells[0]
        self.assertEqual(_canonical_metric_match(table, cell, constraints)[1], True)

        plan = canonical_table_plan(
            FinancialQueryPlannerV2(),
            self.query,
            ticker="DGW",
            locale="vi",
            requirements=AnswerRequirements(
                metric_keys=("gross_profit",),
                operation="lookup",
                period_kind="annual",
                requested_scope="consolidated",
            ),
            periods=("2025-12-31",),
        )
        result = HierarchicalTableCandidateBuilder().build(plan, (table,))
        self.assertEqual(len(result.cell_candidates), 1)
        candidate = result.cell_candidates[0]
        self.assertEqual(candidate.cell.cell_id, "dgw-gross-2025")
        self.assertEqual(candidate.cell.scaled_value, "2310995057427")
        self.assertEqual(candidate.cell.row_path, ("20", DGW_GROSS_ROW))

    def test_short_alias_does_not_make_unrelated_source_row_match(self):
        table = _dgw_audited_income_table()
        unrelated = table.cells[0]
        unrelated = TypedFinancialCell(
            **{
                **unrelated.__dict__,
                "row_path": ("21", "6. Doanh thu hoạt động tài chính"),
            }
        )
        metric = next(item for item in METRICS if item.key == "gross_profit")
        constraints = tuple(
            QueryConstraint("canonical_metric", alias, True)
            for alias in (metric.label, *metric.aliases)
        )
        self.assertEqual(_canonical_metric_match(table, unrelated, constraints)[1], False)
