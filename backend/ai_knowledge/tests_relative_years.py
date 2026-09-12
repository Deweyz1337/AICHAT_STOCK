import json
from dataclasses import replace
from pathlib import Path

from django.test import SimpleTestCase

from ai_knowledge.application.canonical_table_parser import CanonicalFinancialTableParserV2, infer_period
from ai_knowledge.application.note_tables import FinancialNoteTable
from ai_knowledge.application.table_candidates import _canonical_metric_match
from ai_knowledge.application.typed_query import QueryConstraint
from ai_knowledge.application.coordinate_resolver import FinancialCoordinateResolver
from ai_knowledge.application.financial_coordinates import CoordinateIdentity, ResolvedCoordinate
from ai_knowledge.application.typed_query import FinancialOperandSpec
from ai_knowledge.application.typed_tables import TypedFinancialTable
from clawdata.financial_facts import METRICS


class RelativeYearSourceTests(SimpleTestCase):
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
