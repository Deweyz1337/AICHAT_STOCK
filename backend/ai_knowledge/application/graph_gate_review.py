from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from django.db import transaction
from django.utils.dateparse import parse_datetime

from ai_knowledge.application.graph_staging import (
    GraphIdentityResolutionError,
    graph_candidate_eligibility,
    lock_graph_scope,
    resolve_candidate_identity_mapping,
)
from ai_knowledge.models import (
    GraphCompletenessStatus,
    GraphReviewStatus,
    GraphSourceGate,
    KnowledgeDocumentVersion,
    KnowledgeGraphSourceGateDecision,
    KnowledgeRelationCandidate,
    KnowledgeRelationSetCoverage,
    KnowledgeRelationSetReviewDecision,
)


ARTIFACT_SCHEMA = "ai-knowledge-graph-gate-review/v1"


class GraphGateReviewError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class LoadedReviewArtifact:
    path: Path
    sha256: str
    payload: dict[str, Any]


def load_review_artifact(
    path: Path,
    *,
    gate: str,
    target_id: str,
    decision: str,
    reviewer_id: str,
    reason: str,
    canonical_entity_id: str | None = None,
) -> LoadedReviewArtifact:
    resolved = path.resolve()
    if not resolved.is_file():
        raise GraphGateReviewError("artifact_missing", f"review artifact does not exist: {resolved}")
    raw = resolved.read_bytes()
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GraphGateReviewError("artifact_invalid_json", "artifact must be a UTF-8 JSON object") from exc
    if not isinstance(payload, dict):
        raise GraphGateReviewError("artifact_invalid_shape", "artifact must be a JSON object")
    expected = {
        "schema": ARTIFACT_SCHEMA,
        "gate": gate,
        "target_id": target_id,
        "decision": decision,
        "passed": decision == GraphReviewStatus.ACCEPTED,
        "reviewer_id": reviewer_id,
        "reason": reason,
    }
    mismatches = {
        key: {"expected": value, "actual": payload.get(key)}
        for key, value in expected.items()
        if payload.get(key) != value
    }
    if mismatches:
        raise GraphGateReviewError(
            "artifact_mismatch",
            json.dumps(mismatches, ensure_ascii=False, sort_keys=True),
        )
    actual_canonical_id = payload.get("canonical_entity_id")
    if canonical_entity_id is None and actual_canonical_id is not None:
        raise GraphGateReviewError(
            "artifact_canonical_target_unexpected",
            "canonical_entity_id is only valid when the identity review command names that target",
        )
    if canonical_entity_id is not None:
        if gate != "identity" or decision != GraphReviewStatus.ACCEPTED:
            raise GraphGateReviewError(
                "artifact_canonical_target_invalid_gate",
                "canonical entity mapping is only valid for an accepted identity review",
            )
        if actual_canonical_id != canonical_entity_id:
            raise GraphGateReviewError(
                "artifact_canonical_target_mismatch",
                f"expected canonical_entity_id={canonical_entity_id!r}, got {actual_canonical_id!r}",
            )
        if canonical_entity_id == target_id:
            raise GraphGateReviewError(
                "artifact_canonical_target_self_reference",
                "source occurrence cannot map to itself",
            )
    elif "canonical_entity_id" in payload:
        raise GraphGateReviewError(
            "artifact_canonical_target_invalid",
            "canonical_entity_id must be a non-empty string",
        )
    evidence = payload.get("evidence_artifacts")
    if not isinstance(evidence, list) or not evidence or not all(isinstance(item, str) and item for item in evidence):
        raise GraphGateReviewError("artifact_evidence_required", "at least one evidence artifact is required")
    return LoadedReviewArtifact(
        path=resolved,
        sha256=hashlib.sha256(raw).hexdigest(),
        payload=payload,
    )


def _latest_source_decision(version_id: int, gate: str, *, database_alias: str):
    return (
        KnowledgeGraphSourceGateDecision.objects.using(database_alias)
        .filter(version_id=version_id, gate=gate)
        .order_by("-created_at", "-id")
        .first()
    )


