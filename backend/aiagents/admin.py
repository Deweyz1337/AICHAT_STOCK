import csv
from io import StringIO

from django.contrib import admin
from django.http import HttpResponse
from django.utils.html import format_html

from aiagents.entitlements import record_entitlement_audit
from aiagents.models import (
    AgentMemoryEntry,
    AiEntitlementAuditEvent,
    AiDisclaimerAcceptance,
    AiModelEntitlement,
    AiModelProfile,
    AnalysisEvent,
    AnalysisResult,
    AnalysisRun,
    AnalysisUsage,
    LlmModelPrice,
)


@admin.register(AiModelProfile)
class AiModelProfileAdmin(admin.ModelAdmin):
    list_display = [
        "key",
        "name",
        "tier",
        "llm_provider",
        "quick_think_llm",
        "deep_think_llm",
        "is_default",
        "is_active",
        "priority",
    ]
    list_filter = ["tier", "llm_provider", "is_default", "is_active"]
    search_fields = ["key", "name", "quick_think_llm", "deep_think_llm"]


@admin.register(AiModelEntitlement)
class AiModelEntitlementAdmin(admin.ModelAdmin):
    list_display = ["user", "model_profile", "is_active", "starts_at", "expires_at", "granted_by"]
    list_filter = ["is_active", "model_profile__tier", "model_profile"]
    search_fields = ["user__email", "user__username", "notes"]
    autocomplete_fields = ["user", "granted_by", "model_profile"]
    actions = ["export_entitlements_csv"]

    def has_delete_permission(self, request, obj=None):
        # Hard-delete CASCADE-wipes AiEntitlementAuditEvent. Revoke via is_active=False.
        return False

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if "notes" in form.base_fields:
            form.base_fields["notes"].help_text = (
                "Recommended when granting or changing access — why this user gets this profile."
            )
            form.base_fields["notes"].required = False
        if "is_active" in form.base_fields:
            form.base_fields["is_active"].help_text = (
                "Uncheck to revoke access. Rows cannot be deleted (preserves audit history)."
            )
        return form

    def save_model(self, request, obj, form, change):
        # Default actor on create when operator left granted_by empty.
        if not obj.granted_by_id and request.user.is_authenticated:
            obj.granted_by = request.user
        if not change and not (obj.notes or "").strip():
            messages.warning(
                request,
                "Entitlement saved without notes. Prefer documenting why access was granted.",
            )
        was_active = None
        if change and obj.pk:
            was_active = (
                AiModelEntitlement.objects.filter(pk=obj.pk)
                .values_list("is_active", flat=True)
                .first()
            )
        super().save_model(request, obj, form, change)
        if not change:
            event_type = AiEntitlementAuditEvent.EventType.GRANTED
        elif was_active and not obj.is_active:
            event_type = AiEntitlementAuditEvent.EventType.REVOKED
        else:
            event_type = AiEntitlementAuditEvent.EventType.UPDATED
        record_entitlement_audit(
            entitlement=obj,
            actor=request.user if request.user.is_authenticated else None,
            event_type=event_type,
            payload={
                "changed_fields": list(form.changed_data),
                "is_active": obj.is_active,
                "expires_at": None if obj.expires_at is None else obj.expires_at.isoformat(),
            },
        )

    @admin.action(description="Export selected entitlements as CSV")
    def export_entitlements_csv(self, request, queryset):
        buffer = StringIO()
        writer = csv.writer(buffer)
        writer.writerow(
            [
                "id",
                "user_email",
                "user_username",
                "model_profile_key",
                "tier",
                "is_active",
                "starts_at",
                "expires_at",
                "granted_by_email",
                "notes",
                "created_at",
            ]
        )
        qs = queryset.select_related("user", "model_profile", "granted_by")
        for ent in qs:
            writer.writerow(
                [
                    ent.pk,
                    getattr(ent.user, "email", ""),
                    getattr(ent.user, "username", ""),
                    getattr(ent.model_profile, "key", ""),
                    getattr(ent.model_profile, "tier", ""),
                    ent.is_active,
                    ent.starts_at.isoformat() if ent.starts_at else "",
                    ent.expires_at.isoformat() if ent.expires_at else "",
                    getattr(ent.granted_by, "email", "") if ent.granted_by_id else "",
                    (ent.notes or "").replace("\r\n", " ").replace("\n", " "),
                    ent.created_at.isoformat() if ent.created_at else "",
                ]
            )
        response = HttpResponse(buffer.getvalue(), content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="entitlements_export.csv"'
        return response


@admin.register(AiEntitlementAuditEvent)
class AiEntitlementAuditEventAdmin(admin.ModelAdmin):
    list_display = ["entitlement", "actor", "event_type", "created_at"]
    list_filter = ["event_type", "created_at"]
    search_fields = ["entitlement__user__email", "actor__email"]
    readonly_fields = ["entitlement", "actor", "event_type", "payload", "created_at"]


class AnalysisEventInline(admin.TabularInline):
    model = AnalysisEvent
    extra = 0
    readonly_fields = ["event_type", "message", "progress", "payload", "created_at"]


class AnalysisUsageInline(admin.TabularInline):
    model = AnalysisUsage
    extra = 0
    readonly_fields = [
        "provider",
        "model",
        "agent_name",
        "input_tokens",
        "output_tokens",
        "cost_usd",
        "source",
        "created_at",
    ]


class AnalysisRunFailedFilter(admin.SimpleListFilter):
    """Quick filter for failed runs (and optional recent window)."""

    title = "Failure focus"
    parameter_name = "failure_focus"

    def lookups(self, request, model_admin):
        return (
            ("failed", "Failed only"),
            ("failed_24h", "Failed (last 24h)"),
            ("stuck", "Stuck (queued/running)"),
            ("stuck_1h", "Stuck > 1h"),
        )

    def queryset(self, request, queryset):
        now = timezone.now()
        value = self.value()
        if value == "failed":
            return queryset.filter(status=AnalysisRun.Status.FAILED)
        if value == "failed_24h":
            return queryset.filter(
                status=AnalysisRun.Status.FAILED,
                created_at__gte=now - timedelta(hours=24),
            )
        if value == "stuck":
            return queryset.filter(
                status__in=[AnalysisRun.Status.QUEUED, AnalysisRun.Status.RUNNING]
            )
        if value == "stuck_1h":
            return queryset.filter(
                status__in=[AnalysisRun.Status.QUEUED, AnalysisRun.Status.RUNNING],
                updated_at__lt=now - timedelta(hours=1),
            )
        return queryset


@admin.register(AnalysisRun)
class AnalysisRunAdmin(admin.ModelAdmin):
    """
    Debug surface for analysis runs.

    Lifecycle (status) is not form-editable — only the superuser soft-cancel
    action may set status=cancelled. Snapshots are truncated readonly previews
    (no full writable JSON control-plane). Soft-cancel does not kill Celery
    workers; a live worker may still complete/fail after cancel (UI state only).
    """

    list_display = [
        "id",
        "ticker",
        "market",
        "user",
        "status",
        "error_code",
        "error_message_short",
        "task_id_display",
        "estimated_cost_usd",
        "created_at",
    ]
    list_filter = ["status", AnalysisRunFailedFilter, "market", "model_tier", "created_at"]
    search_fields = ["id", "ticker", "user__email", "error_code", "error_message", "task_id"]
    # Explicit whitelist — never dump full snapshot JSON as editable fields.
    fields = [
        "id",
        "tenant_key",
        "user",
        "ticker",
        "market",
        "model_profile_key",
        "model_tier",
        "analysis_date",
        "status",
        "task_id",
        "output_language",
        "estimated_cost_usd",
        "disclaimer_version",
        "error_code",
        "error_message",
        "started_at",
        "completed_at",
        "created_at",
        "updated_at",
        "config_snapshot_preview",
        "data_sources_preview",
        "market_rules_snapshot_preview",
    ]
    readonly_fields = fields
    inlines = [AnalysisEventInline, AnalysisUsageInline]
    actions = ["cancel_stuck_runs"]
    date_hierarchy = "created_at"

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not request.user.is_superuser:
            actions.pop("cancel_stuck_runs", None)
        return actions

    def has_add_permission(self, request):
        # Runs are created by the product/worker pipeline, not admin hand-entry.
        return False

    @admin.display(description="Error message")
    def error_message_short(self, obj):
        text = (obj.error_message or "").strip()
        if not text:
            return ""
        if len(text) > 80:
            return text[:80] + "…"
        return text

    @admin.display(description="Task ID")
    def task_id_display(self, obj):
        tid = (obj.task_id or "").strip()
        if not tid:
            return "—"
        # Soft-cancel only; Celery inspect/revoke is intentionally not wired.
        return format_html(
            '<code title="Celery task id — soft-cancel does not kill the worker">{}</code>',
            tid,
        )

    @admin.display(description="Config snapshot (truncated)")
    def config_snapshot_preview(self, obj):
        return _json_preview(obj.config_snapshot)

    @admin.display(description="Data sources (truncated)")
    def data_sources_preview(self, obj):
        return _json_preview(obj.data_sources)

    @admin.display(description="Market rules snapshot (truncated)")
    def market_rules_snapshot_preview(self, obj):
        return _json_preview(obj.market_rules_snapshot)

    @admin.action(description="Cancel stuck runs (queued/running → cancelled)")
    def cancel_stuck_runs(self, request, queryset):
        """
        Soft-cancel stuck runs. Superuser only.

        Does not kill Celery workers. A live worker may still complete/fail the
        run after this and overwrite status — treat as UI/state cancel only.
        """
        if not request.user.is_superuser:
            self.message_user(
                request,
                "Only superusers can cancel stuck analysis runs.",
                level=messages.ERROR,
            )
            return

        stuck = queryset.filter(
            status__in=[AnalysisRun.Status.QUEUED, AnalysisRun.Status.RUNNING]
        )
        now = timezone.now()
        msg = (
            "Cancelled by admin soft-cancel "
            f"(actor={request.user.email or request.user.pk}). "
            "Worker task was not force-killed; cancel is UI/state only."
        )
        updated = 0
        for run in stuck:
            run.status = AnalysisRun.Status.CANCELLED
            # Always mark admin_cancelled so ops can filter reliably.
            run.error_code = "admin_cancelled"
            if not (run.error_message or "").strip():
                run.error_message = msg[:500]
            else:
                note = f" | {msg}"
                combined = (run.error_message + note)[:500]
                run.error_message = combined
            run.completed_at = run.completed_at or now
            run.save(
                update_fields=[
                    "status",
                    "error_code",
                    "error_message",
                    "completed_at",
                    "updated_at",
                ]
            )
            updated += 1

        skipped = queryset.count() - updated
        text = (
            f"Soft-cancelled {updated} stuck run(s). "
            "Note: Celery worker was not killed; a live task may still finish and overwrite status."
        )
        if skipped:
            text += f" Skipped {skipped} non-queued/running row(s)."
        self.message_user(request, text, level=messages.SUCCESS)


@admin.register(AnalysisResult)
class AnalysisResultAdmin(admin.ModelAdmin):
    list_display = ["analysis_run", "decision_label", "confidence", "created_at"]
    search_fields = ["analysis_run__id", "analysis_run__ticker", "decision_label"]
    readonly_fields = ["created_at"]


@admin.register(AnalysisUsage)
class AnalysisUsageAdmin(admin.ModelAdmin):
    list_display = [
        "analysis_run",
        "provider",
        "model",
        "agent_name",
        "input_tokens",
        "output_tokens",
        "cost_usd",
        "source",
        "created_at",
    ]
    list_filter = ["provider", "source", "created_at"]
    search_fields = ["analysis_run__id", "model", "agent_name"]


@admin.register(LlmModelPrice)
class LlmModelPriceAdmin(admin.ModelAdmin):
    """
    Token pricing used by AI costing (analysis + chat usage cost_usd).
    Changing prices affects future cost estimates; historical rows keep pricing_snapshot.
    """

    list_display = [
        "provider",
        "model",
        "input_usd_per_1m_tokens",
        "output_usd_per_1m_tokens",
        "effective_from",
        "effective_to",
        "currency",
        "is_active",
    ]
    list_filter = ["provider", "is_active", "currency", "effective_from"]
    search_fields = ["provider", "model", "source_note"]
    ordering = ["-effective_from", "provider", "model"]
    fieldsets = (
        (
            "Model identity",
            {
                "fields": ("provider", "model", "currency", "is_active"),
                "description": (
                    "These rates feed AI cost calculation (analysis + chat). "
                    "Keep provider/model keys aligned with runtime LLM identifiers."
                ),
            },
        ),
        (
            "Rates (USD per 1M tokens)",
            {
                "fields": ("input_usd_per_1m_tokens", "output_usd_per_1m_tokens"),
                "description": (
                    "Used when costing new usage rows. Does not rewrite historical "
                    "cost_usd; check pricing_snapshot on usage rows for past rates."
                ),
            },
        ),
        (
            "Validity window",
            {
                "fields": ("effective_from", "effective_to", "source_note"),
            },
        ),
        (
            "Meta",
            {
                "fields": ("created_at",),
            },
        ),
    )
    readonly_fields = ["created_at"]


admin.site.register(AiDisclaimerAcceptance)
admin.site.register(AgentMemoryEntry)
