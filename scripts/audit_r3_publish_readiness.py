"""Produce a read-only R3 publish readiness audit for the local R2 eval corpus."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

EXPECTED_DB_HOST = "127.0.0.1"
EXPECTED_DB_PORT = "15434"
EXPECTED_DB_NAME = "tradingweb_knowledge_r2_evaluation_1103_20260829"
EXPECTED_TICKER_COUNT = 401
EXPECTED_ACTIVE_SOURCE_VERSION_COUNT = 1103
SCHEMA = "ai-knowledge-r3-publish-readiness/v1"
DEFAULT_OUTPUT_DIR = Path("output/ai_chat_eval")
AUDIT_NOTES = [
    "source_metadata.known_as_of=2026-07-22 and rights_status=internal-restricted are not verified official publication dates or R3 rights approval",
    "disclosure keyword signals are evidence only; absence is not proof that no official publication date exists",
    "ABS annual2025 has a first-page Semi-Annual2026 claim despite a 2026-03-31 date; keyword presence cannot approve it",
    "old source metrics remain subject to mixed-body and date-association errors; this audit does not infer semantic fixes",
    "no automatic approvals are performed; active-release readiness is distinct from some eligible relations",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--corpus-id",
        default=os.getenv("AI_KNOWLEDGE_CORPUS_ID", "vn-financial-reports-r2-combined-wave2-20260813-v3"),
        help="R2 knowledge corpus id.",
    )
    parser.add_argument("--tenant-key", default="public", help="Tenant key to audit.")
    parser.add_argument(
        "--settings-module",
        default="config.settings_chat_r2_e2e",
        help="Django settings module for DB access.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Output directory for JSON+Markdown artifacts.",
    )
    parser.add_argument(
        "--output-stamp",
        help="Optional timestamp override for output filename.",
    )
    parser.add_argument(
        "--expected-release-id",
        help="Optional assertion for the observed active release id; defaults to observing the current release.",
    )
    parser.add_argument(
        "--expected-release-relation-count",
        type=int,
        help="Optional assertion for the observed active release relation count.",
    )
    parser.add_argument(
        "--latest-extraction-zero-count",
        type=int,
        help="Optional zero-candidate ticker count from a separate latest-parser dry run; never inferred from stored DB rows.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Non-zero exit when any active ticker is not all-company ready.",
    )
    return parser.parse_args()


def _as_datetime_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (datetime,)):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc).isoformat()
        return value.isoformat()
    return None


def _safe_iso(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _metadata_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _metadata_keys_only(value: dict[str, Any]) -> list[str]:
    return sorted(key for key in value.keys())


def _find_fields(keys: list[str], *needles: str) -> list[str]:
    lowered = [key.lower() for key in keys]
    matches: list[str] = []
    for key in keys:
        candidate = key.lower()
        if any(needle in candidate for needle in needles):
            matches.append(key)
    return sorted(matches)


def _latest_gate_maps(gate_rows: list[dict[str, Any]], *, gate_name: str) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for row in gate_rows:
        version_id = str(row["version_id"])
        gate = str(row["gate"])
        if gate != gate_name:
            continue
        if version_id not in latest:
            latest[version_id] = {
                "decision": row["decision"],
                "reason_code": str(row["reason_code"] or ""),
                "reviewer_id": str(row["reviewer_id"] or ""),
                "created_at": _as_datetime_text(row["created_at"]),
                "official_known_as_of": _as_datetime_text(row["official_known_as_of"]),
                "access_policy_key": str(row["access_policy_key"] or ""),
            }
    return latest


def _latest_review_map(rows: list[dict[str, Any]], *, key_name: str) -> dict[str, dict[str, Any]]:
    """Return the newest append-only review row for each entity/candidate/coverage."""

    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = str(row[key_name])
        if key not in latest:
            latest[key] = {
                "decision": str(row["decision"]),
                "reason_code": str(row.get("reason_code") or ""),
                "reviewer_id": str(row.get("reviewer_id") or ""),
                "created_at": _as_datetime_text(row.get("created_at")),
                "expected_cardinality": row.get("expected_cardinality"),
            }
    return latest


def _status_counts(values: list[Any]) -> dict[str, int]:
    return dict(sorted(Counter(str(value) for value in values).items()))


def _company_blocker_codes(*blocker_groups: list[str]) -> list[str]:
    return sorted({str(code) for group in blocker_groups for code in group if code})


def _identity_gate(
    candidates: list[Any],
    identity_reviews: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    entities: dict[str, Any] = {}
    roles: defaultdict[str, set[str]] = defaultdict(set)
    for candidate in candidates:
        for role in ("subject", "object"):
            entity = getattr(candidate, role)
            entity_id = str(entity.id)
            entities[entity_id] = entity
            roles[role].add(entity_id)
    if not entities:
        return {
            "status": "not_applicable",
            "entity_count": 0,
            "current_review_status_counts": {},
            "latest_decision_status_counts": {},
            "ready": None,
            "blockers": [],
        }

    blockers: set[str] = set()
    current_statuses = [entity.review_status for entity in entities.values()]
    latest_statuses: list[str] = []
    for entity_id, entity in entities.items():
        if entity.review_status != "accepted":
            blockers.add("identity_current_review_not_accepted")
        if not entity.graph_eligible:
            blockers.add("identity_graph_ineligible")
        review = identity_reviews.get(entity_id)
        if review is None:
            latest_statuses.append("not_reviewed")
            blockers.add("identity_review_not_recorded")
        else:
            latest_statuses.append(review["decision"])
            if review["decision"] != entity.review_status:
                blockers.add("identity_review_state_mismatch")
            if review["decision"] != "accepted":
                blockers.add("identity_latest_decision_not_accepted")
    return {
        "status": "reviewed",
        "entity_count": len(entities),
        "roles": {
            role: {
                "entity_count": len(entity_ids),
                "current_review_status_counts": _status_counts(
                    [entities[entity_id].review_status for entity_id in entity_ids]
                ),
            }
            for role, entity_ids in sorted(roles.items())
        },
        "current_review_status_counts": _status_counts(current_statuses),
        "latest_decision_status_counts": _status_counts(latest_statuses),
        "ready": not blockers,
        "blockers": sorted(blockers),
    }


def _relation_gate(
    candidates: list[Any],
    relation_reviews: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    if not candidates:
        return {
            "status": "not_applicable",
            "candidate_count": 0,
            "current_review_status_counts": {},
            "latest_decision_status_counts": {},
            "graph_eligible_count": 0,
            "ready_candidate_count": 0,
            "ready": None,
            "blockers": [],
        }
    blockers: set[str] = set()
    latest_statuses: list[str] = []
    ready_count = 0
    for candidate in candidates:
        candidate_id = str(candidate.id)
        review = relation_reviews.get(candidate_id)
        if review is None:
            latest_statuses.append("not_reviewed")
            blockers.add("relation_review_not_recorded")
        else:
            latest_statuses.append(review["decision"])
            if review["decision"] != candidate.review_status:
                blockers.add("relation_review_state_mismatch")
            if review["decision"] != "accepted":
                blockers.add("relation_latest_decision_not_accepted")
        if not candidate.graph_eligible:
            blockers.add(candidate.ineligibility_code.strip() or "candidate_not_eligible")
        if candidate.review_status != "accepted":
            blockers.add("relation_review_not_accepted")
        if candidate.graph_eligible and candidate.review_status == "accepted" and review and review["decision"] == "accepted":
            ready_count += 1
    return {
        "status": "reviewed",
        "candidate_count": len(candidates),
        "current_review_status_counts": _status_counts([candidate.review_status for candidate in candidates]),
        "latest_decision_status_counts": _status_counts(latest_statuses),
        "graph_eligible_count": sum(candidate.graph_eligible for candidate in candidates),
        "ready_candidate_count": ready_count,
        "ready": not blockers,
        "blockers": sorted(blockers),
    }


def _format_gate(decision: dict[str, Any] | None, *, is_temporal: bool) -> dict[str, Any]:
    if decision is None:
        return {
            "decision": "not_reviewed",
            "decision_ready": False,
            "blockers": [f"{'temporal' if is_temporal else 'rights'}_not_reviewed"],
            "latest": None,
        }
    payload = {
        "decision": decision["decision"],
        "reason_code": decision["reason_code"],
        "reviewer_id": decision["reviewer_id"],
        "created_at": decision["created_at"],
        "official_known_as_of": decision["official_known_as_of"] if is_temporal else None,
        "access_policy_key": decision["access_policy_key"] if not is_temporal else None,
        "blockers": [],
        "decision_ready": False,
    }
    blockers: list[str] = []
    if decision["decision"] != "accepted":
        blockers.append(f"{'temporal' if is_temporal else 'rights'}_decision_not_accepted")
    if is_temporal:
        if decision["official_known_as_of"] is None:
            blockers.append("temporal_missing_official_known_as_of")
    else:
        if not decision["access_policy_key"] or decision["access_policy_key"] in {"rights-pending", "rights-rejected"}:
            blockers.append("rights_policy_not_approved")
    payload["blockers"] = blockers
    payload["decision_ready"] = not blockers
    payload["latest"] = True
    return payload


def _identity_warning_codes(document_metadata: dict[str, Any], tax_codes: list[str]) -> list[str]:
    from ai_knowledge.application.graph_staging import identity_warning_codes

    return list(identity_warning_codes(document_metadata, tax_codes))


def _select_payload(
    *,
    alias: str,
    corpus_id: str,
    tenant_key: str,
    expected_release_id: str | None = None,
    expected_release_relation_count: int | None = None,
    latest_extraction_zero_count: int | None = None,
) -> dict[str, Any]:
    from django.db.models import Q
    from ai_knowledge.models import (
        AcceptanceStatus,
        GraphCompletenessStatus,
        GraphReviewStatus,
        GraphSourceGate,
        GraphReleaseStatus,
        KnowledgeChunk,
        KnowledgeDocumentVersion,
        KnowledgeEntityReviewDecision,
        KnowledgeGraphSourceGateDecision,
        KnowledgeGraphRelease,
        KnowledgeRelationCandidate,
        KnowledgeRelation,
        KnowledgeRelationReviewDecision,
        KnowledgeRelationSetCoverage,
        KnowledgeRelationSetReviewDecision,
    )

    versions = list(
        KnowledgeDocumentVersion.objects.using(alias)
        .filter(
            document__tenant_key=tenant_key,
            document__corpus_id=corpus_id,
            is_active=True,
        )
        .select_related("document")
        .order_by("document__ticker", "document__period_end", "version_id")
    )
    version_by_ticker: dict[str, list] = defaultdict(list)
    for version in versions:
        version_by_ticker[str(version.document.ticker)].append(version)
    tickers = sorted(version_by_ticker)
    version_pk_list = [str(version.id) for version in versions]

    candidates = list(
        KnowledgeRelationCandidate.objects.using(alias)
        .filter(source_version_id__in=version_pk_list)
        .select_related("source_version__document", "subject", "object")
        .order_by("source_version__document__ticker", "reporting_period_end", "predicate", "id")
    )
    candidate_by_version: dict[str, list] = defaultdict(list)
    candidate_entity_ids: set[str] = set()
    candidate_ids: list[str] = []
    for candidate in candidates:
        version_pk = str(candidate.source_version_id)
        candidate_by_version[version_pk].append(candidate)
        candidate_ids.append(str(candidate.id))
        candidate_entity_ids.update((str(candidate.subject_id), str(candidate.object_id)))

    coverage_rows = list(
        KnowledgeRelationSetCoverage.objects.using(alias).filter(
            tenant_key=tenant_key,
            corpus_id=corpus_id,
            subject_id__in=tuple(candidate_entity_ids),
        )
    )
    coverage_by_key: dict[tuple[str, str, str | None], KnowledgeRelationSetCoverage] = {}
    for row in coverage_rows:
        key = (
            str(row.subject_id),
            str(row.predicate),
            row.reporting_period_end.isoformat() if row.reporting_period_end else None,
        )
        coverage_by_key[key] = row

    entity_review_rows = list(
        KnowledgeEntityReviewDecision.objects.using(alias)
        .filter(entity_id__in=tuple(candidate_entity_ids))
        .order_by("entity_id", "-created_at", "-id")
        .values("entity_id", "decision", "reason_code", "reviewer_id", "created_at")
    )
    entity_reviews = _latest_review_map(entity_review_rows, key_name="entity_id")

    relation_review_rows = list(
        KnowledgeRelationReviewDecision.objects.using(alias)
        .filter(candidate_id__in=tuple(candidate_ids))
        .order_by("candidate_id", "-created_at", "-id")
        .values("candidate_id", "decision", "reason_code", "reviewer_id", "created_at")
    )
    relation_reviews = _latest_review_map(relation_review_rows, key_name="candidate_id")

    coverage_ids = [str(row.id) for row in coverage_rows]
    coverage_review_rows = list(
        KnowledgeRelationSetReviewDecision.objects.using(alias)
        .filter(coverage_id__in=tuple(coverage_ids))
        .order_by("coverage_id", "-created_at", "-id")
        .values(
            "coverage_id",
            "decision",
            "expected_cardinality",
            "reason_code",
            "reviewer_id",
            "created_at",
        )
    )
    coverage_reviews = _latest_review_map(coverage_review_rows, key_name="coverage_id")

    active_release = (
        KnowledgeGraphRelease.objects.using(alias)
        .filter(tenant_key=tenant_key, corpus_id=corpus_id, status=GraphReleaseStatus.ACTIVE)
        .first()
    )
    active_relation_by_version: defaultdict[str, int] = defaultdict(int)
    if active_release is not None:
        active_relation_rows = KnowledgeRelation.objects.using(alias).filter(
            release_id=active_release.id,
            source_candidate__source_version_id__in=tuple(version_pk_list),
        ).values_list("source_candidate__source_version_id", flat=True)
        for source_version_id in active_relation_rows:
            active_relation_by_version[str(source_version_id)] += 1

    disclosure_any_filter = (
        KnowledgeChunk.objects.using(alias)
        .filter(version_id__in=tuple(version_pk_list))
        .filter(
            Q(content__icontains="công bố thông tin")
            | Q(content__icontains="ngày công bố")
        )
        .values_list("version_id", flat=True)
        .distinct()
    )
    full_disclosure_version_ids = {str(value) for value in disclosure_any_filter}
    first6_chunks_by_version: defaultdict[str, list[str]] = defaultdict(list)
    for row in (
        KnowledgeChunk.objects.using(alias)
        .filter(version_id__in=tuple(version_pk_list), ordinal__lt=6)
        .order_by("version_id", "ordinal")
        .values("version_id", "content")
    ):
        first6_chunks_by_version[str(row["version_id"])].append(str(row["content"] or ""))

    gate_rows = list(
        KnowledgeGraphSourceGateDecision.objects.using(alias)
        .filter(
            version_id__in=version_pk_list,
            gate__in=(GraphSourceGate.TEMPORAL, GraphSourceGate.RIGHTS),
        )
        .order_by("version_id", "gate", "-created_at", "-id")
        .values(
            "version_id",
            "gate",
            "decision",
            "official_known_as_of",
            "access_policy_key",
            "reason_code",
            "reviewer_id",
            "created_at",
        )
    )
    temporal_decisions = _latest_gate_maps(gate_rows, gate_name=GraphSourceGate.TEMPORAL)
    rights_decisions = _latest_gate_maps(gate_rows, gate_name=GraphSourceGate.RIGHTS)

    tax_code_by_ticker: dict[str, set[str]] = defaultdict(set)
    for version in versions:
        metadata = _metadata_dict(version.source_metadata)
        tax_code = str(metadata.get("tax_code") or "").strip()
        if tax_code:
            tax_code_by_ticker[version.document.ticker].add(tax_code)

    company_rows: list[dict[str, Any]] = []

    all_summary_blockers: dict[str, int] = {}
    total_candidates = 0
    total_eligible = 0
    total_source_versions = 0
    has_some_eligible_tickers = 0
    all_source_ready_tickers = 0
    all_company_ready_tickers = 0
    zero_candidate_tickers = 0
    identity_warning_tickers = 0
    first6_signal_version_count = 0
    first6_signal_ticker_count = 0
    full_disclosure_absent_ticker_count = 0

    for ticker in tickers:
        ticker_versions = version_by_ticker[ticker]
        source_versions: list[dict[str, Any]] = []
        ticker_candidate_count = 0
        ticker_eligible_count = 0
        ticker_all_source_ready = True
        ticker_has_eligible = False
        ticker_cov_ready = True
        ticker_identity_ready = True
        ticker_relation_ready = True
        ticker_active_relation_count = 0
        ticker_source_blockers: list[str] = []
        ticker_candidate_blockers: list[str] = []
        ticker_coverage_blockers: list[str] = []
        ticker_identity_blockers: list[str] = []
        ticker_identity_warning_codes: set[str] = set()
        ticker_first6_signal_count = 0
        ticker_full_signal_version_count = 0
        total_version_ready_count = 0
        total_version_cov_ready_count = 0

        for version in ticker_versions:
            version_pk = str(version.id)
            version_key = str(version.version_id)
            version_candidates = candidate_by_version.get(version_pk, [])
            version_candidate_count = len(version_candidates)
            ticker_candidate_count += version_candidate_count
            total_candidates += version_candidate_count
            metadata = _metadata_dict(version.source_metadata)
            metadata_keys = _metadata_keys_only(metadata)

            first6_contents = first6_chunks_by_version.get(version_pk, [])
            first6_casefolded = [str(content or "").casefold() for content in first6_contents]
            first6_has_cong_bo = any("công bố thông tin" in content for content in first6_casefolded)
            first6_has_ngay = any("ngày công bố" in content for content in first6_casefolded)
            first6_signal = first6_has_cong_bo or first6_has_ngay
            ticker_first6_signal_count += int(first6_signal)
            ticker_full_signal_version_count += int(version_pk in full_disclosure_version_ids)
            first6_signal_version_count += int(first6_signal)

            version_identity_warning_codes = _identity_warning_codes(
                metadata,
                sorted(tax_code_by_ticker[ticker]),
            )
            if version_identity_warning_codes:
                ticker_identity_warning_codes.update(version_identity_warning_codes)

            temporal_gate = _format_gate(
                temporal_decisions.get(version_pk),
                is_temporal=True,
            )
            rights_gate = _format_gate(rights_decisions.get(version_pk), is_temporal=False)
            gate_blockers = [
                *[f"{value}" for value in temporal_gate["blockers"]],
                *[f"{value}" for value in rights_gate["blockers"]],
            ]
            if version.lifecycle != KnowledgeDocumentVersion.Lifecycle.PUBLISHED:
                gate_blockers.append("source_not_published")
            if version.answer_acceptance != AcceptanceStatus.ACCEPTED:
                gate_blockers.append("source_not_answer_accepted")
            if not version.is_active:
                gate_blockers.append("source_not_active")

            version_source_gate_ready = not gate_blockers
            ticker_all_source_ready = ticker_all_source_ready and version_source_gate_ready
            ticker_source_blockers.extend(gate_blockers)

            total_source_versions += 1

            review_counts: dict[str, int] = {}
            graph_eligible_count = 0
            for status in (
                GraphReviewStatus.PENDING,
                GraphReviewStatus.ACCEPTED,
                GraphReviewStatus.REJECTED,
            ):
                review_counts[status] = 0
            version_candidate_blockers = set[str]()
            for candidate in version_candidates:
                review_counts[candidate.review_status] += 1
                if not candidate.graph_eligible:
                    code = candidate.ineligibility_code.strip()
                    version_candidate_blockers.add(code or "candidate_not_eligible")
                if candidate.review_status != GraphReviewStatus.ACCEPTED:
                    version_candidate_blockers.add(
                        "relation_review_required"
                        if candidate.review_status == GraphReviewStatus.PENDING
                        else "relation_review_rejected"
                    )
                if candidate.subject.review_status != GraphReviewStatus.ACCEPTED:
                    version_candidate_blockers.add("subject_identity_not_accepted")
                if candidate.object.review_status != GraphReviewStatus.ACCEPTED:
                    version_candidate_blockers.add("object_identity_not_accepted")
            graph_eligible_count = sum(
                1 for candidate in version_candidates if candidate.graph_eligible
            )
            total_eligible += graph_eligible_count
            ticker_eligible_count += graph_eligible_count

            eligible_candidates = [
                candidate
                for candidate in version_candidates
                if (
                    candidate.review_status == GraphReviewStatus.ACCEPTED
                    and candidate.graph_eligible
                    and relation_reviews.get(str(candidate.id), {}).get("decision") == GraphReviewStatus.ACCEPTED
                )
            ]

            coverage_by_relation: dict[tuple[str, str, str | None], list] = defaultdict(list)
            for candidate in eligible_candidates:
                key = (
                    str(candidate.subject_id),
                    str(candidate.predicate),
                    candidate.reporting_period_end.isoformat() if candidate.reporting_period_end else None,
                )
                coverage_by_relation[key].append(candidate)

            relation_set_statuses: list[dict[str, Any]] = []
            relation_set_ready_count = 0
            relation_blockers = set[str]()
            for (subject_id, predicate, reporting_period_end), rows in sorted(
                coverage_by_relation.items(),
                key=lambda item: item[0],
            ):
                coverage = coverage_by_key.get((subject_id, predicate, reporting_period_end))
                expected_count = len(rows)
                if coverage is None:
                    relation_blockers.add("coverage_missing")
                    relation_set_statuses.append({
                        "subject_id": subject_id,
                        "predicate": predicate,
                        "reporting_period_end": reporting_period_end,
                        "status": "missing",
                        "expected_count": expected_count,
                        "blockers": ["coverage_missing"],
                    })
                    continue
                expected_cardinality = coverage.expected_cardinality
                blockers = []
                coverage_review = coverage_reviews.get(str(coverage.id))
                if coverage_review is None:
                    blockers.append("coverage_review_not_recorded")
                elif coverage_review["decision"] != GraphReviewStatus.ACCEPTED:
                    blockers.append("coverage_latest_decision_not_accepted")
                elif coverage_review["decision"] != coverage.review_status:
                    blockers.append("coverage_review_state_mismatch")
                if coverage.review_status != GraphReviewStatus.ACCEPTED:
                    blockers.append("coverage_review_not_accepted")
                    relation_blockers.add("coverage_review_not_accepted")
                if coverage.completeness_status != GraphCompletenessStatus.COMPLETE:
                    blockers.append("coverage_incomplete")
                    relation_blockers.add("coverage_incomplete")
                if expected_cardinality is None:
                    blockers.append("coverage_expected_cardinality_missing")
                    relation_blockers.add("coverage_expected_cardinality_missing")
                elif expected_cardinality != coverage.extracted_cardinality:
                    blockers.append("coverage_expected_extracted_mismatch")
                    relation_blockers.add("coverage_expected_extracted_mismatch")
                if expected_cardinality != len(rows):
                    blockers.append("coverage_selected_vs_extracted_mismatch")
                    relation_blockers.add("coverage_selected_vs_extracted_mismatch")
                for blocker in blockers:
                    relation_blockers.add(blocker)
                relation_ready = not blockers
                relation_set_statuses.append({
                    "subject_id": subject_id,
                    "predicate": predicate,
                    "reporting_period_end": reporting_period_end,
                    "coverage_id": str(coverage.id),
                    "coverage_status": coverage.review_status,
                    "completeness_status": coverage.completeness_status,
                    "selected_count": expected_count,
                    "coverage_extracted_count": coverage.extracted_cardinality,
                    "coverage_expected_count": expected_cardinality,
                    "latest_review": coverage_review,
                    "ready": relation_ready,
                    "blockers": blockers,
                })
                if relation_ready:
                    relation_set_ready_count += 1

            coverage_ready = relation_set_ready_count == len(relation_set_statuses) and len(coverage_by_relation) == relation_set_ready_count
            has_version_ready = bool(coverage_by_relation)
            if has_version_ready and not coverage_ready:
                ticker_cov_ready = False
            if has_version_ready:
                total_version_cov_ready_count += 1 if coverage_ready else 0
            total_version_ready_count += 1 if has_version_ready else 0
            if has_version_ready:
                ticker_has_eligible = True

            source_gate_readiness = {
                "temporal_gate": temporal_gate,
                "rights_gate": rights_gate,
                "version_state": {
                    "lifecycle": version.lifecycle,
                    "answer_acceptance": version.answer_acceptance,
                    "is_active": version.is_active,
                },
                "ready": version_source_gate_ready,
                "blockers": sorted(set(gate_blockers)),
            }

            if version_identity_warning_codes:
                ticker_identity_blockers.append("identity_warning")
            source_metadata_temporal_fields = _find_fields(
                metadata_keys,
                "known_as_of",
                "official_published_at",
                "publication",
                "publish",
            )
            source_metadata_rights_fields = _find_fields(
                metadata_keys,
                "rights",
                "access_policy",
                "permission",
            )
            source_metadata_keys = metadata_keys

            candidate_blocks = sorted(version_candidate_blockers)
            ticker_candidate_blockers.extend(candidate_blocks)
            coverage_blocks = sorted(relation_blockers)
            ticker_coverage_blockers.extend(coverage_blocks)

            identity_gate = _identity_gate(version_candidates, entity_reviews)
            relation_gate = _relation_gate(version_candidates, relation_reviews)
            if version_candidates:
                ticker_identity_ready = ticker_identity_ready and bool(identity_gate["ready"])
                ticker_relation_ready = ticker_relation_ready and bool(relation_gate["ready"])
            ticker_active_relation_count += active_relation_by_version.get(version_pk, 0)
            ticker_identity_blockers.extend(identity_gate["blockers"])
            ticker_candidate_blockers.extend(relation_gate["blockers"])

            source_versions.append({
                "version_id": version.version_id,
                "ticker": ticker,
                "report_type": version.document.report_type,
                "consolidated": version.document.consolidated,
                "period_end": _safe_iso(version.document.period_end),
                "source_metadata_keys": source_metadata_keys,
                "source_metadata_temporal_fields": source_metadata_temporal_fields,
                "source_metadata_rights_fields": source_metadata_rights_fields,
                "source_state": {
                    "lifecycle": version.lifecycle,
                    "answer_acceptance": version.answer_acceptance,
                    "is_active": version.is_active,
                },
                "published_at": _as_datetime_text(version.published_at),
                "active_release_relation_count": active_relation_by_version.get(version_pk, 0),
                "disclosure_signal": {
                    "first6_chunk_count": len(first6_contents),
                    "first6_contains_cong_bo_thong_tin": first6_has_cong_bo,
                    "first6_contains_ngay_cong_bo": first6_has_ngay,
                    "first6_contains_either": first6_signal,
                    "full_corpus_contains_either": version_pk in full_disclosure_version_ids,
                    "interpretation": "evidence signal only; not publication-date verification",
                },
                "candidates": {
                    "total": version_candidate_count,
                    "review_status": review_counts,
                    "graph_eligible": graph_eligible_count,
                    "blockers": candidate_blocks,
                    "has_eligible_relations": bool(eligible_candidates),
                },
                "coverage": {
                    "relation_set_count": len(relation_set_statuses),
                    "ready_relation_set_count": relation_set_ready_count,
                    "ready": coverage_ready,
                    "records": relation_set_statuses,
                },
                "identity_gate": identity_gate,
                "relation_gate": relation_gate,
                "source_gate": source_gate_readiness,
            })

        if version_identity_warning_codes := sorted(ticker_identity_warning_codes):
            identity_warning_tickers += 1

        if ticker_candidate_count == 0:
            zero_candidate_tickers += 1
            ticker_candidate_blockers.append("no_candidates")
        if ticker_first6_signal_count:
            first6_signal_ticker_count += 1
        if ticker_full_signal_version_count == 0:
            full_disclosure_absent_ticker_count += 1

        ticker_all_ready = (
            ticker_has_eligible
            and ticker_all_source_ready
            and ticker_identity_ready
            and ticker_relation_ready
            and (ticker_cov_ready or not any(
                bool(row["candidates"]["has_eligible_relations"]) for row in source_versions
            ))
            and ticker_active_relation_count > 0
        )
        if ticker_has_eligible:
            has_some_eligible_tickers += 1
        if ticker_all_source_ready:
            all_source_ready_tickers += 1
        if ticker_all_ready:
            all_company_ready_tickers += 1

        blocker_codes = _company_blocker_codes(
            ticker_source_blockers,
            ticker_candidate_blockers,
            ticker_coverage_blockers,
            ticker_identity_blockers,
        )
        for code in blocker_codes:
            all_summary_blockers[code] = all_summary_blockers.get(code, 0) + 1

        company_rows.append({
            "ticker": ticker,
            "source_version_count": len(ticker_versions),
            "candidate_counts": {
                "total": ticker_candidate_count,
                "graph_eligible": ticker_eligible_count,
            },
            "coverage_relation_sets": {
                "version_count": total_version_ready_count,
                "ready_version_count": total_version_cov_ready_count,
            },
            "disclosure_signal": {
                "first6_signal_version_count": ticker_first6_signal_count,
                "full_corpus_signal_version_count": ticker_full_signal_version_count,
                "full_corpus_signal_absent": ticker_full_signal_version_count == 0,
            },
            "identity": {
                "metadata_warning_codes": sorted(ticker_identity_warning_codes),
                "warning_count": len(ticker_identity_warning_codes),
                "identity_blocker_count": len(ticker_identity_blockers),
                "identity_blockers": ticker_identity_blockers,
            },
            "source_blockers": sorted(set(ticker_source_blockers)),
            "source_versions": source_versions,
            "readiness": {
                "has_some_eligible_relations": ticker_has_eligible,
                "all_source_versions_ready": ticker_all_source_ready,
                "identity_gate_ready": ticker_identity_ready,
                "relation_gate_ready": ticker_relation_ready,
                "active_release_relation_count": ticker_active_relation_count,
                "all_company_ready": ticker_all_ready,
            },
            "blocker_codes": blocker_codes,
        })

    summary = {
        "ticker_count": len(tickers),
        "active_source_version_count": total_source_versions,
        "candidate_count": total_candidates,
        "graph_eligible_candidate_count": total_eligible,
        "ticker_with_some_eligible_relations_count": has_some_eligible_tickers,
        "all_source_ready_ticker_count": all_source_ready_tickers,
        "all_company_ready_ticker_count": all_company_ready_tickers,
        "stored_candidate_zero_ticker_count": zero_candidate_tickers,
        "latest_extraction_zero_ticker_count": latest_extraction_zero_count,
        "zero_candidate_definition": {
            "stored_candidate_zero": "active source versions have zero currently stored relation-candidate rows",
            "latest_extraction_zero": "optional external latest-parser dry-run count; not inferred from stored rows",
        },
        "identity_warning_ticker_count": identity_warning_tickers,
        "first6_disclosure_signal_version_count": first6_signal_version_count,
        "first6_disclosure_signal_ticker_count": first6_signal_ticker_count,
        "full_corpus_disclosure_signal_absent_ticker_count": full_disclosure_absent_ticker_count,
        "blocker_code_counts": all_summary_blockers,
    }

    observed_active_release = None
    if active_release is not None:
        relation_count_actual = KnowledgeRelation.objects.using(alias).filter(
            release_id=active_release.id
        ).count()
        release_tickers = KnowledgeRelation.objects.using(alias).filter(
            release_id=active_release.id
        ).values_list("source_candidate__source_version__document__ticker", flat=True).distinct()
        observed_active_release = {
            "release_id": active_release.release_id,
            "status": active_release.status,
            "relation_count_field": active_release.relation_count,
            "relation_count_actual": relation_count_actual,
            "relation_count_consistent": active_release.relation_count == relation_count_actual,
            "ticker_count_actual": len(set(release_tickers)),
            "entity_count_field": active_release.entity_count,
            "evidence_count_field": active_release.evidence_count,
            "activated_at": _safe_iso(active_release.activated_at),
        }
        if not observed_active_release["relation_count_consistent"]:
            observed_active_release["blockers"] = ["active_release_relation_count_field_mismatch"]
        else:
            observed_active_release["blockers"] = []
    scope_blockers = []
    if len(tickers) != EXPECTED_TICKER_COUNT:
        scope_blockers.append("active_ticker_scope_count_mismatch")
    if total_source_versions != EXPECTED_ACTIVE_SOURCE_VERSION_COUNT:
        scope_blockers.append("active_source_version_scope_count_mismatch")
    if observed_active_release is None:
        scope_blockers.append("active_release_missing")
    release_assertion_blockers = []
    if expected_release_id and (
        observed_active_release is None
        or observed_active_release["release_id"] != expected_release_id
    ):
        release_assertion_blockers.append("expected_active_release_id_mismatch")
    if expected_release_relation_count is not None and (
        observed_active_release is None
        or observed_active_release["relation_count_actual"] != expected_release_relation_count
    ):
        release_assertion_blockers.append("expected_active_release_relation_count_mismatch")
    scope = {
        "expected_ticker_count": EXPECTED_TICKER_COUNT,
        "observed_ticker_count": len(tickers),
        "expected_active_source_version_count": EXPECTED_ACTIVE_SOURCE_VERSION_COUNT,
        "observed_active_source_version_count": total_source_versions,
        "complete": not scope_blockers,
        "blockers": scope_blockers,
        "release_assertions": {
            "expected_release_id": expected_release_id,
            "expected_relation_count": expected_release_relation_count,
            "passed": not release_assertion_blockers,
            "blockers": release_assertion_blockers,
        },
    }

    payload = {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "tenant_key": tenant_key,
        "corpus_id": corpus_id,
        "audit_notes": AUDIT_NOTES,
        "scope": scope,
        "active_release": observed_active_release,
        "summary": summary,
        "companies": company_rows,
    }
    payload["offline_audit_no_activation"] = True
    return payload


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _sanitize_path_component(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", value)


def _write_markdown(path: Path, payload: dict[str, Any]) -> None:
    summary = payload["summary"]
    scope = payload["scope"]
    active_release = payload.get("active_release")
    lines = [
        "# R3 publish readiness audit",
        "",
        f"- Generated: {payload['generated_at']}",
        f"- Corpus: {payload['corpus_id']}",
        f"- Tenant: {payload['tenant_key']}",
        f"- Ticker count: {summary['ticker_count']}",
        f"- Active source versions: {summary['active_source_version_count']}",
        f"- Total candidates: {summary['candidate_count']}",
        f"- Eligible candidates: {summary['graph_eligible_candidate_count']}",
        f"- Has eligible relations: {summary['ticker_with_some_eligible_relations_count']}",
        f"- All-source-ready tickers: {summary['all_source_ready_ticker_count']}",
        f"- All-company-ready tickers: {summary['all_company_ready_ticker_count']}",
        f"- Stored-candidate-zero tickers: {summary['stored_candidate_zero_ticker_count']}",
        f"- Latest-extraction-zero tickers: "
        f"{summary['latest_extraction_zero_ticker_count'] if summary['latest_extraction_zero_ticker_count'] is not None else 'not supplied'}",
        f"- Scope: {scope['observed_ticker_count']}/{scope['expected_ticker_count']} tickers; "
        f"{scope['observed_active_source_version_count']}/{scope['expected_active_source_version_count']} active source versions; "
        f"{'complete' if scope['complete'] else 'blocked'}",
        f"- Active release: {active_release['release_id'] if active_release else 'missing'} "
        f"({active_release['relation_count_actual']} relations if present)" if active_release else "- Active release: missing",
        f"- First-six-chunks disclosure signal: {summary['first6_disclosure_signal_version_count']} versions / "
        f"{summary['first6_disclosure_signal_ticker_count']} tickers",
        f"- Full-corpus disclosure signal absent: {summary['full_corpus_disclosure_signal_absent_ticker_count']} tickers",
        "",
        "| Ticker | Active versions | Candidates (all / eligible) | Some eligible | All source ready | All-company ready | Blocker codes |",
        "|---|---:|---:|---|---|---|---|",
    ]
    for company in payload["companies"]:
        candidate_counts = company["candidate_counts"]
        lines.append(
            "| "
            + " | ".join([
                company["ticker"],
                str(company["source_version_count"]),
                f'{candidate_counts["total"]} / {candidate_counts["graph_eligible"]}',
                "yes" if company["readiness"]["has_some_eligible_relations"] else "no",
                "yes" if company["readiness"]["all_source_versions_ready"] else "no",
                "yes" if company["readiness"]["all_company_ready"] else "no",
                "; ".join(company["blocker_codes"]),
            ])
            + " |"
        )

    top_blockers = sorted(
        summary["blocker_code_counts"].items(),
        key=lambda item: item[0],
    )
    if top_blockers:
        lines.extend([
            "",
            "## Readiness blocker counts",
            "",
            "| Blocker | Ticker count |",
            "|---|---:|",
        ])
        for blocker, count in top_blockers:
            lines.append(f"| {blocker} | {count} |")
    lines.extend(["", "## Audit notes", ""])
    lines.extend(f"- {note}" for note in payload.get("audit_notes", []))
    if scope["blockers"]:
        lines.extend(["", "## Scope blockers", ""])
        lines.extend(f"- `{blocker}`" for blocker in scope["blockers"])
    release_assertions = scope.get("release_assertions") or {}
    if release_assertions.get("expected_release_id") or release_assertions.get("expected_relation_count") is not None:
        lines.extend(["", "## Optional release assertions", ""])
        lines.append(f"- Status: {'passed' if release_assertions.get('passed') else 'blocked'}")
        lines.extend(f"- `{blocker}`" for blocker in release_assertions.get("blockers", []))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _assert_local_eval_db(alias: str) -> None:
    import django
    django.setup()
    from django.conf import settings

    database = settings.DATABASES.get(alias)
    if database is None:
        raise RuntimeError(f"missing database alias: {alias}")
    if str(database.get("HOST") or "").strip() != EXPECTED_DB_HOST:
        raise RuntimeError(
            f"fail-closed: expected {alias}.HOST={EXPECTED_DB_HOST}, got {database.get('HOST')!r}"
        )
    if str(database.get("PORT") or "").strip() != EXPECTED_DB_PORT:
        raise RuntimeError(
            f"fail-closed: expected {alias}.PORT={EXPECTED_DB_PORT}, got {database.get('PORT')!r}"
        )
    if str(database.get("NAME") or "").strip() != EXPECTED_DB_NAME:
        raise RuntimeError(
            f"fail-closed: expected eval database {EXPECTED_DB_NAME}, got {database.get('NAME')!r}"
        )


def main() -> int:
    args = parse_args()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", args.settings_module)
    import django
    django.setup()

    from ai_knowledge.db_router import knowledge_database_alias

    alias = knowledge_database_alias()
    _assert_local_eval_db(alias)

    payload = _select_payload(
        alias=alias,
        corpus_id=args.corpus_id,
        tenant_key=args.tenant_key,
        expected_release_id=args.expected_release_id,
        expected_release_relation_count=args.expected_release_relation_count,
        latest_extraction_zero_count=args.latest_extraction_zero_count,
    )
    payload["database"] = {
        "alias": alias,
        "settings_module": args.settings_module,
    }
    payload["settings_module"] = args.settings_module

    stamp = args.output_stamp or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_dir = args.output_dir.resolve()
    safe_corpus = _sanitize_path_component(args.corpus_id)
    json_path = output_dir / f"r3_publish_readiness_{safe_corpus}_{stamp}.json"
    md_path = output_dir / f"r3_publish_readiness_{safe_corpus}_{stamp}.md"

    _write_json(json_path, payload)
    _write_markdown(md_path, payload)

    result_payload = {
        "stamp": stamp,
        "output_json": str(json_path),
        "output_markdown": str(md_path),
        "ticker_count": len(payload["companies"]),
        "all_company_ready_count": payload["summary"]["all_company_ready_ticker_count"],
        "all_source_ready_count": payload["summary"]["all_source_ready_ticker_count"],
    }
    print(json.dumps(result_payload, ensure_ascii=False, indent=2))

    if args.strict and (
        payload["summary"]["all_company_ready_ticker_count"] != payload["summary"]["ticker_count"]
        or not payload["scope"]["complete"]
        or not payload["scope"]["release_assertions"]["passed"]
    ):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
