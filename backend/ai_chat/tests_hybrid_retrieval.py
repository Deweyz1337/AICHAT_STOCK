from dataclasses import replace
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings

from ai_chat.infrastructure.hybrid_retrieval import (
    ChatHybridSearchRepository, LocalQueryEncoder, chat_search_repository,
)
from ai_knowledge.application.ports import RetrievalFilter, RetrievedChunk


class HybridRetrievalTests(SimpleTestCase):
    def setUp(self):
        self.filters = RetrievalFilter("tenant-a", "corpus-a", ticker="SSI",
            period_end=date(2025, 12, 31), consolidated=True, answer_eligible_only=True,
            knowledge_as_of=date(2026, 3, 28))
        self.row = RetrievedChunk("chunk-1", "version-1", "SSI", "2025-12-31", "annual", True,
            50, 50, "note", "financial_note_table", "cho vay ký quỹ", 0.8, "source", "source.md", {})
        self.lexical = Mock(database_alias="default")
        self.vector = Mock()
        self.encoder = Mock()
        self.encoder.encode.return_value = [1.0] + [0.0] * 1023
        self.repo = ChatHybridSearchRepository(self.lexical, self.vector, self.encoder)
        self.repo.active_index = Mock(return_value=SimpleNamespace(index_id="active-index"))

    def test_vector_recovers_lexical_miss_with_identical_filters_and_trace(self):
        self.lexical.search_text.return_value = ()
        self.vector.search_vector.return_value = (self.row,)
        result = self.repo.search_text("margin lending", self.filters)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].chunk_id, self.row.chunk_id)
        self.assertEqual(result[0].metadata["retrieval"]["vector_count"], 1)
        self.assertIs(self.lexical.search_text.call_args.args[1], self.filters)
        self.assertIs(self.vector.search_vector.call_args.args[1], self.filters)
        self.assertEqual(self.vector.search_vector.call_args.kwargs["index_id"], "active-index")

    def test_shared_hits_are_deduplicated(self):
        self.lexical.search_text.return_value = (self.row,)
        self.vector.search_vector.return_value = (self.row,)
        result = self.repo.search_text("margin", self.filters)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].metadata["retrieval"]["lexical_rank"], 1)
        self.assertEqual(result[0].metadata["retrieval"]["vector_rank"], 1)

    def test_encoder_outage_is_not_silent_lexical_fallback(self):
        self.encoder.encode.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.repo.search_text("margin", self.filters)
        self.lexical.search_text.assert_not_called()

    def test_missing_active_index_is_not_staged_fallback(self):
        self.repo.active_index.side_effect = ValueError("missing active index")
        with self.assertRaises(ValueError):
            self.repo.search_text("margin", self.filters)
        self.encoder.encode.assert_not_called()

    def test_encoder_revision_and_preprocessing_must_match(self):
        metadata = dict(model_id="BAAI/bge-m3", revision="revision-a", dimension=1024,
            max_sequence_length=2048, normalize_embeddings=True, query_prefix="", document_prefix="")
        index = SimpleNamespace(model_id="BAAI/bge-m3", model_revision="revision-a", dimension=1024,
            manifest={"preprocessing": metadata})
        LocalQueryEncoder.verify(metadata, index)
        for key, value in (("revision", "other"), ("query_prefix", "other"), ("normalize_embeddings", False)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                LocalQueryEncoder.verify({**metadata, key: value}, index)

    def test_non_finite_and_unnormalized_embeddings_rejected(self):
        encoder = LocalQueryEncoder()
        with patch.object(encoder, "verify"), patch.object(encoder, "request") as request:
            for vector in ([float("nan")] * 1024, [0.0] * 1024, [1.0] * 3):
                request.return_value = {"embedding": vector}
                with self.assertRaises(ValueError):
                    encoder.encode("margin", Mock())

    def test_typed_candidates_keep_structural_operands_and_add_vector_hit(self):
        from ai_chat.tests_request_retrieval import _table
        old = _table(version="structural")
        new = _table(version="vector")
        self.lexical.iter_typed_tables.return_value = (old,)
        self.repo.search_text = Mock(return_value=(replace(self.row, metadata={"typed_table_contract_v2": new.as_dict()}),))
        result = self.repo.search_typed_tables("doanh thu", self.filters)
        self.assertEqual({table.table_id for table in result}, {old.table_id, new.table_id})

    def test_publication_verification_is_preserved(self):
        self.lexical.source_publications.return_value = {"v1": "2026-03-27"}
        self.assertEqual(self.repo.source_publications(self.filters, ("v1",)), {"v1": "2026-03-27"})

    @override_settings(AI_CHAT_R2_HYBRID_ENABLED=True)
    def test_default_r2_wiring_uses_hybrid_for_numeric_and_qualitative(self):
        from ai_chat.infrastructure.knowledge import DjangoFinancialNoteKnowledgeRepositoryV2
        self.assertIsInstance(chat_search_repository(), ChatHybridSearchRepository)
        adapter = DjangoFinancialNoteKnowledgeRepositoryV2()
        self.assertIsInstance(adapter.repository, ChatHybridSearchRepository)
        self.assertIs(adapter.qualitative.repository, adapter.repository)

    @override_settings(AI_CHAT_R2_HYBRID_ENABLED=True)
    def test_readiness_fails_when_hybrid_worker_is_unavailable(self):
        from ai_chat.runtime import runtime_status
        with patch("ai_chat.runtime._probe_database", return_value=(True, None)), \
             patch("ai_chat.runtime._probe_cache", return_value=(True, None)), \
             patch("ai_chat.runtime.validate_runtime_config", return_value=[]), \
             patch("ai_chat.infrastructure.hybrid_retrieval.hybrid_readiness", return_value={"ok": False, "mode": "hybrid"}):
            self.assertFalse(runtime_status(probe_broker=False)["ready"])
