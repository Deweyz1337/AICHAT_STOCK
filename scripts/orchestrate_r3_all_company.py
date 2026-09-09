"""Run the local all-company R3 review/release pipeline.

The default mode is a read-only inventory and readiness run.  Existing
proposer output is evidence for classification only; it is never an approval.
Database mutations are limited to explicitly reviewed, hash-pinned actions in
an operator manifest.  Release activation is a separate explicit operation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

EXPECTED_TICKER_COUNT = 401
EXPECTED_DB_HOST = "127.0.0.1"
EXPECTED_DB_PORT = "15434"
EXPECTED_DB_NAME = "tradingweb_knowledge_r2_evaluation_1103_20260829"
DEFAULT_CORPUS_ID = "vn-financial-reports-r2-combined-wave2-20260813-v3"
DEFAULT_SETTINGS = "config.settings_chat_r2_e2e"
DEFAULT_PROPOSAL_DIR = REPO_ROOT / "output/ai_chat_eval/r3_source_review_proposals/ALL401"
DEFAULT_REGISTRY = REPO_ROOT / "evaluation/graph/r3_review_dispositions.json"
POLICY_VERSION = "r3-all-company-pipeline-v1"
SCHEMA = "ai-knowledge-r3-all-company-pipeline/v1"
MANIFEST_SCHEMA = "ai-knowledge-r3-reviewed-mutation-manifest/v1"

STATUS_WORKFLOW_PENDING = "workflow_pending"
STATUS_SOURCE_MISSING = "source_evidence_missing"
STATUS_SOURCE_CONFLICT = "source_conflict"
STATUS_RECONCILIATION = "extraction_reconciliation_needed"
STATUS_ELIGIBLE_UNPUBLISHED = "eligible_unpublished"
STATUS_ALREADY_PUBLISHED = "already_published"
STATUS_FAILED = "failed"

_PENDING_MARKERS = (
    "not_reviewed",
    "review_required",
    "review_not_recorded",
    "review_not_accepted",
    "identity_current_review_not_accepted",
    "identity_review_not_recorded",
    "subject_identity_not_accepted",
    "object_identity_not_accepted",
    "rights_not_reviewed",
    "temporal_not_reviewed",
    "coverage_review_not_recorded",
)
_CONFLICT_MARKERS = (
    "identity_warning",
    "inconsistent_tax_code",
    "entity_merge",
    "spelling",
    "source_registration_identifier_conflict",
    "issuer_name_not_found",
    "ticker_not_explicit",
    "source_report_period_conflicts",
    "period_conflict",
)
_MISSING_MARKERS = (
    "disclosure_missing",
    "source_evidence_missing",
    "required_source_missing",
)
_RECONCILIATION_MARKERS = (
    "coverage_",
    "cardinality",
    "stale",
    "obsolete",
    "candidate_",
    "relation_review_rejected",
    "relation_rejected",
    "no_eligible",
    "no_candidates",
    "coverage_missing",
)
_ALLOWED_ACTIONS = {
    "graph_review_plan",
    "governance_scope_reconciliation",
    "company_scope_reconciliation",
    "role_date_reconciliation",
}


class PipelineError(ValueError):
    """Fail-closed pipeline input or state error."""


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def sha256_json(value: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _semantic(value: Any, *, drop_keys: frozenset[str] = frozenset()) -> Any:
    """Remove run-local paths and mutable workflow fields before hashing."""

    if isinstance(value, Mapping):
        return {
            str(key): _semantic(item, drop_keys=drop_keys)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
            if str(key) not in drop_keys
        }
    if isinstance(value, (list, tuple, set)):
        items = [_semantic(item, drop_keys=drop_keys) for item in value]
        return sorted(items, key=canonical_json) if isinstance(value, set) else items
    return value


def source_rule_fingerprint(company: Mapping[str, Any], queue_cases: Iterable[Mapping[str, Any]]) -> str:
    """Fingerprint immutable source evidence and rule inputs only."""

    source_fields = (
        "source_version_id", "source_sha256", "content_sha256", "parser_version",
        "normalizer_version", "chunker_version", "predicate", "reporting_period_end",
        "source_chunk_id", "source_chunk_sha256", "raw_line", "valid_from", "valid_to",
    )
    versions = []
    for version in company.get("source_versions") or []:
        versions.append({key: version.get(key) for key in source_fields if key in version})
    cases = []
    for case in queue_cases:
        cases.append({
            "case_key": case.get("case_key"),
            "policy_version": case.get("policy_version"),
            "source_snapshot": _semantic(
                case.get("source_snapshot") or {},
                drop_keys=frozenset({"proposal_files", "lifecycle", "is_active", "answer_acceptance"}),
            ),
            "candidate_source": [
                _semantic(item, drop_keys=frozenset({"review_status", "graph_eligible", "ineligibility_code"}))
                for item in case.get("candidate_snapshot") or []
            ],
        })
    return sha256_json({
        "policy_version": POLICY_VERSION,
        "ticker": company.get("ticker"),
        "source_versions": sorted(versions, key=canonical_json),
        "queue_cases": sorted(cases, key=canonical_json),
    })


def workflow_state_fingerprint(company: Mapping[str, Any], queue_cases: Iterable[Mapping[str, Any]]) -> str:
    """Fingerprint mutable DB/review state separately from source/rule state."""

    return sha256_json({
        "ticker": company.get("ticker"),
        "readiness": company.get("readiness") or {},
        "source_blockers": sorted(company.get("source_blockers") or []),
        "blocker_codes": sorted(company.get("blocker_codes") or []),
        "queue_state": sorted(({
            "case_key": case.get("case_key"),
            "queue_status": case.get("queue_status"),
            "current_db_state": case.get("current_db_state") or {},
            "registry_decision": case.get("registry_decision"),
        } for case in queue_cases), key=canonical_json),
    })


def _all_codes(company: Mapping[str, Any]) -> list[str]:
    codes = set(str(value) for value in company.get("blocker_codes") or [] if value)
    codes.update(str(value) for value in company.get("source_blockers") or [] if value)
    identity = company.get("identity") or {}
    codes.update(str(value) for value in identity.get("identity_blockers") or [] if value)
    return sorted(codes)


def classify_company(company: Mapping[str, Any], queue_cases: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Classify one company without treating proposals or counts as approval."""

    ticker = str(company.get("ticker") or "").upper()
    if not ticker:
        raise PipelineError("company is missing ticker")
    codes = _all_codes(company)
    lowered = [code.casefold() for code in codes]
    pending = sorted({code for code, text in zip(codes, lowered) if any(marker in text for marker in _PENDING_MARKERS)})
    conflicts = sorted({code for code, text in zip(codes, lowered) if any(marker in text for marker in _CONFLICT_MARKERS)})
    missing = sorted({code for code, text in zip(codes, lowered) if any(marker in text for marker in _MISSING_MARKERS)})
    reconciliation = sorted({
        code for code, text in zip(codes, lowered)
        if any(marker in text for marker in _RECONCILIATION_MARKERS)
    })
    readiness = company.get("readiness") or {}
    candidate_counts = company.get("candidate_counts") or {}
    graph_eligible_count = int(
        readiness.get("graph_eligible")
        or readiness.get("graph_eligible_candidate_count")
        or candidate_counts.get("graph_eligible")
        or 0
    )
    active_relation_count = int(readiness.get("active_release_relation_count") or 0)
    if readiness.get("all_company_ready"):
        status = STATUS_ALREADY_PUBLISHED if active_relation_count else STATUS_ELIGIBLE_UNPUBLISHED
    elif conflicts:
        status = STATUS_SOURCE_CONFLICT
    elif missing:
        status = STATUS_SOURCE_MISSING
    elif reconciliation:
        status = STATUS_RECONCILIATION
    else:
        status = STATUS_WORKFLOW_PENDING
    queue_cases = list(queue_cases)
    return {
        "ticker": ticker,
        "status": status,
        "pending_review_codes": pending,
        "evidence_blocker_codes": sorted(set(conflicts + missing)),
        "reconciliation_codes": reconciliation,
        "all_blocker_codes": codes,
        "queue_case_count": len(queue_cases),
        "queue_actionable_case_count": sum(bool(case.get("actionable")) for case in queue_cases),
        "readiness": {
            "all_company_ready": bool(readiness.get("all_company_ready")),
            "all_source_versions_ready": bool(readiness.get("all_source_versions_ready")),
            "has_some_eligible_relations": bool(readiness.get("has_some_eligible_relations")),
            "active_release_relation_count": active_relation_count,
            "graph_eligible_candidate_count": graph_eligible_count,
        },
        "candidate_level": {
            "has_some_eligible_relations": bool(readiness.get("has_some_eligible_relations")),
            "active_release_relation_count": active_relation_count,
            "graph_eligible_candidate_count": graph_eligible_count,
        },
        "source_rule_fingerprint": source_rule_fingerprint(company, queue_cases),
        "workflow_state_fingerprint": workflow_state_fingerprint(company, queue_cases),
    }


