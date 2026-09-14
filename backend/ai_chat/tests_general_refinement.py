from dataclasses import replace
from datetime import date
from django.test import SimpleTestCase
from ai_chat.domain.contracts import Obligation, TurnRequest
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.application.answer_validation import compile_answer_obligation, validate_answer_obligations
from ai_chat.application.operation_contract import ALLOWED_OPERATIONS, canonical_operation


class GeneralRequestTests(SimpleTestCase):
    def test_numeric_temporal_aliases_across_metrics_and_issuers(self):
        for ticker, label, metric in [('HPG', 'hàng tồn kho', 'net_inventories'), ('DGW', 'doanh thu thuần', 'net_revenue'), ('VNM', 'tổng tài sản', 'total_assets')]:
            for years in ('2025 và 2024', '2024 và 2025'):
                request = TurnRequest(f'{label} {ticker} thay đổi thế nào giữa năm {years}?', 'gold')
                items = normalize_obligations(request, (Obligation('n', 'structured_fact', (ticker,), concept_id=metric, operation='temporal_diff'),))
                req = items[0].requirements
                self.assertEqual(req.operation, 'difference')
                self.assertNotIn('operation_not_supported_for_financial_request', req.unresolved)
                self.assertEqual(set(req.requested_periods), {date(2024,12,31), date(2025,12,31)})
                self.assertEqual(items, normalize_obligations(request, items))

    def test_relationship_temporal_difference_keeps_membership_semantics(self):
        self.assertEqual(canonical_operation('relationship', 'temporal_diff', 'comparison'), 'temporal_diff')

    def test_prompt_and_validator_use_same_operation_vocabulary(self):
        from ai_chat.infrastructure.semantic_planner import SYSTEM_PROMPT
        line = next(l for l in SYSTEM_PROMPT.splitlines() if l.startswith('Allowed operations:'))
        self.assertEqual(set(line.split(': ',1)[1].rstrip('.').split(', ')), set(ALLOWED_OPERATIONS))

    def test_extrema_remain_ranking_and_do_not_become_lookup(self):
        for op, wording in [('maximum', 'lớn nhất'), ('minimum', 'thấp nhất')]:
            items = normalize_obligations(TurnRequest(f'Tổng tài sản HPG và VNM năm 2025, công ty nào {wording}?', 'gold'),
                (Obligation('r', 'comparison', ('HPG','VNM'), concept_id='total_assets', operation=op),))
            self.assertEqual(items[0].requirements.operation, 'ranking')
            self.assertNotIn('operation_unrecognized', items[0].requirements.unresolved)
            self.assertEqual(items[0].operation, op)

    def test_mixed_latest_keeps_historical_answer_and_missing_current_obligation(self):
        request = TurnRequest('Doanh thu thuần DGW hiện tại là bao nhiêu? So sánh năm 2025 và 2024.', 'gold')
        raw = Obligation('n', 'structured_fact', ('DGW',), concept_id='net_revenue', period='2025', operation='period_comparison')
        items = normalize_obligations(request, (raw,))
        self.assertFalse(items[0].requirements.unresolved)
        self.assertTrue(any(i.obligation_id == 'unassigned-latest' for i in items))
        self.assertEqual(items, normalize_obligations(request, items))

    def test_model_latest_default_is_not_user_freshness_requirement(self):
        request = TurnRequest('MSN có những công ty liên kết nào?', 'gold')
        raw = Obligation('a', 'relationship', ('MSN',), concept_id='associates', period='latest', relation_predicates=('HAS_ASSOCIATE',))
        item = normalize_obligations(request, (raw,))[0]
        self.assertIsNone(item.period)
        self.assertNotIn('latest_period_unverified', item.requirements.unresolved)
        explicit = normalize_obligations(replace(request, text='MSN hiện có những công ty liên kết nào?'), (raw,))[0]
        self.assertIn('latest_period_unverified', explicit.requirements.unresolved)

    def test_group_amounts_never_become_npl_percentage(self):
        for ticker in ('VPB','ACB','TCB'):
            request = TurnRequest(f'Số dư nợ nhóm 2, 3, 4 của {ticker} năm 2025 là bao nhiêu?', 'gold')
            items = normalize_obligations(request, (Obligation('n', 'structured_fact', (ticker,), concept_id='npl_ratio', period='2025'),))
            req = items[0].requirements
            self.assertNotIn('npl_ratio', req.metric_keys)
            self.assertEqual({f.facet_id for f in req.facets}, {'debt_group_2','debt_group_3','debt_group_4'})
            self.assertEqual(items[0].kind, 'document_fact')
        ratio = compile_answer_obligation(TurnRequest('Tỷ lệ nợ xấu VPB năm 2025?', 'gold'))
        self.assertIn('npl_ratio', ratio.metric_keys)

    def test_repeated_document_target_keeps_facets_on_historical_step(self):
        request = TurnRequest('Số dư nợ nhóm 2, 3, 4 VPB hiện tại là bao nhiêu? Năm 2025 thay đổi so với 2024 thế nào?', 'gold')
        items = normalize_obligations(request, tuple(Obligation(f'd{i}', 'document_fact', ('VPB',), period=p)
            for i,p in enumerate(('latest','2024'))))
        historical = next(i for i in items if i.period == '2024')
        self.assertEqual({f.facet_id for f in historical.requirements.facets}, {'debt_group_2','debt_group_3','debt_group_4'})
        self.assertFalse(historical.requirements.unresolved)

    def test_cause_does_not_block_independent_amount_request(self):
        request = TurnRequest('Doanh thu thuần FPT năm 2025 là bao nhiêu và nguyên nhân tăng là gì?', 'gold')
        items = normalize_obligations(request, (Obligation('n', 'structured_fact', ('FPT',), concept_id='net_revenue', period='2025'),))
        self.assertNotIn('causal_analysis_unsupported', items[0].requirements.unresolved)
        self.assertTrue(any(i.requirements and 'causal_analysis_unsupported' in i.requirements.unresolved for i in items))

    def test_bank_name_does_not_imply_short_term_maturity(self):
        for text in ('NVL vay ngân hàng nào nhiều nhất?', 'VIC vay ngan hang nao nhieu nhat?'):
            req = compile_answer_obligation(TurnRequest(text, 'gold'))
            self.assertNotIn('short_term_borrowings', req.metric_keys)
            self.assertFalse(any(f.facet_id == 'short_term_bank_borrowings' for f in req.facets))
            self.assertEqual(req.operation, 'ranking')
        req = compile_answer_obligation(TurnRequest('Vay ngân hàng ngắn hạn VIC là bao nhiêu?', 'gold'))
        self.assertTrue(any(f.facet_id == 'short_term_bank_borrowings' for f in req.facets))

    def test_r2_comparison_preserves_each_facet_period_instead_of_subtracting_rows(self):
        from ai_chat.infrastructure.canonical_retrieval import canonical_table_plan
        from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2
        from ai_knowledge.application.typed_query import FinancialOperation
        request = TurnRequest('Số dư nợ nhóm 2, 3, 4 ACB năm 2025 thay đổi thế nào so với 2024?', 'gold')
        item = normalize_obligations(request,(Obligation('d','document_fact',('ACB',),operation='period_comparison'),))[0]
        plan = canonical_table_plan(FinancialQueryPlannerV2(),request.text,ticker='ACB',locale='vi',
            requirements=item.requirements,periods=('2025-12-31','2024-12-31'))
        self.assertEqual(plan.operation,FinancialOperation.MULTI_TABLE_COMPOSITION)
        self.assertEqual(len(plan.operands),6)
        self.assertEqual({(o.operand_id.split(':')[0],o.periods) for o in plan.operands},
            {(f'debt_group_{g}',(p,)) for g in (2,3,4) for p in ('2025-12-31','2024-12-31')})
        listed = canonical_table_plan(FinancialQueryPlannerV2(),request.text,ticker='ACB',locale='vi',
            requirements=replace(item.requirements,operation='list'),periods=('2025-12-31',))
        self.assertEqual(len(listed.operands),3)

    def test_derived_claim_without_operation_cannot_bypass_verification(self):
        from ai_chat.application.answer_validation import _claim_rejections
        request = TurnRequest('Số dư nợ nhóm 2, 3, 4 ACB năm 2025 thay đổi thế nào so với 2024?', 'gold')
        item = normalize_obligations(request,(Obligation('d','document_fact',('ACB',),operation='period_comparison'),))[0]
        claim = dict(claim_type='derived',subject='Nợ cần chú ý / Nợ nghi ngờ',value='-20',
            unit='VND',period='2025-12-31',status='accepted',verification_status='verified')
        self.assertEqual(_claim_rejections(claim,(),item),('derived_operation_unverified',))

    def test_temporal_difference_runs_calculation_and_publication(self):
        from ai_chat.tests_calculation_contract import Financial, ROWS, AUTH, plan
        from ai_chat.application.executor import DeterministicExecutor
        request = TurnRequest('Doanh thu thuần DGW năm 2024 và 2025 thay đổi thế nào theo BCTC hợp nhất?', 'gold')
        items = normalize_obligations(request, (Obligation('n', 'structured_fact', ('DGW',), concept_id='net_revenue', operation='temporal_diff'),))
        answer = DeterministicExecutor(Financial(ROWS)).execute(request, AUTH, execution_plan=plan(*items))
        answer = validate_answer_obligations(request, answer, obligations=items)
        self.assertEqual(answer.state, 'full', answer.text)
        derived = next(c for c in answer.claims if c.get('operation') == 'difference')
        self.assertEqual(derived['value'], '50')
        self.assertEqual(len(derived['evidence_ids']), 2)


