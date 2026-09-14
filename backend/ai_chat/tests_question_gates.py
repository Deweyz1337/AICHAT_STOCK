from django.test import SimpleTestCase
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.application.answer_validation import validate_answer_obligations, _requirement_gap_text
from ai_chat.domain.contracts import TurnRequest, Obligation, Answer


class QuestionGateDiagnosticsTests(SimpleTestCase):
    def test_shareholder_count_cannot_use_associate_relation_even_at_fixed_period(self):
        request = TurnRequest('Có bao nhiêu công ty nắm giữ cổ phiếu TCB năm 2025?', 'test')
        obligations = normalize_obligations(request, (Obligation('owners', 'relationship', ('TCB',),
            concept_id='shareholders', period='2025', operation='count', relation_predicates=('HAS_ASSOCIATE',)),))
        self.assertIn('shareholder_relation_unsupported', obligations[0].requirements.unresolved)
        answer = validate_answer_obligations(request, Answer('insufficient', 'old text', 'relationship_graph',
            degradation='obligations_incomplete'), obligations=obligations)
        self.assertEqual(answer.degradation, 'requirements_unresolved')
        self.assertIn('cổ đông', answer.text)

    def test_actual_associate_question_remains_distinct(self):
        obligations = normalize_obligations(TurnRequest('TCB có công ty liên kết nào năm 2025?', 'test'), (
            Obligation('associates', 'relationship', ('TCB',), concept_id='associates',
                period='2025', operation='list', relation_predicates=('HAS_ASSOCIATE',)),))
        self.assertNotIn('shareholder_relation_unsupported', obligations[0].requirements.unresolved)

    def test_latest_explanation_does_not_invent_a_year_mentioned_by_user(self):
        text = _requirement_gap_text(('latest_period_unverified',))
        self.assertNotIn('năm được nhắc', text)
        self.assertIn('kho tài liệu', text)

    def test_metric_and_execution_errors_are_not_described_as_missing_sources(self):
        text = _requirement_gap_text(('semantic_metric_conflict', 'operation_unrecognized'))
        self.assertIn('chưa khớp', text)
        self.assertIn('luồng thực thi', text)
        self.assertNotIn('Chưa thống nhất được các ràng buộc', text)
