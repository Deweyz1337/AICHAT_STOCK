from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from django.db import transaction

from ai_knowledge.models import (
    AcceptanceStatus,
    KnowledgeDocumentVersion,
    KnowledgeReviewDecision,
)


class ReviewError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ReviewResult:
    version: KnowledgeDocumentVersion
    review: KnowledgeReviewDecision


def _load_artifact(path: Path) -> tuple[bytes, dict[str, Any]]:
    resolved = path.resolve()
    if not resolved.is_file():
        raise ReviewError("artifact_missing", f"review artifact does not exist: {resolved}")
    raw = resolved.read_bytes()
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReviewError("artifact_invalid_json", f"review artifact must be a UTF-8 JSON object: {resolved}") from exc
    if not isinstance(payload, dict):
        raise ReviewError("artifact_invalid_shape", "review artifact must contain a JSON object")
    return raw, payload


class KnowledgeReviewService:
    """Record an auditable human decision and move exactly one acceptance gate."""

    @transaction.atomic
    def decide(
        self,
        *,
        version_id: str,
        gate: str,
        decision: str,
        reviewer_id: str,
        artifact_path: Path,
        reason: str,
    ) -> ReviewResult:
        valid_gates = {choice for choice, _ in KnowledgeReviewDecision.Gate.choices}
        valid_decisions = {choice for choice, _ in KnowledgeReviewDecision.Decision.choices}
        if gate not in valid_gates:
            raise ReviewError("invalid_gate", f"unsupported review gate: {gate}")
        if decision not in valid_decisions:
            raise ReviewError("invalid_decision", f"unsupported review decision: {decision}")
        reviewer = " ".join(str(reviewer_id or "").split())
        review_reason = " ".join(str(reason or "").split())
        if not reviewer:
            raise ReviewError("reviewer_required", "reviewer_id is required")
        if not review_reason:
            raise ReviewError("reason_required", "review reason is required")

        resolved_artifact = artifact_path.resolve()
        raw, artifact = _load_artifact(resolved_artifact)
        expected_artifact = {
            "schema": "ai-knowledge-review-decision/v1",
            "version_id": version_id,
            "gate": gate,
            "decision": decision,
            "reviewer_id": reviewer,
            "reason": review_reason,
        }
        mismatches = {
            key: {"expected": expected, "actual": artifact.get(key)}
            for key, expected in expected_artifact.items()
            if artifact.get(key) != expected
        }
        if mismatches:
            raise ReviewError(
                "artifact_mismatch",
                f"review artifact does not match command decision: {json.dumps(mismatches, ensure_ascii=False)}",
            )
        expected_passed = decision == KnowledgeReviewDecision.Decision.ACCEPTED
        if artifact.get("passed") is not expected_passed:
            raise ReviewError(
                "artifact_pass_mismatch",
                f"artifact passed must be {str(expected_passed).lower()} for decision={decision}",
            )
        version = (
            KnowledgeDocumentVersion.objects.select_for_update()
            .select_related("document")
            .get(version_id=version_id)
        )
        if version.lifecycle != KnowledgeDocumentVersion.Lifecycle.STAGED or version.is_active:
            raise ReviewError(
                "version_not_staged",
                f"reviews require an inactive staged version: {version_id}",
            )
        if version.mechanical_acceptance != AcceptanceStatus.ACCEPTED:
            raise ReviewError("mechanical_gate_closed", version_id)
        if gate == KnowledgeReviewDecision.Gate.ANSWER and version.retrieval_acceptance != AcceptanceStatus.ACCEPTED:
            raise ReviewError("retrieval_gate_closed", version_id)
        if (
            gate == KnowledgeReviewDecision.Gate.RETRIEVAL
            and version.answer_acceptance == AcceptanceStatus.ACCEPTED
            and decision != KnowledgeReviewDecision.Decision.ACCEPTED
        ):
            raise ReviewError(
                "answer_gate_already_accepted",
                "cannot reject retrieval after answer acceptance; create a replacement version",
            )

        review = KnowledgeReviewDecision.objects.create(
            version=version,
            gate=gate,
            decision=decision,
            reviewer_id=reviewer,
            artifact_path=str(resolved_artifact),
            artifact_sha256=hashlib.sha256(raw).hexdigest(),
            artifact_schema=str(artifact.get("schema", ""))[:160],
            reason=review_reason,
            metadata={
                "artifact_keys": sorted(str(key) for key in artifact.keys()),
            },
        )
        field = "retrieval_acceptance" if gate == KnowledgeReviewDecision.Gate.RETRIEVAL else "answer_acceptance"
        setattr(version, field, decision)
        version.save(update_fields=[field])
        return ReviewResult(version=version, review=review)
