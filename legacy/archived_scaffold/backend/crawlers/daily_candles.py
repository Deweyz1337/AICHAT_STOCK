"""
Async Daily Candles Crawler - 10 concurrent workers
Usage: python async_crawl_daily_candles.py [--days 30] [--full-history]
"""
import asyncio
import aiohttp
import os
import sys
import django
import time
import argparse
import ssl
import certifi
from datetime import datetime, timedelta

# Setup Django
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from asgiref.sync import sync_to_async
from companies.models import Company
from market.models import DailyCandle


MAX_CONCURRENT = 30
BASE_URL = 'https://kbbuddywts.kbsec.com.vn/iis-server/investment/stocks'


async def fetch_candles(session, ticker, sdate, edate):
    """Fetch candles for a ticker"""
    url = f"{BASE_URL}/{ticker}/data_day"
    params = {'sdate': sdate, 'edate': edate}
    
    try:
        async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=30)) as response:
            if response.status == 200:
                return await response.json()
            return None
    except Exception as e:
        return None


def save_candles(company, data):
    """Save candles to database"""
    if not data:
        return 0
    
    candles_data = data.get('data_day', [])
    if not candles_data:
        return 0
    
    count = 0
    for item in candles_data:
        try:
            date_str = item.get('t', '')
            if ' ' in date_str:
                date_str = date_str.split(' ')[0]
            
            date_obj = datetime.strptime(date_str, '%Y-%m-%d').date()
            
            DailyCandle.objects.update_or_create(
                company=company,
                date=date_obj,
                defaults={
                    'open': item.get('o', 0),
                    'high': item.get('h', 0),
                    'low': item.get('l', 0),
                    'close': item.get('c', 0),
                    'volume': item.get('v', 0),
                    'value': item.get('va'),
                }
            )
            count += 1
        except:
            continue
    
    return count


async def crawl_ticker(session, semaphore, company, sdate, edate, stats, failed_tickers):
    """Crawl candles for a single ticker"""
    async with semaphore:
        data = await fetch_candles(session, company.ticker, sdate, edate)
        
        if data and data.get('data_day'):
            save_data = sync_to_async(save_candles, thread_sensitive=True)
            count = await save_data(company, data)
            stats['candles'] += count
            stats['success'] += 1
            print(f"[{company.ticker}] ✓ {count} candles")
        else:
            stats['failed'] += 1
            failed_tickers.append(company.ticker)
            print(f"[{company.ticker}] ✗ No data")


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--days', type=int, default=365)
    parser.add_argument('--full-history', action='store_true')
    args = parser.parse_args()
    
    # Calculate date range
    today = datetime.now()
    edate = today.strftime('%d-%m-%Y')
    
    if args.full_history:
        sdate = '01-01-2000'
        mode = 'FULL HISTORY'
    else:
        start_date = today - timedelta(days=args.days)
        sdate = start_date.strftime('%d-%m-%Y')
        mode = f'Last {args.days} days'
    
    # Get all companies
    get_companies = sync_to_async(lambda: list(Company.objects.filter(is_active=True).order_by('ticker')), thread_sensitive=True)
    companies = await get_companies()
    
    print(f"Async crawling daily candles ({mode}) for {len(companies)} companies...")
    print(f"Date range: {sdate} to {edate}")
    print(f"Concurrent requests: {MAX_CONCURRENT}")
    print("-" * 50)
    
    start_time = time.time()
    stats = {'success': 0, 'failed': 0, 'candles': 0}
    failed_tickers = []
    
    semaphore = asyncio.Semaphore(MAX_CONCURRENT)
    
    # Use certifi certificates for proper SSL verification on all platforms
    ssl_context = ssl.create_default_context(cafile=certifi.where())
    connector = aiohttp.TCPConnector(ssl=ssl_context)
    async with aiohttp.ClientSession(connector=connector) as session:
        tasks = [crawl_ticker(session, semaphore, company, sdate, edate, stats, failed_tickers) for company in companies]
        await asyncio.gather(*tasks)
    
    elapsed = time.time() - start_time
    print("-" * 50)
    print(f"✓ Completed in {elapsed:.1f}s ({elapsed/60:.1f} minutes)")
    print(f"  Companies: {stats['success']} success, {stats['failed']} failed")
    if stats['failed'] > 0:
        print(f"  Failed tickers: {', '.join(failed_tickers)}")
    print(f"  Candles: {stats['candles']:,}")
    print(f"  Speed: {len(companies)/elapsed*60:.0f} companies/minute")


if __name__ == '__main__':
    asyncio.run(main())
