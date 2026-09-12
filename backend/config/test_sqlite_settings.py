from .settings import *  # noqa: F401,F403


SECRET_KEY = "test-only-secret-key-that-is-longer-than-thirty-two-bytes"


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "tradingweb-tests",
    }
}

MIGRATION_MODULES = {
    "accounts": None,
    "aiagents": None,
    "ai_knowledge": None,
    "admin": None,
    "auth": None,
    "clawdata": None,
    "companies": None,
    "contenttypes": None,
    "core": None,
    "policies": None,
    "sessions": None,
    "token_blacklist": None,
    "userdata": None,
}

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
AI_CHAT_V2_ASYNC_EXECUTION = False
# Unit/integration tests must never call the operator's private LLM endpoint
# merely because a local .env enables the runtime. Adapter/service tests opt in
# explicitly with mocks.
AI_CHAT_SEMANTIC_PLANNER_ENABLED = False
