from django_filters import rest_framework as filters
from .models import DailyCandle


class DailyCandleFilter(filters.FilterSet):
    """Date range filtering for daily candles"""
    
    # Date range
    from_date = filters.DateFilter(field_name='date', lookup_expr='gte')
    to_date = filters.DateFilter(field_name='date', lookup_expr='lte')
    date = filters.DateFilter(field_name='date', lookup_expr='exact')
    
    # Company filter
    company = filters.NumberFilter(field_name='company__id')
    ticker = filters.CharFilter(field_name='company__ticker', lookup_expr='iexact')
    
    # Volume range
    volume_min = filters.NumberFilter(field_name='volume', lookup_expr='gte')
    volume_max = filters.NumberFilter(field_name='volume', lookup_expr='lte')
    
    class Meta:
        model = DailyCandle
        fields = ['company', 'ticker', 'date', 'from_date', 'to_date']
