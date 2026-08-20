import os

import requests
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction


TARGET_CURRENCIES = {
    "RMB": "CNY",
    "TWD": "TWD",
    "USD": "USD",
}


class Command(BaseCommand):
    help = "Fetch latest exchange rates from VND and upsert into tradingweb_ref.exchange_rates."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Fetch and print rates without writing to the database.",
        )

    def handle(self, *args, **options):
        api_key = os.getenv("EXCHANGERATE_API_KEY")
        if not api_key:
            raise CommandError("Missing EXCHANGERATE_API_KEY in environment.")

        self.stdout.write("Fetching exchange rates from ExchangeRate-API...")
        api_url = f"https://v6.exchangerate-api.com/v6/{api_key}/latest/VND"

        try:
            response = requests.get(api_url, timeout=10)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise CommandError(f"Failed to fetch rates: {exc}") from exc

        data = response.json()
        if data.get("result") != "success":
            raise CommandError(f"API error: {data.get('error-type', 'Unknown')}")

        rates = data.get("conversion_rates", {})
        observed_at = data.get("time_last_update_utc") or None
        records = [
            (currency, api_currency, rates[api_currency])
            for currency, api_currency in TARGET_CURRENCIES.items()
            if api_currency in rates
        ]

        if options["dry_run"]:
            for currency, api_currency, rate in records:
                self.stdout.write(f"  VND -> {currency} ({api_currency}): {rate}")
            self.stdout.write(self.style.SUCCESS(f"Fetched {len(records)} exchange rates."))
            return

        updated_count = 0
        with transaction.atomic():
            with connection.cursor() as cursor:
                for currency, api_currency, rate in records:
                    cursor.execute(
                        """
                        INSERT INTO tradingweb_ref.exchange_rates
                            (base_currency, currency, provider_currency, rate, provider, observed_at, is_active, updated_at, updated_by)
                        VALUES
                            ('VND', %s, %s, %s, 'exchangerate-api', %s::timestamptz, true, now(), current_user)
                        ON CONFLICT (base_currency, currency) DO UPDATE SET
                            provider_currency = EXCLUDED.provider_currency,
                            rate = EXCLUDED.rate,
                            provider = EXCLUDED.provider,
                            observed_at = EXCLUDED.observed_at,
                            is_active = true,
                            updated_at = now(),
                            updated_by = current_user
                        """,
                        [currency, api_currency, rate, observed_at],
                    )
                    self.stdout.write(f"  VND -> {currency}: {rate}")
                    updated_count += 1

        self.stdout.write(self.style.SUCCESS(f"Successfully updated {updated_count} exchange rates."))
