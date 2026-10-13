"""Disposable offline Chat profile; no application .env or provider secrets."""
from .settings_chat_research_test import *  # noqa: F401,F403

INSTALLED_APPS = [*INSTALLED_APPS, "django.contrib.postgres", "ai_knowledge.apps.AiKnowledgeConfig"]
AI_KNOWLEDGE_DATABASE_ALIAS = "default"

AI_CHAT_COMPLEX_ENABLED = True
AI_CHAT_COMPLEX_WORKER_ENABLED = True
AI_CHAT_COMPLEX_MANUAL_WORKER = True
AI_CHAT_COMPLEX_ALLOWED_PLANS = ("free", "premium", "enterprise", "internal")
AI_CHAT_COMPLEX_PENDING_LIMIT = 2
AI_CHAT_COMPLEX_MODEL_CONFIG = {}
AI_CHAT_COMPLEX_SOURCE_AUTHORITY = None
AI_CHAT_COMPLEX_SOURCE_IDENTITY = None
AI_CHAT_COMPLEX_TEST_ONLY = True
AI_CHAT_RESEARCH_SOURCE_WORKSPACE_ENABLED = False
RESEARCH_ENABLED = False
RESEARCH_LIVE_MODE = False
RESEARCH_FIXTURE_MODE = False
