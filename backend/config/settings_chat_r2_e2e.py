"""Disposable, local-only combined R1 + R2 profile for HTTP/browser E2E.

R2 reads the restored pgvector corpus. R1 reads a provenance-preserving local
projection built from that corpus's published, accepted typed cells.  This
profile never requires a VPS, production database or the legacy VNEngine DB.
"""

import os

from .settings_chat import *  # noqa: F401,F403


DEBUG = True
# Browser POSTs retain the Vite Origin even though its proxy targets :8008.
# Scope this allowance to the local corpus-test profile; keep CSRF enabled.
CSRF_TRUSTED_ORIGINS = list(dict.fromkeys([
    *CSRF_TRUSTED_ORIGINS,
    "http://127.0.0.1:5177",
    "http://localhost:5177",
]))
AI_CHAT_V2_ENABLED = True
# This profile is also used for manual browser verification against a restored
# database.  Fixtures must be an explicit opt-in; otherwise R1 would silently
# expose four demo tickers while R2 reads the full published corpus.
AI_CHAT_LOCAL_FIXTURES = (
    os.getenv("AI_CHAT_LOCAL_FIXTURES", "false").casefold()
    in {"1", "true", "yes", "on"}
)
AI_CHAT_LOCAL_STRUCTURED_R1 = not AI_CHAT_LOCAL_FIXTURES
AI_CHAT_AUTO_SYNC_LOCAL_R1 = AI_CHAT_LOCAL_STRUCTURED_R1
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
AI_CHAT_R3_RELATIONSHIP_ENABLED = (
    os.getenv("AI_CHAT_R3_RELATIONSHIP_ENABLED", "true").casefold()
    in {"1", "true", "yes", "on"}
)
AI_CHAT_R3_ALLOWED_ACCESS_POLICIES = tuple(
    item.strip()
    for item in os.getenv(
        "AI_CHAT_R3_ALLOWED_ACCESS_POLICIES",
        "rights-approved-public,authenticated-financial-report,approved-test",
    ).split(",")
    if item.strip()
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
    "vn-financial-reports-r2-combined-wave2-20260813-v3",
)

AUTH_USER_MODEL = "auth.User"
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.postgres",
    "django.contrib.sessions",
    "clawdata.apps.ClawdataConfig",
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
_KNOWLEDGE_DATABASE = {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": os.getenv(
        "KNOWLEDGE_POSTGRES_DB",
        "tradingweb_knowledge_r2_evaluation_1103_20260829",
    ),
    "USER": os.getenv("KNOWLEDGE_POSTGRES_USER", "tradingweb_knowledge"),
    "PASSWORD": os.getenv(
        "KNOWLEDGE_POSTGRES_PASSWORD",
        "local-knowledge-only",
    ),
    "HOST": os.getenv("KNOWLEDGE_POSTGRES_HOST", "127.0.0.1"),
    "PORT": os.getenv("KNOWLEDGE_POSTGRES_PORT", "15434"),
    "CONN_MAX_AGE": 0,
}
DATABASES = {
    # Chat state and the R1 projection remain writable only in this local DB.
    "default": dict(_KNOWLEDGE_DATABASE),
    # R2 ORM reads are explicit and independently health-checked.
    "knowledge": dict(_KNOWLEDGE_DATABASE),
}
AI_CHAT_STRUCTURED_DATABASE_ALIAS = "default"
AI_KNOWLEDGE_DATABASE_ALIAS = "knowledge"
AI_CHAT_STRUCTURED_DATABASE_REQUIRED = not AI_CHAT_LOCAL_FIXTURES
AI_CHAT_KNOWLEDGE_DATABASE_REQUIRED = AI_CHAT_R2_DOCUMENT_ENABLED
# Live/browser evaluations require both retrieval channels. Unit tests with
# injected repositories remain isolated; lexical baselines must opt out.
AI_CHAT_R2_HYBRID_ENABLED = os.getenv("AI_CHAT_R2_HYBRID_ENABLED", "true").casefold() in {"1", "true", "yes", "on"}
AI_CHAT_EMBEDDING_URL = os.getenv("AI_CHAT_EMBEDDING_URL", "http://127.0.0.1:8011")
DATABASE_ROUTERS = [
    *globals().get("DATABASE_ROUTERS", []),
    "ai_knowledge.db_router.AIKnowledgeDatabaseRouter",
]
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "tradingweb-r2-e2e",
    }
}
