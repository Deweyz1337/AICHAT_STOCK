"""Shared internal R4 state/source settings; no provider file or main settings import."""
import os
from pathlib import Path
import secrets
from .settings_research_test import *  # noqa: F401,F403

R4_LIVE_ROOT = Path(__file__).resolve().parents[2] / "output" / "r4_live_20261008"
R4_LOCAL_ROOT = R4_LIVE_ROOT / "local"
R4_LOCAL_ROOT.mkdir(parents=True, exist_ok=True)
R4_DATABASE_PATH = Path(os.environ.get("R4_LOCAL_DATABASE", str(R4_LOCAL_ROOT / "research.sqlite3"))).resolve()
if not R4_DATABASE_PATH.is_relative_to(R4_LOCAL_ROOT.resolve()):
    raise ValueError("R4 local state database must stay in the dedicated directory")
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": str(R4_DATABASE_PATH)}}
RESEARCH_DATABASE_ALIAS = "default"
RESEARCH_FIXTURE_MODE = False
RESEARCH_SOURCE_POLICY_FILE = str(R4_LIVE_ROOT / "source_policy.json")
RESEARCH_PREPARATION_DAILY_LIMIT = 20
RESEARCH_WAREHOUSE = {
    "host": os.environ.get("R4_KNOWLEDGE_HOST", "127.0.0.1"),
    "port": int(os.environ.get("R4_KNOWLEDGE_PORT", "15434")),
    "dbname": os.environ.get("R4_KNOWLEDGE_DB", "tradingweb_knowledge_r2_evaluation_1103_20260829"),
    "user": os.environ.get("R4_KNOWLEDGE_USER", "tradingweb_knowledge"),
    "password": os.environ.get("R4_KNOWLEDGE_PASSWORD", "local-knowledge-only"),
}
R4_SESSION_FILE = R4_LOCAL_ROOT / "session.key"
if not R4_SESSION_FILE.exists():
    try:
        with R4_SESSION_FILE.open("x", encoding="utf-8") as session_file:
            session_file.write(secrets.token_urlsafe(48))
    except FileExistsError:
        pass
SECRET_KEY = R4_SESSION_FILE.read_text(encoding="utf-8")
SESSION_COOKIE_NAME = "r4_live_session"
CSRF_COOKIE_NAME = "r4_live_csrf"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.PBKDF2PasswordHasher"]
