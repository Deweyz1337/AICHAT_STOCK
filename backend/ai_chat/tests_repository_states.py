from django.test import TestCase

from ai_chat.domain.contracts import Answer, AuthorizationContext, TurnRequest
from ai_chat.infrastructure.repository import ChatTurnRepository
from ai_chat.models import ChatTurn


class RepositoryAnswerStateTests(TestCase):
    def test_clarify_and_review_required_are_terminal_success_states(self):
        repository = ChatTurnRepository()
        auth = AuthorizationContext("public", "guest:state-test")
        for index, state in enumerate(("clarify", "review_required"), start=1):
            turn, _ = repository.get_or_create(
                auth,
                TurnRequest(
                    text=f"state {state}",
                    idempotency_key=f"state-{index}",
                ),
            )

            turn, claimed = repository.mark_running(turn)
            self.assertTrue(claimed)
            repository.publish(
                turn,
                Answer(
                    state=state,
                    text="safe terminal response",
                    capability_id="document_explanation",
                ),
            )

            turn.refresh_from_db()
            self.assertEqual(turn.status, ChatTurn.Status.COMPLETED)

    def test_only_one_worker_can_claim_a_turn(self):
        repository = ChatTurnRepository()
        auth = AuthorizationContext("public", "guest:claim-test")
        turn, _ = repository.get_or_create(
            auth,
            TurnRequest(text="ROE FPT", idempotency_key="claim-once"),
        )

        first, first_claimed = repository.mark_running(turn)
        second, second_claimed = repository.mark_running(turn)

        self.assertTrue(first_claimed)
        self.assertFalse(second_claimed)
        self.assertEqual(first.status, ChatTurn.Status.RUNNING)
        self.assertEqual(second.status, ChatTurn.Status.RUNNING)

    def test_publish_is_idempotent_after_a_terminal_transition(self):
        repository = ChatTurnRepository()
        auth = AuthorizationContext("public", "guest:publish-once")
        turn, _ = repository.get_or_create(
            auth,
            TurnRequest(text="ROE FPT", idempotency_key="publish-once"),
        )
        turn, claimed = repository.mark_running(turn)
        self.assertTrue(claimed)

        repository.publish(
            turn,
            Answer(state="full", text="first", capability_id="financial_ratio"),
        )
        repository.publish(
            turn,
            Answer(state="full", text="second", capability_id="financial_ratio"),
        )

        turn.refresh_from_db()
        self.assertEqual(turn.status, ChatTurn.Status.COMPLETED)
        self.assertEqual(turn.answer_text, "first")
        self.assertEqual(
            turn.events.get(event_type="token").payload["text"],
            "first",
        )

    def test_publish_observes_a_concurrent_cancel_request(self):
        repository = ChatTurnRepository()
        auth = AuthorizationContext("public", "guest:cancel-race")
        turn, _ = repository.get_or_create(
            auth,
            TurnRequest(text="ROE FPT", idempotency_key="cancel-race"),
        )
        turn, claimed = repository.mark_running(turn)
        self.assertTrue(claimed)

        requested = repository.request_cancel(turn)
        self.assertEqual(requested.status, ChatTurn.Status.CANCEL_REQUESTED)
        result = repository.publish(
            turn,
            Answer(state="full", text="must not publish", capability_id="financial_ratio"),
        )

        self.assertEqual(result.status, ChatTurn.Status.CANCELLED)
        self.assertEqual(result.events.get(event_type="done").payload["state"], "cancelled")
