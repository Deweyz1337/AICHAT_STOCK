from __future__ import annotations

from pathlib import Path
from dataclasses import dataclass
from datetime import date
from typing import Protocol
from typing import Any


class SourceReader(Protocol):
    def read_bytes(self, source: Path) -> bytes: ...


@dataclass(frozen=True)
class RetrievalFilter:
    tenant_key: str
    corpus_id: str
    ticker: str | None = None
    period_end: date | None = None
    report_type: str | None = None
    consolidated: bool | None = None
    answer_eligible_only: bool = False
    section_types: tuple[str, ...] = ()
    period_end_from: date | None = None
    period_end_to: date | None = None
    latest_period_only: bool = False
    # Official source publication/version cutoff, not the internal ingest time.
    knowledge_as_of: date | None = None
    # Optional source-text gates for bounded relation discovery.  Each entry
    # is matched as a phrase by the PostgreSQL repository before either
    # lexical or vector ranking.  Empty keeps the ordinary hybrid semantics.
    required_text_anchors: tuple[str, ...] = ()
    # Optional issuer exclusions for a bounded cross-issuer discovery lane.
    # This is empty for ordinary retrieval and is always applied together
    # with the normal tenant/corpus/acceptance predicates.
    excluded_tickers: tuple[str, ...] = ()
    # Explicit opt-in for issuer diversity in a bounded hybrid result.  The
    # default preserves the ordinary score ordering even when another caller
    # uses anchor/exclusion predicates for a different purpose.
    issuer_diversity: bool = False


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: str
    document_version_id: str
    ticker: str
    period_end: str
    report_type: str
    consolidated: bool
    page_start: int | None
    page_end: int | None
    section_path: str
    section_type: str
    content: str
    rank: float
    source_uri: str
    source_file: str
    metadata: dict[str, Any] | None = None


class KnowledgeSearchRepository(Protocol):
    def search_text(
        self,
        query: str,
        filters: RetrievalFilter,
        *,
        limit: int = 10,
    ) -> tuple[RetrievedChunk, ...]: ...


class KnowledgeVectorSearchRepository(Protocol):
    def search_vector(
        self,
        query_embedding: list[float],
        filters: RetrievalFilter,
        *,
        index_id: str,
        limit: int = 10,
    ) -> tuple[RetrievedChunk, ...]: ...
