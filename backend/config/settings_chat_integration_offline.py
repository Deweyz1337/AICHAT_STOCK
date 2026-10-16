"""Declarative, disposable R1–R4 Chat integration profile.

This module imports no other settings, reads no environment or credentials,
and creates no files. Both database aliases are separate in-memory SQLite
databases. Fixtures must be created explicitly by a test; an empty database
is not a published or authorized source. This profile provides no network
sandbox: the offline test runner must separately block provider/source egress.

R4 stays disabled. Tests that enable it must inject current fixture source
rights and a fixture composer, and retain the ordinary Chat owner boundary.
"""

SECRET_KEY = "chat-integration-offline-disposable-test-key"
DEBUG = False
USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "vi"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "auth.User"
ROOT_URLCONF = "config.urls_chat"
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.postgres",
    "clawdata.apps.ClawdataConfig",
    "ai_chat.apps.AiChatConfig",
    "ai_chat.research_store",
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
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
SESSION_COOKIE_NAME = "chat_integration_offline_session"
CSRF_COOKIE_NAME = "csrftoken"
CSRF_COOKIE_HTTPONLY = False
CSRF_USE_SESSIONS = False
CSRF_TRUSTED_ORIGINS = []
SESSION_ENGINE = "django.contrib.sessions.backends.db"
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "ai_chat": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
}

DATABASES = {
    "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
    "knowledge": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
}
DATABASE_ROUTERS = ["ai_knowledge.db_router.AIKnowledgeDatabaseRouter"]
# PostgreSQL-specific knowledge migrations are not native SQLite acceptance.
# Model tables created by the test runner are disposable fixture tables only.
MIGRATION_MODULES = {"ai_knowledge": None, "clawdata": None}

AI_CHAT_V2_ENABLED = True
AI_CHAT_V2_ASYNC_EXECUTION = False
AI_CHAT_WORKER_ENABLED = False
AI_CHAT_QUEUE_MAX_RETRIES = 12
AI_CHAT_QUEUE_RETRY_BASE_SEC = 1
AI_CHAT_CONVERSATION_PAGE_MAX = 20
AI_CHAT_HISTORY_PAGE_MAX = 20
AI_CHAT_PAGE_OFFSET_MAX = 100
AI_CHAT_LOCAL_FIXTURES = False
AI_CHAT_LOCAL_STRUCTURED_R1 = True
AI_CHAT_AUTO_SYNC_LOCAL_R1 = False
AI_CHAT_STRUCTURED_DATABASE_ALIAS = "default"
AI_KNOWLEDGE_DATABASE_ALIAS = "knowledge"
AI_KNOWLEDGE_CORPUS_ID = "chat-integration-offline-fixture-v1"
AI_CHAT_STRUCTURED_DATABASE_REQUIRED = True
AI_CHAT_KNOWLEDGE_DATABASE_REQUIRED = True
AI_CHAT_R2_DOCUMENT_ENABLED = True
AI_CHAT_R2_ALLOWED_PLANS = ("premium", "enterprise", "internal")
AI_KNOWLEDGE_TYPED_TABLE_QA_V2_ENABLED = True
AI_KNOWLEDGE_RUNTIME_RAW_STATEMENT_TABLES_ENABLED = False
AI_CHAT_R2_HYBRID_ENABLED = False
AI_CHAT_R3_RELATIONSHIP_ENABLED = True
AI_CHAT_R3_ALLOWED_ACCESS_POLICIES = ("approved-offline-fixture",)

AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED = False
AI_CHAT_G2_TEST_R1_AUXILIARY_PORTS_ENABLED = False
AI_CHAT_G2_FULL_RUNTIME_PROFILE = False
AI_CHAT_G2_MAIN_WAREHOUSE_ENABLED = False
AI_CHAT_G2_LIVE_CLAWDATA_ENABLED = False
AI_CHAT_G2_R1_CLAWDATA_FALLBACK_ENABLED = False
AI_CHAT_G2_UI_TEST_DATABASE_ALIAS = "default"
AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC = 45
CLAWDATA_DATABASE_ALIAS = "default"
AI_CHAT_SEMANTIC_PLANNER_ENABLED = False
AI_CHAT_SEMANTIC_PLANNER_MODE = "shadow"
AI_CHAT_SEMANTIC_PLANNER_CONFIGURED = False

AI_CHAT_COMPLEX_ENABLED = False
AI_CHAT_COMPLEX_WORKER_ENABLED = False
AI_CHAT_COMPLEX_MANUAL_WORKER = False
AI_CHAT_COMPLEX_RECOVERY_ENABLED = False
AI_CHAT_COMPLEX_ALLOWED_PLANS = ("premium", "enterprise", "internal")
AI_CHAT_COMPLEX_PENDING_LIMIT = 2
AI_CHAT_COMPLEX_FINANCIAL_DATABASE_ALIAS = "default"
AI_CHAT_COMPLEX_KNOWLEDGE_DATABASE_ALIAS = "knowledge"
AI_CHAT_COMPLEX_CORPUS_ID = "chat-integration-offline-fixture-v1"
AI_CHAT_COMPLEX_MODEL_CONFIG = {}
AI_CHAT_COMPLEX_SOURCE_AUTHORITY = None
AI_CHAT_COMPLEX_SOURCE_IDENTITY = None
AI_CHAT_COMPLEX_SOURCE_POLICY_PATH = None
AI_CHAT_COMPLEX_SOURCE_POLICY_KEY = None
AI_CHAT_COMPLEX_AUTHORIZATION_EPOCH_RESOLVER = None
AI_CHAT_COMPLEX_GRAPH_COVERAGE = None
AI_CHAT_COMPLEX_TEST_ONLY = True

CELERY_BROKER_URL = "memory://"
CELERY_RESULT_BACKEND = "cache+memory://"
CELERY_BEAT_SCHEDULE = {}
AI_CHAT_RESEARCH_SOURCE_WORKSPACE_ENABLED = False
AI_CHAT_RESEARCH_SHARED_AUTH_STATE = False
RESEARCH_ENABLED = False
RESEARCH_LIVE_MODE = False
RESEARCH_FIXTURE_MODE = False
RESEARCH_DATABASE_ALIAS = "default"
RESEARCH_MODEL_CONFIG = {}
