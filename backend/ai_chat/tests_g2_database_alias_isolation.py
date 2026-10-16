from __future__ import annotations

import os
from copy import deepcopy

from django.conf import settings
from django.test import SimpleTestCase

from config import settings_chat_g2_test, settings_chat_r2_e2e
from ai_chat.infrastructure.g2_test_snapshot_repository import _snapshot_database_alias


class G2ChatDatabaseAliasIsolationTests(SimpleTestCase):
    def test_chat_state_and_snapshot_stay_on_disposable_sqlite(self):
        self.assertEqual(settings.DATABASES["default"]["ENGINE"], "django.db.backends.sqlite3")
        self.assertEqual(settings.AI_CHAT_G2_UI_TEST_DATABASE_ALIAS, "default")
        self.assertEqual(_snapshot_database_alias(), "default")
        self.assertEqual(settings.DATABASES["default"]["NAME"], str(settings.G2_UI_TEST_DB))

    def test_knowledge_and_r1_projection_use_inherited_postgres_config(self):
        if settings.AI_CHAT_G2_MAIN_WAREHOUSE_ENABLED:
            self.assertEqual(settings.DATABASES["knowledge"]["ENGINE"], "django.db.backends.postgresql")
            for key in ("ENGINE", "NAME", "USER", "PASSWORD", "HOST", "PORT", "CONN_MAX_AGE"):
                self.assertEqual(
                    settings.DATABASES["knowledge"].get(key),
                    settings_chat_r2_e2e.DATABASES["knowledge"].get(key),
                    key,
                )
            self.assertEqual(settings.AI_CHAT_STRUCTURED_DATABASE_ALIAS, "knowledge")
            self.assertIn("ai_knowledge.db_router.AIKnowledgeDatabaseRouter", settings.DATABASE_ROUTERS)
            self.assertIn(
                "default_transaction_read_only=on",
                settings.DATABASES["knowledge"]["OPTIONS"]["options"],
            )
        else:
            self.assertEqual(settings.DATABASES["knowledge"], settings.DATABASES["default"])
            self.assertEqual(settings.AI_CHAT_STRUCTURED_DATABASE_ALIAS, "default")
            self.assertNotIn("ai_knowledge.db_router.AIKnowledgeDatabaseRouter", settings.DATABASE_ROUTERS)
        self.assertEqual(settings.AI_KNOWLEDGE_DATABASE_ALIAS, "knowledge")
        self.assertFalse(settings.AI_CHAT_AUTO_SYNC_LOCAL_R1)

    def test_hybrid_environment_gate_has_all_four_warehouse_states(self):
        states = (
            (False, "false", False),
            (False, "true", False),
            (True, "false", False),
            (True, "true", True),
        )
        for warehouse_enabled, requested_hybrid, expected in states:
            with self.subTest(warehouse=warehouse_enabled, hybrid=requested_hybrid):
                self.assertEqual(
                    settings_chat_g2_test._hybrid_enabled(warehouse_enabled, requested_hybrid),
                    expected,
                )

    def test_read_only_warehouse_alias_does_not_mutate_inherited_config(self):
        original = settings_chat_r2_e2e.DATABASES["knowledge"]
        before = deepcopy(original)
        configured = settings_chat_g2_test._read_only_knowledge_database(original)
        self.assertEqual(configured["ENGINE"], "django.db.backends.postgresql")
        self.assertIn("default_transaction_read_only=on", configured["OPTIONS"]["options"])
        self.assertEqual(original, before)

    def test_read_only_option_merges_with_existing_postgres_options(self):
        configured = settings_chat_g2_test._read_only_knowledge_database({
            "ENGINE": "django.db.backends.postgresql",
            "OPTIONS": {"application_name": "g2-trial", "options": "-c statement_timeout=5000"},
        })
        self.assertEqual(configured["OPTIONS"]["application_name"], "g2-trial")
        self.assertIn("statement_timeout=5000", configured["OPTIONS"]["options"])
        self.assertIn("default_transaction_read_only=on", configured["OPTIONS"]["options"])

    def test_optional_services_remain_disabled_or_fail_closed(self):
        self.assertEqual(
            settings.AI_CHAT_R2_HYBRID_ENABLED,
            settings_chat_g2_test._hybrid_enabled(
                settings.AI_CHAT_G2_MAIN_WAREHOUSE_ENABLED,
                os.getenv("AI_CHAT_R2_HYBRID_ENABLED", "false"),
            ),
        )
        self.assertEqual(settings.CLAWDATA_DATABASE_ALIAS, "default")
