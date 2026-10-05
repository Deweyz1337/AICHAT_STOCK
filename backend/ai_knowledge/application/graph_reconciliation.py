from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from django.db import transaction
from django.utils import timezone

from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import (
    KnowledgeDocumentVersion,
    KnowledgeRelation,
    KnowledgeRelationCandidate,
    KnowledgeRelationCorrection,
    KnowledgeRelationEvidence,
)


@dataclass(frozen=True)
class GraphSourceReconciliationResult:
    version_id: str
    source_answer_eligible: bool
    candidates_ineligible: int
    corrections_appended: int
    relations_tombstoned: int
    evidence_revoked: int
    dry_run: bool


def reconcile_graph_source_version(
    *,
    version_id: str,
    actor_id: str,
    reason: str,
    apply: bool = False,
    database_alias: str | None = None,
    reconciled_at: datetime | None = None,
) -> GraphSourceReconciliationResult:
    alias = database_alias or knowledge_database_alias()
    # Resolve the immutable scope first, then serialize and take every mutable
    # snapshot inside that scope's transaction. This closes the gap where a
    # release or review could commit between the reconciliation read and write.
    scope = KnowledgeDocumentVersion.objects.using(alias).values(
        "document__tenant_key",
        "document__corpus_id",
    ).get(version_id=version_id)
    with transaction.atomic(using=alias):
        from ai_knowledge.application.graph_staging import lock_graph_scope

        lock_graph_scope(
            tenant_key=scope["document__tenant_key"],
            corpus_id=scope["document__corpus_id"],
            database_alias=alias,
        )
        version = (
            KnowledgeDocumentVersion.objects.using(alias)
            .select_for_update()
            .get(version_id=version_id)
        )
        source_answer_eligible = bool(
            version.is_active
            and version.lifecycle == "published"
            and version.answer_acceptance == "accepted"
            and version.chunks.filter(searchable=True).exists()
        )
        if source_answer_eligible:
            return GraphSourceReconciliationResult(
                version_id=version_id,
                source_answer_eligible=True,
                candidates_ineligible=0,
                corrections_appended=0,
                relations_tombstoned=0,
                evidence_revoked=0,
                dry_run=not apply,
            )

        all_candidates = list(
            KnowledgeRelationCandidate.objects.using(alias)
            .filter(source_version=version)
            .select_for_update()
            .order_by("id")
        )
        candidates = [candidate for candidate in all_candidates if candidate.graph_eligible]
        eligible_candidate_ids = [candidate.id for candidate in candidates]
        candidate_ids = [candidate.id for candidate in all_candidates]
        relations = list(
            KnowledgeRelation.objects.using(alias)
            .filter(source_candidate_id__in=candidate_ids, tombstoned_at__isnull=True)
            .select_for_update()
            .order_by("id")
        )
        relation_ids = [relation.id for relation in relations]
        evidence = list(
            KnowledgeRelationEvidence.objects.using(alias)
            .filter(relation_id__in=relation_ids, revocation_ref="")
            .select_for_update()
            .order_by("id")
        )
        candidate_count = len(candidates)
        if not apply:
            return GraphSourceReconciliationResult(
                version_id=version_id,
                source_answer_eligible=False,
                candidates_ineligible=candidate_count,
                corrections_appended=candidate_count,
                relations_tombstoned=len(relations),
                evidence_revoked=len(evidence),
                dry_run=True,
            )

        timestamp = reconciled_at or timezone.now()
        revocation_ref = f"source-version:{version_id}:{reason}"
        corrections = [
            KnowledgeRelationCorrection(
                candidate=candidate,
                field_name="graph_eligible",
                old_value=True,
                new_value=False,
                actor_id=actor_id,
                reason=reason,
            )
            for candidate in candidates
        ]
        KnowledgeRelationCorrection.objects.using(alias).bulk_create(corrections)
        KnowledgeRelationCandidate.objects.using(alias).filter(pk__in=eligible_candidate_ids).update(
            graph_eligible=False, ineligibility_code="source_revoked_or_superseded"
        )
        for relation in relations:
            relation.tombstoned_at = timestamp
            relation.save(using=alias, update_fields=["tombstoned_at"])
        for item in evidence:
            item.revocation_ref = revocation_ref
            item.save(using=alias, update_fields=["revocation_ref"])
        return GraphSourceReconciliationResult(
            version_id=version_id,
            source_answer_eligible=False,
            candidates_ineligible=candidate_count,
            corrections_appended=len(corrections),
            relations_tombstoned=len(relations),
            evidence_revoked=len(evidence),
            dry_run=False,
        )
