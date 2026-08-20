"""
Patch the default Django AdminSite with ops metrics index + health URLs.

Called from core.apps.CoreConfig.ready(). Safe to call once.
"""
from __future__ import annotations

from django.contrib import admin
from django.urls import path

_patched = False


def patch_admin_site() -> None:
    global _patched
    if _patched:
        return
    _patched = True

    site = admin.site
    site.index_template = "admin/ops_index.html"

    original_get_urls = site.get_urls

    def get_urls():
        from core import admin_ops

        custom = [
            path(
                "ops/health/",
                site.admin_view(admin_ops.ops_health_view),
                name="ops_health",
            ),
            path(
                "ops/clear-cache/",
                site.admin_view(admin_ops.ops_clear_cache_view),
                name="ops_clear_cache",
            ),
        ]
        return custom + original_get_urls()

    site.get_urls = get_urls

    original_index = site.index

    def index(request, extra_context=None):
        from core.admin_ops import build_index_extra_context

        extra = dict(extra_context or {})
        extra.update(build_index_extra_context(request))
        return original_index(request, extra)

    site.index = index
