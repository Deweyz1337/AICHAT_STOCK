from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from django.db import transaction
from django.utils import timezone

from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import (
    KnowledgeDocumentVersion,
    KnowledgeRelationCorrection,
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
    version = (
        KnowledgeDocumentVersion.objects.using(alias)
        .prefetch_related("chunks", "graph_relation_candidates__published_relations__evidence")
        .get(version_id=version_id)
    )
    source_answer_eligible = bool(
        version.is_active
        and version.lifecycle == "published"
        and version.answer_acceptance == "accepted"
        and version.chunks.filter(searchable=True).exists()
    )
    candidates = version.graph_relation_candidates.filter(graph_eligible=True)
    relations = []
    evidence = []
    for candidate in version.graph_relation_candidates.all():
        for relation in candidate.published_relations.filter(tombstoned_at__isnull=True):
            relations.append(relation)
            evidence.extend(item for item in relation.evidence.all() if not item.revocation_ref)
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
    candidate_count = candidates.count()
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
    with transaction.atomic(using=alias):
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
        candidates.update(
            graph_eligible=False,
            ineligibility_code="source_revoked_or_superseded",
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
