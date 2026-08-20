from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APITestCase
from rest_framework import status

from companies.models import Company
from .models import FinancialReport, ReportNormDefinition, FinancialReportValue
from .serializers import FinancialReportSerializer


# =============================================================================
# HELPERS
# =============================================================================

def create_company(ticker='VNM', name='Vinamilk'):
    return Company.objects.create(ticker=ticker, name=name, exchange='HOSE', is_active=True)


def create_report(company, report_type='CDKT', year=2024, period='Q1', business_type=1, term_type=2):
    return FinancialReport.objects.create(
        company=company,
        report_type=report_type,
        business_type=business_type,
        year=year,
        period=period,
        term_type=term_type,
        unit=1,
    )


def create_norm(report_type='CDKT', norm_id='2206', name='Tổng tài sản', business_type=1):
    return ReportNormDefinition.objects.create(
        business_type=business_type,
        report_type=report_type,
        report_norm_id=norm_id,
        name=name,
        name_en='Total Assets',
    )


def create_value(report, norm, value=1_000_000_000):
    return FinancialReportValue.objects.create(
        report=report,
        norm=norm,
        report_norm_id=norm.report_norm_id,
        value=value,
    )


# =============================================================================
# MODEL TESTS
# =============================================================================

class FinancialReportModelTest(TestCase):
    """Test FinancialReport model"""

    def setUp(self):
        self.company = create_company()

    def test_create_report(self):
        report = create_report(self.company)
        self.assertEqual(report.company, self.company)
        self.assertEqual(report.report_type, 'CDKT')

    def test_str_representation(self):
        report = create_report(self.company)
        s = str(report)
        self.assertIn('VNM', s)
        self.assertIn('CDKT', s)
        self.assertIn('2024', s)

    def test_unique_constraint(self):
        create_report(self.company, 'CDKT', 2024, 'Q1')
        with self.assertRaises(Exception):
            create_report(self.company, 'CDKT', 2024, 'Q1')

    def test_different_types_same_period_allowed(self):
        create_report(self.company, 'CDKT', 2024, 'Q1')
        create_report(self.company, 'KQKD', 2024, 'Q1')
        self.assertEqual(FinancialReport.objects.count(), 2)


class ReportNormDefinitionModelTest(TestCase):
    """Test ReportNormDefinition model"""

    def test_create_norm(self):
        norm = create_norm()
        self.assertEqual(norm.report_norm_id, '2206')

    def test_str_representation(self):
        norm = create_norm()
        self.assertIn('2206', str(norm))
        self.assertIn('Tổng tài sản', str(norm))


class FinancialReportValueModelTest(TestCase):
    """Test FinancialReportValue model and norm_definition property"""

    def setUp(self):
        self.company = create_company()
        self.report = create_report(self.company)
        self.norm = create_norm()

    def test_create_value(self):
        val = create_value(self.report, self.norm, 500_000_000)
        self.assertEqual(val.value, 500_000_000)

    def test_create_decimal_value(self):
        val = create_value(self.report, self.norm, Decimal('123.456789'))
        self.assertEqual(val.value, Decimal('123.456789'))

    def test_norm_definition_with_linked_norm(self):
        val = create_value(self.report, self.norm)
        self.assertEqual(val.norm_definition, self.norm)

    def test_norm_definition_fallback_lookup(self):
        """When norm FK is null, property should look up by business_type + report_norm_id"""
        val = FinancialReportValue.objects.create(
            report=self.report,
            norm=None,
            report_norm_id='2206',
            value=100,
        )
        result = val.norm_definition
        self.assertEqual(result, self.norm)

    def test_unique_together_report_norm_id(self):
        create_value(self.report, self.norm)
        with self.assertRaises(Exception):
            FinancialReportValue.objects.create(
                report=self.report,
                norm=self.norm,
                report_norm_id=self.norm.report_norm_id,
                value=999,
            )


# =============================================================================
# API TESTS
# =============================================================================

