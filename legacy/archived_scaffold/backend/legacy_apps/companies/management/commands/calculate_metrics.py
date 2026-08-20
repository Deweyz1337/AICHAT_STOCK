"""
Calculate and update stock metrics for all companies
Run daily after crawling candles: python manage.py calculate_metrics
"""
from django.core.management.base import BaseCommand
from django.db.models import Avg
from django.utils import timezone
from datetime import timedelta
from companies.models import Company
from market.models import DailyCandle, CompanyStockInfo


class Command(BaseCommand):
    help = 'Calculate and update precomputed stock metrics'

    def add_arguments(self, parser):
        parser.add_argument(
            '--ticker',
            type=str,
            help='Calculate for specific ticker only'
        )

    def handle(self, *args, **options):
        ticker = options.get('ticker')
        
        if ticker:
            companies = Company.objects.filter(ticker=ticker, is_active=True)
        else:
            companies = Company.objects.filter(is_active=True)
        
        total = companies.count()
        self.stdout.write(f"Calculating metrics for {total} companies...")
        
        updated = 0
        errors = 0
        
        for idx, company in enumerate(companies, 1):
            try:
                stock_info, created = CompanyStockInfo.objects.get_or_create(company=company)
                
                # Calculate price changes
                self._calculate_price_changes(company, stock_info)
                
                # Calculate volume metrics
                self._calculate_volume_metrics(company, stock_info)
                
                # PE, PB, ROE, ROA, market_cap already in stock_info from crawler
                
                stock_info.save()
                updated += 1
                
                if idx % 100 == 0:
                    self.stdout.write(f"Progress: {idx}/{total}")
                    
            except Exception as e:
                errors += 1
                self.stdout.write(
                    self.style.ERROR(f"Error for {company.ticker}: {str(e)}")
                )
        
        self.stdout.write(
            self.style.SUCCESS(
                f"\nCompleted! Updated: {updated}, Errors: {errors}"
            )
        )
    
    def _calculate_price_changes(self, company, metrics):
        """Calculate all price change percentages"""
        periods = {
            'change_1d': 1,
            'change_1w': 7,
            'change_1m': 30,
            'change_6m': 180,
            'change_1y': 365,
            'change_3y': 1095,
        }
        
        # Get latest candle
        latest = DailyCandle.objects.filter(
            company=company
        ).order_by('-date').first()
        
        if not latest:
            return
        
        for field, days in periods.items():
            old_date = latest.date - timedelta(days=days)
            
            # Get closest candle to target date
            old = DailyCandle.objects.filter(
                company=company,
                date__lte=old_date
            ).order_by('-date').first()
            
            if old and old.close and old.close > 0:
                change = ((latest.close - old.close) / old.close) * 100
                setattr(metrics, field, round(change, 2))
            else:
                setattr(metrics, field, None)
    
    def _calculate_volume_metrics(self, company, stock_info):
        """Calculate volume metrics and get latest volume"""
        end_date = timezone.now().date()
        start_date = end_date - timedelta(days=30)
        
        # Get latest candle for volume
        latest = DailyCandle.objects.filter(
            company=company
        ).order_by('-date').first()
        
        if latest:
            stock_info.volume = latest.volume
        
        # Calculate average volume over 30 days
        result = DailyCandle.objects.filter(
            company=company,
            date__gte=start_date,
            date__lte=end_date
        ).aggregate(avg_vol=Avg('volume'))
        
        stock_info.avg_volume_30d = round(result['avg_vol']) if result['avg_vol'] else None
