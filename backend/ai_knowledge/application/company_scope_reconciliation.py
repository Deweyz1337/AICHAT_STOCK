"""Fail-closed, pending-only execution for company-table scope corrections."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Mapping, Sequence

from django.db import connections

from ai_knowledge.application.graph_gate_review import load_review_artifact, refresh_candidate_gate_state
from ai_knowledge.application.graph_staging import (
    authority_ref,
    extract_relation_rows,
    fold_text,
    identity_warning_codes,
    organization_source_scope,
)
from ai_knowledge.models import (
    GraphCompletenessStatus,
    GraphReviewStatus,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeRelationCandidate,
    KnowledgeRelationReviewDecision,
    KnowledgeRelationSetCoverage,
    KnowledgeRelationSetReviewDecision,
)


EXECUTION_SCHEMA = "ai-knowledge-r3-company-scope-reconciliation-execution/v1"
PROPOSAL_SCHEMA = "ai-knowledge-r3-company-scope-reconciliation/v1"
EXPECTED_DB_HOST = "127.0.0.1"
EXPECTED_DB_PORT = "15434"
EXPECTED_DB_NAME = "tradingweb_knowledge_r2_evaluation_1103_20260829"
HAS_SUBSIDIARY = "HAS_SUBSIDIARY"
HAS_ASSOCIATE = "HAS_ASSOCIATE"
ORG_PREDICATES = (HAS_SUBSIDIARY, HAS_ASSOCIATE)
REVIEWER_ID = "codex-local-company-scope-reconciliation-luna-high"
_FOOTNOTE_RE = re.compile(r"\s*\((?:\*+|\d+|[ivx]+)\)\s*$", re.IGNORECASE)
_SCOPE_TERMS = (
    "hoi dong quan tri", "ban tong giam doc", "ban dieu hanh", "ban giam doc",
    "cong ty con", "cong ty lien ket", "cong ty lien doanh", "chi nhanh",
    "van phong dai dien",
)


class CompanyScopeExecutionError(ValueError):
    pass


def _name_key(value: Any) -> str:
    return fold_text(_FOOTNOTE_RE.sub("", str(value or "")))


def _source_content(chunk: Any) -> str:
    section_path = str(getattr(chunk, "section_path", "") or "").strip()
    content = str(getattr(chunk, "content", "") or "")
    return f"## {section_path}\n{content}" if section_path else content


def _source_chunks(version: KnowledgeDocumentVersion, alias: str, *, lock: bool = False) -> list[KnowledgeChunk]:
    query = KnowledgeChunk.objects.using(alias).filter(version=version, searchable=True)
    if lock:
        query = query.select_for_update()
    chunks = list(query.only("chunk_id", "version_id", "ordinal", "page_start", "page_end", "content", "content_sha256", "section_path").order_by("ordinal", "chunk_id"))
    return [chunk for chunk in chunks if any(term in fold_text(_source_content(chunk)) for term in _SCOPE_TERMS)]


def _projection(version: KnowledgeDocumentVersion, chunks: Sequence[KnowledgeChunk]) -> dict[str, list[dict[str, str]]]:
    rows: dict[str, list[dict[str, str]]] = {predicate: [] for predicate in ORG_PREDICATES}
    seen: set[tuple[str, str]] = set()
    for chunk in sorted(chunks, key=lambda item: (int(item.ordinal), str(item.chunk_id))):
        for extracted in extract_relation_rows(_source_content(chunk)):
            if extracted.object_type != "organization" or extracted.predicate not in ORG_PREDICATES:
                continue
            key = (extracted.predicate, authority_ref(extracted.object_type, extracted.object_name))
            if key in seen:
                continue
            seen.add(key)
            rows[extracted.predicate].append({
                "predicate": extracted.predicate,
                "name": extracted.object_name,
                "chunk_id": str(chunk.chunk_id),
                "raw_line_sha256": hashlib.sha256(extracted.raw_line.encode("utf-8")).hexdigest(),
                "source_chunk_content_sha256": str(chunk.content_sha256),
            })
    return rows


def assert_local_eval_db(alias: str) -> None:
    settings = connections[alias].settings_dict
    actual = {key: str(settings.get(key) or "") for key in ("HOST", "PORT", "NAME")}
    expected = {"HOST": EXPECTED_DB_HOST, "PORT": EXPECTED_DB_PORT, "NAME": EXPECTED_DB_NAME}
    if actual != expected:
        raise CompanyScopeExecutionError(f"refusing non-evaluation database: {actual!r}")


def load_proposal(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CompanyScopeExecutionError(f"invalid reconciliation proposal: {path}") from exc
    if not isinstance(payload, dict) or payload.get("schema") != PROPOSAL_SCHEMA:
        raise CompanyScopeExecutionError("wrong company-scope reconciliation schema")
    if payload.get("apply_performed") is not False:
        raise CompanyScopeExecutionError("proposal must declare apply_performed=false")
    if payload.get("database", {}).get("host") != EXPECTED_DB_HOST or payload.get("database", {}).get("port") != EXPECTED_DB_PORT or payload.get("database", {}).get("name") != EXPECTED_DB_NAME:
        raise CompanyScopeExecutionError("proposal database identity does not match evaluation DB")
    if payload.get("reviewer_id") != REVIEWER_ID:
        raise CompanyScopeExecutionError("proposal reviewer identity mismatch")
    plans = payload.get("plans")
    if not isinstance(plans, list) or not plans:
        raise CompanyScopeExecutionError("proposal must contain non-empty plans")
    for plan in plans:
        if not plan.get("membership_audit", {}).get("remaining_matches_projected_source"):
            raise CompanyScopeExecutionError(f"membership proof is not exact for {plan.get('ticker')}")
        if plan.get("safe_to_apply_by_operator") is not True:
            raise CompanyScopeExecutionError(f"plan is not operator-safe for {plan.get('ticker')}")
    return payload


def _review_path(action: Mapping[str, Any]) -> Path:
    path = Path(str(action.get("artifact") or "")).resolve()
    if not path.is_file():
        raise CompanyScopeExecutionError(f"missing gate artifact: {path}")
    return path


def _verify_artifact(action: Mapping[str, Any], *, gate: str, decision: str, reviewer_id: str) -> tuple[Path, str]:
    path = _review_path(action)
    reason = str(action.get("reason") or "")
    target_id = str(action.get("candidate_id") or action.get("coverage_id") or "")
    loaded = load_review_artifact(path, gate=gate, target_id=target_id, decision=decision, reviewer_id=reviewer_id, reason=reason)
    for evidence_path in loaded.payload.get("evidence_artifacts", []):
        if not Path(str(evidence_path)).is_file():
            raise CompanyScopeExecutionError(f"missing evidence artifact: {evidence_path}")
    return path, loaded.sha256


def _candidate_scope(candidate: KnowledgeRelationCandidate) -> str | None:
    attrs = candidate.attributes if isinstance(candidate.attributes, dict) else {}
    return organization_source_scope(
        content=_source_content(candidate.source_chunk),
        raw_line=str(attrs.get("raw_line") or ""),
        candidate_name=str(candidate.object.canonical_name),
    )


def _candidate_row_snapshot(candidate: KnowledgeRelationCandidate) -> dict[str, Any]:
    attrs = candidate.attributes if isinstance(candidate.attributes, dict) else {}
    raw_line = str(attrs.get("raw_line") or "")
    content = str(candidate.source_chunk.content or "")
    exact_count = sum(line.strip() == raw_line.strip() for line in content.splitlines()) if raw_line else 0
    return {
        "candidate_id": str(candidate.id),
        "name": str(candidate.object.canonical_name),
        "predicate": str(candidate.predicate),
        "source_version_id": str(candidate.source_version.version_id),
        "source_chunk_id": str(candidate.source_chunk_id),
        "source_row_sha256": hashlib.sha256(raw_line.encode("utf-8")).hexdigest(),
        "source_chunk_content_sha256": str(candidate.source_chunk.content_sha256),
        "source_chunk_content_hash_calculated": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        "raw_line": raw_line,
        "raw_line_exact_count": exact_count,
        "scope": _candidate_scope(candidate),
        "review_status": str(candidate.review_status),
        "graph_eligible": bool(candidate.graph_eligible),
    }


def _latest_candidate_review(candidate: KnowledgeRelationCandidate, alias: str):
    return candidate.review_decisions.using(alias).order_by("-created_at", "-id").first()


def _latest_coverage_review(coverage: KnowledgeRelationSetCoverage, alias: str):
    return coverage.review_decisions.using(alias).order_by("-created_at", "-id").first()


def _candidate_audit_matches(candidate: KnowledgeRelationCandidate, action: Mapping[str, Any], alias: str, reviewer_id: str) -> bool:
    latest = _latest_candidate_review(candidate, alias)
    if latest is None:
        return False
    artifact_path = _review_path(action)
    return bool(
        str(latest.decision) == str(GraphReviewStatus.REJECTED)
        and str(latest.reviewer_id) == reviewer_id
        and str(latest.reason_code) == str(action["reason_code"])
        and str(latest.reason) == str(action["reason"])
        and str(latest.artifact_path) == str(artifact_path)
        and str(latest.artifact_sha256) == _review_path_hash(action)
    )


def _coverage_audit_matches(coverage: KnowledgeRelationSetCoverage, action: Mapping[str, Any], alias: str, reviewer_id: str) -> bool:
    """Return whether the latest rejection audit exactly authorizes this restage.

    Restaging intentionally moves a rejected coverage row back to pending.  The
    append-only decision is therefore the source of truth for replay detection;
    the coverage row's current status must not be required to remain rejected.
    """
    latest = _latest_coverage_review(coverage, alias)
    if latest is None:
        return False
    artifact_path = _review_path(action)
    return bool(
        str(latest.decision) == str(GraphReviewStatus.REJECTED)
        and str(latest.reviewer_id) == reviewer_id
        and str(latest.reason_code) == str(action["reason_code"])
        and str(latest.reason) == str(action["reason"])
        and str(latest.artifact_path) == str(artifact_path)
        and str(latest.artifact_sha256) == _review_path_hash(action)
    )


def _version_for_plan(plan: Mapping[str, Any], alias: str, *, corpus_id: str, lock: bool = False) -> KnowledgeDocumentVersion:
    query = KnowledgeDocumentVersion.objects.using(alias).select_related("document")
    if lock:
        query = query.select_for_update()
    try:
        version = query.get(
            version_id=str(plan["version_id"]),
            document__tenant_key="public",
            document__corpus_id=corpus_id,
            document__ticker=str(plan["ticker"]).upper(),
            document__period_end=date_from_iso(str(plan["period_end"])),
            is_active=True,
        )
    except KnowledgeDocumentVersion.DoesNotExist as exc:
        raise CompanyScopeExecutionError(f"source version snapshot not found for {plan.get('ticker')}/{plan.get('period_end')}") from exc
    return version


def date_from_iso(value: str):
    from datetime import date

    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise CompanyScopeExecutionError(f"invalid period_end: {value}") from exc


def _live_group(plan: Mapping[str, Any], alias: str, *, corpus_id: str, lock: bool = False) -> dict[str, Any]:
    version = _version_for_plan(plan, alias, corpus_id=corpus_id, lock=lock)
    candidate_query = KnowledgeRelationCandidate.objects.using(alias).select_related("object", "subject", "source_chunk", "source_version")
    if lock:
        candidate_query = candidate_query.select_for_update()
    candidates = list(candidate_query.filter(
        tenant_key="public", corpus_id=corpus_id, source_version=version,
        predicate=HAS_SUBSIDIARY, reporting_period_end=version.document.period_end,
    ).order_by("id"))
    expected_rows = {str(row["candidate_id"]): row for row in plan.get("candidate_scope_rows", [])}
    if len(expected_rows) != len(plan.get("candidate_scope_rows", [])):
        raise CompanyScopeExecutionError(f"duplicate candidate snapshot for {plan['ticker']}")
    if {str(candidate.id) for candidate in candidates} != set(expected_rows):
        raise CompanyScopeExecutionError(f"candidate membership changed for {plan['ticker']}")
    source_chunks = _source_chunks(version, alias, lock=lock)
    live_projection = _projection(version, source_chunks)
    expected_projection = plan.get("source_projection", {})
    for predicate in ORG_PREDICATES:
        expected_rows_projection = expected_projection.get(predicate, {}).get("rows", [])
        if live_projection[predicate] != expected_rows_projection:
            raise CompanyScopeExecutionError(f"source projection snapshot changed for {plan['ticker']}/{predicate}")
    wrong_ids = {str(row["candidate_id"]) for row in plan.get("audited_exclusions", [])}
    if wrong_ids != {
        str(candidate.id) for candidate in candidates if _candidate_scope(candidate) in {"associate", "branch"}
    }:
        raise CompanyScopeExecutionError(f"audited company-scope exclusions changed for {plan['ticker']}")
    snapshots = []
    for candidate in candidates:
        live = _candidate_row_snapshot(candidate)
        expected = expected_rows[str(candidate.id)]
        if (
            live["predicate"] != HAS_SUBSIDIARY
            or live["source_version_id"] != str(plan["version_id"])
            or live["source_chunk_id"] != str(expected["source_chunk_id"])
            or live["source_row_sha256"] != str(expected["source_row_sha256"])
            or live["source_chunk_content_sha256"] != str(expected.get("source_chunk_content_sha256") or live["source_chunk_content_sha256"])
            or live["source_chunk_content_hash_calculated"] != live["source_chunk_content_sha256"]
            or live["raw_line_exact_count"] != 1
            or live["raw_line"] == ""
            or live["scope"] != expected.get("scope")
        ):
            raise CompanyScopeExecutionError(f"candidate raw-line/scope snapshot changed for {plan['ticker']}/{candidate.id}")
        snapshots.append(live)
    remaining = {_name_key(row["name"]) for row in snapshots if str(row["candidate_id"]) not in wrong_ids}
    projected = {_name_key(row["name"]) for row in live_projection[HAS_SUBSIDIARY]}
    if remaining != projected:
        raise CompanyScopeExecutionError(f"remaining membership does not equal source projection for {plan['ticker']}")
    coverage_id = str((plan.get("current_coverage") or {}).get("coverage_id") or "")
    if not coverage_id:
        raise CompanyScopeExecutionError(f"coverage snapshot missing for {plan['ticker']}")
    coverage_query = KnowledgeRelationSetCoverage.objects.using(alias)
    if lock:
        coverage_query = coverage_query.select_for_update()
    try:
        coverage = coverage_query.get(pk=coverage_id)
    except KnowledgeRelationSetCoverage.DoesNotExist as exc:
        raise CompanyScopeExecutionError(f"coverage snapshot missing for {plan['ticker']}") from exc
    if coverage.subject_id != candidates[0].subject_id or coverage.predicate != HAS_SUBSIDIARY or coverage.reporting_period_end != version.document.period_end:
        raise CompanyScopeExecutionError(f"coverage identity changed for {plan['ticker']}")
    expected_old_count = (plan.get("current_coverage") or {}).get("extracted_cardinality")
    projected_count = len(live_projection[HAS_SUBSIDIARY])
    wrong_audits = [row for row in plan.get("actions", {}).get("candidate_rejections", [])]
    for action in wrong_audits:
        _verify_artifact(action, gate="relation", decision="rejected", reviewer_id=REVIEWER_ID)
    coverage_reject = plan.get("actions", {}).get("coverage_reject_before_restage")
    if not coverage_reject:
        raise CompanyScopeExecutionError(f"coverage rejection action missing for {plan['ticker']}")
    _verify_artifact(coverage_reject, gate="completeness", decision="rejected", reviewer_id=REVIEWER_ID)
    candidate_actions = {str(action["candidate_id"]): action for action in plan["actions"]["candidate_rejections"]}
    candidate_state = {
        str(candidate.id): (
            "already_reconciled"
            if str(candidate.id) in wrong_ids
            and str(candidate.review_status) == str(GraphReviewStatus.REJECTED)
            and _candidate_audit_matches(candidate, candidate_actions[str(candidate.id)], alias, REVIEWER_ID)
            else str(candidate.review_status)
        )
        for candidate in candidates
    }
    for candidate in candidates:
        if str(candidate.id) in wrong_ids and (candidate.graph_eligible or str(candidate.review_status) == str(GraphReviewStatus.ACCEPTED)):
            raise CompanyScopeExecutionError(f"terminal/eligible wrong candidate is protected: {candidate.id}")
    coverage_already_rejected = _coverage_audit_matches(coverage, coverage_reject, alias, REVIEWER_ID)
    already_reconciled = (
        all(state == "already_reconciled" for candidate_id, state in candidate_state.items() if candidate_id in wrong_ids)
        and coverage.extracted_cardinality == projected_count
        and str(coverage.completeness_status) == str(GraphCompletenessStatus.PARTIAL)
        and str(coverage.review_status) == str(GraphReviewStatus.PENDING)
        and coverage_already_rejected
    )
    return {
        "plan": plan,
        "version": version,
        "candidates": candidates,
        "coverage": coverage,
        "wrong_ids": wrong_ids,
        "snapshots": snapshots,
        "projected": live_projection,
        "projected_count": projected_count,
        "old_count": expected_old_count,
        "coverage_already_rejected": coverage_already_rejected,
        "already_reconciled": already_reconciled,
    }


def _review_path_hash(action: Mapping[str, Any]) -> str:
    return hashlib.sha256(_review_path(action).read_bytes()).hexdigest()


def validate_all(payload: Mapping[str, Any], alias: str, *, lock: bool = False) -> list[dict[str, Any]]:
    corpus_id = str(payload["corpus_id"])
    return [_live_group(plan, alias, corpus_id=corpus_id, lock=lock) for plan in payload["plans"]]


def _exact_stage_rows(group: Mapping[str, Any], alias: str) -> list[tuple]:
    version = group["version"]
    chunks = _source_chunks(version, alias, lock=True)
    documents = list(KnowledgeDocument.objects.using(alias).filter(
        tenant_key="public", corpus_id=version.document.corpus_id, ticker=version.document.ticker,
    ).order_by("period_end", "id"))
    tax_codes = {
        str(item.source_metadata.get("tax_code") or "").strip()
        for document in documents
        for item in document.versions.filter(is_active=True)
        if str(item.source_metadata.get("tax_code") or "").strip()
    }
    metadata = version.source_metadata or {}
    warnings = identity_warning_codes(metadata, tax_codes)
    rows = []
    seen: set[tuple[str, str]] = set()
    for chunk in chunks:
        for extracted in extract_relation_rows(_source_content(chunk)):
            # This command reconciles only the audited subsidiary projection.
            # In particular, do not feed associate rows to the ticker-scoped
            # staging helper: an accepted associate coverage must be untouched.
            if extracted.object_type != "organization" or extracted.predicate != HAS_SUBSIDIARY:
                continue
            key = (extracted.predicate, authority_ref(extracted.object_type, extracted.object_name))
            if key in seen:
                continue
            seen.add(key)
            rows.append((version.document, version, chunk, metadata, warnings, extracted))
    return rows, tax_codes


def _apply_group(group: Mapping[str, Any], alias: str, *, reviewer_id: str) -> tuple[int, int]:
    plan = group["plan"]
    candidate_actions = {str(action["candidate_id"]): action for action in plan["actions"]["candidate_rejections"]}
    applied_candidates = 0
    for candidate in group["candidates"]:
        if str(candidate.id) not in group["wrong_ids"]:
            continue
        action = candidate_actions[str(candidate.id)]
        artifact_path, artifact_sha = _verify_artifact(action, gate="relation", decision="rejected", reviewer_id=reviewer_id)
        latest = _latest_candidate_review(candidate, alias)
        if str(candidate.review_status) == str(GraphReviewStatus.REJECTED):
            if latest is None or str(latest.decision) != str(GraphReviewStatus.REJECTED) or str(latest.reviewer_id) != reviewer_id or str(latest.artifact_path) != str(artifact_path) or str(latest.artifact_sha256) != artifact_sha:
                raise CompanyScopeExecutionError(f"existing rejection audit mismatch: {candidate.id}")
            continue
        if str(candidate.review_status) != str(GraphReviewStatus.PENDING) or candidate.graph_eligible:
            raise CompanyScopeExecutionError(f"pending-only protection blocked candidate: {candidate.id}")
        candidate.review_status = GraphReviewStatus.REJECTED
        candidate.graph_eligible = False
        candidate.ineligibility_code = "relation_rejected"
        candidate.save(using=alias, update_fields=["review_status", "graph_eligible", "ineligibility_code"])
        refresh_candidate_gate_state(candidate, database_alias=alias)
        KnowledgeRelationReviewDecision.objects.using(alias).create(
            candidate=candidate,
            decision=GraphReviewStatus.REJECTED,
            reviewer_id=reviewer_id,
            reason_code=str(action["reason_code"]),
            reason=str(action["reason"]),
            artifact_path=str(artifact_path),
            artifact_sha256=artifact_sha,
            metadata={
                "company_scope_reconciliation": True,
                "source_version_id": str(plan["version_id"]),
                "source_chunk_id": str(action.get("source_chunk_id") or ""),
                "evidence_artifacts": json.loads(artifact_path.read_text(encoding="utf-8"))["evidence_artifacts"],
            },
        )
        applied_candidates += 1
    coverage = group["coverage"]
    coverage_action = plan["actions"]["coverage_reject_before_restage"]
    coverage_artifact, coverage_sha = _verify_artifact(coverage_action, gate="completeness", decision="rejected", reviewer_id=reviewer_id)
    if not _coverage_audit_matches(coverage, coverage_action, alias, reviewer_id):
        if str(coverage.review_status) != str(GraphReviewStatus.PENDING):
            raise CompanyScopeExecutionError(f"non-pending coverage is protected: {coverage.id}")
        previous_evidence = coverage.evidence
        coverage.expected_cardinality = None
        coverage.completeness_status = GraphCompletenessStatus.REJECTED
        coverage.review_status = GraphReviewStatus.REJECTED
        coverage.save(using=alias, update_fields=["expected_cardinality", "completeness_status", "review_status"])
        KnowledgeRelationSetReviewDecision.objects.using(alias).create(
            coverage=coverage,
            decision=GraphReviewStatus.REJECTED,
            expected_cardinality=None,
            reviewer_id=reviewer_id,
            reason_code=str(coverage_action["reason_code"]),
            reason=str(coverage_action["reason"]),
            artifact_path=str(coverage_artifact),
            artifact_sha256=coverage_sha,
            metadata={
                "company_scope_reconciliation": True,
                "source_version_id": str(plan["version_id"]),
                "projected_subsidiary_count": group["projected_count"],
                "previous_evidence": previous_evidence,
                "audited_exclusion_candidate_ids": sorted(group["wrong_ids"]),
                "evidence_artifacts": json.loads(coverage_artifact.read_text(encoding="utf-8"))["evidence_artifacts"],
            },
        )
    from ai_knowledge.management.commands.stage_graph_candidates import Command as StageCommand

    rows, tax_codes = _exact_stage_rows(group, alias)
    StageCommand._persist(alias, str(plan["ticker"]), tax_codes, rows)
    refreshed = KnowledgeRelationSetCoverage.objects.using(alias).get(pk=coverage.id)
    if refreshed.extracted_cardinality != group["projected_count"] or str(refreshed.completeness_status) != str(GraphCompletenessStatus.PARTIAL) or str(refreshed.review_status) != str(GraphReviewStatus.PENDING):
        raise CompanyScopeExecutionError(f"restage did not leave audited pending coverage: {coverage.id}")
    return applied_candidates, 1


def apply_all(payload: Mapping[str, Any], groups: Sequence[Mapping[str, Any]], alias: str, *, reviewer_id: str) -> dict[str, Any]:
    if reviewer_id != REVIEWER_ID:
        raise CompanyScopeExecutionError("reviewer identity mismatch")
    applied_candidates = 0
    restaged_groups = 0
    no_op_groups = 0
    for group in groups:
        if group["already_reconciled"]:
            no_op_groups += 1
            continue
        count, coverage_count = _apply_group(group, alias, reviewer_id=reviewer_id)
        applied_candidates += count
        restaged_groups += coverage_count
    return {
        "schema": EXECUTION_SCHEMA,
        "execution_status": "no_op" if no_op_groups == len(groups) else "applied",
        "reviewer_id": reviewer_id,
        "corpus_id": str(payload.get("corpus_id") or ""),
        "db_write_performed": no_op_groups != len(groups),
        "candidate_rejection_count": applied_candidates,
        "restaged_group_count": restaged_groups,
        "no_op_group_count": no_op_groups,
        "auto_approvals": 0,
        "publishable": False,
        "note": "Only pending company-scope rows and stale coverage were reconciled; remaining candidates/entities/gates remain for review.",
    }
