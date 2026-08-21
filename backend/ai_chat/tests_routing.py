from django.test import SimpleTestCase

from ai_chat.application.routing import automatic_route_planner
from ai_chat.domain.contracts import TurnRequest


class AutomaticRoutePlannerTests(SimpleTestCase):
    @staticmethod
    def route(text, *, capability_id=None, has_ticker=False):
        return automatic_route_planner.plan(
            TurnRequest(
                text=text,
                idempotency_key="route-test",
                capability_id=capability_id,
            ),
            has_ticker=has_ticker,
        )

    def test_financial_concept_stays_on_r1(self):
        decision = self.route("P/E là gì?")
        self.assertEqual(decision.route_id, "R1")
        self.assertEqual(decision.mode, "automatic")

    def test_document_obligation_with_ticker_routes_to_r2(self):
        decision = self.route(
            "Tiền mặt VNM trong BCTC quý 1/2026 là bao nhiêu?",
            has_ticker=True,
        )
        self.assertEqual(decision.route_id, "R2")
        self.assertEqual(decision.capability_id, "document_explanation")
        self.assertFalse(decision.requires_ticker)

    def test_document_without_ticker_routes_to_r2_clarification(self):
        decision = self.route("Giải thích thuyết minh BCTC này")
        self.assertEqual(decision.route_id, "R2")
        self.assertTrue(decision.requires_ticker)

    def test_explicit_capability_is_an_override(self):
        r2 = self.route(
            "Tra cứu khoản mục này",
            capability_id="document_explanation",
            has_ticker=True,
        )
        r4 = self.route(
            "Nghiên cứu triển vọng",
            capability_id="directional_outlook",
        )
        self.assertEqual((r2.route_id, r2.mode), ("R2", "explicit"))
        self.assertEqual((r4.route_id, r4.mode), ("R4", "explicit"))
