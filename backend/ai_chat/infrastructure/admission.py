from __future__ import annotations

import hashlib
import secrets

from django.conf import settings
from django.core.cache import cache, caches

from ai_chat.domain.contracts import AuthorizationContext


class DjangoCacheAdmission:
    """Bounded per-principal execution lease for inline or Celery workers."""

    def acquire(self, auth: AuthorizationContext) -> str | None:
        token = secrets.token_urlsafe(18)
        ttl = max(5, int(getattr(settings, "AI_CHAT_V2_INFLIGHT_TTL_SEC", 45)))
        key = self._key(auth)
        backend = self._backend()
        return token if backend.add(key, token, timeout=ttl) else None

    def release(self, auth: AuthorizationContext, token: str) -> None:
        key = self._key(auth)
        backend = self._backend()
        if backend.get(key) == token:
            backend.delete(key)

    @staticmethod
    def _backend():
        try:
            return caches["ai_chat"]
        except Exception:
            # Focused local/test settings may define only Django's default
            # cache. Production settings always provide the isolated alias.
            return cache

    @staticmethod
    def _key(auth: AuthorizationContext) -> str:
        digest = hashlib.sha256(f"{auth.tenant_key}:{auth.principal_id}".encode("utf-8")).hexdigest()[:32]
        return f"ai_chat:v2:admission:{digest}"
