import re
from collections.abc import Mapping, Sequence

from django.utils import timezone
from rest_framework import serializers

from aiagents.models import AnalysisEvent, AnalysisResult, AnalysisRun


TICKER_RE = re.compile(r"^[A-Z0-9]{1,10}$")
ALLOWED_ANALYSTS = {"market", "news", "fundamentals"}
SENSITIVE_PAYLOAD_KEYS = (
    "api_key",
    "apikey",
    "authorization",
    "backend_url",
    "client_secret",
    "key",
    "password",
    "secret",
    "token",
)


def redact_sensitive_payload(value):
    if isinstance(value, Mapping):
        redacted = {}
        for key, item in value.items():
            key_text = str(key).lower()
            if any(marker in key_text for marker in SENSITIVE_PAYLOAD_KEYS):
                redacted[key] = "[redacted]"
            else:
                redacted[key] = redact_sensitive_payload(item)
        return redacted
    if isinstance(value, str):
        return value
    if isinstance(value, Sequence):
        return [redact_sensitive_payload(item) for item in value]
    return value


class AnalysisCreateSerializer(serializers.Serializer):
    ticker = serializers.CharField(max_length=20)
    market = serializers.CharField(max_length=8, default="VN", required=False)
    analysis_date = serializers.DateField(required=False)
    analysts = serializers.ListField(
        child=serializers.ChoiceField(choices=sorted(ALLOWED_ANALYSTS)),
        required=False,
        allow_empty=False,
    )
    model_profile_key = serializers.SlugField(max_length=60, required=False)

    def validate_ticker(self, value):
        ticker = value.strip().upper()
        if not TICKER_RE.match(ticker):
            raise serializers.ValidationError("Invalid VN ticker.")
        return ticker

    def validate_market(self, value):
        market = value.strip().upper()
        if market != "VN":
            raise serializers.ValidationError("Only VN market is supported.")
        return market

    def validate(self, attrs):
        attrs.setdefault("analysis_date", timezone.localdate())
        attrs.setdefault("analysts", ["market", "news", "fundamentals"])
        return attrs


class AnalysisRunSerializer(serializers.ModelSerializer):
    poll_url = serializers.SerializerMethodField()

    class Meta:
        model = AnalysisRun
        fields = [
            "id",
            "status",
            "ticker",
            "market",
            "model_profile_key",
            "model_tier",
            "analysis_date",
            "estimated_cost_usd",
            "error_code",
            "error_message",
            "created_at",
            "updated_at",
            "poll_url",
        ]

    def get_poll_url(self, obj):
        return f"/api/v1/ai/analyses/{obj.id}/"


class AnalysisEventSerializer(serializers.ModelSerializer):
    payload = serializers.SerializerMethodField()

    class Meta:
        model = AnalysisEvent
        fields = ["id", "event_type", "message", "progress", "payload", "created_at"]

    def get_payload(self, obj):
        return redact_sensitive_payload(obj.payload or {})


class AnalysisResultSerializer(serializers.ModelSerializer):
    run = AnalysisRunSerializer(source="analysis_run")

    class Meta:
        model = AnalysisResult
        fields = [
            "run",
            "final_decision",
            "decision_label",
            "confidence",
            "summary_markdown",
            "full_report_markdown",
            "report_sections",
            "data_sources",
            "created_at",
        ]


class AnalysisComparisonSerializer(serializers.ModelSerializer):
    analysis_run_id = serializers.UUIDField(source="analysis_run.id")
    ticker = serializers.CharField(source="analysis_run.ticker")
    analysis_date = serializers.DateField(source="analysis_run.analysis_date")
    estimated_cost_usd = serializers.DecimalField(
        source="analysis_run.estimated_cost_usd",
        max_digits=14,
        decimal_places=6,
    )

    class Meta:
        model = AnalysisResult
        fields = [
            "analysis_run_id",
            "ticker",
            "analysis_date",
            "decision_label",
            "summary_markdown",
            "report_sections",
            "data_sources",
            "estimated_cost_usd",
            "created_at",
        ]
