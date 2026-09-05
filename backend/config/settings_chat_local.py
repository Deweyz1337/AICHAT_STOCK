"""Disposable local browser-E2E settings for the isolated Chat v2 service.

This profile deliberately uses a local SQLite database supplied by
``AI_CHAT_LOCAL_DB``.  It must never be used by a deployed process.
"""

import os

from .settings_chat import *  # noqa: F401,F403


DEBUG = True
AI_CHAT_V2_ENABLED = True
AI_CHAT_LOCAL_FIXTURES = True
AI_CHAT_V2_ASYNC_EXECUTION = False
# Local browser acceptance may exercise the gated R2 document path against a
# disposable, source-verified corpus in this SQLite database. Production keeps
# its stricter entitlement gate and never imports this settings module.
AI_CHAT_R2_DOCUMENT_ENABLED = (
    os.getenv("AI_CHAT_R2_DOCUMENT_ENABLED", "true").casefold()
    in {"1", "true", "yes", "on"}
)
AI_CHAT_R2_ALLOWED_PLANS = ("free", "premium", "enterprise", "internal")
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
AI_KNOWLEDGE_CORPUS_ID = os.getenv(
    "AI_KNOWLEDGE_CORPUS_ID",
    "vn100-r2-local-pilot-20260821-v1",
)
DATABASES["default"] = {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": os.getenv("AI_CHAT_LOCAL_DB", os.path.join(os.getenv("TEMP", r"C:\tmp"), "tradingweb-ai-chat-e2e.sqlite3")),
}
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "tradingweb-ai-chat-local-e2e",
    }
}

# The production clawdata migration contains PostgreSQL schema DDL.  This
# profile uses port-level deterministic fixtures rather than imitating it.
MIGRATION_MODULES = {"clawdata": None}
