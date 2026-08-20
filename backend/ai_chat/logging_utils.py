from __future__ import annotations

import hashlib
import hmac
import json
import logging

from django.conf import settings


class JSONMessageFormatter(logging.Formatter):
    """Emit the already-rendered, redacted event as one JSON object line."""

    def format(self, record: logging.LogRecord) -> str:
        return record.getMessage()


_SAFE_EVENT_FIELDS = frozenset({
    "turn_created", "redelivered", "error_code", "exception",
    "attempt", "countdown",
})


def scope_digest(tenant_key: str, principal_id: str) -> str:
    key = (getattr(settings, "AI_CHAT_LOG_HMAC_KEY", "") or settings.SECRET_KEY).encode("utf-8")
    return hmac.new(key, f"{tenant_key}:{principal_id}".encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def log_chat_event(
    logger: logging.Logger,
    event: str,
    *,
    turn_id: str,
    tenant_key: str,
    principal_id: str,
    capability: str,
    status: str,
    **fields: object,
) -> None:
    payload = {
        "chat_event": event,
        "turn_id": str(turn_id),
        "scope": scope_digest(tenant_key, principal_id),
        "capability": capability,
        "status": status,
        **{name: value for name, value in fields.items() if name in _SAFE_EVENT_FIELDS},
    }
    logger.info("%s", json.dumps(payload, sort_keys=True, separators=(",", ":")))