def build_company_states(readiness: Mapping[str, Any], queue: Mapping[str, Any], previous: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    if readiness.get("schema") and queue.get("corpus_id") and readiness.get("corpus_id") != queue.get("corpus_id"):
        raise PipelineError("readiness and queue corpus scope mismatch")
    if readiness.get("tenant_key") and queue.get("tenant_key") and readiness.get("tenant_key") != queue.get("tenant_key"):
        raise PipelineError("readiness and queue tenant scope mismatch")
    companies = list(readiness.get("companies") or [])
    if len(companies) != EXPECTED_TICKER_COUNT:
        raise PipelineError(f"expected {EXPECTED_TICKER_COUNT} companies, found {len(companies)}")
    tickers = [str(company.get("ticker") or "").upper() for company in companies]
    if any(not ticker for ticker in tickers) or len(set(tickers)) != len(tickers):
        raise PipelineError("company inventory must have 401 unique tickers")
    by_ticker: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for case in queue.get("cases") or []:
        ticker = str(case.get("ticker") or "").upper()
        if not ticker:
            raise PipelineError("queue case is missing ticker")
        by_ticker[ticker].append(case)
    orphan_tickers = sorted(set(by_ticker) - set(tickers))
    if orphan_tickers:
        raise PipelineError(f"queue contains ticker outside inventory: {orphan_tickers[0]}")
    queue_scope = queue.get("ticker_count")
    if queue_scope is None:
        queue_scope = (queue.get("scope") or {}).get("ticker_count")
    if queue_scope is not None and int(queue_scope) != EXPECTED_TICKER_COUNT:
        raise PipelineError("queue scope does not contain 401 tickers")
    previous_by_ticker = {
        str(item.get("ticker") or "").upper(): item
        for item in (previous or {}).get("companies") or []
    }
    states: list[dict[str, Any]] = []
    for company in sorted(companies, key=lambda item: str(item.get("ticker") or "")):
        ticker = str(company.get("ticker") or "").upper()
        try:
            state = classify_company(company, by_ticker.get(ticker, []))
            prior = previous_by_ticker.get(ticker)
            if prior and prior.get("source_rule_fingerprint") == state["source_rule_fingerprint"]:
                state["resume"] = {
                    "skipped_unchanged_source_rule": True,
                    "previous_status": prior.get("status"),
                    "previous_workflow_state_fingerprint": prior.get("workflow_state_fingerprint"),
                }
            else:
                state["resume"] = {"skipped_unchanged_source_rule": False}
        except Exception as exc:
            state = {
                "ticker": ticker,
                "status": STATUS_FAILED,
                "error": type(exc).__name__,
                "error_message": str(exc)[:240],
                "resume": {"skipped_unchanged_source_rule": False},
            }
        states.append(state)
    return states


def _write_journal(path: Path, journal: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary)
    try:
        with open(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(journal, ensure_ascii=False, indent=2, sort_keys=True, default=str) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def action_fingerprint(action: Mapping[str, Any]) -> str:
    """Hash reviewed action inputs, never a run-local path or timestamp."""

    return sha256_json({
        "policy_version": POLICY_VERSION,
        "action": _semantic(action, drop_keys=frozenset({
            "path", "resolved_path", "artifact_dir", "resolved_artifact_dir", "reconciliation_dir",
        })),
    })


def source_inventory_fingerprint(readiness: Mapping[str, Any]) -> str:
    """Stable input for the expensive local proposal stage."""

    companies = []
    for company in readiness.get("companies") or []:
        companies.append({
            "ticker": company.get("ticker"),
            "source_versions": _semantic(company.get("source_versions") or {}, drop_keys=frozenset({"proposal_files"})),
        })
    return sha256_json({
        "policy_version": POLICY_VERSION,
        "corpus_id": readiness.get("corpus_id"),
        "tenant_key": readiness.get("tenant_key"),
        "companies": sorted(companies, key=canonical_json),
    })


def _journal_for(path: Path, *, corpus_id: str, tenant_key: str) -> dict[str, Any]:
    return {
        "schema": "ai-knowledge-r3-all-company-pipeline-journal/v1",
        "policy_version": POLICY_VERSION,
        "corpus_id": corpus_id,
        "tenant_key": tenant_key,
        "stages": {},
        "actions": {},
    }


def load_journal(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PipelineError(f"invalid pipeline journal: {path}") from exc
    if value.get("schema") != "ai-knowledge-r3-all-company-pipeline-journal/v1":
        raise PipelineError("wrong pipeline journal schema")
    return value


def action_can_resume(
    action: Mapping[str, Any],
    journal: Mapping[str, Any],
    current_states: Mapping[str, Mapping[str, Any]],
) -> bool:
    """Only reuse a successful action when live workflow state is unchanged."""

    entry = (journal.get("actions") or {}).get(str(action.get("action_id")))
    if not isinstance(entry, Mapping) or entry.get("status") not in {"applied", "no_op"}:
        return False
    if (entry.get("action_fingerprint") or entry.get("fingerprint")) != action_fingerprint(action):
        return False
    post = entry.get("post_workflow_state_fingerprints") or {}
    scope = sorted(str(t).upper() for t in action.get("company_tickers") or [])
    return bool(scope) and all(
        ticker in post and ticker in current_states
        and current_states[ticker].get("workflow_state_fingerprint") == post[ticker]
        for ticker in scope
    )


def validate_action_preconditions(
    manifest: Mapping[str, Any], current_states: Mapping[str, Mapping[str, Any]],
    *, check_live_pre: bool = True,
) -> None:
    """Require a frozen exact pre-state and non-overlapping action scopes."""

    claimed: set[str] = set()
    for action in manifest.get("actions") or []:
        scope = {str(value).upper() for value in action.get("company_tickers") or []}
        if claimed & scope:
            raise PipelineError("reviewed actions have overlapping company scopes")
        claimed.update(scope)
        pre = action.get("pre_workflow_state_fingerprints")
        post = action.get("post_workflow_state_fingerprints")
        if not isinstance(pre, Mapping) or set(str(key).upper() for key in pre) != scope:
            raise PipelineError(f"action {action.get('action_id')} lacks exact pre-state fingerprints")
        if not isinstance(post, Mapping) or set(str(key).upper() for key in post) != scope:
            raise PipelineError(f"action {action.get('action_id')} lacks exact post-state fingerprints")
        if check_live_pre:
            for ticker in scope:
                state = current_states.get(ticker)
                if state is None or str(pre.get(ticker) or pre.get(ticker.lower()) or "") != str(state.get("workflow_state_fingerprint") or ""):
                    raise PipelineError(f"action {action.get('action_id')} pre-state fingerprint mismatch for {ticker}")


def _checkpoint(journal: dict[str, Any], path: Path, stage: str, *, status: str, fingerprint: str, **extra: Any) -> None:
    bucket = journal.setdefault("actions" if stage.startswith("action:") else "stages", {})
    entry = {
        "stage": stage,
        "status": status,
        "fingerprint": fingerprint,
        **extra,
    }
    if stage.startswith("action:"):
        entry["action_fingerprint"] = fingerprint
    bucket[stage.removeprefix("action:") if stage.startswith("action:") else stage] = entry
    _write_journal(path, journal)


def _materialize_proposals(output_dir: Path, plans: Iterable[Mapping[str, Any]], blockers: Iterable[Mapping[str, Any]]) -> tuple[Path, dict[str, Any]]:
    proposal_dir = output_dir / "generated_proposals"
    drafts_dir = proposal_dir / "drafts"
    blockers_dir = proposal_dir / "blockers"
    drafts_dir.mkdir(parents=True, exist_ok=True)
    blockers_dir.mkdir(parents=True, exist_ok=True)
    plan_count = 0
    blocker_count = 0
    for plan in plans:
        sources = plan.get("sources") or []
        version_id = str(sources[0].get("version_id", "unknown")) if sources else "unknown"
        ticker = str(plan.get("plan_id", "unknown")).split("-")[4] if "-" in str(plan.get("plan_id", "")) else "unknown"
        filename = f"{ticker}_{version_id.removeprefix('sha256:')}.json"
        (drafts_dir / filename).write_text(json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        plan_count += 1
    for blocker in blockers:
        ticker = str(blocker.get("ticker") or "unknown")
        version_id = str(blocker.get("version_id") or "unknown")
        filename = f"{ticker}_{version_id.removeprefix('sha256:')}.json"
        (blockers_dir / filename).write_text(json.dumps(blocker, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        blocker_count += 1
    return proposal_dir, {"plan_count": plan_count, "blocker_count": blocker_count, "directory_sha256": _directory_sha256(proposal_dir)}


def _proposal_stage(
    *, output_dir: Path, readiness: Mapping[str, Any], previous_journal: Mapping[str, Any],
    alias: str, corpus_id: str,
) -> tuple[Path, dict[str, Any]]:
    """Run the local proposer once, or reuse an exact content-addressed result."""

    input_fp = source_inventory_fingerprint(readiness)
    prior = (previous_journal.get("stages") or {}).get("proposal") or {}
    prior_dir = Path(str(prior.get("proposal_dir") or "")) if prior.get("proposal_dir") else None
    if (
        prior.get("status") == "completed"
        and prior.get("input_fingerprint") == input_fp
        and prior_dir is not None
        and prior_dir.is_dir()
        and _directory_sha256(prior_dir) == prior.get("output_fingerprint")
    ):
        return prior_dir, {
            "mode": "reused",
            "input_fingerprint": input_fp,
            "directory_sha256": prior.get("output_fingerprint"),
        }
    from propose_r3_source_reviews import _load_read_only_inputs, build_proposals

    inputs = _load_read_only_inputs(alias, corpus_id, None)
    plans, blockers = build_proposals(inputs)
    proposal_dir, info = _materialize_proposals(output_dir, plans, blockers)
    info.update({"mode": "generated", "input_fingerprint": input_fp, "proposal_dir": str(proposal_dir)})
    return proposal_dir, info


def _immutable_release_fingerprint(manifest: Mapping[str, Any]) -> str:
    return sha256_json(_semantic(manifest, drop_keys=frozenset({"status", "chat_serving_enabled"})))


def _selection_fingerprint(manifest: Mapping[str, Any]) -> str:
    return sha256_json({
        "candidate_ids": manifest.get("selection", {}).get("candidate_ids", []),
        "coverage_ids": manifest.get("selection", {}).get("coverage_ids", []),
        "tickers": manifest.get("selection", {}).get("tickers", []),
        "source_snapshot": manifest.get("source_snapshot", {}),
    })


def load_publish_preview(selection: Mapping[str, Any]) -> dict[str, Any] | None:
    """Load the existing management-command preview without requiring a script."""

    preview_path = selection.get("preview_path")
    if not preview_path:
        return None
    path = _safe_path(preview_path)
    if _file_sha256(path) != str(selection.get("preview_sha256") or ""):
        raise PipelineError("publish preview file hash mismatch")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PipelineError("publish preview file is not valid JSON") from exc
    manifest = payload.get("manifest") if isinstance(payload, Mapping) else None
    if not isinstance(manifest, Mapping) or manifest.get("schema") != "ai-knowledge-graph-release-manifest/v1":
        raise PipelineError("publish preview lacks an exact graph release manifest")
    return dict(manifest)


def _action_post_state_fingerprints(journal: dict[str, Any], journal_path: Path, states: Iterable[Mapping[str, Any]]) -> None:
    current = {str(state.get("ticker")): state.get("workflow_state_fingerprint") for state in states}
    for entry in (journal.get("actions") or {}).values():
        if isinstance(entry, dict) and entry.get("status") in {"applied", "no_op"}:
            scope = (entry.get("result") or {}).get("action", {}).get("company_tickers") or entry.get("company_tickers") or []
            if not scope:
                scope = entry.get("pre_workflow_state_fingerprints", {}).keys()
            entry["post_workflow_state_fingerprints"] = {str(ticker): current[str(ticker)] for ticker in scope if str(ticker) in current}
    _write_journal(journal_path, journal)


def verify_action_postconditions(
    manifest: Mapping[str, Any], results: list[dict[str, Any]],
    journal: dict[str, Any], journal_path: Path,
    states: Iterable[Mapping[str, Any]],
) -> list[str]:
    """Compare the approved post-state, then persist it only on an exact match."""

    current = {str(state.get("ticker")).upper(): state.get("workflow_state_fingerprint") for state in states}
    actions = {str(action.get("action_id")): action for action in manifest.get("actions") or []}
    failures: list[str] = []
    for result in results:
        action_id = str(result.get("action_id"))
        action = actions.get(action_id)
        if not action or result.get("status") not in {"applied", "no_op", "skipped_unchanged_live_state"}:
            continue
        scope = {str(value).upper() for value in action.get("company_tickers") or []}
        expected = {str(key).upper(): str(value) for key, value in (action.get("post_workflow_state_fingerprints") or {}).items()}
        observed = {ticker: str(current.get(ticker) or "") for ticker in scope}
        if expected != observed:
            failures.append(action_id)
            result["status"] = "failed"
            result["error"] = "post_state_fingerprint_mismatch"
            result["database_write_performed"] = result.get("database_write_performed") is True
            entry = (journal.get("actions") or {}).get(action_id)
            if isinstance(entry, dict):
                entry["status"] = "failed"
                entry["post_state_mismatch"] = {"expected": expected, "observed": observed}
        else:
            entry = (journal.get("actions") or {}).get(action_id)
            if isinstance(entry, dict):
                entry["post_workflow_state_fingerprints"] = observed
    _write_journal(journal_path, journal)
    return failures


def activate_verified_release(
    *, alias: str, release_id: str, tenant_key: str, corpus_id: str,
    tickers: Iterable[str], expected_preview: Any, replace_active: bool,
) -> Any:
    """Activate only while all candidate/coverage rows for the selection are locked."""

    from django.db import transaction
    from ai_knowledge.application.graph_release import build_graph_release
    from ai_knowledge.models import (
        AcceptanceStatus, GraphCompletenessStatus, GraphReviewStatus,
        KnowledgeDocumentVersion, KnowledgeEntity, KnowledgeRelationCandidate, KnowledgeRelationSetCoverage,
    )

    expected_ids = tuple(expected_preview.candidate_ids)
    expected_coverage_ids = tuple(expected_preview.coverage_ids)
    normalized_tickers = tuple(sorted({str(value).upper().strip() for value in tickers if str(value).strip()}))
    with transaction.atomic(using=alias):
        eligible = KnowledgeRelationCandidate.objects.using(alias).filter(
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
        ).select_for_update().order_by(
            "reporting_period_end", "predicate", "object__canonical_name", "id"
        )
        locked = list(eligible)
        if tuple(str(row.id) for row in locked) != expected_ids:
            raise PipelineError("eligible candidate selection changed before activation")
        list(KnowledgeDocumentVersion.objects.using(alias).filter(
            id__in={row.source_version_id for row in locked}
        ).select_for_update())
        list(KnowledgeEntity.objects.using(alias).filter(
            id__in={entity_id for row in locked for entity_id in (row.subject_id, row.object_id)}
        ).select_for_update())
        subject_ids = {row.subject_id for row in locked}
        predicates = {row.predicate for row in locked}
        periods = {row.reporting_period_end for row in locked}
        list(KnowledgeRelationSetCoverage.objects.using(alias).filter(
            tenant_key=tenant_key,
            corpus_id=corpus_id,
            subject_id__in=subject_ids,
            predicate__in=predicates,
            reporting_period_end__in=periods,
            review_status=GraphReviewStatus.ACCEPTED,
            completeness_status=GraphCompletenessStatus.COMPLETE,
        ).select_for_update())
        current_preview = build_graph_release(
            database_alias=alias,
            release_id=release_id,
            tenant_key=tenant_key,
            corpus_id=corpus_id,
            tickers=normalized_tickers,
            activate=False,
        )
        if tuple(current_preview.candidate_ids) != expected_ids or tuple(current_preview.coverage_ids) != expected_coverage_ids:
            raise PipelineError("release candidate or coverage selection changed before activation")
        if _immutable_release_fingerprint(current_preview.manifest) != _immutable_release_fingerprint(expected_preview.manifest):
            raise PipelineError("release source selection changed before activation")
        activated = build_graph_release(
            database_alias=alias,
            release_id=release_id,
            tenant_key=tenant_key,
            corpus_id=corpus_id,
            tickers=normalized_tickers,
            activate=True,
            replace_active=replace_active,
        )
        if tuple(activated.candidate_ids) != expected_ids or tuple(activated.coverage_ids) != expected_coverage_ids:
            raise PipelineError("activated release selection differs from the locked preview")
        if _immutable_release_fingerprint(activated.manifest) != _immutable_release_fingerprint(expected_preview.manifest):
            raise PipelineError("activated release source snapshot differs from the locked preview")
        return activated


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _directory_sha256(path: Path) -> str:
    if not path.is_dir():
        raise PipelineError(f"artifact directory does not exist: {path}")
    digest = hashlib.sha256()
    for child in sorted((item for item in path.rglob("*") if item.is_file()), key=lambda item: item.relative_to(path).as_posix()):
        digest.update(child.relative_to(path).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(child.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _safe_path(value: Any, *, must_exist: bool = True) -> Path:
    raw = str(value or "")
    if not raw:
        raise PipelineError("manifest path is empty")
    path = Path(raw)
    if not path.is_absolute():
        path = REPO_ROOT / path
    path = path.resolve()
    try:
        path.relative_to(REPO_ROOT.resolve())
    except ValueError as exc:
        raise PipelineError(f"manifest path escapes repository: {path}") from exc
    if must_exist and not path.exists():
        raise PipelineError(f"manifest path does not exist: {path}")
    return path


def _manifest_sha256(payload: Mapping[str, Any]) -> str:
    unsigned = {key: value for key, value in payload.items() if key != "manifest_sha256"}
    return hashlib.sha256(canonical_json(unsigned).encode("utf-8")).hexdigest()


def _discovered_action_tickers(action: Mapping[str, Any], kind: str, target: Path | None) -> set[str]:
    """Read only explicit ticker fields from reviewed artifacts when present."""

    found: set[str] = set()
    paths = [target] if target and target.is_file() else []
    if target and target.is_dir():
        paths = sorted(target.rglob("*.json"))
    for path in paths:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        values: list[Any] = []
        if isinstance(value, Mapping):
            values.extend([value.get("ticker"), value.get("company_ticker"), value.get("issuer_ticker")])
            if kind == "graph_review_plan":
                for source in value.get("sources") or []:
                    values.extend([source.get("ticker"), source.get("company_ticker"), source.get("issuer_ticker")])
            for record in value.get("records") or []:
                if isinstance(record, Mapping):
                    values.append(record.get("ticker"))
            for record in value.get("plans") or []:
                if isinstance(record, Mapping):
                    values.extend([record.get("ticker"), record.get("company_ticker"), record.get("issuer_ticker")])
        for value in values:
            ticker = str(value or "").strip().upper()
            if ticker:
                found.add(ticker)
    return found


def load_reviewed_manifest(path: Path, *, corpus_id: str, tenant_key: str) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PipelineError(f"invalid reviewed mutation manifest: {path}") from exc
    if payload.get("schema") != MANIFEST_SCHEMA:
        raise PipelineError("wrong reviewed mutation manifest schema")
    if payload.get("manifest_sha256") != _manifest_sha256(payload):
        raise PipelineError("reviewed mutation manifest self-hash mismatch")
    if payload.get("corpus_id") != corpus_id or payload.get("tenant_key") != tenant_key:
        raise PipelineError("reviewed mutation manifest scope mismatch")
    if not payload.get("reviewer_id") or not payload.get("approval_id"):
        raise PipelineError("reviewed mutation manifest lacks reviewer approval identity")
    publish = payload.get("publish")
    if publish is not None:
        if not isinstance(publish, Mapping) or publish.get("approved") is not True or not publish.get("release_id"):
            raise PipelineError("reviewed publish section is not approved or lacks release_id")
        selection = publish.get("selection")
        if not isinstance(selection, Mapping):
            raise PipelineError("reviewed publish section lacks selection")
        if selection.get("preview_path"):
            preview_path = _safe_path(selection.get("preview_path"))
            if _file_sha256(preview_path) != str(selection.get("preview_sha256") or ""):
                raise PipelineError("publish preview file hash mismatch")
        elif not selection.get("selection_fingerprint"):
            raise PipelineError("publish selection needs preview_path or selection_fingerprint")
    actions = payload.get("actions")
    if not isinstance(actions, list):
        raise PipelineError("reviewed mutation manifest actions must be a list")
    seen: set[str] = set()
    checked: list[dict[str, Any]] = []
    for action in actions:
        target: Path | None = None
        action_id = str(action.get("action_id") or "")
        kind = str(action.get("kind") or "")
        if not action_id or action_id in seen:
            raise PipelineError("reviewed mutation manifest has missing or duplicate action_id")
        if kind not in _ALLOWED_ACTIONS:
            raise PipelineError(f"unsupported or unreviewed action kind: {kind}")
        if action.get("reviewed") is not True or action.get("approved") is not True:
            raise PipelineError(f"action is not independently reviewed and approved: {action_id}")
        tickers = sorted({str(value).upper().strip() for value in action.get("company_tickers") or [] if str(value).strip()})
        if not tickers:
            raise PipelineError(f"action has no company scope: {action_id}")
        if "path" in action:
            target = _safe_path(action["path"])
            if _file_sha256(target) != str(action.get("sha256")):
                raise PipelineError(f"reviewed action file hash mismatch: {action_id}")
            if kind == "graph_review_plan":
                try:
                    plan = json.loads(target.read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise PipelineError(f"invalid graph review plan: {target}") from exc
                if plan.get("schema") != "ai-knowledge-graph-review-plan/v1":
                    raise PipelineError(f"action is not an exact graph review plan: {action_id}")
        elif kind in {"graph_review_plan", "company_scope_reconciliation", "role_date_reconciliation"}:
            raise PipelineError(f"reviewed action requires a file path: {action_id}")
        if kind == "governance_scope_reconciliation":
            reconciliation_dir = _safe_path(action.get("reconciliation_dir"))
            if not reconciliation_dir.is_dir():
                raise PipelineError(f"reconciliation directory is not a directory: {action_id}")
            if _directory_sha256(reconciliation_dir) != str(action.get("reconciliation_dir_sha256")):
                raise PipelineError(f"reconciliation directory hash mismatch: {action_id}")
            if not action.get("target_set"):
                raise PipelineError(f"governance action lacks explicit target_set: {action_id}")
        artifact_dir = action.get("artifact_dir")
        if artifact_dir:
            artifact_path = _safe_path(artifact_dir)
            if _directory_sha256(artifact_path) != str(action.get("artifact_dir_sha256")):
                raise PipelineError(f"review artifact directory hash mismatch: {action_id}")
        elif kind in {"graph_review_plan", "governance_scope_reconciliation"}:
            raise PipelineError(f"reviewed action requires a hashed artifact directory: {action_id}")
        discovered = _discovered_action_tickers(action, kind, target if "target" in locals() else None)
        if discovered and discovered != set(tickers):
            raise PipelineError(f"reviewed action company scope mismatch: {action_id}")
        for field in ("pre_workflow_state_fingerprints", "post_workflow_state_fingerprints"):
            if field in action and not isinstance(action[field], Mapping):
                raise PipelineError(f"reviewed action {field} must be an object: {action_id}")
        seen.add(action_id)
        checked.append({**action, "company_tickers": tickers, "resolved_path": str(_safe_path(action.get("path"), must_exist=False)) if action.get("path") else None, "resolved_artifact_dir": str(_safe_path(artifact_dir)) if artifact_dir else None})
    return {**payload, "actions": checked}


def validate_reviewed_action_scopes(manifest: Mapping[str, Any], *, alias: str) -> None:
    """Resolve every reviewed artifact to its actual issuer scope before apply."""

    from ai_knowledge.models import KnowledgeDocumentVersion

    for action in manifest.get("actions") or []:
        declared = {str(value).upper() for value in action.get("company_tickers") or []}
        kind = str(action.get("kind"))
        discovered: set[str] = set()
        target = Path(str(action.get("resolved_path"))) if action.get("resolved_path") else None
        if kind == "graph_review_plan":
            plan = json.loads(target.read_text(encoding="utf-8"))
            version_ids = [str(source.get("version_id")) for source in plan.get("sources") or []]
            discovered = {
                str(ticker).upper() for ticker in KnowledgeDocumentVersion.objects.using(alias)
                .filter(version_id__in=version_ids)
                .values_list("document__ticker", flat=True)
            }
        else:
            discovered = _discovered_action_tickers(action, kind, target)
        if not discovered or discovered != declared:
            raise PipelineError(f"reviewed action artifact scope cannot be exactly verified: {action.get('action_id')}")


def _local_db_guard(alias: str) -> None:
    from django.db import connections

    settings = connections[alias].settings_dict
    actual = {key: str(settings.get(key) or "") for key in ("HOST", "PORT", "NAME")}
    expected = {"HOST": EXPECTED_DB_HOST, "PORT": EXPECTED_DB_PORT, "NAME": EXPECTED_DB_NAME}
    if actual != expected:
        raise PipelineError(f"refusing non-evaluation database: {actual!r}")


def _execute_action(action: Mapping[str, Any], *, alias: str, corpus_id: str, tenant_key: str) -> dict[str, Any]:
    from django.core.management import call_command

    kind = str(action["kind"])
    output = StringIO()
    common = {"stdout": output, "stderr": output}
    if kind == "graph_review_plan":
        call_command("apply_graph_review_plan", plan=Path(action["resolved_path"]), artifact_dir=Path(action["resolved_artifact_dir"]), apply=True, **common)
    elif kind == "governance_scope_reconciliation":
        call_command(
            "apply_r3_governance_scope_reconciliation",
            target_set=str(action["target_set"]),
            reconciliation_dir=_safe_path(action["reconciliation_dir"]),
            artifact_dir=Path(action["resolved_artifact_dir"]),
            apply=True,
            **common,
        )
    elif kind == "company_scope_reconciliation":
        call_command("apply_r3_company_scope_reconciliation", reconciliation_file=Path(action["resolved_path"]), apply=True, **common)
    elif kind == "role_date_reconciliation":
        call_command(
            "reconcile_graph_role_dates",
            corpus_id=corpus_id,
            tenant_key=tenant_key,
            plan=Path(action["resolved_path"]),
            apply=True,
            actor_id=str(action["actor_id"]),
            reason=str(action["reason"]),
            **common,
        )
    else:  # pragma: no cover - load_reviewed_manifest rejects this
        raise PipelineError(f"unsupported action: {kind}")
    rendered = output.getvalue()
    parsed: Mapping[str, Any] = {}
    try:
        candidate = json.loads(rendered)
        if isinstance(candidate, Mapping):
            parsed = candidate
    except json.JSONDecodeError:
        raise PipelineError(f"reviewed action returned unstructured result: {action.get('action_id')}")
    if not parsed:
        raise PipelineError(f"reviewed action returned empty result: {action.get('action_id')}")
    written = bool(
        int(parsed.get("applied") or 0)
        or int(parsed.get("appended_corrections") or 0)
        or parsed.get("db_write_performed") is True
        or int(parsed.get("applied_groups") or 0)
    )
    return {
        "action_id": action["action_id"],
        "kind": kind,
        "status": "applied" if written else "no_op",
        "database_write_performed": written,
        "command_result": parsed,
        "output": rendered[-2000:],
    }


def execute_reviewed_actions(
    manifest: Mapping[str, Any],
    *, alias: str, corpus_id: str, tenant_key: str,
    journal: dict[str, Any], journal_path: Path,
    current_states: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Apply each independently reviewed action in isolation."""

    _local_db_guard(alias)
    # Validate scope/fingerprint shape for the batch first. Live pre-state is
    # checked per action only when that action is going to execute; a
    # previously applied action must be compared against its approved post
    # state instead.
    validate_action_preconditions(manifest, current_states, check_live_pre=False)
    results = []
    for action in manifest.get("actions") or []:
        action_id = str(action.get("action_id"))
        if action_can_resume(action, journal, current_states):
            result = {
                "action_id": action_id,
                "kind": action.get("kind"),
                "status": "skipped_unchanged_live_state",
                "database_write_performed": False,
            }
            results.append(result)
            journal.setdefault("resume_events", []).append({
                "action_id": action_id,
                "action_fingerprint": action_fingerprint(action),
                "status": result["status"],
            })
            _write_journal(journal_path, journal)
            continue
        validate_action_preconditions({"actions": [action]}, current_states, check_live_pre=True)
        action_fp = action_fingerprint(action)
        _checkpoint(
            journal, journal_path, f"action:{action_id}", status="running",
            fingerprint=action_fp, action_id=action_id,
            company_tickers=sorted(str(t).upper() for t in action.get("company_tickers") or []),
            pre_workflow_state_fingerprints={ticker: current_states[ticker].get("workflow_state_fingerprint") for ticker in action.get("company_tickers") or [] if ticker in current_states},
        )
        try:
            result = _execute_action(action, alias=alias, corpus_id=corpus_id, tenant_key=tenant_key)
            results.append(result)
            _checkpoint(
                journal, journal_path, f"action:{action_id}", status=result["status"],
                fingerprint=action_fp, action_id=action_id, result=result,
                company_tickers=sorted(str(t).upper() for t in action.get("company_tickers") or []),
                pre_workflow_state_fingerprints={ticker: current_states[ticker].get("workflow_state_fingerprint") for ticker in action.get("company_tickers") or [] if ticker in current_states},
            )
        except Exception as exc:
            result = {
                "action_id": action_id,
                "kind": action.get("kind"),
                "status": "failed",
                "database_write_performed": False,
                "error": type(exc).__name__,
                "error_message": str(exc)[:240],
            }
            results.append(result)
            _checkpoint(journal, journal_path, f"action:{action_id}", status="failed", fingerprint=action_fp, action_id=action_id, result=result)
    return results


def markdown_report(payload: Mapping[str, Any]) -> str:
    summary = payload["summary"]
    lines = [
        "# R3 all-company pipeline",
        "",
        f"- Mode: `{payload['mode']}`",
        f"- Corpus: `{payload['corpus_id']}`",
        f"- Scope: `{summary['company_count']}/401` companies",
        f"- Status: `{payload['status']}`",
        "",
        "| Status | Companies |",
        "|---|---:|",
    ]
    for status, count in sorted(summary["status_counts"].items()):
        lines.append(f"| `{status}` | {count} |")
    lines.extend([
        "",
        "## Publication axis (independent of completeness)",
        "",
        f"- Candidate-eligible tickers: `{summary.get('candidate_eligible_ticker_count', 0)}`",
        f"- Candidate-eligible but unpublished tickers: `{summary.get('candidate_eligible_unpublished_count', 0)}`",
        f"- Tickers with active published relations: `{summary.get('candidate_already_published_ticker_count', 0)}`",
        f"- Partially eligible tickers: `{summary.get('partially_eligible_ticker_count', 0)}`",
        f"- Fully complete/unpublished: `{summary.get('complete_eligible_unpublished_count', 0)}`; fully complete/published: `{summary.get('complete_already_published_count', 0)}`",
    ])
    lines.extend([
        "",
        "| Ticker | Status | Pending review | Evidence blockers | Reconciliation | Resume skip |",
        "|---|---|---:|---:|---:|---|",
    ])
    for company in payload.get("companies") or []:
        lines.append(
            f"| {company['ticker']} | `{company['status']}` | {len(company.get('pending_review_codes', []))} | "
            f"{len(company.get('evidence_blocker_codes', []))} | {len(company.get('reconciliation_codes', []))} | "
            f"{'yes' if company.get('resume', {}).get('skipped_unchanged_source_rule') else 'no'} |"
        )
    lines.extend([
        "",
        "## Safety",
        "",
        "- Proposal drafts and cardinality matches never become approvals.",
        "- Unreviewed sources remain pending; source evidence conflicts remain blocked.",
        "- Database writes and release activation require separate explicit flags and a reviewed hash-pinned manifest.",
        "- B.AI, external models, and external services are not used.",
    ])
    return "\n".join(lines) + "\n"


def build_pipeline_payload(*, readiness: Mapping[str, Any], queue: Mapping[str, Any], previous: Mapping[str, Any] | None = None, mode: str = "dry_run", manifest: Mapping[str, Any] | None = None) -> dict[str, Any]:
    states = build_company_states(readiness, queue, previous)
    counts = Counter(state["status"] for state in states)
    complete_eligible = counts.get(STATUS_ELIGIBLE_UNPUBLISHED, 0)
    complete_already = counts.get(STATUS_ALREADY_PUBLISHED, 0)
    any_eligible = sum(bool(state.get("candidate_level", {}).get("has_some_eligible_relations")) for state in states)
    any_published = sum(bool(state.get("candidate_level", {}).get("active_release_relation_count")) for state in states)
    partial_eligible = sum(
        bool(state.get("candidate_level", {}).get("has_some_eligible_relations"))
        and state["status"] not in {STATUS_ELIGIBLE_UNPUBLISHED, STATUS_ALREADY_PUBLISHED}
        for state in states
    )
    already = any_published
    eligible_unpublished = sum(
        bool(state.get("candidate_level", {}).get("has_some_eligible_relations"))
        and not bool(state.get("candidate_level", {}).get("active_release_relation_count"))
        for state in states
    )
    eligible = eligible_unpublished
    active_relation_total = sum(int(state.get("candidate_level", {}).get("active_release_relation_count") or 0) for state in states)
    eligible_relation_total = int((readiness.get("summary") or {}).get("graph_eligible_candidate_count") or 0)
    pending = counts.get(STATUS_WORKFLOW_PENDING, 0)
    blocked = sum(counts.get(status, 0) for status in (STATUS_SOURCE_MISSING, STATUS_SOURCE_CONFLICT, STATUS_RECONCILIATION, STATUS_FAILED))
    status = "all_401_not_ready" if len(states) != EXPECTED_TICKER_COUNT or blocked or pending else "partial_or_all_eligible"
    return {
        "schema": SCHEMA,
        "policy_version": POLICY_VERSION,
        "mode": mode,
        "status": status,
        "corpus_id": readiness.get("corpus_id"),
        "tenant_key": readiness.get("tenant_key"),
        "summary": {
            "company_count": len(states),
            "status_counts": dict(sorted(counts.items())),
            "eligible_unpublished_count": eligible,
            "already_published_count": already,
            "candidate_eligible_ticker_count": any_eligible,
            "candidate_eligible_unpublished_count": eligible_unpublished,
            "candidate_already_published_ticker_count": any_published,
            "partially_eligible_ticker_count": partial_eligible,
            "complete_eligible_unpublished_count": complete_eligible,
            "complete_already_published_count": complete_already,
            "all_company_ready_count": complete_eligible + complete_already,
            "workflow_pending_count": pending,
            "evidence_or_reconciliation_blocked_count": blocked,
            "publishable_ticker_count": len({
                state["ticker"] for state in states
                if state.get("candidate_level", {}).get("has_some_eligible_relations")
                or state.get("candidate_level", {}).get("active_release_relation_count")
            }),
            "candidate_eligible_relation_count": int((readiness.get("summary") or {}).get("graph_eligible_candidate_count") or 0),
            "active_release_relation_count": active_relation_total,
            "candidate_eligible_unpublished_relation_count": max(
                0,
                eligible_relation_total - active_relation_total,
            ),
            "all_401_ready": len(states) == EXPECTED_TICKER_COUNT and not pending and not blocked,
            "automatic_approvals": 0,
        },
        "inputs": {
            "readiness_schema": readiness.get("schema"),
            "queue_schema": queue.get("schema"),
            "queue_policy_version": queue.get("policy_version"),
            "proposal_inputs_are_approval": False,
            "manifest_supplied": manifest is not None,
        },
        "companies": states,
        "mutation": {
            "apply_requested": mode == "apply",
            "publish_requested": mode == "publish",
            "manifest_approval_required": mode in {"apply", "publish"},
            "database_writes_performed": False,
            "release_activation_performed": False,
        },
        "safety": {
            "database_writes": False,
            "automatic_approvals": False,
            "automatic_deletes": False,
            "canonical_entity_overwrites": False,
            "external_models": False,
            "external_services": False,
        },
    }


def _write_outputs(output_dir: Path, payload: Mapping[str, Any]) -> tuple[Path, Path]:
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "pipeline.json"
    markdown_path = output_dir / "pipeline.md"
    if json_path.exists() or markdown_path.exists():
        raise PipelineError(f"refusing to overwrite pipeline output: {output_dir}")
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8", newline="\n")
    markdown_path.write_text(markdown_report(payload), encoding="utf-8", newline="\n")
    return json_path, markdown_path


def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settings-module", default=DEFAULT_SETTINGS)
    parser.add_argument("--database-alias", default="knowledge")
    parser.add_argument("--corpus-id", default=DEFAULT_CORPUS_ID)
    parser.add_argument("--tenant-key", default="public")
    parser.add_argument("--proposal-dir", type=Path, default=DEFAULT_PROPOSAL_DIR)
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--audit-input", type=Path, action="append", default=[])
    parser.add_argument("--resume-from", type=Path)
    parser.add_argument("--reviewed-manifest", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--confirm-apply", action="store_true")
    parser.add_argument("--confirm-publish", action="store_true")
    return parser.parse_args(argv)


def main(argv: Iterable[str] | None = None) -> int:
    args = parse_args(argv)
    if args.apply and args.publish:
        raise PipelineError("--apply and --publish are separate invocations")
    if args.publish and not (args.confirm_publish and args.reviewed_manifest):
        raise PipelineError("--publish requires --confirm-publish and --reviewed-manifest")
    if args.apply and not (args.confirm_apply and args.reviewed_manifest):
        raise PipelineError("--apply requires --confirm-apply and --reviewed-manifest")
    os.environ["DJANGO_SETTINGS_MODULE"] = args.settings_module
    import django

    django.setup()
    from ai_knowledge.db_router import knowledge_database_alias
    from audit_r3_publish_readiness import _select_payload
    from build_r3_review_queue import build_queue

    alias = args.database_alias
    if alias != knowledge_database_alias():
        raise PipelineError(f"unsupported database alias for guarded pipeline: {alias}")
    _local_db_guard(alias)
    # Validate the operator manifest before creating any journal, proposal, or
    # report output. Invalid reviewed input must be a zero-mutation failure.
    manifest = load_reviewed_manifest(args.reviewed_manifest.resolve(), corpus_id=args.corpus_id, tenant_key=args.tenant_key) if args.reviewed_manifest else None
    if manifest is not None:
        validate_reviewed_action_scopes(manifest, alias=alias)
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    journal_path = output_dir / "journal.json"
    resume_path = args.resume_from.resolve() if args.resume_from else None
    resume_same_output = bool(resume_path and resume_path.parent == output_dir and resume_path.name == "journal.json")
    if any(output_dir.iterdir()) and not resume_same_output:
        raise PipelineError(f"refusing to overwrite existing pipeline journal: {journal_path}")
    previous = None
    if resume_path and resume_path.name != "journal.json":
        previous = json.loads(resume_path.read_text(encoding="utf-8"))
    previous_journal = {}
    if resume_path:
        previous_journal = load_journal(resume_path if resume_path.name == "journal.json" else resume_path.parent / "journal.json")
        if previous_journal.get("policy_version") != POLICY_VERSION or previous_journal.get("corpus_id") != args.corpus_id or previous_journal.get("tenant_key") != args.tenant_key:
            raise PipelineError("resumed journal scope or policy mismatch")
    journal = json.loads(json.dumps(previous_journal)) if previous_journal else _journal_for(journal_path, corpus_id=args.corpus_id, tenant_key=args.tenant_key)
    journal["resumed_from"] = str(resume_path) if resume_path else None
    audit_paths = [path.resolve() for path in args.audit_input]

    # Discovery is always refreshed because release/workflow state is mutable.
    readiness = _select_payload(alias=alias, corpus_id=args.corpus_id, tenant_key=args.tenant_key)
    if readiness.get("corpus_id") != args.corpus_id or readiness.get("tenant_key") != args.tenant_key:
        raise PipelineError("readiness scope does not match requested pipeline scope")
    discovery_fp = sha256_json({
        "corpus_id": readiness.get("corpus_id"),
        "tenant_key": readiness.get("tenant_key"),
        "source_inventory": source_inventory_fingerprint(readiness),
        "active_release": _semantic(readiness.get("observed_active_release") or {}),
    })
    _checkpoint(journal, journal_path, "discovery", status="refreshed", fingerprint=discovery_fp, company_count=len(readiness.get("companies") or []))

    if args.proposal_dir != DEFAULT_PROPOSAL_DIR and args.proposal_dir.exists() and not args.resume_from:
        proposal_dir = args.proposal_dir.resolve()
        proposal_info = {"mode": "explicit_input", "directory_sha256": _directory_sha256(proposal_dir), "input_fingerprint": source_inventory_fingerprint(readiness)}
    else:
        proposal_dir, proposal_info = _proposal_stage(
            output_dir=output_dir,
            readiness=readiness,
            previous_journal=previous_journal,
            alias=alias,
            corpus_id=args.corpus_id,
        )
    _checkpoint(
        journal, journal_path, "proposal", status="completed", fingerprint=proposal_info["input_fingerprint"],
        input_fingerprint=proposal_info["input_fingerprint"], output_fingerprint=proposal_info["directory_sha256"],
        proposal_dir=str(proposal_dir), mode=proposal_info.get("mode"),
        plan_count=proposal_info.get("plan_count"), blocker_count=proposal_info.get("blocker_count"),
    )
    queue = build_queue(
        alias=alias, corpus_id=args.corpus_id, tenant_key=args.tenant_key,
        proposal_dir=proposal_dir, registry_path=args.registry.resolve(), audit_paths=audit_paths,
    )
    queue_scope = queue.get("scope") or {}
    if queue_scope.get("corpus_id") != args.corpus_id or queue_scope.get("tenant_key") != args.tenant_key:
        raise PipelineError("queue scope does not match requested pipeline scope")
    if int(queue_scope.get("ticker_count") or 0) != EXPECTED_TICKER_COUNT:
        raise PipelineError("queue does not cover the 401-company inventory")
    classification_fp = sha256_json({"discovery": discovery_fp, "queue": _semantic(queue, drop_keys=frozenset({"audit_inputs"}))})
    _checkpoint(journal, journal_path, "classification", status="completed", fingerprint=classification_fp, queue_case_count=len(queue.get("cases") or []))
    mode = "publish" if args.publish else "apply" if args.apply else "dry_run"
    payload = build_pipeline_payload(readiness=readiness, queue=queue, previous=previous, mode=mode, manifest=manifest)
    payload["inputs"].update({
        "proposal_dir": str(proposal_dir),
        "proposal_stage": proposal_info.get("mode"),
        "source_inventory_fingerprint": source_inventory_fingerprint(readiness),
        "discovery_fingerprint": discovery_fp,
        "classification_fingerprint": classification_fp,
        "journal": str(journal_path),
    })
    payload["journal"] = journal
    failure = False
    if args.apply:
        current_states = {state["ticker"]: state for state in payload["companies"]}
        results = execute_reviewed_actions(
            manifest or {}, alias=alias, corpus_id=args.corpus_id, tenant_key=args.tenant_key,
            journal=journal, journal_path=journal_path, current_states=current_states,
        )
        payload["mutation"]["actions"] = results
        payload["mutation"]["database_writes_performed"] = any(item.get("database_write_performed") is True for item in results)
        failure = any(item.get("status") == "failed" for item in results)
        # Every action attempt is followed by a fresh DB/readiness/queue pass.
        readiness = _select_payload(alias=alias, corpus_id=args.corpus_id, tenant_key=args.tenant_key)
        queue = build_queue(alias=alias, corpus_id=args.corpus_id, tenant_key=args.tenant_key, proposal_dir=proposal_dir, registry_path=args.registry.resolve(), audit_paths=audit_paths)
        payload = build_pipeline_payload(readiness=readiness, queue=queue, previous=previous, mode=mode, manifest=manifest)
        payload["inputs"].update({"proposal_dir": str(proposal_dir), "proposal_stage": proposal_info.get("mode"), "journal": str(journal_path)})
        payload["mutation"].update({"actions": results, "database_writes_performed": any(item.get("database_write_performed") is True for item in results)})
        payload["safety"]["database_writes"] = payload["mutation"]["database_writes_performed"]
        post_failures = verify_action_postconditions(manifest or {}, results, journal, journal_path, payload["companies"])
        failure = failure or bool(post_failures)
        _checkpoint(journal, journal_path, "apply", status="failed" if failure else "completed", fingerprint=sha256_json(results), action_count=len(results), failed=failure)
        payload["journal"] = journal
    if args.publish:
        from ai_knowledge.application.graph_release import build_graph_release

        publish_spec = manifest.get("publish") if manifest else None
        if not isinstance(publish_spec, Mapping) or publish_spec.get("approved") is not True or not publish_spec.get("release_id"):
            raise PipelineError("publish requires approved publish specification in reviewed manifest")
        eligible_tickers = sorted({
            state["ticker"] for state in payload["companies"]
            if state.get("candidate_level", {}).get("has_some_eligible_relations")
        })
        if not eligible_tickers:
            raise PipelineError("publish has no current candidate-level eligible ticker")
        try:
            preview = build_graph_release(database_alias=alias, release_id=str(publish_spec["release_id"]), tenant_key=args.tenant_key, corpus_id=args.corpus_id, tickers=eligible_tickers, activate=False)
            preview_manifest = preview.manifest
            selection = publish_spec.get("selection") or {}
            reviewed_preview = load_publish_preview(selection)
            expected_selection_fp = str(selection.get("selection_fingerprint") or (_selection_fingerprint(reviewed_preview) if reviewed_preview else ""))
            actual_selection_fp = _selection_fingerprint(preview_manifest)
            if reviewed_preview and _immutable_release_fingerprint(reviewed_preview) != _immutable_release_fingerprint(preview_manifest):
                raise PipelineError("current release preview differs from reviewed preview")
            if expected_selection_fp != actual_selection_fp:
                raise PipelineError("publish selection fingerprint mismatch")
            for field in ("candidate_ids", "coverage_ids", "tickers"):
                if field in selection and sorted(selection[field]) != sorted(preview_manifest["selection"][field]):
                    raise PipelineError(f"publish {field} mismatch")
            _checkpoint(journal, journal_path, "release_preview", status="completed", fingerprint=actual_selection_fp, manifest_sha256=preview.manifest_sha256, selection=preview_manifest["selection"], source_snapshot=preview_manifest["source_snapshot"])
            payload["mutation"]["release_preview"] = {"status": "verified", "selection_fingerprint": actual_selection_fp, "manifest_sha256": preview.manifest_sha256, "release_id": publish_spec["release_id"], "selection": preview_manifest["selection"]}
            if args.confirm_publish:
                activated = activate_verified_release(
                    alias=alias, release_id=str(publish_spec["release_id"]), tenant_key=args.tenant_key,
                    corpus_id=args.corpus_id, tickers=eligible_tickers,
                    expected_preview=preview, replace_active=bool(publish_spec.get("replace_active")),
                )
                if activated.candidate_ids != preview.candidate_ids or activated.coverage_ids != preview.coverage_ids:
                    raise PipelineError("release selection changed between preview and activation")
                payload["mutation"]["release_preview"]["status"] = "activated"
                payload["mutation"]["release_activation_performed"] = True
                payload["safety"]["database_writes"] = True
                _checkpoint(journal, journal_path, "publish", status="completed", fingerprint=actual_selection_fp, manifest_sha256=activated.manifest_sha256)
            else:
                _checkpoint(journal, journal_path, "publish", status="preview_only", fingerprint=actual_selection_fp)
        except Exception as exc:
            failure = True
            payload["mutation"]["release_preview"] = {"status": "failed", "error": type(exc).__name__, "error_message": str(exc)[:240], "activation_deferred": True}
            _checkpoint(journal, journal_path, "release_preview", status="failed", fingerprint=sha256_json({"release_id": publish_spec.get("release_id")}), error=type(exc).__name__)
        # Publication changes mutable release state; the final report must be
        # based on a fresh read, including when preview or activation failed.
        release_result = payload["mutation"].get("release_preview")
        readiness = _select_payload(alias=alias, corpus_id=args.corpus_id, tenant_key=args.tenant_key)
        queue = build_queue(alias=alias, corpus_id=args.corpus_id, tenant_key=args.tenant_key, proposal_dir=proposal_dir, registry_path=args.registry.resolve(), audit_paths=audit_paths)
        refreshed = build_pipeline_payload(readiness=readiness, queue=queue, previous=previous, mode=mode, manifest=manifest)
        refreshed["mutation"]["release_preview"] = release_result
        refreshed["mutation"]["release_activation_performed"] = bool(release_result and release_result.get("status") == "activated")
        refreshed["safety"]["database_writes"] = refreshed["mutation"]["release_activation_performed"]
        refreshed["inputs"].update({"proposal_dir": str(proposal_dir), "proposal_stage": proposal_info.get("mode"), "journal": str(journal_path)})
        payload = refreshed
    payload["journal"] = journal
    payload["safety"]["database_writes"] = bool(payload["mutation"].get("database_writes_performed") or payload["mutation"].get("release_activation_performed"))
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    payload["generated_at"] = timestamp
    json_path, markdown_path = _write_outputs(output_dir, payload)
    print(json.dumps({"json": str(json_path), "markdown": str(markdown_path), "summary": payload["summary"]}, ensure_ascii=False, indent=2, sort_keys=True))
    return 1 if failure or any(state.get("status") == STATUS_FAILED for state in payload.get("companies") or []) else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except PipelineError as exc:
        raise SystemExit(f"pipeline blocked: {exc}") from exc
