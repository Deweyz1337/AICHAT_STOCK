from rest_framework import serializers
from .models import ICBLevel1, ICBLevel2, ICBLevel3, ICBLevel4, ICBLevel5, Company, CompanySubsidiary, CompanyShareholder, CompanyOwnership, OwnershipType

# Backward compatibility aliases
Sector = ICBLevel1
Industry = ICBLevel5


class ICBLevel1Serializer(serializers.ModelSerializer):
    """ICB Level 1 (Industry) with multilingual names"""
    
    class Meta:
        model = ICBLevel1
        fields = ['id', 'name', 'name_en', 'name_cn', 'name_tw']


class ICBLevel2Serializer(serializers.ModelSerializer):
    """ICB Level 2 (Supersector) with parent L1"""
    icb_level1_id = serializers.IntegerField(source='icb_level1.id', read_only=True)
    
    class Meta:
        model = ICBLevel2
        fields = ['id', 'name', 'name_en', 'name_cn', 'name_tw', 'icb_level1_id']


class ICBLevel3Serializer(serializers.ModelSerializer):
    """ICB Level 3 (Sector) with parent L2"""
    icb_level2_id = serializers.IntegerField(source='icb_level2.id', read_only=True)
    
    class Meta:
        model = ICBLevel3
        fields = ['id', 'name', 'name_en', 'name_cn', 'name_tw', 'icb_level2_id']


class ICBLevel4Serializer(serializers.ModelSerializer):
    """ICB Level 4 (Subsector) with parent L3"""
    icb_level3_id = serializers.IntegerField(source='icb_level3.id', read_only=True)
    
    class Meta:
        model = ICBLevel4
        fields = ['id', 'name', 'name_en', 'name_cn', 'name_tw', 'icb_level3_id']


class ICBLevel5Serializer(serializers.ModelSerializer):
    """ICB Level 5 (Subsector) with parent L4 and multilingual names"""
    icb_level4_id = serializers.IntegerField(source='icb_level4.id', read_only=True)
    
    class Meta:
        model = ICBLevel5
        fields = ['id', 'name', 'name_en', 'name_cn', 'name_tw', 'icb_level4_id']


# Backward compatibility aliases
SectorSerializer = ICBLevel1Serializer
IndustrySerializer = ICBLevel5Serializer


class CompanyListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for list views"""
    icb_level1_name = serializers.CharField(source='icb_level1.name', read_only=True)
    icb_level5_name = serializers.CharField(source='icb_level5.name', read_only=True)
    
    class Meta:
        model = Company
        fields = [
            'ticker', 'name', 'name_en', 'name_cn', 'name_tw',
            'exchange', 'icb_level1_name', 'icb_level5_name', 'is_active'
        ]


class CompanyDetailSerializer(serializers.ModelSerializer):
    """Full detail serializer with nested data"""
    icb_level1 = ICBLevel1Serializer(read_only=True)
    icb_level2 = ICBLevel2Serializer(read_only=True)
    icb_level3 = ICBLevel3Serializer(read_only=True)
    icb_level4 = ICBLevel4Serializer(read_only=True)
    icb_level5 = ICBLevel5Serializer(read_only=True)
    
    # Calculated fields
    market_cap_formatted = serializers.SerializerMethodField()
    
    # Related counts
    candles_count = serializers.IntegerField(
        source='daily_candles.count',
        read_only=True
    )
    
    class Meta:
        model = Company
        fields = '__all__'
    
    def get_market_cap_formatted(self, obj):
        """Format market cap for display"""
        from core.utils import format_large_number
        if hasattr(obj, 'stock_info') and obj.stock_info and obj.stock_info.market_cap:
             return format_large_number(obj.stock_info.market_cap)
        return None

    # Metrics from StockInfo
    pe_ratio = serializers.DecimalField(source='stock_info.pe_ratio', max_digits=10, decimal_places=2, read_only=True, allow_null=True)
    pb_ratio = serializers.DecimalField(source='stock_info.pb_ratio', max_digits=10, decimal_places=2, read_only=True, allow_null=True)
    roe = serializers.DecimalField(source='stock_info.roe', max_digits=10, decimal_places=2, read_only=True, allow_null=True)
    roa = serializers.DecimalField(source='stock_info.roa', max_digits=10, decimal_places=2, read_only=True, allow_null=True)
    avg_volume_30d = serializers.IntegerField(source='stock_info.avg_volume_30d', read_only=True, allow_null=True)
    
    # Financials
    market_cap = serializers.IntegerField(source='stock_info.market_cap', read_only=True, allow_null=True)
    eps = serializers.DecimalField(source='stock_info.eps', max_digits=15, decimal_places=2, read_only=True, allow_null=True)
    bvps = serializers.DecimalField(source='stock_info.bvps', max_digits=15, decimal_places=2, read_only=True, allow_null=True)
    beta = serializers.DecimalField(source='stock_info.beta', max_digits=6, decimal_places=3, read_only=True, allow_null=True)
    
    # 52-week High/Low
    high_52w = serializers.DecimalField(source='stock_info.high_52w', max_digits=15, decimal_places=2, read_only=True, allow_null=True)
    low_52w = serializers.DecimalField(source='stock_info.low_52w', max_digits=15, decimal_places=2, read_only=True, allow_null=True)
    
    # Foreign Trading
    foreign_room = serializers.IntegerField(source='stock_info.foreign_room', read_only=True, allow_null=True)
    foreign_buy = serializers.IntegerField(source='stock_info.foreign_buy', read_only=True, allow_null=True)
    foreign_sell = serializers.IntegerField(source='stock_info.foreign_sell', read_only=True, allow_null=True)
    foreign_ownership_pct = serializers.DecimalField(source='stock_info.foreign_ownership_pct', max_digits=5, decimal_places=2, read_only=True, allow_null=True)
    
    # Dividend
    cash_dividend = serializers.DecimalField(source='stock_info.cash_dividend', max_digits=15, decimal_places=2, read_only=True, allow_null=True)
    dividend_yield = serializers.DecimalField(source='stock_info.dividend_yield', max_digits=6, decimal_places=2, read_only=True, allow_null=True)
    
    # Volume
    total_volume = serializers.IntegerField(source='stock_info.total_volume', read_only=True, allow_null=True)

    # Price Data
    change_1d = serializers.DecimalField(source='stock_info.change_1d', max_digits=10, decimal_places=2, read_only=True, allow_null=True)
    change_percent = serializers.DecimalField(source='stock_info.change_1d', max_digits=10, decimal_places=2, read_only=True, allow_null=True)
    current_price = serializers.SerializerMethodField()
    last_price = serializers.SerializerMethodField()

    def get_current_price(self, obj):
        if hasattr(obj, 'stock_info') and hasattr(obj.stock_info, 'last_price') and obj.stock_info.last_price:
             return obj.stock_info.last_price
        latest_candle = obj.daily_candles.order_by('-date').first()
        if latest_candle:
            return latest_candle.close
        return None

    def get_last_price(self, obj):
        return self.get_current_price(obj)


class CompanyMinimalSerializer(serializers.ModelSerializer):
    """Minimal serializer for nested use"""
    
    class Meta:
        model = Company
        fields = ['ticker', 'name', 'exchange']


class StockOverviewSerializer(serializers.ModelSerializer):
    """
    Optimized stock overview using precomputed metrics from CompanyStockInfo
    Fast response time with no N+1 queries
    """
    # Company basic info
    names = serializers.SerializerMethodField()
    icb_level1_id = serializers.IntegerField(source='icb_level1.id', read_only=True, allow_null=True)
    icb_level1_name = serializers.CharField(source='icb_level1.name', read_only=True)
    icb_level1_names = serializers.SerializerMethodField()
    icb_level5_id = serializers.IntegerField(source='icb_level5.id', read_only=True, allow_null=True)
    icb_level5_name = serializers.CharField(source='icb_level5.name', read_only=True)
    icb_level5_names = serializers.SerializerMethodField()
    
    # All metrics from CompanyStockInfo (precomputed daily)
    change_1d = serializers.DecimalField(source='stock_info.change_1d', max_digits=10, decimal_places=2, read_only=True, allow_null=True)
    change_1w = serializers.DecimalField(source='stock_info.change_1w', max_digits=10, decimal_places=2, read_only=True, allow_null=True)
    change_1m = serializers.DecimalField(source='stock_info.change_1m', max_digits=10, decimal_places=2, read_only=True, allow_null=True)
    change_6m = serializers.DecimalField(source='stock_info.change_6m', max_digits=10, decimal_places=2, read_only=True, allow_null=True)
    change_1y = serializers.DecimalField(source='stock_info.change_1y', max_digits=10, decimal_places=2, read_only=True, allow_null=True)
    change_3y = serializers.DecimalField(source='stock_info.change_3y', max_digits=10, decimal_places=2, read_only=True, allow_null=True)
    
    volume = serializers.IntegerField(source='stock_info.volume', read_only=True, allow_null=True)
    avg_volume_30d = serializers.IntegerField(source='stock_info.avg_volume_30d', read_only=True, allow_null=True)
    
    market_cap = serializers.DecimalField(source='stock_info.market_cap', max_digits=20, decimal_places=2, read_only=True, allow_null=True)
    pe_ratio = serializers.DecimalField(source='stock_info.pe_ratio', max_digits=10, decimal_places=2, read_only=True, allow_null=True)
    pb_ratio = serializers.DecimalField(source='stock_info.pb_ratio', max_digits=10, decimal_places=2, read_only=True, allow_null=True)
    roe = serializers.DecimalField(source='stock_info.roe', max_digits=10, decimal_places=2, read_only=True, allow_null=True)
    roa = serializers.DecimalField(source='stock_info.roa', max_digits=10, decimal_places=2, read_only=True, allow_null=True)
    last_updated = serializers.DateTimeField(source='stock_info.last_updated', read_only=True, allow_null=True)
    
    class Meta:
        model = Company
        fields = [
            'ticker', 'exchange', 'names', 'icb_level1_id', 'icb_level1_name', 'icb_level1_names', 
            'icb_level5_id', 'icb_level5_name', 'icb_level5_names',
            'change_1d', 'change_1w', 'change_1m', 'change_6m', 'change_1y', 'change_3y',
            'volume', 'avg_volume_30d', 'market_cap', 'pe_ratio', 'pb_ratio', 'roe', 'roa', 'last_updated'
        ]
    
    def get_names(self, obj):
        return {
            'vn': obj.name,
            'en': obj.name_en,
            'cn': obj.name_cn,
            'tw': obj.name_tw,
        }
    
    def get_icb_level1_names(self, obj):
        if not obj.icb_level1:
            return None
        return {
            'vn': obj.icb_level1.name,
            'en': obj.icb_level1.name_en,
            'cn': obj.icb_level1.name_cn,
            'tw': obj.icb_level1.name_tw,
        }
    
    def get_icb_level5_names(self, obj):
        if not obj.icb_level5:
            return None
        return {
            'vn': obj.icb_level5.name,
            'en': obj.icb_level5.name_en,
            'cn': obj.icb_level5.name_cn,
            'tw': obj.icb_level5.name_tw,
        }


class SubsidiarySerializer(serializers.ModelSerializer):
    """Serializer for company subsidiaries"""
    
    class Meta:
        model = CompanySubsidiary
        fields = ['name', 'charter_capital', 'ownership_ratio', 'currency', 'report_date']


class ShareholderSerializer(serializers.ModelSerializer):
    """Serializer for major shareholders"""
    
    class Meta:
        model = CompanyShareholder
        fields = ['name', 'shares', 'ownership_ratio', 'report_date']


class OwnershipTypeSerializer(serializers.ModelSerializer):
    """Serializer for ownership types"""
    
    class Meta:
        model = OwnershipType
        fields = ['code', 'name']


class OwnershipSerializer(serializers.ModelSerializer):
    """Serializer for company ownership structure"""
    type_name = serializers.CharField(source='ownership_type.name', read_only=True)
    type_code = serializers.CharField(source='ownership_type.code', read_only=True)
    
    class Meta:
        model = CompanyOwnership
        fields = ['type_name', 'type_code', 'ratio', 'shares', 'report_date']
