from __future__ import annotations

from dataclasses import dataclass
from math import sqrt
import re

from ai_knowledge.application.candidates import (
    CandidateUnionBuilder,
    merge_retrieval_variants,
)
from ai_knowledge.application.ports import RetrievalFilter, RetrievedChunk
from ai_knowledge.application.query_policy import RetrievalRoute
from ai_knowledge.application.structure_prior import (
    FinancialStatementStructurePriorV1,
)


_RELATION_LOAN_TABLE_FAMILIES = frozenset(
    {
        "borrowings_and_debt",
        "borrowings",
        "loans",
        "bank_borrowings",
    }
)
_RELATION_LOAN_HEADING_TERMS = (
    "khoản vay",
    "cho vay",
    "vay ngân hàng",
    "vay vốn",
    "vay",
    "borrowings",
    "borrowing",
    "lending",
    "loan",
    "debt",
)
_RELATION_NON_LOAN_HEADING_TERMS = (
    "lãi suất",
    "tiền gửi",
    "deposit",
    "trái phiếu",
    "bond",
    "bảo lãnh",
    "guarantee",
)
_RELATION_LENDER_HEADER_RE = re.compile(
    r"\|\s*(?:ngân\s+hàng|bên\s+cho\s+vay|lender|bank)\s*\|",
    re.IGNORECASE,
)


def _relation_structural_priority(row: object) -> int | None:
    """Classify source-shaped loan tables for the opt-in relation lane.

    This is a retrieval ordering hint only.  It deliberately relies on the
    table contract or a local heading/header pair and never makes a source a
    financial fact.  In particular, a deposit or interest-rate table that
    merely mentions a bank/loan remains in its original score order.
    """

    chunk = getattr(row, "chunk", row)
    metadata = getattr(chunk, "metadata", None) or {}
    family = str(metadata.get("table_family") or "").strip().casefold()
    if family in _RELATION_LOAN_TABLE_FAMILIES:
        return 0

    heading = " ".join(
        str(value or "")
        for value in (
            getattr(chunk, "section_path", ""),
            metadata.get("note_title"),
            metadata.get("table_title"),
        )
    ).casefold()
    if any(term in heading for term in _RELATION_NON_LOAN_HEADING_TERMS):
        return None
    if not any(
        re.search(rf"(?<!\w){re.escape(term)}(?!\w)", heading)
        for term in _RELATION_LOAN_HEADING_TERMS
    ):
        return None

    # A lender-column marker is intentionally local to markdown table text;
    # an arbitrary bank name in a paragraph must not get a structural boost.
    content = str(getattr(chunk, "content", "") or "")
    if _RELATION_LENDER_HEADER_RE.search(content):
        return 1
    return None


def _prioritize_relation_tables(rows: tuple[object, ...]) -> tuple[object, ...]:
    """Promote typed lender tables before the bounded issuer diversity pass."""

    ranked = tuple(
        sorted(
            enumerate(rows),
            key=lambda indexed: (
                _relation_structural_priority(indexed[1])
                if _relation_structural_priority(indexed[1]) is not None
                else 2,
                indexed[0],
            ),
        )
    )
    return tuple(row for _, row in ranked)


def _issuer_diverse_rows(rows: tuple[object, ...], *, limit: int) -> tuple[object, ...]:
    """Keep one scored candidate per issuer before a bounded result cutoff.

    Relation discovery searches across reporting issuers.  A lender name can
    occur in many pages of one report, so a plain score cutoff can discard an
    issuer whose loan row appeared in the other retrieval channel.  This
    helper only changes the order used by the relation lane; it never fetches
    more than the existing channel limits and fills the remaining slots in
    the original hybrid-score order.
    """

    bounded_limit = max(1, min(int(limit), 50))
    if len(rows) <= bounded_limit:
        return rows
    selected: list[object] = []
    deferred: list[object] = []
    issuers: set[str] = set()
    for row in rows:
        chunk = getattr(row, "chunk", None)
        issuer = str(getattr(chunk, "ticker", "") or "").strip().upper()
        if not issuer:
            # A missing issuer must not make all such rows one diversity
            # bucket.  The source remains eligible for normal guards, while
            # each unlabelled chunk gets a stable private key here.
            issuer = f"chunk:{getattr(chunk, 'chunk_id', id(row))}"
        if issuer in issuers:
            deferred.append(row)
            continue
        issuers.add(issuer)
        selected.append(row)
    if len(selected) < bounded_limit:
        selected.extend(deferred[: bounded_limit - len(selected)])
    return tuple(selected[:bounded_limit])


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
        # ``required_text_anchors`` plus ``excluded_tickers`` is the narrow
        # cross-issuer relation lane.  Preserve the ordinary hybrid ordering
        # everywhere else.  For this lane, use the complete bounded union
        # (at most 50 rows from each channel) to reserve one scored row per
        # reporting issuer before the existing 50-row cutoff.  This recovers
        # an issuer that appears only in the lexical or vector channel while
        # retaining the same ACL, anchor, and period filtering.
        if filters.issuer_diversity:
            # The cross-issuer borrower lane can otherwise reserve a generic
            # page chunk for an issuer before its typed lender table.  Promote
            # only source-shaped loan tables within the already bounded union;
            # this does not alter ordinary hybrid ordering or channel limits.
            fused = _prioritize_relation_tables(fused)
            fused = _issuer_diverse_rows(fused, limit=limit)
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