def refresh_candidate_gate_state(candidate: KnowledgeRelationCandidate, *, database_alias: str) -> None:
    temporal = _latest_source_decision(candidate.source_version_id, GraphSourceGate.TEMPORAL, database_alias=database_alias)
    rights = _latest_source_decision(candidate.source_version_id, GraphSourceGate.RIGHTS, database_alias=database_alias)
    candidate.known_as_of = (
        temporal.official_known_as_of
        if temporal and temporal.decision == GraphReviewStatus.ACCEPTED
        else None
    )
    candidate.access_policy_key = (
        rights.access_policy_key
        if rights and rights.decision == GraphReviewStatus.ACCEPTED
        else "rights-pending"
    )
    identity_error = None
    try:
        resolve_candidate_identity_mapping(candidate, database_alias=database_alias)
    except GraphIdentityResolutionError as exc:
        identity_error = exc
    if identity_error is not None:
        eligible, code = False, identity_error.code
    elif temporal is None:
        eligible, code = False, "temporal_gate_pending"
    elif temporal.decision != GraphReviewStatus.ACCEPTED:
        eligible, code = False, "temporal_gate_rejected"
    elif rights is None:
        eligible, code = False, "rights_gate_pending"
    elif rights.decision != GraphReviewStatus.ACCEPTED:
        eligible, code = False, "rights_gate_rejected"
    else:
        eligible, code = graph_candidate_eligibility(
            subject_review_status=candidate.subject.review_status,
            object_review_status=candidate.object.review_status,
            source_lifecycle=candidate.source_version.lifecycle,
            source_answer_acceptance=candidate.source_version.answer_acceptance,
            source_active=candidate.source_version.is_active,
            known_as_of=candidate.known_as_of,
            access_policy_key=candidate.access_policy_key,
        )
    if candidate.review_status != GraphReviewStatus.ACCEPTED:
        eligible = False
        code = "relation_review_required" if candidate.review_status == GraphReviewStatus.PENDING else "relation_rejected"
    candidate.graph_eligible = eligible
    candidate.ineligibility_code = "" if eligible else code
    candidate.save(
        using=database_alias,
        update_fields=["known_as_of", "access_policy_key", "graph_eligible", "ineligibility_code"],
    )


def refresh_source_candidates(version: KnowledgeDocumentVersion, *, database_alias: str) -> int:
    candidates = list(
        version.graph_relation_candidates.using(database_alias)
        .select_related("subject", "object", "source_version")
    )
    for candidate in candidates:
        refresh_candidate_gate_state(candidate, database_alias=database_alias)
    return len(candidates)


class SourceGateReviewService:
    def decide(
        self,
        *,
        version_id: str,
        gate: str,
        decision: str,
        reviewer_id: str,
        reason_code: str,
        reason: str,
        artifact_path: Path,
        database_alias: str,
    ) -> KnowledgeGraphSourceGateDecision:
        with transaction.atomic(using=database_alias):
            try:
                scope = (
                    KnowledgeDocumentVersion.objects.using(database_alias)
                    .select_related("document")
                    .only("version_id", "document__tenant_key", "document__corpus_id")
                    .get(version_id=version_id)
                )
            except KnowledgeDocumentVersion.DoesNotExist as exc:
                raise GraphGateReviewError("version_not_found", version_id) from exc
            lock_graph_scope(
                tenant_key=scope.document.tenant_key,
                corpus_id=scope.document.corpus_id,
                database_alias=database_alias,
            )
            return self._decide(
                version_id=version_id,
                gate=gate,
                decision=decision,
                reviewer_id=reviewer_id,
                reason_code=reason_code,
                reason=reason,
                artifact_path=artifact_path,
                database_alias=database_alias,
            )

    def _decide(
        self,
        *,
        version_id: str,
        gate: str,
        decision: str,
        reviewer_id: str,
        reason_code: str,
        reason: str,
        artifact_path: Path,
        database_alias: str,
    ) -> KnowledgeGraphSourceGateDecision:
        if gate not in GraphSourceGate.values:
            raise GraphGateReviewError("invalid_gate", gate)
        if decision not in (GraphReviewStatus.ACCEPTED, GraphReviewStatus.REJECTED):
            raise GraphGateReviewError("invalid_decision", decision)
        artifact = load_review_artifact(
            artifact_path,
            gate=gate,
            target_id=version_id,
            decision=decision,
            reviewer_id=reviewer_id,
            reason=reason,
        )
        try:
            version = (
                KnowledgeDocumentVersion.objects.using(database_alias)
                .select_for_update(of=("self",))
                .select_related("document")
                .get(version_id=version_id)
            )
        except KnowledgeDocumentVersion.DoesNotExist as exc:
            raise GraphGateReviewError("version_not_found", version_id) from exc
        known_as_of: datetime | None = None
        access_policy_key = ""
        if gate == GraphSourceGate.TEMPORAL and decision == GraphReviewStatus.ACCEPTED:
            known_as_of = parse_datetime(str(artifact.payload.get("official_known_as_of") or ""))
            if known_as_of is None or known_as_of.tzinfo is None:
                raise GraphGateReviewError("official_known_as_of_required", "accepted temporal review needs timezone-aware date-time")
        if gate == GraphSourceGate.RIGHTS and decision == GraphReviewStatus.ACCEPTED:
            access_policy_key = str(artifact.payload.get("access_policy_key") or "")
            if access_policy_key in {"", "rights-pending", "rights-rejected"}:
                raise GraphGateReviewError("approved_access_policy_required", access_policy_key)
        review = KnowledgeGraphSourceGateDecision.objects.using(database_alias).create(
            version=version,
            gate=gate,
            decision=decision,
            official_known_as_of=known_as_of,
            access_policy_key=access_policy_key,
            reviewer_id=reviewer_id,
            reason_code=reason_code,
            reason=reason,
            artifact_path=str(artifact.path),
            artifact_sha256=artifact.sha256,
            metadata={"evidence_artifacts": artifact.payload["evidence_artifacts"]},
        )
        refresh_source_candidates(version, database_alias=database_alias)
        return review


