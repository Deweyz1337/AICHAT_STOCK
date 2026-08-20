"""
Async Stock Info Crawler - Fetches from stockinfo/info and a single stock/iss snapshot
Usage: python backend/crawlers/stock_info.py
"""
import asyncio
import aiohttp
import os
import sys
import django
import time
import re
import ssl
import certifi

# Setup Django
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from asgiref.sync import sync_to_async
from companies.models import Company
from market.models import CompanyStockInfo


MAX_CONCURRENT = 30
STOCKINFO_URL = 'https://kbbuddywts.kbsec.com.vn/iis-server/investment/stockinfo/info'
ISS_URL = 'https://kbbuddywts.kbsec.com.vn/iis-server/investment/stock/iss'
ISS_BATCH_SIZE = 200

HEADERS = {
    'Content-Type': 'application/json',
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'Accept': 'application/json, text/plain, */*',
    'Referer': 'https://kbbuddywts.kbsec.com.vn/'
}


async def fetch_stockinfo(session, ticker):
    """Fetch stock info (PE, PB, ROE, 52w high/low, etc)"""
    url = f"{STOCKINFO_URL}/{ticker}"
    try:
        async with session.get(url, params={'ll': 1}, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=15)) as response:
            if response.status == 200:
                return await response.json()
            return None
    except Exception:
        return None


def normalize_ticker(value):
    if value is None:
        return None
    return str(value).strip().upper()


def get_iss_ticker(item):
    """Try to extract ticker symbol from ISS snapshot item"""
    if not isinstance(item, dict):
        return None
    for key in (
        'SB', 'sb',
        'code', 'Code', 'symbol', 'Symbol', 'ticker', 'Ticker',
        'stockCode', 'StockCode', 'symbolCode', 'symbol_code', 'SYMBOL'
    ):
        raw = item.get(key)
        if raw:
            return normalize_ticker(raw)
    return None


def normalize_iss_response(data):
    """Normalize ISS response to a list of items"""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ('data', 'Data', 'items', 'Items', 'result', 'Result', 'list', 'List'):
            wrapped = data.get(key)
            if isinstance(wrapped, list):
                return wrapped
        if data and all(isinstance(v, dict) for v in data.values()):
            return list(data.values())
    return []


def count_by_exchange(tickers, ticker_exchange_map):
    counts = {}
    for ticker in tickers:
        ex = ticker_exchange_map.get(ticker, 'UNKNOWN')
        counts[ex] = counts.get(ex, 0) + 1
    return counts


async def fetch_iss_snapshot(session, tickers, ticker_exchange_map=None):
    """Fetch ISS snapshot for a list of tickers (best-effort)"""
    if not tickers:
        return []

    all_items = []
    total_batches = (len(tickers) + ISS_BATCH_SIZE - 1) // ISS_BATCH_SIZE
    for batch_idx in range(0, len(tickers), ISS_BATCH_SIZE):
        batch = tickers[batch_idx:batch_idx + ISS_BATCH_SIZE]
        payload = {'code': ','.join(batch)}
        try:
            async with session.post(ISS_URL, json=payload, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=30)) as response:
                if response.status != 200:
                    print(f"ISS batch {batch_idx // ISS_BATCH_SIZE + 1}/{total_batches}: HTTP {response.status}")
                    continue
                data = await response.json()
        except Exception:
            print(f"ISS batch {batch_idx // ISS_BATCH_SIZE + 1}/{total_batches}: request failed")
            continue

        items = normalize_iss_response(data)
        all_items.extend(items)

        if ticker_exchange_map is not None:
            found_tickers = set()
            for item in items:
                ticker = get_iss_ticker(item)
                if ticker:
                    found_tickers.add(ticker)

            expected_counts = count_by_exchange(batch, ticker_exchange_map)
            found_counts = count_by_exchange(found_tickers, ticker_exchange_map)

            print(
                f"ISS batch {batch_idx // ISS_BATCH_SIZE + 1}/{total_batches}: "
                f"sent={len(batch)} received={len(items)} matched={len(found_tickers)} "
                f"missing={len(batch) - len(found_tickers)}"
            )
            for ex in sorted(expected_counts.keys()):
                exp = expected_counts[ex]
                got = found_counts.get(ex, 0)
                miss = exp - got
                print(f"  {ex}: sent={exp} received={got} missing={miss}")

    return all_items


