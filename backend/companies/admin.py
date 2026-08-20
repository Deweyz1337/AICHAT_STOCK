from django.contrib import admin

from .models import ICBLevel1, ICBLevel2, ICBLevel3, ICBLevel4, ICBLevel5, Company

LEGACY_ORM_WARNING = (
    "LEGACY / USERDATA FK ONLY — Product market data (screener, company detail, "
    "candles, financials) comes from CLAW via clawdata, not this ORM. Editing "
    "Company/ICB here does NOT update product pages. Use only for userdata "
    "foreign keys or intentional legacy maintenance."
)


class LegacyCompaniesAdminMixin:
    """Banner that this app is not CLAW product source of truth."""

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context.setdefault(
            "subtitle",
            "Legacy ORM — product market data is CLAW (clawdata), not this table.",
        )
        return super().changelist_view(request, extra_context=extra_context)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        extra_context = extra_context or {}
        extra_context.setdefault(
            "subtitle",
            "Legacy ORM — product market data is CLAW (clawdata), not this table.",
        )
        return super().changeform_view(request, object_id, form_url, extra_context)


@admin.register(ICBLevel1)
class ICBLevel1Admin(LegacyCompaniesAdminMixin, admin.ModelAdmin):
    list_display = ["id", "name", "name_en", "name_cn", "name_tw"]
    search_fields = ["name", "name_en", "name_cn", "name_tw"]
    ordering = ["name"]


@admin.register(ICBLevel2)
class ICBLevel2Admin(LegacyCompaniesAdminMixin, admin.ModelAdmin):
    list_display = ["id", "name", "icb_level1", "name_en", "name_cn", "name_tw"]
    list_filter = ["icb_level1"]
    search_fields = ["name", "name_en", "name_cn", "name_tw"]
    ordering = ["icb_level1__name", "name"]


@admin.register(ICBLevel3)
class ICBLevel3Admin(LegacyCompaniesAdminMixin, admin.ModelAdmin):
    list_display = ["id", "name", "icb_level2", "name_en", "name_cn", "name_tw"]
    list_filter = ["icb_level2__icb_level1", "icb_level2"]
    search_fields = ["name", "name_en", "name_cn", "name_tw"]
    ordering = ["icb_level2__name", "name"]


@admin.register(ICBLevel4)
class ICBLevel4Admin(LegacyCompaniesAdminMixin, admin.ModelAdmin):
    list_display = ["id", "name", "icb_level3", "name_en", "name_cn", "name_tw"]
    list_filter = ["icb_level3__icb_level2", "icb_level3"]
    search_fields = ["name", "name_en", "name_cn", "name_tw"]
    ordering = ["icb_level3__name", "name"]


@admin.register(ICBLevel5)
class ICBLevel5Admin(LegacyCompaniesAdminMixin, admin.ModelAdmin):
    list_display = ["id", "name", "icb_level4", "name_en", "name_cn", "name_tw"]
    list_filter = ["icb_level4__icb_level3", "icb_level4"]
    search_fields = ["name", "name_en", "name_cn", "name_tw"]
    ordering = ["icb_level4__name", "name"]


@admin.register(Company)
class CompanyAdmin(LegacyCompaniesAdminMixin, admin.ModelAdmin):
    list_display = ["ticker", "name", "exchange", "icb_level1", "icb_level5", "is_active"]
    list_filter = ["exchange", "icb_level1", "is_active"]
    search_fields = ["ticker", "name", "name_en", "name_cn", "name_tw"]
    ordering = ["ticker"]

    fieldsets = (
        (
            "Basic Info",
            {
                "fields": ("ticker", "exchange", "is_active"),
                "description": LEGACY_ORM_WARNING,
            },
        ),
        (
            "Names (i18n)",
            {
                "fields": ("name", "name_en", "name_cn", "name_tw"),
            },
        ),
        (
            "ICB Classification",
            {
                "fields": ("icb_level1", "icb_level5"),
            },
        ),
        (
            "Details",
            {
                "fields": ("description", "established_year"),
            },
        ),
    )
