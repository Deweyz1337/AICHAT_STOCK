from __future__ import annotations

import json
from datetime import date

from django.test import SimpleTestCase, TestCase

from ai_chat.application.intent_state import build_intent_context, resolve_conversation_request, sanitize_intent_context
from ai_chat.domain.contracts import Answer, AnswerRequirements, AuthorizationContext, Obligation, TurnRequest
from ai_chat.infrastructure.repository import ChatTurnRepository, ConversationNotFound, InvalidTurnTransition
from ai_chat.infrastructure.semantic_planner import OpenAICompatibleSemanticPlanner
from ai_chat.models import ChatEvidence, ChatTurn


def initial_intent(*, ticker="DGW", text=None):
    request = resolve_conversation_request(TurnRequest(
        text=text or f"Doanh thu thuần hợp nhất của {ticker} quý III/2025 là bao nhiêu?",
        ticker=ticker,
        idempotency_key="initial",
        known_as_of="2026-09-12",
    ))
    return build_intent_context(request, (
        Obligation("revenue", "document_fact", (ticker,), requirements=AnswerRequirements(
            metric_keys=("net_revenue",), requested_period=date(2025, 9, 30),
            requested_scope="consolidated", operation="lookup",
        )),
    ), source_turn_id="initial-turn")


class IntentResolutionTests(SimpleTestCase):
    def follow(self, intent, text, ticker=None, resolved_tickers=()):
        return resolve_conversation_request(TurnRequest(
            text=text, idempotency_key="next", ticker=ticker,
            context={"ticker": intent.get("ticker"), "intent_context": intent},
        ), resolved_tickers=resolved_tickers)

    def test_real_failed_answer_chain_preserves_request_and_applies_each_change(self):
        intent = initial_intent()
        cases = (
            ("Còn lũy kế 9 tháng thì sao?", None, "DGW", "consolidated", "year_to_date"),
            ("Đổi sang PNJ.", "PNJ", "PNJ", "consolidated", "year_to_date"),
            ("Dùng báo cáo riêng thay cho hợp nhất.", None, "PNJ", "separate", "year_to_date"),
            ("Quy đổi kết quả đó sang triệu đồng và cho tôi số gốc cùng đơn vị trước quy đổi.", None, "PNJ", "separate", "year_to_date"),
        )
        for question, ticker, expected_ticker, scope, basis in cases:
            with self.subTest(question=question):
                request = self.follow(intent, question, ticker=ticker, resolved_tickers=(ticker,) if ticker else ())
                intent = build_intent_context(request)
                self.assertEqual(request.text, question)
                self.assertEqual(intent["ticker"], expected_ticker)
                self.assertEqual(intent["scope"], scope)
                self.assertEqual(intent["metric_keys"], ["net_revenue"])
                self.assertEqual(intent["period"], "2025-09-30")
                self.assertEqual(intent["period_basis"], basis)
                self.assertIn("lũy kế 9 tháng năm 2025", intent["query_text"])
                self.assertNotIn("quý III", intent["query_text"])
                self.assertEqual(intent["known_as_of"], "2026-09-12")
        self.assertEqual(intent["unit"], "triệu đồng")
        self.assertIn("số gốc cùng đơn vị", intent["query_text"])
        self.assertNotIn("value", intent)

    def test_return_to_original_references_earliest_request_not_latest_delta(self):
        original = initial_intent(ticker="VCB", text="Doanh thu thuần hợp nhất của VCB tại 30/09/2025 là bao nhiêu?")
        bid = self.follow(original, "Của BID thì sao?", resolved_tickers=("BID",))
        self.assertEqual(bid.ticker, "BID")
        changed = self.follow(build_intent_context(bid), "Dùng báo cáo riêng thay cho hợp nhất.")
        restored = self.follow(build_intent_context(changed), "Quay lại VCB, đúng ngày và loại báo cáo ban đầu.", ticker="BID", resolved_tickers=("VCB",))
        restored_intent = restored.context["intent_context"]
        self.assertEqual(restored.ticker, "VCB")
        self.assertEqual(restored_intent["scope"], "consolidated")
        self.assertEqual(restored_intent["period"], "2025-09-30")
        self.assertEqual(restored_intent["query_text"], original["query_text"])

    def test_explicit_period_and_scope_override_without_retaining_old_filters(self):
        request = self.follow(initial_intent(), "Đổi sang báo cáo riêng năm 2024.")
        intent = request.context["intent_context"]
        self.assertEqual(intent["scope"], "separate")
        self.assertEqual(intent["period"], "2024-12-31")
        self.assertIn("năm 2024", intent["query_text"])
        self.assertNotIn("2025", intent["query_text"])
        self.assertNotIn("hợp nhất", intent["query_text"])

    def test_new_question_does_not_inherit_old_metric_scope_or_operation(self):
        request = self.follow(initial_intent(), "ROE của ACB năm 2024 là bao nhiêu?", ticker="ACB")
        intent = request.context["intent_context"]
        self.assertEqual(intent["query_text"], request.text)
        self.assertNotIn("metric_keys", intent)
        self.assertNotIn("scope", intent)
        self.assertNotIn("operation", intent)

    def test_quarter_edit_inherits_year_and_clears_obsolete_period_constraints(self):
        previous = {**initial_intent(), "periods": ["2024-12-31", "2025-09-30"], "period_from": "2024-01-01", "period_to": "2025-09-30", "period_kind": "duration"}
        request = self.follow(previous, "Còn quý II thì sao?")
        intent = request.context["intent_context"]
        self.assertEqual(intent["period"], "2025-06-30")
        self.assertIn("quý II năm 2025", intent["query_text"])
        for key in ("periods", "period_from", "period_to", "period_kind"):
            self.assertNotIn(key, intent)

    def test_unsupported_change_does_not_silently_repeat_previous_question(self):
        for question in ("Đổi sang lợi nhuận.", "Đổi sang ROE.", "Doi sang doanh thu", "doi sang loi nhuan", "DOI SANG DOANH THU", "Doi sang LOI NHUAN"):
            with self.subTest(question=question):
                request = self.follow(initial_intent(ticker="FPT"), question, ticker="FPT")
                self.assertEqual(request.context["resolved_query_text"], question)
                self.assertFalse(request.context["intent_followup_resolved"])
                self.assertIn("previous_intent_context", request.context)
                self.assertEqual(request.ticker, "FPT")
                self.assertNotIn("metric_keys", request.context["intent_context"])

    def test_entity_edits_require_upstream_resolution_instead_of_ticker_shaped_words(self):
        original = initial_intent(ticker="FPT")
        unresolved = self.follow(original, "Đổi sang ACB", ticker="FPT")
        self.assertEqual(unresolved.context["resolved_query_text"], "Đổi sang ACB")
        self.assertEqual(unresolved.ticker, "FPT")
        for text in ("Đổi sang ACB", "doi sang acb", "DOI SANG AcB"):
            with self.subTest(text=text):
                request = self.follow(original, text, ticker="FPT", resolved_tickers=("ACB",))
                self.assertEqual(request.ticker, "ACB")
                self.assertEqual(request.context["intent_context"]["metric_keys"], ["net_revenue"])
                self.assertIn("ACB", request.context["resolved_query_text"])

    def test_new_entity_and_new_metric_are_left_for_planner_together(self):
        for text in ("Đổi sang doanh thu của ACB", "Doi sang loi nhuan cua ACB", "Đổi sang ACB và lợi nhuận", "DOI SANG ACB VA LOI NHUAN"):
            with self.subTest(text=text):
                request = self.follow(initial_intent(ticker="FPT"), text, ticker="ACB", resolved_tickers=("ACB",))
                self.assertEqual(request.context["resolved_query_text"], text)
                self.assertFalse(request.context["intent_followup_resolved"])
                self.assertEqual(request.ticker, "ACB")
                self.assertNotIn("metric_keys", request.context["intent_context"])

    def test_resolved_entity_can_be_combined_with_explicit_scope_and_period(self):
        request = self.follow(initial_intent(ticker="FPT"), "Đổi sang ACB theo báo cáo riêng năm 2024", ticker="ACB", resolved_tickers=("ACB",))
        self.assertTrue(request.context["intent_followup_resolved"])
        self.assertEqual(request.context["intent_context"]["scope"], "separate")
        self.assertEqual(request.context["intent_context"]["period"], "2024-12-31")

    def test_multiple_periods_and_normalized_constraints_survive_snapshot(self):
        request = TurnRequest(text="So sánh doanh thu FPT năm 2024 và 2025", ticker="FPT", idempotency_key="periods")
        intent = build_intent_context(request, (Obligation("two-periods", "comparison", requirements=AnswerRequirements(
            metric_keys=("net_revenue",), requested_periods=(date(2024, 12, 31), date(2025, 12, 31)),
            requested_period_from=date(2024, 1, 1), requested_period_to=date(2025, 12, 31),
            operation="comparison", period_kind="annual", requested_unit="triệu đồng",
        )),))
        self.assertEqual(intent["periods"], ["2024-12-31", "2025-12-31"])
        self.assertEqual(intent["period_from"], "2024-01-01")
        self.assertEqual(intent["period_to"], "2025-12-31")
        self.assertEqual(intent["period_kind"], "annual")
        self.assertEqual(intent["operation"], "comparison")

    def test_only_allowed_slots_survive_and_original_history_is_not_recursive(self):
        intent = sanitize_intent_context({
            "query_text": "q" * 10000, "ticker": "VCB", "claims": [{"value": "999"}],
            "evidence": {"private": "secret"}, "metric_keys": ["net_revenue", {"private": "secret"}],
            "original_intent_context": {"ticker": "FPT", "original_intent_context": {"ticker": "ACB"}},
        })
        self.assertEqual(len(intent["query_text"]), 6000)
        self.assertEqual(intent["metric_keys"], ["net_revenue"])
        self.assertNotIn("claims", intent)
        self.assertNotIn("evidence", intent)
        self.assertEqual(intent["original_intent_context"], {"ticker": "FPT"})


