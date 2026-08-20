import csv
from datetime import timedelta
from io import StringIO

from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef, Q
from django.http import HttpResponse
from django.utils import timezone

from aiagents.entitlements import get_current_entitlement, record_entitlement_audit
from aiagents.models import AiEntitlementAuditEvent, AiModelEntitlement, AiModelProfile

from .models import OTPCode, SocialAccount

User = get_user_model()

PREMIUM_GRANT_DAYS = 30


def _resolve_premium_profile():
    """Active premium profile preferred by priority (same spirit as entitlements helpers)."""
    return (
        AiModelProfile.objects.filter(
            tier=AiModelProfile.Tier.PREMIUM,
            is_active=True,
        )
        .order_by("-priority", "key")
        .first()
    )


def _entitlement_sort_key(ent):
    """Match get_current_entitlement order_by: -model_profile.priority, -created_at."""
    profile = getattr(ent, "model_profile", None)
    priority = getattr(profile, "priority", 0) or 0
    created = ent.created_at.timestamp() if ent.created_at else 0
    return (-priority, -created)


def _active_entitlement_from_prefetched(user, now=None):
    """
    Resolve current entitlement using prefetched `ai_model_entitlements` when present.

    Stages must match ``get_current_entitlement`` exactly:
      1. active + active profile + started + never-expiring (expires_at IS NULL)
      2. active + active profile + started + expires_at > now
      3. active premium (any profile active flag) + never-expiring
      4. active premium (any profile active flag) + expires_at > now
    Within each stage: highest profile priority, then newest created_at.
    """
    now = now or timezone.now()
    cache = getattr(user, "_prefetched_objects_cache", None)
    if not cache or "ai_model_entitlements" not in cache:
        return None, False  # (entitlement, used_prefetch)

    ents = list(user.ai_model_entitlements.all())

    def _started(ent):
        return not ent.starts_at or ent.starts_at <= now

    def _never_expires(ent):
        return ent.expires_at is None

    def _still_valid_expiry(ent):
        # Product filter is expires_at__gt=now (strict); equality is not current.
        return ent.expires_at is not None and ent.expires_at > now

    def _pick(predicate):
        matched = [e for e in ents if predicate(e)]
        if not matched:
            return None
        matched.sort(key=_entitlement_sort_key)
        return matched[0]

    # Stage 1–2: active profile required (any tier).
    current = _pick(
        lambda e: (
            e.is_active
            and getattr(e, "model_profile", None) is not None
            and e.model_profile.is_active
            and _started(e)
            and _never_expires(e)
        )
    ) or _pick(
        lambda e: (
            e.is_active
            and getattr(e, "model_profile", None) is not None
            and e.model_profile.is_active
            and _started(e)
            and _still_valid_expiry(e)
        )
    )
    if current:
        return current, True

    # Stage 3–4: premium fallback even if model_profile.is_active is False.
    current = _pick(
        lambda e: (
            e.is_active
            and getattr(e, "model_profile", None) is not None
            and e.model_profile.tier == AiModelProfile.Tier.PREMIUM
            and _started(e)
            and _never_expires(e)
        )
    ) or _pick(
        lambda e: (
            e.is_active
            and getattr(e, "model_profile", None) is not None
            and e.model_profile.tier == AiModelProfile.Tier.PREMIUM
            and _started(e)
            and _still_valid_expiry(e)
        )
    )
    return current, True


