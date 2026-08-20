"""
Ops helpers for Django Admin: metrics, health flags, cache clear.

Staff-only views are mounted under the admin site via core.apps patch.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db.models import Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

logger = logging.getLogger(__name__)

User = get_user_model()

# Non-secret feature flags shown on the ops health panel.
AI_FLAG_NAMES = (
    "AI_CHAT_V2_ENABLED",
    "AI_CHAT_V2_INFLIGHT_TTL_SEC",
)


def get_ops_metrics() -> dict:
    """Aggregate lightweight ops counters for the admin index."""
    now = timezone.now()
    day_ago = now - timedelta(hours=24)
    week_ago = now - timedelta(days=7)
    metrics = {
        "new_users_7d": 0,
        "premium_active": 0,
        "failed_runs_24h": 0,
        "errors": [],
    }

    try:
        metrics["new_users_7d"] = User.objects.filter(date_joined__gte=week_ago).count()
    except Exception as exc:  # pragma: no cover - defensive
        metrics["errors"].append(f"users: {exc}")
        logger.warning("ops metrics users failed: %s", exc)

    try:
        from aiagents.models import AiModelEntitlement, AiModelProfile

        # Distinct users with Premium (not entitlement rows).
        metrics["premium_active"] = (
            AiModelEntitlement.objects.filter(
                is_active=True,
                model_profile__tier=AiModelProfile.Tier.PREMIUM,
                model_profile__is_active=True,
                starts_at__lte=now,
            )
            .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
            .values("user_id")
            .distinct()
            .count()
        )
    except Exception as exc:  # pragma: no cover
        metrics["errors"].append(f"premium: {exc}")
        logger.warning("ops metrics premium failed: %s", exc)

    try:
        from aiagents.models import AnalysisRun

        metrics["failed_runs_24h"] = AnalysisRun.objects.filter(
            status=AnalysisRun.Status.FAILED,
            created_at__gte=day_ago,
        ).count()
    except Exception as exc:  # pragma: no cover
        metrics["errors"].append(f"runs: {exc}")
        logger.warning("ops metrics failed runs failed: %s", exc)

    return metrics


def get_feature_flags(*, include_admin_path: bool = False) -> list[tuple[str, object]]:
    """
    Return safe (name, value) pairs from django.conf.settings.

    ADMIN_PATH / ADMIN_SLUG are omitted for non-superuser staff by default
    (mild obscurity; staff already get admin_url from product API when staff).
    """
    rows: list[tuple[str, object]] = [
        ("DEBUG", getattr(settings, "DEBUG", None)),
    ]
    if include_admin_path:
        rows.append(("ADMIN_PATH", getattr(settings, "ADMIN_PATH", None)))
        rows.append(("ADMIN_SLUG", getattr(settings, "ADMIN_SLUG", None)))
    for name in AI_FLAG_NAMES:
        rows.append((name, getattr(settings, name, None)))
    return rows


def ping_redis() -> dict:
    """Best-effort Redis/cache ping. Never raises."""
    result = {"ok": False, "detail": ""}
    try:
        cache.set("admin_ops_ping", "1", timeout=5)
        val = cache.get("admin_ops_ping")
        result["ok"] = val == "1"
        result["detail"] = "cache set/get ok" if result["ok"] else "cache get mismatch"
    except Exception as exc:
        result["detail"] = f"cache error: {exc}"
        logger.info("ops redis/cache ping failed: %s", exc)
    return result


def ping_celery() -> dict:
    """Best-effort Celery inspect ping. Never raises."""
    result = {"ok": False, "detail": "", "workers": []}
    try:
        from config.celery import app as celery_app

        inspector = celery_app.control.inspect(timeout=1.0)
        pinged = inspector.ping() if inspector is not None else None
        if not pinged:
            result["detail"] = "no workers responded (or inspect unavailable)"
            return result
        result["ok"] = True
        result["workers"] = list(pinged.keys())
        result["detail"] = f"{len(result['workers'])} worker(s) replied"
    except Exception as exc:
        result["detail"] = f"celery inspect error: {exc}"
        logger.info("ops celery ping failed: %s", exc)
    return result


@staff_member_required
def ops_health_view(request):
    """Read-only flags + best-effort redis/celery status."""
    can_clear = bool(request.user.is_superuser or getattr(settings, "DEBUG", False))
    context = {
        "title": "Ops health / flags",
        "flags": get_feature_flags(include_admin_path=bool(request.user.is_superuser)),
        "redis": ping_redis(),
        "celery": ping_celery(),
        "can_clear_cache": can_clear,
        "metrics": get_ops_metrics(),
        "site_header": "TRADINGWEB Ops",
    }
    # Provide admin chrome context when available
    try:
        from django.contrib import admin as dj_admin

        context.update(dj_admin.site.each_context(request))
    except Exception:  # pragma: no cover
        pass
    return render(request, "admin/ops_health.html", context)


@staff_member_required
@require_POST
def ops_clear_cache_view(request):
    """Clear default Django cache — superuser or DEBUG only. No user impersonation."""
    if not (request.user.is_superuser or getattr(settings, "DEBUG", False)):
        messages.error(request, "Clear cache is restricted to superusers (or DEBUG).")
        return redirect("admin:ops_health")
    try:
        cache.clear()
        messages.success(request, "Default cache cleared.")
    except Exception as exc:
        messages.error(request, f"Cache clear failed: {exc}")
    return redirect("admin:ops_health")


def build_index_extra_context(request) -> dict:
    """Context injected into admin index."""
    try:
        health_url = reverse("admin:ops_health")
    except Exception:
        health_url = "ops/health/"
    return {
        "ops_metrics": get_ops_metrics(),
        "ops_health_url": health_url,
    }
