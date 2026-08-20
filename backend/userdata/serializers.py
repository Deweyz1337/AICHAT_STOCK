from rest_framework import serializers
from companies.models import Company
from .models import Watchlist, ViewHistory, SavedFilter


class WatchlistSerializer(serializers.ModelSerializer):
    ticker = serializers.CharField(source='company.ticker', read_only=True)
    company_name = serializers.CharField(source='company.name', read_only=True)
    exchange = serializers.CharField(source='company.exchange', read_only=True)

    class Meta:
        model = Watchlist
        fields = ['id', 'ticker', 'company_name', 'exchange', 'added_at']
        read_only_fields = ['id', 'added_at']


class WatchlistCreateSerializer(serializers.Serializer):
    ticker = serializers.CharField(max_length=10)

    def validate_ticker(self, value):
        try:
            Company.objects.get(ticker=value.upper())
        except Company.DoesNotExist:
            raise serializers.ValidationError(f"Stock '{value}' not found.")
        return value.upper()


class ViewHistorySerializer(serializers.ModelSerializer):
    ticker = serializers.CharField(source='company.ticker', read_only=True)
    company_name = serializers.CharField(source='company.name', read_only=True)

    class Meta:
        model = ViewHistory
        fields = ['id', 'ticker', 'company_name', 'viewed_at', 'view_count']


class ViewHistoryCreateSerializer(serializers.Serializer):
    ticker = serializers.CharField(max_length=10)

    def validate_ticker(self, value):
        try:
            Company.objects.get(ticker=value.upper())
        except Company.DoesNotExist:
            raise serializers.ValidationError(f"Stock '{value}' not found.")
        return value.upper()


class SavedFilterSerializer(serializers.ModelSerializer):
    class Meta:
        model = SavedFilter
        fields = ['id', 'name', 'filter_params', 'created_at']
        read_only_fields = ['id', 'created_at']
