from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase, override_settings

from ai_chat.application.catalog import get_capability
from ai_chat.application.verification import UnverifiedClaims, bind_verified_claims
from ai_chat.application.localization import localize_answer
from ai_chat.domain.contracts import Answer, AuthorizationContext, EvidenceReceipt, TurnRequest
from ai_chat.infrastructure.repository import ChatTurnRepository
from ai_chat.models import ChatTurn


class CapabilityReleaseTrainTests(TestCase):
    def test_release_train_is_part_of_the_runtime_descriptor(self):
        self.assertEqual(get_capability("financial_fact").release_train, "R1")
        self.assertEqual(get_capability("document_explanation").release_train, "R2")
        self.assertEqual(get_capability("directional_outlook").release_train, "R4")


class ClaimLedgerTests(TestCase):
    def test_document_answer_is_not_replaced_by_false_no_data_localization(self):
        answer = Answer(
            state="full",
            text="Grounded document answer",
            capability_id="document_explanation",
        )

        self.assertEqual(
            localize_answer(answer, "en").text,
            "Grounded document answer",
        )

    def test_single_receipt_is_bound_to_every_claim(self):
        answer = bind_verified_claims(
            Answer(
                state="full",
                text="answer",
                capability_id="market_snapshot",
                claims=({"value": "1"}, {"value": "2"}),
                evidence=(
                    EvidenceReceipt(
                        "market:2026-01-01",
                        "structured_market",
                        "market_daily",
                        "daily market snapshot",
                    ),
                ),
            )
        )

        self.assertEqual(
            answer.claims[0]["evidence_ids"],
            ["market:2026-01-01"],
        )
        self.assertTrue(
            all(claim["verification_status"] == "verified" for claim in answer.claims)
        )

    def test_ambiguous_many_to_many_mapping_is_rejected(self):
        with self.assertRaises(UnverifiedClaims):
            bind_verified_claims(
                Answer(
                    state="full",
                    text="answer",
                    capability_id="document_explanation",
                    claims=({"value": "1"},),
                    evidence=(
                        EvidenceReceipt("one", "document", "doc", "scope-one"),
                        EvidenceReceipt("two", "document", "doc", "scope-two"),
                    ),
                )
            )

    def test_claim_scope_binds_multiple_table_cells(self):
        answer = bind_verified_claims(
            Answer(
                state="full",
                text="answer",
                capability_id="document_explanation",
                claims=({"claim_id": "claim-1", "value": "3"},),
                evidence=(
                    EvidenceReceipt("claim-1:cell-1", "cell", "doc", "claim-1"),
                    EvidenceReceipt("claim-1:cell-2", "cell", "doc", "claim-1"),
                ),
            )
        )

        self.assertEqual(
            answer.claims[0]["evidence_ids"],
            ["claim-1:cell-1", "claim-1:cell-2"],
        )

    def test_explicit_duplicate_evidence_ids_are_rejected(self):
        with self.assertRaisesMessage(
            UnverifiedClaims,
            "duplicate_claim_evidence_id",
        ):
            bind_verified_claims(
                Answer(
                    state="full",
                    text="answer",
                    capability_id="financial_fact",
                    claims=({"evidence_ids": ["fact-1", "fact-1"]},),
                    evidence=(
                        EvidenceReceipt("fact-1", "structured", "facts", "fact"),
                    ),
                )
            )

    def test_source_cell_evidence_must_match_claim_scope(self):
        with self.assertRaisesMessage(
            UnverifiedClaims,
            "missing_claim_cell_evidence",
        ):
            bind_verified_claims(
                Answer(
                    state="full",
                    text="answer",
                    capability_id="document_explanation",
                    claims=(
                        {
                            "claim_id": "claim-1",
                            "source_cell_ids": ["cell-1"],
                        },
                    ),
                    evidence=(
                        EvidenceReceipt(
                            "claim-1:cell-1",
                            "cell",
                            "doc",
                            "different-claim",
                        ),
                    ),
                )
            )

    def test_source_cell_ids_must_be_an_array(self):
        with self.assertRaisesMessage(UnverifiedClaims, "invalid_source_cell_ids"):
            bind_verified_claims(
                Answer(
                    state="full",
                    text="answer",
                    capability_id="document_explanation",
                    claims=(
                        {"claim_id": "claim-1", "source_cell_ids": "cell-1"},
                    ),
                    evidence=(
                        EvidenceReceipt(
                            "claim-1:cell-1",
                            "cell",
                            "doc",
                            "claim-1",
                        ),
                    ),
                )
            )


