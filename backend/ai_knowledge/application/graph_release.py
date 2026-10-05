from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from typing import Iterable

from django.db import transaction
from django.utils import timezone

from ai_knowledge.application.graph_staging import (
    GraphIdentityResolutionError,
    coverage_evidence_matches,
    lock_graph_scope,
    resolve_candidate_identity_mapping,
)
from ai_knowledge.models import (
    AcceptanceStatus,
    GraphCompletenessStatus,
    GraphReleaseStatus,
    GraphReviewStatus,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeEmbeddingIndex,
    KnowledgeGraphRelease,
    KnowledgeRelation,
    KnowledgeRelationCandidate,
    KnowledgeRelationEvidence,
    KnowledgeRelationReviewDecision,
    KnowledgeRelationSetCoverage,
)


class GraphReleaseError(ValueError):
    pass


@dataclass(frozen=True)
class GraphReleaseBuild:
    manifest: dict
    manifest_sha256: str
    candidate_ids: tuple[str, ...]
    coverage_ids: tuple[str, ...]


def _canonical_json(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _corpus_fingerprint(*, database_alias: str, tenant_key: str, corpus_id: str) -> tuple[str, int]:
    versions = list(
        KnowledgeDocumentVersion.objects.using(database_alias)
        .filter(
            document__tenant_key=tenant_key,
            document__corpus_id=corpus_id,
            lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
            answer_acceptance=AcceptanceStatus.ACCEPTED,
            is_active=True,
        )
        .order_by("version_id")
        .values_list("version_id", "source_sha256", "content_sha256")
    )
    if not versions:
        raise GraphReleaseError("active accepted R2 source snapshot is empty")
    digest = hashlib.sha256(_canonical_json(versions)).hexdigest()
    document_count = (
        KnowledgeDocument.objects.using(database_alias)
        .filter(
            tenant_key=tenant_key,
            corpus_id=corpus_id,
            versions__lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
            versions__answer_acceptance=AcceptanceStatus.ACCEPTED,
            versions__is_active=True,
        )
        .distinct()
        .count()
    )
    return f"sha256:{digest}", document_count


def _active_embedding_index_id(*, database_alias: str, corpus_id: str) -> str | None:
    index = (
        KnowledgeEmbeddingIndex.objects.using(database_alias)
        .filter(corpus_id=corpus_id, status=KnowledgeEmbeddingIndex.Status.ACTIVE)
        .order_by("-activated_at", "-created_at")
        .first()
    )
    return index.index_id if index else None


def build_graph_release(
    *,
    database_alias: str,
    release_id: str,
    tenant_key: str,
    corpus_id: str,
    tickers: Iterable[str],
    periods: Iterable[date] = (),
    graph_schema_version: str = "v1",
    extractor_version: str = "graph-candidate-extractor/v1",
    activate: bool = False,
    replace_active: bool = False,
) -> GraphReleaseBuild:
    with transaction.atomic(using=database_alias):
        lock_graph_scope(
            tenant_key=tenant_key,
            corpus_id=corpus_id,
            database_alias=database_alias,
        )
        return _build_graph_release_locked(
            database_alias=database_alias,
            release_id=release_id,
            tenant_key=tenant_key,
            corpus_id=corpus_id,
            tickers=tickers,
            periods=periods,
            graph_schema_version=graph_schema_version,
            extractor_version=extractor_version,
            activate=activate,
            replace_active=replace_active,
        )


def _build_graph_release_locked(
    *,
    database_alias: str,
    release_id: str,
    tenant_key: str,
    corpus_id: str,
    tickers: Iterable[str],
    periods: Iterable[date] = (),
    graph_schema_version: str = "v1",
    extractor_version: str = "graph-candidate-extractor/v1",
    activate: bool = False,
    replace_active: bool = False,
) -> GraphReleaseBuild:
    normalized_tickers = tuple(sorted({str(value).upper().strip() for value in tickers if str(value).strip()}))
    normalized_periods = tuple(sorted(set(periods)))
    if not release_id or len(release_id) > 96:
        raise GraphReleaseError("release_id is required and must be at most 96 characters")
    if not normalized_tickers:
        raise GraphReleaseError("at least one ticker is required")
    if replace_active and not activate:
        raise GraphReleaseError("replace_active requires activate=True")

    candidates = KnowledgeRelationCandidate.objects.using(database_alias).filter(
        tenant_key=tenant_key,
        corpus_id=corpus_id,
        source_version__document__ticker__in=normalized_tickers,
        review_status=GraphReviewStatus.ACCEPTED,
        graph_eligible=True,
        subject__review_status=GraphReviewStatus.ACCEPTED,
        subject__graph_eligible=True,
        object__review_status=GraphReviewStatus.ACCEPTED,
        object__graph_eligible=True,
        source_version__lifecycle=KnowledgeDocumentVersion.Lifecycle.PUBLISHED,
        source_version__answer_acceptance=AcceptanceStatus.ACCEPTED,
        source_version__is_active=True,
    )
    if normalized_periods:
        candidates = candidates.filter(reporting_period_end__in=normalized_periods)
    selected = list(
        candidates.select_related(
            "subject",
            "object",
            "source_version",
            "source_version__document",
            "source_chunk",
        ).order_by("reporting_period_end", "predicate", "object__canonical_name", "id")
    )
    if not selected:
        raise GraphReleaseError("no eligible reviewed graph candidates match the release selection")
    if any(candidate.known_as_of is None for candidate in selected):
        raise GraphReleaseError("eligible selection contains a candidate without known_as_of")
    if any(candidate.access_policy_key in {"", "rights-pending", "rights-rejected"} for candidate in selected):
        raise GraphReleaseError("eligible selection contains an unapproved access policy")
    for candidate in selected:
        try:
            identity_mapping = resolve_candidate_identity_mapping(candidate, database_alias=database_alias)
        except GraphIdentityResolutionError as exc:
            raise GraphReleaseError(
                f"candidate {candidate.id} identity mapping is invalid: {exc.code}"
            ) from exc
        latest_relation_review = (
            KnowledgeRelationReviewDecision.objects.using(database_alias)
            .filter(candidate=candidate)
            .order_by("-created_at", "-id")
            .first()
        )
        reviewed_mapping = (latest_relation_review.metadata or {}).get("identity_mapping_review") if latest_relation_review else None
        if identity_mapping is not None:
            if (
                latest_relation_review is None
                or latest_relation_review.decision != GraphReviewStatus.ACCEPTED
                or reviewed_mapping != identity_mapping
            ):
                raise GraphReleaseError(
                    f"candidate {candidate.id} relation review does not bind its current identity mapping"
                )
        elif reviewed_mapping is not None:
            raise GraphReleaseError(
                f"candidate {candidate.id} has stale identity-mapping review metadata"
            )
    included_tickers = tuple(sorted({candidate.source_version.document.ticker for candidate in selected}))
    excluded_tickers = tuple(sorted(set(normalized_tickers) - set(included_tickers)))

    groups: dict[tuple[str, str, date | None], list[KnowledgeRelationCandidate]] = {}
    relation_keys: set[tuple[str, str, str, date | None]] = set()
    for candidate in selected:
        relation_key = (
            str(candidate.subject_id),
            candidate.predicate,
            str(candidate.object_id),
            candidate.reporting_period_end,
        )
        if relation_key in relation_keys:
            raise GraphReleaseError("selection contains duplicate relation identity across source versions")
        relation_keys.add(relation_key)
        groups.setdefault(
            (str(candidate.subject_id), candidate.predicate, candidate.reporting_period_end),
            [],
        ).append(candidate)

    coverage_rows = list(
        KnowledgeRelationSetCoverage.objects.using(database_alias)
        .filter(
            tenant_key=tenant_key,
            corpus_id=corpus_id,
            subject_id__in={candidate.subject_id for candidate in selected},
            predicate__in={candidate.predicate for candidate in selected},
            reporting_period_end__in={candidate.reporting_period_end for candidate in selected},
            review_status=GraphReviewStatus.ACCEPTED,
            completeness_status=GraphCompletenessStatus.COMPLETE,
        )
        .order_by("reporting_period_end", "predicate", "id")
    )
    coverage_by_group = {
        (str(row.subject_id), row.predicate, row.reporting_period_end): row
        for row in coverage_rows
    }
    selected_coverage: list[KnowledgeRelationSetCoverage] = []
    for key, group in groups.items():
        coverage = coverage_by_group.get(key)
        if coverage is None:
            raise GraphReleaseError(f"complete reviewed coverage is missing for relation set {key}")
        if coverage.expected_cardinality != coverage.extracted_cardinality:
            raise GraphReleaseError(f"coverage cardinality mismatch for relation set {key}")
        if coverage.extracted_cardinality != len(group):
            raise GraphReleaseError(
                f"selected candidate count does not match complete coverage for relation set {key}"
            )
        expected_evidence = [
            {
                "candidate_id": str(candidate.id),
                "document_version_id": candidate.source_version.version_id,
                "chunk_id": candidate.source_chunk.chunk_id,
            }
            for candidate in group
        ]
        if not coverage_evidence_matches(coverage.evidence, expected_evidence):
            raise GraphReleaseError(
                f"coverage source evidence does not match selected candidates for relation set {key}"
            )
        selected_coverage.append(coverage)

    fingerprint, document_count = _corpus_fingerprint(
        database_alias=database_alias,
        tenant_key=tenant_key,
        corpus_id=corpus_id,
    )
    candidate_ids = tuple(str(candidate.id) for candidate in selected)
    coverage_ids = tuple(str(row.id) for row in selected_coverage)
    entity_ids = {
        str(entity_id)
        for candidate in selected
        for entity_id in (candidate.subject_id, candidate.object_id)
    }
    manifest = {
        "schema": "ai-knowledge-graph-release-manifest/v1",
        "release_id": release_id,
        "tenant_key": tenant_key,
        "corpus_id": corpus_id,
        "graph_schema_version": graph_schema_version,
        "extractor_version": extractor_version,
        "status": "active" if activate else "staged",
        "counts": {
            "entities": len(entity_ids),
            "relations": len(selected),
            "evidence": len(selected),
        },
        "source_snapshot": {
            "r2_snapshot_fingerprint": fingerprint,
            "document_count": document_count,
            "active_embedding_index_id": _active_embedding_index_id(
                database_alias=database_alias,
                corpus_id=corpus_id,
            ),
        },
        "selection": {
            # A release manifest describes data that is actually present, not
            # merely the requested batch. This prevents a partially reviewed
            # wave from appearing to cover issuers that contributed no edge.
            "tickers": list(included_tickers),
            "periods": [value.isoformat() for value in normalized_periods],
            "candidate_ids": list(candidate_ids),
            "coverage_ids": list(coverage_ids),
        },
        "evaluation": {
            "all_candidates_reviewed_and_eligible": True,
            "all_relation_sets_reviewed_and_complete": True,
            "relation_set_count": len(selected_coverage),
            "requested_tickers": list(normalized_tickers),
            "excluded_tickers_without_eligible_relations": list(excluded_tickers),
        },
        "chat_serving_enabled": activate,
    }
    manifest_sha256 = hashlib.sha256(_canonical_json(manifest)).hexdigest()
    build = GraphReleaseBuild(manifest, manifest_sha256, candidate_ids, coverage_ids)
    if not activate:
        return build

    with transaction.atomic(using=database_alias):
        existing = (
            KnowledgeGraphRelease.objects.using(database_alias)
            .select_for_update()
            .filter(release_id=release_id)
            .first()
        )
        if existing is not None:
            if existing.manifest_sha256 == manifest_sha256 and existing.status == GraphReleaseStatus.ACTIVE:
                return build
            raise GraphReleaseError("release_id already exists with different state or manifest")
        active = (
            KnowledgeGraphRelease.objects.using(database_alias)
            .select_for_update()
            .filter(tenant_key=tenant_key, corpus_id=corpus_id, status=GraphReleaseStatus.ACTIVE)
            .first()
        )
        if active is not None:
            if not replace_active:
                raise GraphReleaseError(f"active graph release already exists: {active.release_id}")
            active.status = GraphReleaseStatus.RETIRED
            active.save(using=database_alias, update_fields=["status"])

        now = timezone.now()
        release = KnowledgeGraphRelease.objects.using(database_alias).create(
            release_id=release_id,
            tenant_key=tenant_key,
            corpus_id=corpus_id,
            schema_version=graph_schema_version,
            extractor_version=extractor_version,
            manifest_sha256=manifest_sha256,
            manifest=manifest,
            status=GraphReleaseStatus.BUILDING,
        )
        for candidate in selected:
            relation = KnowledgeRelation.objects.using(database_alias).create(
                release=release,
                source_candidate=candidate,
                subject=candidate.subject,
                predicate=candidate.predicate,
                object=candidate.object,
                valid_from=candidate.valid_from,
                valid_to=candidate.valid_to,
                known_as_of=candidate.known_as_of,
                reporting_period_end=candidate.reporting_period_end,
                attributes=candidate.attributes,
                access_policy_key=candidate.access_policy_key,
            )
            evidence_payload = {
                "candidate_id": str(candidate.id),
                "version_id": candidate.source_version.version_id,
                "chunk_id": candidate.source_chunk_id,
                "page_start": candidate.source_chunk.page_start,
                "page_end": candidate.source_chunk.page_end,
            }
            KnowledgeRelationEvidence.objects.using(database_alias).create(
                relation=relation,
                document_version=candidate.source_version,
                chunk=candidate.source_chunk,
                page_start=candidate.source_chunk.page_start,
                page_end=candidate.source_chunk.page_end,
                source_locator=(
                    f"chunk:{candidate.source_chunk_id};"
                    f"page:{candidate.source_chunk.page_start or ''}-{candidate.source_chunk.page_end or ''}"
                ),
                evidence_sha256=hashlib.sha256(_canonical_json(evidence_payload)).hexdigest(),
                access_policy_snapshot={
                    "access_policy_key": candidate.access_policy_key,
                    "source_version_id": candidate.source_version.version_id,
                    "review_status": candidate.review_status,
                },
            )
        release.status = GraphReleaseStatus.ACTIVE
        release.entity_count = len(entity_ids)
        release.relation_count = len(selected)
        release.evidence_count = len(selected)
        release.staged_at = now
        release.activated_at = now
        release.save(
            using=database_alias,
            update_fields=[
                "status",
                "entity_count",
                "relation_count",
                "evidence_count",
                "staged_at",
                "activated_at",
            ],
        )
    return build
