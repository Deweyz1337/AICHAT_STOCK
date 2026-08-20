"""
Crawl company ownership, subsidiaries, and shareholders data from KB Securities API
Auto-creates OwnershipType if not exists, then saves records

Usage:
    python crawlers/ownership.py           # All companies
    python crawlers/ownership.py --ticker ACB  # Single company
"""
import asyncio
import aiohttp
import os
import sys
import re
import argparse
import ssl
import certifi
from datetime import datetime

import django
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from asgiref.sync import sync_to_async
from companies.models import Company, OwnershipType, CompanyOwnership, CompanySubsidiary, CompanyShareholder

MAX_CONCURRENT = 100
PROFILE_URL = 'https://kbbuddywts.kbsec.com.vn/iis-server/investment/stockinfo/profile'

HEADERS = {
    'Content-Type': 'application/json',
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'Accept': 'application/json, text/plain, */*',
}


def generate_code(nm: str) -> str:
    """Generate code from NM name"""
    code = nm.upper()
    code = re.sub(r'[^A-Z0-9À-Ỹ\s]', '', code)
    words = code.split()
    if len(words) > 1:
        code = ''.join(w[0] for w in words[:6])
    else:
        code = words[0][:10] if words else 'OTHER'
    return code


def parse_date(date_str):
    """Parse date from API format"""
    try:
        return datetime.fromisoformat(date_str.replace('Z', '+00:00')).date()
    except:
        return None


async def fetch_profile(session, ticker):
    """Fetch profile for a ticker"""
    url = f"{PROFILE_URL}/{ticker}"
    try:
        async with session.get(url, params={'l': 1}, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=15)) as response:
            if response.status == 200:
                return await response.json()
            return None
    except Exception:
        return None


@sync_to_async
def save_all_data(company, data):
    """Save ownership, subsidiaries, shareholders for a company"""
    stats = {'ownership': 0, 'subsidiaries': 0, 'shareholders': 0}
    
    # 1. Ownership
    for item in data.get('Ownership', []):
        nm = item.get('NM')
        if not nm:
            continue
        report_date = parse_date(item.get('D', ''))
        if not report_date:
            continue
        
        # Get or create ownership type
        try:
            ownership_type = OwnershipType.objects.get(name=nm)
        except OwnershipType.DoesNotExist:
            code = generate_code(nm)
            base_code = code
            counter = 1
            while OwnershipType.objects.filter(code=code).exists():
                code = f"{base_code}{counter}"
                counter += 1
            ownership_type = OwnershipType.objects.create(code=code, name=nm)
        
        CompanyOwnership.objects.update_or_create(
            company=company,
            ownership_type=ownership_type,
            report_date=report_date,
            defaults={'ratio': item.get('OR'), 'shares': item.get('SH')}
        )
        stats['ownership'] += 1
    
    # 2. Subsidiaries
    for item in data.get('Subsidiaries', []):
        nm = item.get('NM')
        if not nm:
            continue
        report_date = parse_date(item.get('D', ''))
        if not report_date:
            continue
        
        CompanySubsidiary.objects.update_or_create(
            company=company,
            name=nm,
            report_date=report_date,
            defaults={
                'charter_capital': item.get('CC'),
                'ownership_ratio': item.get('OR'),
                'currency': item.get('CR', 'VND'),
            }
        )
        stats['subsidiaries'] += 1
    
    # 3. Shareholders
    for item in data.get('Shareholders', []):
        nm = item.get('NM')
        if not nm:
            continue
        report_date = parse_date(item.get('D', ''))
        if not report_date:
            continue
        
        CompanyShareholder.objects.update_or_create(
            company=company,
            name=nm,
            report_date=report_date,
            defaults={
                'shares': item.get('V'),
                'ownership_ratio': item.get('OR'),
            }
        )
        stats['shareholders'] += 1
    
    return stats


async def process_company(session, company, semaphore, totals):
    """Process a single company"""
    async with semaphore:
        data = await fetch_profile(session, company.ticker)
        
        if not data:
            totals['failed'] += 1
            return
        
        stats = await save_all_data(company, data)
        
        if stats['ownership'] + stats['subsidiaries'] + stats['shareholders'] == 0:
            totals['skipped'] += 1
            return
        
        totals['success'] += 1
        totals['ownership'] += stats['ownership']
        totals['subsidiaries'] += stats['subsidiaries']
        totals['shareholders'] += stats['shareholders']
        print(f"[{company.ticker}] ✓ Own:{stats['ownership']} Sub:{stats['subsidiaries']} Shr:{stats['shareholders']}")


async def main(ticker=None):
    if ticker:
        get_companies = sync_to_async(
            lambda: list(Company.objects.filter(ticker=ticker.upper(), is_active=True)),
            thread_sensitive=True
        )
    else:
        get_companies = sync_to_async(
            lambda: list(Company.objects.filter(is_active=True).order_by('ticker')),
            thread_sensitive=True
        )
    
    companies = await get_companies()
    total = len(companies)
    
    print(f"Crawling ownership data for {total} companies...")
    print(f"API: {PROFILE_URL}/{{ticker}}?l=1")
    print("-" * 50)
    
    totals = {'success': 0, 'failed': 0, 'skipped': 0, 'ownership': 0, 'subsidiaries': 0, 'shareholders': 0}
    semaphore = asyncio.Semaphore(MAX_CONCURRENT)
    
    start = asyncio.get_event_loop().time()
    
    # Use certifi certificates for proper SSL verification on all platforms
    ssl_context = ssl.create_default_context(cafile=certifi.where())
    connector = aiohttp.TCPConnector(ssl=ssl_context)
    async with aiohttp.ClientSession(connector=connector) as session:
        tasks = [process_company(session, c, semaphore, totals) for c in companies]
        await asyncio.gather(*tasks)
    
    elapsed = asyncio.get_event_loop().time() - start
    
    get_types_count = sync_to_async(lambda: OwnershipType.objects.count(), thread_sensitive=True)
    types_count = await get_types_count()
    
    print("-" * 50)
    print(f"✓ Completed in {elapsed:.1f}s")
    print(f"  Companies: {totals['success']} success, {totals['failed']} failed, {totals['skipped']} skipped")
    print(f"  Ownership: {totals['ownership']} | Types: {types_count}")
    print(f"  Subsidiaries: {totals['subsidiaries']}")
    print(f"  Shareholders: {totals['shareholders']}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Crawl company ownership data')
    parser.add_argument('--ticker', type=str, help='Specific ticker to crawl')
    args = parser.parse_args()
    
    asyncio.run(main(ticker=args.ticker))