class ConversationContextTests(TestCase):
    def test_latest_verified_ticker_is_available_to_follow_up_turn(self):
        repository = ChatTurnRepository()
        auth = AuthorizationContext("public", "guest:context")
        first, _ = repository.get_or_create(
            auth,
            TurnRequest(
                text="ROE FPT",
                ticker="FPT",
                idempotency_key="context-first",
            ),
        )
        first, claimed = repository.mark_running(first)
        self.assertTrue(claimed)
        repository.publish(
            first,
            Answer(
                state="full",
                text="FPT",
                capability_id="financial_ratio",
                claims=({"ticker": "FPT", "value": "20"},),
                evidence=(
                    EvidenceReceipt(
                        "structured:FPT:roe",
                        "structured_financial",
                        "financial_facts",
                        "FPT ROE",
                        {"ticker": "FPT"},
                    ),
                ),
            ),
        )
        second, _ = repository.get_or_create(
            auth,
            TurnRequest(
                text="Còn ROA thì sao?",
                idempotency_key="context-second",
                conversation_id=str(first.conversation_id),
            ),
        )

        self.assertEqual(repository.conversation_context(second)["ticker"], "FPT")

    def test_current_text_ticker_is_not_replaced_by_context_ticker(self):
        repository = _ContextRepository()
        executor = _CaptureExecutor()
        turn = SimpleNamespace(
            Status=ChatTurn.Status,
            status=ChatTurn.Status.QUEUED,
            request_payload={},
            input_text="ROE VNM",
            idempotency_key="context-precedence",
            conversation_id="conversation",
        )

        from ai_chat.application.service import ChatApplicationService

        ChatApplicationService(repository, executor).run(
            AuthorizationContext("public", "guest:context-precedence"),
            turn,
        )

        self.assertIsNone(executor.request.ticker)



@override_settings(
    AI_CHAT_V2_ENABLED=True,
    AI_CHAT_V2_ASYNC_EXECUTION=True,
)
class AsyncTurnApiTests(TestCase):
    def setUp(self):
        self.client.get("/api/v2/ai/chat/capabilities")

    @patch("ai_chat.tasks.enqueue_chat_turn")
    def test_new_turn_is_queued_without_get_events_side_effect(self, enqueue):
        response = self.client.post(
            "/api/v2/ai/chat/turns",
            {"text": "P/E là gì?", "idempotency_key": "async-queued"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["status"], ChatTurn.Status.QUEUED)
        enqueue.assert_called_once_with(response.json()["turn_id"])
        self.assertFalse(
            ChatTurn.objects.get(id=response.json()["turn_id"]).events.exists()
        )

    @patch("ai_chat.tasks.enqueue_chat_turn")
    def test_queued_turn_can_be_cancelled(self, _enqueue):
        created = self.client.post(
            "/api/v2/ai/chat/turns",
            {"text": "P/E là gì?", "idempotency_key": "async-cancel"},
            content_type="application/json",
        )
        cancelled = self.client.post(
            f"/api/v2/ai/chat/turns/{created.json()['turn_id']}/cancel"
        )

        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.json()["status"], ChatTurn.Status.CANCELLED)

    @override_settings(
        AI_CHAT_R2_DOCUMENT_ENABLED=True,
        AI_CHAT_R2_ALLOWED_PLANS=("premium", "enterprise", "internal"),
    )
    def test_free_guest_cannot_bypass_r2_entitlement_with_explicit_capability(self):
        response = self.client.post(
            "/api/v2/ai/chat/turns",
            {
                "text": "Giải thích báo cáo FPT",
                "ticker": "FPT",
                "capability_id": "document_explanation",
                "idempotency_key": "r2-entitlement",
            },
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "ENTITLEMENT_REQUIRED")

    @override_settings(
        AI_CHAT_R2_DOCUMENT_ENABLED=True,
        AI_CHAT_R2_ALLOWED_PLANS=("premium", "enterprise", "internal"),
    )
    @patch("ai_chat.tasks.enqueue_chat_turn")
    def test_free_guest_cannot_auto_route_to_r2_document_capability(self, enqueue):
        response = self.client.post(
            "/api/v2/ai/chat/turns",
            {
                "text": "Giải thích báo cáo tài chính FPT",
                "idempotency_key": "r2-auto-entitlement",
            },
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "ENTITLEMENT_REQUIRED")
        enqueue.assert_not_called()


class _ContextRepository:
    def conversation_context(self, turn):
        return {"ticker": "FPT"}

    def mark_running(self, turn):
        turn.status = ChatTurn.Status.RUNNING
        return turn, True

    def publish(self, turn, answer):
        turn.answer = answer
        return turn

    def fail(self, turn, code, detail, *, retryable=False):
        turn.failure = (code, detail, retryable)
        return turn

    def request_cancel(self, turn):
        return turn


class _CaptureExecutor:
    def execute(self, request, auth):
        self.request = request
        return Answer(state="full", text="captured", capability_id="financial_ratio")
