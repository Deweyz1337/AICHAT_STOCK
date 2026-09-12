"""Regression at the service boundary for observed browser source requests."""
from django.test import TestCase, SimpleTestCase
from ai_chat.application.evidence_followup import answer_evidence_followup, is_evidence_followup
from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.service import ChatApplicationService
from ai_chat.domain.contracts import AuthorizationContext, TurnRequest
from ai_chat.infrastructure.repository import ChatTurnRepository
from ai_chat.tests_request_pipeline import _Financial, _Document


class ProvenanceIntentTests(SimpleTestCase):
    def test_new_requests_with_sources_do_not_use_previous_ledger(self):
        questions = (
            'Tiền và các khoản tương đương tiền của VNM tại ngày 31/12/2025 theo BCTC hợp nhất là bao nhiêu? Trả số gốc, đơn vị và nguồn.',
            'Trong năm 2025, doanh thu thuần của DGW theo BCTC hợp nhất là bao nhiêu? Trả riêng từng số kèm nguồn.',
            'Tại ngày 31/12/2025, Hội đồng quản trị FPT có những thành viên nào và tổng cộng bao nhiêu người? Dẫn nguồn cho danh sách.',
        )
        for question in questions:
            with self.subTest(question=question):
                self.assertFalse(is_evidence_followup(question))
                self.assertIsNone(answer_evidence_followup(question, {'intent_context':{'ticker':'VNM'}, 'evidence':[]}))

    def test_real_provenance_followup_after_missing_answer_remains_safe(self):
        answer = answer_evidence_followup('Số đó lấy từ nguồn nào?', {'evidence':[]})
        self.assertEqual(answer.degradation, 'previous_turn_evidence_unavailable')
        self.assertFalse(answer.claims)


class ProvenanceServiceTests(TestCase):
    def test_current_request_with_sources_executes_even_with_old_evidence(self):
        auth = AuthorizationContext('public','source-regression','internal')
        repository = ChatTurnRepository()
        document = _Document()
        service = ChatApplicationService(repository, DeterministicExecutor(_Financial(), document_repository=document))
        def run(text, key, conversation_id=None):
            turn, _ = service.admit(auth, TurnRequest(text,key,conversation_id=conversation_id))
            service.run(auth,turn)
            turn.refresh_from_db()
            return turn
        first = run('Tổng tài sản VCB tại ngày 31/12/2025 theo BCTC hợp nhất là bao nhiêu? Kèm nguồn.', 'source-new')
        self.assertEqual(first.answer_payload['state'],'full')
        self.assertTrue(first.answer_payload['claims'])
        second = run('Tổng tài sản ACB tại ngày 31/12/2025 theo BCTC hợp nhất là bao nhiêu? Kèm nguồn.', 'source-other', str(first.conversation_id))
        self.assertEqual(second.answer_payload['state'],'full')
        self.assertTrue(all(claim['ticker']=='ACB' for claim in second.answer_payload['claims']))
        third = run('Nguồn ở đâu?', 'source-real', str(second.conversation_id))
        self.assertEqual(third.answer_payload['claims'][0]['output_type'],'provenance_followup')
        self.assertIn('Nguồn đã dùng',third.answer_text)
