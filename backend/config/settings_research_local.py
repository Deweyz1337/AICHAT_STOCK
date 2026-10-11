"""Standalone R4 sandbox; opt-in fixtures, separate SQLite and loopback host."""
from pathlib import Path
from .settings_research_test import *  # noqa: F403

R4_LOCAL_ROOT = Path(__file__).resolve().parents[2] / "output" / "r4_continuation_20261008" / "local"
R4_LOCAL_ROOT.mkdir(parents=True, exist_ok=True)
R4_DATABASE_PATH = Path(os.environ.get("R4_LOCAL_DATABASE", str(R4_LOCAL_ROOT / "research.sqlite3"))).resolve()
if not R4_DATABASE_PATH.is_relative_to(R4_LOCAL_ROOT.resolve()):
    raise ValueError("R4 local database must stay inside the isolated research directory")
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": str(R4_DATABASE_PATH)}}
RESEARCH_ENABLED = os.environ.get("R4_LOCAL_ENABLED") == "true"
RESEARCH_FIXTURE_MODE = os.environ.get("R4_LOCAL_FIXTURES") == "true"
R4_SESSION_FILE = R4_LOCAL_ROOT / "session.key"
try:
    with R4_SESSION_FILE.open("x", encoding="utf-8") as session_file:
        session_file.write(os.urandom(32).hex())
except FileExistsError:
    pass
SECRET_KEY = os.environ.get("R4_LOCAL_SESSION_KEY") or R4_SESSION_FILE.read_text(encoding="utf-8")
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
