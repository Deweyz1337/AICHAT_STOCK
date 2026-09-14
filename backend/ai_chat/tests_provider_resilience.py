import json
from unittest.mock import Mock, patch
import requests
from django.test import SimpleTestCase
from ai_chat.application.semantic_planning import validate_semantic_plan, SemanticPlanValidationError, SemanticPlannerUnavailable
from ai_chat.infrastructure.semantic_planner import OpenAICompatibleSemanticPlanner
from ai_chat.domain.contracts import TurnRequest

def response(status, body=None, retry='0'):
    r=requests.Response();r.status_code=status;r._content=json.dumps(body or {}).encode();r.headers['Retry-After']=retry
    r.close=Mock()
    return r

class ProviderResilienceTests(SimpleTestCase):
    def planner(self, replies):
        session=Mock();session.post.side_effect=replies
        return OpenAICompatibleSemanticPlanner(base_url='https://example.invalid/v1',api_key='test',model='test',session=session),session

    def test_clarification_discards_unexecutable_placeholders(self):
        result=validate_semantic_plan({'confidence':0.4,'clarification':'A và B là công ty nào?','obligations':[{'entities':['A','B']}]},query_text='So sánh A và B',resolved_tickers=())
        self.assertEqual(result.obligations,())
        self.assertTrue(result.clarification)

    def test_invalid_clarification_still_rejected(self):
        with self.assertRaisesRegex(SemanticPlanValidationError,'invalid_clarification'):
            validate_semantic_plan({'confidence':0.4,'clarification':{}},query_text='?',resolved_tickers=())

    @patch('ai_chat.infrastructure.semantic_planner.time.sleep')
    def test_retry_transient_error_once_with_remaining_budget(self,sleep):
        first,second=response(503),response(200)
        p,s=self.planner([first,second])
        with patch('ai_chat.infrastructure.semantic_planner.time.monotonic',side_effect=[0,2,2]):
            self.assertIs(p._post_completion('url',timeout=30),second)
        self.assertEqual(s.post.call_count,2)
        self.assertEqual(s.post.call_args.kwargs['timeout'],28)
        first.close.assert_called_once()

    def test_quota_auth_long_retry_and_expired_budget_do_not_retry(self):
        for r in [response(429,{'error':{'code':'insufficient_quota'}}),response(401),response(429,retry='60'),response(503,retry='Fri, 12 Sep 2026 12:00:00 GMT')]:
            p,s=self.planner([r]);self.assertIs(p._post_completion('url',timeout=30),r);self.assertEqual(s.post.call_count,1)
        p,s=self.planner([response(503)])
        with patch('ai_chat.infrastructure.semantic_planner.time.monotonic',side_effect=[0,30]):
            p._post_completion('url',timeout=30)
        self.assertEqual(s.post.call_count,1)

    @patch('ai_chat.infrastructure.semantic_planner.time.sleep')
    def test_second_failure_exits_without_loop(self,sleep):
        p,s=self.planner([response(503),response(503)])
        with self.assertRaisesRegex(SemanticPlannerUnavailable,'http_503'):
            p.plan(TurnRequest(text='?',idempotency_key='retry-test'),tickers=())
        self.assertEqual(s.post.call_count,2)

    def test_timeout_does_not_double_wait_budget(self):
        p,s=self.planner([requests.Timeout()])
        with self.assertRaisesRegex(SemanticPlannerUnavailable,'request_timeout'):
            p.plan(TurnRequest(text='?',idempotency_key='timeout-test'),tickers=())
        self.assertEqual(s.post.call_count,1)

    @patch('ai_chat.infrastructure.semantic_planner.time.sleep')
    def test_attempt_diagnostics_preserve_retry_and_error(self, sleep):
        p, _ = self.planner([response(503), response(200)])
        attempts = []
        with patch('ai_chat.infrastructure.semantic_planner.time.perf_counter', side_effect=[1, 1.25, 2, 2.5]):
            p._post_completion('url', timeout=30, attempts=attempts)
        self.assertEqual(attempts, [
            {'attempt': 1, 'http_status': 503, 'elapsed_ms': 250},
            {'attempt': 2, 'http_status': 200, 'elapsed_ms': 500},
        ])
        p, _ = self.planner([requests.Timeout()])
        attempts = []
        with self.assertRaises(requests.Timeout):
            p._post_completion('url', timeout=30, attempts=attempts)
        self.assertEqual(attempts[0]['error_type'], 'Timeout')
        self.assertNotIn('url', attempts[0])
