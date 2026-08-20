from __future__ import annotations

import re
from datetime import datetime, time, timedelta, timezone

from tradingagents.dataflows.config import get_config


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _parse_curr_date(curr_date: str) -> datetime:
    parsed = datetime.fromisoformat(str(curr_date).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = datetime.combine(parsed.date(), time.max, tzinfo=timezone.utc)
    return _as_utc(parsed)


def _parse_published_at(value: str | datetime | None) -> datetime | None:
    if isinstance(value, datetime):
        return _as_utc(value)
    if not value:
        return None
    try:
        return _as_utc(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except ValueError:
        return None


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def normalize_news_rows(
    rows: list[dict],
    curr_date: str,
    look_back_days: int,
    include_stale: bool = False,
) -> list[dict]:
    cutoff = _parse_curr_date(curr_date)
    start = cutoff - timedelta(days=look_back_days)
    normalized = []
    for row in rows:
        title = _clean_text(str(row.get("title") or ""))
        source = _clean_text(str(row.get("source") or row.get("source_name") or ""))
        url = _clean_text(str(row.get("url") or ""))
        published = _parse_published_at(row.get("published_at"))
        source_quality = _clean_text(str(row.get("source_quality") or ""))
        undated_search = published is None and source_quality == "anysearch"
        if not title or not source or not url or (published is None and not undated_search):
            continue
        is_stale = False if undated_search else published < start or published > cutoff + timedelta(days=1)
        if is_stale and not include_stale:
            continue
        normalized.append(
            {
                "title": title,
                "source": source,
                "url": url,
                "published_at": "undated" if undated_search else published.isoformat(),
                "date_status": "unknown" if undated_search else "verified",
                "summary": _clean_text(str(row.get("summary") or "")),
                "language": _clean_text(str(row.get("language") or "vi")),
                "matched_terms": row.get("matched_terms") or [],
                "relevance_score": row.get("relevance_score"),
                "source_quality": source_quality,
                "is_stale": is_stale,
                "stale_reason": _clean_text(str(row.get("stale_reason") or "")),
            }
        )
    return normalized


def get_vn_news(
    symbol: str,
    curr_date: str,
    look_back_days: int = 14,
    company_name: str = "",
) -> str:
    config = get_config().get("vn_news") or {}
    rows = normalize_news_rows(config.get("prefetched_rows") or [], curr_date, look_back_days)
    label = f"{symbol.upper()} ({company_name})" if company_name else symbol.upper()
    lines = [
        f"## VN news for {label}",
        "",
        "Sources: TradingWeb-prefetched CLAW events and VN RSS/news rows.",
        "Rules: use only attributed rows below. Do not infer unreported catalysts.",
        "",
        "| Date | Source | Title | URL |",
        "|---|---|---|---|",
    ]
    if not rows:
        lines.append("| N/A | N/A | No recent attributed VN news found. Do not infer unreported catalysts. | N/A |")
    for row in rows:
        date_label = "Không rõ ngày" if row.get("date_status") == "unknown" else row['published_at'][:10]
        lines.append(f"| {date_label} | {row['source']} | {row['title']} | {row['url']} |")
    return "\n".join(lines)
