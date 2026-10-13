from __future__ import annotations

import uuid

from django.db import models


class ChatConversation(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ARCHIVED = "archived", "Archived"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant_key = models.CharField(max_length=64, db_index=True)
    principal_id = models.CharField(max_length=128, db_index=True)
    title = models.CharField(max_length=200, blank=True, default="")
    locale = models.CharField(max_length=12, default="vi")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ai_chat_conversations_v2"
        indexes = [
            models.Index(fields=["tenant_key", "principal_id", "-updated_at"], name="ai_chat_v2_conv_owner_idx"),
        ]


class ChatTurn(models.Model):
    """Durable turn state; the source of truth for reconnect/cancel/idempotency."""

    class Status(models.TextChoices):
        ADMITTED = "admitted", "Admitted"
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        CANCEL_REQUESTED = "cancel_requested", "Cancel requested"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant_key = models.CharField(max_length=64, db_index=True)
    principal_id = models.CharField(max_length=128, db_index=True)
    conversation = models.ForeignKey(ChatConversation, on_delete=models.CASCADE, related_name="turns")
    idempotency_key = models.CharField(max_length=160)
    input_text = models.TextField()
    request_payload = models.JSONField(default=dict, blank=True)
    capability = models.CharField(max_length=80, default="unknown")
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.ADMITTED, db_index=True)
    answer_text = models.TextField(blank=True, default="")
    answer_payload = models.JSONField(default=dict, blank=True)
    error_code = models.CharField(max_length=64, blank=True, default="")
    error_message = models.CharField(max_length=500, blank=True, default="")
    sequence = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "ai_chat_turns_v2"
        constraints = [
            models.UniqueConstraint(
                fields=["tenant_key", "principal_id", "idempotency_key"],
                name="uniq_ai_chat_v2_idempotency",
            )
        ]
        indexes = [
            models.Index(fields=["tenant_key", "principal_id", "-created_at"], name="ai_chat_v2_turn_owner_idx"),
        ]


class ChatEvent(models.Model):
    """Append-only public event ledger for SSE replay/reconciliation."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    turn = models.ForeignKey(ChatTurn, on_delete=models.CASCADE, related_name="events")
    sequence = models.PositiveIntegerField()
    event_type = models.CharField(max_length=32)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_chat_events_v2"
        constraints = [
            models.UniqueConstraint(fields=["turn", "sequence"], name="uniq_ai_chat_v2_event_sequence"),
        ]
        ordering = ["sequence"]


class ComplexChatRun(models.Model):
    """Fenced execution for one ordinary Chat answer, without a report product."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    turn = models.OneToOneField(ChatTurn, on_delete=models.CASCADE, related_name="complex_run")
    request_hash = models.CharField(max_length=64)
    policy_version = models.CharField(max_length=64, default="complex-chat/v1")
    state = models.CharField(max_length=24, default="queued", db_index=True)
    lease_epoch = models.PositiveBigIntegerField(default=0)
    lease_until = models.DateTimeField(null=True, blank=True)
    cancellation_epoch = models.PositiveBigIntegerField(default=0)
    queue_deadline = models.DateTimeField()
    execution_deadline = models.DateTimeField(null=True, blank=True)
    model_dispatched = models.BooleanField(default=False)
    source_calls = models.PositiveIntegerField(default=0)
    model_usage = models.JSONField(default=dict, blank=True)
    cost_status = models.CharField(max_length=16, default="not_sent")
    answer_hash = models.CharField(max_length=64, blank=True, default="")
    error_code = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ai_chat_complex_runs_v1"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(state__in=["queued", "running", "completed", "failed", "cancelled", "expired"]),
                name="ai_chat_complex_valid_state",
            ),
            models.CheckConstraint(
                condition=models.Q(cost_status__in=["not_sent", "unknown", "confirmed"]),
                name="ai_chat_complex_valid_cost",
            ),
        ]


