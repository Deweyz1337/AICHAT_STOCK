from django_filters import rest_framework as filters
from .models import Company


class StockOverviewFilter(filters.FilterSet):
    """Filter for stock overview with range filters"""
    
    # Range filters for financial metrics
    pe_ratio_min = filters.NumberFilter(field_name='stock_info__pe_ratio', lookup_expr='gte')
    pe_ratio_max = filters.NumberFilter(field_name='stock_info__pe_ratio', lookup_expr='lte')
    
    pb_ratio_min = filters.NumberFilter(field_name='stock_info__pb_ratio', lookup_expr='gte')
    pb_ratio_max = filters.NumberFilter(field_name='stock_info__pb_ratio', lookup_expr='lte')
    
    market_cap_min = filters.NumberFilter(field_name='stock_info__market_cap', lookup_expr='gte')
    market_cap_max = filters.NumberFilter(field_name='stock_info__market_cap', lookup_expr='lte')
    
    roe_min = filters.NumberFilter(field_name='stock_info__roe', lookup_expr='gte')
    roe_max = filters.NumberFilter(field_name='stock_info__roe', lookup_expr='lte')
    
    roa_min = filters.NumberFilter(field_name='stock_info__roa', lookup_expr='gte')
    roa_max = filters.NumberFilter(field_name='stock_info__roa', lookup_expr='lte')
    
    class Meta:
        model = Company
        fields = {
            'exchange': ['exact', 'in'],
            'icb_level1': ['exact', 'in'],
            'icb_level2': ['exact', 'in'],
            'icb_level3': ['exact', 'in'],
            'icb_level4': ['exact', 'in'],
            'icb_level5': ['exact', 'in'],
        }

