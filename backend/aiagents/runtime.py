from __future__ import annotations

import re
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.conf import settings

from aiagents.callbacks import DbUsageCallbackHandler
from aiagents.data_pack import data_pack_for_run
from aiagents.models import AnalysisRun
from aiagents.news_cache import prefetch_news_rows_for_run
from aiagents.product_runtime_policy import resolve_tradingagents_runtime_policy
from aiagents.phase_events import emit_phase_event

# Map schema categorical confidence → AnalysisResult.confidence DecimalField.
CONFIDENCE_LABEL_TO_SCORE = {
    "low": Decimal("0.33"),
    "medium": Decimal("0.66"),
    "high": Decimal("1.00"),
}


def sanitize_for_json(value: Any, *, _depth: int = 0) -> Any:
    """Make LangGraph / LangChain state safe for Django JSONField.

    Graph state often includes HumanMessage / AIMessage objects that are not
    natively JSON-serializable and previously crashed result persistence after
    a successful analysis.
    """
    if _depth > 40:
        return str(value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, dict):
        return {str(k): sanitize_for_json(v, _depth=_depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [sanitize_for_json(v, _depth=_depth + 1) for v in value]
    # LangChain messages expose content / type / additional_kwargs
    msg_type = getattr(value, "type", None)
    content = getattr(value, "content", None)
    if msg_type is not None and content is not None:
        out: dict[str, Any] = {
            "type": str(msg_type),
            "content": sanitize_for_json(content, _depth=_depth + 1),
        }
        addl = getattr(value, "additional_kwargs", None)
        if addl:
            out["additional_kwargs"] = sanitize_for_json(addl, _depth=_depth + 1)
        return out
    if hasattr(value, "model_dump") and callable(value.model_dump):
        try:
            return sanitize_for_json(value.model_dump(), _depth=_depth + 1)
        except Exception:
            pass
    if hasattr(value, "dict") and callable(value.dict):
        try:
            return sanitize_for_json(value.dict(), _depth=_depth + 1)
        except Exception:
            pass
    return str(value)


DEFAULT_VN_MARKET_RULES = {
    "settlement_cycle": "T+2",
    "currency": "VND",
    "price_limits": {"HOSE": 7.0, "HNX": 10.0, "UPCOM": 15.0},
    "trading_sessions": ["09:00-11:30", "13:00-14:45", "14:45-15:00 ATC"],
    "opening_auction": "ATO on HOSE for eligible instruments",
    "closing_auction": "ATC",
    "foreign_ownership_limit_required": True,
}


def ensure_tradingagents_importable() -> None:
    package_path = getattr(settings, "TRADINGAGENTS_PACKAGE_PATH", "")
    if package_path and package_path not in sys.path:
        sys.path.insert(0, package_path)


def build_tradingagents_config(
    run: AnalysisRun,
    prefetched_news_rows: list[dict] | None = None,
    data_pack: dict | None = None,
) -> dict:
    runtime_policy = resolve_tradingagents_runtime_policy(run)
    run_dir = Path(settings.AI_RESULTS_DIR) / str(run.id)
    vn_news = dict(run.config_snapshot.get("vn_news", {}))
    market_rules = (
        run.market_rules_snapshot
        or run.config_snapshot.get("market_rules")
        or DEFAULT_VN_MARKET_RULES
    )
    if prefetched_news_rows is not None:
        vn_news["prefetched_rows"] = prefetched_news_rows
    graph_variant = (
        run.config_snapshot.get("graph_variant")
        or getattr(settings, "AI_GRAPH_VARIANT", "")
        or "brief_debate"
    )
    checkpoint_enabled = bool(
        run.config_snapshot.get(
            "checkpoint_enabled",
            getattr(settings, "AI_CHECKPOINT_ENABLED", False),
        )
    )
    config = {
        "market": "VN",
        "benchmark_ticker": "VNINDEX",
        "llm_provider": runtime_policy.provider,
        "backend_url": runtime_policy.backend_url,
        "quick_think_llm": runtime_policy.quick_model_id,
        "deep_think_llm": runtime_policy.deep_model_id,
        "output_language": run.output_language,
        "temperature": runtime_policy.temperature,
        "max_debate_rounds": runtime_policy.max_debate_rounds,
        "max_risk_discuss_rounds": runtime_policy.max_risk_discuss_rounds,
        "max_recur_limit": runtime_policy.max_recur_limit,
        "checkpoint_enabled": checkpoint_enabled,
        "data_cache_dir": str(run_dir / "cache"),
        "results_dir": str(run_dir / "results"),
        # CLAW is primary for market/fundamental/news; macro pack is VN-first (CLAW).
        # FRED remains optional via default tool vendor if a key is configured.
        "data_vendors": {
            "core_stock_apis": "claw",
            "technical_indicators": "claw",
            "fundamental_data": "claw",
            "news_data": "claw",
            "macro_data": "default",
            "prediction_markets": "default",
        },
        "tool_vendors": {
            "get_stock_data": "claw",
            "get_indicators": "claw",
            "get_fundamentals": "claw",
            "get_balance_sheet": "claw",
            "get_cashflow": "claw",
            "get_income_statement": "claw",
            "get_news": "claw",
            "get_global_news": "claw",
            "get_macro_indicators": "default",
            "get_prediction_markets": "default",
        },
        "market_rules": market_rules,
        "vn_financials": run.config_snapshot.get("vn_financials", {}),
        "vn_news": vn_news,
        "graph_variant": graph_variant,
    }
    if data_pack is not None:
        config["vn_data_pack"] = {
            "ticker": data_pack.get("ticker"),
            "analysis_date": data_pack.get("analysis_date"),
            "model_tier": data_pack.get("model_tier"),
            "data_quality": data_pack.get("data_quality"),
            "verified_snapshot": data_pack.get("verified_snapshot"),
            "fixed_indicators": data_pack.get("fixed_indicators"),
            "market_markdown": data_pack.get("market_markdown"),
            "fundamentals_markdown": data_pack.get("fundamentals_markdown"),
            "macro_markdown": data_pack.get("macro_markdown"),
            "max_quarters": data_pack.get("max_quarters"),
            "fundamentals": data_pack.get("fundamentals"),
            "market_context": data_pack.get("market_context"),
            "profile": data_pack.get("profile"),
            "peers": data_pack.get("peers"),
            "cashflow_summary": data_pack.get("cashflow_summary"),
        }
    return config


def parse_decision_label(final_decision: str) -> str:
    value = (final_decision or "").strip().upper()
    for label in ("BUY", "HOLD", "SELL", "NO_DATA"):
        if value.startswith(label):
            return label
    # Structured PM markdown: **Rating**: Hold / Overweight / ...
    if "**RATING**:" in value:
        after = value.split("**RATING**:", 1)[-1].strip()
        token = after.split()[0] if after else ""
        if token in ("BUY", "OVERWEIGHT"):
            return "BUY"
        if token in ("SELL", "UNDERWEIGHT"):
            return "SELL"
        if token == "HOLD":
            return "HOLD"
    return "UNKNOWN"


def extract_structured_decision_fields(final_decision: str) -> dict:
    """Best-effort parse of optional Confidence / VN Constraints from PM markdown."""
    text = final_decision or ""
    confidence_label = None
    vn_constraints = None
    conf_match = re.search(r"\*\*Confidence\*\*:\s*([^\n*]+)", text, flags=re.IGNORECASE)
    if conf_match:
        token = conf_match.group(1).strip().lower()
        if token in CONFIDENCE_LABEL_TO_SCORE:
            confidence_label = token
    vn_match = re.search(r"\*\*VN Constraints\*\*:\s*([^\n]+)", text, flags=re.IGNORECASE)
    if vn_match:
        vn_constraints = vn_match.group(1).strip() or None
    return {
        "confidence_label": confidence_label,
        "confidence": confidence_score_from_label(confidence_label),
        "vn_constraints": vn_constraints,
    }


def confidence_score_from_label(label: str | None) -> Decimal | None:
    """Map low|medium|high → Decimal for AnalysisResult.confidence."""
    if not label:
        return None
    return CONFIDENCE_LABEL_TO_SCORE.get(str(label).strip().lower())


def summarize_final_state(final_state: dict) -> dict:
    final_decision = final_state.get("final_trade_decision", "")
    structured = extract_structured_decision_fields(final_decision)
    report_sections = {
        "metadata": final_state.get("metadata_report", ""),
        "market": final_state.get("market_report", ""),
        "technical": final_state.get("technical_report", ""),
        "fundamentals": final_state.get("fundamentals_report", ""),
        "financials": final_state.get("financials_report", ""),
        "news": final_state.get("news_report", ""),
        "market_rules": final_state.get("market_rules_report", ""),
        "brief": final_state.get("compiled_brief", ""),
        "research_debate": str(final_state.get("investment_debate_state", {}).get("history", "")),
        "risk_debate": str(final_state.get("risk_debate_state", {}).get("history", "")),
        "final": final_decision,
    }
    if structured.get("confidence_label"):
        report_sections["confidence_label"] = structured["confidence_label"]
    if structured.get("vn_constraints"):
        report_sections["vn_constraints"] = structured["vn_constraints"]
    ordered_titles = [
        ("Metadata", "metadata"),
        ("Market Analysis", "market"),
        ("Technical Indicators", "technical"),
        ("Fundamental Analysis", "fundamentals"),
        ("Financial Statements", "financials"),
        ("News and Corporate Events", "news"),
        ("VN Market Rules", "market_rules"),
        ("Research Brief", "brief"),
        ("Bull/Bear Debate", "research_debate"),
        ("Risk Debate", "risk_debate"),
        ("Final Decision", "final"),
    ]
    full_report = "\n\n".join(
        f"## {title}\n\n{report_sections[key]}"
        for title, key in ordered_titles
        if report_sections.get(key)
    )
    return {
        "final_decision": final_decision,
        "decision_label": parse_decision_label(final_decision),
        # Decimal for AnalysisResult.confidence (DB field); label kept for sections.
        "confidence": structured.get("confidence"),
        "confidence_label": structured.get("confidence_label"),
        "vn_constraints": structured.get("vn_constraints"),
        "summary_markdown": final_decision[:1200],
        "full_report_markdown": full_report,
        "report_sections": report_sections,
        # Drop non-JSON LangChain message objects from graph state before DB save.
        "final_state": sanitize_for_json(final_state),
        "data_sources": {"market_data": "claw", "market": "VN"},
    }


def run_tradingagents_analysis(run: AnalysisRun) -> dict:
    ensure_tradingagents_importable()
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    from aiagents.partial_results import (
        extract_report_sections_from_state,
        upsert_partial_result,
    )

    emit_phase_event(run, "phase.prefetch.started", section_key="prefetch")
    prefetched_news_rows, news_meta = prefetch_news_rows_for_run(run)
    data_pack = data_pack_for_run(run)
    emit_phase_event(
        run,
        "phase.prefetch.completed",
        section_key="prefetch",
        payload={
            "data_quality": data_pack.get("data_quality"),
            "news_items_count": len(prefetched_news_rows),
            "ohlcv_count": data_pack.get("ohlcv_count"),
            "anysearch": (news_meta or {}).get("anysearch"),
        },
    )

    config = build_tradingagents_config(
        run,
        prefetched_news_rows=prefetched_news_rows,
        data_pack=data_pack,
    )
    config.setdefault("vn_news", {})["anysearch_quality"] = (news_meta or {}).get("anysearch") or "disabled"
    usage_callback = DbUsageCallbackHandler(str(run.id))
    callbacks = [usage_callback]
    analysts = run.config_snapshot.get("analysts") or ["market", "news", "fundamentals"]
    graph_variant = config.get("graph_variant") or "brief_debate"

    # "started" markers; completed events + partial report_sections stream live.
    if "market" in analysts:
        emit_phase_event(run, "phase.market.started", section_key="market")
    if "news" in analysts:
        emit_phase_event(run, "phase.news.started", section_key="news")
    if "fundamentals" in analysts:
        emit_phase_event(run, "phase.fundamentals.started", section_key="fundamentals")

    sections_seen: set[str] = set()
    graph_started = time.perf_counter()
    phase_first_ms: dict[str, int] = {}
    latest_brief_chars = 0

    def on_state_update(state: dict) -> None:
        nonlocal sections_seen, latest_brief_chars
        partial = extract_report_sections_from_state(state)
        if not partial:
            return
        elapsed_ms = int((time.perf_counter() - graph_started) * 1000)
        for key in partial:
            phase_first_ms.setdefault(key, elapsed_ms)
        if partial.get("brief"):
            latest_brief_chars = len(partial["brief"])
        sections_seen = upsert_partial_result(
            run,
            partial,
            emit_events=True,
            previously_seen=sections_seen,
        )

    graph = TradingAgentsGraph(
        selected_analysts=analysts,
        debug=False,
        config=config,
        callbacks=callbacks,
    )
    final_state = None
    try:
        final_state, _signal = graph.propagate(
            run.ticker,
            str(run.analysis_date),
            asset_type="stock",
            on_state_update=on_state_update,
        )
    finally:
        brief_text = ""
        if isinstance(final_state, dict):
            brief_text = str(final_state.get("compiled_brief") or "")
        emit_phase_event(
            run,
            "observability.summary",
            progress=99,
            message="Analysis observability summary.",
            payload={
                "graph_elapsed_ms": int((time.perf_counter() - graph_started) * 1000),
                "phase_first_ms": phase_first_ms,
                "tool_call_count": usage_callback.tool_call_count,
                "tool_names": usage_callback.tool_names,
                "llm_tool_request_count": usage_callback.tool_request_count,
                "llm_tool_request_names": usage_callback.tool_request_names,
                "brief_chars": len(brief_text) or latest_brief_chars,
                "brief_estimated_tokens": ((len(brief_text) or latest_brief_chars) + 3) // 4,
            },
        )

    # Ensure last node state is saved even if stream missed a flush.
    final_sections = extract_report_sections_from_state(final_state or {})
    if final_sections:
        upsert_partial_result(
            run,
            final_sections,
            emit_events=True,
            previously_seen=sections_seen,
        )

    payload = summarize_final_state(final_state)
    payload["data_sources"]["news_data"] = "claw_events_and_vn_rss"
    payload["data_sources"]["news_items_count"] = len(prefetched_news_rows)
    payload["data_sources"]["data_pack_quality"] = data_pack.get("data_quality")
    payload["data_sources"]["macro"] = "claw_vn_pack"
    payload["data_sources"]["graph_variant"] = graph_variant
    payload["data_sources"]["partial_streaming"] = True
    anysearch_q = (news_meta or {}).get("anysearch") or "disabled"
    payload["data_sources"]["anysearch"] = anysearch_q
    if anysearch_q in ("ok", "partial") or any(
        row.get("source_quality") == "anysearch" for row in prefetched_news_rows
    ):
        payload["data_sources"]["news_data"] = "claw_events_rss_anysearch"
    return payload
