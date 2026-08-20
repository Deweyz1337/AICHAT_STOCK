from __future__ import annotations

from ai_chat.application.executor import (
    DeterministicExecutor,
    is_document_explanation_request,
)
from ai_chat.application.failures import ApplicationFailure
from ai_chat.application.ports import TurnRepository
from ai_chat.application.verification import UnverifiedClaims, bind_verified_claims
from ai_chat.domain.contracts import AuthorizationContext, TurnRequest


class ChatApplicationService:
    def __init__(
        self,
        repository: TurnRepository,
        executor: DeterministicExecutor,
        *,
        document_allowed_plans: frozenset[str] | None = None,
    ):
        self.repository = repository
        self.executor = executor
        self.document_allowed_plans = document_allowed_plans

    def admit(self, auth: AuthorizationContext, request: TurnRequest):
        return self.repository.get_or_create(auth, request)

    def run(self, auth: AuthorizationContext, turn):
        if turn.status in {turn.Status.COMPLETED, turn.Status.FAILED, turn.Status.CANCELLED}:
            return turn
        if turn.status == turn.Status.CANCEL_REQUESTED:
            return self.repository.request_cancel(turn)
        turn, claimed = self.repository.mark_running(turn)
        if not claimed:
            if turn.status == turn.Status.CANCEL_REQUESTED:
                return self.repository.request_cancel(turn)
            return turn

        try:
            payload = turn.request_payload or {}
            payload_ticker = payload.get("ticker")
            text_tickers = DeterministicExecutor._extract_tickers(turn.input_text)
            context = {}
            if not payload_ticker and not text_tickers:
                context_reader = getattr(self.repository, "conversation_context", None)
                context = context_reader(turn) if callable(context_reader) else {}
            request = TurnRequest(
                text=turn.input_text,
                idempotency_key=turn.idempotency_key,
                conversation_id=str(turn.conversation_id),
                capability_id=payload.get("capability_id"),
                ticker=payload_ticker or context.get("ticker"),
                known_as_of=payload.get("known_as_of"),
                locale=payload.get("locale"),
            )
            document_requested = request.capability_id == "document_explanation" or (
                is_document_explanation_request(
                    request.text,
                    has_ticker=bool(request.ticker or text_tickers),
                )
            )
            if (
                self.document_allowed_plans is not None
                and document_requested
                and auth.service_plan not in self.document_allowed_plans
            ):
                return self.repository.fail(
                    turn,
                    "ENTITLEMENT_REQUIRED",
                    "document_explanation_not_available_for_service_plan",
                )
            answer = self.executor.execute(request, auth)
            if request.capability_id and answer.capability_id != request.capability_id:
                return self.repository.fail(
                    turn,
                    "INVALID_REQUEST",
                    "capability_mismatch",
                )
            try:
                answer = bind_verified_claims(answer)
            except UnverifiedClaims:
                return self.repository.fail(
                    turn,
                    "INTERNAL_ERROR",
                    "unverified_claims",
                )
            return self.repository.publish(turn, answer)
        except ApplicationFailure as exc:
            return self.repository.fail(
                turn,
                exc.code,
                exc.detail,
                retryable=exc.retryable,
            )
        except Exception as exc:  # boundary converts infrastructure failures to typed terminal state
            return self.repository.fail(turn, "INTERNAL_ERROR", type(exc).__name__)
