"""Persist partial analysis report sections while a run is still in progress."""

from __future__ import annotations

import logging
from typing import Any

from django.db import transaction

from aiagents.models import AnalysisResult, AnalysisRun
from aiagents.phase_events import emit_phase_event

logger = logging.getLogger(__name__)

# Map state fields → report_sections keys and phase event types when first seen.
SECTION_SPECS: list[tuple[str, str, str | None]] = [
    # (section_key, event_type_on_first_write, summary_max)
    ("market", "phase.market.completed", 240),
    ("news", "phase.news.completed", 240),
    ("fundamentals", "phase.fundamentals.completed", 240),
    ("brief", "phase.briefing.completed", 240),
    ("research_debate", "phase.debate.bull", 160),
    ("risk_debate", None, 160),
    ("final", "phase.portfolio", 240),
]


def extract_report_sections_from_state(state: dict[str, Any] | None) -> dict[str, str]:
    """Pull non-empty customer-facing sections from a LangGraph state dict."""
    if not isinstance(state, dict):
        return {}
    sections: dict[str, str] = {}
    market = state.get("market_report") or ""
    if isinstance(market, str) and market.strip():
        sections["market"] = market
    tech = state.get("technical_report") or ""
    if isinstance(tech, str) and tech.strip():
        sections["technical"] = tech
    funda = state.get("fundamentals_report") or ""
    if isinstance(funda, str) and funda.strip():
        sections["fundamentals"] = funda
    financials = state.get("financials_report") or ""
    if isinstance(financials, str) and financials.strip():
        sections["financials"] = financials
    news = state.get("news_report") or ""
    if isinstance(news, str) and news.strip():
        sections["news"] = news
    rules = state.get("market_rules_report") or ""
    if isinstance(rules, str) and rules.strip():
        sections["market_rules"] = rules
    brief = state.get("compiled_brief") or ""
    if isinstance(brief, str) and brief.strip():
        sections["brief"] = brief
    debate = state.get("investment_debate_state") or {}
    if isinstance(debate, dict):
        history = debate.get("history") or ""
        if isinstance(history, str) and history.strip():
            sections["research_debate"] = history
    risk = state.get("risk_debate_state") or {}
    if isinstance(risk, dict):
        rhist = risk.get("history") or ""
        if isinstance(rhist, str) and rhist.strip():
            sections["risk_debate"] = rhist
    final = state.get("final_trade_decision") or ""
    if isinstance(final, str) and final.strip():
        sections["final"] = final
    plan = state.get("investment_plan") or state.get("trader_investment_plan") or ""
    if isinstance(plan, str) and plan.strip() and "investment_plan" not in sections:
        sections["investment_plan"] = plan
    return sections


def merge_report_sections(existing: dict | None, incoming: dict[str, str]) -> dict[str, str]:
    merged = dict(existing or {})
    for key, value in (incoming or {}).items():
        if isinstance(value, str) and value.strip():
            merged[str(key)] = value
    return merged


def build_partial_markdown(sections: dict[str, str]) -> str:
    order = [
        ("Market Analysis", "market"),
        ("Technical Indicators", "technical"),
        ("Fundamental Analysis", "fundamentals"),
        ("Financial Statements", "financials"),
        ("News and Corporate Events", "news"),
        ("VN Market Rules", "market_rules"),
        ("Research Brief", "brief"),
        ("Bull/Bear Debate", "research_debate"),
        ("Risk Debate", "risk_debate"),
        ("Investment Plan", "investment_plan"),
        ("Final Decision", "final"),
    ]
    parts = [
        f"## {title}\n\n{sections[key]}"
        for title, key in order
        if sections.get(key)
    ]
    return "\n\n".join(parts)


def upsert_partial_result(
    run: AnalysisRun,
    sections: dict[str, str],
    *,
    emit_events: bool = True,
    previously_seen: set[str] | None = None,
) -> set[str]:
    """
    Merge ``sections`` into AnalysisResult for ``run`` (create if needed).

    Returns the updated set of section keys that have been persisted at least once.
    """
    seen = set(previously_seen or ())
    clean = {k: v for k, v in (sections or {}).items() if isinstance(v, str) and v.strip()}
    if not clean:
        return seen

    newly = {k for k in clean if k not in seen}
    with transaction.atomic():
        try:
            result = AnalysisResult.objects.select_for_update().get(analysis_run=run)
            merged = merge_report_sections(result.report_sections, clean)
            result.report_sections = merged
            result.full_report_markdown = build_partial_markdown(merged)
            final_text = merged.get("final") or result.final_decision or ""
            if final_text:
                result.final_decision = final_text
                from aiagents.runtime import parse_decision_label

                label = parse_decision_label(final_text)
                if label != "UNKNOWN":
                    result.decision_label = label
                result.summary_markdown = final_text[:1200]
            elif not result.summary_markdown:
                # Show latest non-empty section start as live summary.
                for key in ("market", "news", "fundamentals", "brief"):
                    if merged.get(key):
                        result.summary_markdown = merged[key][:1200]
                        break
            if not result.decision_label:
                result.decision_label = "PENDING"
            result.save()
        except AnalysisResult.DoesNotExist:
            merged = merge_report_sections({}, clean)
            final_text = merged.get("final") or ""
            from aiagents.runtime import parse_decision_label

            label = parse_decision_label(final_text) if final_text else "PENDING"
            if label == "UNKNOWN":
                label = "PENDING"
            AnalysisResult.objects.create(
                analysis_run=run,
                final_decision=final_text or "",
                decision_label=label,
                summary_markdown=(final_text or next(iter(merged.values()), ""))[:1200],
                full_report_markdown=build_partial_markdown(merged),
                report_sections=merged,
                final_state={},
                data_sources={"partial": True, "market": "VN", "market_data": "claw"},
            )

    if emit_events and newly:
        for section_key, event_type, summary_max in SECTION_SPECS:
            if section_key not in newly or not event_type:
                continue
            text = clean.get(section_key) or ""
            emit_phase_event(
                run,
                event_type,
                section_key=section_key,
                summary=text[:summary_max] if summary_max else None,
                payload={"partial": True, "section_key": section_key},
            )
        if "research_debate" in newly:
            emit_phase_event(
                run,
                "phase.debate.bear",
                section_key="research_debate",
                payload={"partial": True},
            )
        if "investment_plan" in newly:
            emit_phase_event(
                run,
                "phase.manager",
                section_key="final",
                payload={"partial": True},
            )
            emit_phase_event(
                run,
                "phase.trader",
                section_key="final",
                payload={"partial": True},
            )

    seen |= set(clean.keys())
    logger.debug("partial result run=%s sections=%s newly=%s", run.id, sorted(clean), sorted(newly))
    return seen
