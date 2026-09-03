"""Disposable PostgreSQL settings for R3 model and migration tests.

The production-like local profile has two aliases pointing to one database.
For schema tests we deliberately collapse them to one test-database alias so
the Django test runner creates and migrates exactly one disposable database.
"""

from .settings_chat_r2_e2e import *  # noqa: F401,F403


_GRAPH_TEST_DATABASE = dict(DATABASES["knowledge"])  # noqa: F405
DATABASES = {"default": _GRAPH_TEST_DATABASE}
AI_KNOWLEDGE_DATABASE_ALIAS = "default"
AI_CHAT_STRUCTURED_DATABASE_ALIAS = "default"
DATABASE_ROUTERS = ["ai_knowledge.db_router.AIKnowledgeDatabaseRouter"]
