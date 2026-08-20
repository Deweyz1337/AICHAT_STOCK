"""
Crawl daily candles (OHLCV) from KB Securities API
Usage:
    python manage.py crawl_daily_candles --full-history
    python manage.py crawl_daily_candles --ticker ACB
    python manage.py crawl_daily_candles --limit 10
"""
from django.core.management.base import BaseCommand
from companies.models import Company
from market.models import DailyCandle
import requests
import time
from datetime import datetime, timedelta


class Command(BaseCommand):
    help = 'Crawl daily candles (OHLCV) from KB Securities'

    def add_arguments(self, parser):
        parser.add_argument('--ticker', type=str, help='Crawl specific ticker')
        parser.add_argument('--limit', type=int, help='Limit number of companies')
        parser.add_argument('--delay', type=float, default=0.01, help='Delay between requests')
        parser.add_argument('--full-history', action='store_true', help='Crawl all available history')
        parser.add_argument('--days', type=int, default=365, help='Number of days to crawl (if not full-history)')

    def handle(self, *args, **options):
        ticker = options.get('ticker')
        limit = options.get('limit')
        delay = options.get('delay')
        full_history = options.get('full_history')
        days = options.get('days')
        
        # Get companies
        companies = Company.objects.filter(is_active=True).order_by('ticker')
        if ticker:
            companies = companies.filter(ticker=ticker.upper())
        if limit:
            companies = companies[:limit]
        
        if not companies.exists():
            self.stdout.write(self.style.ERROR('No companies found'))
            return
        
        mode = 'FULL HISTORY' if full_history else f'Last {days} days'
        self.stdout.write(f'Crawling daily candles ({mode}) for {companies.count()} companies...\n')
        
        stats = {
            'total_companies': 0,
            'success_companies': 0,
            'failed_companies': 0,
            'total_candles': 0,
            'created_candles': 0,
            'updated_candles': 0,
        }
        
        errors = []
        
        for company in companies:
            stats['total_companies'] += 1
            self.stdout.write(f'\n[{company.ticker}] ', ending='')
            
            try:
                url = f'https://kbbuddywts.kbsec.com.vn/iis-server/investment/stocks/{company.ticker}/data_day'
                
                # Calculate date range
                today = datetime.now()
                edate = today.strftime('%d-%m-%Y')
                
                if full_history:
                    # For full history, start from year 2000
                    sdate = '01-01-2000'
                else:
                    # Default mode: Find the last date for this company
                    latest_candle = DailyCandle.objects.filter(company=company).order_by('-date').first()
                    
                    if latest_candle:
                        # Start from the day after the latest candle
                        start_date = latest_candle.date + timedelta(days=1)
                        if start_date > today.date():
                            self.stdout.write(self.style.SUCCESS('Skip (Up to date)'))
                            stats['success_companies'] += 1
                            continue # Already up-to-date
                    else:
                        # If no previous data, fall back to default limit
                        start_date = today - timedelta(days=days)
                        
                    sdate = start_date.strftime('%d-%m-%Y')
                
                params = {
                    'sdate': sdate,
                    'edate': edate
                }
                
                response = requests.get(url, params=params, timeout=15)
                
                if response.status_code != 200:
                    self.stdout.write(self.style.ERROR(f'HTTP {response.status_code}'))
                    stats['failed_companies'] += 1
                    continue
                
                data = response.json()
                candles_data = data.get('data_day', [])
                
                if not candles_data:
                    self.stdout.write(self.style.WARNING('No data'))
                    stats['failed_companies'] += 1
                    continue
                
                company_created = 0
                company_updated = 0
                
                candle_objects = []
                for item in candles_data:
                    try:
                        # Parse date - format: "2026-01-20 07:00"
                        date_str = item.get('t', '')
                        
                        if ' ' in date_str:
                            # Format: "YYYY-MM-DD HH:MM" - take date part only
                            date_str = date_str.split(' ')[0]
                        
                        date_obj = datetime.strptime(date_str, '%Y-%m-%d').date()
                        
                        candle_objects.append(
                            DailyCandle(
                                company=company,
                                date=date_obj,
                                open=item.get('o', 0),
                                high=item.get('h', 0),
                                low=item.get('l', 0),
                                close=item.get('c', 0),
                                volume=item.get('v', 0),
                                value=item.get('va')
                            )
                        )
                            
                    except Exception as e:
                        # Skip invalid candle
                        continue
                
                if candle_objects:
                    DailyCandle.objects.bulk_create(
                        candle_objects,
                        update_conflicts=True,
                        unique_fields=['company', 'date'],
                        update_fields=['open', 'high', 'low', 'close', 'volume', 'value'],
                        batch_size=1000
                    )
                    
                    company_created = len(candle_objects)
                
                stats['success_companies'] += 1
                stats['total_candles'] += len(candles_data)
                stats['created_candles'] += company_created
                stats['updated_candles'] += company_updated
                
                self.stdout.write(
                    self.style.SUCCESS(
                        f'✓ {len(candles_data)} candles '
                        f'(Created: {company_created}, Updated: {company_updated})'
                    )
                )
                
            except requests.exceptions.Timeout:
                self.stdout.write(self.style.ERROR('✗ Timeout'))
                stats['failed_companies'] += 1
                errors.append(f'{company.ticker}: Timeout')
            except Exception as e:
                self.stdout.write(self.style.ERROR(f'✗ {str(e)}'))
                stats['failed_companies'] += 1
                errors.append(f'{company.ticker}: {str(e)}')
            
            # Delay
            if delay > 0:
                time.sleep(delay)
        
        # Summary
        self.stdout.write(self.style.SUCCESS('\n\n=== SUMMARY ==='))
        self.stdout.write(f'Companies total: {stats["total_companies"]}')
        self.stdout.write(self.style.SUCCESS(f'✓ Success: {stats["success_companies"]}'))
        self.stdout.write(self.style.ERROR(f'✗ Failed: {stats["failed_companies"]}'))
        self.stdout.write(f'\nCandles processed: {stats["total_candles"]:,}')
        self.stdout.write(self.style.SUCCESS(f'✓ Created: {stats["created_candles"]:,}'))
        self.stdout.write(f'  Updated: {stats["updated_candles"]:,}')
        
        if errors and len(errors) <= 10:
            self.stdout.write('\nErrors:')
            for error in errors:
                self.stdout.write(f'  • {error}')
