#!/usr/bin/env python3
"""Post-fix verification: compare DB close_price with SSI fresh data."""
import asyncio
from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo
import aiohttp
import psycopg

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
DB_DSN = "dbname=openclaw user=ubuntu"

def ts(d): return int(datetime.combine(d, time.min, tzinfo=VN_TZ).timestamp())
def te(d): return int(datetime.combine(d, time.max, tzinfo=VN_TZ).timestamp())

async def fetch_ssi(symbol, fd, td):
    url = "https://iboard-api.ssi.com.vn/statistics/charts/history"
    params = {"resolution": "1D", "symbol": symbol, "from": ts(fd), "to": te(td)}
    headers = {"Accept": "application/json", "Origin": "https://iboard.ssi.com.vn",
               "Referer": "https://iboard.ssi.com.vn/", "User-Agent": "SpotCheck/2.0"}
    async with aiohttp.ClientSession() as s:
        async with s.get(url, params=params, headers=headers) as r:
            p = await r.json(content_type=None)
    data = p.get("data", {})
    result = {}
    for i, t in enumerate(data.get("t", [])):
        td = datetime.fromtimestamp(t, tz=VN_TZ).date()
        result[td] = data["c"][i]
    return result

def main():
    symbol = "ACB"
    periods = [
        (date(2024, 1, 1), date(2024, 1, 31)),
        (date(2025, 1, 1), date(2025, 1, 31)),
        (date(2026, 6, 1), date(2026, 6, 17)),
    ]
    
    ssi = {}
    for fd, td in periods:
        ssi.update(asyncio.run(fetch_ssi(symbol, fd, td)))
    
    with psycopg.connect(DB_DSN) as conn:
        rows = conn.execute("""
            SELECT ph.trading_date, ph.close_price, ph.unadjusted_close_price, 
                   ph.adjustment_factor, ets.reference_price
            FROM market_daily.price_history ph
            LEFT JOIN market_daily.equity_trading_stats ets 
                ON ets.symbol = ph.symbol AND ets.trading_date = ph.trading_date
            WHERE ph.symbol = %s AND ph.instrument_type = 'equity'
                AND ph.trading_date = ANY(%s)
            ORDER BY ph.trading_date
        """, [symbol, list(ssi.keys())]).fetchall()
    
    print(f"{'Date':<12} | {'DB close':<10} | {'SSI fresh':<10} | {'Δ close':<8} | {'DB unadj':<10} | {'Ref(k)':<8} | {'Δ unadj':<8} | {'Factor':<8} | {'Status'}")
    print("-" * 110)
    
    ok = fail = 0
    for r in rows:
        td, db_c, db_u, factor, ref = r
        ssi_c = ssi.get(td)
        ref_k = float(ref) / 1000 if ref else None
        
        d_close = abs(float(db_c) - ssi_c) if ssi_c else None
        d_unadj = abs(float(db_u) - ref_k) if ref_k and db_u else None
        
        close_ok = d_close is not None and d_close < 0.15
        unadj_ok = d_unadj is not None and d_unadj < 0.5
        
        status = ""
        if close_ok and (unadj_ok or ref_k is None):
            status = "✅"
            ok += 1
        elif close_ok:
            status = "⚠️ unadj"
            fail += 1
        else:
            status = "❌"
            fail += 1
        
        print(f"{td} | {float(db_c):>9.2f} | {ssi_c or 'N/A':>9} | {d_close or 0:>7.4f} | {float(db_u) if db_u else 'N/A':>9} | {ref_k or 'N/A':>7} | {d_unadj or 0:>7.2f} | {float(factor):>7.4f} | {status}")
    
    print(f"\nResults: {ok} ✅, {fail} ❌")

if __name__ == "__main__":
    main()
