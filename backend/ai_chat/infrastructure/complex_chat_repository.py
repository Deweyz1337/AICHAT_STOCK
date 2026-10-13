"""Durable, fenced execution of one complex answer in its existing ChatTurn."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction

from ai_chat.domain.contracts import Answer, EvidenceReceipt, TurnRequest
from ai_chat.models import (
    ChatConversation,
    ChatEvent,
    ChatEvidence,
    ChatTurn,
    ChatUsageLedger,
    ComplexChatRun,
)

CAPABILITY = "complex_question_answer"
TERMINAL = {"completed", "failed", "cancelled", "expired"}


class ComplexRunError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def request_identity(request, locale):
    return digest({"text": request.text, "capability": request.capability_id,
                   "ticker": request.ticker, "known_as_of": request.known_as_of, "locale": locale,
                   "context": request.context})


def answer_record(answer):
    return {"state": answer.state, "text": answer.text, "capability_id": answer.capability_id,
            "claims": list(answer.claims), "degradation": answer.degradation,
            "routing": answer.routing_metadata,
            "evidence": [asdict(item) for item in sorted(answer.evidence, key=lambda item: item.evidence_id)]}


def stored_answer(turn):
    payload = turn.answer_payload or {}
    return Answer(payload.get("state", "insufficient"), turn.answer_text, CAPABILITY,
                  claims=tuple(payload.get("claims", ())),
                  evidence=tuple(EvidenceReceipt(item.evidence_id, item.source_type, item.source_ref,
                                                 item.claim_scope, item.metadata) for item in turn.evidence.all()),
                  degradation=payload.get("degradation"), routing_metadata=payload.get("routing") or {})


class ComplexChatRepository:
    """All run/turn effects share the default database transaction boundary."""

    @staticmethod
    def _active_user(auth, *, lock=False):
        if auth.tenant_key != auth.principal_id or not auth.principal_id.startswith("user:"):
            raise ComplexRunError("UNAUTHENTICATED")
        raw = auth.principal_id.removeprefix("user:")
        if not raw.isascii() or not raw.isdigit() or str(int(raw)) != raw:
            raise ComplexRunError("UNAUTHENTICATED")
        query = get_user_model().objects.using("default")
        if lock:
            query = query.select_for_update()
        user = query.filter(pk=int(raw), is_active=True).first()
        if user is None:
            raise ComplexRunError("AUTHORIZATION_CHANGED")
        return user

    def admit(self, auth, request, *, now, pending_limit=2):
        locale = request.locale or auth.locale
        identity = request_identity(request, locale)
        if type(pending_limit) is not int or not 1 <= pending_limit <= 2:
            raise ComplexRunError("INVALID_CONFIGURATION")
        with transaction.atomic(using="default"):
            self._active_user(auth, lock=True)
            old = ChatTurn.objects.filter(tenant_key=auth.tenant_key, principal_id=auth.principal_id,
                                          idempotency_key=request.idempotency_key).first()
            if old is not None:
                run = ComplexChatRun.objects.filter(turn=old).first()
                if run is None or old.capability != CAPABILITY or run.request_hash != identity or (
                    request.conversation_id and str(old.conversation_id) != request.conversation_id
                ):
                    raise ComplexRunError("IDEMPOTENCY_CONFLICT")
                return old, False
            if ComplexChatRun.objects.filter(turn__tenant_key=auth.tenant_key,
                                             turn__principal_id=auth.principal_id,
                                             state__in=["queued", "running"]).count() >= pending_limit:
                raise ComplexRunError("QUEUE_FULL")
            if request.conversation_id:
                conversation = ChatConversation.objects.select_for_update().filter(
                    pk=request.conversation_id, tenant_key=auth.tenant_key, principal_id=auth.principal_id,
                    locale=locale, status=ChatConversation.Status.ACTIVE).first()
                if conversation is None:
                    raise ComplexRunError("NOT_FOUND")
            else:
                conversation = ChatConversation.objects.create(tenant_key=auth.tenant_key,
                    principal_id=auth.principal_id, title=request.text[:120], locale=locale)
            turn = ChatTurn.objects.create(tenant_key=auth.tenant_key, principal_id=auth.principal_id,
                conversation=conversation, idempotency_key=request.idempotency_key,
                input_text=request.text, capability=CAPABILITY, status=ChatTurn.Status.QUEUED,
                request_payload={"capability_id": CAPABILITY, "locale": locale,
                    "ticker": request.ticker, "known_as_of": request.known_as_of,
                    "complex_request": {"text": request.text, "idempotency_key": request.idempotency_key,
                        "capability_id": request.capability_id, "ticker": request.ticker,
                        "known_as_of": request.known_as_of, "locale": locale, "context": request.context}})
            ComplexChatRun.objects.create(turn=turn, request_hash=identity,
                                           queue_deadline=now + timedelta(seconds=30))
            ChatConversation.objects.filter(pk=conversation.pk).update(updated_at=now)
            ChatUsageLedger.objects.create(turn=turn, entry_type="reserve", capability=CAPABILITY,
                llm_calls=1, cost_usd=None, pricing_snapshot={"policy": "complex-chat/v1", "status": "reserved_not_billed"})
            return turn, True

    @staticmethod
    def _locked(turn_id):
        run = ComplexChatRun.objects.select_for_update().filter(turn_id=turn_id).first()
        if run is None:
            raise ComplexRunError("NOT_FOUND")
        turn = ChatTurn.objects.select_for_update().get(pk=turn_id)
        return run, turn

    @staticmethod
    def _event(turn, name, payload):
        turn.sequence += 1
        ChatEvent.objects.create(turn=turn, sequence=turn.sequence, event_type=name, payload=payload)

    def _close(self, run, turn, *, state, code, now):
        run.state, run.error_code = state, code
        run.lease_until = None
        turn.status = "cancelled" if state == "cancelled" else "failed"
        turn.error_code, turn.error_message = code, "Complex answer unavailable."
        turn.completed_at = now
        self._event(turn, "error", {"code": code})
        self._event(turn, "done", {"state": state})
        run.save()
        turn.save()
        ChatUsageLedger.objects.get_or_create(turn=turn, entry_type="settle", defaults={
            "capability": CAPABILITY, "llm_calls": int(run.model_dispatched),
            "tool_calls": run.source_calls,
            "input_tokens": None if run.model_dispatched else 0,
            "output_tokens": None if run.model_dispatched else 0,
            "cost_usd": None if run.model_dispatched else 0,
            "pricing_snapshot": {"policy": "complex-chat/v1", "status": run.cost_status}})

    def acquire(self, turn_id, auth, *, now):
        with transaction.atomic():
            self._active_user(auth, lock=True)
            run, turn = self._locked(turn_id)
            if (turn.tenant_key, turn.principal_id) != (auth.tenant_key, auth.principal_id):
                raise ComplexRunError("NOT_FOUND")
            if run.state in TERMINAL:
                return None
            if turn.status in {"cancel_requested", "cancelled"}:
                self._close(run, turn, state="cancelled", code="CANCELLED", now=now)
                return None
            if run.state == "running" and run.lease_until and now < run.lease_until:
                return None
            if run.model_dispatched:
                self._close(run, turn, state="failed", code="PROVIDER_OUTCOME_UNKNOWN", now=now)
                return None
            if run.execution_deadline and now >= run.execution_deadline or (
                run.state == "queued" and now >= run.queue_deadline
            ):
                self._close(run, turn, state="expired", code="DEADLINE_EXCEEDED", now=now)
                return None
            run.lease_epoch += 1
            run.state, turn.status = "running", "running"
            if run.execution_deadline is None:
                run.execution_deadline = now + timedelta(seconds=120)
            run.lease_until = min(run.execution_deadline, now + timedelta(seconds=30))
            self._event(turn, "meta", {"capability_id": CAPABILITY, "phase": "collecting_evidence"})
            run.save()
            turn.save()
            request = TurnRequest(**turn.request_payload["complex_request"], conversation_id=str(turn.conversation_id))
            if run.request_hash != request_identity(request, request.locale or auth.locale):
                raise ComplexRunError("REQUEST_CHANGED")
            return run.lease_epoch, request, run.execution_deadline

    def _fence(self, run, turn, epoch, auth, now):
        self._active_user(auth)
        if (turn.tenant_key, turn.principal_id) != (auth.tenant_key, auth.principal_id):
            raise ComplexRunError("NOT_FOUND")
        if run.state != "running" or run.lease_epoch != epoch:
            raise ComplexRunError("STALE_LEASE")
        if turn.status != "running":
            raise ComplexRunError("CANCELLED")
        if run.execution_deadline is None or now >= run.execution_deadline or run.lease_until is None or now >= run.lease_until:
            raise ComplexRunError("DEADLINE_EXCEEDED")

    def mark_composition(self, turn_id, epoch, auth, *, now):
        with transaction.atomic():
            run, turn = self._locked(turn_id)
            self._fence(run, turn, epoch, auth, now)
            if run.model_dispatched:
                raise ComplexRunError("PROVIDER_OUTCOME_UNKNOWN")
            run.model_dispatched, run.cost_status = True, "unknown"
            run.lease_until = run.execution_deadline
            self._event(turn, "meta", {"capability_id": CAPABILITY, "phase": "synthesizing"})
            run.save()
            turn.save()
        return True

    def renew(self, turn_id, epoch, auth, *, now):
        with transaction.atomic():
            run, turn = self._locked(turn_id)
            self._fence(run, turn, epoch, auth, now)
            run.lease_until = min(run.execution_deadline, now + timedelta(seconds=30))
            run.save(update_fields=["lease_until", "updated_at"])

    def reserve_source_call(self, turn_id, epoch, auth, *, now):
        with transaction.atomic():
            run, turn = self._locked(turn_id)
            self._fence(run, turn, epoch, auth, now)
            if run.source_calls >= 12:
                raise ComplexRunError("SOURCE_CALL_BUDGET_EXCEEDED")
            run.source_calls += 1
            run.save(update_fields=["source_calls", "updated_at"])

    def publish(self, turn_id, epoch, auth, answer, *, now, revalidate):
        if type(answer) is not Answer or answer.capability_id != CAPABILITY:
            raise ComplexRunError("INVALID_ANSWER")
        record = answer_record(answer)
        if len(json.dumps(record, ensure_ascii=False).encode()) > 1048576:
            raise ComplexRunError("ANSWER_TOO_LARGE")
        with transaction.atomic():
            run, turn = self._locked(turn_id)
            self._fence(run, turn, epoch, auth, now)
            if not revalidate(answer, auth, now=now):
                raise ComplexRunError("SOURCE_AUTHORIZATION_CHANGED")
            meta = answer.routing_metadata.get("complex_chat", {})
            if bool(meta.get("model_call", {}).get("called")) != run.model_dispatched:
                raise ComplexRunError("USAGE_MISMATCH")
            run.state, run.answer_hash = "completed", digest(record)
            run.model_usage = meta
            # Token usage can be confirmed independently of monetary pricing.
            run.cost_status = "unknown" if run.model_dispatched else "not_sent"
            run.lease_until = None
            turn.status, turn.completed_at = "completed", now
            turn.answer_text = answer.text
            turn.answer_payload = {key: value for key, value in record.items() if key not in {"text", "evidence"}}
            turn.answer_payload["complex_answer_hash"] = run.answer_hash
            for item in answer.evidence:
                ChatEvidence.objects.create(turn=turn, evidence_id=item.evidence_id, source_type=item.source_type,
                    source_ref=item.source_ref, claim_scope=item.claim_scope, metadata=item.metadata, accepted=True)
            # SSE stores only progress/terminal metadata. Content is retrieved through guarded GET.
            self._event(turn, "done", {"capability_id": CAPABILITY, "state": answer.state})
            run.save()
            turn.save()
            ChatUsageLedger.objects.get_or_create(turn=turn, entry_type="settle", defaults={
                "capability": CAPABILITY, "llm_calls": int(run.model_dispatched),
                "tool_calls": run.source_calls,
                "input_tokens": meta.get("model_call", {}).get("input_tokens") if run.model_dispatched else 0,
                "output_tokens": meta.get("model_call", {}).get("output_tokens") if run.model_dispatched else 0,
                "cost_usd": None if run.model_dispatched else 0,
                "pricing_snapshot": {"policy": "complex-chat/v1", "status": run.cost_status,
                    "usage_status": meta.get("model_call", {}).get("usage_status"),
                    "fixture": meta.get("model_call", {}).get("fixture") is True}})
            return turn

    def cancel(self, turn_id, auth, *, now):
        with transaction.atomic():
            run, turn = self._locked(turn_id)
            if (turn.tenant_key, turn.principal_id) != (auth.tenant_key, auth.principal_id):
                raise ComplexRunError("NOT_FOUND")
            self._active_user(auth)
            if run.state not in TERMINAL:
                run.cancellation_epoch += 1
                run.lease_epoch += 1
                self._close(run, turn, state="cancelled", code="CANCELLED", now=now)
            return turn

    def fail(self, turn_id, epoch, auth, *, code, now):
        with transaction.atomic():
            run, turn = self._locked(turn_id)
            if run.state in TERMINAL or run.lease_epoch != epoch:
                return turn
            if (turn.tenant_key, turn.principal_id) != (auth.tenant_key, auth.principal_id):
                raise ComplexRunError("NOT_FOUND")
            self._close(run, turn, state="failed", code=code, now=now)
            return turn
