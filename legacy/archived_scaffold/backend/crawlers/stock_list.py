"""
Stock List Crawler - Fetch all companies from KB Securities
Usage: python stock_list.py
"""
import os
import sys
import django
import requests

# Setup Django
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from companies.models import Company


def crawl_stock_list():
    """Fetch all stocks from KB Securities API"""
    url = 'https://kbbuddywts.kbsec.com.vn/iis-server/investment/stock/search/data'
    
    print("Fetching stock list from KB Securities...")
    
    response = requests.get(url, timeout=30)
    
    if response.status_code != 200:
        print(f"Error: HTTP {response.status_code}")
        return
    
    data = response.json()
    
    # Filter stocks with index=1 (main listing)
    stocks = [s for s in data if s.get('index') == 1]
    
    print(f"Found {len(stocks)} stocks with index=1")
    
    created = 0
    updated = 0
    
    for stock in stocks:
        ticker = stock.get('symbol', '').strip().upper()
        if not ticker:
            continue
        
        company, was_created = Company.objects.update_or_create(
            ticker=ticker,
            defaults={
                'name': stock.get('name', ticker),
                'name_en': stock.get('nameEn', ''),
                'exchange': stock.get('exchange', ''),
                'is_active': True,
            }
        )
        
        if was_created:
            created += 1
        else:
            updated += 1
    
    print(f"\n✓ Created: {created}")
    print(f"  Updated: {updated}")
    print(f"  Total: {created + updated}")


if __name__ == '__main__':
    crawl_stock_list()
