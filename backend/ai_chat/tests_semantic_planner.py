from __future__ import annotations

from types import SimpleNamespace

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings

from ai_chat.application.factory import _semantic_planner
from ai_chat.application.routing import AutomaticRoutePlanner, CoverageResolver
from ai_chat.application.semantic_planning import (
    SemanticPlanResult,
    SemanticPlannerUnavailable,
    SemanticPlanValidationError,
    validate_semantic_plan,
)
from ai_chat.application.service import ChatApplicationService
from ai_chat.domain.contracts import Answer, AuthorizationContext, Obligation, TurnRequest
from ai_chat.infrastructure.semantic_planner import OpenAICompatibleSemanticPlanner


class SemanticPlanValidationTests(SimpleTestCase):
    def test_normalizes_valid_plan_and_derives_evidence_policy(self):
        result = validate_semantic_plan(
            {
                "confidence": 0.91,
                "clarification": None,
                "obligations": [{
                    "kind": "relationship",
                    "entities": ["fpt"],
                    "concept_id": "board_members",
                    "period": "2025",
                    "operation": "complete_set",
                    "fetch_all": True,
                    "relation_predicates": ["HAS_BOARD_MEMBER"],
                }],
            },
            query_text="HĐQT FPT năm 2025 gồm những ai?",
            resolved_tickers=("FPT",),
            model="oc/deepseek-v4-flash-free",
        )
        obligation = result.obligations[0]
        self.assertEqual(obligation.obligation_id, "semantic-1")
        self.assertEqual(obligation.entities, ("FPT",))
        self.assertEqual(obligation.evidence_requirement, "any_authoritative")
        self.assertEqual(obligation.query_text, "HĐQT FPT năm 2025 gồm những ai?")

    def test_rejects_entity_not_resolved_by_deterministic_universe(self):
        with self.assertRaisesRegex(SemanticPlanValidationError, "unresolved_entity"):
            validate_semantic_plan(
                {
                    "confidence": 0.99,
                    "obligations": [{
                        "kind": "structured_fact",
                        "entities": ["FAKE"],
                        "concept_id": "revenue",
                        "operation": "lookup",
                    }],
                },
                query_text="Doanh thu FPT",
                resolved_tickers=("FPT",),
            )

    def test_rejects_route_and_unknown_operation(self):
        with self.assertRaisesRegex(SemanticPlanValidationError, "unsupported_operation"):
            validate_semantic_plan(
                {
                    "confidence": 0.9,
                    "route": "R4",
                    "obligations": [{
                        "kind": "structured_fact",
                        "entities": ["FPT"],
                        "operation": "call_r4",
                    }],
                },
                query_text="Doanh thu FPT",
                resolved_tickers=("FPT",),
            )


