"""Product-specific interpretation of shared AI model profiles.

AiModelProfile remains the shared catalog and entitlement primitive. Chatbot
and Trading Agents must derive their own runtime policy so analysis-only knobs
cannot leak into chat execution and chat limits cannot alter debate runs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.conf import settings


def _temperature(value: Any, fallback: Any = None) -> float | None:
    raw = value if value not in (None, "") else fallback
    if raw in (None, ""):
        return None
    return float(raw)


@dataclass(frozen=True)
class TradingAgentsRuntimePolicy:
    provider: str
    backend_url: str | None
    quick_model_id: str
    deep_model_id: str
    temperature: float | None
    max_debate_rounds: int
    max_risk_discuss_rounds: int
    max_recur_limit: int


def resolve_tradingagents_runtime_policy(run) -> TradingAgentsRuntimePolicy:
    snapshot = dict(getattr(run, "config_snapshot", {}) or {})

    def snapshot_or_setting(key: str, setting_name: str, default=None):
        value = snapshot.get(key)
        return value if value not in (None, "") else getattr(settings, setting_name, default)

    return TradingAgentsRuntimePolicy(
        provider=str(snapshot_or_setting("llm_provider", "AI_LLM_PROVIDER", "openai")),
        backend_url=snapshot_or_setting("backend_url", "AI_LLM_BACKEND_URL", None) or None,
        quick_model_id=str(snapshot_or_setting("quick_think_llm", "AI_QUICK_THINK_LLM", "")),
        deep_model_id=str(snapshot_or_setting("deep_think_llm", "AI_DEEP_THINK_LLM", "")),
        temperature=_temperature(snapshot.get("temperature"), getattr(settings, "AI_TEMPERATURE", None)),
        max_debate_rounds=int(snapshot.get("max_debate_rounds", settings.AI_MAX_DEBATE_ROUNDS)),
        max_risk_discuss_rounds=int(
            snapshot.get("max_risk_discuss_rounds", settings.AI_MAX_RISK_DISCUSS_ROUNDS)
        ),
        max_recur_limit=int(snapshot.get("max_recur_limit", settings.AI_MAX_RECUR_LIMIT)),
    )