class RepositoryIntentTests(TestCase):
    def setUp(self):
        self.repository = ChatTurnRepository()
        self.auth = AuthorizationContext("tenant-a", "user:1")

    def create_turn(self, text="Doanh thu DGW", key="first", conversation=None):
        turn, _ = self.repository.get_or_create(self.auth, TurnRequest(text=text, idempotency_key=key, conversation_id=conversation))
        return turn

    def test_insufficient_and_review_required_keep_intent_but_never_unverified_facts(self):
        for index, state in enumerate(("insufficient", "review_required", "out_of_scope")):
            with self.subTest(state=state):
                first = self.create_turn(key=f"first-{index}")
                first, _ = self.repository.mark_running(first)
                self.repository.save_intent_context(first, initial_intent())
                self.repository.publish(first, Answer(state, "Chưa đủ bằng chứng", "financial_fact", claims=({"ticker": "WRONG", "value": "999"},)))
                ChatEvidence.objects.create(turn=first, evidence_id="rejected", source_type="document", source_ref="test", metadata={"ticker": "WRONG"}, accepted=False)
                second = self.create_turn(text="Đổi sang PNJ.", key=f"second-{index}", conversation=str(first.conversation_id))
                context = self.repository.conversation_context(second)
                self.assertEqual(context["ticker"], "DGW")
                self.assertEqual(context["intent_context"]["metric_keys"], ["net_revenue"])
                self.assertEqual(context["claims"], [])
                self.assertEqual(context["evidence"], [])
                self.assertNotIn("WRONG", json.dumps(context))

    def test_failed_infrastructure_turn_still_retains_saved_request(self):
        first = self.create_turn()
        first, _ = self.repository.mark_running(first)
        self.repository.save_intent_context(first, initial_intent())
        self.repository.fail(first, "INTERNAL_ERROR", "provider unavailable")
        second = self.create_turn(key="after-failure", conversation=str(first.conversation_id))
        self.assertEqual(self.repository.conversation_context(second)["intent_context"]["ticker"], "DGW")

    def test_only_verified_claims_bound_to_accepted_receipts_are_reused(self):
        first = self.create_turn()
        first, _ = self.repository.mark_running(first)
        self.repository.save_intent_context(first, initial_intent())
        self.repository.publish(first, Answer("partial", "Known subset", "financial_fact", claims=(
            {"value": "1", "verification_status": "verified", "evidence_ids": ["accepted"]},
            {"value": "2", "verification_status": "verified", "evidence_ids": ["rejected"]},
            {"value": "3", "evidence_ids": ["accepted"]},
        )))
        for evidence_id, accepted in (("accepted", True), ("rejected", False)):
            ChatEvidence.objects.create(turn=first, evidence_id=evidence_id, source_type="structured", source_ref="test", accepted=accepted)
        second = self.create_turn(key="next", conversation=str(first.conversation_id))
        context = self.repository.conversation_context(second)
        self.assertEqual([claim["value"] for claim in context["claims"]], ["1"])
        self.assertEqual([item["evidence_id"] for item in context["evidence"]], ["accepted"])

    def test_rejected_receipt_cannot_supply_legacy_context_ticker(self):
        first = self.create_turn(text="Câu hỏi chưa xác định doanh nghiệp")
        first, _ = self.repository.mark_running(first)
        self.repository.publish(first, Answer("full", "legacy", "financial_fact"))
        ChatEvidence.objects.create(turn=first, evidence_id="rejected", source_type="document", source_ref="test", metadata={"ticker": "WRONG"}, accepted=False)
        second = self.create_turn(key="next", conversation=str(first.conversation_id))
        self.assertIsNone(self.repository.conversation_context(second)["ticker"])

    def test_context_and_write_cannot_cross_owner_boundary(self):
        first = self.create_turn()
        first, _ = self.repository.mark_running(first)
        self.repository.save_intent_context(first, initial_intent())
        self.repository.publish(first, Answer("insufficient", "none", "financial_fact"))
        for other_auth in (AuthorizationContext("tenant-b", "user:1"), AuthorizationContext("tenant-a", "user:2")):
            with self.assertRaises(ConversationNotFound):
                self.repository.get_or_create(other_auth, TurnRequest(text="Còn PNJ?", idempotency_key="cross", conversation_id=str(first.conversation_id)))
        second = self.create_turn(key="next", conversation=str(first.conversation_id))
        second.tenant_key = "tenant-b"
        self.assertEqual(self.repository.conversation_context(second), {})
        with self.assertRaises(ChatTurn.DoesNotExist):
            self.repository.save_intent_context(second, initial_intent())

    def test_write_requires_running_and_observes_cancel_and_terminal_status(self):
        first = self.create_turn()
        with self.assertRaises(InvalidTurnTransition):
            self.repository.save_intent_context(first, initial_intent())
        first, _ = self.repository.mark_running(first)
        saved = self.repository.save_intent_context(first, initial_intent())
        original = saved.request_payload.copy()
        self.repository.request_cancel(first)
        cancelled = self.repository.save_intent_context(first, {"ticker": "WRONG"})
        self.assertEqual(cancelled.request_payload, original)
        self.repository.publish(first, Answer("insufficient", "cancelled", "financial_fact"))
        terminal = self.repository.save_intent_context(first, {"ticker": "WRONG"})
        self.assertEqual(terminal.request_payload, original)


