"""Focused guards for unsupported issuer deposits at a named bank.

The request classifier is deliberately narrower than the existing customer
deposit metric: customer/investor liabilities remain eligible, while a bank
location relation is converted into a typed limitation before routing.
"""

from __future__ import annotations

from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase

from ai_chat.application.answer_composition import compose_answer
from ai_chat.application.answer_validation import reconcile_answer_obligations
from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.financial_document_discovery import (
    DEPOSIT_AT_BANK_UNSUPPORTED_REASON,
    DEPOSIT_REQUEST_ASSET_AT_BANK,
    DEPOSIT_REQUEST_CUSTOMER_LIABILITY,
    classify_deposit_request,
)
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.application.service import ChatApplicationService
from ai_chat.domain.contracts import (
    Answer,
    AnswerRequirements,
    AuthorizationContext,
    Obligation,
    TurnRequest,
)
from ai_chat.infrastructure.repository import ChatTurnRepository


Q518 = "Tại ngày 31/03/2026, VHM có khoản tiền gửi nào tại MBB không?"


def _wrong_associate_plan(text: str = Q518) -> tuple[Obligation, ...]:
    return (
        Obligation(
            "semantic-1",
            "relationship",
            ("VHM", "MBB"),
            relation_predicates=("HAS_ASSOCIATE",),
            query_text=text,
        ),
    )


class DepositTopicGuardTests(SimpleTestCase):
    def test_classifier_only_stops_bank_location_deposits(self):
        for text in (
            Q518,
            "Tại ngày 31/03/2026, VHM có khoản tiền gửi nào tại mbb không?",
            "TẠI NGÀY 31/03/2026, VHM CÓ KHOẢN TIỀN GỬI NÀO TẠI MBB KHÔNG?",
            "VHM có khoản tiền gửi nào tại ngân hàng MBB không?",
        ):
            with self.subTest(text=text):
                self.assertEqual(classify_deposit_request(text), DEPOSIT_REQUEST_ASSET_AT_BANK)

        for text in (
            "Tiền gửi của nhà đầu tư tại SSI là bao nhiêu?",
            "Tiền gửi khách hàng của ngân hàng năm 2025 là bao nhiêu?",
        ):
            with self.subTest(text=text):
                self.assertEqual(classify_deposit_request(text), DEPOSIT_REQUEST_CUSTOMER_LIABILITY)

        self.assertIsNone(classify_deposit_request("Tiền gửi là gì?"))

    def test_wrong_associate_plan_becomes_deposit_specific_limitation(self):
        obligations = normalize_obligations(
            TurnRequest(Q518, "deposit-normalize"),
            _wrong_associate_plan(),
        )

        self.assertEqual(len(obligations), 1)
        obligation = obligations[0]
        self.assertEqual(obligation.kind, "document_fact")
        self.assertEqual(obligation.concept_id, None)
        self.assertEqual(obligation.requirements.required_concepts, (DEPOSIT_REQUEST_ASSET_AT_BANK,))
        self.assertEqual(obligation.requirements.unresolved, (DEPOSIT_AT_BANK_UNSUPPORTED_REASON,))
        self.assertEqual(obligation.relation_predicates, ())
        self.assertEqual(obligation.requirements.metric_keys, ())

    def test_cash_and_customer_deposits_surrogates_are_removed(self):
        for concept in ("cash_and_equivalents", "customer_deposits"):
            with self.subTest(concept=concept):
                raw = (
                    Obligation(
                        f"surrogate-{concept}",
                        "structured_fact",
                        ("VHM", "MBB"),
                        concept_id=concept,
                        query_text=Q518,
                    ),
                )
                obligations = normalize_obligations(TurnRequest(Q518, f"deposit-{concept}"), raw)

                self.assertEqual(len(obligations), 1)
                self.assertEqual(obligations[0].concept_id, None)
                self.assertEqual(
                    obligations[0].requirements.required_concepts,
                    (DEPOSIT_REQUEST_ASSET_AT_BANK,),
                )
                self.assertEqual(
                    obligations[0].requirements.unresolved,
                    (DEPOSIT_AT_BANK_UNSUPPORTED_REASON,),
                )

    def test_explicit_associates_goal_survives_alongside_deposit_limitation(self):
        text = "VHM có công ty liên kết nào và khoản tiền gửi tại MBB không?"
        raw = (
            Obligation(
                "associates",
                "relationship",
                ("VHM",),
                concept_id="associates",
                operation="list",
                relation_predicates=("HAS_ASSOCIATE",),
                query_text=text,
            ),
        )

        obligations = normalize_obligations(TurnRequest(text, "deposit-mixed"), raw)

        self.assertEqual(len(obligations), 2)
        associates = next(item for item in obligations if item.concept_id == "associates")
        blocked = next(item for item in obligations if DEPOSIT_AT_BANK_UNSUPPORTED_REASON in item.requirements.unresolved)
        self.assertEqual(associates.kind, "relationship")
        self.assertEqual(associates.relation_predicates, ("HAS_ASSOCIATE",))
        self.assertEqual(blocked.requirements.required_concepts, (DEPOSIT_REQUEST_ASSET_AT_BANK,))

    def test_customer_deposit_liability_metric_is_not_blanket_blocked(self):
        text = "Tiền gửi khách hàng của ngân hàng năm 2025 là bao nhiêu?"
        raw = (
            Obligation(
                "deposits",
                "structured_fact",
                ("SSI",),
                concept_id="customer_deposits",
                period="2025",
                query_text=text,
            ),
        )

        obligations = normalize_obligations(TurnRequest(text, "deposit-liability"), raw)

        self.assertEqual(len(obligations), 1)
        self.assertEqual(obligations[0].concept_id, "customer_deposits")
        self.assertIn("customer_deposits", obligations[0].requirements.metric_keys)
        self.assertNotIn(DEPOSIT_AT_BANK_UNSUPPORTED_REASON, obligations[0].requirements.unresolved)

    def test_composed_limitation_does_not_replay_associates_text(self):
        request = TurnRequest(Q518, "deposit-compose")
        obligations = normalize_obligations(request, _wrong_associate_plan())
        answer = Answer(
            "insufficient",
            "Chưa có kết quả đã kiểm chứng cho một phần yêu cầu.",
            "document_explanation",
            routing_metadata={
                "obligation_results": ({
                    "obligation_id": obligations[0].obligation_id,
                    "status": "insufficient",
                    "reason": DEPOSIT_AT_BANK_UNSUPPORTED_REASON,
                    "route_id": "R2",
                },),
            },
        )

        rendered = compose_answer(
            reconcile_answer_obligations(answer, obligations),
            obligations,
            locale="vi",
        )

        self.assertIn("chưa hỗ trợ xác minh", rendered.text.lower())
        self.assertNotIn("công ty liên kết", rendered.text.lower())
        self.assertNotIn("tiền và tương đương tiền", rendered.text.lower())


