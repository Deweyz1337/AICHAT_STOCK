from rest_framework import serializers
from .models import FinancialReport, FinancialReportValue, ReportNormDefinition
from typing import Optional, Dict, List, Any
from decimal import Decimal


class ReportNormDefinitionSerializer(serializers.ModelSerializer):
    """Line item metadata (name, styling)"""
    
    class Meta:
        model = ReportNormDefinition
        fields = [
            'report_type', 'report_norm_id', 'name', 'name_en', 'name_cn', 'name_tw',
            'unit', 'unit_en', 'unit_cn', 'unit_tw',
            'level', 'bold', 'css_style', 'component_name', 'component_name_cn', 'component_name_tw'
        ]


class FinancialReportValueSerializer(serializers.ModelSerializer):
    """Individual line item values"""
    norm_name = serializers.CharField(source='norm.name', read_only=True, default=None)
    norm_name_en = serializers.CharField(source='norm.name_en', read_only=True, default=None)
    norm_name_cn = serializers.CharField(source='norm.name_cn', read_only=True, default=None)
    norm_name_tw = serializers.CharField(source='norm.name_tw', read_only=True, default=None)
    norm_unit = serializers.CharField(source='norm.unit', read_only=True, default=None)
    norm_unit_en = serializers.CharField(source='norm.unit_en', read_only=True, default=None)
    norm_unit_cn = serializers.CharField(source='norm.unit_cn', read_only=True, default=None)
    norm_unit_tw = serializers.CharField(source='norm.unit_tw', read_only=True, default=None)
    norm_css_style = serializers.CharField(source='norm.css_style', read_only=True, default=None)
    norm_bold = serializers.IntegerField(source='norm.bold', read_only=True, default=0)
    norm_level = serializers.IntegerField(source='norm.level', read_only=True, default=None)
    norm_component_name = serializers.CharField(source='norm.component_name', read_only=True, default=None)
    # Backward-compatible aliases
    value = serializers.SerializerMethodField()
    value1 = serializers.SerializerMethodField()
    value2 = serializers.SerializerMethodField()
    value3 = serializers.SerializerMethodField()
    value4 = serializers.SerializerMethodField()
    
    class Meta:
        model = FinancialReportValue
        fields = [
            'report_norm_id', 'norm_name', 'norm_name_en', 'norm_name_cn', 'norm_name_tw',
            'norm_unit', 'norm_unit_en', 'norm_unit_cn', 'norm_unit_tw',
            'norm_css_style', 'norm_bold', 'norm_level', 'norm_component_name',
            'value', 'value1', 'value2', 'value3', 'value4', 'is_derived'
        ]

    def _history_for(self, obj) -> List[Optional[Decimal]]:
        history = self.context.get('history_map', {})
        return history.get(obj.report_norm_id, [])

    def _to_number(self, val: Optional[Decimal]) -> Optional[float]:
        if val is None:
            return None
        return float(val)

    def get_value(self, obj):
        return self._to_number(obj.value)

    def get_value1(self, obj):
        hist = self._history_for(obj)
        return self._to_number(hist[0]) if len(hist) > 0 else self._to_number(obj.value)

    def get_value2(self, obj):
        hist = self._history_for(obj)
        return self._to_number(hist[1]) if len(hist) > 1 else None

    def get_value3(self, obj):
        hist = self._history_for(obj)
        return self._to_number(hist[2]) if len(hist) > 2 else None

    def get_value4(self, obj):
        hist = self._history_for(obj)
        return self._to_number(hist[3]) if len(hist) > 3 else None


