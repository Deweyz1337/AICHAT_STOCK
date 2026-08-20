from __future__ import annotations

from dataclasses import dataclass

from ai_knowledge.application.ports import RetrievedChunk


CANDIDATE_UNION_VERSION = "hybrid-candidate-union/v1"
VARIANT_MERGE_VERSION = "retrieval-variant-max-score/v1"


def merge_retrieval_variants(
    variants: tuple[tuple[RetrievedChunk, ...], ...],
    *,
    limit: int,
) -> tuple[RetrievedChunk, ...]:
    """Merge bounded alternative-query results by the best channel score."""

    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    best_by_chunk: dict[str, RetrievedChunk] = {}
    for rows in variants:
        for row in rows[:limit]:
            current = best_by_chunk.get(row.chunk_id)
            if current is None or row.rank > current.rank:
                best_by_chunk[row.chunk_id] = row
    ranked = sorted(
        best_by_chunk.values(),
        key=lambda row: (-row.rank, row.chunk_id),
    )
    return tuple(ranked[:limit])


@dataclass(frozen=True)
class RetrievalCandidate:
    chunk: RetrievedChunk
    preliminary_score: float
    lexical_rank: int | None
    vector_rank: int | None
    lexical_score: float | None
    vector_similarity: float | None
    matched_channels: tuple[str, ...]


@dataclass(frozen=True)
class CandidateUnion:
    version: str
    candidates: tuple[RetrievalCandidate, ...]
    lexical_count: int
    vector_count: int
    unique_count: int
    channel_limit: int


class CandidateUnionBuilder:
    """Build a deterministic, deduplicated reranking pool from bounded channels."""

    version = CANDIDATE_UNION_VERSION

    def build(
        self,
        lexical: tuple[RetrievedChunk, ...],
        vector: tuple[RetrievedChunk, ...],
        *,
        channel_limit: int = 30,
        lexical_weight: float = 0.5,
        vector_weight: float = 1.0,
        rrf_k: int = 60,
    ) -> CandidateUnion:
        if not 1 <= channel_limit <= 100:
            raise ValueError("channel_limit must be between 1 and 100")
        if lexical_weight < 0 or vector_weight < 0:
            raise ValueError("channel weights must be non-negative")
        if not lexical_weight and not vector_weight:
            raise ValueError("at least one channel weight must be positive")
        if rrf_k < 1:
            raise ValueError("rrf_k must be positive")

        lexical = tuple(lexical[:channel_limit])
        vector = tuple(vector[:channel_limit])
        lexical_ranks = {row.chunk_id: rank for rank, row in enumerate(lexical, start=1)}
        vector_ranks = {row.chunk_id: rank for rank, row in enumerate(vector, start=1)}
        lexical_scores = {row.chunk_id: row.rank for row in lexical}
        vector_scores = {row.chunk_id: row.rank for row in vector}
        chunks = {row.chunk_id: row for row in (*lexical, *vector)}
        candidates = []
        for chunk_id, chunk in chunks.items():
            lexical_rank = lexical_ranks.get(chunk_id)
            vector_rank = vector_ranks.get(chunk_id)
            score = 0.0
            channels = []
            if lexical_rank is not None:
                score += lexical_weight / (rrf_k + lexical_rank)
                channels.append("lexical")
            if vector_rank is not None:
                score += vector_weight / (rrf_k + vector_rank)
                channels.append("vector")
            candidates.append(
                RetrievalCandidate(
                    chunk=chunk,
                    preliminary_score=score,
                    lexical_rank=lexical_rank,
                    vector_rank=vector_rank,
                    lexical_score=lexical_scores.get(chunk_id),
                    vector_similarity=vector_scores.get(chunk_id),
                    matched_channels=tuple(channels),
                )
            )
        candidates.sort(key=lambda row: (-row.preliminary_score, row.chunk.chunk_id))
        return CandidateUnion(
            version=self.version,
            candidates=tuple(candidates),
            lexical_count=len(lexical),
            vector_count=len(vector),
            unique_count=len(candidates),
            channel_limit=channel_limit,
        )
