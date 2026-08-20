from django.core.management.base import BaseCommand
import requests
import json

class Command(BaseCommand):
    help = 'Check API response for VCB'

    def handle(self, *args, **options):
        ticker = 'ACB'
        url = f'https://kbbuddywts.kbsec.com.vn/iis-server/investment/stockinfo/info/{ticker}'
        headers = {
            'Content-Type': 'application/json',
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'application/json, text/plain, */*',
            'Referer': 'https://kbbuddywts.kbsec.com.vn/'
        }
        
        self.stdout.write(f"Fetching {url}...")
        try:
            response = requests.get(url, params={'ll': 1}, headers=headers, timeout=10)
            if response.status_code == 200:
                data = response.json()
                self.stdout.write(f"\n--- DATA FOR {ticker} ---")
                self.stdout.write(json.dumps(data, indent=2, ensure_ascii=False))
            else:
                self.stdout.write(f"Error: {response.status_code}")
        except Exception as e:
            self.stdout.write(f"Exception: {e}")
