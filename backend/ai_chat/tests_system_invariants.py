"""Registry-wide properties, independent of individual user regression questions."""
from django.test import SimpleTestCase
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.domain.contracts import TurnRequest, Obligation
from clawdata.financial_facts import METRICS, resolve_metric_keys


class RegistryInvariantTests(SimpleTestCase):
    def test_complex_requests_cannot_be_completed_by_a_surrogate_fact(self):
        from ai_chat.application.routing import ObligationCompiler
        from ai_chat.application.answer_validation import validate_answer_obligations
        from ai_chat.domain.contracts import Answer, EvidenceReceipt
        for ticker in ('VIC', 'HPG', 'MSN', 'TCB', 'FPT', 'DGW'):
            for question, claim in (
                (f'{ticker} có khoản phải thu nào tăng nhanh hơn doanh thu, và thay đổi đó được giải thích thế nào?',
                 dict(metric='operating_revenue', value='100', unit='VND', period_end='2025-12-31', period_kind='annual')),
                (f'{ticker} có những công ty con và công ty liên kết nào đóng góp lớn vào kết quả kinh doanh?',
                 dict(concept_id='associates', quote='Danh sách công ty liên kết: Công ty A.')),
            ):
                with self.subTest(question=question):
                    request = TurnRequest(question, 'incomplete-surrogate')
                    items = normalize_obligations(request, ObligationCompiler().compile(request, tickers=(ticker,)))
                    claim.update(ticker=ticker, evidence_ids=['fixture'])
                    answer = Answer('full', claim.get('quote', 'Doanh thu: 100 VND'), 'document_explanation',
                        (claim,), (EvidenceReceipt('fixture', 'document_chunk', 'synthetic-test-only', 'test', {**claim, 'cell_period': '2025-12-31'}),))
                    result = validate_answer_obligations(request, answer, obligations=items)
                    self.assertEqual(result.state, 'partial')
                    self.assertEqual(len(result.claims), 1)
                    self.assertIn('unexecuted-analysis', result.routing_metadata['semantic_validation']['unresolved_obligations'])

    def test_registry_labels_survive_actual_fallback_without_a_supplied_concept(self):
        from ai_chat.application.routing import ObligationCompiler
        for spec in METRICS:
            for wording in dict.fromkeys((spec.label, *spec.aliases)):
                with self.subTest(metric=spec.key, wording=wording):
                    request = TurnRequest(f'{wording} của DGW năm 2025 theo báo cáo hợp nhất là bao nhiêu?', 'fallback-registry')
                    items = normalize_obligations(request, ObligationCompiler().compile(request, tickers=('DGW',)))
                    self.assertIn(spec.key, {key for item in items if item.requirements for key in item.requirements.metric_keys})
                    self.assertFalse([reason for item in items if item.requirements for reason in item.requirements.unresolved])

    def test_accumulated_depreciation_alias_is_not_a_ytd_period_cue(self):
        from datetime import date
        from ai_chat.application.request_normalization import _explicit_period_kinds
        from ai_chat.application.routing import ObligationCompiler

        for wording in ("hao mòn lũy kế", "khấu hao lũy kế TSCĐ hữu hình"):
            with self.subTest(wording=wording):
                request = TurnRequest(
                    f"{wording} của DGW năm 2025 theo báo cáo hợp nhất là bao nhiêu?",
                    "accumulated-depreciation-period",
                )
                items = normalize_obligations(
                    request, ObligationCompiler().compile(request, tickers=("DGW",)),
                )
                requirements = [item.requirements for item in items if item.requirements]
                self.assertTrue(requirements)
                self.assertFalse([reason for req in requirements for reason in req.unresolved])
                self.assertTrue(all(req.period_kind == "annual" for req in requirements))
                self.assertTrue(all(req.requested_period == date(2025, 12, 31) for req in requirements))

        q4_request = TurnRequest(
            "Hao mòn lũy kế TSCĐ hữu hình của DGW quý IV năm 2025 là bao nhiêu?",
            "accumulated-depreciation-q4",
        )
        q4_items = normalize_obligations(
            q4_request, ObligationCompiler().compile(q4_request, tickers=("DGW",)),
        )
        q4_requirements = [item.requirements for item in q4_items if item.requirements]
        self.assertTrue(q4_requirements)
        self.assertFalse([reason for req in q4_requirements for reason in req.unresolved])
        self.assertTrue(all(req.period_kind == "quarter" for req in q4_requirements))
        self.assertTrue(all(req.requested_period == date(2025, 12, 31) for req in q4_requirements))

        alias_with_ytd_request = TurnRequest(
            "Hao mòn lũy kế TSCĐ hữu hình của DGW lũy kế 9 tháng năm 2025 là bao nhiêu?",
            "accumulated-depreciation-separate-ytd",
        )
        alias_with_ytd_items = normalize_obligations(
            alias_with_ytd_request,
            ObligationCompiler().compile(alias_with_ytd_request, tickers=("DGW",)),
        )
        alias_with_ytd_requirements = [
            item.requirements for item in alias_with_ytd_items if item.requirements
        ]
        self.assertTrue(alias_with_ytd_requirements)
        self.assertTrue(all(req.period_kind == "year_to_date" for req in alias_with_ytd_requirements))
        self.assertTrue(all(req.requested_period == date(2025, 9, 30) for req in alias_with_ytd_requirements))

        self.assertEqual(
            _explicit_period_kinds("Doanh thu lũy kế 9 tháng năm 2025"),
            ("year_to_date",),
        )
        mixed = "Doanh thu quý III năm 2025 lũy kế 9 tháng năm 2025"
        self.assertEqual(
            _explicit_period_kinds(mixed), ("quarter", "year_to_date"),
        )
        request = TurnRequest(mixed + " của DGW là bao nhiêu?", "mixed-quarter-ytd")
        items = normalize_obligations(
            request, ObligationCompiler().compile(request, tickers=("DGW",)),
        )
        reasons = [
            reason for item in items if item.requirements
            for reason in item.requirements.unresolved
        ]
        self.assertIn("mixed_period_kinds_unresolved", reasons)
        self.assertIn("quarter_and_ytd_semantics_unresolved", reasons)

    def test_revalidation_adds_partial_notice_once_and_preserves_markdown(self):
        from dataclasses import replace
        from ai_chat.application.answer_validation import validate_answer_obligations
        from ai_chat.domain.contracts import Answer, EvidenceReceipt, AnswerRequirements
        request = TurnRequest('Các công ty liên kết của DGW', 'partial-render')
        items = (Obligation('associates', 'document_fact', ('DGW',), concept_id='associates', requirements=AnswerRequirements(required_concepts=('associates',))),)
        body = '| Chỉ tiêu | Giá trị |\n|---|---|\n| Doanh thu | 100 |'
        claim = dict(concept_id='associates', quote=body, ticker='DGW', evidence_ids=['e'])
        receipt = EvidenceReceipt('e', 'document_chunk', 'fixture', 'associates', dict(ticker='DGW', quote=body))
        result = Answer('partial', body, 'document_explanation', (claim,), (receipt,))
        for _ in range(3):
            result = validate_answer_obligations(request, replace(result, routing_metadata={}), obligations=items)
        self.assertEqual(result.text.count('Yêu cầu mới được đáp ứng một phần;'), 1)
        self.assertIn(body, result.text)

    def test_explicit_quarters_retain_year_and_quarter_in_both_projections(self):
        from ai_chat.infrastructure.local_structured import _period_from_cell
        from ai_knowledge.application.canonical_table_parser import infer_period
        from ai_knowledge.application.source_temporal import column_period_conflicts
        from datetime import date
        for quarter, roman, suffix in ((1, 'I', '03-31'), (2, 'II', '06-30'), (3, 'III', '09-30'), (4, 'IV', '12-31')):
            for label in (f'QUÝ {roman} Năm 2025', f'Quý {quarter} năm 2025', f'Q{quarter} 2025', f'Quarter {roman} 2025'):
                with self.subTest(label=label):
                    expected = f'2025-{suffix}'
                    self.assertEqual(str(_period_from_cell({'column_path': [label], 'period': '2026-03-31'})), expected)
                    self.assertEqual(infer_period((label,), '2026-03-31', ''), expected)
                    self.assertFalse(column_period_conflicts((label,), date.fromisoformat(expected)))
                    self.assertTrue(column_period_conflicts((label,), date(2026, 3, 31)))

    def test_source_receipt_cannot_certify_year_end_for_an_explicit_first_quarter(self):
        from ai_chat.application.answer_validation import _source_consistency_rejections
        from types import SimpleNamespace
        req = SimpleNamespace(facets=())
        receipt = SimpleNamespace(metadata={'cell_period': '2025-12-31', 'column_path': ['QUÝ I Năm 2025']})
        reasons = _source_consistency_rejections({'period_end': '2025-12-31'}, (receipt,), req, {}, {})
        self.assertIn('source_column_period_mismatch', reasons)

    def test_provider_failure_cannot_remove_latest_constraint_when_no_year_is_named(self):
        from ai_chat.application.routing import ObligationCompiler
        for cue in ('hiện tại', 'mới nhất', 'latest'):
            request = TurnRequest(f'Doanh thu thuần DGW {cue} là bao nhiêu?', 'fallback-latest')
            items = normalize_obligations(request, ObligationCompiler().compile(request, tickers=('DGW',)))
            self.assertTrue(any('latest_period_unverified' in item.requirements.unresolved
                                for item in items if item.requirements))

    def test_fallback_must_not_drop_periods_or_growth_operation(self):
        from datetime import date
        from ai_chat.application.routing import ObligationCompiler
        request = TurnRequest('Doanh thu thuần DGW tăng trưởng thế nào trong các năm 2023, 2024 và 2025?', 'fallback')
        items = normalize_obligations(request, ObligationCompiler().compile(request, tickers=('DGW',)))
        self.assertEqual(items[0].requirements.requested_periods, (date(2023, 12, 31), date(2024, 12, 31), date(2025, 12, 31)))
        self.assertEqual(items[0].requirements.operation, 'percentage_change')

    def test_split_plan_missing_one_period_is_explicitly_incomplete(self):
        request = TurnRequest('Doanh thu DGW các năm 2023, 2024 và 2025', 'periods')
        items = normalize_obligations(request, tuple(Obligation(str(i), 'structured_fact', ('DGW',),
            concept_id='operating_revenue', period=str(year)) for i, year in enumerate((2023, 2024))))
        self.assertTrue(any('period_requirement_unassigned' in item.requirements.unresolved for item in items))

    def test_fallback_keeps_binary_math_when_metric_repeated_between_years(self):
        for text, operation in (
            ('Doanh thu thuần DGW năm 2025 trừ doanh thu thuần năm 2024 bằng bao nhiêu?', 'difference'),
            ('Tỷ lệ doanh thu thuần DGW năm 2025 trên doanh thu thuần năm 2024 là bao nhiêu?', 'ratio'),
        ):
            req = normalize_obligations(TurnRequest(text, 'math'), (
                Obligation('m', 'structured_fact', ('DGW',), concept_id='net_revenue'),))[0].requirements
            self.assertEqual(req.operation, operation)

    def test_registered_names_and_aliases_retain_their_metric_and_explicit_period(self):
        for spec in METRICS:
            for wording in dict.fromkeys((spec.label, *spec.aliases)):
                with self.subTest(metric=spec.key, wording=wording):
                    query = f'{wording} của DGW năm 2025 theo báo cáo hợp nhất là bao nhiêu?'
                    req = normalize_obligations(TurnRequest(query, 'registry'), (
                        Obligation('m', 'structured_fact', ('DGW',), concept_id=spec.key, period='2025'),))[0].requirements
                    self.assertIn(spec.key, req.metric_keys)
                    self.assertNotIn('latest_period_unverified', req.unresolved)
                    self.assertEqual(str(req.requested_period), '2025-12-31')
                    self.assertEqual(req.requested_scope, 'consolidated')

    def test_longer_names_do_not_add_contained_operands_but_explicit_both_survive(self):
        for short, long, expected in (
            ('current assets', 'non-current assets', 'non_current_assets'),
            ('current liabilities', 'non-current liabilities', 'non_current_liabilities'),
            ('lợi nhuận sau thuế', 'lợi nhuận sau thuế của cổ đông công ty mẹ', 'net_income_attributable'),
        ):
            with self.subTest(long=long):
                self.assertEqual(resolve_metric_keys(None, user_message=long)[0], [expected])
                both = resolve_metric_keys(None, user_message=f'{short} và {long}')[0]
                self.assertIn(expected, both)
                self.assertGreaterEqual(len(both), 2)

    def test_current_outside_metric_names_still_requires_freshness_proof(self):
        items = normalize_obligations(TurnRequest('Current assets of DGW in 2025 and the latest current assets?', 'latest'), (
            Obligation('m', 'structured_fact', ('DGW',), concept_id='current_assets', period='2025'),))
        self.assertNotIn('latest_period_unverified', items[0].requirements.unresolved)
        self.assertTrue(any('latest_period_unverified' in i.requirements.unresolved for i in items if i.requirements))

    def test_unsupported_numeric_operations_are_preserved_and_rejected_not_downgraded(self):
        for operation in ('count', 'count_compare', 'complete_set', 'temporal_diff', 'history', 'maximum', 'minimum', 'reconciliation'):
            for kind in ('structured_fact', 'document_fact', 'comparison'):
                with self.subTest(operation=operation, kind=kind):
                    req = normalize_obligations(TurnRequest('Doanh thu thuần DGW năm 2025', 'op'), (
                        Obligation('m', kind, ('DGW',), concept_id='net_revenue', operation=operation, period='2025'),))[0].requirements
                    self.assertEqual(req.operation, operation)
                    self.assertIn('operation_not_supported_for_financial_request', req.unresolved)
