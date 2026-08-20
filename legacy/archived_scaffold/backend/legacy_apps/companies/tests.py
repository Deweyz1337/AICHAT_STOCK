from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APITestCase
from rest_framework import status

from .models import (
    ICBLevel1, ICBLevel2, ICBLevel3, ICBLevel4, ICBLevel5,
    Company, OwnershipType, CompanyOwnership, CompanySubsidiary, CompanyShareholder
)
from market.models import DailyCandle, CompanyStockInfo


# =============================================================================
# TEST HELPERS
# =============================================================================

def create_icb_hierarchy():
    """Create a minimal ICB hierarchy for testing"""
    l1 = ICBLevel1.objects.create(name='Tài chính', name_en='Financials')
    l2 = ICBLevel2.objects.create(icb_level1=l1, name='Ngân hàng', name_en='Banks')
    l3 = ICBLevel3.objects.create(icb_level2=l2, name='Ngân hàng TM', name_en='Commercial Banks')
    l4 = ICBLevel4.objects.create(icb_level3=l3, name='Ngân hàng lớn', name_en='Large Banks')
    l5 = ICBLevel5.objects.create(icb_level4=l4, name='NHTM CP', name_en='Joint-Stock Banks')
    return l1, l2, l3, l4, l5


def create_company(ticker='VNM', name='Vinamilk', exchange='HOSE', icb_level1=None, **kwargs):
    """Create a test company"""
    return Company.objects.create(
        ticker=ticker,
        name=name,
        exchange=exchange,
        icb_level1=icb_level1,
        is_active=True,
        **kwargs
    )


def create_candle(company, days_ago=0, close=100000):
    """Create a test daily candle"""
    return DailyCandle.objects.create(
        company=company,
        date=date.today() - timedelta(days=days_ago),
        open=Decimal(str(close * 0.99)),
        high=Decimal(str(close * 1.02)),
        low=Decimal(str(close * 0.98)),
        close=Decimal(str(close)),
        volume=1000000,
    )


# =============================================================================
# MODEL TESTS
# =============================================================================

class CompanyModelTest(TestCase):
    """Test Company model logic"""

    def test_ticker_uppercased_on_save(self):
        company = Company(ticker='vnm', name='Vinamilk', exchange='HOSE')
        company.save()
        self.assertEqual(company.ticker, 'VNM')

    def test_ticker_unique(self):
        Company.objects.create(ticker='VNM', name='Vinamilk', exchange='HOSE')
        with self.assertRaises(Exception):
            Company.objects.create(ticker='VNM', name='Vinamilk 2', exchange='HOSE')

    def test_str_representation(self):
        company = Company.objects.create(ticker='VNM', name='Vinamilk', exchange='HOSE')
        self.assertIn('VNM', str(company))
        self.assertIn('Vinamilk', str(company))

    def test_last_updated_set_on_save(self):
        company = Company.objects.create(ticker='VNM', name='Vinamilk', exchange='HOSE')
        self.assertIsNotNone(company.last_updated)


class ICBHierarchyModelTest(TestCase):
    """Test ICB hierarchy models"""

    def test_create_full_hierarchy(self):
        l1, l2, l3, l4, l5 = create_icb_hierarchy()
        self.assertEqual(ICBLevel1.objects.count(), 1)
        self.assertEqual(ICBLevel5.objects.count(), 1)

    def test_icb_level5_get_icb_level1(self):
        l1, l2, l3, l4, l5 = create_icb_hierarchy()
        self.assertEqual(l5.get_icb_level1(), l1)

    def test_str_contains_name(self):
        l1 = ICBLevel1.objects.create(name='Tài chính')
        self.assertIn('Tài chính', str(l1))


# =============================================================================
# API TESTS
# =============================================================================