class InventoryProjectionTests(SimpleTestCase):
    def test_source_column_period_overrides_document_default_without_losing_separators(self):
        from ai_chat.infrastructure.local_structured import _period_from_cell
        for label, expected in [('31/12/2024',date(2024,12,31)), ('31.12.2024',date(2024,12,31)),
                ('Quý I/2025',date(2025,3,31)), ('Quý IV năm 2024',date(2024,12,31)),
                ('2025-09-30',date(2025,9,30)), ('Tại ngày 30 tháng 9 năm 2025 VND',date(2025,9,30))]:
            self.assertEqual(_period_from_cell(dict(column_path=[label],period='2026-03-31')),expected)
        for label in ('31/02/2025','31/12/2024 và 31/12/2025'):
            self.assertIsNone(_period_from_cell(dict(column_path=[label],period='2026-03-31')))

    def test_inconsistent_source_equation_is_not_projected_as_verified_value(self):
        from ai_chat.infrastructure.local_structured import statement_row_codes, inventory_equation_failures
        cells = [dict(row_index=i,row_path=[code, 'Hàng tồn kho'],role='data',status='numeric',
            cell_id=code,normalized_value=value,column_path=['2025'],period='2025-12-31',unit='VND')
            for i,code,value in [(1,'140','91'),(2,'141','100'),(3,'149','-10')]]
        contract = {'table_family':'balance_sheet','cells':cells}
        self.assertEqual(inventory_equation_failures(contract, statement_row_codes(contract)), {'140','141','149'})
        cells[0]['normalized_value'] = '90'
        self.assertEqual(inventory_equation_failures(contract, statement_row_codes(contract)), set())

    def test_same_label_uses_source_statement_code_not_amount_order(self):
        from ai_chat.infrastructure.local_structured import project_typed_contract
        cells = []
        for index, code, amount in [(1, '140', '90'), (2, '141', '100')]:
            common = dict(row_index=index, row_path=['Hàng tồn kho'], confidence='1', unit='VND', period='2025-12-31')
            cells.extend([
                dict(common, cell_id=f'code{index}', role='reference', status='reference_only', column_path=['Mã số'], raw_value=code),
                dict(common, cell_id=f'value{index}', role='data', status='numeric', position='closing', column_path=['31/12/2025'], normalized_value=amount),
            ])
        kwargs = dict(tenant_key='public',corpus_id='test',ticker='AAA',document_period_end=date(2025,12,31),
            report_type='annual',consolidated=True,document_version_id='test',source_uri='fixture://statement',source_file='test.pdf',
            source_sha256='a'*64,chunk_id='b'*64,page_start=1,page_end=1)
        for source in (cells, list(reversed(cells))):
            facts = project_typed_contract(contract=dict(searchable=True,table_family='balance_sheet',table_id='test',unit='VND',cells=source), **kwargs)
            self.assertEqual({f.metric_key:str(f.value) for f in facts}, {'net_inventories':'90','inventory_at_cost':'100'})
