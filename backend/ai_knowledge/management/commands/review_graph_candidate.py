from __future__ import annotations

import json
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ai_knowledge.application.graph_gate_review import (
    GraphGateReviewError,
    load_review_artifact,
    refresh_candidate_gate_state,
)
from ai_knowledge.application.graph_staging import (
    GraphIdentityResolutionError,
    lock_graph_scope,
    resolve_candidate_identity_mapping,
)
from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import (
    GraphReviewStatus,
    KnowledgeRelationCandidate,
    KnowledgeRelationReviewDecision,
)


class Command(BaseCommand):
    help = "Append a review decision for an offline R3 candidate; this never publishes a graph release."

    def add_arguments(self, parser):
        parser.add_argument("candidate_id")
        parser.add_argument("decision", choices=(GraphReviewStatus.ACCEPTED, GraphReviewStatus.REJECTED))
        parser.add_argument("--reviewer", required=True)
        parser.add_argument("--reason-code", required=True)
        parser.add_argument("--reason", required=True)
        parser.add_argument("--artifact", required=True, type=Path)

    def handle(self, *args, **options):
        alias = knowledge_database_alias()
        try:
            scope = KnowledgeRelationCandidate.objects.using(alias).only(
                "tenant_key", "corpus_id"
            ).get(pk=options["candidate_id"])
        except (KnowledgeRelationCandidate.DoesNotExist, ValueError, ValidationError) as exc:
            raise CommandError("Unknown graph candidate") from exc
        decision = options["decision"]
        try:
            artifact = load_review_artifact(
                options["artifact"],
                gate="relation",
                target_id=str(scope.id),
                decision=decision,
                reviewer_id=options["reviewer"],
                reason=options["reason"],
            )
        except GraphGateReviewError as exc:
            raise CommandError(f"{exc.code}: {exc}") from exc
        with transaction.atomic(using=alias):
            lock_graph_scope(
                tenant_key=scope.tenant_key,
                corpus_id=scope.corpus_id,
                database_alias=alias,
            )
            try:
                candidate = (
                    KnowledgeRelationCandidate.objects.using(alias)
                    .select_for_update(of=("self",))
                    .select_related("subject", "object", "source_version", "source_chunk")
                    .get(pk=options["candidate_id"])
                )
            except (KnowledgeRelationCandidate.DoesNotExist, ValueError, ValidationError) as exc:
                raise CommandError("Graph candidate changed or disappeared during review") from exc
            try:
                identity_mapping = (
                    resolve_candidate_identity_mapping(candidate, database_alias=alias)
                    if decision == GraphReviewStatus.ACCEPTED
                    else None
                )
            except GraphIdentityResolutionError as exc:
                raise CommandError(f"{exc.code}: {exc}") from exc
            candidate.review_status = decision
            candidate.graph_eligible = False
            candidate.ineligibility_code = "relation_rejected" if decision == GraphReviewStatus.REJECTED else "gate_refresh_required"
            candidate.save(
                using=alias,
                update_fields=["review_status", "graph_eligible", "ineligibility_code"],
            )
            refresh_candidate_gate_state(candidate, database_alias=alias)
            review = KnowledgeRelationReviewDecision.objects.using(alias).create(
                candidate=candidate,
                decision=decision,
                reviewer_id=options["reviewer"],
                reason_code=options["reason_code"],
                reason=options["reason"],
                artifact_path=str(artifact.path),
                artifact_sha256=artifact.sha256,
                metadata={
                    "candidate_graph_eligible_after_decision": candidate.graph_eligible,
                    "ineligibility_code": candidate.ineligibility_code,
                    "evidence_artifacts": artifact.payload["evidence_artifacts"],
                    **(
                        {"identity_mapping_review": identity_mapping}
                        if identity_mapping is not None
                        else {}
                    ),
                },
            )
        self.stdout.write(
            json.dumps(
                {
                    "candidate_id": str(candidate.id),
                    "review_id": str(review.id),
                    "decision": decision,
                    "graph_eligible": candidate.graph_eligible,
                    "ineligibility_code": candidate.ineligibility_code,
                    "graph_published": False,
                    "chat_serving_enabled": False,
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
