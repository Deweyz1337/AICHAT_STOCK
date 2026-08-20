from __future__ import annotations

from django.conf import settings
from django.core.checks import Error, Tags, register

from ai_chat.runtime import validate_runtime_config


@register(Tags.compatibility)
def ai_chat_runtime_config_check(app_configs, **kwargs):
    return [
        Error(
            message,
            id="ai_chat.E001",
            hint="Fix the Chat runtime environment before enabling AI_CHAT_V2_ENABLED.",
        )
        for message in validate_runtime_config(settings)
    ]
