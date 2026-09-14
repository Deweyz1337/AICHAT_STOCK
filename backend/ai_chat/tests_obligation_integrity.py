"""Independent boundary gold: preserve meaning, not planner JSON shape."""
from dataclasses import replace
from django.test import SimpleTestCase
from ai_chat.domain.contracts import Obligation, TurnRequest, AnswerRequirements
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.application.routing import CoverageResolver
from ai_chat.application.education import default_education_resolver


class ObligationIntegrityTests(SimpleTestCase):
    def test_relationship_isolation_and_order(self):
        for concepts in (('subsidiaries',), ('associates',), ('subsidiaries', 'associates'), ('associates', 'subsidiaries')):
            names = {'subsidiaries': 'công ty con', 'associates': 'công ty liên kết'}
            predicates = {'subsidiaries': 'HAS_SUBSIDIARY', 'associates': 'HAS_ASSOCIATE'}
            request = TurnRequest('MSN có những ' + ' và '.join(names[c] for c in concepts) + ' nào trong quý 1 năm 2026?', 'gold')
            raw = tuple(Obligation(c, 'relationship', ('MSN',), concept_id=c, period='2026-03-31', operation='list', relation_predicates=(predicates[c],)) for c in concepts)
            with self.subTest(concepts=concepts):
                result = normalize_obligations(request, raw)
                for item in result:
                    if item.obligation_id in concepts:
                        self.assertEqual(item.requirements.required_concepts, (item.concept_id,))
                        self.assertEqual(item.requirements.qualitative_concept, item.concept_id)
                self.assertEqual(result, normalize_obligations(request, result))

    def test_merged_relationship_plan_retains_both_targets(self):
        request = TurnRequest('MSN có công ty con và công ty liên kết nào năm 2025?', 'gold')
        raw = (Obligation('both', 'relationship', ('MSN',), operation='list', relation_predicates=('HAS_SUBSIDIARY', 'HAS_ASSOCIATE')),)
        result = normalize_obligations(request, raw)
        self.assertEqual({i.requirements.qualitative_concept for i in result}, {'subsidiaries', 'associates'})

    def test_omitted_relation_cannot_disappear_from_completeness(self):
        request = TurnRequest('MSN có công ty con và công ty liên kết nào năm 2025?', 'gold')
        result = normalize_obligations(request, (Obligation('a', 'relationship', ('MSN',), concept_id='associates', operation='list', relation_predicates=('HAS_ASSOCIATE',)),))
        self.assertTrue(any(i.requirements and 'semantic_concept_unassigned' in i.requirements.unresolved for i in result))

    def test_conflicting_existing_contract_is_rejected(self):
        raw = Obligation('sub', 'relationship', ('MSN',), concept_id='subsidiaries', relation_predicates=('HAS_SUBSIDIARY',),
            requirements=AnswerRequirements(required_concepts=('associates',), qualitative_concept='associates'))
        result = normalize_obligations(TurnRequest('MSN có công ty con nào năm 2025?', 'gold'), (raw,))
        self.assertIn('semantic_concept_conflict', result[0].requirements.unresolved)

    def test_concept_comparison_with_ambient_ticker_is_education(self):
        for ticker in (None, 'DGW'):
            request = TurnRequest('ROE là gì và khác ROA thế nào?', 'gold', ticker=ticker)
            raw = (Obligation('e1', 'education', concept_id='roe'), Obligation('e2', 'education', concept_id='roa'), Obligation('c', 'comparison', operation='comparison'))
            result = normalize_obligations(request, raw)
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0].kind, 'education')
            self.assertEqual(result, normalize_obligations(request, result))

    def test_numeric_comparison_is_not_education(self):
        request = TurnRequest('ROE và ROA của SSI năm 2025 chênh nhau bao nhiêu?', 'gold')
        result = normalize_obligations(request, (Obligation('c', 'comparison', ('SSI',), operation='difference'),))
        self.assertTrue(any(i.kind == 'comparison' for i in result))

    def test_education_handler_only_answers_assigned_topic(self):
        answer = default_education_resolver().answer('Giải thích ROE và ROA', 'vi', topic_ids=('roe',))
        self.assertEqual([c['topic_id'] for c in answer.claims], ['roe'])

    def test_comparison_without_entity_does_not_get_exact_coverage(self):
        obligation = Obligation('c', 'comparison', operation='comparison', requirements=AnswerRequirements(metric_keys=('roe', 'roa')))
        candidates = CoverageResolver().candidates(obligation)
        self.assertTrue(all(c.coverage != 'exact' for c in candidates))

    def test_unknown_probe_is_not_negative_coverage(self):
        candidate = CoverageResolver(document_probe=lambda _: None).candidates(Obligation('d', 'document_fact', ('SSI',)))[0]
        self.assertEqual(candidate.coverage, 'unknown')

    def test_mixed_education_does_not_become_an_extra_numeric_operand(self):
        request = TurnRequest('Giải thích ROE, rồi cho biết doanh thu thuần DGW năm 2025.', 'gold')
        raw = (Obligation('e', 'education', concept_id='roe'), Obligation('f', 'structured_fact', ('DGW',), concept_id='net_revenue', period='2025'))
        items = normalize_obligations(request, raw)
        self.assertEqual(next(i for i in items if i.obligation_id == 'f').requirements.metric_keys, ('net_revenue',))

    def test_qualitative_candidate_is_not_verified_complete_coverage(self):
        item = Obligation('s', 'document_fact', ('MSN',), concept_id='subsidiaries',
            requirements=AnswerRequirements(required_concepts=('subsidiaries',), qualitative_concept='subsidiaries'))
        candidate = CoverageResolver(document_probe=lambda _: True).candidates(item)[0]
        self.assertEqual(candidate.coverage, 'partial')

    def test_model_cannot_override_explicit_relation(self):
        item = Obligation('a', 'relationship', ('MSN',), concept_id='associates', relation_predicates=('HAS_ASSOCIATE',))
        result = normalize_obligations(TurnRequest('MSN có công ty con nào năm 2025?', 'gold'), (item,))
        self.assertIn('semantic_concept_conflict', result[0].requirements.unresolved)

    def test_unassigned_document_step_cannot_guess_one_of_multiple_targets(self):
        raw = Obligation('generic', 'document_fact', ('MSN',))
        result = normalize_obligations(TurnRequest('MSN có công ty con và công ty liên kết nào?', 'gold'), (raw,))
        item = next(i for i in result if i.obligation_id == 'generic')
        self.assertIsNone(item.requirements.qualitative_concept)
        self.assertIn('semantic_concept_unassigned', item.requirements.unresolved)

    def test_shareholder_intent_cannot_inherit_associate_predicate(self):
        raw = Obligation('holder', 'relationship', ('TCB',), concept_id='shareholder_structure',
            period='latest', operation='count', relation_predicates=('HAS_ASSOCIATE',))
        result = normalize_obligations(TurnRequest('Hiện có bao nhiêu công ty đang nắm giữ cổ phiếu TCB?', 'gold'), (raw,))
        self.assertIsNone(result[0].requirements.qualitative_concept)
        self.assertIn('shareholder_relation_unsupported', result[0].requirements.unresolved)

    def test_residual_analysis_is_stable_on_normalization_replay(self):
        raw = Obligation('subs', 'relationship', ('MSN',), concept_id='subsidiaries', relation_predicates=('HAS_SUBSIDIARY',))
        request = TurnRequest('Theo BCTC quý 1 năm 2026, MSN có công ty con nào đóng góp lớn vào kết quả kinh doanh?', 'gold')
        once = normalize_obligations(request, (raw,))
        self.assertEqual(once, normalize_obligations(request, once))

    def test_recorded_document_action_targets_become_separate_obligations(self):
        request = TurnRequest('Theo BCTC quý 1 năm 2026, MSN có công ty con và công ty liên kết nào đóng góp lớn vào kết quả kinh doanh?', 'gold')
        raw = Obligation('semantic-1', 'document_fact', ('MSN',), period='2026-03-31', operation='list',
            action_types=('subsidiaries', 'associates', 'contribution_analysis'), fetch_all=True)
        result = normalize_obligations(request, (raw,))
        self.assertEqual({i.concept_id for i in result if i.concept_id}, {'subsidiaries', 'associates'})
        self.assertTrue(any(i.obligation_id == 'unexecuted-analysis' for i in result))
        self.assertEqual(result, normalize_obligations(request, result))

    def test_action_target_repair_does_not_invent_unrequested_relation(self):
        raw = Obligation('d', 'document_fact', ('MSN',), operation='list', action_types=('subsidiaries',))
        result = normalize_obligations(TurnRequest('MSN có công ty liên kết nào?', 'gold'), (raw,))
        self.assertFalse(any(i.concept_id == 'subsidiaries' for i in result))

    def test_reader_uses_assigned_concept_with_competing_section(self):
        from ai_chat.tests_qualitative_documents import _Repo
        from ai_chat.application.qualitative_documents import ExtractiveDocumentAdapter
        from ai_chat.domain.contracts import AuthorizationContext
        content = ('## Danh sách công ty con\n| Tên công ty con | Tỷ lệ sở hữu |\n|---|---|\n| Công ty Con A | 100% |\n\n'
            '## Đầu tư vào các công ty liên kết\n| Công ty liên kết | Giá trị |\n|---|---|\n| Công ty Liên kết B | 200 |')
        for concept, name, excluded in [('subsidiaries', 'Công ty Con A', 'Công ty Liên kết B'), ('associates', 'Công ty Liên kết B', 'Công ty Con A')]:
            with self.subTest(concept=concept):
                answer = ExtractiveDocumentAdapter(_Repo(content), corpus_id='c').answer(
                    'ACB có công ty con và công ty liên kết nào năm 2025?', ticker='ACB', auth=AuthorizationContext('t', 'p'), concept_id=concept)
                self.assertTrue(answer.claims)
                self.assertIn(name, answer.text)
                self.assertNotIn(excluded, answer.text)

    def test_merge_removes_component_summaries_but_keeps_specific_gaps(self):
        from ai_chat.application.planned_execution import _merge
        from ai_chat.domain.contracts import Answer
        prefix = 'Yêu cầu mới được đáp ứng một phần; chưa đủ bằng chứng để kết luận toàn bộ.\n'
        result = _merge([
            Answer('partial', prefix + 'Bảng công ty con. Chưa đủ danh sách.', 'document_explanation'),
            Answer('partial', prefix + 'Bảng liên kết. Chưa đủ mức đóng góp.', 'document_explanation'),
        ])
        self.assertNotIn(prefix, result.text)
        self.assertIn('Chưa đủ danh sách.', result.text)
        self.assertIn('Chưa đủ mức đóng góp.', result.text)
