from __future__ import annotations

from datetime import datetime, time, timezone
from typing import Iterable

from django.utils.dateparse import parse_date, parse_datetime

from aiagents.db_safety import safe_db_call
from aiagents.models import AnalysisNewsItem, AnalysisRun


def _clean(value) -> str:
    return str(value or "").strip()


def _parse_published_at(value) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = parse_datetime(_clean(value))
        if parsed is None:
            parsed_date = parse_date(_clean(value))
            if parsed_date is None:
                return None
            parsed = datetime.combine(parsed_date, time.min)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _company_name_from_detail(detail) -> str:
    if not detail:
        return ""
    if isinstance(detail, dict):
        for key in ("company_name", "name", "short_name", "organ_name", "ticker_name"):
            if detail.get(key):
                return _clean(detail[key])
        return ""
    for key in ("company_name", "name", "short_name", "organ_name", "ticker_name"):
        value = getattr(detail, key, "")
        if value:
            return _clean(value)
    return ""


def get_company_name_for_run(run: AnalysisRun) -> str:
    try:
        from clawdata.ai_services import get_ai_company_profile
    except Exception:
        return ""
    return safe_db_call(
        lambda: _company_name_from_detail(get_ai_company_profile(run.ticker)),
        "",
    )


def replace_run_news_items(run: AnalysisRun, rows: Iterable[dict]) -> list[AnalysisNewsItem]:
    AnalysisNewsItem.objects.filter(analysis_run=run).delete()
    objects: list[AnalysisNewsItem] = []
    for row in rows:
        title = _clean(row.get("title"))
        source = _clean(row.get("source") or row.get("source_name"))
        url = _clean(row.get("url"))
        published_at = _parse_published_at(row.get("published_at"))
        if not title or not source:
            continue
        objects.append(
            AnalysisNewsItem(
                analysis_run=run,
                ticker=run.ticker.upper(),
                title=title[:500],
                source_name=source[:160],
                url=url[:1000],
                published_at=published_at,
                language=_clean(row.get("language") or "vi")[:16],
                summary=_clean(row.get("summary")),
                matched_terms=list(row.get("matched_terms") or []),
                relevance_score=row.get("relevance_score"),
                source_quality=_clean(row.get("source_quality"))[:40],
                is_stale=bool(row.get("is_stale", False)),
                stale_reason=_clean(row.get("stale_reason"))[:255],
                raw_payload=dict(row),
            )
        )
    if objects:
        AnalysisNewsItem.objects.bulk_create(objects)
    return list(AnalysisNewsItem.objects.filter(analysis_run=run).order_by("-published_at", "id"))


def serialize_news_items(items: Iterable[AnalysisNewsItem]) -> list[dict]:
    rows = []
    for item in items:
        rows.append(
            {
                "title": item.title,
                "source": item.source_name,
                "url": item.url,
                "published_at": item.published_at.isoformat() if item.published_at else "",
                "summary": item.summary,
                "language": item.language,
                "matched_terms": item.matched_terms,
                "relevance_score": None if item.relevance_score is None else float(item.relevance_score),
                "source_quality": item.source_quality,
                "is_stale": item.is_stale,
                "stale_reason": item.stale_reason,
                "raw_payload": item.raw_payload,
            }
        )
    return rows


def _corporate_event_rows(run: AnalysisRun, look_back_days: int) -> list[dict]:
    """Map CLAW corporate events / dividends into the shared news row schema."""
    try:
        from clawdata.ai_services import get_ai_corporate_events
    except Exception:
        return []

    def _fetch() -> list:
        return get_ai_corporate_events(run.ticker, str(run.analysis_date), lookback_days=look_back_days) or []

    events = safe_db_call(_fetch, [])

    rows: list[dict] = []
    for event in events:
        if not isinstance(event, dict):
            continue
        title = _clean(
            event.get("title")
            or event.get("event_title")
            or event.get("event_name")
            or event.get("name")
            or event.get("dividend_type")
        )
        if not title:
            continue
        published = (
            event.get("published_at")
            or event.get("event_date")
            or event.get("ex_date")
            or event.get("record_date")
            or event.get("date")
        )
        url = _clean(event.get("url") or event.get("link") or event.get("source_url") or "")
        if not url:
            # Official events may lack public URLs; keep a stable synthetic id for storage.
            event_id = _clean(event.get("id") or event.get("event_id") or published or title)
            url = f"claw://corporate-event/{run.ticker.upper()}/{event_id}"[:1000]
        source = _clean(event.get("source") or event.get("source_name") or "CLAW Corporate Events")
        summary = _clean(event.get("summary") or event.get("description") or event.get("note") or "")
        rows.append(
            {
                "title": title,
                "source": source,
                "url": url,
                "published_at": str(published or ""),
                "summary": summary,
                "language": _clean(event.get("language") or "vi"),
                "matched_terms": [run.ticker.upper()],
                "relevance_score": 1.0,
                "source_quality": "claw_events",
                "relevance": "claw_corporate_event",
                "is_stale": False,
            }
        )
    return rows


