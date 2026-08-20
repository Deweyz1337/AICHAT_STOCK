import json
import logging

from django import forms
from django.contrib import admin, messages
from django.core.cache import cache
from django.http import HttpResponse

from .models import Policy, PolicyCategory

logger = logging.getLogger(__name__)

# cache_page key_prefix values used in policies.views
POLICY_CACHE_KEY_PREFIXES = ("policies", "policy_categories")

# Main i18n content fields that editors must fill for vi/en/cn/tw.
I18N_CONTENT_FIELDS = (
    "title",
    "one_liner",
    "context",
    "key_provisions",
    "impact",
    "conclusion",
)
# Optional i18n maps — when non-empty, require full language key set.
I18N_OPTIONAL_MAP_FIELDS = (
    "affected_groups",
    "opportunity_sectors",
)
REQUIRED_I18N_LANGS = ("vi", "en", "cn", "tw")


def invalidate_policy_cache() -> tuple[str, str]:
    """
    Invalidate Django cache_page entries for policy list/detail/categories.

    Returns:
        (summary, level) where level is "success" or "warning".

    cache_page stores keys like:
      views.decorators.cache.cache_page.<key_prefix>.GET.<url_hash>.<header_hash>
      views.decorators.cache.cache_header.<key_prefix>.<url_hash>

    With django-redis we delete by pattern (KEY_PREFIX/VERSION applied by backend).
    LocMem and other backends lack pattern delete — fall back to cache.clear() so
    admin edits are never left stale behind a 1h/6h TTL.

    When django-redis has IGNORE_EXCEPTIONS=True, failed delete_pattern may return
    None instead of raising — treat that as a warning so ops know cache may be stale.
    """
    deleted = 0
    errors = 0

    if hasattr(cache, "delete_pattern"):
        for prefix in POLICY_CACHE_KEY_PREFIXES:
            for kind in ("cache_page", "cache_header"):
                pattern = f"views.decorators.cache.{kind}.{prefix}.*"
                try:
                    # django-redis returns count of deleted keys; None on soft failure
                    result = cache.delete_pattern(pattern)
                    if isinstance(result, int):
                        deleted += result
                    elif result is None:
                        errors += 1
                        logger.warning(
                            "policy cache delete_pattern returned None (pattern=%s)",
                            pattern,
                        )
                except Exception as exc:
                    errors += 1
                    logger.warning(
                        "policy cache delete_pattern failed pattern=%s err=%s",
                        pattern,
                        exc,
                    )

        if errors:
            return (
                f"pattern-delete partial failure (~{deleted} key(s), {errors} error(s); "
                "public API may remain stale until TTL)",
                "warning",
            )
        return f"pattern-delete (~{deleted} key(s))", "success"

    # LocMem / FileBased / etc.: cannot selectively delete URL-hashed keys.
    cache.clear()
    return "cache.clear() (no delete_pattern on backend)", "success"


def _message_level(level: str) -> int:
    return messages.WARNING if level == "warning" else messages.INFO


def _i18n_value_is_empty(value) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    return False


def validate_i18n_dict(
    value,
    field_name: str,
    *,
    allow_empty: bool = False,
    require_nonempty_values: bool = True,
) -> list[str]:
    """
    Return list of validation error strings for an i18n JSON object.

    When allow_empty=True, blank/{} is accepted; non-empty dicts must include vi/en/cn/tw.
    For array-style maps, pass require_nonempty_values=False so [] is a valid locale value.
    """
    errors = []
    if value in (None, "", {}):
        if allow_empty:
            return errors
        errors.append(f"{field_name} must be a JSON object with keys vi/en/cn/tw.")
        return errors
    if not isinstance(value, dict):
        errors.append(f"{field_name} must be a JSON object with keys vi/en/cn/tw.")
        return errors
    if allow_empty and not value:
        return errors
    missing = [lang for lang in REQUIRED_I18N_LANGS if lang not in value]
    if missing:
        errors.append(
            f"{field_name} missing required language key(s): {', '.join(missing)}."
        )
    if require_nonempty_values:
        empty = [
            lang
            for lang in REQUIRED_I18N_LANGS
            if lang in value and _i18n_value_is_empty(value[lang])
        ]
        if empty:
            errors.append(
                f"{field_name} has empty value for language(s): {', '.join(empty)}."
            )
    return errors


class PolicyAdminForm(forms.ModelForm):
    """Validate i18n content fields have vi/en/cn/tw keys."""

    class Meta:
        model = Policy
        fields = "__all__"

    def clean(self):
        cleaned = super().clean()
        errors = {}
        for field in I18N_CONTENT_FIELDS:
            if field not in cleaned:
                continue
            field_errors = validate_i18n_dict(cleaned.get(field), field)
            if field_errors:
                errors[field] = field_errors
        for field in I18N_OPTIONAL_MAP_FIELDS:
            if field not in cleaned:
                continue
            value = cleaned.get(field)
            # Empty optional maps are fine; partial language sets are not.
            if value in (None, "", {}):
                continue
            field_errors = validate_i18n_dict(
                value,
                field,
                allow_empty=True,
                require_nonempty_values=False,
            )
            if field_errors:
                errors[field] = field_errors
        if errors:
            raise forms.ValidationError(errors)
        return cleaned