class CompanyListAPITest(APITestCase):
    """Test GET /api/v1/companies/"""

    def setUp(self):
        self.l1 = ICBLevel1.objects.create(name='Tài chính', name_en='Financials')
        self.vnm = create_company('VNM', 'Vinamilk', 'HOSE', self.l1)
        self.fpt = create_company('FPT', 'FPT Corp', 'HOSE', self.l1)
        self.hnx_co = create_company('ABC', 'ABC Corp', 'HNX', self.l1)

    def test_list_returns_200(self):
        response = self.client.get('/api/v1/companies/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_list_is_paginated(self):
        response = self.client.get('/api/v1/companies/')
        data = response.json()
        self.assertIn('results', data)
        self.assertIn('count', data)

    def test_search_by_ticker(self):
        response = self.client.get('/api/v1/companies/?search=VNM')
        data = response.json()
        tickers = [c['ticker'] for c in data['results']]
        self.assertIn('VNM', tickers)

    def test_filter_by_exchange(self):
        response = self.client.get('/api/v1/companies/?exchange=HNX')
        data = response.json()
        for company in data['results']:
            self.assertEqual(company['exchange'], 'HNX')

    def test_filter_by_icb_level1(self):
        response = self.client.get(f'/api/v1/companies/?icb_level1={self.l1.id}')
        data = response.json()
        self.assertEqual(data['count'], 3)


class CompanyDetailAPITest(APITestCase):
    """Test GET /api/v1/companies/{ticker}/"""

    def setUp(self):
        self.company = create_company('VNM', 'Vinamilk')

    def test_retrieve_by_ticker(self):
        response = self.client.get('/api/v1/companies/VNM/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['ticker'], 'VNM')

    def test_404_for_nonexistent_ticker(self):
        response = self.client.get('/api/v1/companies/NONEXIST/')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_detail_contains_expected_fields(self):
        response = self.client.get('/api/v1/companies/VNM/')
        data = response.json()
        for field in ['ticker', 'name', 'exchange', 'is_active']:
            self.assertIn(field, data)


class CompanyDailyCandlesAPITest(APITestCase):
    """Test GET /api/v1/companies/{ticker}/daily-candles/"""

    def setUp(self):
        self.company = create_company('VNM', 'Vinamilk')
        self.c1 = create_candle(self.company, days_ago=0, close=80000)
        self.c2 = create_candle(self.company, days_ago=1, close=79000)
        self.c3 = create_candle(self.company, days_ago=10, close=75000)

    def test_returns_200(self):
        response = self.client.get('/api/v1/companies/VNM/daily-candles/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_returns_candle_data(self):
        response = self.client.get('/api/v1/companies/VNM/daily-candles/')
        data = response.json()
        self.assertGreaterEqual(len(data), 2)

    def test_date_filter(self):
        from_date = (date.today() - timedelta(days=5)).isoformat()
        to_date = date.today().isoformat()
        response = self.client.get(
            f'/api/v1/companies/VNM/daily-candles/?from_date={from_date}&to_date={to_date}'
        )
        data = response.json()
        # Should only return candles within last 5 days (c1 and c2)
        self.assertEqual(len(data), 2)

    def test_limit_parameter(self):
        response = self.client.get('/api/v1/companies/VNM/daily-candles/?limit=1')
        data = response.json()
        self.assertEqual(len(data), 1)

    def test_invalid_limit_returns_400(self):
        response = self.client.get('/api/v1/companies/VNM/daily-candles/?limit=abc')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        data = response.json()
        self.assertIn('error', data)

    def test_non_positive_limit_returns_400(self):
        response = self.client.get('/api/v1/companies/VNM/daily-candles/?limit=0')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        data = response.json()
        self.assertIn('error', data)

    def test_negative_limit_returns_400(self):
        response = self.client.get('/api/v1/companies/VNM/daily-candles/?limit=-1')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        data = response.json()
        self.assertIn('error', data)


class CompanyOwnershipAPITest(APITestCase):
    """Test GET /api/v1/companies/{ticker}/ownership-data/"""

    def setUp(self):
        self.company = create_company('VNM', 'Vinamilk')
        self.otype = OwnershipType.objects.create(code='CN_TN', name='Cá nhân trong nước')
        CompanyOwnership.objects.create(
            company=self.company,
            ownership_type=self.otype,
            ratio=Decimal('30.50'),
            shares=100000000,
            report_date=date.today()
        )
        CompanySubsidiary.objects.create(
            company=self.company,
            name='Vinamilk USA',
            ownership_ratio=Decimal('100.00'),
            report_date=date.today()
        )
        CompanyShareholder.objects.create(
            company=self.company,
            name='SCIC',
            ownership_ratio=Decimal('36.00'),
            shares=500000000,
            report_date=date.today()
        )

    def test_returns_200(self):
        response = self.client.get('/api/v1/companies/VNM/ownership-data/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_response_structure(self):
        response = self.client.get('/api/v1/companies/VNM/ownership-data/')
        data = response.json()
        self.assertIn('subsidiaries', data)
        self.assertIn('shareholders', data)
        self.assertIn('ownership', data)

    def test_ownership_data_present(self):
        response = self.client.get('/api/v1/companies/VNM/ownership-data/')
        data = response.json()
        self.assertEqual(len(data['subsidiaries']), 1)
        self.assertEqual(len(data['shareholders']), 1)
        self.assertEqual(len(data['ownership']), 1)

    def test_date_fields_use_latest_report_date(self):
        CompanySubsidiary.objects.filter(company=self.company).delete()
        CompanyShareholder.objects.filter(company=self.company).delete()
        CompanyOwnership.objects.filter(company=self.company).delete()

        older = date(2024, 1, 1)
        newer = date(2025, 1, 1)

        CompanySubsidiary.objects.create(
            company=self.company,
            name='Old High Ratio Subsidiary',
            ownership_ratio=Decimal('99.00'),
            report_date=older,
        )
        CompanySubsidiary.objects.create(
            company=self.company,
            name='New Low Ratio Subsidiary',
            ownership_ratio=Decimal('1.00'),
            report_date=newer,
        )

        CompanyShareholder.objects.create(
            company=self.company,
            name='Old High Ratio Shareholder',
            ownership_ratio=Decimal('80.00'),
            shares=10_000_000,
            report_date=older,
        )
        CompanyShareholder.objects.create(
            company=self.company,
            name='New Low Ratio Shareholder',
            ownership_ratio=Decimal('5.00'),
            shares=1_000_000,
            report_date=newer,
        )

        other_type = OwnershipType.objects.create(code='TC_NN', name='Tổ chức nước ngoài')
        CompanyOwnership.objects.create(
            company=self.company,
            ownership_type=other_type,
            ratio=Decimal('99.00'),
            shares=2_000_000,
            report_date=older,
        )
        CompanyOwnership.objects.create(
            company=self.company,
            ownership_type=self.otype,
            ratio=Decimal('1.00'),
            shares=1_000_000,
            report_date=newer,
        )

        response = self.client.get('/api/v1/companies/VNM/ownership-data/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data['subsidiaries_date'], newer.isoformat())
        self.assertEqual(data['shareholders_date'], newer.isoformat())
        self.assertEqual(data['ownership_date'], newer.isoformat())


class ICBLevel1APITest(APITestCase):
    """Test GET /api/v1/icb-level1/"""

    def setUp(self):
        ICBLevel1.objects.create(name='Tài chính', name_en='Financials')
        ICBLevel1.objects.create(name='Công nghệ', name_en='Technology')

    def test_returns_200(self):
        response = self.client.get('/api/v1/icb-level1/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_no_pagination(self):
        response = self.client.get('/api/v1/icb-level1/')
        data = response.json()
        # No pagination means response is a list, not a dict with 'results'
        self.assertIsInstance(data, list)
        self.assertEqual(len(data), 2)


class ICBHierarchyAPITest(APITestCase):
    """Test hierarchy endpoints from level 2 to level 5"""

    def setUp(self):
        self.l1_a, self.l2_a, self.l3_a, self.l4_a, self.l5_a = create_icb_hierarchy()
        self.l1_b = ICBLevel1.objects.create(name='Công nghệ', name_en='Technology')
        self.l2_b = ICBLevel2.objects.create(icb_level1=self.l1_b, name='Phần mềm', name_en='Software')
        self.l3_b = ICBLevel3.objects.create(icb_level2=self.l2_b, name='Ứng dụng', name_en='Applications')
        self.l4_b = ICBLevel4.objects.create(icb_level3=self.l3_b, name='SaaS', name_en='SaaS')
        self.l5_b = ICBLevel5.objects.create(icb_level4=self.l4_b, name='SMB SaaS', name_en='SMB SaaS')

    def test_icb_level2_filter_by_level1(self):
        response = self.client.get(f'/api/v1/icb-level2/?icb_level1={self.l1_a.id}')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]['icb_level1_id'], self.l1_a.id)

    def test_icb_level3_filter_by_level2(self):
        response = self.client.get(f'/api/v1/icb-level3/?icb_level2={self.l2_b.id}')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]['icb_level2_id'], self.l2_b.id)

    def test_icb_level4_filter_by_level3(self):
        response = self.client.get(f'/api/v1/icb-level4/?icb_level3={self.l3_a.id}')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]['icb_level3_id'], self.l3_a.id)

    def test_icb_level5_filter_by_level4(self):
        response = self.client.get(f'/api/v1/icb-level5/?icb_level4={self.l4_b.id}')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]['icb_level4_id'], self.l4_b.id)


