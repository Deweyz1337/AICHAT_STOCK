"""
Management command to import ICB hierarchy from CSV files
"""
import csv
import os
from django.core.management.base import BaseCommand
from django.db import transaction
from companies.models import ICBLevel1, ICBLevel2, ICBLevel3, ICBLevel4, ICBLevel5, Company


class Command(BaseCommand):
    help = "Import ICB hierarchy from CSV files (L1→L5)"
    
    def add_arguments(self, parser):
        parser.add_argument(
            '--clear',
            action='store_true',
            help='Clear existing ICB data before import'
        )
    
    def handle(self, *args, **options):
        base_path = os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'data', 'icb')
        
        # CSV file paths
        l1_l2_path = os.path.join(base_path, 'icb_l1_l2.csv')
        l2_l3_path = os.path.join(base_path, 'icb_l2_l3.csv')
        l3_l4_path = os.path.join(base_path, 'icb_l3_l4.csv')
        l4_l5_path = os.path.join(base_path, 'icb_l4_l5.csv')
        
        if options['clear']:
            self.stdout.write("Clearing existing ICB data...")
            self._clear_icb_data()
        
        with transaction.atomic():
            self.stdout.write("Importing ICB L1 → L2...")
            self._import_l1_l2(l1_l2_path)
            
            self.stdout.write("Importing ICB L2 → L3...")
            self._import_l2_l3(l2_l3_path)
            
            self.stdout.write("Importing ICB L3 → L4...")
            self._import_l3_l4(l3_l4_path)
            
            self.stdout.write("Importing ICB L4 → L5...")
            self._import_l4_l5(l4_l5_path)
        
        # Print summary
        self.stdout.write(self.style.SUCCESS(
            f"\nImport complete:"
            f"\n  L1: {ICBLevel1.objects.count()}"
            f"\n  L2: {ICBLevel2.objects.count()}"
            f"\n  L3: {ICBLevel3.objects.count()}"
            f"\n  L4: {ICBLevel4.objects.count()}"
            f"\n  L5: {ICBLevel5.objects.count()}"
        ))
    
    def _clear_icb_data(self):
        """Clear existing ICB data (cascade), nullify Company references"""
        Company.objects.update(
            icb_level1=None,
            icb_level2=None,
            icb_level3=None,
            icb_level4=None,
            icb_level5=None
        )
        ICBLevel5.objects.all().delete()
        ICBLevel4.objects.all().delete()
        ICBLevel3.objects.all().delete()
        ICBLevel2.objects.all().delete()
        ICBLevel1.objects.all().delete()
        self.stdout.write("  Cleared all ICB data, Company references nullified.")
    
    def _import_l1_l2(self, path):
        """Import L1 and L2 from CSV: ICB L1 Name (VN),ICB L2 Name (VN)"""
        with open(path, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)
            next(reader)  # Skip header
            
            for row in reader:
                if len(row) < 2:
                    continue
                l1_name = row[0].strip()
                l2_name = row[1].strip()
                
                if not l1_name or not l2_name:
                    continue
                
                # Get or create L1
                l1, created = ICBLevel1.objects.get_or_create(name=l1_name)
                if created:
                    self.stdout.write(f"  Created L1: {l1_name}")
                
                # Get or create L2
                l2, created = ICBLevel2.objects.get_or_create(
                    icb_level1=l1,
                    name=l2_name
                )
                if created:
                    self.stdout.write(f"    Created L2: {l2_name}")
    
    def _import_l2_l3(self, path):
        """Import L3 from CSV: ICB L2 Name (VN),ICB L3 Name (VN)"""
        with open(path, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)
            next(reader)  # Skip header
            
            for row in reader:
                if len(row) < 2:
                    continue
                l2_name = row[0].strip()
                l3_name = row[1].strip()
                
                if not l2_name or not l3_name:
                    continue
                
                # Find L2
                try:
                    l2 = ICBLevel2.objects.get(name=l2_name)
                except ICBLevel2.DoesNotExist:
                    self.stdout.write(self.style.WARNING(f"  L2 not found: {l2_name}"))
                    continue
                
                # Get or create L3
                l3, created = ICBLevel3.objects.get_or_create(
                    icb_level2=l2,
                    name=l3_name
                )
                if created:
                    self.stdout.write(f"    Created L3: {l3_name}")
    
    def _import_l3_l4(self, path):
        """Import L4 from CSV: ICB L3 Name (VN),ICB L4 Name (VN)"""
        with open(path, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)
            next(reader)  # Skip header
            
            for row in reader:
                if len(row) < 2:
                    continue
                l3_name = row[0].strip()
                l4_name = row[1].strip()
                
                if not l3_name or not l4_name:
                    continue
                
                # Find L3
                try:
                    l3 = ICBLevel3.objects.get(name=l3_name)
                except ICBLevel3.DoesNotExist:
                    self.stdout.write(self.style.WARNING(f"  L3 not found: {l3_name}"))
                    continue
                
                # Get or create L4
                l4, created = ICBLevel4.objects.get_or_create(
                    icb_level3=l3,
                    name=l4_name
                )
                if created:
                    self.stdout.write(f"    Created L4: {l4_name}")
    
    def _import_l4_l5(self, path):
        """Import L5 from CSV: ICB L4 Name (VN),ICB L5 Name (VN)"""
        with open(path, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)
            next(reader)  # Skip header
            
            for row in reader:
                if len(row) < 2:
                    continue
                l4_name = row[0].strip()
                l5_name = row[1].strip()
                
                if not l4_name or not l5_name:
                    continue
                
                # Find L4
                try:
                    l4 = ICBLevel4.objects.get(name=l4_name)
                except ICBLevel4.DoesNotExist:
                    self.stdout.write(self.style.WARNING(f"  L4 not found: {l4_name}"))
                    continue
                
                # Get or create L5
                l5, created = ICBLevel5.objects.get_or_create(
                    icb_level4=l4,
                    name=l5_name
                )
                if created:
                    self.stdout.write(f"    Created L5: {l5_name}")
