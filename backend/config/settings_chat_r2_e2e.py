"""Disposable local Chat + R2 knowledge profile for full HTTP/browser E2E.

This profile must only point to a cloned knowledge database. It enables
fixture-backed R1 capabilities and the real R2 document repository while
keeping deployment, holdout and production settings out of scope.
"""

import os

from .settings_chat import *  # noqa: F401,F403


DEBUG = True
AI_CHAT_V2_ENABLED = True
AI_CHAT_LOCAL_FIXTURES = True
# The standalone R2 evaluator starts only the ASGI process, not a Celery
# worker.  Keep this disposable local profile inline while production uses
# the durable ``ai_chat`` queue.
AI_CHAT_V2_ASYNC_EXECUTION = False
# The evaluator bootstraps a signed guest session.  This is a local cloned
# corpus only; production keeps R2 restricted by AI_CHAT_R2_ALLOWED_PLANS.
AI_CHAT_R2_ALLOWED_PLANS = ("free", "premium", "enterprise", "internal")
AI_CHAT_R2_DOCUMENT_ENABLED = (
    os.getenv("AI_CHAT_R2_DOCUMENT_ENABLED", "true").casefold()
    in {"1", "true", "yes", "on"}
)
AI_KNOWLEDGE_TYPED_TABLE_QA_V2_ENABLED = (
    os.getenv(
        "AI_KNOWLEDGE_TYPED_TABLE_QA_V2_ENABLED",
        "true",
    ).casefold()
    in {"1", "true", "yes", "on"}
)
AI_KNOWLEDGE_CORPUS_ID = os.getenv(
    "AI_KNOWLEDGE_CORPUS_ID",
    "vn100-r2-release-candidate-20260724-v1",
)

AUTH_USER_MODEL = "auth.User"
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.postgres",
    "django.contrib.sessions",
    "ai_chat.apps.AiChatConfig",
    "ai_knowledge.apps.AiKnowledgeConfig",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv(
            "KNOWLEDGE_POSTGRES_DB",
            "tradingweb_knowledge_r2_e2e_20260724",
        ),
        "USER": os.getenv("KNOWLEDGE_POSTGRES_USER", "tradingweb_knowledge"),
        "PASSWORD": os.getenv(
            "KNOWLEDGE_POSTGRES_PASSWORD",
            "local-knowledge-only",
        ),
        "HOST": os.getenv("KNOWLEDGE_POSTGRES_HOST", "127.0.0.1"),
        "PORT": os.getenv("KNOWLEDGE_POSTGRES_PORT", "15433"),
        "CONN_MAX_AGE": 0,
    }
}
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "tradingweb-r2-e2e",
    }
}