class _NoopFinancial:
    ticker_universe = ("VHM", "MBB")

    def __init__(self):
        self.calls = []

    def fetch_facts(self, ticker, metric_keys, as_of, **kwargs):
        self.calls.append((ticker, metric_keys, as_of, kwargs))
        return {"facts": [], "missing_metrics": metric_keys}


class _WrongAssociatePlanner:
    provider = "fixture"
    model = "wrong-associate-fixture"

    def plan(self, request, *, tickers):
        return SimpleNamespace(
            confidence=0.99,
            usage={},
            clarification=None,
            obligations=_wrong_associate_plan(request.text),
        )


class _UnavailablePlanner:
    provider = "fixture"
    model = "unavailable-fixture"

    def plan(self, request, *, tickers):
        raise RuntimeError("planner unavailable")


class DepositTopicServiceTests(TestCase):
    def test_service_does_not_publish_injected_associates_plan(self):
        financial = _NoopFinancial()
        service = ChatApplicationService(
            ChatTurnRepository(),
            DeterministicExecutor(financial),
            semantic_planner=_WrongAssociatePlanner(),
            semantic_planner_mode="primary",
        )
        auth = AuthorizationContext("public", "deposit-service", service_plan="internal", locale="vi")
        turn, _ = service.admit(
            auth,
            TurnRequest(Q518, "deposit-service-e2e", ticker="VHM", locale="vi"),
        )

        service.run(auth, turn)
        turn.refresh_from_db()

        self.assertEqual(turn.status, "completed", turn.error_code)
        self.assertNotIn("công ty liên kết", turn.answer_text.lower())
        self.assertIn("chưa hỗ trợ xác minh", turn.answer_text.lower())
        self.assertEqual(turn.answer_payload["state"], "insufficient")
        self.assertEqual(financial.calls, [])
        self.assertEqual(
            turn.answer_payload["routing"]["obligation_results"][0]["reason"],
            DEPOSIT_AT_BANK_UNSUPPORTED_REASON,
        )

    def test_service_planner_failure_uses_the_same_deposit_guard(self):
        financial = _NoopFinancial()
        service = ChatApplicationService(
            ChatTurnRepository(),
            DeterministicExecutor(financial),
            semantic_planner=_UnavailablePlanner(),
            semantic_planner_mode="primary",
        )
        auth = AuthorizationContext("public", "deposit-planner-failure", service_plan="internal", locale="vi")
        turn, _ = service.admit(
            auth,
            TurnRequest(Q518, "deposit-planner-failure-e2e", ticker="VHM", locale="vi"),
        )

        service.run(auth, turn)
        turn.refresh_from_db()

        self.assertEqual(turn.status, "completed", turn.error_code)
        self.assertEqual(turn.answer_payload["state"], "insufficient")
        self.assertIn("chưa hỗ trợ xác minh", turn.answer_text.lower())
        self.assertNotIn("công ty liên kết", turn.answer_text.lower())
        self.assertEqual(
            turn.answer_payload["routing"]["semantic_planner"]["status"],
            "fallback_error",
        )
        self.assertEqual(financial.calls, [])
