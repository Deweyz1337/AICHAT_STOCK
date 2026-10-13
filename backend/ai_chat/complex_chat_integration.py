"""Default-off complex-question execution inside the ordinary Chat surface."""
from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import date
from pathlib import Path
from uuid import UUID

from django.apps import apps
from django.conf import settings
from django.http import JsonResponse, StreamingHttpResponse
from django.utils import timezone

from ai_chat.domain.contracts import Answer
from ai_chat.infrastructure.complex_chat_repository import (
    CAPABILITY,
    ComplexChatRepository,
    ComplexRunError,
    answer_record,
    digest,
    stored_answer,
)

LOGGER = logging.getLogger(__name__)


def _recovery_schedule_ready():
    schedules = getattr(settings, "CELERY_BEAT_SCHEDULE", {})
    if type(schedules) is not dict:
        return False
    return any(type(entry) is dict and entry.get("task") == "ai_chat.complex_chat.recover"
        and type(entry.get("schedule")) in (int, float) and 0 < entry["schedule"] <= 5
        and type(entry.get("options")) is dict and entry["options"].get("queue") == "ai_chat_complex"
        for entry in schedules.values())


def complex_chat_enabled():
    middleware = getattr(settings, "MIDDLEWARE", ())
    routers = getattr(settings, "DATABASE_ROUTERS", ())
    routing_safe = type(routers) in (list, tuple) and (not routers or (
        list(routers) == ["ai_knowledge.db_router.AIKnowledgeDatabaseRouter"]
        and getattr(settings, "AI_KNOWLEDGE_DATABASE_ALIAS", None) == "knowledge"
    ))
    return (getattr(settings, "AI_CHAT_COMPLEX_ENABLED", False) is True
            and getattr(settings, "AI_CHAT_V2_ENABLED", False) is True
            and getattr(settings, "AI_CHAT_COMPLEX_WORKER_ENABLED", False) is True
            and (getattr(settings, "AI_CHAT_COMPLEX_MANUAL_WORKER", False) is True or (
                getattr(settings, "AI_CHAT_V2_ASYNC_EXECUTION", False) is True
                and getattr(settings, "AI_CHAT_COMPLEX_RECOVERY_ENABLED", False) is True
                and _recovery_schedule_ready()))
            and apps.is_installed("ai_chat") and routing_safe
            and getattr(settings, "AI_CHAT_COMPLEX_FINANCIAL_DATABASE_ALIAS", "default") == "default"
            and getattr(settings, "AI_CHAT_COMPLEX_KNOWLEDGE_DATABASE_ALIAS", None) in (
                None, getattr(settings, "AI_KNOWLEDGE_DATABASE_ALIAS", "default"))
            and type(middleware) in (list, tuple)
            and "django.middleware.csrf.CsrfViewMiddleware" in middleware)


def allowed(auth):
    plans = getattr(settings, "AI_CHAT_COMPLEX_ALLOWED_PLANS", ("premium", "enterprise", "internal"))
    return (type(plans) in (list, tuple) and auth.service_plan in plans
            and auth.tenant_key == auth.principal_id and auth.principal_id.startswith("user:"))


def _private(response):
    response["Cache-Control"] = "private, no-store"
    response["Vary"] = "Cookie, Authorization"
    return response


def _error(code, status=400):
    return _private(JsonResponse({"error": {"code": code, "message": "Complex Chat request unavailable."}}, status=status))


def _same_verified_identity(request, auth):
    from ai_chat.research_store.authentication import (
        SharedAuthenticationError,
        shared_user,
    )
    try:
        user = shared_user(request)
    except SharedAuthenticationError:
        return False
    key = f"user:{user.pk}"
    return auth.tenant_key == auth.principal_id == key


