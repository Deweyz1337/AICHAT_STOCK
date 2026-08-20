from django.test import TestCase
from rest_framework.test import APITestCase
from rest_framework import status
from .models import ExchangeRate
from decimal import Decimal
from unittest.mock import patch


class ExchangeRateModelTest(TestCase):
    """Test ExchangeRate model"""

    def test_create_exchange_rate(self):
        rate = ExchangeRate.objects.create(
            currency='USD',
            rate=Decimal('0.0000393701')
        )
        self.assertEqual(rate.currency, 'USD')
        self.assertEqual(rate.rate, Decimal('0.0000393701'))

    def test_str_representation(self):
        rate = ExchangeRate.objects.create(
            currency='RMB',
            rate=Decimal('0.0002857143')
        )
        self.assertIn('RMB', str(rate))

    def test_primary_key_is_currency(self):
        ExchangeRate.objects.create(currency='TWD', rate=Decimal('0.001234'))
        rate = ExchangeRate.objects.get(pk='TWD')
        self.assertEqual(rate.currency, 'TWD')


class HealthCheckAPITest(APITestCase):
    """Test health check endpoint"""

    def test_health_check_returns_200(self):
        response = self.client.get('/health/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_health_check_response_structure(self):
        response = self.client.get('/health/')
        data = response.json()
        self.assertIn('status', data)
        self.assertIn('database', data)
        self.assertIn('version', data)
        self.assertEqual(data['status'], 'healthy')
        self.assertEqual(data['database'], 'connected')

    def test_health_check_returns_503_when_db_unavailable(self):
        with patch('core.views.connection.ensure_connection', side_effect=Exception('db down')):
            response = self.client.get('/health/')
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        data = response.json()
        self.assertEqual(data['status'], 'unhealthy')
        self.assertEqual(data['database'], 'disconnected')


class ExchangeRateAPITest(APITestCase):
    """Test exchange rate endpoint"""

    def setUp(self):
        from django.db import connection

        with connection.cursor() as cursor:
            cursor.execute("CREATE SCHEMA IF NOT EXISTS tradingweb_ref")
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS tradingweb_ref.exchange_rates (
                    base_currency text NOT NULL DEFAULT 'VND',
                    currency text NOT NULL,
                    provider_currency text NOT NULL,
                    rate numeric(24, 12) NOT NULL,
                    provider text NOT NULL DEFAULT 'exchangerate-api',
                    observed_at timestamptz,
                    is_active boolean NOT NULL DEFAULT true,
                    created_at timestamptz NOT NULL DEFAULT now(),
                    updated_at timestamptz NOT NULL DEFAULT now(),
                    updated_by text NOT NULL DEFAULT current_user,
                    PRIMARY KEY (base_currency, currency)
                )
            """)
            cursor.execute("TRUNCATE tradingweb_ref.exchange_rates")
            cursor.execute("""
                INSERT INTO tradingweb_ref.exchange_rates
                    (base_currency, currency, provider_currency, rate, provider, is_active)
                VALUES
                    ('VND', 'USD', 'USD', 0.000039370100, 'test', true),
                    ('VND', 'RMB', 'CNY', 0.000285714300, 'test', true),
                    ('VND', 'TWD', 'TWD', 0.001234000000, 'test', false)
            """)

    def test_list_exchange_rates(self):
        response = self.client.get('/api/v1/core/exchange-rates/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_list_returns_all_rates(self):
        response = self.client.get('/api/v1/core/exchange-rates/')
        # No pagination, so response is a list directly
        data = response.json()
        # Could be list or paginated dict
        if isinstance(data, list):
            self.assertEqual(len(data), 2)
        else:
            self.assertEqual(len(data['results']), 2)
        currencies = {item['currency'] for item in (data if isinstance(data, list) else data['results'])}
        self.assertEqual(currencies, {'USD', 'RMB'})

    def test_upsert_exchange_rate(self):
        """Updating existing currency should overwrite, not create duplicate"""
        from django.db import connection

        with connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO tradingweb_ref.exchange_rates
                    (base_currency, currency, provider_currency, rate, provider, is_active)
                VALUES ('VND', 'USD', 'USD', 0.000040000000, 'test', true)
                ON CONFLICT (base_currency, currency) DO UPDATE
                SET rate = EXCLUDED.rate
            """)
            cursor.execute("""
                SELECT count(*), max(rate)
                FROM tradingweb_ref.exchange_rates
                WHERE base_currency = 'VND' AND currency = 'USD'
            """)
            count, rate = cursor.fetchone()
        self.assertEqual(count, 1)
        self.assertEqual(rate, Decimal('0.000040000000'))

    def test_empty_database_returns_empty_list(self):
        from django.db import connection

        with connection.cursor() as cursor:
            cursor.execute("TRUNCATE tradingweb_ref.exchange_rates")
        response = self.client.get('/api/v1/core/exchange-rates/')
        data = response.json()
        result = data if isinstance(data, list) else data['results']
        self.assertEqual(len(result), 0)
