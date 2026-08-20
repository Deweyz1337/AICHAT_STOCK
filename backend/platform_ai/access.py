"""Read-only service-plan access for independently deployed AI surfaces.

The physical entitlement tables predate the ``platform_ai`` boundary and are
still migrated by the legacy Trading Agents application.  Keeping the table
read behind this module lets Chat run without importing or installing that
application.  A later data-ownership migration can replace this adapter
without changing Chat's authorization policy.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from django.db import connection
from django.utils import timezone


@dataclass(frozen=True)
class ServicePlanGrant:
    tier: str
    requires_verified_email: bool


def active_service_plan_grant(
    user_id: object,
    *,
    at: datetime | None = None,
) -> ServicePlanGrant | None:
    """Return the highest-priority active grant for ``user_id``.

    Non-expiring grants retain the precedence used by the legacy entitlement
    resolver, followed by profile priority and grant recency.  Database errors
    deliberately propagate so each caller can apply its own fail-closed
    policy and observability.
    """

    now = at or timezone.now()
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT profile.tier, profile.requires_verified_email
              FROM ai_model_entitlements AS entitlement
              JOIN ai_model_profiles AS profile
                ON profile.id = entitlement.model_profile_id
             WHERE entitlement.user_id = %s
               AND entitlement.is_active = %s
               AND profile.is_active = %s
               AND entitlement.starts_at <= %s
               AND (
                    entitlement.expires_at IS NULL
                    OR entitlement.expires_at > %s
               )
             ORDER BY
               CASE WHEN entitlement.expires_at IS NULL THEN 0 ELSE 1 END ASC,
               profile.priority DESC,
               entitlement.created_at DESC
             LIMIT 1
            """,
            [user_id, True, True, now, now],
        )
        row = cursor.fetchone()

    if row is None:
        return None
    tier, requires_verified_email = row
    return ServicePlanGrant(
        tier=str(tier or ""),
        requires_verified_email=bool(requires_verified_email),
    )

