import json
from dataclasses import replace
from pathlib import Path

from django.test import SimpleTestCase

from ai_knowledge.application.canonical_table_parser import CanonicalFinancialTableParserV2, infer_period
from ai_knowledge.application.note_tables import FinancialNoteTable
from ai_knowledge.application.table_candidates import _canonical_metric_match
from ai_knowledge.application.source_temporal import (
    column_matches_period_kind,
    official_publication_date,
)
from ai_knowledge.application.typed_query import QueryConstraint
from ai_knowledge.application.coordinate_resolver import FinancialCoordinateResolver
from ai_knowledge.application.financial_coordinates import CoordinateIdentity, ResolvedCoordinate
from ai_knowledge.application.typed_query import FinancialOperandSpec
from ai_knowledge.application.typed_tables import TypedFinancialTable
from clawdata.financial_facts import METRICS


class RelativeYearSourceTests(SimpleTestCase):
    @staticmethod
    def _parse_small_table(markdown, *, table_id, report_period, table_family):
        lines = markdown.splitlines()
        table = FinancialNoteTable(
            table_id=table_id,
            group_key=table_id,
            page_start=1,
            page_end=1,
            table_ordinal_on_page=0,
            note_number="8",
            note_title="Thông tin báo cáo",
            table_title="Bảng kiểm tra kỳ báo cáo",
            table_family=table_family,
            industry_profile="generic",
            unit="Triệu VND",
            unit_source="table",
            column_labels=(),
            row_labels=(),
            source_line_start=1,
            source_line_end=len(lines),
            row_count=max(0, len(lines) - 2),
            column_count=len(lines[0].strip("|").split("|")),
            raw_markdown=markdown,
        )
        return CanonicalFinancialTableParserV2().parse(
            table,
            document_version_id=f"source:{table_id}",
            ticker="TST",
            report_period=report_period,
            report_type="quarterly_financial_statement",
            consolidated=True,
            document_unit="VND",
        )

    def test_q2_and_six_month_ytd_columns_keep_distinct_paths_and_prior_periods(self):
        table = self._parse_small_table(
            """| Mã số | Chỉ tiêu | Quý II Năm nay | Quý II Năm trước | Lũy kế từ đầu năm đến cuối kỳ này Năm nay | Lũy kế từ đầu năm đến cuối kỳ này Năm trước |
|---|---|---:|---:|---:|---:|
| 01 | Doanh thu thuần | 100 | 80 | 250 | 190 |""",
            table_id="mixed-q2-ytd",
            report_period="2026-06-30",
            table_family="revenue",
        )
        revenue = next(cell for cell in table.cells if cell.row_path[-1] == "Doanh thu thuần")
        self.assertEqual(
            [
                (cell.column_path[-1], cell.period, cell.scaled_value)
                for cell in sorted(
                    (item for item in table.cells if item.row_path[-1] == "Doanh thu thuần"),
                    key=lambda item: item.column_index,
                )
            ],
            [
                ("Quý II Năm nay", "2026-06-30", "100000000"),
                ("Quý II Năm trước", "2025-06-30", "80000000"),
                (
                    "Lũy kế từ đầu năm đến cuối kỳ này Năm nay",
                    "2026-06-30",
                    "250000000",
                ),
                (
                    "Lũy kế từ đầu năm đến cuối kỳ này Năm trước",
                    "2025-06-30",
                    "190000000",
                ),
            ],
        )
        self.assertTrue(column_matches_period_kind(revenue.column_path, "quarter"))
        self.assertFalse(column_matches_period_kind(revenue.column_path, "year_to_date"))
        ytd = next(
            cell
            for cell in table.cells
            if cell.column_path[-1] == "Lũy kế từ đầu năm đến cuối kỳ này Năm nay"
        )
        self.assertFalse(column_matches_period_kind(ytd.column_path, "quarter"))
        self.assertTrue(column_matches_period_kind(ytd.column_path, "year_to_date"))
        self.assertEqual(
            [
                (cell.period, cell.position)
                for cell in table.cells
                if "Lũy kế từ đầu năm" in cell.column_path[-1]
            ],
            [("2026-06-30", ""), ("2025-06-30", "")],
        )

    def test_balance_columns_use_june_close_opening_and_prior_year_end(self):
        table = self._parse_small_table(
            """| Mã số | Chỉ tiêu | Số cuối kỳ 30/06/2026 | Số đầu năm 01/01/2026 | Số cuối năm trước 31/12/2025 |
|---|---|---:|---:|---:|
| 123 | Hao mòn lũy kế | 100 | 80 | 95 |""",
            table_id="balance-points",
            report_period="2026-06-30",
            table_family="fixed_assets",
        )
        cells = sorted(
            (cell for cell in table.cells if cell.row_path[-1] == "Hao mòn lũy kế"),
            key=lambda cell: cell.column_index,
        )
        self.assertEqual(
            [(cell.period, cell.position) for cell in cells],
            [
                ("2026-06-30", "closing"),
                ("2026-01-01", "opening"),
                ("2025-12-31", "closing"),
            ],
        )
        self.assertTrue(
            all(not column_matches_period_kind(cell.column_path, "year_to_date") for cell in cells)
        )

    def test_point_in_time_row_date_is_fallback_only_when_column_has_no_period(self):
        row_dated = self._parse_small_table(
            """| Chỉ tiêu | Nhà cửa |
|---|---:|
| Số dư tại ngày 31/12/2025 | 100 |""",
            table_id="row-axis-balance-date",
            report_period="2026-06-30",
            table_family="fixed_assets",
        )
        row_cell = row_dated.cells[0]
        self.assertEqual((row_cell.period, row_cell.position), ("2025-12-31", "opening"))

        column_dated = self._parse_small_table(
            """| Chỉ tiêu | Số cuối kỳ 30/06/2026 |
|---|---:|
| Số dư tại ngày 31/12/2025 | 100 |""",
            table_id="column-axis-balance-date",
            report_period="2026-06-30",
            table_family="fixed_assets",
        )
        column_cell = column_dated.cells[0]
        self.assertEqual((column_cell.period, column_cell.position), ("2026-06-30", "closing"))

    def test_bank_income_layout_keeps_row_code_description_and_note_reference_as_stubs(self):
        table = self._parse_small_table(
            """| | | Thuyết minh | Kỳ sáu tháng kết thúc ngày<br>30.6.2026<br>Triệu VND | Kỳ sáu tháng kết thúc ngày<br>30.6.2025<br>Triệu VND |
|---|---|---|---:|---:|
| I | Thu nhập lãi thuần | | 14.773.853 | 13.042.713 |""",
            table_id="bank-six-month-income",
            report_period="2026-06-30",
            table_family="income_statement",
        )
        cells = sorted(table.cells, key=lambda cell: cell.column_index)
        self.assertEqual(len(cells), 2)
        self.assertTrue(all(cell.row_path[-1] == "Thu nhập lãi thuần" for cell in cells))
        self.assertEqual(
            [(cell.period, cell.position, cell.raw_value, cell.scaled_value) for cell in cells],
            [
                ("2026-06-30", "", "14.773.853", "14773853000000"),
                ("2025-06-30", "", "13.042.713", "13042713000000"),
            ],
        )

    def test_ytd_year_and_explicit_date_ranges_resolve_conservatively(self):
        self.assertEqual(
            infer_period(("Lũy kế 6 tháng Năm 2025",), "2026-06-30", ""),
            "2025-06-30",
        )
        self.assertEqual(
            infer_period(
                ("Từ ngày 01/01/2026 đến ngày 30/06/2026",),
                "2026-06-30",
                "",
            ),
            "2026-06-30",
        )
        self.assertEqual(infer_period(("Năm trước",), "2026-06-15", ""), "2025-06-15")
        self.assertEqual(
            infer_period(("Ngày 30/06/2026 ngày 30/06/2026",), "2026-06-30", ""),
            "2026-06-30",
        )
        self.assertEqual(
            infer_period(("Kỳ ba tháng Năm 2025",), "2026-06-30", ""),
            "",
        )
        self.assertEqual(
            infer_period(("Từ ngày 01/01/2026 hoặc ngày 30/06/2026",), "2026-06-30", ""),
            "",
        )
        self.assertEqual(
            infer_period(("Từ ngày 30/06/2026 đến ngày 01/01/2026",), "2026-06-30", ""),
            "",
        )
        self.assertEqual(
            infer_period(("Từ ngày 01/01/2026 đến ngày 30/06/2026 và ngày 31/12/2026",), "2026-06-30", ""),
            "",
        )
        self.assertFalse(column_matches_period_kind(("Kỳ hiện tại",), "quarter"))
        self.assertFalse(column_matches_period_kind(("Kỳ hiện tại",), "year_to_date"))

    def test_publication_date_does_not_fall_back_to_event_or_knowledge_dates(self):
        metadata = {
            "period_end": "2026-06-30",
            "event_date": "2026-08-03",
            "effective_date": "2026-08-01",
            "known_at": "2026-08-05T00:00:00Z",
            "reviewed_at": "2026-08-06T00:00:00Z",
        }
        self.assertIsNone(official_publication_date(metadata))
        metadata["official_published_at"] = "2026-08-07T01:30:00+07:00"
        self.assertEqual(str(official_publication_date(metadata)), "2026-08-07")

    def test_archived_dgw_source_rows_keep_values_ids_and_resolve_distinct_years(self):
        fixture = Path(__file__).parent / 'test_fixtures/typed_tables/dgw_relative_years_live_20260912.json'
        for row in json.loads(fixture.read_text(encoding='utf-8')):
            with self.subTest(period=row['document']['period_end']):
                previous = row['table']
                lines = [(i, line) for i,line in enumerate(row['content'].splitlines(),1) if line.strip().startswith('|')]
                source = FinancialNoteTable(**{key: previous[key] for key in ('table_id','note_number','note_title','table_title','table_family','industry_profile','unit','unit_source')},
                    group_key=previous['table_id'], page_start=row['page'], page_end=row['page'], table_ordinal_on_page=0,
                    column_labels=(), row_labels=(), source_line_start=lines[0][0], source_line_end=lines[-1][0],
                    row_count=len(lines)-2, column_count=5, raw_markdown='\n'.join(line for _,line in lines))
                doc = row['document']
                table = CanonicalFinancialTableParserV2().parse(source, document_version_id=row['version']['version_id'], ticker=doc['ticker'], report_period=doc['period_end'], report_type=doc['report_type'], consolidated=doc['consolidated'])
                metric = next(m for m in METRICS if m.key == 'net_revenue')
                constraints = tuple(QueryConstraint('canonical_metric', value) for value in (metric.label, *metric.aliases))
                cells = [c for c in table.cells if c.role == 'data' and _canonical_metric_match(table,c,constraints)[1]]
                self.assertEqual(len(cells),2)
                expected = [('2025-12-31','26631545770247'),('2024-12-31','22078832142166')] if doc['period_end']=='2025-12-31' else [('2026-03-31','8500182474845'),('2025-03-31','5519316701363')]
                self.assertEqual([(c.period,c.scaled_value) for c in cells],expected)
                self.assertTrue(table.searchable)
                for cell in cells:
                    old = next(c for c in previous['cells'] if c['cell_id']==cell.cell_id)
                    self.assertEqual(cell.raw_value,old['raw_value'])
                    self.assertEqual(cell.column_path,tuple(old['column_path']))

    def test_relative_periods_respect_quarter_and_leap_year(self):
        for label, anchor, expected in [('Năm trước','2025-12-31','2024-12-31'),('QUÝ 1 - Năm trước','2026-03-31','2025-03-31'),('Quý 1 - Năm nay','2026-06-30','2026-03-31'),('Lũy kế 6 tháng - Năm trước','2026-06-30','2025-06-30'),('Năm trước','2024-02-29','2023-02-28')]:
            with self.subTest(label=label,anchor=anchor):
                self.assertEqual(infer_period((label,),anchor,''),expected)

    def test_ambiguous_relative_periods_stay_unresolved(self):
        for label, anchor in [('Năm nay / Năm trước','2025-12-31'),('Năm trước 2025','2025-12-31'),('Quý 1 / Quý 2 - Năm trước','2026-06-30'),('Năm trước','')]:
            self.assertEqual(infer_period((label,),anchor,''),'')

    def test_explicit_date_and_opening_balance_keep_existing_semantics(self):
        self.assertEqual(infer_period(('31/12/2024',),'2025-12-31','opening'),'2024-12-31')
        self.assertEqual(infer_period(('Số đầu năm',),'2025-12-31','opening'),'2025-01-01')

    def test_equal_comparative_disclosure_uses_own_year_but_conflicts_stay_ambiguous(self):
        fixture = Path(__file__).parent / 'test_fixtures/typed_tables/dgw_relative_years_live_20260912.json'
        table = TypedFinancialTable.from_dict(json.loads(fixture.read_text(encoding='utf-8'))[1]['table'])
        cell = replace(next(c for c in table.cells if c.scaled_value=='22078832142166'), period='2024-12-31')
        own = replace(table, document_version_id='own-year', report_period='2024-12-31', table_id='own-year-table')
        own_cell = replace(cell, column_path=('Năm nay',))
        coordinate = lambda t,c: ResolvedCoordinate(CoordinateIdentity.from_table_cell(t,c),t,c)
        comparative, primary = coordinate(table,cell),coordinate(own,own_cell)
        operand = FinancialOperandSpec('net_revenue',table_families=('income_statement',),table_title_terms=(),column_dimensions=(),row_dimensions=(QueryConstraint('canonical_metric','Doanh thu thuần'),),periods=('2024-12-31',))
        select = FinancialCoordinateResolver._prefer_same_period_disclosure
        self.assertEqual(select((comparative,primary),operand),(primary,))
        for bad in (coordinate(own,replace(own_cell,scaled_value='1')), coordinate(replace(own,consolidated=False),own_cell), coordinate(replace(own,ticker='FPT'),own_cell)):
            self.assertEqual(len(select((comparative,bad),operand)),2)
        self.assertEqual(len(select((comparative,primary),replace(operand,row_dimensions=()))),2)
