from __future__ import annotations

import json
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.db.models import Q

from ai_knowledge.application.graph_gate_review import (
    GraphGateReviewError,
    load_review_artifact,
    refresh_candidate_gate_state,
)
from ai_knowledge.application.graph_staging import (
    GraphIdentityResolutionError,
    lock_graph_scope,
    resolve_reviewed_source_occurrence,
    validate_canonical_identity_target,
)
from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import (
    GraphCompletenessStatus,
    GraphReviewStatus,
    KnowledgeEntity,
    KnowledgeEntityReviewDecision,
    KnowledgeEntityMention,
    KnowledgeRelation,
    KnowledgeRelationCandidate,
    KnowledgeRelationReviewDecision,
    KnowledgeRelationSetCoverage,
)


class Command(BaseCommand):
    help = "Append an offline R3 entity-identity decision; this never publishes a graph release."

    def add_arguments(self, parser):
        parser.add_argument("entity_id")
        parser.add_argument("decision", choices=(GraphReviewStatus.ACCEPTED, GraphReviewStatus.REJECTED))
        parser.add_argument("--reviewer", required=True)
        parser.add_argument("--reason-code", required=True)
        parser.add_argument("--reason", required=True)
        parser.add_argument("--artifact", required=True, type=Path)
        parser.add_argument(
            "--canonical-entity-id",
            help="Map this pending source occurrence to an already-reviewed canonical entity.",
        )

    def handle(self, *args, **options):
        alias = knowledge_database_alias()
        try:
            entity = KnowledgeEntity.objects.using(alias).get(pk=options["entity_id"])
        except (KnowledgeEntity.DoesNotExist, ValueError, ValidationError) as exc:
            raise CommandError("Unknown graph entity") from exc
        decision = options["decision"]
        canonical_entity_id = options.get("canonical_entity_id")
        if canonical_entity_id and decision != GraphReviewStatus.ACCEPTED:
            raise CommandError("canonical_entity_mapping_requires_acceptance")
        try:
            artifact = load_review_artifact(
                options["artifact"],
                gate="identity",
                target_id=str(entity.id),
                decision=decision,
                reviewer_id=options["reviewer"],
                reason=options["reason"],
                canonical_entity_id=canonical_entity_id,
            )
        except GraphGateReviewError as exc:
            raise CommandError(f"{exc.code}: {exc}") from exc
        try:
            if canonical_entity_id:
                result = self._map_source_occurrence(
                    alias=alias,
                    entity_id=entity.id,
                    canonical_entity_id=canonical_entity_id,
                    decision=decision,
                    artifact=artifact,
                    reviewer_id=options["reviewer"],
                    reason_code=options["reason_code"],
                    reason=options["reason"],
                )
            else:
                result = self._review_entity(
                    alias=alias,
                    entity_id=entity.id,
                    decision=decision,
                    artifact=artifact,
                    reviewer_id=options["reviewer"],
                    reason_code=options["reason_code"],
                    reason=options["reason"],
                )
        except (GraphGateReviewError, GraphIdentityResolutionError) as exc:
            raise CommandError(f"{exc.code}: {exc}") from exc
        except IntegrityError as exc:
            raise CommandError("canonical_mapping_collision: candidate or release identity key collided") from exc
        self.stdout.write(json.dumps(result, indent=2, sort_keys=True))

    @staticmethod
    def _review_entity(
        *, alias, entity_id, decision, artifact, reviewer_id, reason_code, reason
    ) -> dict:
        with transaction.atomic(using=alias):
            try:
                scope = KnowledgeEntity.objects.using(alias).only("tenant_key", "corpus_id").get(pk=entity_id)
            except (KnowledgeEntity.DoesNotExist, ValueError, ValidationError) as exc:
                raise GraphGateReviewError("entity_not_found", str(entity_id)) from exc
            lock_graph_scope(
                tenant_key=scope.tenant_key,
                corpus_id=scope.corpus_id,
                database_alias=alias,
            )
            entity = (
                KnowledgeEntity.objects.using(alias)
                .select_for_update(of=("self",))
                .get(pk=entity_id)
            )
            if KnowledgeEntityReviewDecision.objects.using(alias).filter(
                entity=entity, metadata__has_key="canonical_entity_id"
            ).exists():
                raise GraphGateReviewError(
                    "entity_already_mapped",
                    "plain accept/reject cannot change a mapped source occurrence",
                )
            latest = (
                KnowledgeEntityReviewDecision.objects.using(alias)
                .filter(entity=entity)
                .order_by("-created_at", "-id")
                .first()
            )
            if latest is not None and (latest.artifact_sha256 != artifact.sha256 or latest.decision != decision):
                old_match = KnowledgeEntityReviewDecision.objects.using(alias).filter(
                    entity=entity,
                    artifact_sha256=artifact.sha256,
                    decision=decision,
                ).exists()
                if old_match:
                    raise GraphGateReviewError(
                        "entity_review_replay_stale",
                        "an older decision artifact cannot be replayed after a later identity decision",
                    )
            if latest is not None and latest.artifact_sha256 == artifact.sha256 and latest.decision == decision:
                prior = latest
                if (
                    prior.authority_kind_snapshot != entity.authority_kind
                    or prior.authority_ref_snapshot != entity.authority_ref
                    or entity.review_status != decision
                    or entity.graph_eligible != (decision == GraphReviewStatus.ACCEPTED)
                ):
                    raise GraphGateReviewError(
                        "entity_authority_snapshot_mismatch",
                        "latest decision artifact no longer matches the entity authority or reviewed state",
                    )
                return {
                    "entity_id": str(entity.id),
                    "review_id": str(prior.id),
                    "decision": decision,
                    "graph_eligible": entity.graph_eligible,
                    "graph_published": False,
                    "idempotent_replay": True,
                    "chat_serving_enabled": False,
                }
            entity.review_status = decision
            entity.graph_eligible = decision == GraphReviewStatus.ACCEPTED
            entity.save(using=alias, update_fields=["review_status", "graph_eligible", "updated_at"])
            review = KnowledgeEntityReviewDecision.objects.using(alias).create(
                entity=entity,
                decision=decision,
                reviewer_id=reviewer_id,
                authority_kind_snapshot=entity.authority_kind,
                authority_ref_snapshot=entity.authority_ref,
                reason_code=reason_code,
                reason=reason,
                artifact_path=str(artifact.path),
                artifact_sha256=artifact.sha256,
                metadata={
                    "entity_graph_eligible_after_decision": entity.graph_eligible,
                    "evidence_artifacts": artifact.payload["evidence_artifacts"],
                },
            )
            candidates = (
                KnowledgeRelationCandidate.objects.using(alias)
                .filter(Q(subject=entity) | Q(object=entity))
                .select_related("subject", "object", "source_version")
            )
            for candidate in candidates:
                refresh_candidate_gate_state(candidate, database_alias=alias)
        return {
            "entity_id": str(entity.id),
            "review_id": str(review.id),
            "decision": decision,
            "graph_eligible": entity.graph_eligible,
            "graph_published": False,
            "idempotent_replay": False,
            "chat_serving_enabled": False,
        }

    @staticmethod
    def _map_source_occurrence(
        *, alias, entity_id, canonical_entity_id, decision, artifact, reviewer_id, reason_code, reason
    ) -> dict:
        with transaction.atomic(using=alias):
            try:
                scope_rows = list(
                    KnowledgeEntity.objects.using(alias)
                    .filter(pk__in=(entity_id, canonical_entity_id))
                    .values("id", "tenant_key", "corpus_id")
                )
            except (KnowledgeEntity.DoesNotExist, ValueError, ValidationError) as exc:
                raise GraphGateReviewError("identity_mapping_entity_not_found", "source or canonical entity is unknown") from exc
            scope_by_id = {str(item["id"]): (item["tenant_key"], item["corpus_id"]) for item in scope_rows}
            if str(entity_id) not in scope_by_id or str(canonical_entity_id) not in scope_by_id:
                raise GraphGateReviewError("identity_mapping_entity_not_found", "source or canonical entity is unknown")
            if scope_by_id[str(entity_id)] != scope_by_id[str(canonical_entity_id)]:
                raise GraphGateReviewError(
                    "identity_mapping_scope_mismatch",
                    "canonical target must be in the same tenant and corpus",
                )
            tenant_key, corpus_id = scope_by_id[str(entity_id)]
            lock_graph_scope(tenant_key=tenant_key, corpus_id=corpus_id, database_alias=alias)
            locked_entities = list(
                KnowledgeEntity.objects.using(alias)
                .select_for_update(of=("self",))
                .filter(pk__in=(entity_id, canonical_entity_id))
                .order_by("id")
            )
            entities_by_id = {str(item.id): item for item in locked_entities}
            source = entities_by_id.get(str(entity_id))
            canonical = entities_by_id.get(str(canonical_entity_id))
            if source is None or canonical is None:
                raise GraphGateReviewError("identity_mapping_entity_not_found", "source or canonical entity is unknown")
            mapping_history = KnowledgeEntityReviewDecision.objects.using(alias).filter(
                entity=source,
                metadata__has_key="canonical_entity_id",
            )
            if mapping_history.exists():
                try:
                    current_target = resolve_reviewed_source_occurrence(source, database_alias=alias)
                except GraphIdentityResolutionError:
                    raise
                latest = (
                    KnowledgeEntityReviewDecision.objects.using(alias)
                    .filter(entity=source)
                    .order_by("-created_at", "-id")
                    .first()
                )
                if current_target.id == canonical.id and latest is not None and latest.artifact_sha256 == artifact.sha256:
                    return {
                        "entity_id": str(source.id),
                        "canonical_entity_id": str(canonical.id),
                        "review_id": str(latest.id),
                        "decision": decision,
                        "graph_eligible": False,
                        "mapped_candidate_count": len((latest.metadata or {}).get("mapped_candidate_ids", [])),
                        "preserved_mention_count": len((latest.metadata or {}).get("source_mention_ids", [])),
                        "graph_published": False,
                        "idempotent_replay": True,
                        "chat_serving_enabled": False,
                    }
                raise GraphGateReviewError(
                    "identity_mapping_already_reviewed",
                    "source occurrence already has a different reviewed canonical mapping",
                )
            if source.authority_kind != "source_occurrence":
                raise GraphGateReviewError("identity_mapping_source_invalid", "only staged source occurrences can be mapped")
            if source.review_status != GraphReviewStatus.PENDING or source.graph_eligible:
                raise GraphGateReviewError(
                    "identity_mapping_source_not_pending",
                    "only pending, ineligible source occurrences can be mapped",
                )
            if (
                source.id == canonical.id
                or source.tenant_key != canonical.tenant_key
                or source.corpus_id != canonical.corpus_id
                or source.entity_type != canonical.entity_type
            ):
                raise GraphGateReviewError(
                    "identity_mapping_scope_mismatch",
                    "canonical target must be a different entity of the same type, tenant, and corpus",
                )
            try:
                validate_canonical_identity_target(canonical, database_alias=alias)
            except GraphIdentityResolutionError as exc:
                raise GraphGateReviewError(exc.code, str(exc)) from exc

            if KnowledgeRelationCandidate.objects.using(alias).filter(subject=source).exists():
                raise GraphGateReviewError(
                    "identity_mapping_subject_collision",
                    "source occurrence appears as a relation subject and cannot be remapped as an object",
                )
            candidates = list(
                KnowledgeRelationCandidate.objects.using(alias)
                .select_for_update(of=("self",))
                .filter(object=source)
                .select_related("subject", "object", "source_version", "source_chunk")
                .order_by("id")
            )
            if not candidates:
                raise GraphGateReviewError(
                    "identity_mapping_no_candidates",
                    "source occurrence has no staged relation candidates to preserve through mapping",
                )
            mention_ids = list(
                KnowledgeEntityMention.objects.using(alias)
                .select_for_update()
                .filter(entity=source)
                .order_by("id")
                .values_list("id", flat=True)
            )
            candidate_ids = [candidate.id for candidate in candidates]
            for candidate in candidates:
                if (
                    candidate.tenant_key != source.tenant_key
                    or candidate.corpus_id != source.corpus_id
                    or candidate.review_status != GraphReviewStatus.PENDING
                    or candidate.graph_eligible
                ):
                    raise GraphGateReviewError(
                        "identity_mapping_candidate_not_pending",
                        f"candidate {candidate.id} is outside the pending source scope",
                    )
                if KnowledgeRelationReviewDecision.objects.using(alias).filter(candidate=candidate).exists():
                    raise GraphGateReviewError(
                        "identity_mapping_candidate_reviewed",
                        f"candidate {candidate.id} already has terminal relation review history",
                    )
                if candidate.published_relations.exists():
                    raise GraphGateReviewError(
                        "identity_mapping_candidate_published",
                        f"candidate {candidate.id} already appears in a graph release",
                    )
                if KnowledgeRelationCandidate.objects.using(alias).filter(
                    tenant_key=candidate.tenant_key,
                    corpus_id=candidate.corpus_id,
                    subject_id=candidate.subject_id,
                    predicate=candidate.predicate,
                    object_id=canonical.id,
                    source_version_id=candidate.source_version_id,
                ).exclude(pk=candidate.pk).exists():
                    raise GraphGateReviewError(
                        "identity_mapping_candidate_key_collision",
                        f"candidate {candidate.id} would collide with an existing canonical candidate",
                    )
                if KnowledgeRelationCandidate.objects.using(alias).filter(
                    tenant_key=candidate.tenant_key,
                    corpus_id=candidate.corpus_id,
                    subject_id=candidate.subject_id,
                    predicate=candidate.predicate,
                    object_id=canonical.id,
                    reporting_period_end=candidate.reporting_period_end,
                ).exclude(pk=candidate.pk).exists():
                    raise GraphGateReviewError(
                        "identity_mapping_same_period_collision",
                        f"candidate {candidate.id} conflicts with an existing assertion for the same period",
                    )
                if KnowledgeRelation.objects.using(alias).filter(
                    subject_id=candidate.subject_id,
                    predicate=candidate.predicate,
                    object_id=canonical.id,
                    reporting_period_end=candidate.reporting_period_end,
                ).exists():
                    raise GraphGateReviewError(
                        "identity_mapping_release_collision",
                        f"candidate {candidate.id} would collide with an existing release relation",
                    )
                terminal_coverage_rows = KnowledgeRelationSetCoverage.objects.using(alias).filter(
                    tenant_key=candidate.tenant_key,
                    corpus_id=candidate.corpus_id,
                    subject_id=candidate.subject_id,
                    predicate=candidate.predicate,
                    reporting_period_end=candidate.reporting_period_end,
                )
                source_candidate_is_in_terminal_coverage = any(
                    str(item.get("candidate_id") or "") == str(candidate.id)
                    and (
                        coverage.review_status in {GraphReviewStatus.ACCEPTED, GraphReviewStatus.REJECTED}
                        or coverage.completeness_status
                        in {GraphCompletenessStatus.COMPLETE, GraphCompletenessStatus.REJECTED}
                    )
                    for coverage in terminal_coverage_rows
                    for item in (coverage.evidence or [])
                    if isinstance(item, dict)
                )
                if source_candidate_is_in_terminal_coverage:
                    raise GraphGateReviewError(
                        "identity_mapping_terminal_coverage",
                        f"candidate {candidate.id} belongs to terminal relation-set coverage",
                    )

            # Only pending candidate endpoints are redirected. Source mentions and
            # aliases remain on their occurrence receipts; canonical target history,
            # relations, evidence and coverage are left untouched.
            for candidate in candidates:
                candidate.object = canonical
                candidate.save(using=alias, update_fields=["object"])
            review = KnowledgeEntityReviewDecision.objects.using(alias).create(
                entity=source,
                decision=GraphReviewStatus.ACCEPTED,
                reviewer_id=reviewer_id,
                authority_kind_snapshot=source.authority_kind,
                authority_ref_snapshot=source.authority_ref,
                reason_code=reason_code,
                reason=reason,
                artifact_path=str(artifact.path),
                artifact_sha256=artifact.sha256,
                metadata={
                    "entity_graph_eligible_after_decision": False,
                    "evidence_artifacts": artifact.payload["evidence_artifacts"],
                    "canonical_entity_id": str(canonical.id),
                    "source_occurrence_id": str(source.id),
                    "mapped_candidate_ids": [str(value) for value in candidate_ids],
                    "source_mention_ids": [str(value) for value in mention_ids],
                },
            )
        return {
            "entity_id": str(source.id),
            "canonical_entity_id": str(canonical.id),
            "review_id": str(review.id),
            "decision": decision,
            "graph_eligible": False,
            "mapped_candidate_count": len(candidate_ids),
            "preserved_mention_count": len(mention_ids),
            "graph_published": False,
            "idempotent_replay": False,
            "chat_serving_enabled": False,
        }
