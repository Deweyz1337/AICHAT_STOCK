"""Default-off bridge between authenticated Chat and source preparation."""

from datetime import date
import re

from django.conf import settings
from django.http import JsonResponse
from django.urls import include, path
from django.views.decorators.csrf import ensure_csrf_cookie

from .research_store.authentication import SharedAuthenticationError, shared_user


_SCOPE_KEYS = frozenset({"entity_ids", "period_start", "period_end"})
_ENTITY_ID = re.compile(r"[A-Z0-9][A-Z0-9._-]{0,15}\Z", re.ASCII)
_PINNED_KNOWLEDGE_ROUTER = "ai_knowledge.db_router.AIKnowledgeDatabaseRouter"


def _shared_database_routing_is_safe():
    """Allow default-only routing or the pinned knowledge-only G2 router."""

    routers = settings.DATABASE_ROUTERS
    if type(routers) not in (list, tuple):
        return False
    if not routers:
        return True
    if len(routers) != 1 or type(routers[0]) is not str:
        return False
    if routers[0] != _PINNED_KNOWLEDGE_ROUTER:
        return False
    if getattr(settings, "AI_KNOWLEDGE_DATABASE_ALIAS", None) != "knowledge":
        return False
    databases = settings.DATABASES
    if type(databases) is not dict or "default" not in databases or "knowledge" not in databases:
        return False
    knowledge = databases["knowledge"]
    return (
        type(knowledge) is dict
        and type(knowledge.get("ENGINE")) is str
        and bool(knowledge["ENGINE"])
        and "NAME" in knowledge
        and knowledge["NAME"] not in (None, "")
    )


def research_chat_workspace_enabled():
    """Return whether the explicitly opted-in shared-auth bridge is safe to expose.

    This is deliberately a settings-only predicate. It does not import research
    models, inspect source configuration, or touch a database/provider.
    """

    try:
        installed = settings.INSTALLED_APPS
        middleware = settings.MIDDLEWARE
        return (
            settings.AI_CHAT_RESEARCH_SOURCE_WORKSPACE_ENABLED is True
            and any(
                item in installed
                for item in (
                    "ai_chat.research_store",
                    "ai_chat.research_store.apps.ResearchStoreConfig",
                )
            )
            and settings.RESEARCH_ENABLED is True
            and settings.RESEARCH_LIVE_MODE is True
            and settings.RESEARCH_FIXTURE_MODE is False
            and settings.RESEARCH_SOURCE_ONLY_MODE is True
            and settings.AI_CHAT_RESEARCH_SHARED_AUTH_STATE is True
            and settings.RESEARCH_DATABASE_ALIAS == "default"
            and _shared_database_routing_is_safe()
            and type(middleware) in (list, tuple)
            and "django.middleware.csrf.CsrfViewMiddleware" in middleware
            and settings.CSRF_COOKIE_NAME == "csrftoken"
            and settings.CSRF_COOKIE_HTTPONLY is False
            and settings.CSRF_USE_SESSIONS is False
        )
    except (AttributeError, TypeError):
        return False


def research_chat_urlpatterns():
    """Expose only the source capabilities/preparation API under the AI root."""

    if not research_chat_workspace_enabled():
        return []
    return [path("api/v2/ai/", include("ai_chat.research_store.urls_sources"))]


def _validated_scope(value):
    if type(value) is not dict or set(value) != _SCOPE_KEYS:
        return None
    entities = value.get("entity_ids")
    if type(entities) not in (list, tuple) or not 1 <= len(entities) <= 2:
        return None
    if any(type(item) is not str or not _ENTITY_ID.fullmatch(item) for item in entities):
        return None
    if len(set(entities)) != len(entities):
        return None
    try:
        start_text = value["period_start"]
        end_text = value["period_end"]
        if type(start_text) is not str or type(end_text) is not str:
            return None
        start = date.fromisoformat(start_text)
        end = date.fromisoformat(end_text)
    except (TypeError, ValueError, OverflowError):
        return None
    if start.isoformat() != start_text or end.isoformat() != end_text:
        return None
    if start != date(end.year, 1, 1) or end != date(end.year, 12, 31):
        return None
    return {
        "entity_ids": list(entities),
        "period_start": start_text,
        "period_end": end_text,
    }


def _lookup_owner(principal_id):
    # Keep the model import and query behind feature, scope, and auth checks.
    from .research_store.models import ResearchOwner

    return ResearchOwner.objects.using("default").filter(
        tenant_id=f"user:{principal_id}", principal_id=principal_id
    ).first()


def _catalog_objectives():
    from .application.research.preparation_catalog import objective_options

    return [
        {
            "objective_id": item["objective_id"],
            "label": item["label"],
            "period_kind": item["period_kind"],
            "period_label": item["period_label"],
        }
        for item in objective_options()
    ]


def _workspace_response(
    *,
    enabled=False,
    principal_id=None,
    scope=None,
    objectives=(),
    unavailable_reason,
):
    response = JsonResponse(
        {
            "schema_version": "research-chat-workspace/v1",
            "enabled": bool(enabled),
            "source_validated": False,
            "model_calls": 0,
            "provider_required_for_report": True,
            "principal_id": principal_id,
            "scope": scope,
            "objectives": list(objectives),
            "bounds": {"max_objectives": 3, "max_entities": 2},
            "unavailable_reason": unavailable_reason,
        }
    )
    response["Cache-Control"] = "private, no-store"
    response["Vary"] = "Cookie, Authorization"
    return response


@ensure_csrf_cookie
def workspace_context(request):
    """Return configured source-preparation context without claiming readiness."""

    if request.method != "GET":
        response = _workspace_response(unavailable_reason="method_not_allowed")
        response.status_code = 405
        response["Allow"] = "GET"
        return response
    if not research_chat_workspace_enabled():
        return _workspace_response(unavailable_reason="feature_disabled")

    scope = _validated_scope(getattr(settings, "RESEARCH_CHAT_PREPARATION_SCOPE", None))
    if scope is None:
        return _workspace_response(unavailable_reason="invalid_scope")
    try:
        user = shared_user(request)
    except SharedAuthenticationError:
        return _workspace_response(unavailable_reason="authentication_required")

    principal_id = str(getattr(user, "pk", ""))
    if not principal_id:
        return _workspace_response(unavailable_reason="authentication_required")
    try:
        owner = _lookup_owner(principal_id)
    except Exception:
        return _workspace_response(
            principal_id=principal_id,
            unavailable_reason="authorization_unavailable",
        )
    if owner is None or owner.allowed is not True:
        return _workspace_response(
            principal_id=principal_id,
            unavailable_reason="authorization_changed",
        )
    try:
        objectives = _catalog_objectives()
    except Exception:
        return _workspace_response(
            principal_id=principal_id,
            unavailable_reason="catalog_unavailable",
        )
    return _workspace_response(
        enabled=True,
        principal_id=principal_id,
        scope=scope,
        objectives=objectives,
        unavailable_reason=None,
    )
