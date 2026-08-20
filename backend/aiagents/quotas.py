from __future__ import annotations

from dataclasses import dataclass

from django.utils import timezone

from aiagents.models import AnalysisRun


class AiQuotaError(Exception):
    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


@dataclass(frozen=True)
class AiQuotaSnapshot:
    daily_limit: int
    monthly_limit: int
    concurrent_limit: int
    daily_used: int
    monthly_used: int
    concurrent_used: int

    def as_dict(self) -> dict:
        return {
            "daily_limit": self.daily_limit,
            "monthly_limit": self.monthly_limit,
            "concurrent_limit": self.concurrent_limit,
            "daily_used": self.daily_used,
            "monthly_used": self.monthly_used,
            "concurrent_used": self.concurrent_used,
        }


def get_quota_snapshot(tenant_key: str, model_profile, now=None) -> AiQuotaSnapshot:
    current = now or timezone.now()
    day_start = current.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = current.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    base = AnalysisRun.objects.filter(tenant_key=tenant_key, model_tier=model_profile.tier)
    active_statuses = [AnalysisRun.Status.QUEUED, AnalysisRun.Status.RUNNING]
    return AiQuotaSnapshot(
        daily_limit=model_profile.daily_run_limit,
        monthly_limit=model_profile.monthly_run_limit,
        concurrent_limit=model_profile.concurrent_run_limit,
        daily_used=base.filter(created_at__gte=day_start).count(),
        monthly_used=base.filter(created_at__gte=month_start).count(),
        concurrent_used=base.filter(status__in=active_statuses).count(),
    )


def enforce_quota(tenant_key: str, model_profile) -> AiQuotaSnapshot:
    snapshot = get_quota_snapshot(tenant_key, model_profile)
    if snapshot.concurrent_limit > 0 and snapshot.concurrent_used >= snapshot.concurrent_limit:
        raise AiQuotaError(
            "AI_CONCURRENT_LIMIT_EXCEEDED",
            "Too many AI analyses are already queued or running.",
            snapshot.as_dict(),
        )
    if snapshot.daily_limit > 0 and snapshot.daily_used >= snapshot.daily_limit:
        raise AiQuotaError("AI_QUOTA_EXCEEDED", "Daily AI analysis quota exceeded.", snapshot.as_dict())
    if snapshot.monthly_limit > 0 and snapshot.monthly_used >= snapshot.monthly_limit:
        raise AiQuotaError("AI_QUOTA_EXCEEDED", "Monthly AI analysis quota exceeded.", snapshot.as_dict())
    return snapshot