class OpenAICompatibleAdapterTests(SimpleTestCase):
    class _Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [{"message": {"content": (
                    '{"confidence":0.94,"clarification":null,"obligations":['
                    '{"kind":"structured_fact","entities":["FPT"],'
                    '"concept_id":"revenue","period":"2025",'
                    '"operation":"percentage_change"}]}'
                )}}],
                "usage": {"prompt_tokens": 121, "completion_tokens": 44},
            }

    class _Session:
        def __init__(self):
            self.call = None

        def post(self, url, **kwargs):
            self.call = (url, kwargs)
            return OpenAICompatibleAdapterTests._Response()

    class _EmptyResponse(_Response):
        def json(self):
            return {
                "choices": [{
                    "finish_reason": "length",
                    "message": {"content": "", "reasoning_content": "private"},
                }],
            }

    class _EmptySession:
        def post(self, url, **kwargs):
            return OpenAICompatibleAdapterTests._EmptyResponse()

    def test_calls_chat_completions_with_exact_model_and_bounded_input(self):
        session = self._Session()
        planner = OpenAICompatibleSemanticPlanner(
            base_url="https://gateway.example/v1/",
            api_key="secret-value",
            model="oc/deepseek-v4-flash-free",
            reasoning_effort="low",
            session=session,
        )
        result = planner.plan(
            TurnRequest(
                text="Doanh thu FPT năm 2025 tăng bao nhiêu phần trăm?",
                idempotency_key="semantic-adapter",
                context={"ticker": "FPT", "private_blob": "must-not-leave"},
            ),
            tickers=("FPT",),
        )
        url, kwargs = session.call
        self.assertEqual(url, "https://gateway.example/v1/chat/completions")
        self.assertEqual(kwargs["json"]["model"], "oc/deepseek-v4-flash-free")
        self.assertEqual(kwargs["json"]["response_format"], {"type": "json_object"})
        self.assertEqual(kwargs["json"]["reasoning_effort"], "low")
        self.assertEqual(kwargs["json"]["max_tokens"], 2048)
        self.assertNotIn("private_blob", str(kwargs["json"]))
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer secret-value")
        self.assertEqual(result.usage, {"input_tokens": 121, "output_tokens": 44})

    def test_empty_content_reports_safe_finish_reason_without_model_output(self):
        planner = OpenAICompatibleSemanticPlanner(
            base_url="https://gateway.example/v1",
            api_key="secret-value",
            model="glm-5.3-flash",
            session=self._EmptySession(),
        )
        with self.assertRaisesRegex(SemanticPlannerUnavailable, "empty_content_length"):
            planner.plan(
                TurnRequest(text="HĐQT FPT?", idempotency_key="empty"),
                tickers=("FPT",),
            )


class _Financial:
    ticker_universe = {"FPT", "ACB"}

    def resolve_metric_keys(self, text):
        return [], []

    def fetch_facts(self, ticker, metric_keys, as_of):
        return {"facts": [], "missing_metrics": metric_keys}


class _Executor:
    def __init__(self):
        self._financial = _Financial()
        self.plan = None

    def execute(self, request, auth, *, execution_plan=None):
        self.plan = execution_plan
        capability = execution_plan.steps[0].capability_id if execution_plan else "financial_fact"
        return Answer("insufficient", "test", capability or "financial_fact")


class _Repository:
    def mark_running(self, turn):
        turn.status = "running"
        return turn, True

    def conversation_context(self, turn):
        return {}

    def request_cancel(self, turn):
        return turn

    def publish(self, turn, answer):
        turn.answer = answer
        return turn

    def fail(self, turn, code, detail, **kwargs):
        turn.failure = (code, detail)
        return turn


class _Planner:
    provider = "openai_compatible"
    model = "oc/deepseek-v4-flash-free"

    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = 0

    def plan(self, request, *, tickers):
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


