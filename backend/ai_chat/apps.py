from django.apps import AppConfig


class AiChatConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "ai_chat"
    label = "ai_chat"
    verbose_name = "AI Chat Core"

    def ready(self):
        # Importing checks registers the pure configuration check without
        # opening DB/Redis connections during Django startup.
        from ai_chat import checks  # noqa: F401,WPS433
