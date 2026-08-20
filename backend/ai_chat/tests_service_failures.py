from types import SimpleNamespace

from django.test import SimpleTestCase

from ai_chat.application.failures import SourceUnavailableFailure
from ai_chat.application.service import ChatApplicationService
from ai_chat.domain.contracts import (
    Answer,
    AuthorizationContext,
    TurnRequest,
)
from ai_chat.models import ChatTurn


class ChatApplicationFailureTests(SimpleTestCase):
    def test_claim_without_evidence_is_not_policy_blocked(self):
        repository = _Repository()
        executor = _Executor(
            Answer(
                state="full",
                capability_id="document_explanation",
                text="unsafe",
                claims=({"value": "1"},),
            )
        )

        ChatApplicationService(repository, executor).run(
            AuthorizationContext("public", "guest:1"),
            self._turn(capability_id="document_explanation"),
        )

        self.assertEqual(
            repository.failure,
            ("INTERNAL_ERROR", "unverified_claims", False),
        )

    def test_capability_mismatch_is_invalid_request_not_policy_blocked(self):
        repository = _Repository()
        executor = _Executor(
            Answer(
                state="full",
                capability_id="financial_fact",
                text="answer",
            )
        )

        ChatApplicationService(repository, executor).run(
            AuthorizationContext("public", "guest:1"),
            self._turn(capability_id="document_explanation"),
        )

        self.assertEqual(
            repository.failure,
            ("INVALID_REQUEST", "capability_mismatch", False),
        )

    def test_source_failure_is_typed_and_retryable(self):
        repository = _Repository()
        executor = _Executor(SourceUnavailableFailure("knowledge_index"))

        ChatApplicationService(repository, executor).run(
            AuthorizationContext("public", "guest:1"),
            self._turn(capability_id="document_explanation"),
        )

        self.assertEqual(
            repository.failure,
            ("SOURCE_UNAVAILABLE", "knowledge_index", True),
        )

    def test_losing_worker_claim_does_not_execute_again(self):
        repository = _Repository(claimed=False)
        executor = _Executor(
            Answer(state="full", capability_id="financial_ratio", text="must not run")
        )

        result = ChatApplicationService(repository, executor).run(
            AuthorizationContext("public", "guest:duplicate"),
            self._turn(capability_id="financial_ratio"),
        )

        self.assertEqual(result.status, ChatTurn.Status.RUNNING)
        self.assertFalse(executor.called)

    @staticmethod
    def _turn(*, capability_id):
        return SimpleNamespace(
            Status=ChatTurn.Status,
            status=ChatTurn.Status.ADMITTED,
            request_payload={"capability_id": capability_id},
            input_text="question",
            idempotency_key="idempotency",
            conversation_id="conversation",
        )


class _Repository:
    def __init__(self, *, claimed=True):
        self.failure = None
        self.claimed = claimed

    def mark_running(self, turn):
        turn.status = ChatTurn.Status.RUNNING
        return turn, self.claimed

    def request_cancel(self, turn):
        return turn

    def publish(self, turn, answer):
        turn.answer = answer
        return turn

    def fail(self, turn, code, detail, *, retryable=False):
        self.failure = (code, detail, retryable)
        return turn


class _Executor:
    def __init__(self, result):
        self.result = result
        self.called = False

    def execute(self, request: TurnRequest, auth: AuthorizationContext):
        self.called = True
        if isinstance(self.result, Exception):
            raise self.result
        return self.result
