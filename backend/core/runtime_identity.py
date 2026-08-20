"""Safe runtime identity used by health checks and release verification."""

from __future__ import annotations

from datetime import datetime, timezone

from django.conf import settings


PROCESS_STARTED_AT = datetime.now(timezone.utc).isoformat()


def runtime_identity() -> dict[str, str]:
    """Return deploy identity only; never expose provider or connection settings."""
    return {
        "build_sha": str(getattr(settings, "APP_BUILD_SHA", "dev") or "dev"),
        "release_id": str(getattr(settings, "APP_RELEASE_ID", "local") or "local"),
        "process_started_at": PROCESS_STARTED_AT,
    }