class SemanticPlannerServiceTests(SimpleTestCase):
    @staticmethod
    def _turn(*, capability_id=None):
        return SimpleNamespace(
            Status=SimpleNamespace(
                COMPLETED="completed",
                FAILED="failed",
                CANCELLED="cancelled",
                CANCEL_REQUESTED="cancel_requested",
            ),
            status="queued",
            request_payload={"capability_id": capability_id} if capability_id else {},
            input_text="Hội đồng quản trị FPT gồm những ai?",
            idempotency_key="semantic-service",
            conversation_id="conversation",
        )

    @staticmethod
    def _result(confidence=0.95):
        return SemanticPlanResult(
            obligations=(Obligation(
                "semantic-1",
                "relationship",
                ("FPT",),
                concept_id="board_members",
                operation="complete_set",
                relation_predicates=("HAS_BOARD_MEMBER",),
                query_text="Hội đồng quản trị FPT gồm những ai?",
            ),),
            confidence=confidence,
            model="oc/deepseek-v4-flash-free",
            usage={"input_tokens": 100, "output_tokens": 30},
        )

    def test_primary_uses_obligations_but_code_selects_route(self):
        semantic = _Planner(self._result())
        executor = _Executor()
        service = ChatApplicationService(
            _Repository(), executor,
            semantic_planner=semantic,
            semantic_planner_mode="primary",
        )
        turn = service.run(AuthorizationContext("tenant", "principal"), self._turn())
        self.assertEqual(executor.plan.obligations[0].kind, "relationship")
        self.assertEqual(executor.plan.steps[0].route_id, "R3")
        self.assertEqual(turn.answer.routing_metadata["semantic_planner"]["status"], "selected")

    def test_shadow_records_plan_but_keeps_deterministic_routing(self):
        semantic = _Planner(self._result())
        executor = _Executor()
        service = ChatApplicationService(
            _Repository(), executor,
            semantic_planner=semantic,
            semantic_planner_mode="shadow",
        )
        turn = service.run(AuthorizationContext("tenant", "principal"), self._turn())
        self.assertEqual(turn.answer.routing_metadata["semantic_planner"]["status"], "shadow")
        self.assertEqual(executor.plan.obligations[0].obligation_id, "relationship-1")

    def test_low_confidence_and_provider_error_fall_back(self):
        for semantic in (_Planner(self._result(0.2)), _Planner(error=TimeoutError())):
            executor = _Executor()
            service = ChatApplicationService(
                _Repository(), executor,
                semantic_planner=semantic,
                semantic_planner_mode="primary",
            )
            turn = service.run(AuthorizationContext("tenant", "principal"), self._turn())
            self.assertEqual(executor.plan.obligations[0].obligation_id, "relationship-1")
            self.assertIn(
                turn.answer.routing_metadata["semantic_planner"]["status"],
                {"fallback_low_confidence", "fallback_error"},
            )
            if semantic.error:
                # Provider diagnostics stay in routing metadata. The final
                # answer is a deterministic user-facing notice without
                # internal fallback narration.
                self.assertIn("chưa thực hiện kiểm tra nguồn", turn.answer.text.lower())
                self.assertNotIn("dùng luồng dự phòng", turn.answer.text)
                self.assertEqual(
                    turn.answer.routing_metadata["semantic_planner"]["error_type"],
                    "TimeoutError",
                )
                self.assertIn(
                    "discovery_not_run",
                    turn.answer.routing_metadata["answer_authority"]["residual_reasons"],
                )

    def test_explicit_capability_never_calls_semantic_planner(self):
        semantic = _Planner(error=AssertionError("must not be called"))
        executor = _Executor()
        service = ChatApplicationService(
            _Repository(), executor,
            semantic_planner=semantic,
            semantic_planner_mode="primary",
        )
        turn = service.run(
            AuthorizationContext("tenant", "principal"),
            self._turn(capability_id="relationship_graph"),
        )
        self.assertEqual(semantic.calls, 0)
        self.assertEqual(
            turn.answer.routing_metadata["semantic_planner"]["status"],
            "bypassed_explicit",
        )


class SemanticPlannerFactoryTests(SimpleTestCase):
    @override_settings(AI_CHAT_SEMANTIC_PLANNER_ENABLED=False)
    def test_disabled_does_not_require_or_reuse_trading_agent_settings(self):
        planner, mode, confidence = _semantic_planner()
        self.assertIsNone(planner)
        self.assertEqual((mode, confidence), ("shadow", 0.75))

    @override_settings(
        AI_CHAT_SEMANTIC_PLANNER_ENABLED=True,
        AI_CHAT_SEMANTIC_PLANNER_MODE="primary",
        AI_CHAT_SEMANTIC_PLANNER_BASE_URL="",
        AI_CHAT_SEMANTIC_PLANNER_API_KEY="",
        AI_CHAT_SEMANTIC_PLANNER_MODEL="",
        AI_LLM_BACKEND_URL="https://trading-agent.example/v1",
        OPENAI_COMPATIBLE_API_KEY="trading-agent-secret",
    )
    def test_enabled_never_falls_back_to_trading_agent_credentials(self):
        with self.assertRaises(ImproperlyConfigured):
            _semantic_planner()
