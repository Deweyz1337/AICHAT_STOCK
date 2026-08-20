"""AnySearch HTTP client for supplemental VN news (non-fatal on failure).

Env:
  ANYSEARCH_ENABLED   — truthy to enable
  ANYSEARCH_API_KEY   — API key (never hardcode)
  ANYSEARCH_BASE_URL  — optional base URL override
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any
from urllib.parse import urljoin

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.anysearch.com/v1/"


class AnySearchError(Exception):
    """Transport or HTTP failure talking to AnySearch (outer merge stays non-fatal)."""


def anysearch_enabled() -> bool:
    enabled = getattr(settings, "ANYSEARCH_ENABLED", False)
    # AnySearch officially supports anonymous requests with a lower IP-based
    # quota. A configured key remains preferred for production.
    return bool(enabled)


def _base_url() -> str:
    raw = (getattr(settings, "ANYSEARCH_BASE_URL", "") or "").strip() or DEFAULT_BASE_URL
    if raw.rstrip("/").endswith("/search"):
        raw = raw.rstrip("/")[: -len("/search")]
    if not raw.endswith("/"):
        raw = raw + "/"
    return raw


def search_anysearch(
    query: str,
    *,
    max_results: int = 8,
    language: str = "vi",
    ticker: str = "",
    timeout: float = 12.0,
    consumer: str = "shared",
) -> list[dict[str, Any]]:
    """POST a search query. Returns normalized rows.

    Raises ``AnySearchError`` on transport/HTTP failures so callers can mark
    quality as ``error``. Empty query / disabled returns ``[]`` without error.
    """
    if not anysearch_enabled():
        return []
    q = (query or "").strip()
    if not q:
        return []

    api_key = (getattr(settings, "ANYSEARCH_API_KEY", "") or "").strip()
    url = urljoin(_base_url(), "search")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    # Never send an empty/placeholder Authorization header: invalid auth does
    # not fall back to anonymous mode at the AnySearch gateway.
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {
        "query": q,
        "max_results": int(max_results),
        "language": language or "vi",
        "zone": "intl",
        "content_types": ["web", "news", "doc"],
    }
    if ticker:
        payload["params"] = {"ticker": ticker.strip().upper()}
    consumer_name = str(consumer or "shared").strip().lower()[:40]
    logger.info("event=ai.anysearch.request consumer=%s", consumer_name)
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        # Exception strings from requests/httpx may include the configured endpoint.
        # Log only the class and expose only a stable, secret-free error type.
        logger.warning(
            "event=ai.anysearch.error consumer=%s error_type=%s",
            consumer_name,
            type(exc).__name__,
        )
        raise AnySearchError(type(exc).__name__) from exc

    rows = _normalize_results(data, max_results=max_results)
    logger.info("event=ai.anysearch.complete consumer=%s results=%s", consumer_name, len(rows))
    return rows


def _normalize_results(data: Any, *, max_results: int) -> list[dict[str, Any]]:
    if data is None:
        return []
    if isinstance(data, dict):
        nested = data.get("data")
        if isinstance(nested, dict):
            items = nested.get("results") or nested.get("items") or []
        else:
            items = data.get("results") or data.get("items") or nested or []
    elif isinstance(data, list):
        items = data
    else:
        return []

    rows: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or item.get("name") or "").strip()
        if not title:
            continue
        url = str(item.get("url") or item.get("link") or item.get("href") or "").strip()
        # Skip results without a real URL (avoid dummy anysearch:// links in UI).
        if not url:
            continue
        source = str(
            item.get("source")
            or item.get("source_name")
            or item.get("publisher")
            or "AnySearch"
        ).strip()
        summary = str(item.get("summary") or item.get("snippet") or item.get("description") or "").strip()
        published = str(
            item.get("published_at")
            or item.get("published")
            or item.get("date")
            or item.get("publishedDate")
            or ""
        ).strip()
        rows.append(
            {
                "title": title,
                "source": source,
                "url": url,
                "published_at": published,
                "summary": summary,
                "language": str(item.get("language") or "vi"),
                "matched_terms": list(item.get("matched_terms") or []),
                "relevance_score": item.get("relevance_score") or item.get("score"),
                "source_quality": "anysearch",
                "relevance": "anysearch",
                "is_stale": False,
            }
        )
        if len(rows) >= max_results:
            break
    return rows


def anysearch_queries_for_run(
    ticker: str,
    company_name: str = "",
    *,
    model_tier: str = "low",
    industry_name: str = "",
    peer_tickers: list[str] | None = None,
    analysis_year: int | None = None,
) -> list[str]:
    """Build symbol-aware coverage queries; callers apply the tier limit."""
    symbol = (ticker or "").strip().upper()
    name = (company_name or "").strip()
    tier = (model_tier or "low").lower()
    year = int(analysis_year or date.today().year)
    company = name or symbol
    primary = f"{symbol} {company} chứng khoán tin mới nhất"
    queries = [primary]
    if tier == "premium":
        industry = (industry_name or "").strip()
        peers = " ".join(str(item).strip().upper() for item in (peer_tickers or [])[:3] if item)
        queries.extend([
            f"{symbol} {company} kết quả kinh doanh doanh thu lợi nhuận biên dòng tiền {year - 1} {year}",
            f"{symbol} {company} kế hoạch kinh doanh chiến lược AGM đại hội cổ đông {year}",
            f"{industry or company} Việt Nam triển vọng ngành chu kỳ quy định {year}",
            f"{symbol} {peers} thị phần so sánh đối thủ cạnh tranh".strip(),
            f"{company} sản phẩm kênh phân phối khách hàng nhà cung cấp đối tác",
            f"{symbol} nợ vay trái phiếu tăng vốn ESOP pha loãng cổ tức",
            f"{symbol} ban lãnh đạo quản trị giao dịch nội bộ cổ đông lớn",
            f"{company} pháp lý kiện tụng thuế thanh tra vi phạm lao động",
            f"{symbol} báo cáo phân tích công ty chứng khoán định giá P/E P/B triển vọng",
            f"{symbol} rủi ro khó khăn cạnh tranh suy giảm tiêu cực",
            f"{industry or company} Việt Nam thị phần nhu cầu giá đầu vào chính sách",
        ])

        industry_lower = industry.lower()
        if any(token in industry_lower for token in ("tài chính", "chứng khoán")):
            queries.extend([
                f"{symbol} dư nợ margin thị phần môi giới tự doanh chi phí vốn",
                f"thanh khoản thị trường chứng khoán Việt Nam margin IPO nâng hạng {year}",
            ])
        elif "ngân hàng" in industry_lower:
            queries.extend([
                f"{symbol} NIM CASA nợ xấu bao phủ tín dụng bất động sản",
                f"ngân hàng Việt Nam tăng trưởng tín dụng lãi suất nợ xấu {year}",
            ])
        elif "bất động sản" in industry_lower:
            queries.extend([
                f"{symbol} dự án pháp lý presales bàn giao tồn kho trái phiếu",
                f"bất động sản Việt Nam pháp lý tín dụng nguồn cung nhu cầu {year}",
            ])
        elif any(token in industry_lower for token in ("công nghệ", "phần mềm")):
            queries.extend([
                f"{symbol} đơn hàng xuất khẩu phần mềm AI nhân sự tỷ giá",
                f"dịch vụ công nghệ thông tin Việt Nam AI chuyển đổi số cạnh tranh {year}",
            ])
        elif any(token in industry_lower for token in ("thép", "vật liệu")):
            queries.extend([
                f"{symbol} sản lượng HRC thép xây dựng biên lợi nhuận công suất",
                f"giá thép quặng sắt than cốc chống bán phá giá Việt Nam {year}",
            ])

    # Stable de-duplication keeps logs and tests deterministic.
    return list(dict.fromkeys(query.strip() for query in queries if query.strip()))


def fetch_anysearch_rows_for_run(
    ticker: str,
    company_name: str = "",
    *,
    model_tier: str = "low",
    industry_name: str = "",
    peer_tickers: list[str] | None = None,
    analysis_year: int | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Return (rows, data_quality) where quality is ok|partial|missing|disabled|error."""
    if not anysearch_enabled():
        return [], "disabled"

    tier = (model_tier or "low").lower()
    max_results_per_query = int(getattr(settings, "ANYSEARCH_RESULTS_PER_QUERY", 8))
    max_rows = int(getattr(settings, "ANYSEARCH_MAX_ROWS_PREMIUM", 48)) if tier == "premium" else int(
        getattr(settings, "ANYSEARCH_MAX_ROWS_FREE", 8)
    )
    queries = anysearch_queries_for_run(
        ticker,
        company_name,
        model_tier=tier,
        industry_name=industry_name,
        peer_tickers=peer_tickers,
        analysis_year=analysis_year,
    )
    query_budget = int(getattr(settings, "ANYSEARCH_PREMIUM_QUERY_LIMIT", 12)) if tier == "premium" else int(
        getattr(settings, "ANYSEARCH_FREE_QUERY_LIMIT", 1)
    )
    batches: list[list[dict[str, Any]]] = []
    errors = 0
    for query_index, query in enumerate(queries[:query_budget]):
        try:
            batch = search_anysearch(
                query,
                max_results=max_results_per_query,
                ticker=ticker,
                consumer="tradingagents",
            )
        except AnySearchError:
            errors += 1
            continue
        except Exception:
            errors += 1
            continue
        for row in batch:
            row["search_query"] = query
            row["search_bucket"] = f"q{query_index + 1}"
        batches.append(batch)

    # Round-robin across queries so company-news results cannot crowd out
    # industry, peer, governance, and risk coverage.
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    depth = 0
    while len(merged) < max_rows and any(depth < len(batch) for batch in batches):
        for batch in batches:
            if depth >= len(batch):
                continue
            row = batch[depth]
            key = (row.get("url") or row.get("title") or "").lower()
            if key and key not in seen:
                seen.add(key)
                merged.append(row)
                if len(merged) >= max_rows:
                    break
        depth += 1

    if merged:
        quality = "ok" if errors == 0 else "partial"
        return merged[:max_rows], quality
    if errors:
        return [], "error"
    return [], "missing"
