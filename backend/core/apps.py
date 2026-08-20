from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'
    verbose_name = 'Core Utilities'

    def ready(self):
        # Mount ops metrics on default admin.site (index + /ops/health/).
        from core.admin_site import patch_admin_site

        patch_admin_site()
