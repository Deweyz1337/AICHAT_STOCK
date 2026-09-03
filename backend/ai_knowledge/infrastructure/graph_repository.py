from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable

from django.db.models import Prefetch, Q

from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import (
    GraphReleaseStatus,
    GraphReviewStatus,
    KnowledgeRelationEvidence,
    KnowledgeRelation,
)


@dataclass(frozen=True)
class PublishedGraphEdge:
    relation_id: str
    release_id: str
    subject_id: str
    predicate: str
    object_id: str
    valid_from: date | None
    valid_to: date | None
    known_as_of: datetime | None
    reporting_period_end: date | None
    attributes: dict
    evidence: tuple[dict, ...]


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

    def find_one_hop(
        self,
        *,
        tenant_key: str,
        corpus_id: str,
        subject_id: str,
        predicate: str,
        as_of: date | None,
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
                    .select_related("document_version", "chunk"),
                )
            )
            .distinct()
            .order_by("object__canonical_name", "id")
        )
        if as_of is not None:
            relations = relations.filter(
                Q(valid_from__isnull=True) | Q(valid_from__lte=as_of),
                Q(valid_to__isnull=True) | Q(valid_to__gte=as_of),
            )
        admitted = []
        for relation in relations[: limit * 2]:
            if not self.access_allowed(relation.access_policy_key):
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
                    valid_from=relation.valid_from,
                    valid_to=relation.valid_to,
                    known_as_of=relation.known_as_of,
                    reporting_period_end=relation.reporting_period_end,
                    attributes=relation.attributes,
                    evidence=evidence,
                )
            )
            if len(admitted) == limit:
                break
        return tuple(admitted)
