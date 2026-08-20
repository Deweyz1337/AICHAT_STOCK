"""Resolve honest graph_variant for a model profile / run config."""

from __future__ import annotations

from django.conf import settings

from aiagents.models import AiModelProfile

VALID_GRAPH_VARIANTS = frozenset({"legacy", "brief_debate", "full", "slim"})


def normalize_graph_variant(value: str | None) -> str:
    variant = (value or "").strip().lower()
    if variant in VALID_GRAPH_VARIANTS:
        return variant
    return ""


def resolve_graph_variant_for_profile(profile: AiModelProfile | None) -> str:
    """Pick the runtime topology for a profile.

    Settings override (``AI_GRAPH_VARIANT``) forces a single variant for rollback
    or A/B. Otherwise free/low uses ``brief_debate`` and premium uses ``full``.

    Note: free ``brief_debate`` still runs the 3-agent risk loop (1 round by
    profile). It is **not** manager-only; use ``AI_GRAPH_VARIANT=slim`` if free
    latency/timeouts require skipping bull/bear/risk. Monitor p95 vs
    AI_TASK_SOFT_TIME_LIMIT (default 900s).
    """
    forced = normalize_graph_variant(getattr(settings, "AI_GRAPH_VARIANT", "") or "")
    if forced:
        return forced

    if profile is None:
        return "brief_debate"

    tier = getattr(profile, "tier", None) or AiModelProfile.Tier.LOW
    if tier == AiModelProfile.Tier.PREMIUM:
        return "full"
    return "brief_debate"


def graph_variant_features(variant: str, profile: AiModelProfile) -> dict:
    """Honest capability fields derived from the active graph topology."""
    variant = normalize_graph_variant(variant) or "brief_debate"
    has_debate = variant in ("legacy", "brief_debate", "full")
    has_risk = variant in ("legacy", "brief_debate", "full")
    has_briefing = variant in ("brief_debate", "full", "slim")
    is_premium = profile.tier == AiModelProfile.Tier.PREMIUM

    feature_keys = [
        "aiAnalysis.feature.clawData",
        "aiAnalysis.feature.marketNewsFunda",
        "aiAnalysis.feature.vnMacroPack",
        "aiAnalysis.feature.stepTimeline",
    ]
    if has_briefing:
        feature_keys.append("aiAnalysis.feature.compiledBrief")
    if has_debate:
        feature_keys.append("aiAnalysis.feature.multiAgentDebate")
    if has_risk and is_premium:
        feature_keys.append("aiAnalysis.feature.deeperDebate")
    if is_premium:
        feature_keys.append("aiAnalysis.feature.premiumModels")
    else:
        feature_keys.append("aiAnalysis.feature.standardModels")
    if variant == "slim":
        feature_keys.append("aiAnalysis.feature.slimPath")

    news_sources = ["claw_events", "rss", "google_news"]
    # Advertise when configured (enabled + key present). This is "configured path",
    # not a live health probe — AnySearch failures stay non-fatal at runtime.
    if getattr(settings, "ANYSEARCH_ENABLED", False) and getattr(settings, "ANYSEARCH_API_KEY", ""):
        news_sources.append("anysearch")

    return {
        "graph_variant": variant,
        "has_multi_agent_debate": has_debate,
        "has_risk_debate": has_risk,
        "has_briefing": has_briefing,
        "max_debate_rounds": profile.max_debate_rounds if has_debate else 0,
        "max_risk_discuss_rounds": profile.max_risk_discuss_rounds if has_risk else 0,
        "news_sources": news_sources,
        "feature_keys": feature_keys,
        "expected_duration_hint_sec": 780 if is_premium else (480 if variant == "slim" else 600),
        "daily_run_limit": profile.daily_run_limit,
        "monthly_run_limit": profile.monthly_run_limit,
    }
