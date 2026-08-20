from django.core.management.base import BaseCommand
import requests
import json

class Command(BaseCommand):
    help = 'Debug stock_info CP field'

    def handle(self, *args, **options):
        ticker = 'ACB'
        
        # Fetch stockinfo/info
        stockinfo_url = f'https://kbbuddywts.kbsec.com.vn/iis-server/investment/stockinfo/info/{ticker}'
        iss_url = 'https://kbbuddywts.kbsec.com.vn/iis-server/investment/stock/iss'
        
        headers = {
            'Content-Type': 'application/json',
            'User-Agent': 'Mozilla/5.0',
            'Accept': 'application/json',
        }
        
        # Get stockinfo
        self.stdout.write(f"\n=== STOCKINFO ===")
        try:
            resp1 = requests.get(stockinfo_url, params={'ll': 1}, headers=headers, timeout=10)
            stockinfo_data = resp1.json() if resp1.status_code == 200 else {}
            self.stdout.write(f"CP in stockinfo: {repr(stockinfo_data.get('CP'))[:200]}")
        except Exception as e:
            self.stdout.write(f"Error: {e}")
            stockinfo_data = {}
        
        # Get ISS
        self.stdout.write(f"\n=== ISS ===")
        try:
            resp2 = requests.post(iss_url, json={'code': ticker}, headers=headers, timeout=10)
            data2 = resp2.json() if resp2.status_code == 200 else []
            iss_data = data2[0] if data2 else {}
            self.stdout.write(f"CP in iss_data: {repr(iss_data.get('CP'))[:200] if iss_data.get('CP') else 'NOT PRESENT'}")
            self.stdout.write(f"ISS keys: {list(iss_data.keys())[:20]}")
        except Exception as e:
            self.stdout.write(f"Error: {e}")
            iss_data = {}
        
        # Merged
        self.stdout.write(f"\n=== MERGED (iss overrides stockinfo) ===")
        merged = {**(stockinfo_data or {}), **(iss_data or {})}
        self.stdout.write(f"CP in merged: {repr(merged.get('CP'))[:200]}")