class CoverageReviewService:
    def decide(
        self,
        *,
        coverage_id: str,
        decision: str,
        reviewer_id: str,
        reason_code: str,
        reason: str,
        artifact_path: Path,
        database_alias: str,
    ) -> KnowledgeRelationSetReviewDecision:
        with transaction.atomic(using=database_alias):
            try:
                scope = (
                    KnowledgeRelationSetCoverage.objects.using(database_alias)
                    .only("tenant_key", "corpus_id")
                    .get(pk=coverage_id)
                )
            except KnowledgeRelationSetCoverage.DoesNotExist as exc:
                raise GraphGateReviewError("coverage_not_found", coverage_id) from exc
            lock_graph_scope(
                tenant_key=scope.tenant_key,
                corpus_id=scope.corpus_id,
                database_alias=database_alias,
            )
            return self._decide(
                coverage_id=coverage_id,
                decision=decision,
                reviewer_id=reviewer_id,
                reason_code=reason_code,
                reason=reason,
                artifact_path=artifact_path,
                database_alias=database_alias,
            )

    def _decide(
        self,
        *,
        coverage_id: str,
        decision: str,
        reviewer_id: str,
        reason_code: str,
        reason: str,
        artifact_path: Path,
        database_alias: str,
    ) -> KnowledgeRelationSetReviewDecision:
        if decision not in (GraphReviewStatus.ACCEPTED, GraphReviewStatus.REJECTED):
            raise GraphGateReviewError("invalid_decision", decision)
        artifact = load_review_artifact(
            artifact_path,
            gate="completeness",
            target_id=coverage_id,
            decision=decision,
            reviewer_id=reviewer_id,
            reason=reason,
        )
        try:
            coverage = (
                KnowledgeRelationSetCoverage.objects.using(database_alias)
                .select_for_update(of=("self",))
                .get(pk=coverage_id)
            )
        except (KnowledgeRelationSetCoverage.DoesNotExist, ValueError) as exc:
            raise GraphGateReviewError("coverage_not_found", coverage_id) from exc
        expected = artifact.payload.get("expected_cardinality")
        if decision == GraphReviewStatus.ACCEPTED:
            if not isinstance(expected, int) or expected < 0:
                raise GraphGateReviewError("expected_cardinality_required", "accepted completeness review needs a count")
            if expected != coverage.extracted_cardinality:
                raise GraphGateReviewError(
                    "cardinality_mismatch",
                    f"expected={expected} extracted={coverage.extracted_cardinality}",
                )
            coverage.expected_cardinality = expected
            coverage.completeness_status = GraphCompletenessStatus.COMPLETE
        else:
            coverage.expected_cardinality = expected if isinstance(expected, int) and expected >= 0 else None
            coverage.completeness_status = GraphCompletenessStatus.REJECTED
        coverage.review_status = decision
        coverage.save(
            using=database_alias,
            update_fields=["expected_cardinality", "completeness_status", "review_status"],
        )
        return KnowledgeRelationSetReviewDecision.objects.using(database_alias).create(
            coverage=coverage,
            decision=decision,
            expected_cardinality=coverage.expected_cardinality,
            reviewer_id=reviewer_id,
            reason_code=reason_code,
            reason=reason,
            artifact_path=str(artifact.path),
            artifact_sha256=artifact.sha256,
            metadata={"evidence_artifacts": artifact.payload["evidence_artifacts"]},
        )
