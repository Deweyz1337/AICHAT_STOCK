"""Live R2 hybrid retrieval using the published index and a local encoder.

The encoder is a separate process; ASGI never imports torch. Missing or
incompatible dependencies are errors, never an unreported lexical fallback.
"""
from dataclasses import replace
import json
import math
from urllib.parse import urlparse
from urllib.request import Request, ProxyHandler, build_opener

from django.conf import settings

from ai_knowledge.application.hybrid import HybridKnowledgeSearchService
from ai_knowledge.application.typed_tables import TypedFinancialTable
from ai_knowledge.infrastructure.repository import (
    DjangoKnowledgeSearchRepository, DjangoKnowledgeVectorSearchRepository,
)
from ai_knowledge.models import KnowledgeEmbeddingIndex


class LocalQueryEncoder:
    def request(self, path, payload=None):
        endpoint = str(getattr(settings, "AI_CHAT_EMBEDDING_URL", "http://127.0.0.1:8011")).rstrip("/")
        parsed = urlparse(endpoint)
        if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.username or parsed.password:
            raise ValueError("Embedding endpoint must be a local loopback HTTP service")
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        request = Request(endpoint + path, data=body, headers={"Content-Type": "application/json"})
        with build_opener(ProxyHandler({})).open(request, timeout=15) as response:
            return json.loads(response.read(100_000))

    @staticmethod
    def verify(metadata, index):
        preprocessing = index.manifest.get("preprocessing", {})
        expected = {
            "model_id": index.model_id, "revision": index.model_revision,
            "dimension": index.dimension,
            "max_sequence_length": preprocessing.get("max_sequence_length"),
            "normalize_embeddings": preprocessing.get("normalize_embeddings"),
            "query_prefix": preprocessing.get("query_prefix", ""),
            "document_prefix": preprocessing.get("document_prefix", ""),
        }
        if any(metadata.get(key) != value for key, value in expected.items()):
            raise ValueError("Query encoder does not match the active index")

    def encode(self, query, index):
        result = self.request("/encode", {"text": query})
        self.verify(result, index)
        vector = result.get("embedding", [])
        if len(vector) != 1024 or not all(isinstance(v, (float, int)) and math.isfinite(v) for v in vector):
            raise ValueError("Invalid query embedding")
        if abs(sum(v * v for v in vector) - 1) > 0.002:
            raise ValueError("Query embedding is not normalized")
        return vector


class ChatHybridSearchRepository:
    def __init__(self, lexical=None, vector=None, encoder=None):
        self.lexical = lexical or DjangoKnowledgeSearchRepository()
        self.database_alias = self.lexical.database_alias
        self.vector = vector or DjangoKnowledgeVectorSearchRepository(database_alias=self.database_alias)
        self.encoder = encoder or LocalQueryEncoder()
        self.service = HybridKnowledgeSearchService(self.lexical, self.vector)

    def active_index(self, filters):
        index = KnowledgeEmbeddingIndex.objects.using(self.database_alias).get(
            tenant_key=filters.tenant_key, corpus_id=filters.corpus_id,
            status=KnowledgeEmbeddingIndex.Status.ACTIVE, dimension=1024, distance_metric="cosine",
        )
        if not index.expected_chunk_count or index.expected_chunk_count != index.embedded_chunk_count:
            raise ValueError("Active embedding index is incomplete")
        return index

    def search_text(self, query, filters, *, limit=10):
        if not str(query).strip():
            return ()
        index = self.active_index(filters)
        embedding = self.encoder.encode(query, index)
        result = self.service.search(query, embedding, filters, index_id=index.index_id,
            limit=limit, channel_limit=max(20, min(limit, 50)))
        return tuple(replace(row.chunk, rank=row.fusion_score, metadata={
            **(row.chunk.metadata or {}), "retrieval": {
                "mode": "hybrid", "index_id": index.index_id,
                "lexical_count": result.lexical_count, "vector_count": result.vector_count,
                "channels": row.matched_channels, "lexical_rank": row.lexical_rank,
                "vector_rank": row.vector_rank, "vector_similarity": row.vector_similarity,
            },
        }) for row in result.chunks)

    def iter_typed_tables(self, filters, **kwargs):
        return self.lexical.iter_typed_tables(filters, **kwargs)

    def source_publications(self, filters, version_ids):
        return self.lexical.source_publications(filters, version_ids)

    def search_typed_tables(self, query, filters, *, limit=50, **kwargs):
        # Keep structurally selected tables as well: dense similarity must not
        # evict operands required by a comparison or multi-table calculation.
        rows = self.search_text(query, filters, limit=limit)
        tables = list(self.iter_typed_tables(filters, limit=limit, **kwargs))
        seen = {table.table_id for table in tables}
        for row in rows:
            payload = (row.metadata or {}).get("typed_table_contract_v2")
            if not isinstance(payload, dict):
                continue
            table = TypedFinancialTable.from_dict(payload)
            if table.searchable and table.table_id not in seen:
                seen.add(table.table_id)
                tables.append(table)
        return tuple(tables)


def chat_search_repository():
    if getattr(settings, "AI_CHAT_R2_HYBRID_ENABLED", False):
        return ChatHybridSearchRepository()
    return DjangoKnowledgeSearchRepository()


def hybrid_readiness():
    from ai_knowledge.application.ports import RetrievalFilter
    try:
        repository = ChatHybridSearchRepository()
        index = repository.active_index(RetrievalFilter(
            tenant_key="public", corpus_id=settings.AI_KNOWLEDGE_CORPUS_ID))
        repository.encoder.verify(repository.encoder.request("/health"), index)
        return {"ok": True, "mode": "hybrid", "index_id": index.index_id,
                "embedded_chunk_count": index.embedded_chunk_count}
    except Exception as error:
        return {"ok": False, "mode": "hybrid", "error": type(error).__name__}