class FinancialReportSerializer(serializers.ModelSerializer):
    """Financial report with nested line items"""
    ticker = serializers.CharField(source='company.ticker', read_only=True)
    values = FinancialReportValueSerializer(many=True, read_only=True)
    display_unit = serializers.SerializerMethodField()
    scale_factor = serializers.SerializerMethodField()
    scaled_values = serializers.SerializerMethodField()
    
    class Meta:
        model = FinancialReport
        fields = [
            'id', 'ticker', 'report_type', 'business_type',
            'year', 'period', 'term_type',
            'united', 'audited_status',
            'period_begin', 'period_end', 'report_date',
            'unit', 'values', 'display_unit', 'scale_factor', 'scaled_values'
        ]

    # ------------------------------------------------------------------ utils
    def _parse_display_unit(self) -> Optional[int]:
        """Return requested scale factor or None for auto."""
        raw = (self.context.get('display_unit') or '').strip().lower()
        if not raw or raw == 'auto':
            return None
        mapping = {
            '1': 1, 'dong': 1, 'đồng': 1, 'vnd': 1,
            '1000': 1000, 'ngan': 1000, 'ngàn': 1000, 'nghin': 1000, 'nghìn': 1000, 'k': 1000,
            '1000000': 1_000_000, 'trieu': 1_000_000, 'triệu': 1_000_000, 'm': 1_000_000,
            '1000000000': 1_000_000_000, 'ti': 1_000_000_000, 'tỉ': 1_000_000_000, 'ty': 1_000_000_000, 'tỷ': 1_000_000_000, 'b': 1_000_000_000,
        }
        return mapping.get(raw, None)

    def _auto_scale_factor(self, obj: FinancialReport) -> int:
        """Choose a scale based on max absolute value across values."""
        max_abs = 0
        for v in obj.values.all():
            if v.value is not None:
                max_abs = max(max_abs, abs(v.value))
        if max_abs >= 1_000_000_000:
            return 1_000_000_000
        if max_abs >= 1_000_000:
            return 1_000_000
        if max_abs >= 1_000:
            return 1_000
        return 1

    def _scale_factor(self, obj: FinancialReport) -> int:
        return self._parse_display_unit() or self._auto_scale_factor(obj)

    def _scale_value(self, val: Optional[Decimal], factor: int) -> Optional[float]:
        if val is None:
            return None
        return round(float(val) / factor, 2)

    # ------------------------------------------------------------------ fields
    def get_scale_factor(self, obj: FinancialReport) -> int:
        return self._scale_factor(obj)

    def get_display_unit(self, obj: FinancialReport) -> str:
        factor = self._scale_factor(obj)
        if factor == 1:
            return 'đồng'
        if factor == 1_000:
            return 'ngàn'
        if factor == 1_000_000:
            return 'triệu'
        if factor == 1_000_000_000:
            return 'tỉ'
        return f"x{factor}"

    def _build_history_map(self, obj: FinancialReport) -> Dict[str, List[Optional[Decimal]]]:
        """
        Map report_norm_id -> [value1..value4] across latest 4 reports (newest->oldest)
        for same company + report_type + term_type.
        """
        cache_key = f"history_{obj.company_id}_{obj.report_type}_{obj.term_type}"
        cache = self.context.setdefault('_history_cache', {})
        if cache_key in cache:
            return cache[cache_key]

        reports = (FinancialReport.objects
                   .filter(company=obj.company,
                           report_type=obj.report_type,
                           term_type=obj.term_type)
                   .order_by('-year', '-period')[:4])
        report_ids = [r.id for r in reports]
        order_map = {rid: idx for idx, rid in enumerate(reversed(report_ids))}

        vals = FinancialReportValue.objects.filter(report_id__in=report_ids)
        history: Dict[str, List[Optional[Decimal]]] = {}
        for val in vals:
            pos = order_map.get(val.report_id)
            if pos is None:
                continue
            arr = history.setdefault(val.report_norm_id, [None, None, None, None])
            arr[pos] = val.value

        cache[cache_key] = history
        return history

    def to_representation(self, obj: FinancialReport) -> Dict[str, Any]:
        self.context['history_map'] = self._build_history_map(obj)
        return super().to_representation(obj)

    def get_scaled_values(self, obj: FinancialReport):
        factor = self._scale_factor(obj)
        history = self.context.get('history_map', {})
        scaled = []
        for v in obj.values.all():
            hist = history.get(v.report_norm_id, [])
            norm = v.norm  # FK (prefetched via values__norm)
            scaled.append({
                'report_norm_id': v.report_norm_id,
                'norm_name': getattr(norm, 'name', None),
                'norm_name_en': getattr(norm, 'name_en', None),
                'norm_name_cn': getattr(norm, 'name_cn', None),
                'norm_name_tw': getattr(norm, 'name_tw', None),
                'norm_unit': getattr(norm, 'unit', None),
                'norm_unit_cn': getattr(norm, 'unit_cn', None),
                'norm_unit_tw': getattr(norm, 'unit_tw', None),
                'norm_css_style': getattr(norm, 'css_style', None),
                'norm_bold': getattr(norm, 'bold', 0),
                'norm_level': getattr(norm, 'level', None),
                'norm_component_name': getattr(norm, 'component_name', None),
                'value': self._scale_value(v.value, factor),
                'value1': self._scale_value(hist[0], factor) if len(hist) > 0 else self._scale_value(v.value, factor),
                'value2': self._scale_value(hist[1], factor) if len(hist) > 1 else None,
                'value3': self._scale_value(hist[2], factor) if len(hist) > 2 else None,
                'value4': self._scale_value(hist[3], factor) if len(hist) > 3 else None,
                'value_decimals': getattr(v, 'value_decimals', None),
                'is_derived': getattr(v, 'is_derived', False),
            })
        return scaled


class FinancialReportListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for list views (no nested values)"""
    ticker = serializers.CharField(source='company.ticker', read_only=True)
    
    class Meta:
        model = FinancialReport
        fields = [
            'id', 'ticker', 'report_type', 'year', 'period',
            'united', 'audited_status', 'report_date'
        ]