class ChatEvidence(models.Model):
    """Evidence receipts admitted to a turn before publication."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    turn = models.ForeignKey(ChatTurn, on_delete=models.CASCADE, related_name="evidence")
    evidence_id = models.CharField(max_length=160)
    source_type = models.CharField(max_length=48)
    source_ref = models.CharField(max_length=500)
    claim_scope = models.CharField(max_length=160, blank=True, default="")
    metadata = models.JSONField(default=dict, blank=True)
    accepted = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_chat_evidence_v2"
        constraints = [
            models.UniqueConstraint(fields=["turn", "evidence_id"], name="uniq_ai_chat_v2_evidence_id"),
        ]


class ChatUsageLedger(models.Model):
    """Append-only reserve/settle/refund ledger; unknown cost is never coerced to zero."""

    class EntryType(models.TextChoices):
        RESERVE = "reserve", "Reserve"
        SETTLE = "settle", "Settle"
        REFUND = "refund", "Refund"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    turn = models.ForeignKey(ChatTurn, on_delete=models.CASCADE, related_name="usage_entries")
    entry_type = models.CharField(max_length=16, choices=EntryType.choices)
    capability = models.CharField(max_length=80)
    llm_calls = models.PositiveIntegerField(default=0)
    tool_calls = models.PositiveIntegerField(default=0)
    input_tokens = models.PositiveIntegerField(null=True, blank=True)
    output_tokens = models.PositiveIntegerField(null=True, blank=True)
    cost_usd = models.DecimalField(max_digits=14, decimal_places=6, null=True, blank=True)
    pricing_snapshot = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_chat_usage_ledger_v2"
        constraints = [
            models.UniqueConstraint(fields=["turn", "entry_type"], name="uniq_ai_chat_v2_usage_entry"),
        ]


class LocalStructuredFinancialFact(models.Model):
    """Governed R1 projection built only from eligible R2 typed cells.

    This is intentionally a projection, not a second copy of the source
    document.  Every value keeps an immutable pointer to its R2 version,
    chunk, table and cell so an R1 answer can always be audited against the
    published evidence that produced it.
    """

    id = models.BigAutoField(primary_key=True)
    tenant_key = models.CharField(max_length=64, default="public", db_index=True)
    corpus_id = models.CharField(max_length=96, db_index=True)
    ticker = models.CharField(max_length=16, db_index=True)
    metric_key = models.CharField(max_length=80, db_index=True)
    period_end = models.DateField(db_index=True)
    document_period_end = models.DateField(db_index=True)
    value = models.DecimalField(max_digits=48, decimal_places=12)
    unit = models.CharField(max_length=32, blank=True, default="")
    currency = models.CharField(max_length=12, blank=True, default="")
    consolidated = models.BooleanField()
    report_type = models.CharField(max_length=64)
    table_family = models.CharField(max_length=64)
    row_label = models.CharField(max_length=500)
    column_label = models.CharField(max_length=500, blank=True, default="")
    position = models.CharField(max_length=24, blank=True, default="")
    confidence = models.DecimalField(max_digits=5, decimal_places=4)
    document_version_id = models.CharField(max_length=71)
    chunk_id = models.CharField(max_length=64)
    table_id = models.CharField(max_length=64)
    cell_id = models.CharField(max_length=64)
    source_uri = models.CharField(max_length=1000)
    source_file = models.CharField(max_length=260)
    source_locator = models.CharField(max_length=1000, blank=True, default="")
    source_sha256 = models.CharField(max_length=64)
    page_start = models.PositiveIntegerField(null=True, blank=True)
    page_end = models.PositiveIntegerField(null=True, blank=True)
    projection_version = models.CharField(max_length=48, default="local-r1-projection/v1")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ai_chat_local_structured_financial_facts"
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "tenant_key",
                    "corpus_id",
                    "document_version_id",
                    "chunk_id",
                    "cell_id",
                    "metric_key",
                ],
                name="uniq_ai_chat_local_r1_source_cell",
            )
        ]
        indexes = [
            models.Index(
                fields=["tenant_key", "corpus_id", "ticker", "metric_key", "-period_end"],
                name="ai_chat_local_r1_lookup_idx",
            ),
            models.Index(
                fields=["document_version_id", "chunk_id"],
                name="ai_chat_local_r1_source_idx",
            ),
        ]
