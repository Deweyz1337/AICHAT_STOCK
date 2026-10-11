"""R4-only test profile. Never imports settings/.env or the R3 knowledge app."""
import os

SECRET_KEY = "r4-disposable-test-key"
DEBUG = False
USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
INSTALLED_APPS = ["django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions",
                  "django.contrib.messages", "django.contrib.staticfiles", "ai_chat.research_store"]
MIDDLEWARE = ["django.contrib.sessions.middleware.SessionMiddleware", "django.middleware.csrf.CsrfViewMiddleware",
              "django.contrib.auth.middleware.AuthenticationMiddleware", "django.contrib.messages.middleware.MessageMiddleware"]
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True,
              "OPTIONS": {"context_processors": ["django.template.context_processors.request",
                  "django.contrib.auth.context_processors.auth", "django.contrib.messages.context_processors.messages"]}}]
STATIC_URL = "/static/"
SESSION_COOKIE_NAME = "r4_fixture_session"
CSRF_COOKIE_NAME = "r4_fixture_csrf"
ROOT_URLCONF = "config.urls_research_local"
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
if os.environ.get("R4_TEST_PG_PORT"):
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql", "HOST": "127.0.0.1",
        "PORT": int(os.environ["R4_TEST_PG_PORT"]), "NAME": "r4_isolated",
        "USER": "r4_test", "PASSWORD": "", "CONN_MAX_AGE": 0,
        "TEST": {"NAME": "test_r4_isolated"},
    }}
    if os.environ.get("R4_TEST_PG_DB") == "test_r4_isolated":
        DATABASES["default"]["NAME"] = "test_r4_isolated"
RESEARCH_ENABLED = False
RESEARCH_FIXTURE_MODE = False
RESEARCH_PENDING_LIMIT = 2
RESEARCH_MAX_ALLOWANCE = "10.000000"