class PolicyCacheInvalidationMixin:
    """Invalidate public policy API cache after admin writes."""

    actions = ["clear_policy_cache"]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        how, level = invalidate_policy_cache()
        self.message_user(
            request,
            f"Policy cache invalidated ({how}).",
            level=_message_level(level) if level == "warning" else messages.INFO,
        )

    def delete_model(self, request, obj):
        super().delete_model(request, obj)
        how, level = invalidate_policy_cache()
        self.message_user(
            request,
            f"Policy cache invalidated after delete ({how}).",
            level=_message_level(level) if level == "warning" else messages.INFO,
        )

    def delete_queryset(self, request, queryset):
        super().delete_queryset(request, queryset)
        how, level = invalidate_policy_cache()
        self.message_user(
            request,
            f"Policy cache invalidated after bulk delete ({how}).",
            level=_message_level(level) if level == "warning" else messages.INFO,
        )

    @admin.action(description="Clear policy cache")
    def clear_policy_cache(self, request, queryset):
        # Selection is required by Django admin UI but ignored — invalidation is global.
        how, level = invalidate_policy_cache()
        msg_level = messages.WARNING if level == "warning" else messages.SUCCESS
        self.message_user(
            request,
            (
                f"Cleared policy API cache (all URLs); selection is ignored. "
                f"Result: {how}."
            ),
            level=msg_level,
        )


@admin.register(PolicyCategory)
class PolicyCategoryAdmin(PolicyCacheInvalidationMixin, admin.ModelAdmin):
    list_display = ("code", "get_label_vi", "color", "sort_order")
    ordering = ("sort_order",)

    @admin.display(description="Label (VI)")
    def get_label_vi(self, obj):
        return obj.label.get("vi", "") if isinstance(obj.label, dict) else ""


@admin.register(Policy)
class PolicyAdmin(PolicyCacheInvalidationMixin, admin.ModelAdmin):
    form = PolicyAdminForm
    list_display = (
        "id",
        "get_title_vi",
        "category",
        "is_published",
        "effective_date",
        "end_date",
    )
    list_filter = ("is_published", "category", "effective_date")
    search_fields = ("id", "legal_ref")
    ordering = ("-effective_date",)
    actions = [
        "clear_policy_cache",
        "publish_policies",
        "unpublish_policies",
        "export_policies_json",
    ]
    list_editable = ("is_published",)

    @admin.display(description="Title (VI)")
    def get_title_vi(self, obj):
        return obj.title.get("vi", "") if isinstance(obj.title, dict) else ""

    @admin.action(description="Publish selected policies")
    def publish_policies(self, request, queryset):
        updated = queryset.filter(is_published=False).update(is_published=True)
        how, level = invalidate_policy_cache()
        self.message_user(
            request,
            f"Published {updated} policy(ies). Cache: {how}.",
            level=messages.WARNING if level == "warning" else messages.SUCCESS,
        )

    @admin.action(description="Unpublish selected policies (hide from public API)")
    def unpublish_policies(self, request, queryset):
        updated = queryset.filter(is_published=True).update(is_published=False)
        how, level = invalidate_policy_cache()
        self.message_user(
            request,
            f"Unpublished {updated} policy(ies). Cache: {how}.",
            level=messages.WARNING if level == "warning" else messages.SUCCESS,
        )

    @admin.action(description="Export selected policies as JSON")
    def export_policies_json(self, request, queryset):
        """Download selected policies (+ referenced categories) as import-friendly JSON."""
        qs = queryset.select_related("category").order_by("id")
        category_codes = set()
        policies_payload = []
        for pol in qs:
            category_codes.add(pol.category_id)
            policies_payload.append(
                {
                    "id": pol.id,
                    "legal_ref": pol.legal_ref,
                    "category_code": pol.category_id,
                    "effective_date": pol.effective_date.isoformat()
                    if pol.effective_date
                    else None,
                    "end_date": pol.end_date.isoformat() if pol.end_date else None,
                    "source_url": pol.source_url,
                    "extra_sources": pol.extra_sources,
                    "impact_sectors": pol.impact_sectors,
                    "title": pol.title,
                    "one_liner": pol.one_liner,
                    "context": pol.context,
                    "key_provisions": pol.key_provisions,
                    "impact": pol.impact,
                    "conclusion": pol.conclusion,
                    "affected_groups": pol.affected_groups,
                    "opportunity_sectors": pol.opportunity_sectors,
                    "is_published": pol.is_published,
                }
            )

        categories_payload = []
        for cat in PolicyCategory.objects.filter(code__in=category_codes).order_by(
            "sort_order", "code"
        ):
            categories_payload.append(
                {
                    "code": cat.code,
                    "label": cat.label,
                    "color": cat.color,
                    "text_color": cat.text_color,
                    "sort_order": cat.sort_order,
                }
            )

        payload = {
            "categories": categories_payload,
            "policies": policies_payload,
        }
        body = json.dumps(payload, ensure_ascii=False, indent=2)
        response = HttpResponse(body, content_type="application/json; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="policies_export.json"'
        return response
