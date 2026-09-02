from django.test import SimpleTestCase

from ai_knowledge.management.commands.backfill_knowledge_search_vectors import (
    is_safe_evaluation_database,
)


class SearchVectorBackfillSafetyTests(SimpleTestCase):
    def test_allows_only_explicitly_isolated_database_names(self):
        for database_name in (
            "tradingweb_knowledge_r2_evaluation_1103_20260829",
            "tradingweb_knowledge_candidate_v4",
            "tradingweb_knowledge_local",
            "tradingweb_knowledge_handoff",
        ):
            with self.subTest(database_name=database_name):
                self.assertTrue(is_safe_evaluation_database(database_name))

    def test_rejects_generic_and_production_database_names(self):
        for database_name in (
            "",
            "postgres",
            "tradingweb_knowledge",
            "tradingweb_knowledge_production",
            "tradingweb_r2_combined_1103_e8_src_typed_candidate_20260826_prod",
        ):
            with self.subTest(database_name=database_name):
                self.assertFalse(is_safe_evaluation_database(database_name))
