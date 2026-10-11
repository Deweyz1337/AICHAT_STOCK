"""Explicit operator action after restoring provider quota; does not call a model."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from ai_chat.infrastructure.research_model import provider_key
from ai_chat.infrastructure.research_repository import ResearchRepository


class Command(BaseCommand):
    help = "Reset only the R4 provider hold after the operator has restored quota"
    def handle(self, *args, **options):
        config = getattr(settings, "RESEARCH_MODEL_CONFIG", {})
        if not config.get("api_key") or not config.get("base_url"):
            raise CommandError("Dedicated R4 provider configuration is missing")
        ResearchRepository(using=getattr(settings, "RESEARCH_DATABASE_ALIAS", "default")).reset_provider_gate(provider_key(config))
        self.stdout.write("R4 provider hold reset; no provider call was made")
