"""Margin note regression; values checked against SSI 2025 PDF page 50."""
from dataclasses import replace
from datetime import date
from decimal import Decimal
from django.test import SimpleTestCase
from ai_chat.infrastructure.local_structured import project_typed_contract
from ai_knowledge.application.canonical_table_parser import CanonicalFinancialTableParserV2
from ai_knowledge.application.note_tables import FinancialNoteTable, classify_table_family

SOURCE = """| | Số cuối năm | | Số đầu năm | |
| :--- | :---: | :---: | :---: | :---: |
| | Giá trị ghi sổ | Giá trị hợp lý (3) | Giá trị ghi sổ | Giá trị hợp lý (3) |
| Cho vay hoạt động ký quỹ (1) | 38.616.232.016.646 | 38.616.220.084.561 | 21.815.317.990.320 | 21.815.204.945.512 |
| Cho vay hoạt động ứng trước tiền bán của khách hàng (2) | 323.827.320.425 | 323.827.320.425 | 183.283.895.055 | 183.283.895.055 |
| Tổng cộng | 38.940.059.337.071 | 38.940.047.404.986 | 21.998.601.885.375 | 21.998.488.840.567 |"""

def parse(raw=SOURCE, title="7.4 Các khoản cho vay", unit="VND"):
    table=FinancialNoteTable('margin-table','margin-group',50,50,0,'7.4','Các khoản cho vay',title,
        classify_table_family(title),'securities',unit,'table',(),(),1,6,3,5,raw)
    return CanonicalFinancialTableParserV2().parse(table,document_version_id='sha256:test',ticker='SSI',
        report_period='2025-12-31',report_type='annual_audited_financial_statement',consolidated=True)

def project(table):
    return project_typed_contract(contract=table.as_dict(),tenant_key='public',corpus_id='test',ticker='SSI',
        document_period_end=date(2025,12,31),report_type='annual_audited_financial_statement',consolidated=True,
        document_version_id='sha256:test',source_uri='fixture://pdf-page-50',source_file='ssi.pdf',
        source_sha256='a'*64,chunk_id='b'*64,page_start=50,page_end=50)

