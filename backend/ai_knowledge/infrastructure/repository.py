from __future__ import annotations

import re
import unicodedata
from functools import reduce
from operator import or_

from django.conf import settings
from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db import connections
from django.db.models import F, Q, QuerySet, Value
from django.db.models.functions import Cast
from django.db.models import FloatField
from pgvector.django import CosineDistance

from ai_knowledge.application.ports import RetrievalFilter, RetrievedChunk
from ai_knowledge.application.runtime_statement_tables import (
    parse_eligible_raw_statement_chunk,
)
from ai_knowledge.application.source_temporal import official_publication_date, publication_within_cutoff
from ai_knowledge.application.typed_tables import TypedFinancialTable
from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import (
    AcceptanceStatus,
    KnowledgeChunk,
    KnowledgeChunkEmbedding,
    KnowledgeDocumentVersion,
    KnowledgeEmbeddingIndex,
)


MAX_LEXICAL_QUERY_TERMS = 64
MAX_REQUIRED_TEXT_ANCHORS = 8


def source_versions_within_cutoff(*, tenant_key, corpus_id, cutoff, database_alias=None, ticker=None, version_ids=None):
    """Return admitted active versions with an explicit official source date.

    This is deliberately not historical version reconstruction: an older
    superseded version is not silently read through current admission gates.
    Missing source dates fail closed, even when ``published_at`` is populated.
    """
    versions = KnowledgeDocumentVersion.objects.using(
        database_alias or knowledge_database_alias()
    ).filter(
        document__tenant_key=tenant_key, document__corpus_id=corpus_id,
        is_active=True, lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
        mechanical_acceptance=AcceptanceStatus.ACCEPTED,
        retrieval_acceptance=AcceptanceStatus.ACCEPTED,
        answer_acceptance=AcceptanceStatus.ACCEPTED,
        source_metadata__has_key="official_published_at",
    )
    if ticker:
        versions = versions.filter(document__ticker=ticker.upper())
    if version_ids is not None:
        versions = versions.filter(version_id__in=tuple(version_ids))
    return {
        version_id: official_publication_date(metadata).isoformat()
        for version_id, metadata in versions.values_list("version_id", "source_metadata")
        if publication_within_cutoff(metadata, cutoff)
    }


