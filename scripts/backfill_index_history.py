"""
Backfill index OHLCV history using Vietcap gap-chart API.

Crawls daily OHLC data for VN market indices and saves to local JSON.
After verification, the data can be imported into the CLAW PostgreSQL DB.

Usage:
    python scripts/backfill_index_history.py                     # crawl all indices
    python scripts/backfill_index_history.py --symbols VNINDEX   # single index
    python scripts/backfill_index_history.py --from-date 2025-01-01  # custom start
    python scripts/backfill_index_history.py --dry-run            # preview only
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import os
import random
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

VN_TZ = timezone(timedelta(hours=7))

# All 13 indices from the Big Snapshot plan + HNXIndex, HNX30
ALL_INDEX_SYMBOLS = [
    "VNINDEX", "VN30", "VN100", "VNALL",
    "VNDIAMOND", "VNFIN", "VNFINLEAD", "VNFINSELECT",
    "VNCOND", "VNCONS", "VNIND", "VNMAT", "VNENE",
    "VNHEAL", "VNIT", "VNREAL", "VNUTI",
    "VNMID", "VNSML",
    "HNXIndex", "HNX30",
]

# Vietcap gap-chart API
GAP_CHART_URL = "https://trading.vietcap.com.vn/api/chart/OHLCChart/gap-chart"
ORIGIN = "https://trading.vietcap.com.vn"


def _headers() -> dict:
    return {
        "Accept": "application/json",
        "Accept-Encoding": "gzip, deflate, br, zstd",
        "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
        "Connection": "keep-alive",
        "Content-Type": "application/json",
        "Origin": ORIGIN,
        "Referer": f"{ORIGIN}/",
        "Sec-Ch-Ua": '"Google Chrome";"v="147", "Not.A/Brand";v="8", "Chromium";v="147"',
        "Sec-Ch-Ua-Mobile": "?0",
        "Sec-Ch-Ua-Platform": '"Windows"',
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
        ),
    }


def _date_to_ts(d: date) -> int:
    """Convert date to unix timestamp (start of day UTC)."""
    dt = datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
    return int(dt.timestamp())


def _ts_to_date(ts: int | float) -> date:
    """Convert unix timestamp to date (VN timezone)."""
    return datetime.fromtimestamp(ts, VN_TZ).date()


def _safe_float(v) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
        return None if math.isnan(f) or math.isinf(f) else f
    except (TypeError, ValueError):
        return None


def fetch_gap_chart(
    session: requests.Session,
    symbol: str,
    count_back: int = 300,
    to_ts: int | None = None,
    max_retries: int = 3,
) -> list[dict]:
    """
    Fetch OHLCV candles from Vietcap gap-chart API.
    
    Returns list of candle dicts from API response.
    Each candle has: o, h, l, c, v, t (unix timestamp), s (symbol)
    """
    if to_ts is None:
        to_ts = int(time.time())
    
    payload = {
        "timeFrame": "ONE_DAY",
        "symbols": [symbol],
        "countBack": count_back,
        "to": to_ts,
    }
    
    for attempt in range(1, max_retries + 1):
        try:
            resp = session.post(
                GAP_CHART_URL,
                json=payload,
                headers=_headers(),
                timeout=20,
            )
            if resp.status_code == 200:
                data = resp.json()
                # Response format: list of candle objects or dict with data key
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    # Try common response wrappers
                    return data.get("data", data.get("content", []))
                return []
            if resp.status_code == 429:
                wait = 2 ** attempt * 5 + random.uniform(0, 3)
                logger.warning("429 rate limited for %s, waiting %.1fs", symbol, wait)
                time.sleep(wait)
                continue
            if resp.status_code >= 500:
                logger.warning("Server error %d for %s, retrying...", resp.status_code, symbol)
                time.sleep(2 ** attempt)
                continue
            logger.error("HTTP %d for %s: %s", resp.status_code, symbol, resp.text[:200])
            return []
        except (requests.ConnectionError, requests.Timeout) as e:
            logger.warning("Attempt %d for %s: %s", attempt, symbol, e)
            if attempt < max_retries:
                time.sleep(2 ** attempt)
            else:
                raise
    
    return []


def parse_candles(symbol: str, raw_candles: list[dict]) -> list[dict]:
    """
    Parse raw API candle data into normalized rows for DB insertion.
    
    Vietcap gap-chart returns candles in batch format per symbol:
        {symbol: "VNINDEX", o: [...], h: [...], l: [...], c: [...], v: [...], t: [...]}
    where each field is a parallel array of values.
    """
    rows = []
    for batch in raw_candles:
        # Array-based format: o, h, l, c, v, t are parallel arrays
        opens = batch.get("o", [])
        highs = batch.get("h", [])
        lows = batch.get("l", [])
        closes = batch.get("c", [])
        volumes = batch.get("v", [])
        timestamps = batch.get("t", [])
        
        if isinstance(closes, list) and closes:
            # Parallel array format
            n = len(closes)
            for i in range(n):
                ts = timestamps[i] if i < len(timestamps) else None
                o = _safe_float(opens[i]) if i < len(opens) else None
                h = _safe_float(highs[i]) if i < len(highs) else None
                l = _safe_float(lows[i]) if i < len(lows) else None
                c = _safe_float(closes[i]) if i < len(closes) else None
                v = _safe_float(volumes[i]) if i < len(volumes) else None
                
                if ts is None or c is None:
                    continue
                
                # Convert timestamp to date
                if isinstance(ts, (int, float)):
                    trading_date = _ts_to_date(ts)
                elif isinstance(ts, str):
                    try:
                        trading_date = _ts_to_date(int(ts))
                    except ValueError:
                        try:
                            trading_date = datetime.fromisoformat(
                                ts.replace("Z", "+00:00")
                            ).date()
                        except ValueError:
                            continue
                else:
                    continue
                
                rows.append({
                    "symbol": symbol,
                    "instrument_type": "index",
                    "trading_date": trading_date.isoformat(),
                    "open_price": o,
                    "high_price": h,
                    "low_price": l,
                    "close_price": c,
                    "volume": int(v) if v is not None else None,
                    "source": "vietcap_gap_chart",
                })
        else:
            # Single candle object format (fallback)
            ts = batch.get("t") or batch.get("time")
            c = _safe_float(batch.get("c") or batch.get("close"))
            if ts is None or c is None:
                continue
            trading_date = _ts_to_date(int(ts)) if isinstance(ts, (int, float)) else None
            if trading_date is None:
                continue
            rows.append({
                "symbol": symbol,
                "instrument_type": "index",
                "trading_date": trading_date.isoformat(),
                "open_price": _safe_float(batch.get("o")),
                "high_price": _safe_float(batch.get("h")),
                "low_price": _safe_float(batch.get("l")),
                "close_price": c,
                "volume": int(_safe_float(batch.get("v")) or 0),
                "source": "vietcap_gap_chart",
            })
    
    # Sort by date ascending, deduplicate
    seen = set()
    unique_rows = []
    for r in sorted(rows, key=lambda x: x["trading_date"]):
        if r["trading_date"] not in seen:
            seen.add(r["trading_date"])
            unique_rows.append(r)
    
    return unique_rows


def crawl_index_history(
    symbol: str,
    from_date: date,
    to_date: date,
    session: requests.Session,
    batch_size: int = 300,
) -> list[dict]:
    """
    Crawl full history for one index symbol by paginating backwards.
    
    The gap-chart API returns `countBack` candles ending at `to` timestamp.
    We paginate backwards until we reach `from_date`.
    """
    all_rows = []
    cursor_ts = _date_to_ts(to_date + timedelta(days=1))  # end of to_date
    min_date_seen = to_date
    max_attempts = 50  # safety limit for pagination (supports ~15000 candles at 300/batch)
    
    for page in range(max_attempts):
        logger.info(
            "  %s page=%d cursor=%s (min_date_seen=%s, target=%s)",
            symbol, page, datetime.fromtimestamp(cursor_ts, VN_TZ).date(),
            min_date_seen, from_date,
        )
        
        raw = fetch_gap_chart(session, symbol, count_back=batch_size, to_ts=cursor_ts)
        if not raw:
            logger.info("  %s: no more data at page %d", symbol, page)
            break
        
        rows = parse_candles(symbol, raw)
        if not rows:
            logger.info("  %s: no parseable candles at page %d (raw=%d)", symbol, page, len(raw))
            # Log first raw candle for debugging
            if raw:
                logger.info("  Sample raw candle: %s", json.dumps(raw[0], default=str)[:300])
            break
        
        logger.info(
            "  %s: got %d candles [%s → %s]",
            symbol, len(rows), rows[0]["trading_date"], rows[-1]["trading_date"],
        )
        all_rows.extend(rows)
        
        # Check if we've reached our target start date
        earliest = date.fromisoformat(rows[0]["trading_date"])
        if earliest <= from_date:
            break
        
        # Move cursor backwards
        cursor_ts = _date_to_ts(earliest) - 1  # 1 second before earliest candle
        
        # Rate limiting
        time.sleep(random.uniform(0.5, 1.5))
    
    # Deduplicate and filter to date range
    seen = set()
    filtered = []
    for r in sorted(all_rows, key=lambda x: x["trading_date"]):
        td = r["trading_date"]
        if td not in seen and from_date <= date.fromisoformat(td) <= to_date:
            seen.add(td)
            filtered.append(r)
    
    return filtered


def main():
    parser = argparse.ArgumentParser(description="Backfill index OHLCV history from Vietcap")
    parser.add_argument(
        "--symbols", nargs="*", default=None,
        help="Index symbols to crawl (default: all 21 indices)",
    )
    parser.add_argument(
        "--from-date", default="2000-01-01",
        help="Start date YYYY-MM-DD (default: 2000-01-01 — crawl all available history)",
    )
    parser.add_argument(
        "--to-date", default="",
        help="End date YYYY-MM-DD (default: today)",
    )
    parser.add_argument(
        "--output-dir", default="output/index_backfill",
        help="Output directory for JSON files",
    )
    parser.add_argument("--batch-size", type=int, default=300)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args()
    
    logging.basicConfig(
        level=getattr(logging, args.log_level.upper()),
        format="%(asctime)s %(levelname)s %(message)s",
    )
    
    symbols = args.symbols or ALL_INDEX_SYMBOLS
    from_dt = date.fromisoformat(args.from_date)
    to_dt = date.fromisoformat(args.to_date) if args.to_date else date.today()
    out_dir = Path(args.output_dir)
    
    logger.info("=" * 60)
    logger.info("Index History Backfill — Vietcap gap-chart API")
    logger.info("=" * 60)
    logger.info("Symbols:    %s", ", ".join(symbols))
    logger.info("Date range: %s → %s", from_dt, to_dt)
    logger.info("Output:     %s", out_dir)
    logger.info("Batch size: %d", args.batch_size)
    
    if args.dry_run:
        logger.info("DRY RUN — no requests will be made")
        return
    
    out_dir.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    summary = {}
    
    for i, symbol in enumerate(symbols, 1):
        logger.info("\n[%d/%d] Crawling %s ...", i, len(symbols), symbol)
        
        try:
            rows = crawl_index_history(
                symbol, from_dt, to_dt, session, args.batch_size,
            )
        except Exception as exc:
            logger.error("FAILED %s: %s", symbol, exc)
            summary[symbol] = {"status": "failed", "error": str(exc)}
            continue
        
        if not rows:
            logger.warning("  %s: 0 rows — API may not support this index", symbol)
            summary[symbol] = {"status": "empty", "rows": 0}
            continue
        
        # Save to JSON
        out_file = out_dir / f"{symbol}.json"
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=2, ensure_ascii=False)
        
        summary[symbol] = {
            "status": "ok",
            "rows": len(rows),
            "from": rows[0]["trading_date"],
            "to": rows[-1]["trading_date"],
            "latest_close": rows[-1]["close_price"],
        }
        logger.info(
            "  %s: saved %d rows [%s → %s] close=%s → %s",
            symbol, len(rows), rows[0]["trading_date"], rows[-1]["trading_date"],
            rows[0]["close_price"], rows[-1]["close_price"],
        )
        
        # Rate limiting between symbols
        if i < len(symbols):
            time.sleep(random.uniform(1.0, 2.0))
    
    # Save summary
    summary_file = out_dir / "_summary.json"
    with open(summary_file, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    
    logger.info("\n" + "=" * 60)
    logger.info("SUMMARY")
    logger.info("=" * 60)
    for sym, info in summary.items():
        if info["status"] == "ok":
            logger.info("  ✅ %-15s %4d rows  [%s → %s]  close=%s",
                        sym, info["rows"], info["from"], info["to"], info["latest_close"])
        elif info["status"] == "empty":
            logger.info("  ⚠️  %-15s EMPTY", sym)
        else:
            logger.info("  ❌ %-15s FAILED: %s", sym, info.get("error", "?"))
    
    total_rows = sum(v["rows"] for v in summary.values() if v.get("rows"))
    ok_count = sum(1 for v in summary.values() if v["status"] == "ok")
    logger.info("\nTotal: %d/%d indices OK, %d rows saved to %s",
                ok_count, len(symbols), total_rows, out_dir)


if __name__ == "__main__":
    main()
