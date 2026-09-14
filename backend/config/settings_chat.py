"""Chat process settings overlay.

The overlay keeps shared database/auth configuration but narrows the URL root
to the v2 Chat surface.  A later deployment profile can remove legacy apps
from this process once their migration ownership is fully separated.
"""

import os

from .settings import *  # noqa: F401,F403

ROOT_URLCONF = "config.urls_chat"

# Typed financial-table QA remains opt-in until the local V2 release candidate
# passes corpus validation, E2E, and human review.
AI_KNOWLEDGE_TYPED_TABLE_QA_V2_ENABLED = os.getenv("AI_KNOWLEDGE_TYPED_TABLE_QA_V2_ENABLED", "false").casefold() in {"1", "true", "yes", "on"}
AI_CHAT_R2_HYBRID_ENABLED = os.getenv("AI_CHAT_R2_HYBRID_ENABLED", "false").casefold() in {"1", "true", "yes", "on"}
AI_CHAT_EMBEDDING_URL = os.getenv("AI_CHAT_EMBEDDING_URL", "http://127.0.0.1:8011")

# Minimal process profile: auth/session + governed structured data + Chat only.
_CHAT_APP_ALLOWLIST = {
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.postgres",
    "django.contrib.sessions",
    "corsheaders",
    "accounts.apps.AccountsConfig",
    "clawdata.apps.ClawdataConfig",
    "ai_chat.apps.AiChatConfig",
    "ai_knowledge.apps.AiKnowledgeConfig",
}
INSTALLED_APPS = [app for app in INSTALLED_APPS if app in _CHAT_APP_ALLOWLIST]

_CHAT_MIDDLEWARE_ALLOWLIST = {
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "clawdata.middleware.ApiSessionGateMiddleware",
}
MIDDLEWARE = [middleware for middleware in MIDDLEWARE if middleware in _CHAT_MIDDLEWARE_ALLOWLIST]
