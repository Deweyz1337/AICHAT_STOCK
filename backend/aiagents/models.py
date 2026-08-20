import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


def tenant_key_for_user(user) -> str:
    return f"user:{user.pk}"


class AiModelProfile(models.Model):
    class Tier(models.TextChoices):
        LOW = "low", "Low"
        PREMIUM = "premium", "Premium"

    key = models.SlugField(max_length=60, unique=True)
    name = models.CharField(max_length=120)
    tier = models.CharField(max_length=20, choices=Tier.choices, default=Tier.LOW, db_index=True)
    llm_provider = models.CharField(max_length=40, default="openai_compatible")
    backend_url = models.URLField(max_length=500, blank=True, default="")
    quick_think_llm = models.CharField(max_length=120)
    deep_think_llm = models.CharField(max_length=120)
    temperature = models.CharField(max_length=20, blank=True, default="")
    max_debate_rounds = models.PositiveSmallIntegerField(default=1)
    max_risk_discuss_rounds = models.PositiveSmallIntegerField(default=1)
    max_recur_limit = models.PositiveSmallIntegerField(default=80)
    daily_run_limit = models.PositiveIntegerField(default=3)
    monthly_run_limit = models.PositiveIntegerField(default=30)
    concurrent_run_limit = models.PositiveSmallIntegerField(default=1)
    requires_verified_email = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)
    priority = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ai_model_profiles"
        ordering = ["-priority", "key"]
        indexes = [
            models.Index(fields=["tier", "is_active"]),
            models.Index(fields=["is_default", "is_active"]),
        ]
    def __str__(self) -> str:
        return f"{self.name} ({self.tier})"


class AiModelEntitlement(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_model_entitlements")
    model_profile = models.ForeignKey(AiModelProfile, on_delete=models.PROTECT, related_name="entitlements")
    is_active = models.BooleanField(default=True)
    starts_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="granted_ai_model_entitlements",
    )
    notes = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ai_model_entitlements"
        indexes = [
            models.Index(fields=["user", "is_active"]),
            models.Index(fields=["starts_at", "expires_at"]),
        ]

    def is_current(self, at=None) -> bool:
        now = at or timezone.now()
        if not self.is_active:
            return False
        if self.starts_at and self.starts_at > now:
            return False
        if self.expires_at and self.expires_at <= now:
            return False
        return self.model_profile.is_active


class AiEntitlementAuditEvent(models.Model):
    class EventType(models.TextChoices):
        GRANTED = "granted", "Granted"
        UPDATED = "updated", "Updated"
        REVOKED = "revoked", "Revoked"
        EXPIRED = "expired", "Expired"

    entitlement = models.ForeignKey(
        AiModelEntitlement,
        on_delete=models.CASCADE,
        related_name="audit_events",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ai_entitlement_audit_events",
    )
    event_type = models.CharField(max_length=30, choices=EventType.choices)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_entitlement_audit_events"
        indexes = [
            models.Index(fields=["entitlement", "created_at"]),
            models.Index(fields=["actor", "created_at"]),
            models.Index(fields=["event_type", "created_at"]),
        ]
class AnalysisRun(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant_key = models.CharField(max_length=64, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ai_analysis_runs",
        null=True,
        blank=True,
    )
    ticker = models.CharField(max_length=20, db_index=True)
    market = models.CharField(max_length=8, default="VN", db_index=True)
    model_profile_key = models.CharField(max_length=60, default="low", db_index=True)
    model_tier = models.CharField(max_length=20, default="low", db_index=True)
    analysis_date = models.DateField(db_index=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUED, db_index=True)
    task_id = models.CharField(max_length=120, blank=True, default="")
    output_language = models.CharField(max_length=40, default="Vietnamese")
    config_snapshot = models.JSONField(default=dict, blank=True)
    data_sources = models.JSONField(default=dict, blank=True)
    market_rules_snapshot = models.JSONField(default=dict, blank=True)
    estimated_cost_usd = models.DecimalField(max_digits=14, decimal_places=6, null=True, blank=True)
    disclaimer_version = models.CharField(max_length=80)
    error_code = models.CharField(max_length=60, blank=True, default="")
    error_message = models.CharField(max_length=500, blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ai_analysis_runs"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant_key", "ticker", "-created_at"]),
            models.Index(fields=["user", "status", "-created_at"]),
            models.Index(fields=["status", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.ticker} {self.analysis_date} {self.status}"


class AnalysisEvent(models.Model):
    analysis_run = models.ForeignKey(AnalysisRun, on_delete=models.CASCADE, related_name="events")
    event_type = models.CharField(max_length=40)
    message = models.CharField(max_length=500)
    progress = models.PositiveSmallIntegerField(default=0)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_analysis_events"
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["analysis_run", "created_at"])]


