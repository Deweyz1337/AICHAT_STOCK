from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Iterable
from urllib.parse import quote_plus

import feedparser
import requests

from aiagents.news_normalization import (
    aliases,
    clean_text,
    dedupe_rows,
    normalize_news_rows,
    relevance_reason,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RawNewsArticle:
    title: str
    url: str
    source_name: str
    published_at: datetime | None = None
    summary: str = ""
    keywords: tuple[str, ...] = ()


CATEGORY_FEEDS: dict[str, dict[str, list[str]]] = {
    "stock_market": {
        "vnexpress": ["https://vnexpress.net/rss/kinh-doanh.rss"],
        "cafef": ["https://cafef.vn/thi-truong-chung-khoan.rss"],
        "vietstock": ["https://vietstock.vn/830/chung-khoan/co-phieu.rss"],
    },
    "macro": {
        "cafef": ["https://cafef.vn/vi-mo-dau-tu.rss"],
        "vietstock": ["https://vietstock.vn/761/kinh-te/vi-mo.rss"],
    },
    "banking": {"cafef": ["https://cafef.vn/tai-chinh-ngan-hang.rss"]},
    "real_estate": {"cafef": ["https://cafef.vn/bat-dong-san.rss"]},
    "business": {
        "vnexpress": ["https://vnexpress.net/rss/kinh-doanh.rss"],
        "cafef": ["https://cafef.vn/doanh-nghiep.rss"],
        "vietstock": ["https://vietstock.vn/737/doanh-nghiep/hoat-dong-kinh-doanh.rss"],
    },
    "insider": {"vietstock": ["https://vietstock.vn/739/chung-khoan/giao-dich-noi-bo.rss"]},
    "ipo_listing": {"vietstock": ["https://vietstock.vn/741/chung-khoan/niem-yet.rss"]},
}

DEFAULT_CATEGORIES = ["stock_market", "business", "macro", "banking", "real_estate"]
SOURCE_NAMES = {"vnexpress": "VnExpress", "cafef": "CafeF", "vietstock": "VietStock"}
SOURCE_PRIORITY = {"VietStock": 3, "CafeF": 2, "VnExpress": 1, "Google News RSS": 0}


def iter_feed_urls(categories: Iterable[str] | None) -> list[tuple[str, str]]:
    chosen = list(categories or DEFAULT_CATEGORIES)
    seen: set[tuple[str, str]] = set()
    feeds: list[tuple[str, str]] = []
    for category in chosen:
        for source_key, urls in CATEGORY_FEEDS.get(category, {}).items():
            for url in urls:
                key = (source_key, url)
                if key not in seen:
                    seen.add(key)
                    feeds.append((source_key, url))
    return feeds


def parse_entry_date(entry) -> datetime | None:
    value = entry.get("published") or entry.get("updated")
    if not value:
        return None
    try:
        return parsedate_to_datetime(value)
    except Exception:
        return None


def source_headers(source_key: str) -> dict[str, str]:
    referer = "https://vietstock.vn/" if source_key == "vietstock" else "https://www.google.com/"
    return {
        "User-Agent": "Mozilla/5.0 (compatible; TradingWebNewsBot/1.0)",
        "Accept": "application/rss+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5",
        "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
        "Referer": referer,
    }


def parse_feed(source_key: str, url: str, limit: int) -> list[RawNewsArticle]:
    source_name = SOURCE_NAMES[source_key]
    response = requests.get(url, timeout=15, headers=source_headers(source_key))
    response.raise_for_status()
    feed = feedparser.parse(response.text)
    articles: list[RawNewsArticle] = []
    for entry in feed.entries[:limit]:
        link = str(entry.get("link") or "").strip()
        title = clean_text(str(entry.get("title") or ""))
        if not title or not link:
            continue
        tags = tuple(tag.get("term", "") for tag in getattr(entry, "tags", []) if tag.get("term"))
        articles.append(
            RawNewsArticle(
                title=title,
                url=link,
                source_name=source_name,
                published_at=parse_entry_date(entry),
                summary=clean_text(str(entry.get("description") or entry.get("summary") or "")),
                keywords=tags,
            )
        )
    return articles


def fetch_vn_rss_articles(categories: list[str] | None = None, max_per_source: int = 30) -> list[RawNewsArticle]:
    articles: list[RawNewsArticle] = []
    counts: dict[str, int] = {}
    seen_urls: set[str] = set()
    for source_key, url in iter_feed_urls(categories):
        remaining = max_per_source - counts.get(source_key, 0)
        if remaining <= 0:
            continue
        try:
            for article in parse_feed(source_key, url, remaining):
                if article.url in seen_urls:
                    continue
                seen_urls.add(article.url)
                articles.append(article)
                counts[source_key] = counts.get(source_key, 0) + 1
        except Exception as exc:
            logger.warning("VN RSS fetch failed source=%s url=%s error=%s", source_key, url, exc)
    return articles


def fetch_google_news_rss(symbol: str, company_name: str, curr_date: str, look_back_days: int) -> list[dict]:
    query = quote_plus(f"{symbol} {company_name or symbol} co phieu")
    url = f"https://news.google.com/rss/search?q={query}&hl=vi&gl=VN&ceid=VN:vi"
    response = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
    response.raise_for_status()
    feed = feedparser.parse(response.text)
    rows = []
    for entry in feed.entries[:20]:
        rows.append(
            {
                "title": clean_text(str(entry.get("title") or "")),
                "source": "Google News RSS",
                "url": str(entry.get("link") or ""),
                "published_at": str(entry.get("published") or ""),
                "summary": clean_text(str(entry.get("summary") or "")),
                "language": "vi",
                "relevance": "google_news_query",
            }
        )
    return rows


def collect_vn_news_rows(
    symbol: str,
    curr_date: str,
    look_back_days: int = 14,
    company_name: str = "",
    categories: list[str] | None = None,
    max_per_source: int = 30,
    min_web_news_rows: int = 2,
    allow_google_news_fallback: bool = True,
    configured_aliases: dict | None = None,
) -> list[dict]:
    alias_set = aliases(symbol, company_name, configured_aliases)
    rows: list[dict] = []
    for article in fetch_vn_rss_articles(categories=categories, max_per_source=max_per_source):
        reason, score, matched = relevance_reason(article.title, article.summary, article.url, alias_set)
        if not reason:
            continue
        rows.append(
            {
                "title": article.title,
                "source": article.source_name,
                "url": article.url,
                "published_at": article.published_at.isoformat() if article.published_at else "",
                "summary": article.summary,
                "language": "vi",
                "matched_terms": matched or [reason],
                "relevance_score": score,
                "source_quality": str(SOURCE_PRIORITY.get(article.source_name, 1)),
                "relevance": reason,
            }
        )

    if len(rows) < min_web_news_rows and allow_google_news_fallback:
        try:
            rows.extend(fetch_google_news_rss(symbol, company_name, curr_date, look_back_days))
        except Exception as exc:
            logger.warning("Google News RSS fallback failed symbol=%s error=%s", symbol, exc)

    rows = sorted(rows, key=lambda row: SOURCE_PRIORITY.get(row.get("source"), 0), reverse=True)
    return normalize_news_rows(dedupe_rows(rows), curr_date, look_back_days)