class PremiumActiveFilter(admin.SimpleListFilter):
    title = "Premium active"
    parameter_name = "premium_active"

    def lookups(self, request, model_admin):
        return (
            ("yes", "Premium active"),
            ("no", "No active Premium"),
        )

    def queryset(self, request, queryset):
        now = timezone.now()
        premium_qs = AiModelEntitlement.objects.filter(
            user_id=OuterRef("pk"),
            is_active=True,
            model_profile__is_active=True,
            model_profile__tier=AiModelProfile.Tier.PREMIUM,
            starts_at__lte=now,
        ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
        annotated = queryset.annotate(_has_premium=Exists(premium_qs))
        if self.value() == "yes":
            return annotated.filter(_has_premium=True)
        if self.value() == "no":
            return annotated.filter(_has_premium=False)
        return queryset


class EmailVerifiedFilter(admin.SimpleListFilter):
    title = "Email verified"
    parameter_name = "email_verified"

    def lookups(self, request, model_admin):
        return (
            ("yes", "Verified"),
            ("no", "Unverified"),
        )

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(email_verified_at__isnull=False)
        if self.value() == "no":
            return queryset.filter(email_verified_at__isnull=True)
        return queryset


class OTPExpiredFilter(admin.SimpleListFilter):
    title = "Expired"
    parameter_name = "otp_expired"

    def lookups(self, request, model_admin):
        return (
            ("yes", "Expired"),
            ("no", "Not expired"),
        )

    def queryset(self, request, queryset):
        # Align with OTPCode.is_expired(): expired iff now > expires_at
        # (i.e. expires_at < now). At exact equality the OTP is still not expired.
        now = timezone.now()
        if self.value() == "yes":
            return queryset.filter(expires_at__lt=now)
        if self.value() == "no":
            return queryset.filter(expires_at__gte=now)
        return queryset


class AiModelEntitlementInline(admin.TabularInline):
    model = AiModelEntitlement
    fk_name = "user"
    extra = 0
    # Hard-delete CASCADE-wipes AiEntitlementAuditEvent; force soft revoke via is_active.
    can_delete = False
    fields = (
        "model_profile",
        "is_active",
        "starts_at",
        "expires_at",
        "granted_by",
        "notes",
    )
    autocomplete_fields = ("model_profile", "granted_by")
    show_change_link = True

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("model_profile", "granted_by")


# Privilege / RBAC fields — non-superuser staff (e.g. support group) must not edit these.
_USER_PRIVILEGE_FIELDS = (
    "is_superuser",
    "is_staff",
    "groups",
    "user_permissions",
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = [
        "email",
        "username",
        "is_staff",
        "is_active",
        "is_2fa_enabled",
        "is_sms_enabled",
        "email_verified_at",
        "ai_tier",
        "preferred_language",
        "preferred_currency",
        "date_joined",
    ]
    list_filter = [
        "is_active",
        "is_staff",
        "is_2fa_enabled",
        EmailVerifiedFilter,
        PremiumActiveFilter,
        "preferred_language",
    ]
    search_fields = ["email", "username"]
    ordering = ["-date_joined"]
    inlines = [AiModelEntitlementInline]
    actions = [
        "mark_email_verified",
        "grant_premium_30_days",
        "revoke_premium",
        "enable_accounts",
        "disable_accounts",
        "export_users_csv",
    ]

    fieldsets = BaseUserAdmin.fieldsets + (
        (
            "Preferences",
            {
                "fields": (
                    "avatar",
                    "preferred_language",
                    "preferred_currency",
                    "email_verified_at",
                ),
            },
        ),
        (
            "Security",
            {"fields": ("is_2fa_enabled", "is_sms_enabled", "phone_number")},
        ),
    )

    def get_readonly_fields(self, request, obj=None):
        """Non-superusers cannot escalate privileges via UserAdmin form."""
        ro = list(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            for name in _USER_PRIVILEGE_FIELDS:
                if name not in ro:
                    ro.append(name)
        return ro

    def save_model(self, request, obj, form, change):
        # Defense in depth: re-assert privilege flags if a non-superuser posts them.
        if not request.user.is_superuser:
            if change and obj.pk:
                prior = (
                    User.objects.filter(pk=obj.pk)
                    .values("is_superuser", "is_staff")
                    .first()
                )
                if prior:
                    obj.is_superuser = prior["is_superuser"]
                    obj.is_staff = prior["is_staff"]
            else:
                obj.is_superuser = False
                # Support operators must not mint new staff accounts.
                obj.is_staff = False
        super().save_model(request, obj, form, change)

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related(
            "ai_model_entitlements__model_profile",
        )

    @admin.display(description="AI tier")
    def ai_tier(self, obj):
        """
        Show entitlement tier for ops. 'none (default low)' means no active entitlement
        row — product still falls back to the default low profile for AI access.
        """
        ent, used_prefetch = _active_entitlement_from_prefetched(obj)
        if not used_prefetch:
            ent = get_current_entitlement(obj)
        if ent is None:
            return "none (default low)"
        tier = getattr(ent.model_profile, "tier", None) or "none"
        return tier

    def save_formset(self, request, form, formset, change):
        """Save entitlement inlines and keep audit trail (no hard-delete)."""
        if formset.model is not AiModelEntitlement:
            super().save_formset(request, form, formset, change)
            return

        instances = formset.save(commit=False)
        # can_delete=False, but guard if a subclass re-enables delete.
        for obj in getattr(formset, "deleted_objects", []) or []:
            obj.is_active = False
            obj.save(update_fields=["is_active", "updated_at"])
            record_entitlement_audit(
                entitlement=obj,
                actor=request.user if request.user.is_authenticated else None,
                event_type=AiEntitlementAuditEvent.EventType.REVOKED,
                payload={"source": "user_admin_inline", "action": "inline_delete_soft_revoke"},
            )
        for obj in instances:
            created = obj.pk is None
            was_active = None
            if not created:
                was_active = (
                    AiModelEntitlement.objects.filter(pk=obj.pk)
                    .values_list("is_active", flat=True)
                    .first()
                )
                if was_active is None:
                    created = True
            if not obj.granted_by_id:
                obj.granted_by = request.user
            obj.save()
            if created:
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
                    "source": "user_admin_inline",
                    "is_active": obj.is_active,
                    "expires_at": None if obj.expires_at is None else obj.expires_at.isoformat(),
                },
            )
        formset.save_m2m()

    @admin.action(description="Mark email verified")
    def mark_email_verified(self, request, queryset):
        now = timezone.now()
        updated = 0
        for user in queryset:
            if user.email_verified_at is None:
                user.email_verified_at = now
                user.save(update_fields=["email_verified_at"])
                updated += 1
        self.message_user(
            request,
            f"Marked {updated} user(s) as email verified.",
            level=messages.SUCCESS,
        )

    @admin.action(description="Grant Premium (30 days)")
    def grant_premium_30_days(self, request, queryset):
        profile = _resolve_premium_profile()
        if profile is None:
            self.message_user(
                request,
                "No active premium AiModelProfile found. Seed profiles first.",
                level=messages.ERROR,
            )
            return

        now = timezone.now()
        expires = now + timedelta(days=PREMIUM_GRANT_DAYS)
        granted = 0
        for user in queryset:
            entitlement = (
                AiModelEntitlement.objects.filter(
                    user=user,
                    model_profile=profile,
                )
                .order_by("-created_at")
                .first()
            )
            created = entitlement is None
            if created:
                entitlement = AiModelEntitlement(
                    user=user,
                    model_profile=profile,
                )
            # Supersede other active premium rows (other profiles or duplicate same profile).
            others = AiModelEntitlement.objects.filter(
                user=user,
                is_active=True,
                model_profile__tier=AiModelProfile.Tier.PREMIUM,
            )
            if not created and entitlement.pk:
                others = others.exclude(pk=entitlement.pk)
            for other in others:
                other.is_active = False
                other.save(update_fields=["is_active", "updated_at"])
                record_entitlement_audit(
                    entitlement=other,
                    actor=request.user,
                    event_type=AiEntitlementAuditEvent.EventType.REVOKED,
                    payload={
                        "source": "user_admin_action",
                        "action": "grant_premium_30_days",
                        "reason": "superseded_by_grant",
                        "model_profile_key": other.model_profile.key,
                    },
                )

            entitlement.is_active = True
            entitlement.starts_at = now
            entitlement.expires_at = expires
            entitlement.granted_by = request.user
            if not (entitlement.notes or "").strip():
                entitlement.notes = f"Admin grant {PREMIUM_GRANT_DAYS}d by {request.user.email}"
            entitlement.save()
            record_entitlement_audit(
                entitlement=entitlement,
                actor=request.user,
                event_type=(
                    AiEntitlementAuditEvent.EventType.GRANTED
                    if created
                    else AiEntitlementAuditEvent.EventType.UPDATED
                ),
                payload={
                    "source": "user_admin_action",
                    "action": "grant_premium_30_days",
                    "days": PREMIUM_GRANT_DAYS,
                    "model_profile_key": profile.key,
                    "is_active": True,
                    "expires_at": expires.isoformat(),
                },
            )
            granted += 1

        self.message_user(
            request,
            f"Granted Premium ({PREMIUM_GRANT_DAYS} days) to {granted} user(s) via profile “{profile.key}”.",
            level=messages.SUCCESS,
        )

    @admin.action(description="Revoke Premium")
    def revoke_premium(self, request, queryset):
        now = timezone.now()
        revoked = 0
        for user in queryset:
            active = AiModelEntitlement.objects.filter(
                user=user,
                is_active=True,
                model_profile__tier=AiModelProfile.Tier.PREMIUM,
            ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
            for entitlement in active:
                entitlement.is_active = False
                entitlement.save(update_fields=["is_active", "updated_at"])
                record_entitlement_audit(
                    entitlement=entitlement,
                    actor=request.user,
                    event_type=AiEntitlementAuditEvent.EventType.REVOKED,
                    payload={
                        "source": "user_admin_action",
                        "action": "revoke_premium",
                        "model_profile_key": entitlement.model_profile.key,
                    },
                )
                revoked += 1

        self.message_user(
            request,
            f"Revoked {revoked} active Premium entitlement(s).",
            level=messages.SUCCESS,
        )

    @admin.action(description="Enable selected accounts")
    def enable_accounts(self, request, queryset):
        updated = queryset.filter(is_active=False).update(is_active=True)
        self.message_user(
            request,
            f"Enabled {updated} account(s).",
            level=messages.SUCCESS,
        )

    @admin.action(description="Disable selected accounts")
    def disable_accounts(self, request, queryset):
        # Avoid locking out the operator via bulk select-all mistakes.
        qs = queryset.exclude(pk=request.user.pk)
        updated = qs.filter(is_active=True).update(is_active=False)
        skipped = queryset.filter(pk=request.user.pk).count()
        msg = f"Disabled {updated} account(s)."
        if skipped:
            msg += " (skipped your own account)"
        self.message_user(request, msg, level=messages.SUCCESS)

    @admin.action(description="Export selected users as CSV")
    def export_users_csv(self, request, queryset):
        buffer = StringIO()
        writer = csv.writer(buffer)
        writer.writerow(
            [
                "id",
                "email",
                "username",
                "is_active",
                "is_staff",
                "is_superuser",
                "is_2fa_enabled",
                "email_verified_at",
                "preferred_language",
                "preferred_currency",
                "ai_tier",
                "date_joined",
                "last_login",
            ]
        )
        qs = queryset.prefetch_related("ai_model_entitlements__model_profile")
        for user in qs:
            writer.writerow(
                [
                    user.pk,
                    user.email,
                    user.username,
                    user.is_active,
                    user.is_staff,
                    user.is_superuser,
                    user.is_2fa_enabled,
                    user.email_verified_at.isoformat() if user.email_verified_at else "",
                    user.preferred_language,
                    user.preferred_currency,
                    self.ai_tier(user),
                    user.date_joined.isoformat() if user.date_joined else "",
                    user.last_login.isoformat() if user.last_login else "",
                ]
            )
        response = HttpResponse(buffer.getvalue(), content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="users_export.csv"'
        return response


@admin.register(OTPCode)
class OTPCodeAdmin(admin.ModelAdmin):
    """Readonly OTP debug surface — codes are fully masked; no manual create."""

    list_display = [
        "purpose",
        "user",
        "masked_code",
        "created_at",
        "expires_at",
        "attempts",
        "is_used",
        "expired_status",
    ]
    list_filter = ["purpose", "is_used", OTPExpiredFilter]
    search_fields = ["user__email", "user__username"]
    ordering = ["-created_at"]
    fields = [
        "user",
        "purpose",
        "masked_code",
        "created_at",
        "expires_at",
        "attempts",
        "is_used",
        "expired_status",
    ]
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        # Honor Django model perms; immutability is via readonly fields + save_model no-op.
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        # Hard-readonly: never persist changes from this admin.
        return

    @admin.display(description="Code")
    def masked_code(self, obj):
        # Full mask — do not leak partial digits of a 6-digit secret.
        return "******"

    @admin.display(description="Expired", boolean=True)
    def expired_status(self, obj):
        return obj.is_expired()


@admin.register(SocialAccount)
class SocialAccountAdmin(admin.ModelAdmin):
    list_display = ("provider", "provider_user_id", "user", "email", "updated_at")
    list_filter = ("provider",)
    search_fields = ("provider_user_id", "email", "user__email", "user__username")
    autocomplete_fields = ("user",)
