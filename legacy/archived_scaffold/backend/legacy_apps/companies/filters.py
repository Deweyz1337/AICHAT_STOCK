from django_filters import rest_framework as filters
from .models import Company


class CompanyFilter(filters.FilterSet):
    """Advanced filtering for companies"""
    
    # Exact matches
    exchange = filters.ChoiceFilter(choices=Company.EXCHANGE_CHOICES)
    icb_level1 = filters.NumberFilter(field_name='icb_level1__id')
    icb_level2 = filters.NumberFilter(field_name='icb_level2__id')
    icb_level3 = filters.NumberFilter(field_name='icb_level3__id')
    icb_level4 = filters.NumberFilter(field_name='icb_level4__id')
    icb_level5 = filters.NumberFilter(field_name='icb_level5__id')
    is_active = filters.BooleanFilter()
    
    # Custom filters
    has_candles = filters.BooleanFilter(method='filter_has_candles')
    has_financials = filters.BooleanFilter(method='filter_has_financials')
    
    def filter_has_candles(self, queryset, name, value):
        """Filter companies that have daily candles"""
        if value:
            return queryset.filter(daily_candles__isnull=False).distinct()
        return queryset.filter(daily_candles__isnull=True)
    
    def filter_has_financials(self, queryset, name, value):
        """Filter companies that have financial reports"""
        if value:
            return queryset.filter(financial_reports__isnull=False).distinct()
        return queryset.filter(financial_reports__isnull=True)
    
    class Meta:
        model = Company
        fields = ['exchange', 'icb_level1', 'icb_level2', 'icb_level3', 'icb_level4', 'icb_level5', 'is_active']
