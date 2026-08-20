from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase
from django.core.exceptions import ValidationError
from rest_framework.test import APITestCase
from rest_framework import status

from companies.models import Company
from .models import DailyCandle, CompanyStockInfo


# =============================================================================
# HELPERS
# =============================================================================

def create_company(ticker='VNM', name='Vinamilk', exchange='HOSE'):
    return Company.objects.create(ticker=ticker, name=name, exchange=exchange, is_active=True)


def create_candle(company, days_ago=0, open_=100000, high=102000, low=98000, close=101000, volume=1000000):
    return DailyCandle.objects.create(
        company=company,
        date=date.today() - timedelta(days=days_ago),
        open=Decimal(str(open_)),
        high=Decimal(str(high)),
        low=Decimal(str(low)),
        close=Decimal(str(close)),
        volume=volume,
    )


# =============================================================================
# MODEL TESTS
# =============================================================================

class DailyCandleModelTest(TestCase):
    """Test DailyCandle model"""

    def setUp(self):
        self.company = create_company()

    def test_create_candle(self):
        candle = create_candle(self.company)
        self.assertEqual(candle.company, self.company)
        self.assertEqual(candle.date, date.today())

    def test_str_representation(self):
        candle = create_candle(self.company)
        self.assertIn('VNM', str(candle))

    def test_unique_together_company_date(self):
        create_candle(self.company, days_ago=0)
        with self.assertRaises(Exception):
            create_candle(self.company, days_ago=0)

    def test_change_property(self):
        candle = create_candle(self.company, open_=100000, close=105000)
        self.assertEqual(candle.change, Decimal('5000'))

    def test_change_percent_property(self):
        candle = create_candle(self.company, open_=100000, close=110000)
        expected = (Decimal('10000') / Decimal('100000')) * 100
        self.assertEqual(candle.change_percent, expected)

    def test_change_percent_zero_open(self):
        candle = create_candle(self.company, open_=0, close=100)
        self.assertEqual(candle.change_percent, 0)

    def test_clean_valid_data(self):
        candle = create_candle(self.company, open_=100, high=110, low=95, close=105)
        # Should not raise
        candle.clean()

    def test_clean_low_greater_than_high(self):
        candle = DailyCandle(
            company=self.company,
            date=date.today(),
            open=Decimal('100'), high=Decimal('90'),
            low=Decimal('110'), close=Decimal('100'),
            volume=1000
        )
        with self.assertRaises(ValidationError):
            candle.clean()

    def test_clean_low_greater_than_open(self):
        candle = DailyCandle(
            company=self.company,
            date=date.today(),
            open=Decimal('100'), high=Decimal('150'),
            low=Decimal('120'), close=Decimal('130'),
            volume=1000
        )
        with self.assertRaises(ValidationError):
            candle.clean()

    def test_clean_high_less_than_close(self):
        candle = DailyCandle(
            company=self.company,
            date=date.today(),
            open=Decimal('100'), high=Decimal('90'),
            low=Decimal('80'), close=Decimal('95'),
            volume=1000
        )
        with self.assertRaises(ValidationError):
            candle.clean()


class CompanyStockInfoModelTest(TestCase):
    """Test CompanyStockInfo model"""

    def setUp(self):
        self.company = create_company()

    def test_create_stock_info(self):
        info = CompanyStockInfo.objects.create(
            company=self.company,
            pe_ratio=Decimal('15.50'),
            pb_ratio=Decimal('4.20'),
            market_cap=150_000_000_000_000,
        )
        self.assertEqual(info.company, self.company)

    def test_str_representation(self):
        info = CompanyStockInfo.objects.create(
            company=self.company,
            pe_ratio=Decimal('15.50'),
            pb_ratio=Decimal('4.20'),
        )
        self.assertIn('VNM', str(info))

    def test_one_to_one_constraint(self):
        CompanyStockInfo.objects.create(company=self.company, pe_ratio=Decimal('15'))
        with self.assertRaises(Exception):
            CompanyStockInfo.objects.create(company=self.company, pe_ratio=Decimal('20'))


# =============================================================================
# API TESTS
# =============================================================================

class DailyCandleAPITest(APITestCase):
    """Test GET /api/v1/candles/"""

    def setUp(self):
        self.company = create_company()
        self.c1 = create_candle(self.company, days_ago=0, close=80000)
        self.c2 = create_candle(self.company, days_ago=1, close=79000)

    def test_list_returns_200(self):
        response = self.client.get('/api/v1/candles/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_list_is_paginated(self):
        response = self.client.get('/api/v1/candles/')
        data = response.json()
        self.assertIn('results', data)
        self.assertIn('count', data)

    def test_filter_by_ticker(self):
        other = create_company('FPT', 'FPT Corp')
        create_candle(other, days_ago=5, close=120000)

        response = self.client.get('/api/v1/candles/?ticker=VNM')
        data = response.json()
        for candle in data['results']:
            self.assertEqual(candle['ticker'], 'VNM')

    def test_filter_by_date_range(self):
        from_date = (date.today() - timedelta(days=0)).isoformat()
        response = self.client.get(f'/api/v1/candles/?from_date={from_date}')
        data = response.json()
        self.assertEqual(data['count'], 1)

    def test_filter_by_exact_date(self):
        exact_date = (date.today() - timedelta(days=1)).isoformat()
        response = self.client.get(f'/api/v1/candles/?date={exact_date}')
        data = response.json()
        self.assertEqual(data['count'], 1)
        self.assertEqual(data['results'][0]['date'], exact_date)

    def test_filter_by_company_id(self):
        other = create_company('FPT', 'FPT Corp')
        create_candle(other, days_ago=0, close=125000)
        response = self.client.get(f'/api/v1/candles/?company={self.company.id}')
        data = response.json()
        self.assertEqual(data['count'], 2)
        for candle in data['results']:
            self.assertEqual(candle['ticker'], self.company.ticker)

    def test_retrieve_by_id(self):
        response = self.client.get(f'/api/v1/candles/{self.c1.id}/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertIn('change', data)
        self.assertIn('change_percent', data)

    def test_ordering_by_volume(self):
        response = self.client.get('/api/v1/candles/?ticker=VNM&ordering=-volume')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_volume_min_filter(self):
        # c1 and c2 both have volume=1000000
        response = self.client.get('/api/v1/candles/?volume_min=999999')
        data = response.json()
        self.assertEqual(data['count'], 2)

    def test_volume_max_filter(self):
        response = self.client.get('/api/v1/candles/?volume_max=1')
        data = response.json()
        self.assertEqual(data['count'], 0)

    def test_page_size_query_param(self):
        response = self.client.get('/api/v1/candles/?page_size=1')
        data = response.json()
        self.assertEqual(data['count'], 2)
        self.assertEqual(len(data['results']), 1)

    def test_empty_database(self):
        DailyCandle.objects.all().delete()
        response = self.client.get('/api/v1/candles/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 0)


class DailyCandleNegativeVolumeTest(TestCase):
    """Test volume validation"""

    def test_negative_volume_fails_validation(self):
        company = create_company()
        candle = DailyCandle(
            company=company,
            date=date.today(),
            open=Decimal('100'), high=Decimal('110'),
            low=Decimal('90'), close=Decimal('105'),
            volume=-100,
        )
        with self.assertRaises(Exception):
            candle.full_clean()
