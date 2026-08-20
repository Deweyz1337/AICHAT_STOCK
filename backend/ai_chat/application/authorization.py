"""Authorization resolution shared by the HTTP and worker boundaries.

Chat turns are durable, so the authorization captured at admission is only a
snapshot for audit.  A worker must resolve the principal again before doing
any work; otherwise a premium entitlement revoked while a turn is queued would
still be honored.  This module deliberately maps every unrecognised or
unavailable entitlement to the least privileged ``free`` plan.  It never
silently upgrades a normal authenticated user to ``internal``.
"""

from __future__ import annotations

import logging

from django.contrib.auth import get_user_model
from django.db import DatabaseError

from ai_chat.domain.contracts import AuthorizationContext
from platform_ai.access import active_service_plan_grant


LOGGER = logging.getLogger(__name__)


class ChatAuthorizationError(PermissionError):
    """A durable turn can no longer be authorized for execution."""

    def __init__(self, code: str = "AUTHORIZATION_REQUIRED", detail: str = "authorization_unavailable"):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def tenant_key_for_user(user: object) -> str:
    """Return the canonical user-scoped tenant key used by the AI surfaces."""

    user_id = getattr(user, "pk", None)
    if user_id is None:
        raise ChatAuthorizationError(detail="authenticated_user_has_no_id")
    return f"user:{user_id}"


def service_plan_for_user(user: object) -> str:
    """Resolve the least-privileged plan for an authenticated user.

    ``accounts.User`` intentionally has no ``service_plan`` field.  Premium
    access is represented by the platform entitlement adapter; only
    superusers are treated as internal.  Ordinary staff still need an
    explicit premium entitlement.  Missing platform tables, unknown tiers,
    and entitlement lookup failures all fail closed to ``free``.
    """

    if not getattr(user, "is_authenticated", False):
        return "free"
    if not getattr(user, "is_active", True):
        raise ChatAuthorizationError(detail="inactive_user")
    if getattr(user, "is_superuser", False):
        return "internal"

    try:
        grant = active_service_plan_grant(getattr(user, "pk", None))
        if grant is None:
            return "free"
        if grant.tier == "premium":
            # Match the entitlement API's verified-email gate.  A premium
            # row that requires verification is not usable until verified.
            if grant.requires_verified_email and not getattr(
                user, "email_verified_at", None
            ):
                return "free"
            return "premium"
        # ``low`` and any future/unknown tier are deliberately non-privileged.
        return "free"
    except (DatabaseError, ImportError, LookupError) as exc:
        # Do not expose schema/provider details to the client.  Logging the
        # exception class is sufficient for operations while preserving the
        # fail-closed access decision.
        LOGGER.warning("chat entitlement lookup failed closed: %s", type(exc).__name__)
        return "free"


def authenticated_context(user: object, *, locale: str) -> AuthorizationContext:
    """Build a current context for an authenticated Django user."""

    if not getattr(user, "is_authenticated", False):
        raise ChatAuthorizationError(code="UNAUTHENTICATED", detail="user_required")
    return AuthorizationContext(
        tenant_key=tenant_key_for_user(user),
        principal_id=tenant_key_for_user(user),
        service_plan=service_plan_for_user(user),
        locale=locale,
    )


def worker_context_for_turn(turn) -> AuthorizationContext:
    """Re-resolve a durable turn's principal immediately before execution.

    Guest turns retain their public scope.  Authenticated turns must resolve to
    the same canonical user/tenant pair that was recorded at admission; a
    changed or deleted principal is rejected rather than executing under the
    persisted plan snapshot.
    """

    payload = turn.request_payload or {}
    locale = str(payload.get("locale") or turn.conversation.locale or "vi")
    principal_id = str(turn.principal_id or "")
    if principal_id.startswith("guest:"):
        if str(turn.tenant_key) != "public":
            raise ChatAuthorizationError(detail="guest_tenant_mismatch")
        return AuthorizationContext(
            tenant_key="public",
            principal_id=principal_id,
            service_plan="free",
            locale=locale,
        )

    if not principal_id.startswith("user:"):
        raise ChatAuthorizationError(detail="unknown_principal_namespace")
    raw_user_id = principal_id.partition(":")[2]
    if not raw_user_id:
        raise ChatAuthorizationError(detail="empty_user_principal")
    User = get_user_model()
    try:
        user = User.objects.get(pk=raw_user_id)
    except (User.DoesNotExist, ValueError, TypeError) as exc:
        raise ChatAuthorizationError(code="UNAUTHENTICATED", detail="user_not_found") from exc

    current = authenticated_context(user, locale=locale)
    if current.principal_id != principal_id or current.tenant_key != str(turn.tenant_key):
        raise ChatAuthorizationError(code="AUTHORIZATION_CHANGED", detail="principal_scope_changed")
    return current
