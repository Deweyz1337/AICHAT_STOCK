import csv
import os
from django.core.management.base import BaseCommand
from django.db import transaction
from companies.models import Company


class Command(BaseCommand):
    help = 'Import Chinese company names from companies_i18n.csv'

    def handle(self, *args, **options):
        # Path to CSV file: commands -> management -> companies -> backend -> VNEngine/data/companies
        csv_path = os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'data', 'companies', 'companies_i18n.csv')
        csv_path = os.path.abspath(csv_path)
        
        if not os.path.exists(csv_path):
            self.stdout.write(self.style.ERROR(f'CSV file not found: {csv_path}'))
            return

        try:
            with transaction.atomic():
                self.stdout.write('Importing Chinese company names...')
                
                with open(csv_path, 'r', encoding='utf-8') as f:
                    reader = csv.reader(f)
                    next(reader)  # Skip header row: Mã,Tên công ty tiếng việt,Tên công ty tiếng Trung,Tên công ty tiếng Đài
                    
                    companies_updated = 0
                    companies_skipped = 0
                    companies_not_found = 0
                    
                    for row in reader:
                        # Skip empty rows
                        if not row or len(row) < 4:
                            companies_skipped += 1
                            continue
                            
                        ticker = row[0].strip().upper()
                        # name_vi = row[1].strip()  # Already have this
                        name_cn = row[2].strip()
                        name_tw = row[3].strip()
                        
                        # Skip if ticker is empty
                        if not ticker:
                            companies_skipped += 1
                            continue
                        
                        # Find company
                        try:
                            company = Company.objects.get(ticker=ticker)
                        except Company.DoesNotExist:
                            self.stdout.write(
                                self.style.WARNING(f'Company not found: {ticker}')
                            )
                            companies_not_found += 1
                            continue
                        
                        # Update Chinese names
                        updated = False
                        if name_cn and company.name_cn != name_cn:
                            company.name_cn = name_cn
                            updated = True
                        if name_tw and company.name_tw != name_tw:
                            company.name_tw = name_tw
                            updated = True
                        
                        if updated:
                            company.save()
                            companies_updated += 1
                        
                        if companies_updated % 200 == 0 and companies_updated > 0:
                            self.stdout.write(f'Updated {companies_updated} companies...')

                self.stdout.write(self.style.SUCCESS(f'\n✓ Successfully updated {companies_updated} companies with Chinese names'))
                if companies_skipped > 0:
                    self.stdout.write(self.style.WARNING(f'⚠ Skipped {companies_skipped} rows'))
                if companies_not_found > 0:
                    self.stdout.write(self.style.WARNING(f'⚠ {companies_not_found} companies not found in database'))

        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Error: {str(e)}'))
            raise