def maybe_admit_complex(request, turn_request, auth):
    if not complex_chat_enabled():
        return None
    from ai_chat.application.complex_chat.planner import classify
    if turn_request.capability_id not in (None, CAPABILITY):
        return None
    classification = classify(turn_request)
    if classification.decision == "simple":
        if turn_request.capability_id == CAPABILITY:
            return _error("COMPLEX_SCOPE_REQUIRED")
        return None
    if classification.decision == "out_of_scope" and turn_request.capability_id is None:
        return None
    if not _same_verified_identity(request, auth):
        return _error("UNAUTHENTICATED", 401)
    if not allowed(auth):
        return _error("ENTITLEMENT_REQUIRED", 403)
    # Re-parse only the selected complex branch before any database/model effect.
    if len(request.body) > 32768 or request.content_type != "application/json":
        return _error("INVALID_REQUEST")
    def unique_fields(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON field")
            result[key] = value
        return result
    try:
        raw = json.loads(request.body, object_pairs_hook=unique_fields)
        fields = {"text", "idempotency_key", "conversation_id", "capability_id", "ticker", "known_as_of", "locale"}
        if type(raw) is not dict or set(raw) - fields:
            return _error("INVALID_REQUEST")
        for field in fields:
            if field in raw and raw[field] is not None and type(raw[field]) is not str:
                return _error("INVALID_REQUEST")
        if raw.get("known_as_of"):
            cutoff = raw["known_as_of"]
            if len(cutoff) != 10 or date.fromisoformat(cutoff).isoformat() != cutoff:
                return _error("INVALID_REQUEST")
        if raw.get("conversation_id"):
            UUID(raw["conversation_id"])
        if raw.get("idempotency_key") and request.headers.get("Idempotency-Key") \
                and raw["idempotency_key"] != request.headers["Idempotency-Key"]:
            return _error("INVALID_REQUEST")
        if turn_request.conversation_id:
            turn_request = _followup_scope(turn_request, auth)
        turn, created = ComplexChatRepository().admit(auth, turn_request, now=timezone.now(),
            pending_limit=getattr(settings, "AI_CHAT_COMPLEX_PENDING_LIMIT", 2))
    except (ValueError, TypeError) as exc:
        code = getattr(exc, "code", "INVALID_REQUEST")
        return _error(code, {"IDEMPOTENCY_CONFLICT": 409, "QUEUE_FULL": 429, "NOT_FOUND": 404}.get(code, 400))
    if getattr(settings, "AI_CHAT_V2_ASYNC_EXECUTION", False) is True:
        try:
            from ai_chat.complex_chat_tasks import enqueue_complex_chat_turn
            if turn.status == "queued":
                enqueue_complex_chat_turn(str(turn.id))
        except Exception:  # noqa: BLE001 - preserve durable outbox on any broker failure
            return _private(JsonResponse({"turn_id": str(turn.id), "conversation_id": str(turn.conversation_id),
                "status": turn.status, "error": {"code": "QUEUE_UNAVAILABLE", "retryable": True}}, status=503))
    from ai_chat.views import _turn_payload
    return _private(JsonResponse(_turn_payload(turn), status=202 if created else 200))


def _followup_scope(query, auth):
    """Inherit only source axes from a currently readable owned answer."""
    from ai_chat.models import ChatTurn
    replay = ChatTurn.objects.filter(tenant_key=auth.tenant_key, principal_id=auth.principal_id,
        idempotency_key=query.idempotency_key, capability=CAPABILITY).first()
    if replay is not None:
        original = replay.request_payload.get("complex_request", {})
        return replace(query, context=original.get("context", {}), known_as_of=query.known_as_of or original.get("known_as_of"))
    previous = ChatTurn.objects.filter(conversation_id=query.conversation_id,
        tenant_key=auth.tenant_key, principal_id=auth.principal_id,
        capability=CAPABILITY, status="completed").order_by("-created_at").first()
    if previous is None:
        return query
    answer = guarded_complex_answer(previous)
    if answer.degradation == "source_authorization_changed":
        return query
    entities, periods = set(), set()
    for receipt in answer.evidence:
        candidate = receipt.metadata.get("complex_candidate", {})
        if type(candidate) is not dict:
            continue
        if candidate.get("entity_id"):
            entities.add(candidate["entity_id"])
        if candidate.get("period_start") and candidate.get("period_end"):
            start, end = date.fromisoformat(candidate["period_start"]), date.fromisoformat(candidate["period_end"])
            if start == date(end.year, 1, 1) and end == date(end.year, 12, 31):
                periods.add(str(end.year))
            else:
                quarter = (end.month - 1) // 3 + 1
                endings = ((3, 31), (6, 30), (9, 30), (12, 31))
                if start == date(end.year, quarter * 3 - 2, 1) and (end.month, end.day) == endings[quarter - 1]:
                    periods.add(f"{end.year}-Q{quarter}")
    context = dict(query.context or {})
    from ai_chat.application.complex_chat.planner import build_plan
    explicit_scope = build_plan(query)
    if not explicit_scope.entities and 0 < len(entities) <= 2:
        context["complex_entities"] = sorted(entities)
    if not explicit_scope.periods and 0 < len(periods) <= 2:
        context["complex_periods"] = sorted(periods)
    return replace(query, context=context,
                   known_as_of=query.known_as_of or previous.request_payload.get("complex_request", {}).get("known_as_of"))


def build_complex_executor(auth):
    """Construct direct source ports; missing authority makes them fail closed."""
    from ai_chat.application.complex_chat.executor import ComplexChatExecutor
    from ai_chat.infrastructure.complex_chat_sources import ComplexChatSources
    source_authority, source_identity = configured_source_boundary()
    financial = documents = relationships = None
    if source_authority is not None and source_identity is not None:
        from ai_chat.infrastructure.graph import DjangoRelationshipKnowledgeRepository
        from ai_chat.infrastructure.knowledge import (
            DjangoFinancialNoteKnowledgeRepositoryV2,
        )
        from ai_chat.infrastructure.local_structured import (
            LocalStructuredFinancialRepository,
        )
        source_context = getattr(source_authority, "source_context", None)
        source_auth = source_context(auth, now=timezone.now()) if callable(source_context) else auth
        if source_auth is None:
            return ComplexChatExecutor(source_port=None, source_authority=source_authority, composer=None)
        financial = LocalStructuredFinancialRepository(
            tenant_key=source_auth.tenant_key,
            corpus_id=getattr(settings, "AI_CHAT_COMPLEX_CORPUS_ID", None),
            database_alias=getattr(settings, "AI_CHAT_COMPLEX_FINANCIAL_DATABASE_ALIAS", "default"))
        if getattr(settings, "AI_CHAT_R2_DOCUMENT_ENABLED", False) is True:
            documents = DjangoFinancialNoteKnowledgeRepositoryV2(corpus_id=getattr(settings, "AI_CHAT_COMPLEX_CORPUS_ID", None))
        if getattr(settings, "AI_CHAT_R3_RELATIONSHIP_ENABLED", False) is True:
            relationships = DjangoRelationshipKnowledgeRepository(corpus_id=getattr(settings, "AI_CHAT_COMPLEX_CORPUS_ID", None))
    bridge = ComplexChatSources(financial=financial, document=documents,
        relationship=relationships, identity_resolver=source_identity, source_authority=source_authority,
        graph_coverage=getattr(settings, "AI_CHAT_COMPLEX_GRAPH_COVERAGE", None))
    # The model adapter is constructed only at execution, never for history reads.
    composer = None
    config = getattr(settings, "AI_CHAT_COMPLEX_MODEL_CONFIG", {})
    if type(config) is dict and config.get("enabled") is True:
        from ai_chat.infrastructure.complex_chat_model import (
            ProviderComposer,
            ProviderComposerConfig,
        )
        from ai_chat.infrastructure.complex_chat_transport import (
            RequestsComposerTransport,
        )
        composer_config = ProviderComposerConfig(enabled=config.get("enabled") is True,
            provider_id=config.get("provider_id", ""), model=config.get("model", ""),
            credential_ref=config.get("credential_ref", ""))
        composer = ProviderComposer(composer_config, RequestsComposerTransport(config))
    return ComplexChatExecutor(source_port=bridge, source_authority=source_authority, composer=composer)


def configured_source_boundary():
    """Dedicated explicit configuration, independent of the old preparation run."""
    authority = getattr(settings, "AI_CHAT_COMPLEX_SOURCE_AUTHORITY", None)
    identity = getattr(settings, "AI_CHAT_COMPLEX_SOURCE_IDENTITY", None)
    if authority is not None or identity is not None:
        return authority, identity
    policy_path = getattr(settings, "AI_CHAT_COMPLEX_SOURCE_POLICY_PATH", None)
    corpus = getattr(settings, "AI_CHAT_COMPLEX_CORPUS_ID", None)
    if type(policy_path) is not str or type(corpus) is not str or not corpus:
        return None, None
    path = Path(policy_path)
    if not path.is_absolute() or path.suffix.lower() != ".json":
        return None, None
    from ai_chat.infrastructure.complex_chat_authority import (
        JsonFileSourcePolicyLoader,
        TrustedComplexChatAuthority,
    )
    from ai_chat.infrastructure.complex_chat_records import DjangoComplexChatRecords
    records = DjangoComplexChatRecords(corpus_id=corpus,
        financial_database_alias=getattr(settings, "AI_CHAT_COMPLEX_FINANCIAL_DATABASE_ALIAS", "default"),
        knowledge_database_alias=getattr(settings, "AI_CHAT_COMPLEX_KNOWLEDGE_DATABASE_ALIAS", None),
        source_policy_key=getattr(settings, "AI_CHAT_COMPLEX_SOURCE_POLICY_KEY", None))
    trusted = TrustedComplexChatAuthority(repository=records, policy_loader=JsonFileSourcePolicyLoader(path),
        authorization_epoch_resolver=getattr(settings, "AI_CHAT_COMPLEX_AUTHORIZATION_EPOCH_RESOLVER", None))
    records.source_tenant_resolver = trusted.source_context
    return trusted, trusted


def revalidate_complex_answer(answer, auth, *, now, visibility=None):
    if not complex_chat_enabled() or not allowed(auth):
        return False
    try:
        from django.contrib.auth import get_user_model

        from ai_chat.application.authorization import authenticated_context
        user = get_user_model().objects.using("default").get(pk=int(auth.principal_id.removeprefix("user:")), is_active=True)
        current = authenticated_context(user, locale=auth.locale)
        if not allowed(current) or (current.tenant_key, current.principal_id, current.policy_version) != (
                auth.tenant_key, auth.principal_id, auth.policy_version):
            return False
        auth = current
    except Exception:  # noqa: BLE001 - unavailable current authorization always denies
        return False
    from ai_chat.application.complex_chat.evidence import revalidate_answer
    authority, _ = configured_source_boundary()
    if authority is not None and visibility is not None:
        class ObservedAuthority:
            def current_grant(self, candidate, owner, *, now):
                grant = authority.current_grant(candidate, owner, now=now)
                visibility.append(grant.valid_until)
                if grant.anchor_valid_until is not None:
                    visibility.append(grant.anchor_valid_until)
                return grant
        observed = ObservedAuthority()
    else:
        observed = authority
    return revalidate_answer(answer, auth, observed, now=now)


def execute_complex_turn(turn_id, *, executor=None, clock=None):
    """Worker/CLI seam. No provider retry after a durable dispatch marker."""
    from ai_chat.application.authorization import worker_context_for_turn
    from ai_chat.models import ChatTurn
    if not complex_chat_enabled() or getattr(settings, "AI_CHAT_COMPLEX_WORKER_ENABLED", False) is not True:
        return {"turn_id": str(turn_id), "status": "disabled"}
    clock = clock or timezone.now
    turn = ChatTurn.objects.select_related("conversation").filter(pk=turn_id, capability=CAPABILITY).first()
    if turn is None:
        return {"turn_id": str(turn_id), "status": "not_found"}
    repository = ComplexChatRepository()
    try:
        auth = worker_context_for_turn(turn)
        if not allowed(auth):
            raise ComplexRunError("AUTHORIZATION_CHANGED")
    except Exception:  # noqa: BLE001 - revoked/unavailable user closes without dispatch
        from ai_chat.domain.contracts import AuthorizationContext
        denied = AuthorizationContext(tenant_key=turn.tenant_key, principal_id=turn.principal_id)
        run = turn.complex_run
        repository.fail(turn_id, run.lease_epoch, denied, code="AUTHORIZATION_CHANGED", now=clock())
        return {"turn_id": str(turn_id), "status": "failed"}
    try:
        lease = repository.acquire(turn_id, auth, now=clock())
    except ComplexRunError as exc:
        return {"turn_id": str(turn_id), "status": "rejected", "error_code": exc.code}
    if lease is None:
        turn.refresh_from_db()
        return {"turn_id": str(turn_id), "status": turn.status}
    epoch, request, deadline = lease
    original_source = None
    try:
        executor = executor or build_complex_executor(auth)
        original_source = executor.source_port
        def current_clock():
            value = clock()
            if value >= deadline:
                raise ComplexRunError("DEADLINE_EXCEEDED")
            repository.renew(turn_id, epoch, auth, now=value)
            return value
        class TrackedSource:
            def __init__(self, source):
                self.source = source

            def retrieve(self, obligation, query, owner, *, now, max_attempts=1):
                current = worker_context_for_turn(turn)
                if not allowed(current) or (current.tenant_key, current.principal_id, current.policy_version) != (
                        owner.tenant_key, owner.principal_id, owner.policy_version):
                    raise ComplexRunError("AUTHORIZATION_CHANGED")
                repository.reserve_source_call(turn_id, epoch, current, now=current_clock())
                return self.source.retrieve(obligation, query, current, now=now, max_attempts=max_attempts)
        if executor.source_port is not None:
            executor.source_port = TrackedSource(executor.source_port)
        def before_composition():
            current = worker_context_for_turn(turn)
            if not allowed(current):
                raise ComplexRunError("AUTHORIZATION_CHANGED")
            return repository.mark_composition(turn_id, epoch, current, now=current_clock())
        answer = executor.execute(request, auth, clock=current_clock, before_composition=before_composition,
                                  execution_deadline=deadline)
        current_auth = worker_context_for_turn(turn)
        if not allowed(current_auth):
            raise ComplexRunError("AUTHORIZATION_CHANGED")
        repository.publish(turn_id, epoch, current_auth, answer, now=current_clock(), revalidate=revalidate_complex_answer)
    except Exception as exc:  # noqa: BLE001 - persist unknown provider outcomes without retry
        repository.fail(turn_id, epoch, auth, code=getattr(exc, "code", "COMPLEX_EXECUTION_FAILED"), now=clock())
    finally:
        if executor is not None:
            executor.source_port = original_source
    turn.refresh_from_db()
    return {"turn_id": str(turn_id), "status": turn.status}


def guarded_complex_answer(turn, *, visibility=None):
    """Validate stored answer bytes and current rights on every read/context use."""
    if turn.capability != CAPABILITY:
        return None
    try:
        from ai_chat.application.authorization import worker_context_for_turn
        from ai_chat.models import ComplexChatRun
        answer = stored_answer(turn)
        run = ComplexChatRun.objects.get(turn=turn)
        from ai_chat.domain.contracts import TurnRequest
        from ai_chat.infrastructure.complex_chat_repository import request_identity
        request = TurnRequest(**turn.request_payload["complex_request"], conversation_id=str(turn.conversation_id))
        if (turn.status == "completed" and run.state == "completed"
                and run.request_hash == request_identity(request, turn.conversation.locale)
                and digest(answer_record(answer)) == run.answer_hash == turn.answer_payload.get("complex_answer_hash")
                and revalidate_complex_answer(answer, worker_context_for_turn(turn), now=timezone.now(), visibility=visibility)):
            return answer
    except Exception as exc:  # noqa: BLE001 - history is fail-closed on any corrupt/unavailable record
        LOGGER.debug("Complex Chat read denied: %s", type(exc).__name__)
    return Answer("insufficient", "Câu trả lời này hiện không còn đủ điều kiện mở; cần kiểm lại nguồn hoặc quyền truy cập.",
                  CAPABILITY, degradation="source_authorization_changed", routing_metadata={"selected_routes": ["R4"]})


def complex_events_response(turn):
    """Short SSE window carries no source text; the client reconciles with GET."""
    phase = "completed" if turn.status == "completed" else "processing"
    data = {"capability_id": CAPABILITY, "phase": phase, "sequence": turn.sequence}
    event = "done" if turn.status in {"completed", "failed", "cancelled"} else "meta"
    payload = f"id: {turn.sequence}\nevent: {event}\ndata: {json.dumps(data)}\n\n"
    return _private(StreamingHttpResponse([payload.encode()], content_type="text/event-stream"))
