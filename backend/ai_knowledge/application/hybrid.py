from __future__ import annotations

from dataclasses import dataclass
from math import sqrt

from ai_knowledge.application.candidates import (
    CandidateUnionBuilder,
    merge_retrieval_variants,
)
from ai_knowledge.application.ports import RetrievalFilter, RetrievedChunk
from ai_knowledge.application.query_policy import RetrievalRoute
from ai_knowledge.application.structure_prior import (
    FinancialStatementStructurePriorV1,
)


@dataclass(frozen=True)
class HybridRetrievedChunk:
    chunk: RetrievedChunk
    fusion_score: float
    lexical_rank: int | None
    vector_rank: int | None
    vector_similarity: float | None
    lexical_score: float | None = None
    matched_channels: tuple[str, ...] = ()


@dataclass(frozen=True)
class HybridRetrievalResult:
    chunks: tuple[HybridRetrievedChunk, ...]
    lexical_count: int
    vector_count: int
    max_lexical_score: float | None
    max_vector_similarity: float | None
    insufficient_evidence: bool


class HybridKnowledgeSearchService:
    """Deterministic weighted RRF over independently filtered FTS/vector channels."""

    def __init__(self, lexical_repository, vector_repository):
        self.lexical_repository = lexical_repository
        self.vector_repository = vector_repository
        self.candidate_builder = CandidateUnionBuilder()
        self.structure_prior = FinancialStatementStructurePriorV1()

    def search(
        self,
        query: str,
        query_embedding: list[float],
        filters: RetrievalFilter,
        *,
        index_id: str,
        limit: int = 10,
        channel_limit: int = 20,
        lexical_weight: float = 0.5,
        vector_weight: float = 1.0,
        rrf_k: int = 60,
        insufficient_lexical_threshold: float | None = None,
        insufficient_similarity_threshold: float | None = None,
        route: RetrievalRoute | str | None = None,
    ) -> HybridRetrievalResult:
        lexical = self.lexical_repository.search_text(query, filters, limit=channel_limit)
        vector = self.vector_repository.search_vector(query_embedding, filters, index_id=index_id, limit=channel_limit)
        candidate_union = self.candidate_builder.build(
            lexical,
            vector,
            channel_limit=channel_limit,
            lexical_weight=lexical_weight,
            vector_weight=vector_weight,
            rrf_k=rrf_k,
        )
        candidate_rows = candidate_union.candidates
        if route is not None:
            candidate_rows = self.structure_prior.apply(
                candidate_rows,
                route,
                content=lambda row: row.chunk.content,
            )
        fused = tuple(
            HybridRetrievedChunk(
                chunk=row.chunk,
                fusion_score=row.preliminary_score,
                lexical_rank=row.lexical_rank,
                vector_rank=row.vector_rank,
                vector_similarity=row.vector_similarity,
                lexical_score=row.lexical_score,
                matched_channels=row.matched_channels,
            )
            for row in candidate_rows
        )
        max_similarity = max((row.rank for row in vector), default=None)
        max_lexical_score = max((row.rank for row in lexical), default=None)
        insufficient = False
        if insufficient_lexical_threshold is not None and insufficient_similarity_threshold is not None:
            lexical_supported = (
                max_lexical_score is not None and max_lexical_score >= insufficient_lexical_threshold
            )
            vector_supported = max_similarity is not None and max_similarity >= insufficient_similarity_threshold
            insufficient = not lexical_supported and not vector_supported
        elif insufficient_similarity_threshold is not None:
            insufficient = not lexical and (max_similarity is None or max_similarity < insufficient_similarity_threshold)
        return HybridRetrievalResult(
            chunks=tuple(fused[: max(1, min(limit, 50))]),
            lexical_count=len(lexical),
            vector_count=len(vector),
            max_lexical_score=max_lexical_score,
            max_vector_similarity=max_similarity,
            insufficient_evidence=insufficient,
        )

    def search_variants(
        self,
        queries: tuple[str, ...],
        query_embeddings: tuple[list[float], ...],
        filters: RetrievalFilter,
        *,
        index_id: str,
        limit: int = 10,
        channel_limit: int = 20,
        lexical_weight: float = 0.5,
        vector_weight: float = 1.0,
        rrf_k: int = 60,
        route: RetrievalRoute | str | None = None,
    ) -> HybridRetrievalResult:
        """Search bounded alias alternatives without diluting one embedding."""

        if not queries or len(queries) != len(query_embeddings):
            raise ValueError("queries and query_embeddings must be non-empty and aligned")
        lexical = merge_retrieval_variants(
            tuple(
                self.lexical_repository.search_text(query, filters, limit=channel_limit)
                for query in queries
            ),
            limit=channel_limit,
        )
        vector = merge_retrieval_variants(
            tuple(
                self.vector_repository.search_vector(
                    embedding,
                    filters,
                    index_id=index_id,
                    limit=channel_limit,
                )
                for embedding in query_embeddings
            ),
            limit=channel_limit,
        )
        candidate_union = self.candidate_builder.build(
            lexical,
            vector,
            channel_limit=channel_limit,
            lexical_weight=lexical_weight,
            vector_weight=vector_weight,
            rrf_k=rrf_k,
        )
        candidate_rows = candidate_union.candidates
        if route is not None:
            candidate_rows = self.structure_prior.apply(
                candidate_rows,
                route,
                content=lambda row: row.chunk.content,
            )
        fused = tuple(
            HybridRetrievedChunk(
                chunk=row.chunk,
                fusion_score=row.preliminary_score,
                lexical_rank=row.lexical_rank,
                vector_rank=row.vector_rank,
                vector_similarity=row.vector_similarity,
                lexical_score=row.lexical_score,
                matched_channels=row.matched_channels,
            )
            for row in candidate_rows
        )
        return HybridRetrievalResult(
            chunks=fused[: max(1, min(limit, 50))],
            lexical_count=len(lexical),
            vector_count=len(vector),
            max_lexical_score=max((row.rank for row in lexical), default=None),
            max_vector_similarity=max((row.rank for row in vector), default=None),
            insufficient_evidence=False,
        )


