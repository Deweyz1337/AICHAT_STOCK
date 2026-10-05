from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from datetime import date
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from jsonschema import Draft202012Validator, FormatChecker

from ai_knowledge.application.graph_staging import lock_graph_scope
from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import (
    GraphCompletenessStatus,
    GraphReviewStatus,
    KnowledgeDocumentVersion,
    KnowledgeEntityReviewDecision,
    KnowledgeGraphSourceGateDecision,
    KnowledgeRelationCandidate,
    KnowledgeRelationReviewDecision,
    KnowledgeRelationSetCoverage,
    KnowledgeRelationSetReviewDecision,
)


REVIEW_SCHEMA = "ai-knowledge-graph-gate-review/v1"


def _canonical_json(value: object) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")


def _safe_name(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", value).strip("-")


class Command(BaseCommand):
    help = (
        "Resolve an exact graph review plan, materialize per-target audit artifacts, "
        "and optionally apply all gate decisions in one database transaction."
    )

    def add_arguments(self, parser):
        parser.add_argument("--plan", required=True, type=Path)
        parser.add_argument("--artifact-dir", type=Path)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        plan_path = options["plan"].resolve()
        try:
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise CommandError(f"review plan does not exist: {plan_path}") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CommandError("review plan must be valid UTF-8 JSON") from exc

        schema_path = (
            Path(__file__).resolve().parents[4]
            / "contracts"
            / "ai_knowledge"
            / "v1"
            / "graph_review_plan.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        errors = sorted(
            Draft202012Validator(
                schema,
                format_checker=FormatChecker(),
            ).iter_errors(plan),
            key=lambda error: list(error.path),
        )
        if errors:
            details = "; ".join(
                f"{'/'.join(map(str, error.path)) or '<root>'}: {error.message}"
                for error in errors
            )
            raise CommandError(f"review plan schema validation failed: {details}")

        alias = knowledge_database_alias()
        artifact_dir = (
            options["artifact_dir"].resolve()
            if options["artifact_dir"]
            else plan_path.parent / f"{plan_path.stem}.artifacts"
        )
        applied = 0
        skipped = 0
        if options["apply"]:
            with transaction.atomic(using=alias):
                lock_graph_scope(
                    tenant_key=plan["tenant_key"],
                    corpus_id=plan["corpus_id"],
                    database_alias=alias,
                )
                reviews, summary = self._resolve(plan=plan, database_alias=alias)
                materialized = self._materialize(reviews=reviews, artifact_dir=artifact_dir)
                for review, artifact_path, artifact_sha256 in materialized:
                    if self._already_applied(
                        review=review,
                        artifact_sha256=artifact_sha256,
                        database_alias=alias,
                    ):
                        skipped += 1
                        continue
                    self._apply_one(review=review, artifact_path=artifact_path)
                    applied += 1
        else:
            reviews, summary = self._resolve(plan=plan, database_alias=alias)
            materialized = self._materialize(reviews=reviews, artifact_dir=artifact_dir)

        result = {
            "schema": "ai-knowledge-graph-review-plan-result/v1",
            "plan": str(plan_path),
            "plan_sha256": hashlib.sha256(_canonical_json(plan)).hexdigest(),
            "artifact_dir": str(artifact_dir),
            "database_alias": alias,
            "mode": "applied" if options["apply"] else "dry-run",
            "resolved": summary,
            "review_artifacts": len(materialized),
            "applied": applied,
            "skipped_existing": skipped,
            "chat_serving_enabled": False,
        }
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))

    def _resolve(self, *, plan: dict, database_alias: str) -> tuple[list[dict], dict]:
        tenant_key = plan["tenant_key"]
        corpus_id = plan["corpus_id"]
        reviewer_id = plan["reviewer_id"]
        rights_policy = plan["rights_policy"]
        reviews: list[dict] = []
        entities: dict[str, set[str]] = defaultdict(set)
        candidate_ids: set[str] = set()
        coverage_ids: set[str] = set()
        version_ids: set[str] = set()

        for source in plan["sources"]:
            try:
                version = (
                    KnowledgeDocumentVersion.objects.using(database_alias)
                    .select_related("document")
                    .get(
                        version_id=source["version_id"],
                        document__tenant_key=tenant_key,
                        document__corpus_id=corpus_id,
                    )
                )
            except KnowledgeDocumentVersion.DoesNotExist as exc:
                raise CommandError(f"source version not found in corpus: {source['version_id']}") from exc
            if version.version_id in version_ids:
                raise CommandError(f"duplicate source version in plan: {version.version_id}")
            version_ids.add(version.version_id)
            source_evidence = [
                source["official_url"],
                f"version:{version.version_id}",
                f"source-file:{version.source_file}",
            ]
            reviews.extend(
                [
                    self._review(
                        gate="temporal",
                        target_id=version.version_id,
                        reviewer_id=reviewer_id,
                        reason_code="official_publication_date_verified",
                        reason=source["temporal_reason"],
                        evidence=source_evidence,
                        official_known_as_of=source["official_known_as_of"],
                    ),
                    self._review(
                        gate="rights",
                        target_id=version.version_id,
                        reviewer_id=reviewer_id,
                        reason_code="local_development_use_approved",
                        reason=plan["rights_reason"],
                        evidence=source_evidence + [f"policy-scope:{plan['rights_scope']}"],
                        access_policy_key=rights_policy,
                    ),
                ]
            )

            for relation_set in source["relation_sets"]:
                period = date.fromisoformat(relation_set["reporting_period_end"])
                candidates = list(
                    KnowledgeRelationCandidate.objects.using(database_alias)
                    .filter(
                        tenant_key=tenant_key,
                        corpus_id=corpus_id,
                        source_version=version,
                        source_chunk_id=relation_set["chunk_id"],
                        predicate=relation_set["predicate"],
                        reporting_period_end=period,
                    )
                    .select_related("subject", "object", "source_chunk")
                    .order_by("object__canonical_name", "id")
                )
                expected = relation_set["expected_cardinality"]
                if len(candidates) != expected:
                    raise CommandError(
                        "candidate cardinality mismatch for "
                        f"{version.version_id}/{relation_set['predicate']}/{period}: "
                        f"expected={expected} resolved={len(candidates)}"
                    )
                subjects = {str(candidate.subject_id) for candidate in candidates}
                if len(subjects) != 1:
                    raise CommandError("relation set must resolve to exactly one subject")
                subject = candidates[0].subject
                try:
                    coverage = KnowledgeRelationSetCoverage.objects.using(database_alias).get(
                        tenant_key=tenant_key,
                        corpus_id=corpus_id,
                        subject=subject,
                        predicate=relation_set["predicate"],
                        reporting_period_end=period,
                    )
                except KnowledgeRelationSetCoverage.DoesNotExist as exc:
                    raise CommandError("matching completeness coverage row is missing") from exc
                if coverage.extracted_cardinality != expected:
                    raise CommandError(
                        f"coverage extracted cardinality differs from plan: {coverage.id}"
                    )
                coverage_ids.add(str(coverage.id))
                set_evidence = source_evidence + [
                    f"chunk:{relation_set['chunk_id']}",
                    f"page:{candidates[0].source_chunk.page_start}-{candidates[0].source_chunk.page_end}",
                ]
                entities[str(subject.id)].update(set_evidence)
                for candidate in candidates:
                    candidate_id = str(candidate.id)
                    if candidate_id in candidate_ids:
                        raise CommandError(f"candidate selected by multiple relation sets: {candidate_id}")
                    candidate_ids.add(candidate_id)
                    entities[str(candidate.object_id)].update(set_evidence)
                    reviews.append(
                        self._review(
                            gate="relation",
                            target_id=candidate_id,
                            reviewer_id=reviewer_id,
                            reason_code="exact_closed_table_row_verified",
                            reason=relation_set["relation_reason"],
                            evidence=set_evidence,
                        )
                    )
                reviews.append(
                    self._review(
                        gate="completeness",
                        target_id=str(coverage.id),
                        reviewer_id=reviewer_id,
                        reason_code="closed_table_cardinality_verified",
                        reason=relation_set["completeness_reason"],
                        evidence=set_evidence,
                        expected_cardinality=expected,
                    )
                )

        identity_reviews = [
            self._review(
                gate="identity",
                target_id=entity_id,
                reviewer_id=reviewer_id,
                reason_code="document_scoped_identity_verified",
                reason=plan["identity_reason"],
                evidence=sorted(evidence),
            )
            for entity_id, evidence in sorted(entities.items())
        ]
        reviews = identity_reviews + reviews
        gate_order = {"identity": 0, "temporal": 1, "rights": 2, "relation": 3, "completeness": 4}
        reviews.sort(key=lambda item: (gate_order[item["gate"]], item["target_id"]))
        return reviews, {
            "sources": len(version_ids),
            "identity_entities": len(entities),
            "relation_candidates": len(candidate_ids),
            "complete_relation_sets": len(coverage_ids),
            "gate_decisions": len(reviews),
        }

    @staticmethod
    def _review(
        *,
        gate: str,
        target_id: str,
        reviewer_id: str,
        reason_code: str,
        reason: str,
        evidence: list[str],
        **extra,
    ) -> dict:
        return {
            "schema": REVIEW_SCHEMA,
            "gate": gate,
            "target_id": target_id,
            "decision": "accepted",
            "passed": True,
            "reviewer_id": reviewer_id,
            "reason_code": reason_code,
            "reason": reason,
            "evidence_artifacts": list(dict.fromkeys(evidence)),
            **extra,
        }

    @staticmethod
    def _materialize(*, reviews: list[dict], artifact_dir: Path):
        planned = []
        for index, review in enumerate(reviews, start=1):
            artifact_payload = {
                key: value
                for key, value in review.items()
                if key != "reason_code"
            }
            raw = _canonical_json(artifact_payload)
            name = f"{index:03d}-{review['gate']}-{_safe_name(review['target_id'])}.json"
            path = artifact_dir / name
            planned.append((review, path.resolve(), raw, hashlib.sha256(raw).hexdigest()))

        # Artifact names are part of the review receipt. Never overwrite a
        # prior proof when a revised plan resolves to the same gate/target.
        # Inspect every destination before creating any new files so a later
        # collision cannot leave a partially replaced review bundle.
        pending_writes = []
        for review, path, raw, digest in planned:
            if not path.exists():
                pending_writes.append((review, path, raw, digest))
                continue
            if not path.is_file() or path.read_bytes() != raw:
                raise CommandError(
                    f"review artifact path is immutable and already contains different bytes: {path}"
                )

        artifact_dir.mkdir(parents=True, exist_ok=True)
        for review, path, raw, digest in pending_writes:
            try:
                with path.open("xb") as artifact_file:
                    artifact_file.write(raw)
            except FileExistsError:
                # Another writer may have materialized the same plan between
                # preflight and create. Reuse only identical bytes.
                if not path.is_file() or path.read_bytes() != raw:
                    raise CommandError(
                        f"review artifact path is immutable and already contains different bytes: {path}"
                    )
        return [(review, path, digest) for review, path, _raw, digest in planned]

    @staticmethod
    def _already_applied(*, review: dict, artifact_sha256: str, database_alias: str) -> bool:
        lookups = {
            "identity": (
                KnowledgeEntityReviewDecision,
                {"entity_id": review["target_id"]},
            ),
            "temporal": (
                KnowledgeGraphSourceGateDecision,
                {"version__version_id": review["target_id"], "gate": "temporal"},
            ),
            "rights": (
                KnowledgeGraphSourceGateDecision,
                {"version__version_id": review["target_id"], "gate": "rights"},
            ),
            "relation": (
                KnowledgeRelationReviewDecision,
                {"candidate_id": review["target_id"]},
            ),
            "completeness": (
                KnowledgeRelationSetReviewDecision,
                {"coverage_id": review["target_id"]},
            ),
        }
        model, filters = lookups[review["gate"]]
        decisions = model.objects.using(database_alias).filter(**filters)
        latest = decisions.order_by("-created_at", "-id").first()
        exact_decision = (
            latest is not None
            and latest.decision == review["decision"]
            and latest.artifact_sha256 == artifact_sha256
        )
        if exact_decision:
            state_matches = True
            if review["gate"] == "identity":
                entity = latest.entity
                state_matches = (
                    entity.review_status == review["decision"]
                    and entity.graph_eligible == (review["decision"] == GraphReviewStatus.ACCEPTED)
                    and (latest.metadata or {}).get("entity_graph_eligible_after_decision") == entity.graph_eligible
                )
            elif review["gate"] == "relation":
                candidate = latest.candidate
                state_matches = candidate.review_status == review["decision"]
            elif review["gate"] == "completeness":
                coverage = latest.coverage
                expected_status = (
                    GraphCompletenessStatus.COMPLETE
                    if review["decision"] == GraphReviewStatus.ACCEPTED
                    else GraphCompletenessStatus.REJECTED
                )
                state_matches = (
                    coverage.review_status == review["decision"]
                    and coverage.completeness_status == expected_status
                    and (
                        review["decision"] != GraphReviewStatus.ACCEPTED
                        or coverage.expected_cardinality == coverage.extracted_cardinality
                    )
                )
            if not state_matches:
                raise CommandError(
                    f"latest {review['gate']} review artifact no longer matches current target state: "
                    f"{review['target_id']}"
                )
            return True

        historical_match = decisions.filter(
            decision=review["decision"],
            artifact_sha256=artifact_sha256,
        ).exists()
        if historical_match:
            raise CommandError(
                f"stale {review['gate']} review artifact was superseded by a later decision: "
                f"{review['target_id']}"
            )
        return False

    @staticmethod
    def _apply_one(*, review: dict, artifact_path: Path) -> None:
        common = {
            "reviewer": review["reviewer_id"],
            "reason_code": review["reason_code"],
            "reason": review["reason"],
            "artifact": artifact_path,
            "stdout": StringIO(),
        }
        gate = review["gate"]
        if gate == "identity":
            call_command(
                "review_graph_entity",
                review["target_id"],
                review["decision"],
                **common,
            )
        elif gate in {"temporal", "rights"}:
            call_command(
                "review_graph_source_gate",
                review["target_id"],
                gate,
                review["decision"],
                **common,
            )
        elif gate == "relation":
            call_command(
                "review_graph_candidate",
                review["target_id"],
                review["decision"],
                **common,
            )
        else:
            call_command(
                "review_graph_coverage",
                review["target_id"],
                review["decision"],
                **common,
            )