class BackwardCompatibleRoutesAPITest(APITestCase):
    """Test backward-compatible routes for sectors and industries"""

    def setUp(self):
        self.l1, _, _, _, self.l5 = create_icb_hierarchy()

    def test_sectors_route_works(self):
        response = self.client.get('/api/v1/sectors/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertIsInstance(data, list)
        self.assertEqual(data[0]['name'], self.l1.name)

    def test_industries_route_works(self):
        response = self.client.get('/api/v1/industries/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertIsInstance(data, list)
        self.assertEqual(data[0]['name'], self.l5.name)


class StockOverviewAPITest(APITestCase):
    """Test GET /api/v1/stocks/overview/"""

    def setUp(self):
        self.company = create_company('VNM', 'Vinamilk')
        CompanyStockInfo.objects.create(
            company=self.company,
            pe_ratio=Decimal('15.50'),
            pb_ratio=Decimal('4.20'),
            market_cap=150_000_000_000_000,
        )

    def test_returns_200(self):
        response = self.client.get('/api/v1/stocks/overview/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_contains_stock_metrics(self):
        response = self.client.get('/api/v1/stocks/overview/')
        data = response.json()
        # No pagination for stock overview
        if isinstance(data, list):
            item = data[0]
        else:
            item = data['results'][0]
        self.assertEqual(item['ticker'], 'VNM')
        self.assertIn('pe_ratio', item)
        self.assertIn('market_cap', item)


class StockOverviewAdvancedAPITest(APITestCase):
    """Advanced filter/order tests for stock overview"""

    def setUp(self):
        self.l1 = ICBLevel1.objects.create(name='Tài chính', name_en='Financials')
        self.a = Company.objects.create(ticker='AAA', name='AAA Corp', exchange='HOSE', icb_level1=self.l1, is_active=True)
        self.b = Company.objects.create(ticker='BBB', name='BBB Corp', exchange='HNX', icb_level1=self.l1, is_active=True)
        self.c = Company.objects.create(ticker='CCC', name='CCC Corp', exchange='HOSE', icb_level1=self.l1, is_active=True)
        self.inactive = Company.objects.create(
            ticker='ZZZ',
            name='Inactive Corp',
            exchange='HOSE',
            icb_level1=self.l1,
            is_active=False,
        )

        CompanyStockInfo.objects.create(company=self.a, pe_ratio=Decimal('5.00'), market_cap=10_000_000_000)
        CompanyStockInfo.objects.create(company=self.b, pe_ratio=Decimal('15.00'), market_cap=20_000_000_000)
        CompanyStockInfo.objects.create(company=self.inactive, pe_ratio=Decimal('8.00'), market_cap=30_000_000_000)

    def _tickers(self, response):
        data = response.json()
        items = data if isinstance(data, list) else data['results']
        return [item['ticker'] for item in items]

    def test_filter_by_pe_ratio_range(self):
        response = self.client.get('/api/v1/stocks/overview/?pe_ratio_min=10&pe_ratio_max=20')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self._tickers(response), ['BBB'])

    def test_filter_by_exchange_in(self):
        response = self.client.get('/api/v1/stocks/overview/?exchange__in=HOSE,HNX')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(set(self._tickers(response)), {'AAA', 'BBB', 'CCC'})

    def test_ordering_pe_ratio_nulls_last_asc(self):
        response = self.client.get('/api/v1/stocks/overview/?ordering=stock_info__pe_ratio')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self._tickers(response), ['AAA', 'BBB', 'CCC'])

    def test_ordering_pe_ratio_nulls_last_desc(self):
        response = self.client.get('/api/v1/stocks/overview/?ordering=-stock_info__pe_ratio')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self._tickers(response), ['BBB', 'AAA', 'CCC'])

    def test_legacy_sector_code_filter_key_is_ignored(self):
        baseline = self.client.get('/api/v1/stocks/overview/')
        legacy = self.client.get('/api/v1/stocks/overview/?sector__code=OLD')
        self.assertEqual(baseline.status_code, status.HTTP_200_OK)
        self.assertEqual(legacy.status_code, status.HTTP_200_OK)
        self.assertEqual(self._tickers(legacy), self._tickers(baseline))

    def test_inactive_companies_excluded(self):
        response = self.client.get('/api/v1/stocks/overview/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn('ZZZ', self._tickers(response))


# =============================================================================
# ADDITIONAL EDGE CASE TESTS
# =============================================================================

class CompanySearchEdgeCaseTest(APITestCase):
    """Test search edge cases"""

    def setUp(self):
        self.l1 = ICBLevel1.objects.create(name='Tài chính')
        create_company('VNM', 'Vinamilk', 'HOSE', self.l1)

    def test_search_case_insensitive(self):
        response = self.client.get('/api/v1/companies/?search=vnm')
        data = response.json()
        self.assertEqual(data['count'], 1)
        self.assertEqual(data['results'][0]['ticker'], 'VNM')

    def test_search_by_name(self):
        response = self.client.get('/api/v1/companies/?search=Vinamilk')
        data = response.json()
        self.assertEqual(data['count'], 1)

    def test_search_no_results(self):
        response = self.client.get('/api/v1/companies/?search=ZZZZZ')
        data = response.json()
        self.assertEqual(data['count'], 0)


class CompanyFilterEdgeCaseTest(APITestCase):
    """Test filter edge cases"""

    def setUp(self):
        self.company = create_company('VNM', 'Vinamilk')

    def test_filter_has_candles_true(self):
        create_candle(self.company, days_ago=0, close=80000)
        response = self.client.get('/api/v1/companies/?has_candles=true')
        data = response.json()
        self.assertEqual(data['count'], 1)

    def test_filter_has_candles_false(self):
        response = self.client.get('/api/v1/companies/?has_candles=false')
        data = response.json()
        self.assertEqual(data['count'], 1)  # VNM has no candles

    def test_filter_has_financials_true(self):
        """Test the fixed filter (was using income_statements, now financial_reports)"""
        from financials.models import FinancialReport
        FinancialReport.objects.create(
            company=self.company, report_type='CDKT',
            business_type=1, year=2024, period='Q1', unit=1
        )
        response = self.client.get('/api/v1/companies/?has_financials=true')
        data = response.json()
        self.assertEqual(data['count'], 1)

    def test_filter_has_financials_false(self):
        response = self.client.get('/api/v1/companies/?has_financials=false')
        data = response.json()
        self.assertEqual(data['count'], 1)

    def test_invalid_exchange_filter_returns_400(self):
        """ChoiceFilter validates exchange values — invalid returns 400"""
        response = self.client.get('/api/v1/companies/?exchange=INVALID')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        data = response.json()
        self.assertIn('error', data)


class CompanyOrderingTest(APITestCase):
    """Test ordering"""

    def setUp(self):
        create_company('ZZZ', 'Zzz Corp')
        create_company('AAA', 'Aaa Corp')
        create_company('MMM', 'Mmm Corp')

    def test_ordering_by_ticker_asc(self):
        response = self.client.get('/api/v1/companies/?ordering=ticker')
        tickers = [c['ticker'] for c in response.json()['results']]
        self.assertEqual(tickers, ['AAA', 'MMM', 'ZZZ'])

    def test_ordering_by_ticker_desc(self):
        response = self.client.get('/api/v1/companies/?ordering=-ticker')
        tickers = [c['ticker'] for c in response.json()['results']]
        self.assertEqual(tickers, ['ZZZ', 'MMM', 'AAA'])


class CompanyPaginationTest(APITestCase):
    """Test pagination beyond page 1"""

    def setUp(self):
        for i in range(25):
            create_company(f'T{i:02d}', f'Company {i}')

    def test_page_1_has_20_items(self):
        response = self.client.get('/api/v1/companies/')
        data = response.json()
        self.assertEqual(len(data['results']), 20)
        self.assertEqual(data['count'], 25)

    def test_page_2_has_remaining_items(self):
        response = self.client.get('/api/v1/companies/?page=2')
        data = response.json()
        self.assertEqual(len(data['results']), 5)


class CompanyDetailWithStockInfoTest(APITestCase):
    """Test detail endpoint includes stock metrics from CompanyStockInfo"""

    def setUp(self):
        self.company = create_company('VNM', 'Vinamilk')
        CompanyStockInfo.objects.create(
            company=self.company,
            pe_ratio=Decimal('15.50'),
            pb_ratio=Decimal('4.20'),
            roe=Decimal('25.30'),
            roa=Decimal('12.10'),
            market_cap=150_000_000_000_000,
            eps=Decimal('5000'),
        )

    def test_detail_includes_stock_metrics(self):
        response = self.client.get('/api/v1/companies/VNM/')
        data = response.json()
        self.assertEqual(data['pe_ratio'], '15.50')
        self.assertEqual(data['pb_ratio'], '4.20')
        self.assertIsNotNone(data['market_cap'])
        self.assertEqual(data['market_cap_formatted'], '150.00T VND')

    def test_current_price_falls_back_to_latest_candle(self):
        older = create_candle(self.company, days_ago=5, close=78000)
        latest = create_candle(self.company, days_ago=0, close=82000)
        response = self.client.get('/api/v1/companies/VNM/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(Decimal(str(data['current_price'])), latest.close)
        self.assertEqual(Decimal(str(data['last_price'])), latest.close)

    def test_detail_without_stock_info_returns_null(self):
        other = create_company('FPT', 'FPT Corp')
        response = self.client.get('/api/v1/companies/FPT/')
        data = response.json()
        self.assertIsNone(data['pe_ratio'])
        self.assertIsNone(data['market_cap'])
        self.assertIsNone(data['current_price'])
        self.assertIsNone(data['last_price'])


class EmptyDatabaseTest(APITestCase):
    """Test endpoints with empty database"""

    def test_companies_empty(self):
        response = self.client.get('/api/v1/companies/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['count'], 0)

    def test_stocks_overview_empty(self):
        response = self.client.get('/api/v1/stocks/overview/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_icb_level1_empty(self):
        response = self.client.get('/api/v1/icb-level1/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.json()), 0)
