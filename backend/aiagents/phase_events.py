"""Structured phase events for AI analysis runs (UI timeline contract)."""

from __future__ import annotations

from typing import Any

from aiagents.models import AnalysisEvent, AnalysisRun

# Progress guide from implementation plan (monotonic).
PHASE_PROGRESS: dict[str, int] = {
    "run.queued": 5,
    "run.running": 10,
    "phase.prefetch.started": 12,
    "phase.prefetch.completed": 18,
    "phase.market.started": 20,
    "phase.market.completed": 35,
    "phase.news.started": 38,
    "phase.news.completed": 50,
    "phase.fundamentals.started": 52,
    "phase.fundamentals.completed": 70,
    "phase.briefing.completed": 72,
    "phase.debate.bull": 75,
    "phase.debate.bear": 80,
    "phase.risk.aggressive": 82,
    "phase.risk.conservative": 85,
    "phase.risk.neutral": 88,
    "phase.manager": 90,
    "phase.trader": 94,
    "phase.portfolio": 97,
    "run.completed": 100,
    "run.failed": 100,
    # Legacy aliases
    "queued": 5,
    "running": 10,
    "completed": 100,
    "failed": 100,
}

TITLE_KEYS: dict[str, str] = {
    "run.queued": "aiAnalysis.phase.queued",
    "run.running": "aiAnalysis.phase.running",
    "phase.prefetch.started": "aiAnalysis.phase.prefetch",
    "phase.prefetch.completed": "aiAnalysis.phase.prefetchDone",
    "phase.market.started": "aiAnalysis.phase.market",
    "phase.market.completed": "aiAnalysis.phase.marketDone",
    "phase.news.started": "aiAnalysis.phase.news",
    "phase.news.completed": "aiAnalysis.phase.newsDone",
    "phase.fundamentals.started": "aiAnalysis.phase.fundamentals",
    "phase.fundamentals.completed": "aiAnalysis.phase.fundamentalsDone",
    "phase.briefing.completed": "aiAnalysis.phase.briefing",
    "phase.debate.bull": "aiAnalysis.phase.debateBull",
    "phase.debate.bear": "aiAnalysis.phase.debateBear",
    "phase.risk.aggressive": "aiAnalysis.phase.riskAggressive",
    "phase.risk.conservative": "aiAnalysis.phase.riskConservative",
    "phase.risk.neutral": "aiAnalysis.phase.riskNeutral",
    "phase.manager": "aiAnalysis.phase.manager",
    "phase.trader": "aiAnalysis.phase.trader",
    "phase.portfolio": "aiAnalysis.phase.portfolio",
    "run.completed": "aiAnalysis.phase.completed",
    "run.failed": "aiAnalysis.phase.failed",
    "queued": "aiAnalysis.phase.queued",
    "running": "aiAnalysis.phase.running",
    "completed": "aiAnalysis.phase.completed",
    "failed": "aiAnalysis.phase.failed",
}

DEFAULT_MESSAGES: dict[str, str] = {
    "run.queued": "Analysis queued.",
    "run.running": "Analysis started.",
    "phase.prefetch.started": "Building data pack.",
    "phase.prefetch.completed": "Data pack ready.",
    "phase.market.started": "Market analysis started.",
    "phase.market.completed": "Market analysis completed.",
    "phase.news.started": "News analysis started.",
    "phase.news.completed": "News analysis completed.",
    "phase.fundamentals.started": "Fundamentals analysis started.",
    "phase.fundamentals.completed": "Fundamentals analysis completed.",
    "phase.briefing.completed": "Briefing compiled.",
    "phase.debate.bull": "Bull researcher.",
    "phase.debate.bear": "Bear researcher.",
    "phase.risk.aggressive": "Aggressive risk review.",
    "phase.risk.conservative": "Conservative risk review.",
    "phase.risk.neutral": "Neutral risk review.",
    "phase.manager": "Research manager.",
    "phase.trader": "Trader proposal.",
    "phase.portfolio": "Portfolio decision.",
    "run.completed": "Analysis completed.",
    "run.failed": "Analysis failed.",
    "queued": "Analysis queued.",
    "running": "Analysis started.",
    "completed": "Analysis completed.",
    "failed": "Analysis failed.",
}


def _phase_name(event_type: str) -> str:
    if event_type.startswith("phase."):
        parts = event_type.split(".")
        return parts[1] if len(parts) > 1 else event_type
    if event_type.startswith("run."):
        return event_type.split(".", 1)[-1]
    return event_type


def emit_phase_event(
    run: AnalysisRun,
    event_type: str,
    *,
    progress: int | None = None,
    message: str | None = None,
    payload: dict[str, Any] | None = None,
    section_key: str | None = None,
    summary: str | None = None,
) -> AnalysisEvent:
    """Persist a structured phase event for timeline UIs."""
    prog = progress if progress is not None else PHASE_PROGRESS.get(event_type, 0)
    title_key = TITLE_KEYS.get(event_type, "aiAnalysis.processing")
    body = dict(payload or {})
    body.setdefault("phase", _phase_name(event_type))
    body.setdefault("title_key", title_key)
    if section_key:
        body.setdefault("section_key", section_key)
    if summary:
        body["summary"] = summary
    return AnalysisEvent.objects.create(
        analysis_run=run,
        event_type=event_type,
        message=message or DEFAULT_MESSAGES.get(event_type, event_type),
        progress=max(0, min(int(prog), 100)),
        payload=body,
    )
