from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable
import re

from django.db.models import F, Prefetch, Q

from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import (
    GraphCompletenessStatus,
    GraphReleaseStatus,
    GraphReviewStatus,
    KnowledgeEntity,
    KnowledgeEntityAlias,
    KnowledgeRelationEvidence,
    KnowledgeRelation,
    KnowledgeRelationSetCoverage,
)
from ai_knowledge.application.graph_staging import fold_text
from ai_knowledge.application.source_temporal import official_publication_date


@dataclass(frozen=True)
class PublishedGraphEdge:
    relation_id: str
    release_id: str
    subject_id: str
    predicate: str
    object_id: str
    object_name: str
    object_aliases: tuple[str, ...]
    valid_from: date | None
    valid_to: date | None
    known_as_of: datetime | None
    reporting_period_end: date | None
    attributes: dict
    evidence: tuple[dict, ...]
    subject_ticker: str | None = None


def _issuer_ticker(subject) -> str | None:
    if subject.entity_type != "issuer" or not subject.graph_eligible or subject.review_status != GraphReviewStatus.ACCEPTED:
        return None
    value = str((subject.metadata or {}).get("ticker") or "").strip().upper()
    return value if re.fullmatch(r"[A-Z][A-Z0-9]{1,5}", value) else None


def _reviewed_source_known_as_of(version) -> str | None:
    decisions = [item for item in version.graph_source_gate_decisions.all() if item.gate == "temporal"]
    if decisions:
        latest = max(decisions, key=lambda item: item.created_at)
        if latest.decision != GraphReviewStatus.ACCEPTED or latest.official_known_as_of is None:
            return None
        return latest.official_known_as_of.isoformat()
    return None


