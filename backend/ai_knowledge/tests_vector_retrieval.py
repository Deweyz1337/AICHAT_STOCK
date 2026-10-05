from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from django.test import SimpleTestCase

from ai_knowledge.application.ports import RetrievalFilter
from ai_knowledge.infrastructure.repository import DjangoKnowledgeVectorSearchRepository


class ExactVectorRetrievalTests(SimpleTestCase):
    def test_distance_phase_returns_ids_then_hydrates_admitted_sources(self):
        ranked_query = MagicMock()
        ranked_query.filter.return_value = ranked_query
        ranked_query.annotate.return_value = ranked_query
        ranked_query.order_by.return_value = ranked_query
        ranked_query.values.return_value = ranked_query
        ranked_query.__getitem__.side_effect = lambda _key: ranked_query
        ranked_query.__iter__ = Mock(
            return_value=iter(
                (
                    {"chunk_id": "chunk-2", "distance": 0.1},
                    {"chunk_id": "chunk-1", "distance": 0.2},
                )
            )
        )

        source_chunk = SimpleNamespace(
            chunk_id="chunk-2",
            version=SimpleNamespace(
                version_id="version-2",
                document=SimpleNamespace(
                    ticker="VHM",
                    period_end=SimpleNamespace(isoformat=lambda: "2026-03-31"),
                    report_type="quarterly_financial_statement",
                    consolidated=True,
                ),
                source_uri="urn:version-2",
                source_file="VHM.md",
                source_metadata={},
            ),
            page_start=127,
            page_end=127,
            section_path="24. VAY",
            section_type="financial_note",
            content="Ngân hàng TMCP Quân đội | 1.706.250",
            metadata={},
        )
        hydration_query = Mock()
        hydration_query.filter.return_value = (source_chunk,)
        eligible_query = Mock()
        eligible_query.values.return_value = "eligible-chunk-ids"
        index_manager = Mock()
        index_manager.get.return_value = SimpleNamespace(pk="index-pk")
        embedding_manager = Mock()
        embedding_manager.using.return_value = ranked_query
        filters = RetrievalFilter(
            "public",
            "corpus",
            answer_eligible_only=True,
        )

        with patch(
            "ai_knowledge.infrastructure.repository.connections"
        ) as connections, patch(
            "ai_knowledge.infrastructure.repository.KnowledgeEmbeddingIndex.objects",
            index_manager,
        ), patch(
            "ai_knowledge.infrastructure.repository.KnowledgeChunkEmbedding.objects",
            embedding_manager,
        ), patch(
            "ai_knowledge.infrastructure.repository.DjangoKnowledgeSearchRepository._eligible_queryset",
            side_effect=(eligible_query, hydration_query),
        ) as eligible_queryset:
            connections.__getitem__.return_value.vendor = "postgresql"
            repository = DjangoKnowledgeVectorSearchRepository(database_alias="default")
            results = repository.search_vector(
                [1.0] + [0.0] * 1023,
                filters,
                index_id="index-id",
                limit=2,
            )

        self.assertEqual([item.chunk_id for item in results], ["chunk-2"])
        self.assertEqual(results[0].rank, 0.9)
        ranked_query.values.assert_called_once_with("chunk_id", "distance")
        self.assertEqual(
            ranked_query.order_by.call_args.args,
            ("distance", "chunk_id"),
        )
        embedding_manager.using.assert_called_once_with("default")
        self.assertEqual(eligible_queryset.call_count, 2)
