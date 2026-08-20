from rest_framework import serializers
from .models import PolicyCategory, Policy


class PolicyCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = PolicyCategory
        fields = ['code', 'label', 'color', 'text_color', 'sort_order']


class PolicySerializer(serializers.ModelSerializer):
    """
    Serializes Policy to match the frontend PolicyEntry interface shape.
    category returns the code string (not nested object).
    """
    category = serializers.CharField(source='category_id')

    class Meta:
        model = Policy
        fields = [
            'id', 'legal_ref', 'category', 'effective_date', 'end_date',
            'source_url', 'extra_sources', 'impact_sectors',
            'title', 'one_liner', 'context', 'key_provisions',
            'impact', 'conclusion', 'affected_groups', 'opportunity_sectors',
        ]