class ActiveGraphRepository:
    """Read only from a reviewed active release; candidate tables are excluded."""

    def __init__(
        self,
        *,
        database_alias: str | None = None,
        access_allowed: Callable[[str], bool] | None = None,
    ) -> None:
        self.database_alias = database_alias or knowledge_database_alias()
        self.access_allowed = access_allowed or (lambda policy_key: False)

    def resolve_subject_id(
        self,
        *,
        tenant_key: str,
        corpus_id: str,
        ticker: str,
        predicates: tuple[str, ...] = (),
        as_of: date | None = None,
    ) -> str | None:
        normalized = fold_text(ticker)
        aliases = (
            KnowledgeEntityAlias.objects.using(self.database_alias)
            .filter(
                entity__tenant_key=tenant_key,
                entity__corpus_id=corpus_id,
                entity__entity_type="issuer",
                entity__graph_eligible=True,
                entity__review_status=GraphReviewStatus.ACCEPTED,
                alias_normalized=normalized,
            )
            .values_list("entity_id", flat=True)
            .distinct()
        )
        metadata_matches = list(
            KnowledgeEntity.objects.using(self.database_alias)
            .filter(
                tenant_key=tenant_key,
                corpus_id=corpus_id,
                entity_type="issuer",
                graph_eligible=True,
                review_status=GraphReviewStatus.ACCEPTED,
                metadata__ticker=str(ticker).upper(),
            )
            .values_list("id", flat=True)[:2]
        )
        identifiers = tuple(dict.fromkeys(str(value) for value in (*aliases, *metadata_matches)))
        if len(identifiers) == 1:
            return identifiers[0]
        if not predicates:
            return None

        supported = [
            subject_id
            for subject_id in identifiers
            if all(
                self.complete_relation_set(
                    tenant_key=tenant_key,
                    corpus_id=corpus_id,
                    subject_id=subject_id,
                    predicate=predicate,
                    as_of=as_of,
                )
                for predicate in predicates
            )
        ]
        return supported[0] if len(supported) == 1 else None

    def has_active_release(self, *, tenant_key: str, corpus_id: str) -> bool:
        return KnowledgeRelation.objects.using(self.database_alias).filter(
            release__tenant_key=tenant_key,
            release__corpus_id=corpus_id,
            release__status=GraphReleaseStatus.ACTIVE,
            tombstoned_at__isnull=True,
        ).exists()

    def complete_relation_set(
        self,
        *,
        tenant_key: str,
        corpus_id: str,
        subject_id: str,
        predicate: str,
        as_of: date | None,
    ) -> bool:
        coverages = KnowledgeRelationSetCoverage.objects.using(self.database_alias).filter(
            tenant_key=tenant_key,
            corpus_id=corpus_id,
            subject_id=subject_id,
            predicate=predicate,
            completeness_status=GraphCompletenessStatus.COMPLETE,
            review_status=GraphReviewStatus.ACCEPTED,
            expected_cardinality__isnull=False,
        )
        if as_of is not None:
            coverages = coverages.filter(
                Q(reporting_period_end__isnull=True) | Q(reporting_period_end__lte=as_of)
            )
        coverage = coverages.order_by("-reporting_period_end", "-created_at").first()
        if coverage is None or coverage.expected_cardinality != coverage.extracted_cardinality:
            return False
        active_count = len(self.find_one_hop(
            tenant_key=tenant_key,
            corpus_id=corpus_id,
            subject_id=subject_id,
            predicate=predicate,
            as_of=as_of,
            reporting_period_end=coverage.reporting_period_end,
            limit=100,
        ))
        return active_count == coverage.expected_cardinality

    def latest_complete_period(
        self,
        *,
        tenant_key: str,
        corpus_id: str,
        subject_id: str,
        predicate: str,
        as_of: date | None,
    ) -> date | None:
        coverages = KnowledgeRelationSetCoverage.objects.using(self.database_alias).filter(
            tenant_key=tenant_key,
            corpus_id=corpus_id,
            subject_id=subject_id,
            predicate=predicate,
            completeness_status=GraphCompletenessStatus.COMPLETE,
            review_status=GraphReviewStatus.ACCEPTED,
            expected_cardinality=F("extracted_cardinality"),
        )
        if as_of is not None:
            coverages = coverages.filter(
                Q(reporting_period_end__isnull=True) | Q(reporting_period_end__lte=as_of)
            )
        coverage = coverages.order_by("-reporting_period_end", "-created_at").first()
        return coverage.reporting_period_end if coverage is not None else None

    def find_one_hop(
        self,
        *,
        tenant_key: str,
        corpus_id: str,
        subject_id: str,
        predicate: str,
        as_of: date | None,
        reporting_period_end: date | None = None,
        limit: int = 50,
    ) -> tuple[PublishedGraphEdge, ...]:
        if limit < 1 or limit > 100:
            raise ValueError("Graph one-hop limit must be between 1 and 100")
        relations = (
            KnowledgeRelation.objects.using(self.database_alias)
            .filter(
                release__tenant_key=tenant_key,
                release__corpus_id=corpus_id,
                release__status=GraphReleaseStatus.ACTIVE,
                subject_id=subject_id,
                predicate=predicate,
                tombstoned_at__isnull=True,
                subject__graph_eligible=True,
                subject__review_status=GraphReviewStatus.ACCEPTED,
                subject__entity_type="issuer",
                subject__tenant_key=tenant_key,
                subject__corpus_id=corpus_id,
                object__graph_eligible=True,
                object__review_status=GraphReviewStatus.ACCEPTED,
                source_candidate__graph_eligible=True,
                source_candidate__review_status=GraphReviewStatus.ACCEPTED,
                source_candidate__known_as_of__isnull=False,
                source_candidate__source_version__is_active=True,
                source_candidate__source_version__lifecycle="published",
                source_candidate__source_version__answer_acceptance="accepted",
                source_candidate__source_chunk__searchable=True,
                known_as_of__isnull=False,
                evidence__revocation_ref="",
                evidence__document_version__is_active=True,
                evidence__document_version__lifecycle="published",
                evidence__document_version__answer_acceptance="accepted",
                evidence__chunk__searchable=True,
            )
            .exclude(access_policy_key__in=("", "rights-pending", "rights-rejected"))
            .exclude(source_candidate__access_policy_key__in=("", "rights-pending", "rights-rejected"))
            .select_related("release", "subject", "object")
            .prefetch_related(
                "object__aliases",
                Prefetch(
                    "evidence",
                    queryset=KnowledgeRelationEvidence.objects.using(self.database_alias)
                    .filter(
                        revocation_ref="",
                        document_version__is_active=True,
                        document_version__lifecycle="published",
                        document_version__answer_acceptance="accepted",
                        chunk__searchable=True,
                    )
                    .select_related("document_version__document", "chunk")
                    .prefetch_related("document_version__graph_source_gate_decisions"),
                )
            )
            .distinct()
            .order_by("object__canonical_name", "-reporting_period_end", "id")
        )
        if as_of is not None:
            relations = relations.filter(
                Q(valid_from__isnull=True) | Q(valid_from__lte=as_of),
                Q(valid_to__isnull=True) | Q(valid_to__gte=as_of),
            )
            if reporting_period_end is None:
                # This is business-date filtering; unknown valid_from needs period evidence.
                relations = relations.filter(
                    Q(valid_from__lte=as_of)
                    | Q(valid_from__isnull=True, reporting_period_end__lte=as_of)
                )
        if reporting_period_end is not None:
            relations = relations.filter(reporting_period_end=reporting_period_end)
        admitted = []
        seen_objects: set[str] = set()
        for relation in relations[: limit * 2]:
            if not self.access_allowed(relation.access_policy_key):
                continue
            object_key = str(relation.object_id)
            if reporting_period_end is None and object_key in seen_objects:
                continue
            evidence = tuple(
                {
                    "evidence_id": str(item.id),
                    "document_version_id": item.document_version.version_id,
                    "chunk_id": item.chunk_id,
                    "page_start": item.page_start,
                    "page_end": item.page_end,
                    "source_locator": item.source_locator,
                    "evidence_sha256": item.evidence_sha256,
                    "official_published_at": (
                        official_publication_date(item.document_version.source_metadata).isoformat()
                        if official_publication_date(item.document_version.source_metadata) is not None else None
                    ),
                    "official_known_as_of": _reviewed_source_known_as_of(item.document_version),
                    "scope": "consolidated" if item.document_version.document.consolidated else "separate",
                }
                for item in relation.evidence.all()
                if not item.revocation_ref
            )
            if not evidence:
                continue
            admitted.append(
                PublishedGraphEdge(
                    relation_id=str(relation.id),
                    release_id=relation.release.release_id,
                    subject_id=str(relation.subject_id),
                    predicate=relation.predicate,
                    object_id=str(relation.object_id),
                    object_name=relation.object.canonical_name,
                    object_aliases=tuple(
                        alias.alias for alias in relation.object.aliases.all()
                    ),
                    valid_from=relation.valid_from,
                    valid_to=relation.valid_to,
                    known_as_of=relation.known_as_of,
                    reporting_period_end=relation.reporting_period_end,
                    attributes=relation.attributes,
                    evidence=evidence,
                    subject_ticker=_issuer_ticker(relation.subject),
                )
            )
            seen_objects.add(object_key)
            if len(admitted) == limit:
                break
        return tuple(admitted)
