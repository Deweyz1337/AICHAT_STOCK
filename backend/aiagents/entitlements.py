from __future__ import annotations

from django.conf import settings
from django.utils import timezone

from aiagents.models import AiEntitlementAuditEvent, AiModelEntitlement, AiModelProfile


def _settings_fallback_profile() -> AiModelProfile:
    return AiModelProfile(
        key="low",
        name="Standard",
        tier=AiModelProfile.Tier.LOW,
        llm_provider=getattr(settings, "AI_LLM_PROVIDER", "openai_compatible"),
        backend_url=getattr(settings, "AI_LLM_BACKEND_URL", "") or "",
        quick_think_llm=getattr(settings, "AI_QUICK_THINK_LLM", "gpt-4o-mini"),
        deep_think_llm=getattr(settings, "AI_DEEP_THINK_LLM", "gpt-4o-mini"),
        temperature=getattr(settings, "AI_TEMPERATURE", "0.2"),
        max_debate_rounds=getattr(settings, "AI_MAX_DEBATE_ROUNDS", 1),
        max_risk_discuss_rounds=getattr(settings, "AI_MAX_RISK_DISCUSS_ROUNDS", 1),
        max_recur_limit=getattr(settings, "AI_MAX_RECUR_LIMIT", 80),
        daily_run_limit=3,
        monthly_run_limit=30,
        concurrent_run_limit=1,
        is_active=True,
        is_default=True,
        priority=0,
    )


def get_default_low_profile() -> AiModelProfile:
    return (
        AiModelProfile.objects.filter(
            tier=AiModelProfile.Tier.LOW,
            is_default=True,
            is_active=True,
        )
        .order_by("-priority", "key")
        .first()
        or AiModelProfile.objects.filter(
            tier=AiModelProfile.Tier.LOW,
            is_active=True,
        )
        .order_by("-priority", "key")
        .first()
        or _settings_fallback_profile()
    )


def get_current_entitlement(user, at=None) -> AiModelEntitlement | None:
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    now = at or timezone.now()
    current = (
        AiModelEntitlement.objects.select_related("model_profile")
        .filter(
            user=user,
            is_active=True,
            model_profile__is_active=True,
            starts_at__lte=now,
        )
        .filter(expires_at__isnull=True)
        .order_by("-model_profile__priority", "-created_at")
        .first()
        or AiModelEntitlement.objects.select_related("model_profile")
        .filter(
            user=user,
            is_active=True,
            model_profile__is_active=True,
            starts_at__lte=now,
            expires_at__gt=now,
        )
        .order_by("-model_profile__priority", "-created_at")
        .first()
    )
    if current:
        return current
    return (
        AiModelEntitlement.objects.select_related("model_profile")
        .filter(
            user=user,
            is_active=True,
            model_profile__tier=AiModelProfile.Tier.PREMIUM,
            starts_at__lte=now,
        )
        .filter(expires_at__isnull=True)
        .order_by("-model_profile__priority", "-created_at")
        .first()
        or AiModelEntitlement.objects.select_related("model_profile")
        .filter(
            user=user,
            is_active=True,
            model_profile__tier=AiModelProfile.Tier.PREMIUM,
            starts_at__lte=now,
            expires_at__gt=now,
        )
        .order_by("-model_profile__priority", "-created_at")
        .first()
    )


def _profile_features(profile: AiModelProfile) -> dict:
    """Honest feature matrix for the UI (only advertise current graph behavior)."""
    from aiagents.graph_variant import graph_variant_features, resolve_graph_variant_for_profile

    variant = resolve_graph_variant_for_profile(profile)
    return graph_variant_features(variant, profile)


def _profile_option(profile: AiModelProfile) -> dict:
    return {
        "key": profile.key,
        "name": profile.name,
        "tier": profile.tier,
        **_profile_features(profile),
    }


def resolve_model_profile_for_user(user, requested_key: str | None = None) -> tuple[AiModelProfile, dict]:
    low_profile = get_default_low_profile()
    entitlement = get_current_entitlement(user)
    entitled_profile = entitlement.model_profile if entitlement else None
    downgrade_reason = None

    if entitlement is None:
        downgrade_reason = "NO_ACTIVE_ENTITLEMENT"
    if entitlement and entitled_profile and entitled_profile.requires_verified_email:
        if getattr(user, "email_verified_at", None) is None:
            entitled_profile = None
            downgrade_reason = "EMAIL_NOT_VERIFIED"

    all_low_profiles = list(
        AiModelProfile.objects.filter(
            tier=AiModelProfile.Tier.LOW,
            is_active=True,
        ).order_by("-priority", "key")
    )
    allowed_profiles = all_low_profiles or [low_profile]
    premium_profiles = []
    if entitled_profile and entitled_profile.tier == AiModelProfile.Tier.PREMIUM:
        premium_profiles = list(
            AiModelProfile.objects.filter(
                tier=AiModelProfile.Tier.PREMIUM,
                is_active=True,
            ).order_by("-priority", "key")
        )
        allowed_keys = {p.key for p in allowed_profiles}
        allowed_profiles.extend(profile for profile in premium_profiles if profile.key not in allowed_keys)
    elif entitled_profile and entitled_profile.key not in {p.key for p in allowed_profiles}:
        allowed_profiles.append(entitled_profile)

    if requested_key:
        profile = next((item for item in allowed_profiles if item.key == requested_key), None)
        if profile is None:
            raise PermissionError("MODEL_PROFILE_FORBIDDEN")
    else:
        profile = entitled_profile or low_profile

    access = {
        "tier": profile.tier,
        "profile_key": profile.key,
        "profile_name": profile.name,
        "can_use_premium": bool(entitled_profile and entitled_profile.tier == AiModelProfile.Tier.PREMIUM and premium_profiles),
        "entitlement_expires_at": None if entitlement is None or entitlement.expires_at is None else entitlement.expires_at.isoformat(),
        "downgrade_reason": downgrade_reason,
        "available_profiles": [_profile_option(item) for item in allowed_profiles],
    }
    return profile, access


def serialize_access_for_user(user) -> dict:
    _profile, access = resolve_model_profile_for_user(user)
    return access



def serialize_access_for_guest() -> dict:
    profile = get_default_low_profile()
    all_low = list(
        AiModelProfile.objects.filter(
            tier=AiModelProfile.Tier.LOW,
            is_active=True,
        ).order_by("-priority", "key")
    )
    profiles = all_low or [profile]
    return {
        "tier": profile.tier,
        "profile_key": profile.key,
        "profile_name": profile.name,
        "can_use_premium": False,
        "entitlement_expires_at": None,
        "downgrade_reason": "GUEST",
        "available_profiles": [_profile_option(p) for p in profiles],
    }


def record_entitlement_audit(
    *,
    entitlement: AiModelEntitlement,
    actor=None,
    event_type: str,
    payload: dict | None = None,
) -> AiEntitlementAuditEvent:
    return AiEntitlementAuditEvent.objects.create(
        entitlement=entitlement,
        actor=actor,
        event_type=event_type,
        payload=payload or {},
    )
