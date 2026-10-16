"""Run bounded Chat tests without secrets, historical runtimes or network I/O.

Usage: python -B scripts/run_chat_integration_offline.py [--profile integration|complex]
       test ai_chat.tests_integration_offline_profile --noinput
The integration profile keeps R4 off; the complex profile is fixture-test-only.
This process guard complements isolated SQLite tests; it proves no native service.
"""
from __future__ import annotations

import builtins
import io
import os
import platform
import socket
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

# The stdlib probes the Windows version through a read-only child once.
# Warm it before applying the blanket application-subprocess prohibition.
platform.uname()

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
profile = "integration"
if len(sys.argv) > 2 and sys.argv[1] == "--profile":
    profile = sys.argv[2]
    del sys.argv[1:3]
profiles = {
    "integration": "config.settings_chat_integration_offline",
    "complex": "config.settings_complex_chat_test",
}
if profile not in profiles or len(sys.argv) < 2 or sys.argv[1] not in {"test", "check", "makemigrations", "--verify-guards"}:
    raise SystemExit("Use --profile integration|complex with test, check, or makemigrations --check --dry-run.")
if any(arg == "--settings" or arg.startswith("--settings=") for arg in sys.argv[1:]):
    raise SystemExit("The offline runner owns its settings; --settings is forbidden.")
if sys.argv[1] == "makemigrations" and not {"--check", "--dry-run"} <= set(sys.argv):
    raise SystemExit("Only makemigrations --check --dry-run is allowed.")
os.environ["DJANGO_SETTINGS_MODULE"] = profiles[profile]
for name in ("R4_TEST_PG_PORT", "R4_TEST_PG_DB", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(name, None)

original_import = builtins.__import__
original_open = builtins.open
original_io_open = io.open

def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
    package = (globals or {}).get("__package__", "")
    if name == "dotenv" or name.startswith("dotenv.") or name == "config.settings" \
            or (name == "settings" and level and package == "config"):
        raise RuntimeError("FORBIDDEN_SETTINGS_OR_DOTENV_IMPORT")
    return original_import(name, globals, locals, fromlist, level)

def check_path(file):
    if isinstance(file, (str, bytes, os.PathLike)):
        path = Path(os.fsdecode(file)).resolve()
        if path.name == ".env" or "private_provider" in str(path).lower():
            raise RuntimeError("FORBIDDEN_SECRET_READ")
        # Legacy evidence may be inspected statically but cannot become live
        # source/config/code implicitly in this offline acceptance process.
        if ROOT / "output" in path.parents or (
            "output" in {part.casefold() for part in path.parts} and ROOT not in path.parents
        ):
            raise RuntimeError("FORBIDDEN_HISTORICAL_RUNTIME_EVIDENCE_READ")

def guarded_open(file, *args, **kwargs):
    check_path(file)
    return original_open(file, *args, **kwargs)

def guarded_io_open(file, *args, **kwargs):
    check_path(file)
    return original_io_open(file, *args, **kwargs)

builtins.__import__ = guarded_import
builtins.open = guarded_open
io.open = guarded_io_open

def audit(event, args):
    if event == "open":
        check_path(args[0])
    if event == "import" and (args[0] == "config.settings" or args[0] == "dotenv" or args[0].startswith("dotenv.")):
        raise RuntimeError("FORBIDDEN_SETTINGS_OR_DOTENV_IMPORT")
    if event == "socket.connect":
        # Windows asyncio implements its private wakeup pipe with a local
        # socket pair. Permit only the stdlib's newly-owned pair, never a
        # general loopback connection to a backend or shared service.
        frame = sys._getframe(1)
        while frame:
            if frame.f_code.co_name == "_fallback_socketpair" and frame.f_code.co_filename == socket.__file__:
                local = frame.f_locals
                listener = local.get("lsock")
                if local.get("csock") is args[0] and listener is not None and listener.getsockname() == args[1]:
                    return
            frame = frame.f_back
        raise RuntimeError("OFFLINE_NETWORK_EGRESS_DENIED")
    if event in {"socket.getaddrinfo", "socket.sendto"}:
        raise RuntimeError("OFFLINE_NETWORK_EGRESS_DENIED")
    if event == "subprocess.Popen":
        raise RuntimeError("OFFLINE_CHILD_PROCESS_DENIED")
    if event == "sqlite3.connect":
        db = str(args[0])
        uri = urlsplit(db)
        in_memory = db.startswith("file:memorydb_") and parse_qs(uri.query).get("mode") == ["memory"]
        if db != ":memory:" and not in_memory:
            raise RuntimeError("NON_DISPOSABLE_DATABASE_DENIED")

sys.addaudithook(audit)
if sys.argv[1] == "--verify-guards":
    import asyncio
    import sqlite3
    import subprocess
    from importlib.machinery import SourceFileLoader

    def denied(label, callback, expected):
        try:
            callback()
        except RuntimeError as exc:
            if str(exc) == expected:
                print("PASS", label)
                return
            raise
        raise RuntimeError("Guard did not reject " + label)

    dummy_env = ROOT / "__offline_guard_fixture__" / ".env"
    denied("low-level .env read", lambda: os.open(dummy_env, os.O_RDONLY), "FORBIDDEN_SECRET_READ")
    denied("import-loader .env read", lambda: SourceFileLoader("offline_fixture", str(dummy_env)).get_data(str(dummy_env)), "FORBIDDEN_SECRET_READ")
    denied("historical runtime read", lambda: os.open(ROOT / "output" / "__offline_guard_fixture__.py", os.O_RDONLY), "FORBIDDEN_HISTORICAL_RUNTIME_EVIDENCE_READ")
    denied("main settings import", lambda: __import__("config.settings"), "FORBIDDEN_SETTINGS_OR_DOTENV_IMPORT")
    denied("dotenv import", lambda: __import__("dotenv"), "FORBIDDEN_SETTINGS_OR_DOTENV_IMPORT")
    with socket.socket() as probe:
        denied("loopback service connect", lambda: probe.connect(("127.0.0.1", 9)), "OFFLINE_NETWORK_EGRESS_DENIED")
    denied("child process", lambda: subprocess.run([sys.executable, "-c", "pass"], check=False), "OFFLINE_CHILD_PROCESS_DENIED")
    denied("persistent sqlite", lambda: sqlite3.connect(str(ROOT / "__offline_guard_fixture__.sqlite3")), "NON_DISPOSABLE_DATABASE_DENIED")
    denied("persistent sqlite URI", lambda: sqlite3.connect("file:memorydb_denied?mode=rwc", uri=True), "NON_DISPOSABLE_DATABASE_DENIED")
    sqlite3.connect(":memory:").close()
    sqlite3.connect("file:memorydb_guard?mode=memory&cache=shared", uri=True).close()

    async def wakeup_check():
        await asyncio.sleep(0)

    asyncio.run(wakeup_check())
    print("PASS disposable memory databases and owned asyncio socketpair")
    raise SystemExit(0)

from django.conf import settings

if "config.settings" in sys.modules or not all(
    db["ENGINE"] == "django.db.backends.sqlite3" and db["NAME"] == ":memory:"
    for db in settings.DATABASES.values()
):
    raise RuntimeError("OFFLINE_SETTINGS_OR_DATABASE_CONFIGURATION_INVALID")
from django.core.management import execute_from_command_line

execute_from_command_line(["guarded_django", *sys.argv[1:]])