class SemanticIntentBoundaryTests(SimpleTestCase):
    def test_planner_receives_resolved_request_slots_without_evidence_or_private_blobs(self):
        class Response:
            def raise_for_status(self):
                pass

            def json(self):
                return {"choices": [{"message": {"content": json.dumps({"confidence": .95, "obligations": [{"kind": "structured_fact", "entities": ["PNJ"], "concept_id": "net_revenue", "operation": "lookup"}]})}}]}

        class Session:
            def post(self, url, **kwargs):
                self.body = kwargs["json"]
                return Response()

        session = Session()
        planner = OpenAICompatibleSemanticPlanner(base_url="https://example.invalid", api_key="test", model="test", session=session)
        request = resolve_conversation_request(TurnRequest(text="Đổi sang PNJ.", idempotency_key="next", context={
            "intent_context": {**initial_intent(), "claims": [{"value": "999"}]},
            "claims": [{"value": "private-financial-value"}], "evidence": [{"private": "raw-table"}],
            "subjects": [{"private": "raw-object"}], "private_blob": "must-not-leave",
        }), resolved_tickers=("PNJ",))
        plan = planner.plan(request, tickers=("PNJ",))
        payload = json.loads(session.body["messages"][1]["content"])
        self.assertEqual(payload["original_query"], "Đổi sang PNJ.")
        self.assertIn("PNJ", payload["query"])
        self.assertIn("Doanh thu thuần", payload["query"])
        self.assertEqual(payload["conversation_context"]["intent_context"]["metric_keys"], ["net_revenue"])
        self.assertEqual(plan.obligations[0].query_text, payload["query"])
        rendered = json.dumps(session.body)
        for forbidden in ("private-financial-value", "raw-table", "raw-object", "must-not-leave", '"claims"', '"evidence"'):
            self.assertNotIn(forbidden, rendered)
