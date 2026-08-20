from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from aiagents.entitlements import resolve_model_profile_for_user
from aiagents.disclaimer_services import (
    has_current_disclaimer_acceptance,
    record_disclaimer_acceptance,
)
from aiagents.identity import AiRequestIdentity, tenant_key_for_user
from aiagents.language import tradingagents_language_for_user
from aiagents.models import (
    AgentMemoryEntry,
    AnalysisEvent,
    AnalysisRun,
)
from aiagents.constants import DISCLAIMER_VERSION
from aiagents.quotas import enforce_quota


def _resolve_run_graph_variant(model_profile) -> str:
    from aiagents.graph_variant import resolve_graph_variant_for_profile

    return resolve_graph_variant_for_profile(model_profile)


def _identity_from_user_or_identity(user_or_identity) -> AiRequestIdentity:
    if isinstance(user_or_identity, AiRequestIdentity):
        return user_or_identity
    return AiRequestIdentity(
        user=user_or_identity,
        tenant_key=tenant_key_for_user(user_or_identity),
        is_authenticated=True,
    )


def get_owned_run(user_or_identity, run_id) -> AnalysisRun:
    identity = _identity_from_user_or_identity(user_or_identity)
    qs = AnalysisRun.objects.filter(tenant_key=identity.tenant_key)
    if identity.user is not None:
        qs = qs.filter(user=identity.user)
    else:
        qs = qs.filter(user__isnull=True)
    return get_object_or_404(qs, id=run_id)


def enqueue_analysis_run(run: AnalysisRun) -> None:
    from aiagents.tasks import run_analysis_task

    transaction.on_commit(lambda: run_analysis_task.delay(str(run.id)))


def create_analysis_run(user_or_identity, validated_data) -> AnalysisRun:
    identity = _identity_from_user_or_identity(user_or_identity)
    user = identity.user
    output_language = tradingagents_language_for_user(user) if user else "Vietnamese"
    model_profile, access = resolve_model_profile_for_user(
        user,
        requested_key=validated_data.get("model_profile_key"),
    )
    quota_snapshot = enforce_quota(identity.tenant_key, model_profile)
    market_rules = {
        "settlement_cycle": "T+2",
        "currency": "VND",
        "price_limits": {"HOSE": 7.0, "HNX": 10.0, "UPCOM": 15.0},
        "trading_sessions": ["09:00-11:30", "13:00-14:45", "14:45-15:00 ATC"],
        "opening_auction": "ATO on HOSE for eligible instruments",
        "closing_auction": "ATC",
        "foreign_ownership_limit_required": True,
    }
    config_snapshot = {
        "market": "VN",
        "analysis_date": str(validated_data["analysis_date"]),
        "analysts": validated_data["analysts"],
        "output_language": output_language,
        "output_language_source": getattr(user, "preferred_language", "vi"),
        "market_rules": market_rules,
        "vn_financials": {
            "currency": "VND",
            "default_unit": "million VND",
            "required_statement_types": ["KQKD", "CDKT", "LCTT", "CSTC"],
            "use_claw_ratios_without_rederiving": True,
        },
        "vn_news": {
            "required": True,
            "language": "vi",
            "region": "VN",
            "max_age_days": 14,
            "categories": ["stock_market", "business", "macro", "banking", "real_estate"],
            "max_per_source": 30,
            "min_web_news_rows": 2,
            "allow_google_news_fallback": True,
            "require_source_url": True,
        },
        "data_vendors": {
            "core_stock_apis": "claw",
            "technical_indicators": "claw",
            "fundamental_data": "claw",
            "news_data": "claw_events_and_vn_rss",
            "macro_data": "claw",
            "prediction_markets": "claw",
        },
        "model_access": access,
        "model_profile_key": model_profile.key,
        "model_tier": model_profile.tier,
        "llm_provider": model_profile.llm_provider,
        "backend_url": model_profile.backend_url or None,
        "quick_think_llm": model_profile.quick_think_llm,
        "deep_think_llm": model_profile.deep_think_llm,
        "temperature": model_profile.temperature or getattr(settings, "AI_TEMPERATURE", "0.2"),
        "max_debate_rounds": model_profile.max_debate_rounds,
        "max_risk_discuss_rounds": model_profile.max_risk_discuss_rounds,
        "max_recur_limit": model_profile.max_recur_limit,
        "graph_variant": _resolve_run_graph_variant(model_profile),
        "checkpoint_enabled": bool(getattr(settings, "AI_CHECKPOINT_ENABLED", False)),
        "quota_snapshot": quota_snapshot.as_dict(),
    }
    with transaction.atomic():
        run = AnalysisRun.objects.create(
            user=user,
            tenant_key=identity.tenant_key,
            ticker=validated_data["ticker"],
            market="VN",
            model_profile_key=model_profile.key,
            model_tier=model_profile.tier,
            output_language=output_language,
            analysis_date=validated_data["analysis_date"],
            config_snapshot=config_snapshot,
            data_sources={"market_data": "claw"},
            market_rules_snapshot=market_rules,
            disclaimer_version=DISCLAIMER_VERSION,
        )
        from aiagents.phase_events import emit_phase_event

        emit_phase_event(
            run,
            "run.queued",
            payload={"ticker": run.ticker, "market": "VN"},
        )
        enqueue_analysis_run(run)
    return run


def load_ohlcv_for_memory(ticker: str, end_date: str, look_back_days: int):
    from aiagents.runtime import ensure_tradingagents_importable

    ensure_tradingagents_importable()
    from tradingagents.dataflows.claw_adapter import load_ohlcv_from_claw

    return load_ohlcv_from_claw(ticker, end_date, look_back_days=look_back_days)


def resolve_pending_memory_entries(as_of_date, holding_days: int = 5) -> int:
    cutoff = as_of_date - timezone.timedelta(days=holding_days)
    qs = AgentMemoryEntry.objects.filter(
        status=AgentMemoryEntry.Status.PENDING,
        trade_date__lte=cutoff,
    )
    count = 0
    for entry in qs:
        end_date = entry.trade_date + timezone.timedelta(days=holding_days + 7)
        stock = load_ohlcv_for_memory(
            entry.ticker,
            end_date.strftime("%Y-%m-%d"),
            look_back_days=holding_days + 10,
        )
        benchmark = load_ohlcv_for_memory(
            "VNINDEX",
            end_date.strftime("%Y-%m-%d"),
            look_back_days=holding_days + 10,
        )
        stock = stock[stock["Date"] >= entry.trade_date.strftime("%Y-%m-%d")].sort_values("Date")
        benchmark = benchmark[benchmark["Date"] >= entry.trade_date.strftime("%Y-%m-%d")].sort_values("Date")
        if len(stock) < 2 or len(benchmark) < 2:
            continue
        actual_days = min(holding_days, len(stock) - 1, len(benchmark) - 1)
        raw_return = (stock["Close"].iloc[actual_days] - stock["Close"].iloc[0]) / stock["Close"].iloc[0]
        benchmark_return = (
            benchmark["Close"].iloc[actual_days] - benchmark["Close"].iloc[0]
        ) / benchmark["Close"].iloc[0]
        entry.raw_return = raw_return
        entry.alpha_return = raw_return - benchmark_return
        entry.holding_days = actual_days
        entry.reflection = "Resolved with CLAW return calculation."
        entry.status = AgentMemoryEntry.Status.RESOLVED
        entry.resolved_at = timezone.now()
        entry.save(
            update_fields=[
                "raw_return",
                "alpha_return",
                "holding_days",
                "reflection",
                "status",
                "resolved_at",
            ]
        )
        count += 1
    return count