class AnalysisResult(models.Model):
    analysis_run = models.OneToOneField(AnalysisRun, on_delete=models.CASCADE, related_name="result")
    final_decision = models.TextField()
    decision_label = models.CharField(max_length=30, blank=True, default="")
    confidence = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    summary_markdown = models.TextField(blank=True, default="")
    full_report_markdown = models.TextField(blank=True, default="")
    report_sections = models.JSONField(default=dict, blank=True)
    final_state = models.JSONField(default=dict, blank=True)
    data_sources = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_analysis_results"


class AnalysisUsage(models.Model):
    class Source(models.TextChoices):
        PROVIDER = "provider", "Provider"
        CALLBACK = "callback", "Callback"
        ESTIMATED = "estimated", "Estimated"
        MANUAL = "manual", "Manual"

    analysis_run = models.ForeignKey(AnalysisRun, on_delete=models.CASCADE, related_name="usage_rows")
    provider = models.CharField(max_length=40)
    model = models.CharField(max_length=120)
    agent_name = models.CharField(max_length=80, blank=True, default="")
    input_tokens = models.IntegerField(null=True, blank=True)
    output_tokens = models.IntegerField(null=True, blank=True)
    latency_ms = models.IntegerField(null=True, blank=True)
    cost_usd = models.DecimalField(max_digits=14, decimal_places=6, null=True, blank=True)
    source = models.CharField(max_length=30, choices=Source.choices, default=Source.CALLBACK)
    pricing_snapshot = models.JSONField(default=dict, blank=True)
    raw_usage_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_analysis_usage"
        indexes = [
            models.Index(fields=["analysis_run", "created_at"]),
            models.Index(fields=["provider", "model", "created_at"]),
        ]


class LlmModelPrice(models.Model):
    provider = models.CharField(max_length=40)
    model = models.CharField(max_length=120)
    input_usd_per_1m_tokens = models.DecimalField(max_digits=14, decimal_places=6)
    output_usd_per_1m_tokens = models.DecimalField(max_digits=14, decimal_places=6)
    effective_from = models.DateField(default=timezone.localdate)
    effective_to = models.DateField(null=True, blank=True)
    currency = models.CharField(max_length=8, default="USD")
    source_note = models.CharField(max_length=255, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_llm_model_prices"
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "model", "effective_from"],
                name="uniq_ai_llm_model_price_effective_date",
            )
        ]
        indexes = [models.Index(fields=["provider", "model", "is_active"])]


class AnalysisNewsItem(models.Model):
    analysis_run = models.ForeignKey(AnalysisRun, on_delete=models.CASCADE, related_name="news_items")
    ticker = models.CharField(max_length=20, db_index=True)
    title = models.CharField(max_length=500)
    source_name = models.CharField(max_length=160, blank=True, default="")
    url = models.URLField(max_length=1000, blank=True, default="")
    published_at = models.DateTimeField(null=True, blank=True)
    language = models.CharField(max_length=16, default="vi")
    summary = models.TextField(blank=True, default="")
    matched_terms = models.JSONField(default=list, blank=True)
    relevance_score = models.DecimalField(max_digits=5, decimal_places=4, null=True, blank=True)
    source_quality = models.CharField(max_length=40, blank=True, default="")
    is_stale = models.BooleanField(default=False)
    stale_reason = models.CharField(max_length=255, blank=True, default="")
    raw_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_analysis_news_items"
        indexes = [
            models.Index(fields=["analysis_run", "published_at"]),
            models.Index(fields=["ticker", "published_at"]),
        ]


class AnalysisDisclaimerAcceptance(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ai_disclaimer_acceptances",
        null=True,
        blank=True,
    )
    tenant_key = models.CharField(max_length=80, db_index=True, default="")
    version = models.CharField(max_length=80)
    accepted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_disclaimer_acceptances"
        constraints = [
            models.UniqueConstraint(fields=["tenant_key", "version"], name="uniq_ai_disclaimer_acceptance_tenant")
        ]

    def save(self, *args, **kwargs):
        if not self.tenant_key and self.user_id:
            self.tenant_key = tenant_key_for_user(self.user)
        super().save(*args, **kwargs)


# Product-neutral name for new code. Keep the registered Django model name
# stable so existing ContentType rows, permission codenames, fixtures, and
# Django Admin URLs remain backward compatible.
AiDisclaimerAcceptance = AnalysisDisclaimerAcceptance


class AgentMemoryEntry(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RESOLVED = "resolved", "Resolved"

    tenant_key = models.CharField(max_length=64, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_memory_entries")
    ticker = models.CharField(max_length=20, db_index=True)
    trade_date = models.DateField(db_index=True)
    rating = models.CharField(max_length=30, blank=True, default="")
    decision = models.TextField(blank=True, default="")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    raw_return = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    alpha_return = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    holding_days = models.IntegerField(null=True, blank=True)
    reflection = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "ai_agent_memory_entries"
        constraints = [
            models.UniqueConstraint(
                fields=["tenant_key", "user", "ticker", "trade_date"],
                name="uniq_ai_agent_memory_entry_per_user_date",
            )
        ]
