import os

from django.conf import settings
from django.core.management.base import BaseCommand

from aiagents.models import AiModelProfile


class Command(BaseCommand):
    help = "Seed AI model profiles from environment variables."

    def handle(self, *args, **options):
        provider = getattr(settings, "AI_LLM_PROVIDER", "openai_compatible")
        backend_url = getattr(settings, "AI_LLM_BACKEND_URL", "") or ""
        temperature = getattr(settings, "AI_TEMPERATURE", "0.2")
        shared = {
            "llm_provider": provider,
            "backend_url": backend_url,
            "temperature": temperature,
            "max_debate_rounds": int(getattr(settings, "AI_MAX_DEBATE_ROUNDS", 1)),
            "max_risk_discuss_rounds": int(getattr(settings, "AI_MAX_RISK_DISCUSS_ROUNDS", 1)),
            "max_recur_limit": int(getattr(settings, "AI_MAX_RECUR_LIMIT", 80)),
        }

        seeded_keys: list[str] = []

        # One stable large-context free model keeps quality evidence comparable.
        free_model = os.environ.get("AI_FREE_MODEL_1", "oc/deepseek-v4-flash-free").strip()
        free_name = os.environ.get("AI_FREE_MODEL_1_NAME", "DeepSeek V4 Flash").strip()
        AiModelProfile.objects.update_or_create(
            key="free-1",
            defaults={
                **shared,
                "name": free_name,
                "tier": AiModelProfile.Tier.LOW,
                "quick_think_llm": free_model,
                "deep_think_llm": free_model,
                "daily_run_limit": 5,
                "monthly_run_limit": 50,
                "concurrent_run_limit": 1,
                "requires_verified_email": False,
                "is_active": True,
                "is_default": True,
                "priority": 90,
            },
        )
        seeded_keys.append("free-1")

        # --- Premium: one selectable profile per frontier model ---
        premium_models = [
            (
                "premium-grok-4-5",
                os.environ.get("AI_PREMIUM_GROK_LLM", os.environ.get("AI_PREMIUM_QUICK_LLM", "")).strip(),
                os.environ.get("AI_PREMIUM_GROK_NAME", "Grok 4.5").strip(),
                200,
            ),
            (
                "premium-gpt-5-5",
                os.environ.get("AI_PREMIUM_GPT_LLM", os.environ.get("AI_PREMIUM_DEEP_LLM", "")).strip(),
                os.environ.get("AI_PREMIUM_GPT_NAME", "GPT-5.5").strip(),
                190,
            ),
        ]
        premium_debate_rounds = int(os.environ.get("AI_PREMIUM_DEBATE_ROUNDS", "2"))
        premium_risk_rounds = int(os.environ.get("AI_PREMIUM_RISK_ROUNDS", "2"))
        for key, model_id, name, priority in premium_models:
            if not model_id:
                continue
            AiModelProfile.objects.update_or_create(
                key=key,
                defaults={
                    **shared,
                    "name": name,
                    "tier": AiModelProfile.Tier.PREMIUM,
                    "quick_think_llm": model_id,
                    "deep_think_llm": model_id,
                    "max_debate_rounds": premium_debate_rounds,
                    "max_risk_discuss_rounds": premium_risk_rounds,
                    "daily_run_limit": 20,
                    "monthly_run_limit": 300,
                    "concurrent_run_limit": 2,
                    "requires_verified_email": True,
                    "is_active": True,
                    "is_default": False,
                    "priority": priority,
                },
            )
            seeded_keys.append(key)

        # Deactivate old profiles not in this seed run
        old_qs = AiModelProfile.objects.filter(is_active=True).exclude(key__in=seeded_keys)
        deactivated = old_qs.update(is_active=False)

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(seeded_keys)} profiles: {seeded_keys}. "
                f"Deactivated {deactivated} old profile(s)."
            )
        )
