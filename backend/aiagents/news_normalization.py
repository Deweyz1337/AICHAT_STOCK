from __future__ import annotations

import re
from datetime import datetime, time, timedelta, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime


GENERIC_COMPANY_TOKENS = {
    "cong",
    "cong ty",
    "co phan",
    "ctcp",
    "tap doan",
    "tong",
    "holdings",
    "jsc",
    "corp",
    "corporation",
    "group",
    "viet",
    "nam",
    "vietnam",
}

HTML_TAG_RE = re.compile(r"<[^>]+>")


def clean_text(value: str) -> str:
    no_html = HTML_TAG_RE.sub("", value or "")
    return re.sub(r"\s+", " ", no_html).strip()


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def parse_curr_date(curr_date: str) -> datetime:
    parsed = datetime.fromisoformat(str(curr_date).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = datetime.combine(parsed.date(), time.max, tzinfo=timezone.utc)
    return as_utc(parsed)


def parse_published_at(value: str | datetime | None) -> datetime | None:
    if isinstance(value, datetime):
        return as_utc(value)
    if not value:
        return None
    try:
        return as_utc(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except ValueError:
        try:
            return as_utc(parsedate_to_datetime(str(value)))
        except Exception:
            return None


def aliases(symbol: str, company_name: str = "", configured_aliases: dict | None = None) -> set[str]:
    values = {symbol.upper(), symbol.lower()}
    if company_name:
        values.add(company_name)
        for token in re.split(r"[,\-()\s]+", company_name):
            cleaned = clean_text(token).lower()
            if cleaned and cleaned not in GENERIC_COMPANY_TOKENS and len(cleaned) >= 3:
                values.add(cleaned)
    for value in (configured_aliases or {}).get(symbol.upper(), []):
        if value:
            values.add(str(value))
    return {clean_text(value) for value in values if clean_text(value)}


def relevance_reason(title: str, summary: str, url: str, alias_set: set[str]) -> tuple[str, float, list[str]]:
    haystack = f"{title} {summary} {url}".lower()
    matched = [alias for alias in alias_set if alias.lower() in haystack]
    if matched:
        matched_sorted = sorted(matched, key=str.lower)
        return f"matched aliases: {', '.join(matched_sorted)}", 0.90, matched_sorted
    best = max((SequenceMatcher(None, alias.lower(), haystack).ratio() for alias in alias_set), default=0)
    if best >= 0.62:
        return "fuzzy company-name match", 0.62, []
    return "", 0.0, []


def title_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


def dedupe_rows(rows: list[dict]) -> list[dict]:
    output = []
    for row in rows:
        title = clean_text(row.get("title", ""))
        source = clean_text(row.get("source", ""))
        if any(row.get("url") and row.get("url") == old.get("url") for old in output):
            continue
        if any(title_similarity(title, clean_text(old.get("title", ""))) >= 0.86 for old in output):
            continue
        key = (title.lower(), source.lower())
        if any((clean_text(old.get("title", "")).lower(), clean_text(old.get("source", "")).lower()) == key for old in output):
            continue
        output.append(row)
    return output


def normalize_news_rows(rows: list[dict], curr_date: str, look_back_days: int, include_stale: bool = False) -> list[dict]:
    cutoff = parse_curr_date(curr_date)
    start = cutoff - timedelta(days=look_back_days)
    normalized = []
    for row in rows:
        title = clean_text(str(row.get("title") or ""))
        source = clean_text(str(row.get("source") or row.get("source_name") or ""))
        url = clean_text(str(row.get("url") or ""))
        published = parse_published_at(row.get("published_at"))
        if not title or not source or not url or published is None:
            continue
        is_stale = published < start or published > cutoff + timedelta(days=1)
        if is_stale and not include_stale:
            continue
        normalized.append(
            {
                "title": title,
                "source": source,
                "url": url,
                "published_at": published.isoformat(),
                "summary": clean_text(str(row.get("summary") or "")),
                "language": clean_text(str(row.get("language") or "vi")),
                "matched_terms": row.get("matched_terms") or [],
                "relevance_score": row.get("relevance_score"),
                "source_quality": clean_text(str(row.get("source_quality") or "financial_media")),
                "is_stale": is_stale,
                "stale_reason": "outside configured lookback window" if is_stale else "",
                "relevance": clean_text(str(row.get("relevance") or "")),
            }
        )
    return dedupe_rows(normalized)
