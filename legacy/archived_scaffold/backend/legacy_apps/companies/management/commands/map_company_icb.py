"""
Management command to map companies to ICB levels from CSV
"""
import csv
import os
from django.core.management.base import BaseCommand
from django.db import transaction
from companies.models import ICBLevel1, ICBLevel2, ICBLevel3, ICBLevel4, ICBLevel5, Company


class Command(BaseCommand):
    help = "Map companies to ICB levels from CSV file"
    
    def handle(self, *args, **options):
        base_path = os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'data', 'icb')
        csv_path = os.path.join(base_path, 'company_icb_mapping.csv')
        
        if not os.path.exists(csv_path):
            self.stdout.write(self.style.ERROR(f"File not found: {csv_path}"))
            return
        
        stats = {
            'total': 0,
            'mapped': 0,
            'not_found': 0,
            'icb_missing': 0
        }
        
        with transaction.atomic():
            with open(csv_path, 'r', encoding='utf-8-sig') as f:
                reader = csv.DictReader(f)
                
                for row in reader:
                    stats['total'] += 1
                    ticker = row.get('ticker', '').strip().upper()
                    
                    if not ticker:
                        continue
                    
                    # Get ICB names from CSV (using actual column names)
                    l1_name = row.get('icb_l1', '').strip()
                    l2_name = row.get('icb_l2', '').strip()
                    l3_name = row.get('icb_l3', '').strip()
                    l4_name = row.get('icb_l4', '').strip()
                    l5_name = row.get('icb_l5', '').strip()
                    
                    # Find company
                    try:
                        company = Company.objects.get(ticker=ticker)
                    except Company.DoesNotExist:
                        stats['not_found'] += 1
                        self.stdout.write(self.style.WARNING(f"  Company not found: {ticker}"))
                        continue
                    
                    # Find ICB levels
                    l1 = l2 = l3 = l4 = l5 = None
                    icb_missing = False
                    
                    if l1_name:
                        try:
                            l1 = ICBLevel1.objects.get(name=l1_name)
                        except ICBLevel1.DoesNotExist:
                            icb_missing = True
                            self.stdout.write(self.style.WARNING(f"  L1 not found for {ticker}: {l1_name}"))
                    
                    if l2_name and l1:
                        try:
                            l2 = ICBLevel2.objects.get(name=l2_name, icb_level1=l1)
                        except ICBLevel2.DoesNotExist:
                            icb_missing = True
                            self.stdout.write(self.style.WARNING(f"  L2 not found for {ticker}: {l2_name}"))
                    
                    if l3_name and l2:
                        try:
                            l3 = ICBLevel3.objects.get(name=l3_name, icb_level2=l2)
                        except ICBLevel3.DoesNotExist:
                            icb_missing = True
                            self.stdout.write(self.style.WARNING(f"  L3 not found for {ticker}: {l3_name}"))
                    
                    if l4_name and l3:
                        try:
                            l4 = ICBLevel4.objects.get(name=l4_name, icb_level3=l3)
                        except ICBLevel4.DoesNotExist:
                            icb_missing = True
                            self.stdout.write(self.style.WARNING(f"  L4 not found for {ticker}: {l4_name}"))
                    
                    if l5_name and l4:
                        try:
                            l5 = ICBLevel5.objects.get(name=l5_name, icb_level4=l4)
                        except ICBLevel5.DoesNotExist:
                            icb_missing = True
                            self.stdout.write(self.style.WARNING(f"  L5 not found for {ticker}: {l5_name}"))
                    
                    if icb_missing:
                        stats['icb_missing'] += 1
                    
                    # Update company
                    company.icb_level1 = l1
                    company.icb_level2 = l2
                    company.icb_level3 = l3
                    company.icb_level4 = l4
                    company.icb_level5 = l5
                    company.save(update_fields=['icb_level1', 'icb_level2', 'icb_level3', 'icb_level4', 'icb_level5', 'last_updated'])
                    
                    if l1:
                        stats['mapped'] += 1
        
        # Print summary
        self.stdout.write(self.style.SUCCESS(
            f"\nMapping complete:"
            f"\n  Total rows: {stats['total']}"
            f"\n  Companies mapped: {stats['mapped']}"
            f"\n  Companies not in DB: {stats['not_found']}"
            f"\n  Partial ICB mapping: {stats['icb_missing']}"
        ))