def save_stock_info(company, stockinfo_data, iss_data):
    """Save stock info to database"""
    if not stockinfo_data and not iss_data:
        return False
    
    # Merge data from both endpoints
    data = {**(stockinfo_data or {}), **(iss_data or {})}
    
    # Extract CP (Company Profile) and CD (History) from stockinfo_data ONLY
    # ISS data has a numeric CP field (price) that would override the text description
    cp = (stockinfo_data or {}).get('CP', '')
    cd = (stockinfo_data or {}).get('CD', '')
    established_year = None
    
    if cd:
        date_pattern = r'(Ngày \d{2}/\d{2}/\d{4})|(Tháng \d{2}/\d{4})|(Năm \d{4})'
        match = re.search(date_pattern, cd)
        if match:
            year_match = re.search(r'\d{4}', match.group(0))
            if year_match:
                try:
                    established_year = int(year_match.group(0))
                except:
                    pass
    
    # Update company profile
    company.description = cp
    company.history = cd
    if established_year:
        company.established_year = established_year
    company.save(update_fields=['description', 'history', 'established_year'])
    
    # Save stock info with all new fields
    CompanyStockInfo.objects.update_or_create(
        company=company,
        defaults={
            # Financial Ratios
            'pe_ratio': float(data['PER']) if data.get('PER') else None,
            'pb_ratio': float(data['PBR']) if data.get('PBR') else None,
            'roe': data.get('ROE'),
            'roa': data.get('ROA'),
            'eps': data.get('EPS'),
            'bvps': data.get('BVPS'),
            
            # Market Data
            'market_cap': data.get('MC'),
            'beta': data.get('BT'),
            
            # Price Changes
            'change_1m': float(data['CMCM']) if data.get('CMCM') else None,
            'change_1y': float(data['CMCY']) if data.get('CMCY') else None,
            'change_ytd': float(data['CMCYE']) if data.get('CMCYE') else None,
            
            # Volume (from ISS)
            'volume': data.get('CV'),
            'total_volume': data.get('TT'),
            
            # 52-week High/Low
            'high_52w': data.get('MAP52'),
            'high_52w_date': data.get('MAD52'),
            'low_52w': data.get('MIP52'),
            'low_52w_date': data.get('MID52'),
            
            # Foreign (from ISS)
            'foreign_room': data.get('FR'),
            'foreign_buy': data.get('FB'),
            'foreign_sell': data.get('FS'),
            'foreign_ownership_pct': data.get('FTO'),
            
            # Dividend
            'cash_dividend': data.get('DIV'),
            'dividend_yield': float(data['YD']) * 100 if data.get('YD') else None,
        }
    )
    return True


async def crawl_ticker(session, semaphore, company, stats, iss_map):
    """Fetch stockinfo per ticker and save with ISS snapshot"""
    async with semaphore:
        stockinfo_data = await fetch_stockinfo(session, company.ticker)
        iss_data = iss_map.get(company.ticker)

        if stockinfo_data or iss_data:
            save_data = sync_to_async(save_stock_info, thread_sensitive=True)
            success = await save_data(company, stockinfo_data, iss_data)
            if success:
                stats['success'] += 1
                pe = float(stockinfo_data['PER']) if stockinfo_data and stockinfo_data.get('PER') else None
                tt = iss_data.get('TT') if iss_data else None
                print(f"[{company.ticker}] OK PE={pe}, TT={tt}")
            else:
                stats['failed'] += 1
        else:
            stats['failed'] += 1
            print(f"[{company.ticker}] FAIL")


async def main():
    # Get all companies
    get_companies = sync_to_async(lambda: list(Company.objects.filter(is_active=True).order_by('ticker')), thread_sensitive=True)
    companies = await get_companies()
    
    print(f"Async crawling stock info for {len(companies)} companies...")
    print(f"Endpoints: stockinfo/info (GET) + stock/iss (POST snapshot)")
    print(f"Concurrent requests: {MAX_CONCURRENT}")
    print("-" * 50)
    
    start_time = time.time()
    stats = {'success': 0, 'failed': 0}
    
    semaphore = asyncio.Semaphore(MAX_CONCURRENT)
    
    # Use certifi certificates for proper SSL verification on all platforms
    ssl_context = ssl.create_default_context(cafile=certifi.where())
    connector = aiohttp.TCPConnector(ssl=ssl_context)
    async with aiohttp.ClientSession(connector=connector) as session:
        # Take ISS snapshot for all tickers (batched)
        tickers = [c.ticker for c in companies if c.ticker]
        ticker_exchange_map = {c.ticker: c.exchange for c in companies if c.ticker}
        snapshot = await fetch_iss_snapshot(session, tickers, ticker_exchange_map=ticker_exchange_map)
        iss_map = {}
        for item in snapshot or []:
            ticker = get_iss_ticker(item)
            if ticker:
                iss_map[ticker] = item
        print(f"ISS snapshot: {len(iss_map)} tickers")

        tasks = [crawl_ticker(session, semaphore, company, stats, iss_map) for company in companies]
        await asyncio.gather(*tasks)
    
    elapsed = time.time() - start_time
    print("-" * 50)
    print(f"OK Completed in {elapsed:.1f}s")
    print(f"  Success: {stats['success']}")
    print(f"  Failed: {stats['failed']}")
    print(f"  Speed: {len(companies)/elapsed*60:.0f} companies/minute")


if __name__ == '__main__':
    asyncio.run(main())
