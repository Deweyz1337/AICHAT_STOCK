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

from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import (
    KnowledgeChunk,
    KnowledgeDocumentVersion,
    KnowledgeEntityReviewDecision,
    KnowledgeGraphSourceGateDecision,
    KnowledgeRelationCandidate,
    KnowledgeRelationReviewDecision,
    KnowledgeRelationSetCoverage,
    KnowledgeRelationSetReviewDecision,
)


REVIEW_SCHEMA = "ai-knowledge-graph-gate-review/v1"


def relation_set_chunk_ids(relation_set: dict) -> list[str]:
    """Return the explicitly selected chunks, enforcing the v1 compatibility rule."""

    has_singular = "chunk_id" in relation_set
    has_plural = "chunk_ids" in relation_set
    if has_singular == has_plural:
        raise CommandError("relation set must contain exactly one of chunk_id or chunk_ids")
    if has_singular:
        chunk_ids = [relation_set["chunk_id"]]
    else:
        chunk_ids = relation_set["chunk_ids"]
        if not isinstance(chunk_ids, list) or not chunk_ids:
            raise CommandError("relation set chunk_ids must be a non-empty list")
        if len(chunk_ids) != len(set(chunk_ids)):
            raise CommandError("relation set chunk_ids must be unique")
    return [str(chunk_id) for chunk_id in chunk_ids]


def validate_relation_set_chunks(
    relation_set: dict,
    chunks: list[object],
    *,
    version_id: str,
) -> tuple[list[str], list[object]]:
    """Validate chunk existence/version before resolving any candidate rows."""

    selected_chunk_ids = relation_set_chunk_ids(relation_set)
    by_id = {str(getattr(chunk, "chunk_id")): chunk for chunk in chunks}
    missing_chunk_ids = [chunk_id for chunk_id in selected_chunk_ids if chunk_id not in by_id]
    if missing_chunk_ids:
        raise CommandError(
            "relation set references nonexistent source chunk(s): "
            + ",".join(missing_chunk_ids)
        )
    selected_chunks = [by_id[chunk_id] for chunk_id in selected_chunk_ids]
    mixed_version_chunk_ids = [
        str(getattr(chunk, "chunk_id"))
        for chunk in selected_chunks
        if str(getattr(chunk, "version_id")) != str(version_id)
    ]
    if mixed_version_chunk_ids:
        raise CommandError(
            "relation set references source chunk(s) from another version: "
            + ",".join(mixed_version_chunk_ids)
        )
    return selected_chunk_ids, selected_chunks


def validate_multichunk_candidate_completeness(
    selected_candidates: list[object],
    all_period_candidates: list[object],
    *,
    selected_chunk_ids: list[str],
    expected_cardinality: int,
) -> None:
    """Reject a plural-chunk plan if any same-period candidate was omitted.

    Legacy singular ``chunk_id`` plans intentionally keep their prior exact-
    chunk resolution behavior; this stronger all-period guard is for the new
    ``chunk_ids`` mode only.
    """

    selected_ids = {str(getattr(candidate, "id")) for candidate in selected_candidates}
    all_ids = {str(getattr(candidate, "id")) for candidate in all_period_candidates}
    if selected_ids != all_ids:
        omitted = sorted(all_ids - selected_ids)
        raise CommandError(
            "multi-chunk relation set omits candidate(s) from the same "
            "version/predicate/period: " + ",".join(omitted)
        )
    if len(selected_candidates) != expected_cardinality:
        raise CommandError(
            "multi-chunk candidate cardinality mismatch: "
            f"expected={expected_cardinality} resolved={len(selected_candidates)}"
        )
    selected_sources = {
        str(getattr(candidate, "source_chunk_id")) for candidate in selected_candidates
    }
    if not selected_sources.issubset(set(selected_chunk_ids)):
        raise CommandError("multi-chunk relation set resolved a candidate outside selected chunks")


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
        reviews, summary = self._resolve(plan=plan, database_alias=alias)
        artifact_dir = (
            options["artifact_dir"].resolve()
            if options["artifact_dir"]
            else plan_path.parent / f"{plan_path.stem}.artifacts"
        )
        materialized = self._materialize(reviews=reviews, artifact_dir=artifact_dir)

        applied = 0
        skipped = 0
        if options["apply"]:
            with transaction.atomic(using=alias):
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
                selected_chunk_ids = relation_set_chunk_ids(relation_set)
                all_selected_chunks = list(
                    KnowledgeChunk.objects.using(database_alias)
                    .filter(chunk_id__in=selected_chunk_ids)
                    .only("chunk_id", "version_id", "page_start", "page_end")
                )
                selected_chunk_ids, selected_chunks = validate_relation_set_chunks(
                    relation_set,
                    all_selected_chunks,
                    version_id=str(version.id),
                )
                period = date.fromisoformat(relation_set["reporting_period_end"])
                candidates = list(
                    KnowledgeRelationCandidate.objects.using(database_alias)
                    .filter(
                        tenant_key=tenant_key,
                        corpus_id=corpus_id,
                        source_version=version,
                        source_chunk_id__in=selected_chunk_ids,
                        predicate=relation_set["predicate"],
                        reporting_period_end=period,
                    )
                    .select_related("subject", "object", "source_chunk")
                    .order_by("object__canonical_name", "id")
                )
                expected = relation_set["expected_cardinality"]
                if "chunk_ids" in relation_set:
                    all_period_candidates = list(
                        KnowledgeRelationCandidate.objects.using(database_alias)
                        .filter(
                            tenant_key=tenant_key,
                            corpus_id=corpus_id,
                            source_version=version,
                            predicate=relation_set["predicate"],
                            reporting_period_end=period,
                        )
                        .only("id", "source_chunk_id")
                    )
                    validate_multichunk_candidate_completeness(
                        candidates,
                        all_period_candidates,
                        selected_chunk_ids=selected_chunk_ids,
                        expected_cardinality=expected,
                    )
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
                if (
                    coverage.expected_cardinality is not None
                    and coverage.expected_cardinality != expected
                ):
                    raise CommandError(
                        f"coverage expected cardinality differs from plan: {coverage.id}"
                    )
                coverage_ids.add(str(coverage.id))
                chunk_evidence = []
                for chunk in selected_chunks:
                    chunk_evidence.append(f"chunk:{chunk.chunk_id}")
                    chunk_evidence.append(f"page:{chunk.page_start}-{chunk.page_end}")
                set_evidence = source_evidence + chunk_evidence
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
        artifact_dir.mkdir(parents=True, exist_ok=True)
        materialized = []
        for index, review in enumerate(reviews, start=1):
            artifact_payload = {
                key: value
                for key, value in review.items()
                if key != "reason_code"
            }
            raw = _canonical_json(artifact_payload)
            name = f"{index:03d}-{review['gate']}-{_safe_name(review['target_id'])}.json"
            path = artifact_dir / name
            path.write_bytes(raw)
            materialized.append((review, path.resolve(), hashlib.sha256(raw).hexdigest()))
        return materialized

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
        return model.objects.using(database_alias).filter(
            **filters,
            decision=review["decision"],
            artifact_sha256=artifact_sha256,
        ).exists()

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
