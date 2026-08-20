from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AiRequestIdentity:
    user: object | None
    tenant_key: str
    is_authenticated: bool


def tenant_key_for_user(user) -> str:
    return f"user:{user.pk}"


def tenant_key_for_guest_session(request) -> str:
    if not request.session.session_key:
        request.session.save()
    return f"guest:{request.session.session_key}"


def resolve_ai_identity(request) -> AiRequestIdentity:
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        return AiRequestIdentity(user=user, tenant_key=tenant_key_for_user(user), is_authenticated=True)
    return AiRequestIdentity(user=None, tenant_key=tenant_key_for_guest_session(request), is_authenticated=False)
