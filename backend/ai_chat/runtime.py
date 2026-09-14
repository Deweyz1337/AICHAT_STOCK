"""Runtime dependency probes and configuration checks for Chat v2.

The Chat process is deliberately fail-closed when asynchronous execution is
enabled: a database-only readiness result is not enough to accept a turn that
cannot reach its broker.  These helpers avoid exposing credentials and keep
live probes out of Django import/startup paths.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from celery import current_app
from django.conf import settings
from django.core.cache import cache, caches
from django.db import connections


def _probe_database() -> tuple[bool, str | None]:
    try:
        with connections["default"].cursor() as cursor:
            cursor.execute("SELECT 1")
            if cursor.fetchone() != (1,):
                return False, "select_failed"
        # SELECT 1 does not prove that Chat migrations are present. A cheap
        # existence read catches a release that restarted before migrations.
        from ai_chat.models import ChatTurn

        ChatTurn.objects.only("pk").first()
        return True, None
    except Exception as exc:  # pragma: no cover - exact driver error is runtime-specific
        return False, type(exc).__name__


def _probe_structured_database() -> tuple[bool, str | None]:
    """Prove that the configured local R1 projection has been migrated."""

    alias = str(getattr(settings, "AI_CHAT_STRUCTURED_DATABASE_ALIAS", "default"))
    try:
        from ai_chat.models import LocalStructuredFinancialFact

        LocalStructuredFinancialFact.objects.using(alias).only("pk").first()
        return True, None
    except Exception as exc:  # pragma: no cover - exact driver error is runtime-specific
        return False, type(exc).__name__


def _probe_knowledge_database() -> tuple[bool, str | None]:
    """Prove that the configured R2 connection has its migrated schema."""

    alias = str(getattr(settings, "AI_KNOWLEDGE_DATABASE_ALIAS", "default"))
    try:
        with connections[alias].cursor() as cursor:
            cursor.execute("SELECT 1")
            if cursor.fetchone() != (1,):
                return False, "select_failed"
        from ai_knowledge.models import KnowledgeDocumentVersion

        KnowledgeDocumentVersion.objects.using(alias).only("pk").first()
        return True, None
    except Exception as exc:  # pragma: no cover - exact driver error is runtime-specific
        return False, type(exc).__name__


def _probe_cache() -> tuple[bool, str | None]:
    """Verify that the shared cache can round-trip an admission token.

    ``django-redis`` is configured with ``IGNORE_EXCEPTIONS`` for legacy UI
    cache callers.  Chat cannot treat that fallback as healthy, so this probe
    explicitly requires a write followed by a matching read and delete.
    """

    key = f"ai_chat:v2:readiness:{uuid4().hex}"
    value = uuid4().hex
    try:
        try:
            backend = caches["ai_chat"]
        except Exception:
            backend = cache
        backend.set(key, value, timeout=10)
        healthy = backend.get(key) == value
        backend.delete(key)
        return healthy, None if healthy else "round_trip_failed"
    except Exception as exc:  # pragma: no cover - backend-specific
        return False, type(exc).__name__


def _probe_broker() -> tuple[bool, str | None]:
    """Open the configured Celery broker connection without publishing work."""

    connection_obj = None
    try:
        connection_obj = current_app.connection_for_read()
        connection_obj.ensure_connection(max_retries=0)
        return True, None
    except Exception as exc:  # pragma: no cover - broker-specific
        return False, type(exc).__name__
    finally:
        if connection_obj is not None:
            connection_obj.close()


def runtime_status(*, probe_broker: bool = True) -> dict[str, Any]:
    """Return safe dependency status for readiness and ops diagnostics."""

    database_ok, database_error = _probe_database()
    structured_required = bool(
        getattr(settings, "AI_CHAT_STRUCTURED_DATABASE_REQUIRED", False)
    )
    knowledge_required = bool(
        getattr(settings, "AI_CHAT_KNOWLEDGE_DATABASE_REQUIRED", False)
    )
    structured_ok, structured_error = (
        _probe_structured_database() if structured_required else (True, None)
    )
    knowledge_ok, knowledge_error = (
        _probe_knowledge_database() if knowledge_required else (True, None)
    )
    hybrid_enabled = bool(getattr(settings, "AI_CHAT_R2_HYBRID_ENABLED", False))
    if hybrid_enabled:
        from ai_chat.infrastructure.hybrid_retrieval import hybrid_readiness
        retrieval = hybrid_readiness()
    else:
        retrieval = {"ok": True, "mode": "lexical"}
    cache_ok, cache_error = _probe_cache()
    async_enabled = bool(
        getattr(settings, "AI_CHAT_V2_ENABLED", False)
        and getattr(settings, "AI_CHAT_V2_ASYNC_EXECUTION", True)
    )
    config_errors = validate_runtime_config(settings)
    broker_ok, broker_error = (True, None)
    if probe_broker and async_enabled:
        broker_ok, broker_error = _probe_broker()
    required_ok = (
        database_ok
        and structured_ok
        and knowledge_ok
        and retrieval["ok"]
        and not config_errors
        and (not async_enabled or (cache_ok and broker_ok))
    )
    return {
        "ready": required_ok,
        "retrieval": retrieval,
        "database": {"ok": database_ok, **({"error": database_error} if database_error else {})},
        "structured_database": {
            "ok": structured_ok,
            "required": structured_required,
            "alias": str(getattr(settings, "AI_CHAT_STRUCTURED_DATABASE_ALIAS", "default")),
            **({"error": structured_error} if structured_error else {}),
        },
        "knowledge_database": {
            "ok": knowledge_ok,
            "required": knowledge_required,
            "alias": str(getattr(settings, "AI_KNOWLEDGE_DATABASE_ALIAS", "default")),
            **({"error": knowledge_error} if knowledge_error else {}),
        },
        "cache": {"ok": cache_ok, **({"error": cache_error} if cache_error else {})},
        "broker": {"ok": broker_ok, **({"error": broker_error} if broker_error else {})},
        "async_execution": async_enabled,
        "worker_required": async_enabled,
        "config_errors": config_errors,
    }


def validate_runtime_config(settings_obj: Any) -> list[str]:
    """Return deployment-blocking Chat configuration errors.

    The function is intentionally pure and does not contact Redis/DB.  It is
    used by Django's system checks and the explicit bootstrap command.
    """

    errors: list[str] = []
    enabled = bool(getattr(settings_obj, "AI_CHAT_V2_ENABLED", False))
    async_execution = bool(getattr(settings_obj, "AI_CHAT_V2_ASYNC_EXECUTION", True))
    worker_enabled = bool(getattr(settings_obj, "AI_CHAT_WORKER_ENABLED", False))
    if enabled and async_execution and not worker_enabled:
        errors.append("AI_CHAT_V2_ASYNC_EXECUTION=True requires AI_CHAT_WORKER_ENABLED=True")
    queue = str(getattr(settings_obj, "AI_CHAT_CELERY_QUEUE", "")).strip()
    if enabled and async_execution and not queue:
        errors.append("AI_CHAT_CELERY_QUEUE must be non-empty for asynchronous Chat")
    concurrency = int(getattr(settings_obj, "AI_CHAT_CELERY_CONCURRENCY", 0) or 0)
    if worker_enabled and concurrency < 1:
        errors.append("AI_CHAT_CELERY_CONCURRENCY must be >= 1 when AI_CHAT_WORKER_ENABLED=True")
    max_retries = int(getattr(settings_obj, "AI_CHAT_QUEUE_MAX_RETRIES", 0) or 0)
    if max_retries < 0:
        errors.append("AI_CHAT_QUEUE_MAX_RETRIES must be >= 0")
    retry_delay = int(getattr(settings_obj, "AI_CHAT_QUEUE_RETRY_BASE_SEC", 0) or 0)
    if retry_delay < 1:
        errors.append("AI_CHAT_QUEUE_RETRY_BASE_SEC must be >= 1")
    ttl = int(getattr(settings_obj, "AI_CHAT_V2_INFLIGHT_TTL_SEC", 0) or 0)
    hard_limit = int(getattr(settings_obj, "AI_CHAT_TASK_TIME_LIMIT", 0) or 0)
    margin = int(getattr(settings_obj, "AI_CHAT_V2_INFLIGHT_MARGIN_SEC", 0) or 0)
    if enabled and async_execution and ttl < hard_limit + margin:
        errors.append("AI_CHAT_V2_INFLIGHT_TTL_SEC must cover AI_CHAT_TASK_TIME_LIMIT plus AI_CHAT_V2_INFLIGHT_MARGIN_SEC")
    conversation_page_max = int(getattr(settings_obj, "AI_CHAT_CONVERSATION_PAGE_MAX", 0) or 0)
    history_page_max = int(getattr(settings_obj, "AI_CHAT_HISTORY_PAGE_MAX", 0) or 0)
    offset_max = int(getattr(settings_obj, "AI_CHAT_PAGE_OFFSET_MAX", 0) or 0)
    if conversation_page_max < 1:
        errors.append("AI_CHAT_CONVERSATION_PAGE_MAX must be >= 1")
    if history_page_max < 1:
        errors.append("AI_CHAT_HISTORY_PAGE_MAX must be >= 1")
    if offset_max < 1:
        errors.append("AI_CHAT_PAGE_OFFSET_MAX must be >= 1")
    return errors
