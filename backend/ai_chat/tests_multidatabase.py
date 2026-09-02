from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from ai_knowledge.application.ports import RetrievalFilter
from ai_knowledge.db_router import AIKnowledgeDatabaseRouter
from ai_knowledge.infrastructure.repository import DjangoKnowledgeSearchRepository
from ai_chat.infrastructure.clawdata import ClawdataFinancialRepository
from clawdata.db import structured_database_alias


class MultiDatabaseRoutingTests(SimpleTestCase):
    def test_knowledge_router_isolates_r2_models(self):
        router = AIKnowledgeDatabaseRouter()
        knowledge = SimpleNamespace(_meta=SimpleNamespace(app_label="ai_knowledge"))
        chat = SimpleNamespace(_meta=SimpleNamespace(app_label="ai_chat"))

        with override_settings(AI_KNOWLEDGE_DATABASE_ALIAS="knowledge"):
            self.assertEqual(router.db_for_read(knowledge), "knowledge")
            self.assertEqual(router.db_for_write(knowledge), "knowledge")
            self.assertTrue(router.allow_migrate("knowledge", "ai_knowledge"))
            self.assertFalse(router.allow_migrate("default", "ai_knowledge"))
            self.assertFalse(router.allow_migrate("knowledge", "ai_chat"))
            self.assertIsNone(router.db_for_read(chat))

    def test_knowledge_repository_binds_eligible_queryset_to_explicit_alias(self):
        repository = DjangoKnowledgeSearchRepository(database_alias="knowledge")
        queryset = repository._eligible_queryset(
            RetrievalFilter("public", "corpus-v1"),
            database_alias=repository.database_alias,
        )

        self.assertEqual(queryset.db, "knowledge")

    @override_settings(CLAWDATA_DATABASE_ALIAS="structured")
    def test_clawdata_uses_configured_structured_alias(self):
        self.assertEqual(structured_database_alias(), "structured")

    @patch("ai_chat.infrastructure.clawdata.transaction.atomic")
    @patch("ai_chat.infrastructure.clawdata.structured_connection")
    def test_optional_ticker_universe_query_has_a_savepoint_boundary(
        self,
        structured_connection,
        atomic,
    ):
        connection = structured_connection.return_value
        connection.alias = "structured"
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchall.return_value = [("fpt",), ("ACB",)]

        universe = ClawdataFinancialRepository().ticker_universe()

        self.assertEqual(universe, {"FPT", "ACB"})
        atomic.assert_called_once_with(using="structured")
        cursor.execute.assert_called_once_with(
            "SELECT DISTINCT symbol FROM equity_core.stock_profile "
            "WHERE symbol IS NOT NULL"
        )

    def test_combined_profile_is_local_only_with_two_database_roles(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "config"
            / "settings_chat_r2_e2e.py"
        ).read_text(encoding="utf-8")

        self.assertIn('"default": dict(_KNOWLEDGE_DATABASE)', source)
        self.assertIn('"knowledge": dict(_KNOWLEDGE_DATABASE)', source)
        self.assertNotIn('"structured": _STRUCTURED_DATABASE', source)
        self.assertNotIn("CLAW_POSTGRES", source)
        self.assertIn('AI_CHAT_STRUCTURED_DATABASE_ALIAS = "default"', source)
        self.assertIn("AI_CHAT_LOCAL_STRUCTURED_R1 = not AI_CHAT_LOCAL_FIXTURES", source)
        self.assertIn("AI_CHAT_AUTO_SYNC_LOCAL_R1 = AI_CHAT_LOCAL_STRUCTURED_R1", source)
        self.assertIn('AI_KNOWLEDGE_DATABASE_ALIAS = "knowledge"', source)


class MultiDatabaseReadinessTests(SimpleTestCase):
    @override_settings(
        AI_CHAT_V2_ENABLED=True,
        AI_CHAT_V2_ASYNC_EXECUTION=False,
        AI_CHAT_STRUCTURED_DATABASE_REQUIRED=True,
        AI_CHAT_KNOWLEDGE_DATABASE_REQUIRED=True,
        AI_CHAT_STRUCTURED_DATABASE_ALIAS="default",
        AI_KNOWLEDGE_DATABASE_ALIAS="knowledge",
    )
    @patch("ai_chat.runtime.validate_runtime_config", return_value=[])
    @patch("ai_chat.runtime._probe_cache", return_value=(True, None))
    @patch("ai_chat.runtime._probe_knowledge_database", return_value=(True, None))
    @patch(
        "ai_chat.runtime._probe_structured_database",
        return_value=(False, "OperationalError"),
    )
    @patch("ai_chat.runtime._probe_database", return_value=(True, None))
    def test_readiness_fails_only_missing_required_structured_dependency(
        self,
        _default,
        _structured,
        _knowledge,
        _cache,
        _config,
    ):
        from ai_chat.runtime import runtime_status

        status = runtime_status(probe_broker=False)

        self.assertFalse(status["ready"])
        self.assertEqual(
            status["structured_database"],
            {
                "ok": False,
                "required": True,
                "alias": "default",
                "error": "OperationalError",
            },
        )
        self.assertEqual(
            status["knowledge_database"],
            {"ok": True, "required": True, "alias": "knowledge"},
        )
