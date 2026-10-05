"""Disposable SQLite profile for the default-off, staged G2 UI test snapshot."""

import os
from pathlib import Path

from .settings_chat_r2_e2e import *  # noqa: F401,F403


G2_UI_TEST_ROOT = Path(r"D:\VSCode\AICHAT_STOCK\output\r3_g2_ui_20261005")
G2_UI_TEST_ROOT.mkdir(parents=True, exist_ok=True)
G2_UI_TEST_DB = G2_UI_TEST_ROOT / "chat-g2-test.sqlite3"
AI_CHAT_G2_MAIN_WAREHOUSE_ENABLED = (
    os.getenv("AI_CHAT_G2_MAIN_WAREHOUSE_ENABLED", "false").casefold()
    in {"1", "true", "yes", "on"}
)
_R2_KNOWLEDGE_DATABASE = dict(DATABASES["knowledge"])
_G2_SQLITE_DATABASE = {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": str(G2_UI_TEST_DB),
    "CONN_MAX_AGE": 0,
}
DATABASES = {
    "default": dict(_G2_SQLITE_DATABASE),
    # Keep R2 on the existing configured PostgreSQL corpus. Chat turns and
    # the inactive G2 test snapshots remain isolated in the SQLite default.
    "knowledge": (
        _R2_KNOWLEDGE_DATABASE
        if AI_CHAT_G2_MAIN_WAREHOUSE_ENABLED
        else dict(_G2_SQLITE_DATABASE)
    ),
}

DEBUG = True
ALLOWED_HOSTS = list(dict.fromkeys([*ALLOWED_HOSTS, "127.0.0.1", "localhost"]))
CSRF_TRUSTED_ORIGINS = list(dict.fromkeys([
    *CSRF_TRUSTED_ORIGINS,
    "http://127.0.0.1:5179",
    "http://localhost:5179",
]))

AI_CHAT_V2_ENABLED = True
AI_CHAT_V2_ASYNC_EXECUTION = False
AI_CHAT_LOCAL_FIXTURES = False
AI_CHAT_LOCAL_STRUCTURED_R1 = True
AI_CHAT_AUTO_SYNC_LOCAL_R1 = False
# Use the existing lexical V2 document path in this disposable test profile.
# Hybrid/vector retrieval stays off, so no embedding service is contacted.
AI_CHAT_R2_DOCUMENT_ENABLED = True
AI_CHAT_R2_HYBRID_ENABLED = False
AI_KNOWLEDGE_TYPED_TABLE_QA_V2_ENABLED = True
AI_CHAT_R3_RELATIONSHIP_ENABLED = True
# This isolated profile uses only the three reviewed, inactive G2 snapshots.
# Their own admission, tenant, source-time and citation guards remain active.
AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED = True
# Existing R1 auxiliary ports are wired through a read-only PostgreSQL gate.
# The current SQLite profile returns typed empty results until that source DB
# is configured; it never routes CLAW SQL into the Chat-state database.
AI_CHAT_G2_TEST_R1_AUXILIARY_PORTS_ENABLED = True
AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC = 45
AI_CHAT_SEMANTIC_PLANNER_ENABLED = False
AI_CHAT_SEMANTIC_PLANNER_MODE = "shadow"
AI_CHAT_STRUCTURED_DATABASE_ALIAS = (
    "knowledge" if AI_CHAT_G2_MAIN_WAREHOUSE_ENABLED else "default"
)
AI_KNOWLEDGE_DATABASE_ALIAS = "knowledge"
AI_CHAT_G2_UI_TEST_DATABASE_ALIAS = "default"
CLAWDATA_DATABASE_ALIAS = "default"
DATABASE_ROUTERS = (
    ["ai_knowledge.db_router.AIKnowledgeDatabaseRouter"]
    if AI_CHAT_G2_MAIN_WAREHOUSE_ENABLED
    else []
)
MIGRATION_MODULES = {"ai_knowledge": None, "clawdata": None}
AI_CHAT_STRUCTURED_DATABASE_REQUIRED = False
AI_CHAT_KNOWLEDGE_DATABASE_REQUIRED = False
AI_CHAT_G2_UI_TEST_MANIFEST = str(G2_UI_TEST_ROOT / "approved_vsh_manifest001.json")
AI_CHAT_G2_UI_TEST_MANIFEST_SHA256 = "448dc54e596f6b4639a7dfe192281c1aab7277cf3e53cd2aa96509fdf11024e3"