def _fold_text(value: str) -> str:
    translated = str(value).translate({0x0110: "D", 0x0111: "d"})
    normalized = "".join(
        character
        for character in unicodedata.normalize(
            "NFD",
            translated,
        ).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


def lexical_query_terms(value: str) -> tuple[str, ...]:
    """Return a bounded, deduplicated Unicode token set."""

    tokens = (
        token.casefold()
        for token in re.findall(r"[^\W_]+", str(value or ""), flags=re.UNICODE)
        if len(token) > 1
    )
    return tuple(dict.fromkeys(tokens))[:MAX_LEXICAL_QUERY_TERMS]


def recall_search_query(value: str) -> SearchQuery | None:
    """Create OR semantics for recall-first lexical candidate generation."""

    terms = lexical_query_terms(value)
    if not terms:
        return None
    return reduce(
        or_,
        (
            SearchQuery(term, config="simple", search_type="plain")
            for term in terms
        ),
    )


def required_text_anchor_query(values) -> SearchQuery | None:
    """Build a bounded OR of exact source-text phrases.

    Normal retrieval intentionally uses OR token recall.  Relation discovery
    has a stronger source predicate: a lender alias must occur as a contiguous
    phrase before an item is eligible for either hybrid channel.  Keep this
    helper separate so ordinary callers retain their existing recall policy.
    """

    anchors = tuple(
        dict.fromkeys(
            str(value).strip()
            for value in tuple(values or ())[:MAX_REQUIRED_TEXT_ANCHORS]
            if str(value).strip()
        )
    )
    if not anchors:
        return None
    return reduce(
        or_,
        (
            SearchQuery(anchor, config="simple", search_type="phrase")
            for anchor in anchors
        ),
    )


class DjangoKnowledgeSearchRepository:
    """ACL-first lexical retrieval over published R2 evidence.

    PostgreSQL uses a persisted GIN-indexed `tsvector`. SQLite exists only as a
    deterministic test fallback and must not be used for retrieval benchmarks.
    """

    def __init__(
        self,
        *,
        database_alias: str | None = None,
        allow_runtime_raw_statement_tables: bool | None = None,
    ):
        self.database_alias = database_alias or knowledge_database_alias()
        self.allow_runtime_raw_statement_tables = (
            bool(getattr(
                settings,
                "AI_KNOWLEDGE_RUNTIME_RAW_STATEMENT_TABLES_ENABLED",
                False,
            ))
            if allow_runtime_raw_statement_tables is None
            else bool(allow_runtime_raw_statement_tables)
        )

    def source_publications(self, filters: RetrievalFilter, version_ids) -> dict[str, str]:
        if filters.knowledge_as_of is None:
            return {}
        return source_versions_within_cutoff(
            tenant_key=filters.tenant_key, corpus_id=filters.corpus_id,
            ticker=filters.ticker, cutoff=filters.knowledge_as_of,
            database_alias=self.database_alias, version_ids=version_ids,
        )

    def search_text(
        self,
        query: str,
        filters: RetrievalFilter,
        *,
        limit: int = 10,
    ) -> tuple[RetrievedChunk, ...]:
        normalized_query = str(query or "").strip()
        if not normalized_query:
            return ()
        bounded_limit = max(1, min(int(limit), 50))
        queryset = self._eligible_queryset(
            filters,
            database_alias=self.database_alias,
        )

        if connections[self.database_alias].vendor == "postgresql":
            search_query = recall_search_query(normalized_query)
            if search_query is None:
                return ()
            queryset = (
                queryset.annotate(
                    rank=SearchRank(F("search_vector"), search_query)
                )
                .filter(search_vector=search_query)
                .order_by("-rank", "chunk_id")
            )
        else:
            queryset = queryset.filter(content__icontains=normalized_query).annotate(
                rank=Cast(Value(1.0), FloatField())
            ).order_by("chunk_id")

        return tuple(self._to_result(chunk) for chunk in queryset[:bounded_limit])

    def iter_typed_tables(
        self,
        filters: RetrievalFilter,
        *,
        limit: int = 10,
        table_families: tuple[str, ...] = (),
        table_title_terms: tuple[str, ...] = (),
    ) -> tuple[TypedFinancialTable, ...]:
        bounded_limit = max(1, min(int(limit), 50))
        eligible_queryset = self._eligible_queryset(
            filters,
            database_alias=self.database_alias,
        )
        queryset = eligible_queryset.filter(
            metadata__has_key="typed_table_contract_v2"
        )
        if filters.latest_period_only:
            latest_period = (
                queryset.order_by("-version__document__period_end")
                .values_list(
                    "version__document__period_end",
                    flat=True,
                )
                .first()
            )
            if latest_period is not None:
                queryset = queryset.filter(
                    version__document__period_end=latest_period
                )
        queryset = (
            queryset.order_by(
                "-version__document__period_end",
                "ordinal",
                "chunk_id",
            )
            if filters.period_end_from
            else queryset.order_by("ordinal", "chunk_id")
        )
        querysets = (
            tuple(
                queryset.filter(
                    metadata__typed_table_contract_v2__table_family=family
                )
                for family in table_families
            )
            if table_families
            else (queryset,)
        )
        tables = []
        seen = set()
        folded_title_terms = tuple(
            _fold_text(term)
            for term in table_title_terms
            if _fold_text(term)
        )
        for active_queryset in querysets:
            title_matches = []
            fallback_tables = []
            for chunk in active_queryset[: bounded_limit * 10]:
                payload = (chunk.metadata or {}).get(
                    "typed_table_contract_v2"
                )
                if not isinstance(payload, dict):
                    continue
                table = TypedFinancialTable.from_dict(payload)
                if not table.searchable:
                    continue
                folded_title = _fold_text(
                    f"{table.note_title} {table.table_title}"
                )
                target = (
                    title_matches
                    if folded_title_terms
                    and any(
                        term in folded_title
                        for term in folded_title_terms
                    )
                    else fallback_tables
                )
                target.append(table)
            for table in (*title_matches, *fallback_tables):
                if table.table_id in seen:
                    continue
                seen.add(table.table_id)
                tables.append(table)
                if len(tables) >= bounded_limit:
                    break
            if len(tables) >= bounded_limit:
                break
        if (
            self.allow_runtime_raw_statement_tables
            and len(tables) < bounded_limit
        ):
            raw_statement_families = tuple(
                family for family in table_families
                if family in {"balance_sheet", "income_statement", "cash_flow"}
            )
            if raw_statement_families:
                raw_queryset = eligible_queryset.filter(
                    section_type__in=raw_statement_families,
                ).exclude(
                    metadata__has_key="typed_table_contract_v2",
                ).exclude(
                    metadata__has_key="table_contract",
                ).order_by(
                    "-version__document__period_end",
                    "ordinal",
                    "chunk_id",
                )
                raw_title_matches = []
                raw_fallback_tables = []
                annual_context_by_version = {}
                for chunk in raw_queryset[: bounded_limit * 10]:
                    # Existing typed/legacy table payloads are never reparsed
                    # by the fallback; this is exclusively a page-statement
                    # compatibility lane.
                    document = chunk.version.document
                    report_period = document.period_end
                    report_type = str(document.report_type or "").strip().lower()
                    context_chunks = ()
                    if (
                        report_type == "annual_audited_financial_statement"
                        and report_period is not None
                        and report_period.month == 12
                        and report_period.day == 31
                    ):
                        version_id = str(chunk.version_id)
                        if version_id not in annual_context_by_version:
                            annual_context_by_version[version_id] = tuple(
                                KnowledgeChunk.objects.using(
                                    self.database_alias
                                )
                                .select_related("version__document")
                                .filter(
                                    version_id=chunk.version_id,
                                    searchable=True,
                                    page_start__gte=1,
                                    page_start__lte=8,
                                )
                                .order_by("page_start", "ordinal", "chunk_id")[:24]
                            )
                        context_chunks = annual_context_by_version[version_id]
                    for table in parse_eligible_raw_statement_chunk(
                        chunk,
                        annual_basis_chunks=context_chunks,
                    ):
                        if table.table_family not in raw_statement_families:
                            continue
                        folded_title = _fold_text(
                            f"{table.note_title} {table.table_title}"
                        )
                        target = (
                            raw_title_matches
                            if folded_title_terms
                            and any(term in folded_title for term in folded_title_terms)
                            else raw_fallback_tables
                        )
                        target.append(table)
                for table in (*raw_title_matches, *raw_fallback_tables):
                    if table.table_id in seen:
                        continue
                    seen.add(table.table_id)
                    tables.append(table)
                    if len(tables) >= bounded_limit:
                        break
        return tuple(tables)

    @staticmethod
    def _eligible_queryset(
        filters: RetrievalFilter,
        *,
        database_alias: str | None = None,
    ) -> QuerySet[KnowledgeChunk]:
        alias = database_alias or knowledge_database_alias()
        queryset = KnowledgeChunk.objects.using(alias).select_related("version__document").filter(
            searchable=True,
            version__is_active=True,
            version__lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
            version__mechanical_acceptance=AcceptanceStatus.ACCEPTED,
            version__retrieval_acceptance=AcceptanceStatus.ACCEPTED,
            version__document__tenant_key=filters.tenant_key,
            version__document__corpus_id=filters.corpus_id,
        )
        if filters.answer_eligible_only:
            queryset = queryset.filter(version__answer_acceptance=AcceptanceStatus.ACCEPTED)
        if filters.ticker:
            queryset = queryset.filter(version__document__ticker=filters.ticker.upper())
        if filters.excluded_tickers:
            excluded = tuple(
                str(ticker).strip().upper()
                for ticker in filters.excluded_tickers
                if str(ticker).strip()
            )
            if excluded:
                queryset = queryset.exclude(version__document__ticker__in=excluded)
        if filters.period_end:
            queryset = queryset.filter(version__document__period_end=filters.period_end)
        if filters.period_end_from:
            queryset = queryset.filter(
                version__document__period_end__gte=filters.period_end_from
            )
        if filters.period_end_to:
            queryset = queryset.filter(
                version__document__period_end__lte=filters.period_end_to
            )
        if filters.report_type:
            queryset = queryset.filter(version__document__report_type=filters.report_type)
        if filters.consolidated is not None:
            queryset = queryset.filter(version__document__consolidated=filters.consolidated)
        if filters.section_types:
            queryset = queryset.filter(section_type__in=filters.section_types)
        if filters.knowledge_as_of is not None:
            queryset = queryset.filter(version__version_id__in=source_versions_within_cutoff(
                tenant_key=filters.tenant_key, corpus_id=filters.corpus_id,
                ticker=filters.ticker, cutoff=filters.knowledge_as_of,
                database_alias=alias,
            ))
        if filters.required_text_anchors:
            if connections[alias].vendor == "postgresql":
                anchor_query = required_text_anchor_query(filters.required_text_anchors)
                if anchor_query is not None:
                    queryset = queryset.filter(search_vector=anchor_query)
            else:
                anchor_predicates = tuple(
                    Q(content__icontains=str(anchor))
                    for anchor in tuple(filters.required_text_anchors)[:MAX_REQUIRED_TEXT_ANCHORS]
                    if str(anchor).strip()
                )
                if anchor_predicates:
                    queryset = queryset.filter(reduce(or_, anchor_predicates))
        if filters.latest_period_only:
            latest_period = queryset.order_by("-version__document__period_end").values_list(
                "version__document__period_end", flat=True,
            ).first()
            if latest_period is not None:
                queryset = queryset.filter(version__document__period_end=latest_period)
        return queryset

    @staticmethod
    def _to_result(chunk: KnowledgeChunk) -> RetrievedChunk:
        version = chunk.version
        document = version.document
        return RetrievedChunk(
            chunk_id=chunk.chunk_id,
            document_version_id=version.version_id,
            ticker=document.ticker,
            period_end=document.period_end.isoformat(),
            report_type=document.report_type,
            consolidated=document.consolidated,
            page_start=chunk.page_start,
            page_end=chunk.page_end,
            section_path=chunk.section_path,
            section_type=chunk.section_type,
            content=chunk.content,
            rank=float(getattr(chunk, "rank", 0.0) or 0.0),
            source_uri=version.source_uri,
            source_file=version.source_file,
            metadata={
                **(chunk.metadata or {}),
                "official_published_at": (version.source_metadata or {}).get("official_published_at"),
            },
        )


class DjangoKnowledgeVectorSearchRepository:
    """Exact pgvector retrieval after ACL/corpus/metadata eligibility filters."""

    def __init__(self, *, database_alias: str | None = None):
        self.database_alias = database_alias or knowledge_database_alias()

    def search_vector(
        self,
        query_embedding: list[float],
        filters: RetrievalFilter,
        *,
        index_id: str,
        limit: int = 10,
    ) -> tuple[RetrievedChunk, ...]:
        if connections[self.database_alias].vendor != "postgresql":
            raise RuntimeError("Vector retrieval requires PostgreSQL with pgvector")
        if len(query_embedding) != 1024:
            raise ValueError(f"BGE-M3 query embedding must have 1024 dimensions, got {len(query_embedding)}")
        bounded_limit = max(1, min(int(limit), 50))
        index = KnowledgeEmbeddingIndex.objects.using(self.database_alias).get(
            index_id=index_id,
            tenant_key=filters.tenant_key,
            corpus_id=filters.corpus_id,
            status__in=[KnowledgeEmbeddingIndex.Status.STAGED, KnowledgeEmbeddingIndex.Status.ACTIVE],
            dimension=1024,
            distance_metric="cosine",
        )
        eligible_chunks = DjangoKnowledgeSearchRepository._eligible_queryset(
            filters,
            database_alias=self.database_alias,
        ).values("chunk_id")
        # Keep the exact distance semantics, but do not carry a 1024-element
        # vector or joined source rows through the full-corpus distance sort.
        # The first phase returns only the bounded ordered identifiers and
        # distances.  The second phase hydrates those identifiers with the
        # same admitted chunk/version/document rows used by lexical search.
        # This is intentionally a two-phase exact scan, not an ANN shortcut;
        # ACL, corpus and acceptance filters remain in ``eligible_chunks``.
        ranked_entries = (
            KnowledgeChunkEmbedding.objects.using(self.database_alias)
            .filter(index=index, chunk_id__in=eligible_chunks)
            .annotate(distance=CosineDistance("embedding", query_embedding))
            .order_by("distance", "chunk_id")
            .values("chunk_id", "distance")[:bounded_limit]
        )
        ranked = tuple(
            (str(row["chunk_id"]), float(row["distance"]))
            for row in ranked_entries
        )
        if not ranked:
            return ()
        chunk_rows = DjangoKnowledgeSearchRepository._eligible_queryset(
            filters,
            database_alias=self.database_alias,
        ).filter(
            chunk_id__in=tuple(chunk_id for chunk_id, _distance in ranked),
        )
        chunks_by_id = {str(chunk.chunk_id): chunk for chunk in chunk_rows}
        results: list[RetrievedChunk] = []
        for chunk_id, distance in ranked:
            chunk = chunks_by_id.get(chunk_id)
            if chunk is None:
                # The corpus is immutable while published, but a concurrent
                # lifecycle change must not invent an unhydrated source row.
                continue
            chunk.rank = 1.0 - distance
            results.append(DjangoKnowledgeSearchRepository._to_result(chunk))
        return tuple(results)
