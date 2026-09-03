from __future__ import annotations

from datetime import date

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class GraphMigrationRoundTripTests(TransactionTestCase):
    databases = {"default"}
    serialized_rollback = False
    migrate_from = ("ai_knowledge", "0004_knowledgereviewdecision")
    migrate_to = (
        "ai_knowledge",
        "0008_knowledgerelationcandidate_ai_kn_graph_candidate_eligible_context_and_more",
    )

    def test_existing_r2_database_survives_graph_apply_and_rollback(self):
        if connection.vendor != "postgresql":
            self.skipTest("Graph migration round-trip is a PostgreSQL-only contract test")
        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_from])
        old_apps = executor.loader.project_state([self.migrate_from]).apps
        document_model = old_apps.get_model("ai_knowledge", "KnowledgeDocument")
        document_model.objects.create(
            tenant_key="public",
            corpus_id="migration-roundtrip",
            ticker="FPT",
            period_end=date(2025, 12, 31),
            report_type="annual_audited_financial_statement",
            consolidated=True,
        )

        try:
            executor = MigrationExecutor(connection)
            executor.migrate([self.migrate_to])
            migrated_apps = executor.loader.project_state([self.migrate_to]).apps
            migrated_document = migrated_apps.get_model("ai_knowledge", "KnowledgeDocument")
            self.assertEqual(migrated_document.objects.filter(corpus_id="migration-roundtrip").count(), 1)
            self.assertIn("ai_knowledge_graph_entities", connection.introspection.table_names())

            executor = MigrationExecutor(connection)
            executor.migrate([self.migrate_from])
            rolled_back_apps = executor.loader.project_state([self.migrate_from]).apps
            rolled_back_document = rolled_back_apps.get_model("ai_knowledge", "KnowledgeDocument")
            self.assertEqual(rolled_back_document.objects.filter(corpus_id="migration-roundtrip").count(), 1)
            self.assertNotIn("ai_knowledge_graph_entities", connection.introspection.table_names())
        finally:
            MigrationExecutor(connection).migrate([self.migrate_to])