class FinancialReportListAPITest(APITestCase):
    """Test GET /api/v1/financials/reports/"""

    def setUp(self):
        self.company = create_company()
        self.norm = create_norm('CDKT', '2206', 'Tổng tài sản')
        self.norm_kqkd = create_norm('KQKD', '3100', 'Doanh thu', business_type=1)

        self.r1 = create_report(self.company, 'CDKT', 2024, 'Q1')
        create_value(self.r1, self.norm, 10_000_000_000)

        self.r2 = create_report(self.company, 'KQKD', 2024, 'Q1')
        create_value(self.r2, self.norm_kqkd, 5_000_000_000)

        self.r3 = create_report(self.company, 'CDKT', 2023, 'Q4')
        create_value(self.r3, self.norm, 9_000_000_000)

    def test_list_returns_200(self):
        response = self.client.get('/api/v1/financials/reports/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_filter_by_ticker(self):
        other = create_company('FPT', 'FPT Corp')
        create_report(other, 'CDKT', 2024, 'Q2')

        response = self.client.get('/api/v1/financials/reports/?ticker=VNM')
        data = response.json()
        results = data['results'] if 'results' in data else data
        for r in results:
            self.assertEqual(r['ticker'], 'VNM')

    def test_filter_by_report_type(self):
        response = self.client.get('/api/v1/financials/reports/?ticker=VNM&type=CDKT')
        data = response.json()
        results = data['results'] if 'results' in data else data
        for r in results:
            self.assertEqual(r['report_type'], 'CDKT')

    def test_filter_by_year(self):
        response = self.client.get('/api/v1/financials/reports/?ticker=VNM&year=2024')
        data = response.json()
        results = data['results'] if 'results' in data else data
        for r in results:
            self.assertEqual(r['year'], 2024)

    def test_filter_by_period(self):
        response = self.client.get('/api/v1/financials/reports/?ticker=VNM&period=Q1')
        data = response.json()
        results = data['results'] if 'results' in data else data
        for r in results:
            self.assertEqual(r['period'], 'Q1')

    def test_bctt_aggregation(self):
        """BCTT should group KQKD + CDKT + CSTC by year/period"""
        response = self.client.get('/api/v1/financials/reports/?ticker=VNM&type=BCTT&year=2024&period=Q1')
        data = response.json()
        # BCTT returns a custom grouped response (list of dicts with 'reports')
        self.assertIsInstance(data, list)
        if len(data) > 0:
            item = data[0]
            self.assertIn('reports', item)
            self.assertIn('year', item)

    def test_limit_parameter(self):
        response = self.client.get('/api/v1/financials/reports/?ticker=VNM&type=CDKT&limit=1')
        data = response.json()
        results = data['results'] if 'results' in data else data
        self.assertEqual(len(results), 1)


class FinancialReportDetailAPITest(APITestCase):
    """Test GET /api/v1/financials/reports/{id}/"""

    def setUp(self):
        self.company = create_company()
        self.norm = create_norm()
        self.report = create_report(self.company)
        create_value(self.report, self.norm, 5_000_000_000_000)

    def test_retrieve_returns_200(self):
        response = self.client.get(f'/api/v1/financials/reports/{self.report.id}/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_contains_values(self):
        response = self.client.get(f'/api/v1/financials/reports/{self.report.id}/')
        data = response.json()
        self.assertIn('values', data)
        self.assertGreater(len(data['values']), 0)

    def test_contains_scaled_values(self):
        response = self.client.get(f'/api/v1/financials/reports/{self.report.id}/')
        data = response.json()
        self.assertIn('scaled_values', data)
        self.assertIn('scale_factor', data)
        self.assertIn('display_unit', data)


class FinancialReportSerializerTest(TestCase):
    """Test FinancialReportSerializer scaling logic"""

    def setUp(self):
        self.company = create_company()
        self.norm = create_norm()

    def test_auto_scale_billions(self):
        report = create_report(self.company, year=2024, period='Q1')
        create_value(report, self.norm, 5_000_000_000_000)  # 5 nghìn tỉ
        serializer = FinancialReportSerializer(report, context={'display_unit': 'auto'})
        data = serializer.data
        self.assertEqual(data['scale_factor'], 1_000_000_000)
        self.assertEqual(data['display_unit'], 'tỉ')

    def test_auto_scale_millions(self):
        report = create_report(self.company, year=2024, period='Q2')
        create_value(report, self.norm, 500_000_000)  # 500 triệu
        serializer = FinancialReportSerializer(report, context={'display_unit': 'auto'})
        data = serializer.data
        self.assertEqual(data['scale_factor'], 1_000_000)

    def test_explicit_display_unit_ty(self):
        report = create_report(self.company, year=2024, period='Q3')
        create_value(report, self.norm, 100_000_000)
        serializer = FinancialReportSerializer(report, context={'display_unit': 'ty'})
        data = serializer.data
        self.assertEqual(data['scale_factor'], 1_000_000_000)
        self.assertEqual(data['display_unit'], 'tỉ')

    def test_explicit_display_unit_trieu(self):
        report = create_report(self.company, year=2024, period='Q4')
        create_value(report, self.norm, 100_000_000_000)
        serializer = FinancialReportSerializer(report, context={'display_unit': 'trieu'})
        data = serializer.data
        self.assertEqual(data['scale_factor'], 1_000_000)

    def test_scaled_values_contain_norm_names(self):
        report = create_report(self.company, year=2023, period='Q1')
        create_value(report, self.norm, 1_000_000_000)
        serializer = FinancialReportSerializer(report, context={'display_unit': 'auto'})
        data = serializer.data
        sv = data['scaled_values'][0]
        self.assertIn('norm_name', sv)
        self.assertIn('norm_name_en', sv)
        self.assertEqual(sv['report_norm_id'], '2206')


# =============================================================================
# ADDITIONAL EDGE CASE TESTS
# =============================================================================

class FinancialReportFilterEdgeCaseTest(APITestCase):
    """Test additional filter scenarios"""

    def setUp(self):
        self.company = create_company()
        self.norm = create_norm()
        # yearly report (term_type=1)
        self.yearly = create_report(self.company, 'CDKT', 2024, 'Q4', term_type=1)
        create_value(self.yearly, self.norm, 10_000_000_000)
        # quarterly report (term_type=2)
        self.norm2 = create_norm('CDKT', '2207', 'Nợ phải trả')
        self.quarterly = create_report(self.company, 'CDKT', 2024, 'Q1', term_type=2)
        create_value(self.quarterly, self.norm2, 5_000_000_000)

    def test_filter_by_term_type_yearly(self):
        response = self.client.get('/api/v1/financials/reports/?ticker=VNM&type=CDKT&term_type=1')
        data = response.json()
        results = data['results'] if 'results' in data else data
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['year'], 2024)
        self.assertEqual(results[0]['period'], 'Q4')

    def test_filter_by_term_type_quarterly(self):
        response = self.client.get('/api/v1/financials/reports/?ticker=VNM&type=CDKT&term_type=2')
        data = response.json()
        results = data['results'] if 'results' in data else data
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['period'], 'Q1')

    def test_bctt_with_no_data(self):
        other = create_company('FPT', 'FPT Corp')
        response = self.client.get('/api/v1/financials/reports/?ticker=FPT&type=BCTT')
        data = response.json()
        self.assertIsInstance(data, list)
        self.assertEqual(len(data), 0)

    def test_empty_database_returns_200(self):
        FinancialReport.objects.all().delete()
        response = self.client.get('/api/v1/financials/reports/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_invalid_term_type_returns_400(self):
        response = self.client.get('/api/v1/financials/reports/?ticker=VNM&type=CDKT&term_type=abc')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        data = response.json()
        self.assertIn('error', data)


class FinancialReportEmptyValuesTest(APITestCase):
    """Test report with no values"""

    def setUp(self):
        self.company = create_company()
        self.report = create_report(self.company, year=2023, period='Q3')
        # No values created

    def test_retrieve_report_with_no_values(self):
        response = self.client.get(f'/api/v1/financials/reports/{self.report.id}/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(len(data['values']), 0)
        self.assertEqual(len(data['scaled_values']), 0)


class FinancialReportSerializerEdgeCaseTest(TestCase):
    """Test serializer edge cases"""

    def setUp(self):
        self.company = create_company()
        self.norm = create_norm('CDKT', '9999', 'Test Norm')

    def test_display_unit_dong(self):
        report = create_report(self.company, year=2023, period='Q2')
        create_value(report, self.norm, 500_000)
        serializer = FinancialReportSerializer(report, context={'display_unit': 'dong'})
        data = serializer.data
        self.assertEqual(data['scale_factor'], 1)

    def test_report_with_zero_values(self):
        report = create_report(self.company, year=2023, period='Q3')
        create_value(report, self.norm, 0)
        serializer = FinancialReportSerializer(report, context={'display_unit': 'auto'})
        data = serializer.data
        self.assertIsNotNone(data['scaled_values'])

    def test_history_map_populates_value1_to_value4(self):
        reports = [
            create_report(self.company, report_type='CDKT', year=2023, period='Q1', term_type=2),
            create_report(self.company, report_type='CDKT', year=2023, period='Q2', term_type=2),
            create_report(self.company, report_type='CDKT', year=2023, period='Q3', term_type=2),
            create_report(self.company, report_type='CDKT', year=2023, period='Q4', term_type=2),
        ]
        values = [100, 200, 300, 400]
        for report, value in zip(reports, values):
            create_value(report, self.norm, value)

        latest = reports[-1]
        serializer = FinancialReportSerializer(latest, context={'display_unit': 'dong'})
        data = serializer.data
        row = data['values'][0]
        self.assertEqual(row['value1'], 100)
        self.assertEqual(row['value2'], 200)
        self.assertEqual(row['value3'], 300)
        self.assertEqual(row['value4'], 400)