def fuse_vector_primary_candidates(
    lexical: tuple[RetrievedChunk, ...],
    vector: tuple[RetrievedChunk, ...],
    *,
    lexical_agreement_bonus: float,
    limit: int,
    channel_limit: int,
) -> tuple[HybridRetrievedChunk, ...]:
    """Preserve dense rank while allowing bounded promotion from FTS agreement.

    Vector candidates remain primary. A candidate seen by both channels can move
    only by the configured rank-equivalent bonus, discounted by lexical rank.
    Lexical-only candidates are retained after the vector candidate ceiling.
    """

    if lexical_agreement_bonus < 0:
        raise ValueError("lexical_agreement_bonus must be non-negative")
    lexical_ranks = {row.chunk_id: rank for rank, row in enumerate(lexical, start=1)}
    vector_ranks = {row.chunk_id: rank for rank, row in enumerate(vector, start=1)}
    vector_scores = {row.chunk_id: row.rank for row in vector}
    chunks = {row.chunk_id: row for row in (*lexical, *vector)}
    fused: list[HybridRetrievedChunk] = []
    for chunk_id, chunk in chunks.items():
        lexical_rank = lexical_ranks.get(chunk_id)
        vector_rank = vector_ranks.get(chunk_id)
        if vector_rank is not None:
            agreement = (
                lexical_agreement_bonus / sqrt(lexical_rank)
                if lexical_rank is not None
                else 0.0
            )
            score = -float(vector_rank) + agreement
        else:
            score = -float(channel_limit + int(lexical_rank or channel_limit))
        fused.append(
            HybridRetrievedChunk(
                chunk=chunk,
                fusion_score=score,
                lexical_rank=lexical_rank,
                vector_rank=vector_rank,
                vector_similarity=vector_scores.get(chunk_id),
            )
        )
    fused.sort(key=lambda row: (-row.fusion_score, row.chunk.chunk_id))
    return tuple(fused[: max(1, min(limit, 50))])


class VectorPrimaryKnowledgeSearchService:
    """Candidate-v2 hybrid retrieval with bounded lexical rank promotion."""

    def __init__(self, lexical_repository, vector_repository):
        self.lexical_repository = lexical_repository
        self.vector_repository = vector_repository

    def search(
        self,
        query: str,
        query_embedding: list[float],
        filters: RetrievalFilter,
        *,
        index_id: str,
        limit: int = 10,
        channel_limit: int = 30,
        lexical_agreement_bonus: float = 1.0,
    ) -> HybridRetrievalResult:
        lexical = self.lexical_repository.search_text(query, filters, limit=channel_limit)
        vector = self.vector_repository.search_vector(
            query_embedding, filters, index_id=index_id, limit=channel_limit
        )
        return HybridRetrievalResult(
            chunks=fuse_vector_primary_candidates(
                lexical,
                vector,
                lexical_agreement_bonus=lexical_agreement_bonus,
                limit=limit,
                channel_limit=channel_limit,
            ),
            lexical_count=len(lexical),
            vector_count=len(vector),
            max_lexical_score=max((row.rank for row in lexical), default=None),
            max_vector_similarity=max((row.rank for row in vector), default=None),
            insufficient_evidence=False,
        )
