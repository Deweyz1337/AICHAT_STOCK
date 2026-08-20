from rest_framework import serializers
from .models import DailyCandle
from companies.serializers import CompanyMinimalSerializer


from rest_framework import serializers
from .models import DailyCandle
from companies.serializers import CompanyMinimalSerializer


class DailyCandleSerializer(serializers.ModelSerializer):
    """Serializer for daily candle data"""
    company_ticker = serializers.CharField(source='company.ticker', read_only=True)
    company_name = serializers.CharField(source='company.name', read_only=True)
    
    # Calculated fields
    change = serializers.DecimalField(
        max_digits=15,
        decimal_places=2,
        read_only=True
    )
    change_percent = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        read_only=True
    )
    
    class Meta:
        model = DailyCandle
        fields = [
            'id', 'company', 'company_ticker', 'company_name',
            'date', 'open', 'high', 'low', 'close',
            'volume',
            'change', 'change_percent',
            'created_at'
        ]
        read_only_fields = ['created_at']


class DailyCandleListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for list views"""
    ticker = serializers.CharField(source='company.ticker', read_only=True)
    
    class Meta:
        model = DailyCandle
        fields = [
            'id', 'ticker', 'date',
            'open', 'high', 'low', 'close', 'volume'
        ]
