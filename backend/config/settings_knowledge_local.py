"""Isolated local R2 knowledge-process profile.

This profile intentionally excludes R1 Chat, CLAW and business applications so
their migrations/tables cannot leak into the knowledge database.
"""

import os

from .settings import *  # noqa: F401,F403


INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.postgres",
    "ai_knowledge.apps.AiKnowledgeConfig",
]
MIDDLEWARE = []
ROOT_URLCONF = "config.urls_knowledge"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("KNOWLEDGE_POSTGRES_DB", "tradingweb_knowledge"),
        "USER": os.getenv("KNOWLEDGE_POSTGRES_USER", "tradingweb_knowledge"),
        "PASSWORD": os.getenv("KNOWLEDGE_POSTGRES_PASSWORD", "local-knowledge-only"),
        "HOST": os.getenv("KNOWLEDGE_POSTGRES_HOST", "127.0.0.1"),
        "PORT": os.getenv("KNOWLEDGE_POSTGRES_PORT", "15433"),
        "CONN_MAX_AGE": 0,
    }
}
