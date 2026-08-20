from rest_framework import viewsets, filters
from django_filters.rest_framework import DjangoFilterBackend

from .models import DailyCandle
from .serializers import DailyCandleSerializer, DailyCandleListSerializer
from .filters import DailyCandleFilter
from core.pagination import LargePagination


class DailyCandleViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoints for daily candles
    
    list: Get all daily candles with filtering
    retrieve: Get candle details by ID
    """
    queryset = DailyCandle.objects.select_related('company').all()
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_class = DailyCandleFilter
    ordering_fields = ['date', 'volume', 'close']
    ordering = ['-date']
    pagination_class = LargePagination
    
    def get_serializer_class(self):
        """Use different serializers for list vs detail"""
        if self.action == 'list':
            return DailyCandleListSerializer
        return DailyCandleSerializer