class MarginSourceTests(SimpleTestCase):
    def test_pdf_gold_rejects_neighbor_cells_when_correct_cell_removed(self):
        from ai_chat.infrastructure.canonical_retrieval import canonical_table_plan
        from ai_chat.domain.contracts import AnswerRequirements
        from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2
        from ai_knowledge.application.coordinate_resolver import FinancialCoordinateResolver
        from ai_knowledge.application.financial_coordinates import ResolutionStatus
        table = parse()
        req = AnswerRequirements(metric_keys=('margin_lending',), operation='lookup',
            requested_period=date(2025, 12, 31), requested_scope='consolidated')
        plan = canonical_table_plan(FinancialQueryPlannerV2(), 'Giá trị ghi sổ cho vay ký quỹ SSI cuối năm 2025?',
            ticker='SSI', locale='vi', requirements=req, periods=('2025-12-31',))
        resolver = FinancialCoordinateResolver()
        correct = resolver.resolve(plan, (table,))
        self.assertEqual(correct.status, ResolutionStatus.RESOLVED)
        self.assertEqual(Decimal(correct.resolved[0].coordinate.cell.scaled_value), Decimal('38616232016646'))
        cell_id = correct.resolved[0].coordinate.cell.cell_id
        missing = replace(table, cells=tuple(c for c in table.cells if c.cell_id != cell_id))
        self.assertNotEqual(resolver.resolve(plan, (missing,)).status, ResolutionStatus.RESOLVED)
        self.assertNotEqual(resolver.resolve(plan, (replace(table, consolidated=False),)).status, ResolutionStatus.RESOLVED)

    def test_r2_canonical_margin_keeps_book_value_basis(self):
        from ai_chat.infrastructure.canonical_retrieval import canonical_table_plan
        from ai_chat.domain.contracts import AnswerRequirements
        from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2
        from ai_knowledge.application.coordinate_resolver import FinancialCoordinateResolver
        from ai_knowledge.application.financial_coordinates import ResolutionStatus
        req = AnswerRequirements(metric_keys=('margin_lending',), operation='lookup',
            requested_period=date(2025, 12, 31), requested_scope='consolidated')
        plan = canonical_table_plan(FinancialQueryPlannerV2(), 'Giá trị ghi sổ cho vay ký quỹ SSI năm 2025?',
            ticker='SSI', locale='vi', requirements=req, periods=('2025-12-31',))
        resolution = FinancialCoordinateResolver().resolve(plan, (parse(),))
        self.assertEqual(plan.measure, 'carrying_amount')
        self.assertEqual(resolution.status, ResolutionStatus.RESOLVED)

    def test_advance_proceeds_cannot_be_substituted_with_margin(self):
        from ai_chat.application.request_normalization import normalize_obligations
        from ai_chat.domain.contracts import TurnRequest, Obligation
        for text in (
            'Cho vay hoạt động ứng trước tiền bán SSI cuối năm 2025 là bao nhiêu?',
            'Cho vay ký quỹ và ứng trước tiền bán SSI năm 2025 là bao nhiêu?',
        ):
            items = normalize_obligations(TurnRequest(text, 'advance'), (
                Obligation('margin', 'structured_fact', ('SSI',), concept_id='margin_lending'),))
            self.assertIn('sale_proceeds_advances_operand_unsupported', items[0].requirements.unresolved)

    def test_deterministic_fallback_uses_canonical_margin_fact(self):
        from ai_chat.application.routing import ObligationCompiler
        from ai_chat.domain.contracts import TurnRequest
        items=ObligationCompiler().compile(TurnRequest('Dư nợ cho vay ký quỹ SSI tại 31/12/2025 theo giá trị ghi sổ?', 'fallback'),tickers=('SSI',))
        self.assertEqual(len(items),1)
        self.assertEqual((items[0].kind,items[0].concept_id),('structured_fact','margin_lending'))
        items=ObligationCompiler().compile(TurnRequest('Chính sách cho vay ký quỹ SSI?', 'policy'),tickers=('SSI',))
        self.assertFalse(any(i.kind=='structured_fact' and i.concept_id=='margin_lending' for i in items))

    def test_fair_value_cannot_be_answered_with_book_value(self):
        from ai_chat.application.request_normalization import normalize_obligations
        from ai_chat.domain.contracts import TurnRequest, Obligation
        for text in ('Giá trị hợp lý của khoản cho vay ký quỹ SSI năm 2025?',
                     'Giá trị ghi sổ và giá trị hợp lý của cho vay ký quỹ SSI khác nhau bao nhiêu?'):
            items=normalize_obligations(TurnRequest(text,'fair-value'),(Obligation('margin','structured_fact',('SSI',),concept_id='margin_lending'),))
            self.assertIn('margin_fair_value_measure_unsupported',items[0].requirements.unresolved)

    def test_margin_does_not_request_generic_customer_loans(self):
        from clawdata.financial_facts import resolve_metric_keys
        self.assertEqual(resolve_metric_keys(None,user_message='Dư nợ cho vay ký quỹ của SSI năm 2025')[0],['margin_lending'])
        self.assertEqual(set(resolve_metric_keys(None,user_message='Dư nợ cho vay của VPB và dư nợ cho vay ký quỹ SSI')[0]),{'customer_loans','margin_lending'})

    def test_blank_header_is_not_a_separator(self):
        from ai_knowledge.application.canonical_table_parser import infer_header_depth, parse_markdown_grid
        from ai_knowledge.application.note_tables import _is_separator_row
        self.assertFalse(_is_separator_row(('', '', '')))
        self.assertEqual(infer_header_depth(parse_markdown_grid('| | | |\n|---|---|---|\n|A|1|2|')),1)

    def test_lending_is_not_company_borrowing(self):
        self.assertEqual(classify_table_family('Các khoản cho vay'),'loans_and_credit_quality')
        self.assertEqual(classify_table_family('Các khoản vay ngân hàng'),'borrowings_and_debt')

    def test_pdf_checked_table_is_consistent(self):
        table=parse()
        self.assertTrue(table.searchable,table.validation_issues)
        facts=project(table)
        self.assertEqual(len(facts),1)
        self.assertEqual(facts[0].metric_key,'margin_lending')
        self.assertEqual(facts[0].value,Decimal('38616232016646'))
        self.assertEqual(facts[0].period_end,date(2025,12,31))
        self.assertIn('Giá trị ghi sổ',facts[0].column_label)

    def test_old_200_billion_errors_cannot_enter_projection(self):
        old=SOURCE.replace('38.616.232.016.646','38.816.232.016.646').replace('38.616.220.084.561','38.816.220.084.561')
        table=parse(old)
        self.assertFalse(table.searchable)
        self.assertEqual(set(table.validation_issues),{'column_total_mismatch:1','column_total_mismatch:2'})
        self.assertEqual(project(table),[])

    def test_no_margin_is_inferred_from_advances_or_total(self):
        table=parse(SOURCE.replace('Cho vay hoạt động ký quỹ (1)','Khoản cho vay khác'))
        self.assertEqual(project(table),[])

    def test_blank_is_not_assumed_zero_for_equation(self):
        table=parse(SOURCE.replace('323.827.320.425','-'))
        self.assertFalse(any(i.startswith('column_total_mismatch') for i in table.validation_issues))

    def test_hierarchy_is_not_flattened_into_a_false_total(self):
        from ai_knowledge.application.canonical_table_parser import _flat_column_total_issues
        table=parse()
        nested=[replace(c,row_path=('Parent',*c.row_path)) for c in table.cells]
        self.assertEqual(_flat_column_total_issues(nested),())