def collect_news_rows_from_sources(
    run: AnalysisRun,
    company_name: str,
) -> tuple[list[dict], dict]:
    """Collect merged news rows plus quality metadata.

    Returns ``(rows, meta)`` where ``meta`` always includes ``anysearch`` quality
    (ok|partial|missing|disabled|error) independent of whether rows survive dedupe.
    """
    from aiagents.news_sources import collect_vn_news_rows

    config = run.config_snapshot.get("vn_news") or {}
    max_age_days = int(config.get("max_age_days", 14))
    model_tier = (
        getattr(run, "model_tier", None)
        or (run.config_snapshot or {}).get("model_tier")
        or "low"
    )
    # Precedence: CLAW events > RSS > AnySearch > Google RSS (Google is inside
    # collect_vn_news_rows as fallback after primary RSS sources).
    event_rows = _corporate_event_rows(run, look_back_days=max(max_age_days, 30))
    web_rows = collect_vn_news_rows(
        run.ticker,
        str(run.analysis_date),
        look_back_days=max_age_days,
        company_name=company_name,
        categories=config.get("categories"),
        max_per_source=int(config.get("max_per_source", 30)),
        min_web_news_rows=int(config.get("min_web_news_rows", 2)),
        allow_google_news_fallback=bool(config.get("allow_google_news_fallback", True)),
        configured_aliases=config.get("aliases") or {},
    )

    anysearch_rows: list[dict] = []
    anysearch_quality = "disabled"
    try:
        from aiagents.anysearch_client import fetch_anysearch_rows_for_run
        from clawdata.ai_services import get_ai_company_peers, get_ai_company_profile

        profile = safe_db_call(lambda: get_ai_company_profile(run.ticker) or {}, {})
        industry = profile.get("icb_level4") or profile.get("icb_level3") or {}
        industry_name = industry.get("name") if isinstance(industry, dict) else str(industry or "")
        peer_limit = 5 if str(model_tier).lower() == "premium" else 2
        peers = safe_db_call(lambda: get_ai_company_peers(run.ticker, limit=peer_limit) or [], [])

        anysearch_rows, anysearch_quality = fetch_anysearch_rows_for_run(
            run.ticker,
            company_name,
            model_tier=str(model_tier),
            industry_name=str(industry_name or ""),
            peer_tickers=[str(peer.get("ticker") or "") for peer in peers],
            analysis_year=run.analysis_date.year,
        )
    except Exception:
        anysearch_quality = "error"
        anysearch_rows = []

    # Split RSS vs Google-like rows so AnySearch can sit above Google fallback.
    rss_rows: list[dict] = []
    google_rows: list[dict] = []
    for row in web_rows:
        quality = _clean(row.get("source_quality") or row.get("source") or "").lower()
        if "google" in quality:
            google_rows.append(row)
        else:
            rss_rows.append(row)

    # Deduplicate by URL then title; precedence order preserved.
    seen: set[str] = set()
    merged: list[dict] = []
    for row in [*event_rows, *rss_rows, *anysearch_rows, *google_rows]:
        key = (_clean(row.get("url")) or _clean(row.get("title"))).lower()
        if not key or key in seen:
            continue
        seen.add(key)
        merged.append(row)

    meta = {"anysearch": anysearch_quality}
    return merged, meta


def prefetch_news_rows_for_run(run: AnalysisRun) -> tuple[list[dict], dict]:
    """Prefetch + persist news; return ``(serialized_rows, meta)``."""
    company_name = get_company_name_for_run(run)
    rows, meta = collect_news_rows_from_sources(run, company_name)
    items = replace_run_news_items(run, rows)
    return serialize_news_items(items), meta
