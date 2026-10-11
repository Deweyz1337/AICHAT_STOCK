"""Additive research tables. Only the isolated research settings register this app."""

import uuid

from django.db import models
from django.db.models import Q


class ResearchOwner(models.Model):
    tenant_id = models.CharField(max_length=128)
    principal_id = models.CharField(max_length=128)
    authorization_epoch = models.PositiveBigIntegerField(default=0)
    policy_epoch = models.PositiveBigIntegerField(default=0)
    allowed = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["tenant_id", "principal_id"], name="r4_unique_owner")]


class ResearchProviderGate(models.Model):
    provider_key = models.CharField(max_length=64, primary_key=True)
    blocked = models.BooleanField(default=False)
    reason_code = models.CharField(max_length=48, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)


class ResearchPreparation(models.Model):
    """Source-only package. Never represented as a completed research run."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(ResearchOwner, on_delete=models.PROTECT)
    idempotency_key = models.CharField(max_length=128)
    request_hash = models.CharField(max_length=64)
    manifest = models.JSONField()
    content_hash = models.CharField(max_length=64)
    prepared_at = models.DateTimeField()
    expires_at = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner", "idempotency_key"], name="r4_unique_preparation_key"),
                       models.CheckConstraint(condition=Q(expires_at__gt=models.F("prepared_at")), name="r4_preparation_lifetime")]
        indexes = [models.Index(fields=["owner", "prepared_at", "id"], name="r4_preparation_history")]


class ChatResearchRun(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(ResearchOwner, on_delete=models.PROTECT)
    branch = models.CharField(max_length=16, default="research", editable=False)
    idempotency_key = models.CharField(max_length=128)
    request_hash = models.CharField(max_length=64)
    request_payload = models.JSONField()
    plan_payload = models.JSONField()
    plan_version = models.PositiveIntegerField()
    state = models.CharField(max_length=24, default="queued")
    answer_state = models.CharField(max_length=16, null=True)
    cancellation_epoch = models.PositiveBigIntegerField(default=0)
    cancel_requested = models.BooleanField(default=False)
    lease_epoch = models.PositiveBigIntegerField(default=0)
    lease_until = models.DateTimeField(null=True)
    lease_authorization_epoch = models.PositiveBigIntegerField(default=0)
    lease_policy_epoch = models.PositiveBigIntegerField(default=0)
    usage = models.JSONField(default=dict)
    attempt_set_closed = models.BooleanField(default=False)
    recovery_count = models.PositiveIntegerField(default=0)
    error_code = models.CharField(max_length=64, blank=True)
    event_sequence = models.PositiveBigIntegerField(default=0)
    deadline = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "branch", "idempotency_key"], name="r4_unique_request_key"),
            models.CheckConstraint(condition=Q(branch="research"), name="r4_research_branch"),
            models.CheckConstraint(condition=Q(plan_version__gte=1), name="r4_positive_plan"),
            models.CheckConstraint(condition=Q(state__in=["accepted", "budget_reserved", "queued", "running", "validating",
                                                        "publishing", "completed", "failed", "cancelled", "expired"]),
                                   name="r4_valid_state"),
            models.CheckConstraint(condition=(Q(state="completed", answer_state__isnull=False, answer_state__in=["full", "partial", "insufficient"])
                                              | (~Q(state="completed") & Q(answer_state__isnull=True))),
                                   name="r4_completion_answer"),
        ]
        indexes = [models.Index(fields=["owner", "state"], name="r4_owner_state"),
                   models.Index(fields=["state", "lease_until"], name="r4_recovery_scan")]


class ResearchReservation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run = models.OneToOneField(ChatResearchRun, on_delete=models.PROTECT, related_name="reservation")
    amount = models.DecimalField(max_digits=19, decimal_places=6)
    currency = models.CharField(max_length=32, default="internal_credit")
    policy_version = models.CharField(max_length=64, default="r4-internal-credit-simulation/v1")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0, amount__lte=1000000000000), name="r4_reserve_bounds")]


class ResearchStepAttempt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run = models.ForeignKey(ChatResearchRun, on_delete=models.PROTECT, related_name="attempts")
    step_id = models.CharField(max_length=128)
    ordinal = models.PositiveIntegerField()
    lease_epoch = models.PositiveBigIntegerField()
    state = models.CharField(max_length=16, default="prepared")
    allowance = models.DecimalField(max_digits=19, decimal_places=6)
    cost_outcome = models.CharField(max_length=16, default="unknown")
    actual_cost = models.DecimalField(max_digits=19, decimal_places=6, null=True)
    allocated_usage = models.JSONField()
    actual_usage = models.JSONField(null=True)
    provider_receipt = models.JSONField(null=True)
    output_payload = models.JSONField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["run", "step_id", "ordinal"], name="r4_unique_step_attempt"),
            models.CheckConstraint(condition=Q(ordinal__gte=1, lease_epoch__gte=1), name="r4_positive_attempt"),
            models.CheckConstraint(condition=Q(allowance__gt=0, allowance__lte=1000000000000), name="r4_attempt_allowance"),
            models.CheckConstraint(condition=(Q(cost_outcome="not_sent", actual_cost__isnull=False, actual_cost=0)
                | Q(cost_outcome="confirmed", actual_cost__isnull=False, actual_cost__gte=0, actual_cost__lte=models.F("allowance"))
                | Q(cost_outcome__in=["unknown", "in_flight"], actual_cost__isnull=True)), name="r4_cost_resolution"),
            models.UniqueConstraint(fields=["run", "step_id"], condition=Q(state__in=["prepared", "in_flight"]),
                                    name="r4_one_active_step"),
        ]


class ResearchCheckpoint(models.Model):
    run = models.ForeignKey(ChatResearchRun, on_delete=models.PROTECT, related_name="checkpoints")
    sequence = models.PositiveIntegerField()
    lease_epoch = models.PositiveBigIntegerField()
    payload = models.JSONField()
    evidence_payload = models.JSONField(default=list)
    output_payload = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "sequence"], name="r4_unique_checkpoint")]


class ResearchOutbox(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run = models.ForeignKey(ChatResearchRun, on_delete=models.PROTECT, related_name="outbox")
    generation = models.PositiveIntegerField(default=0)
    deliveries = models.PositiveIntegerField(default=0)
    delivered_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "generation"], name="r4_unique_dispatch")]


class ResearchEvent(models.Model):
    run = models.ForeignKey(ChatResearchRun, on_delete=models.PROTECT, related_name="events")
    sequence = models.PositiveBigIntegerField()
    event_type = models.CharField(max_length=32)
    payload = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "sequence"], name="r4_unique_event")]
        ordering = ["sequence"]


class ResearchUsage(models.Model):
    attempt = models.OneToOneField(ResearchStepAttempt, on_delete=models.PROTECT, related_name="usage_receipt")
    payload = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)


class PublishedResearchArtifact(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run = models.OneToOneField(ChatResearchRun, on_delete=models.PROTECT, related_name="artifact")
    content_hash = models.CharField(max_length=64)
    manifest = models.JSONField()
    rendered_text = models.TextField()
    fixture = models.BooleanField()
    revoked = models.BooleanField(default=False)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)


class ResearchSettlement(models.Model):
    reservation = models.OneToOneField(ResearchReservation, on_delete=models.PROTECT, related_name="settlement")
    confirmed_charge = models.DecimalField(max_digits=19, decimal_places=6)
    refunded_amount = models.DecimalField(max_digits=19, decimal_places=6)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(confirmed_charge__gte=0, refunded_amount__gte=0),
                                              name="r4_nonnegative_settlement")]
