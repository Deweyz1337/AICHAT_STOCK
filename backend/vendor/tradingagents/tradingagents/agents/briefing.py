"""Deterministic research briefing compiler + graph node.

Builds a compact ``compiled_brief`` (~1000–1500 tokens) from the prefetched
data pack and short analyst report excerpts so debate / manager / trader /
risk agents consume a brief instead of full analyst essays.
"""

from __future__ import annotations

import json
from typing import Any

# ~4 chars/token rule of thumb; target 1000–1500 tokens.
BRIEF_TARGET_CHARS = 5000
BRIEF_MAX_CHARS = 6000
FREE_BRIEF_MAX_CHARS = 4800
PREMIUM_BRIEF_MAX_CHARS = 7600
FREE_NEWS_BULLETS = 6
PREMIUM_NEWS_BULLETS = 12
ANALYST_EXCERPT_CHARS = 400
MAX_DEBATE_TURN_CHARS = 1200


def estimate_tokens(text: str) -> int:
    """Rough token estimate for budget tests (chars/4)."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def truncate_text(text: str, max_chars: int) -> str:
    text = (text or "").strip()
    if len(text) <= max_chars:
        return text
    if max_chars <= 3:
        return text[:max_chars]
    return text[: max_chars - 3].rstrip() + "..."


def short_debate_turn(label: str, content: str, max_chars: int = MAX_DEBATE_TURN_CHARS) -> str:
    """Format a single debate turn with a hard length cap."""
    body = truncate_text(str(content or ""), max_chars)
    return f"{label}: {body}"


def _json_block(value: Any, max_chars: int = 1200) -> str:
    try:
        raw = json.dumps(value, ensure_ascii=False, default=str, indent=2)
    except Exception:
        raw = str(value)
    return truncate_text(raw, max_chars)


def _excerpt_report(title: str, report: str, max_chars: int = ANALYST_EXCERPT_CHARS) -> str:
    body = truncate_text(report or "", max_chars)
    if not body:
        return ""
    return f"### {title}\n{body}"


def brief_budget_for_tier(model_tier: str) -> dict[str, int]:
    premium = str(model_tier or "low").lower() == "premium"
    return {
        "max_chars": PREMIUM_BRIEF_MAX_CHARS if premium else FREE_BRIEF_MAX_CHARS,
        "news_bullets": PREMIUM_NEWS_BULLETS if premium else FREE_NEWS_BULLETS,
        "peers": 5 if premium else 2,
    }


def _news_bullets(rows: list[dict[str, Any]], limit: int) -> list[str]:
    bullets: list[str] = []
    for row in (rows or [])[:limit]:
        title = truncate_text(str(row.get("title") or ""), 180)
        if not title:
            continue
        source = truncate_text(str(row.get("source") or row.get("source_name") or "unknown"), 60)
        published = str(row.get("published_at") or "")[:10]
        url = truncate_text(str(row.get("url") or ""), 180)
        suffix = " · ".join(value for value in (source, published) if value)
        link = f" ([source]({url}))" if url.startswith(("http://", "https://")) else ""
        bullets.append(f"- {title}" + (f" — {suffix}" if suffix else "") + link)
    return bullets


def compile_research_brief(
    *,
    ticker: str = "",
    trade_date: str = "",
    data_pack: dict[str, Any] | None = None,
    market_report: str = "",
    news_report: str = "",
    fundamentals_report: str = "",
    sentiment_report: str = "",
    max_chars: int = BRIEF_MAX_CHARS,
) -> str:
    """Build a compact markdown brief from pack + short analyst excerpts."""
    pack = data_pack if isinstance(data_pack, dict) else {}
    symbol = (ticker or pack.get("ticker") or "").upper()
    date = trade_date or pack.get("analysis_date") or ""
    quality = pack.get("data_quality") or {}
    snap = pack.get("verified_snapshot") or {}
    tier = str(pack.get("model_tier") or "low")
    budget = brief_budget_for_tier(tier)

    sections: list[str] = [
        f"# Research brief: {symbol or 'TICKER'} ({date})",
        "",
        "Use this brief as primary evidence for debate, risk, and final decisions. "
        "Do not invent numbers not present here.",
        "",
        f"**Data quality:** `{quality}`",
    ]

    profile = pack.get("profile") or {}
    peers = list(pack.get("peers") or [])[: budget["peers"]]
    industry = profile.get("icb_level3") or (pack.get("fundamentals") or {}).get("industry") or {}
    if profile or industry:
        sections.extend([
            "", "## Business / industry",
            _json_block({
                "company": profile.get("name") or profile.get("ticker"),
                "industry": industry,
                "description": truncate_text(str(profile.get("description") or ""), 300),
            }, max_chars=650),
        ])

    if peers:
        sections.extend(["", "## Peers / competitive position"])
        for peer in peers:
            size_note = "comparable" if peer.get("size_comparable") else "size gap"
            sections.append(
                f"- {peer.get('ticker')}: mcap_ratio={peer.get('market_cap_ratio')}; "
                f"PE={peer.get('pe')}; PB={peer.get('pb')}; ROE={peer.get('roe')} ({size_note})"
            )

    if snap:
        sections.extend(
            [
                "",
                "## Market snapshot",
                "```json",
                _json_block(
                    {
                        k: snap.get(k)
                        for k in (
                            "date",
                            "close",
                            "volume",
                            "close_10_ema",
                            "close_50_sma",
                            "close_200_sma",
                            "rsi",
                            "macd",
                            "macdh",
                            "boll",
                            "atr",
                        )
                        if snap.get(k) is not None
                    },
                    max_chars=900,
                ),
                "```",
            ]
        )

    funda = pack.get("fundamentals") or {}
    if funda:
        sections.extend(
            [
                "",
                "## Fundamentals (key)",
                "```json",
                _json_block(funda, max_chars=1000),
                "```",
            ]
        )
    elif pack.get("fundamentals_markdown"):
        sections.extend(
            [
                "",
                "## Fundamentals pack (excerpt)",
                truncate_text(str(pack.get("fundamentals_markdown")), 800),
            ]
        )

    cashflow = pack.get("cashflow_summary") or {}
    if cashflow:
        l4 = profile.get("icb_level4") or {}
        l4_name = str(l4.get("name") or "") if isinstance(l4, dict) else str(l4)
        sector_cash_note = ""
        if any(token in l4_name.lower() for token in ("chứng khoán", "môi giới")):
            sector_cash_note = (
                " For securities companies, negative CFO can reflect margin lending or financial-asset expansion; "
                "interpret it with funding/leverage and never as a standalone distress signal."
            )
        sections.extend([
            "", "## Cash-flow evidence",
            "Quarter is preferred for recency; annual is the completeness fallback. "
            "cfa18/cfa26/cfa34/cfa35 are period flows. cfa38 is ending cash (point-in-time): "
            "never describe cfa38 itself as positive/negative cash flow." + sector_cash_note,
            "```json", _json_block(cashflow, max_chars=850), "```",
        ])

    bullets = _news_bullets(pack.get("news_rows") or [], budget["news_bullets"])
    if bullets:
        sections.extend([
            "", f"## Dated news / industry evidence (AnySearch: {pack.get('anysearch_quality') or 'unknown'})",
            *bullets,
        ])

    macro = pack.get("market_context") or {}
    if macro:
        sections.extend(
            [
                "",
                "## VN macro / market context",
                "```json",
                _json_block(macro, max_chars=900),
                "```",
            ]
        )
    elif pack.get("macro_markdown"):
        sections.extend(
            [
                "",
                "## VN macro pack (excerpt)",
                truncate_text(str(pack.get("macro_markdown")), 600),
            ]
        )

    analyst_bits = [
        _excerpt_report("Market analyst", market_report),
        _excerpt_report("News analyst", news_report),
        _excerpt_report("Fundamentals analyst", fundamentals_report),
        _excerpt_report("Sentiment analyst", sentiment_report),
    ]
    analyst_bits = [b for b in analyst_bits if b]
    if analyst_bits:
        sections.extend(["", "## Analyst excerpts (short)"])
        sections.extend(analyst_bits)

    brief = "\n".join(sections).strip() + "\n"
    return truncate_text(brief, max_chars)


def create_briefing_node():
    """LangGraph node: compile ``compiled_brief`` after analysts finish."""

    def briefing_node(state) -> dict:
        try:
            from tradingagents.dataflows.config import get_config

            config = get_config()
            pack = dict(config.get("vn_data_pack") or {})
            news_config = config.get("vn_news") or {}
            pack["news_rows"] = list(news_config.get("prefetched_rows") or [])
            pack["anysearch_quality"] = news_config.get("anysearch_quality") or "unknown"
        except Exception:
            pack = {}
        if not isinstance(pack, dict):
            pack = {}

        budget = brief_budget_for_tier(str(pack.get("model_tier") or "low"))
        brief = compile_research_brief(
            ticker=str(state.get("company_of_interest") or pack.get("ticker") or ""),
            trade_date=str(state.get("trade_date") or pack.get("analysis_date") or ""),
            data_pack=pack,
            market_report=state.get("market_report") or "",
            news_report=state.get("news_report") or "",
            fundamentals_report=state.get("fundamentals_report") or "",
            sentiment_report=state.get("sentiment_report") or "",
            max_chars=budget["max_chars"],
        )
        return {"compiled_brief": brief}

    return briefing_node


def get_debate_research_context(state) -> str:
    """Prefer compiled brief; fall back to full analyst essays (legacy)."""
    brief = (state.get("compiled_brief") or "").strip()
    if brief:
        return (
            "Compiled research brief (primary evidence — prefer this over long essays):\n"
            f"{brief}"
        )
    market_research_report = state.get("market_report") or ""
    sentiment_report = state.get("sentiment_report") or ""
    news_report = state.get("news_report") or ""
    fundamentals_report = state.get("fundamentals_report") or ""
    return (
        f"Market research report: {market_research_report}\n"
        f"Social media sentiment report: {sentiment_report}\n"
        f"Latest world affairs news: {news_report}\n"
        f"Fundamentals report: {fundamentals_report}"
    )
