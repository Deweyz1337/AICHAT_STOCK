from __future__ import annotations

from typing import Iterable

from django.db import IntegrityError, transaction
from django.db.models import Count
from django.utils import timezone

from ai_chat.application.intent_state import build_intent_context, sanitize_intent_context
from ai_chat.domain.contracts import Answer, AuthorizationContext, EvidenceReceipt, TurnRequest
from ai_chat.models import ChatConversation, ChatEvent, ChatEvidence, ChatTurn, ChatUsageLedger


class IdempotencyConflict(Exception):
    pass


class ConversationNotFound(Exception):
    pass


class InvalidTurnTransition(RuntimeError):
    pass


class ChatTurnRepository:
    def get_or_create(self, auth: AuthorizationContext, request: TurnRequest) -> tuple[ChatTurn, bool]:
        requested_locale = request.locale or auth.locale
        try:
            turn = ChatTurn.objects.get(
                tenant_key=auth.tenant_key,
                principal_id=auth.principal_id,
                idempotency_key=request.idempotency_key,
            )
            if not self._same_request(turn, request, requested_locale):
                raise IdempotencyConflict
            return turn, False
        except ChatTurn.DoesNotExist:
            pass
        try:
            with transaction.atomic():
                # Keep implicit conversation creation in the same transaction
                # as the idempotent turn insert. If a concurrent request wins
                # the unique idempotency constraint, this conversation rolls
                # back with the failed insert instead of becoming an orphan.
                if request.conversation_id:
                    try:
                        conversation = ChatConversation.objects.get(
                            id=request.conversation_id,
                            tenant_key=auth.tenant_key,
                            principal_id=auth.principal_id,
                            status=ChatConversation.Status.ACTIVE,
                            locale=requested_locale,
                        )
                    except (ChatConversation.DoesNotExist, ValueError):
                        raise ConversationNotFound
                else:
                    conversation = ChatConversation.objects.create(
                        tenant_key=auth.tenant_key,
                        principal_id=auth.principal_id,
                        title=request.text.strip()[:120],
                        locale=requested_locale,
                    )
                turn = ChatTurn.objects.create(
                    tenant_key=auth.tenant_key,
                    principal_id=auth.principal_id,
                    conversation=conversation,
                    idempotency_key=request.idempotency_key,
                    input_text=request.text,
                    request_payload={
                        "capability_id": request.capability_id,
                        "ticker": request.ticker,
                        "known_as_of": request.known_as_of,
                        "locale": requested_locale,
                        "service_plan": auth.service_plan,
                    },
                    capability=request.capability_id or "unknown",
                    status=ChatTurn.Status.ADMITTED,
                )
                # Conversation ordering represents last activity, including
                # an admitted turn that has not completed yet. Keep this in
                # the same transaction as the turn so retries/concurrency do
                # not expose a stale ordering.
                ChatConversation.objects.filter(id=conversation.id).update(
                    updated_at=timezone.now()
                )
                return turn, True
        except IntegrityError:
            turn = ChatTurn.objects.get(
                tenant_key=auth.tenant_key,
                principal_id=auth.principal_id,
                idempotency_key=request.idempotency_key,
            )
            if not self._same_request(turn, request, requested_locale):
                raise IdempotencyConflict
            return turn, False

    @staticmethod
    def _same_request(turn: ChatTurn, request: TurnRequest, requested_locale: str) -> bool:
        payload = turn.request_payload or {}
        stored_ticker = str(payload.get("ticker")).upper() if payload.get("ticker") else None
        requested_ticker = str(request.ticker).upper() if request.ticker else None
        return (
            turn.input_text == request.text
            and (payload.get("locale") or turn.conversation.locale or "vi") == requested_locale
            and (payload.get("capability_id") or None) == (request.capability_id or None)
            and stored_ticker == requested_ticker
            and (payload.get("known_as_of") or None) == (request.known_as_of or None)
            and (
                not request.conversation_id
                or str(turn.conversation_id) == str(request.conversation_id)
            )
        )

    @transaction.atomic
    def mark_running(self, turn: ChatTurn) -> tuple[ChatTurn, bool]:
        claimed = ChatTurn.objects.filter(
            id=turn.id,
            status__in={ChatTurn.Status.ADMITTED, ChatTurn.Status.QUEUED},
        ).update(status=ChatTurn.Status.RUNNING, updated_at=timezone.now())
        turn.refresh_from_db()
        return turn, claimed == 1

    @transaction.atomic
    def mark_queued(self, turn: ChatTurn) -> ChatTurn:
        ChatTurn.objects.filter(
            id=turn.id,
            status=ChatTurn.Status.ADMITTED,
        ).update(status=ChatTurn.Status.QUEUED, updated_at=timezone.now())
        turn.refresh_from_db()
        return turn

    @transaction.atomic
    def requeue_running(self, turn: ChatTurn) -> ChatTurn:
        """Recover a RUNNING turn redelivered after a worker loss."""
        locked = ChatTurn.objects.select_for_update().get(id=turn.id)
        if locked.status == ChatTurn.Status.RUNNING:
            locked.status = ChatTurn.Status.QUEUED
            locked.save(update_fields=["status", "updated_at"])
        return locked

    @transaction.atomic
    def save_intent_context(self, turn: ChatTurn, intent: dict) -> ChatTurn:
        """Persist understood request slots before retrieval, independently of its outcome."""
        locked = ChatTurn.objects.select_for_update().get(
            id=turn.id,
            tenant_key=turn.tenant_key,
            principal_id=turn.principal_id,
            conversation_id=turn.conversation_id,
        )
        if locked.status in {
            ChatTurn.Status.CANCEL_REQUESTED, ChatTurn.Status.CANCELLED,
            ChatTurn.Status.COMPLETED, ChatTurn.Status.FAILED,
        }:
            return locked
        if locked.status != ChatTurn.Status.RUNNING:
            raise InvalidTurnTransition(
                f"cannot save intent for turn {turn.id} from status {locked.status}"
            )
        safe_intent = sanitize_intent_context(intent)
        safe_intent["source_turn_id"] = str(locked.id)
        locked.request_payload = {**(locked.request_payload or {}), "intent_context": safe_intent}
        locked.save(update_fields=["request_payload", "updated_at"])
        return locked

    def conversation_context(self, turn: ChatTurn) -> dict[str, object]:
        previous = (
            ChatTurn.objects.filter(
                conversation_id=turn.conversation_id,
                tenant_key=turn.tenant_key,
                principal_id=turn.principal_id,
                status__in={ChatTurn.Status.COMPLETED, ChatTurn.Status.FAILED},
            )
            .exclude(id=turn.id)
            .filter(created_at__lt=turn.created_at)
            .prefetch_related("evidence")
            .order_by("-created_at")[:8]
        )
        for item in previous:
            if item.capability == "complex_question_answer":
                # Keep complex receipts inside their guarded turn. Complex
                # admission inherits only verified axes through its own path;
                # ordinary follow-ups cannot clone receipts into token events.
                return {}
            payload = item.request_payload or {}
            intent = sanitize_intent_context(payload.get("intent_context"))
            # Existing turns need no data migration. Their explicit request is
            # still safe context; values are never reconstructed from answers.
            if not intent and item.status == ChatTurn.Status.COMPLETED:
                intent = build_intent_context(TurnRequest(
                    text=item.input_text,
                    idempotency_key=item.idempotency_key,
                    ticker=payload.get("ticker"),
                    known_as_of=payload.get("known_as_of"),
                ), source_turn_id=str(item.id))
            if not intent:
                continue
            answer_state = (item.answer_payload or {}).get("state")
            receipts = [receipt for receipt in item.evidence.all() if receipt.accepted] if answer_state in {"full", "conditional", "partial"} else []
            ticker = intent.get("ticker") or payload.get("ticker")
            if not ticker:
                ticker = next(((receipt.metadata or {}).get("ticker") for receipt in receipts if (receipt.metadata or {}).get("ticker")), None)
            if ticker:
                intent["ticker"] = str(ticker).upper()
            accepted_ids = {receipt.evidence_id for receipt in receipts}
            claims = [
                dict(claim) for claim in (item.answer_payload or {}).get("claims", ())
                if isinstance(claim, dict)
                and claim.get("verification_status") == "verified"
                and isinstance(claim.get("evidence_ids"), (list, tuple))
                and claim["evidence_ids"]
                and all(isinstance(value, str) for value in claim["evidence_ids"])
                and set(claim["evidence_ids"]).issubset(accepted_ids)
            ]
            return {
                "ticker": str(ticker).upper() if ticker else None,
                "capability_id": item.capability,
                "source_turn_id": str(item.id),
                "intent_context": intent,
                "claims": claims,
                "evidence": [
                        {
                            "evidence_id": receipt.evidence_id,
                            "source_type": receipt.source_type,
                            "source_ref": receipt.source_ref,
                            "claim_scope": receipt.claim_scope,
                            "metadata": dict(receipt.metadata or {}),
                        }
                        for receipt in receipts
                ],
            }
        return {}

    @transaction.atomic
    def publish(self, turn: ChatTurn, answer: Answer) -> ChatTurn:
        turn = ChatTurn.objects.select_for_update().get(id=turn.id)
        if turn.status == ChatTurn.Status.CANCEL_REQUESTED:
            return self._cancel_locked(turn)
        if turn.status in {
            ChatTurn.Status.COMPLETED,
            ChatTurn.Status.FAILED,
            ChatTurn.Status.CANCELLED,
        }:
            return turn
        if turn.status != ChatTurn.Status.RUNNING:
            raise InvalidTurnTransition(
                f"cannot publish turn {turn.id} from status {turn.status}"
            )
        now = timezone.now()
        terminal_answer_states = {
            "full",
            "conditional",
            "partial",
            "clarify",
            "insufficient",
            "review_required",
            "out_of_scope",
        }
        turn.status = (
            ChatTurn.Status.COMPLETED
            if answer.state in terminal_answer_states
            else ChatTurn.Status.FAILED
        )
        turn.capability = answer.capability_id
        turn.answer_text = answer.text
        turn.answer_payload = {
            "state": answer.state,
            "capability_id": answer.capability_id,
            "claims": list(answer.claims),
            "degradation": answer.degradation,
            "routing": answer.routing_metadata,
        }
        turn.sequence = 3
        turn.completed_at = now
        turn.save(update_fields=["status", "capability", "answer_text", "answer_payload", "sequence", "completed_at", "updated_at"])
        for receipt in answer.evidence:
            ChatEvidence.objects.get_or_create(
                turn=turn,
                evidence_id=receipt.evidence_id,
                defaults={
                    "source_type": receipt.source_type,
                    "source_ref": receipt.source_ref,
                    "claim_scope": receipt.claim_scope,
                    "metadata": receipt.metadata,
                    "accepted": True,
                },
            )
        events = (
            (1, "meta", {"capability_id": answer.capability_id, "state": answer.state}),
            (2, "token", {"text": answer.text}),
            (3, "done", {"state": answer.state, "sequence": 3}),
        )
        for sequence, event_type, payload in events:
            ChatEvent.objects.get_or_create(turn=turn, sequence=sequence, defaults={"event_type": event_type, "payload": payload})
        semantic = answer.routing_metadata.get("semantic_planner")
        semantic = semantic if isinstance(semantic, dict) else {}
        semantic_called = bool(semantic.get("called"))
        semantic_usage = semantic.get("usage")
        semantic_usage = semantic_usage if isinstance(semantic_usage, dict) else {}
        ChatUsageLedger.objects.get_or_create(
            turn=turn,
            entry_type=ChatUsageLedger.EntryType.SETTLE,
            defaults={
                "capability": answer.capability_id,
                "llm_calls": 1 if semantic_called else 0,
                "tool_calls": 1 if answer.evidence else 0,
                "input_tokens": semantic_usage.get("input_tokens") if semantic_called else 0,
                "output_tokens": semantic_usage.get("output_tokens") if semantic_called else 0,
                # A private OpenAI-compatible gateway has no governed public
                # price table. Unknown cost must remain NULL, never fake zero.
                "cost_usd": None if semantic_called else 0,
                "pricing_snapshot": (
                    {
                        "policy": "custom_endpoint_cost_unknown",
                        "provider": semantic.get("provider"),
                        "model": semantic.get("model"),
                        "currency": "USD",
                    }
                    if semantic_called
                    else {"policy": "deterministic_r1", "currency": "USD"}
                ),
            },
        )
        return turn

    @transaction.atomic
    def fail(
        self,
        turn: ChatTurn,
        code: str,
        message: str,
        *,
        retryable: bool = False,
    ) -> ChatTurn:
        turn = ChatTurn.objects.select_for_update().get(id=turn.id)
        if turn.status == ChatTurn.Status.CANCEL_REQUESTED:
            return self._cancel_locked(turn)
        if turn.status in {
            ChatTurn.Status.COMPLETED,
            ChatTurn.Status.FAILED,
            ChatTurn.Status.CANCELLED,
        }:
            return turn
        turn.status = ChatTurn.Status.FAILED
        turn.error_code = code
        turn.error_message = message[:500]
        turn.sequence = max(turn.sequence, 1)
        turn.completed_at = timezone.now()
        turn.save(update_fields=["status", "error_code", "error_message", "sequence", "completed_at", "updated_at"])
        ChatEvent.objects.get_or_create(
            turn=turn,
            sequence=turn.sequence,
            defaults={
                "event_type": "error",
                "payload": {"code": code, "retryable": retryable},
            },
        )
        ChatUsageLedger.objects.get_or_create(
            turn=turn,
            entry_type=ChatUsageLedger.EntryType.SETTLE,
            defaults={
                "capability": turn.capability,
                "llm_calls": 0,
                "tool_calls": 0,
                "cost_usd": None,
                "pricing_snapshot": {"policy": "unknown_cost_is_null"},
            },
        )
        return turn

    @transaction.atomic
    def request_cancel(self, turn: ChatTurn) -> ChatTurn:
        turn = ChatTurn.objects.select_for_update().get(id=turn.id)
        if turn.status in {
            ChatTurn.Status.ADMITTED,
            ChatTurn.Status.QUEUED,
            ChatTurn.Status.CANCEL_REQUESTED,
        }:
            return self._cancel_locked(turn)
        elif turn.status == ChatTurn.Status.RUNNING:
            turn.status = ChatTurn.Status.CANCEL_REQUESTED
            turn.save(update_fields=["status", "updated_at"])
        return turn

    @staticmethod
    def _cancel_locked(turn: ChatTurn) -> ChatTurn:
        turn.status = ChatTurn.Status.CANCELLED
        turn.sequence = max(turn.sequence, 1)
        turn.completed_at = timezone.now()
        turn.save(update_fields=["status", "sequence", "completed_at", "updated_at"])
        ChatEvent.objects.get_or_create(
            turn=turn,
            sequence=turn.sequence,
            defaults={
                "event_type": "done",
                "payload": {"state": "cancelled", "sequence": turn.sequence},
            },
        )
        return turn

    def events_after(self, turn_id: str, sequence: int) -> Iterable[ChatEvent]:
        return ChatEvent.objects.filter(turn_id=turn_id, sequence__gt=sequence).order_by("sequence")

    def list_conversations(self, auth: AuthorizationContext, limit: int = 50, offset: int = 0):
        safe_limit = max(1, min(int(limit), 100))
        safe_offset = max(0, int(offset))
        return ChatConversation.objects.filter(
            tenant_key=auth.tenant_key,
            principal_id=auth.principal_id,
        ).annotate(turn_count=Count("turns")).order_by("-updated_at", "-id")[
            safe_offset : safe_offset + safe_limit + 1
        ]

    def create_conversation(self, auth: AuthorizationContext, title: str = "") -> ChatConversation:
        return ChatConversation.objects.create(
            tenant_key=auth.tenant_key,
            principal_id=auth.principal_id,
            title=title.strip()[:200],
            locale=auth.locale,
        )
