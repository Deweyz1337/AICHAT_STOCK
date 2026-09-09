"""Build a deterministic, dry-run R3 review queue from DB and prior artifacts.

This is an evidence compiler, not a review/apply command.  It only reads the
knowledge database and JSON artifacts, and refuses to overwrite queue or
registry files.  Human dispositions belong in the durable registry described
by ``DISPOSITION_SCHEMA``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

DEFAULT_CORPUS_ID = "vn-financial-reports-r2-combined-wave2-20260813-v3"
DEFAULT_PROPOSAL_DIR = REPO_ROOT / "output/ai_chat_eval/r3_source_review_proposals/ALL401"
DEFAULT_REGISTRY = REPO_ROOT / "evaluation/graph/r3_review_dispositions.json"
DEFAULT_AUDIT_INPUTS = (
    REPO_ROOT / "output/ai_chat_eval/r3_gate_audit_20260909.json",
    REPO_ROOT / "output/ai_chat_eval/publish_readiness_wave5_20260909/r3_publish_readiness_vn-financial-reports-r2-combined-wave2-20260813-v3_20260909T091853Z.json",
)
DEFAULT_SETTINGS = "config.settings_chat_r2_e2e"
POLICY_VERSION = "r3-review-queue-v1"
SCHEMA = "ai-knowledge-r3-review-queue/v1"
DISPOSITION_SCHEMA = "ai-knowledge-r3-review-dispositions/v1"
GROUP_PRIORITY = (
    "identity_conflict",
    "temporal_evidence",
    "roster_boundary",
    "role_dates",
    "governance_scope",
    "manual_review",
    "stale_candidates",
    "rights_review",
)
GROUP_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("identity_conflict", ("identity", "issuer", "ticker", "tax_code", "entity_merge", "spelling")),
    ("temporal_evidence", ("temporal", "disclosure", "period", "publication", "known_as_of")),
    ("roster_boundary", ("roster", "literal_row", "closing_boundary", "single_chunk")),
    ("role_dates", ("date_bearing", "valid_from", "valid_to", "role_date")),
    ("governance_scope", ("mixed_body", "remuneration", "governance", "predicate", "role")),
    ("manual_review", ("draft_requires_human_review", "candidate_review_pending", "candidate_set_requires_review", "manual_review")),
    ("stale_candidates", ("coverage", "candidate", "stale", "obsolete", "cardinality")),
    ("rights_review", ("rights", "access_policy")),
)

DISPOSITION_SCHEMA_DOCUMENT = {
    "schema": DISPOSITION_SCHEMA,
    "schema_version": 1,
    "dispositions": [
        {
            "case_id": "r3q-<deterministic-case-id>",
            "status": "deferred",
            "fingerprint": "sha256:<64-hex>",
            "policy_version": POLICY_VERSION,
            "recorded_at": "2026-09-09T00:00:00+07:00",
            "reviewer_id": "<human>",
            "reason": "manual rationale",
            "expected_db_state": {"review_status": "pending", "graph_eligible": False},
            "artifact": "evaluation/graph/<immutable-review-artifact>.json",
        }
    ],
}


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def sha256_json(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def classify_primary_root_cause(blockers: Iterable[str]) -> tuple[str, list[str]]:
    """Choose one primary bucket while retaining all secondary blocker codes."""

    codes = sorted({str(code) for code in blockers if str(code)})
    lowered = [(code, code.casefold()) for code in codes]
    # Identity warnings are direct evidence.  By contrast, issuer/ticker
    # absence is often a cascade of a missing disclosure sentence and must not
    # outrank the temporal root cause.
    true_identity = [
        text for code, text in lowered
        if text.startswith("identity_warning:")
        or "inconsistent_tax_code" in text
        or "entity_merge" in text
        or "spelling" in text
    ]
    if true_identity:
        return "identity_conflict", codes
    temporal = [
        text for _, text in lowered
        if any(needle in text for needle in ("temporal", "disclosure", "period", "publication", "known_as_of"))
    ]
    if temporal:
        return "temporal_evidence", codes
    # A coverage/cardinality mismatch is the direct stale-candidate signal;
    # generic pending review is retained as secondary evidence.
    if any(any(needle in text for needle in ("coverage", "stale", "obsolete", "cardinality")) for _, text in lowered):
        return "stale_candidates", codes
    for group, needles in GROUP_RULES:
        if group == "identity_conflict":
            continue
        if any(any(needle in text for needle in needles) for _, text in lowered):
            return group, codes
    return "governance_scope", codes


def make_case_key(version_id: str, predicate: str, period: str | None) -> str:
    return "|".join((str(version_id or "unknown"), str(predicate or "unknown"), str(period or "unknown")))


def make_case_id(case_key: str) -> str:
    return "r3q-" + hashlib.sha256(case_key.encode("utf-8")).hexdigest()[:24]


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def current_accepted_set_guard(*, coverage_row: Any, version_rows: Iterable[Any], relation_rows: Iterable[Any]) -> tuple[bool, list[str]]:
    """Validate that a purported accepted set is still live and complete.

    Candidate flags are not sufficient authority: source lifecycle/gates and
    both endpoint entity gates must still pass, and the coverage cardinality
    must match the current relation rows.  Returning blocker codes keeps an
    invalid former accepted set actionable instead of silently suppressing it.
    """

    rows = list(version_rows)
    relation_rows = list(relation_rows)
    blockers: list[str] = []
    if coverage_row is None:
        blockers.append("coverage_missing")
    else:
        if coverage_row.review_status != "accepted":
            blockers.append("coverage_not_accepted")
        if coverage_row.completeness_status != "complete":
            blockers.append("coverage_not_complete")
        if coverage_row.expected_cardinality != coverage_row.extracted_cardinality:
            blockers.append("coverage_cardinality_mismatch")
        if coverage_row.extracted_cardinality != len(relation_rows):
            blockers.append("coverage_current_count_mismatch")
    for row in rows:
        source = row.source_version
        if source.lifecycle != "published":
            blockers.append("source_publication_gate")
        if not source.is_active:
            blockers.append("source_inactive")
        if source.answer_acceptance != "accepted":
            blockers.append("source_answer_acceptance_gate")
        if row.review_status != "accepted" or not row.graph_eligible or row.ineligibility_code:
            blockers.append("candidate_review_pending")
        for entity, label in ((row.subject, "subject"), (row.object, "object")):
            if entity.review_status != "accepted" or not entity.graph_eligible:
                blockers.append(f"{label}_entity_gate")
    blockers = sorted(set(blockers))
    return not blockers, blockers


def load_registry(path: Path) -> tuple[dict[str, Any], list[str]]:
    if not path.exists():
        return {"schema": DISPOSITION_SCHEMA, "schema_version": 1, "dispositions": []}, ["registry_missing"]
    payload = _load_json(path)
    if not isinstance(payload, dict) or payload.get("schema") != DISPOSITION_SCHEMA:
        return {"schema": DISPOSITION_SCHEMA, "schema_version": 1, "dispositions": []}, ["registry_schema_invalid"]
    dispositions = payload.get("dispositions")
    if not isinstance(dispositions, list):
        return {"schema": DISPOSITION_SCHEMA, "schema_version": 1, "dispositions": []}, ["registry_dispositions_invalid"]
    return payload, []


def _latest_dispositions(registry: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    latest: dict[str, Mapping[str, Any]] = {}
    for disposition in registry.get("dispositions", []):
        if isinstance(disposition, dict) and disposition.get("case_id"):
            latest[str(disposition["case_id"])] = disposition
    return latest


def suppression_for_case(case: Mapping[str, Any], registry: Mapping[str, Any]) -> tuple[bool, str]:
    """Suppress only exact, known fingerprints; otherwise remain actionable."""

    fingerprint = str(case.get("fingerprint", ""))
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", fingerprint):
        return False, "fingerprint_missing_or_unknown"
    disposition = _latest_dispositions(registry).get(str(case.get("case_id", "")))
    if not disposition:
        return False, "no_registry_disposition"
    if str(disposition.get("fingerprint", "")) != fingerprint:
        return False, "fingerprint_changed_reopen"
    if str(disposition.get("policy_version", "")) != str(case.get("policy_version", POLICY_VERSION)):
        return False, "policy_version_changed_reopen"
    status = str(disposition.get("status", ""))
    if status == "deferred":
        return True, "registry_deferred_unchanged"
    if status == "applied":
        if _accepted_current_set(case):
            return True, "registry_applied_accepted_db_state"
        return False, "registry_applied_without_accepted_db_state"
    return False, "registry_status_not_suppressing"


def _accepted_current_set(case: Mapping[str, Any]) -> bool:
    return bool(case.get("current_db_state", {}).get("accepted_complete_set"))


def finalize_case(case: Mapping[str, Any], registry: Mapping[str, Any]) -> dict[str, Any]:
    case = dict(case)
    case["policy_version"] = POLICY_VERSION
    case["case_id"] = make_case_id(str(case["case_key"]))
    computed_primary_group = str(case.get("primary_root_cause", "governance_scope"))
    case["fingerprint"] = "sha256:" + sha256_json({
        "policy_version": POLICY_VERSION,
        "case_key": case["case_key"],
        "source_snapshot": _semantic_snapshot(case.get("source_snapshot", {})),
        "candidate_snapshot": case.get("candidate_snapshot", []),
        "current_db_state": _semantic_snapshot(case.get("current_db_state", {})),
        "blockers": sorted(set(case.get("secondary_blockers", []))),
    })
    if _accepted_current_set(case):
        case["queue_status"] = "suppressed_current_db_accepted_set"
        case["suppression_reason"] = "current_db_accepted_set"
    else:
        suppressed, reason = suppression_for_case(case, registry)
        case["queue_status"] = "suppressed_registry" if suppressed else "actionable"
        case["suppression_reason"] = reason
    case["actionable"] = case["queue_status"] == "actionable"
    disposition = _latest_dispositions(registry).get(case["case_id"])
    if disposition:
        disposition_fingerprint_matches = disposition.get("fingerprint") == case["fingerprint"]
        disposition_policy_matches = disposition.get("policy_version") == POLICY_VERSION
        case["registry_decision"] = {
            "status": disposition.get("status"),
            "primary_group": disposition.get("primary_group"),
            "reason": disposition.get("reason"),
            "next_action": disposition.get("next_action"),
            "unblock_condition": disposition.get("unblock_condition"),
            "reviewer_id": disposition.get("reviewer_id"),
            "artifact": disposition.get("artifact"),
            "fingerprint_matches": disposition_fingerprint_matches,
            "policy_version_matches": disposition_policy_matches,
            "applied_to_case": disposition_fingerprint_matches and disposition_policy_matches,
        }
        override = disposition.get("primary_group")
        if (
            disposition_fingerprint_matches
            and disposition_policy_matches
            and isinstance(override, str)
            and override in GROUP_PRIORITY
        ):
            case["computed_primary_group"] = computed_primary_group
            case["primary_group_override"] = override
            case["primary_root_cause"] = override
    else:
        case["registry_decision"] = None
    return case


def _semantic_snapshot(value: Any) -> Any:
    """Remove run-local paths/identifiers from fingerprint material."""

    if isinstance(value, dict):
        return {
            str(key): _semantic_snapshot(item)
            for key, item in sorted(value.items())
            if str(key).casefold() not in {"path", "output_path", "run_id", "runid", "artifact_path"}
        }
    if isinstance(value, list):
        return [_semantic_snapshot(item) for item in value]
    if isinstance(value, tuple):
        return [_semantic_snapshot(item) for item in value]
    return value


def _period_from_relation_key(value: str) -> tuple[str, str | None]:
    text = str(value)
    match = re.search(r"(HAS_(?:BOARD_MEMBER|EXECUTIVE|SUBSIDIARY|ASSOCIATE))[^0-9]*(20\d{2}-\d{2}-\d{2})", text)
    if match:
        return match.group(1), match.group(2)
    match = re.search(r"(HAS_(?:BOARD_MEMBER|EXECUTIVE|SUBSIDIARY|ASSOCIATE))", text)
    return (match.group(1) if match else "unknown"), None


def _proposal_cases(proposal_dir: Path) -> list[dict[str, Any]]:
    cases: dict[str, dict[str, Any]] = {}
    if not proposal_dir.exists():
        return []
    for path in sorted(proposal_dir.rglob("*.json")):
        try:
            payload = _load_json(path)
        except (OSError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        schema = str(payload.get("schema", ""))
        if schema == "ai-knowledge-r3-source-review-blockers/v1":
            version_id = str(payload.get("version_id", "unknown"))
            ticker = str(payload.get("ticker", ""))
            default_period = payload.get("source_period_end")
            top_level_blockers = [str(item) for item in (payload.get("blockers") or [])]
            relation_blockers = payload.get("relation_blockers") or {"source": top_level_blockers}
            for relation_key, blockers in relation_blockers.items():
                predicate, period = _period_from_relation_key(str(relation_key))
                if predicate == "unknown":
                    # Source-only blockers are fanned into the matching DB
                    # relation cases by build_queue; do not create an unknown
                    # predicate case that can never be reviewed.
                    continue
                period = period or (str(default_period) if default_period else None)
                key = make_case_key(version_id, predicate, period)
                case = cases.setdefault(key, {
                    "case_key": key,
                    "ticker": ticker,
                    "version_id": version_id,
                    "predicate": predicate,
                    "reporting_period_end": period,
                    "secondary_blockers": [],
                    "source_snapshot": {"proposal_files": []},
                    "candidate_snapshot": [],
                    "evidence": [],
                })
                case["secondary_blockers"].extend(top_level_blockers)
                case["secondary_blockers"].extend(str(item) for item in (blockers or []))
                case["source_snapshot"]["proposal_files"].append({"path": str(path), "sha256": _file_sha256(path)})
                case["evidence"].append({"kind": "proposal_blocker", "path": str(path)})
        elif schema == "ai-knowledge-graph-review-plan/v1":
            for source in payload.get("sources", []) if isinstance(payload.get("sources"), list) else []:
                version_id = str(source.get("version_id", "unknown"))
                for relation in source.get("relation_sets", []) if isinstance(source.get("relation_sets"), list) else []:
                    predicate = str(relation.get("predicate", "unknown"))
                    period = relation.get("reporting_period_end")
                    key = make_case_key(version_id, predicate, str(period) if period else None)
                    case = cases.setdefault(key, {
                        "case_key": key,
                        "ticker": path.name.split("_", 1)[0],
                        "version_id": version_id,
                        "predicate": predicate,
                        "reporting_period_end": str(period) if period else None,
                        "secondary_blockers": [],
                        "source_snapshot": {"proposal_files": []},
                        "candidate_snapshot": [],
                        "evidence": [],
                    })
                    case["source_snapshot"]["proposal_files"].append({"path": str(path), "sha256": _file_sha256(path)})
                    case["evidence"].append({"kind": "proposal_draft", "path": str(path), "relation": relation})
                    if not case["secondary_blockers"]:
                        case["secondary_blockers"].append("draft_requires_human_review")
    return list(cases.values())


def _proposal_source_blockers(proposal_dir: Path) -> dict[str, list[dict[str, str]]]:
    """Return source-only blockers keyed by immutable version id."""

    result: defaultdict[str, list[dict[str, str]]] = defaultdict(list)
    if not proposal_dir.exists():
        return result
    for path in sorted(proposal_dir.rglob("*.json")):
        try:
            payload = _load_json(path)
        except (OSError, ValueError):
            continue
        if not isinstance(payload, dict) or payload.get("schema") != "ai-knowledge-r3-source-review-blockers/v1":
            continue
        version_id = str(payload.get("version_id", "unknown"))
        relation_blockers = payload.get("relation_blockers")
        top = [str(item) for item in (payload.get("blockers") or [])]
        if not top and relation_blockers:
            continue
        for blocker in top:
            result[version_id].append({"blocker": blocker, "path": str(path), "sha256": _file_sha256(path)})
    return result


def _db_cases(alias: str, corpus_id: str, tenant_key: str) -> tuple[list[dict[str, Any]], dict[str, int]]:
    from django.db import connections, transaction

    connection = connections[alias]
    connection.ensure_connection()
    with transaction.atomic(using=alias):
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
        return _db_cases_read_only(alias, corpus_id, tenant_key)


def _db_cases_read_only(alias: str, corpus_id: str, tenant_key: str) -> tuple[list[dict[str, Any]], dict[str, int]]:
    from ai_knowledge.models import KnowledgeDocument, KnowledgeRelationCandidate, KnowledgeRelationSetCoverage

    base = {"tenant_key": tenant_key, "corpus_id": corpus_id}
    ticker_count = KnowledgeDocument.objects.using(alias).filter(**base).values("ticker").distinct().count()
    candidates = list(KnowledgeRelationCandidate.objects.using(alias).filter(**base).select_related("subject", "object", "source_version", "source_chunk", "source_version__document").order_by("source_version_id", "predicate", "reporting_period_end", "id"))
    coverage = {
        (str(row.subject_id), row.predicate, str(row.reporting_period_end)): row
        for row in KnowledgeRelationSetCoverage.objects.using(alias).filter(**base).select_related("subject")
    }
    grouped: defaultdict[str, list[Any]] = defaultdict(list)
    relation_grouped: defaultdict[tuple[str, str, str], list[Any]] = defaultdict(list)
    for row in candidates:
        key = make_case_key(row.source_version.version_id, row.predicate, row.reporting_period_end.isoformat() if row.reporting_period_end else None)
        grouped[key].append(row)
        relation_grouped[(str(row.subject_id), row.predicate, str(row.reporting_period_end))].append(row)
    coverage_mismatch_keys = {
        key for key, rows in relation_grouped.items()
        if key in coverage and coverage[key].extracted_cardinality != len(rows)
    }
    cases: list[dict[str, Any]] = []
    for key, rows in grouped.items():
        first = rows[0]
        coverage_row = coverage.get((str(first.subject_id), first.predicate, str(first.reporting_period_end)))
        relation_key = (str(first.subject_id), first.predicate, str(first.reporting_period_end))
        coverage_mismatch = relation_key in coverage_mismatch_keys
        accepted_set, accepted_set_blockers = current_accepted_set_guard(
            coverage_row=coverage_row,
            version_rows=rows,
            relation_rows=relation_grouped[relation_key],
        )
        blockers: list[str] = []
        if coverage_mismatch:
            blockers.append("coverage_cardinality_mismatch")
        if any(row.review_status != "accepted" or not row.graph_eligible for row in rows):
            blockers.append("candidate_review_pending")
        # Existing candidate/coverage blockers are already authoritative for
        # a non-accepted set.  Do not add diagnostic gate labels in that case:
        # doing so would churn a previously recorded deferred fingerprint.
        # Gate diagnostics are needed only when the flags otherwise look like
        # an accepted set and the new live-state guard is what prevents
        # suppression.
        if not blockers:
            blockers.extend(accepted_set_blockers)
        if accepted_set:
            # Keep the authoritative current state in the queue.  A stale
            # proposal for this same version/predicate/period must merge into
            # this case and be suppressed by current DB state, rather than
            # resurrecting an old actionable draft.
            blockers.append("current_db_accepted_set")
        if not blockers:
            blockers.append("candidate_set_requires_review")
        candidate_snapshot = [{
            "candidate_id": str(row.id),
            "object_id": str(row.object_id),
            "object_canonical_name": row.object.canonical_name,
            "review_status": row.review_status,
            "graph_eligible": row.graph_eligible,
            "ineligibility_code": row.ineligibility_code,
            "source_version_id": row.source_version.version_id,
            "source_chunk_id": row.source_chunk_id,
            "source_chunk_sha256": row.source_chunk.content_sha256,
            "raw_line": (row.attributes or {}).get("raw_line"),
            "valid_from": row.valid_from,
            "valid_to": row.valid_to,
        } for row in rows]
        primary, secondary = classify_primary_root_cause(blockers)
        cases.append({
            "case_key": key,
            "ticker": first.source_version.document.ticker,
            "version_id": first.source_version.version_id,
            "predicate": first.predicate,
            "reporting_period_end": first.reporting_period_end.isoformat() if first.reporting_period_end else None,
            "primary_root_cause": primary,
            "secondary_blockers": secondary,
            "source_snapshot": {
                "source_version_id": first.source_version.version_id,
                "source_sha256": first.source_version.source_sha256,
                "content_sha256": first.source_version.content_sha256,
                "source_metadata": first.source_version.source_metadata,
                "lifecycle": first.source_version.lifecycle,
                "is_active": first.source_version.is_active,
                "answer_acceptance": first.source_version.answer_acceptance,
                "parser_version": first.source_version.parser_version,
                "normalizer_version": first.source_version.normalizer_version,
                "chunker_version": first.source_version.chunker_version,
            },
            "candidate_snapshot": candidate_snapshot,
            "current_db_state": {
                "accepted_complete_set": accepted_set,
                "candidate_count": len(rows),
                "relation_group_candidate_count": len(relation_grouped[relation_key]),
                "coverage_id": str(coverage_row.id) if coverage_row else None,
                "coverage_extracted_cardinality": coverage_row.extracted_cardinality if coverage_row else None,
                "coverage_expected_cardinality": coverage_row.expected_cardinality if coverage_row else None,
                "coverage_review_status": coverage_row.review_status if coverage_row else None,
                "coverage_completeness_status": coverage_row.completeness_status if coverage_row else None,
            },
            "evidence": [{"kind": "database_candidate", "candidate_id": str(row.id), "source_chunk_id": row.source_chunk_id} for row in rows],
        })
    return cases, {"ticker_count": ticker_count, "candidate_count": len(candidates), "db_groups": len(grouped), "coverage_mismatch_groups": len(coverage_mismatch_keys)}


def _merge_cases(raw_cases: Iterable[Mapping[str, Any]], registry: Mapping[str, Any]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for raw in raw_cases:
        case = dict(raw)
        key = str(case["case_key"])
        current = merged.setdefault(key, {
            "case_key": key,
            "ticker": case.get("ticker", ""),
            "version_id": case.get("version_id", ""),
            "predicate": case.get("predicate", ""),
            "reporting_period_end": case.get("reporting_period_end"),
            "secondary_blockers": [],
            "source_snapshot": {},
            "candidate_snapshot": [],
            "evidence": [],
            "current_db_state": {},
        })
        current["secondary_blockers"].extend(case.get("secondary_blockers", []))
        current["source_snapshot"] = {**current.get("source_snapshot", {}), **case.get("source_snapshot", {})}
        current["candidate_snapshot"].extend(case.get("candidate_snapshot", []))
        current["evidence"].extend(case.get("evidence", []))
        current["current_db_state"] = {**current.get("current_db_state", {}), **case.get("current_db_state", {})}
    output: list[dict[str, Any]] = []
    for case in merged.values():
        primary, secondary = classify_primary_root_cause(case["secondary_blockers"])
        case["primary_root_cause"] = primary
        case["secondary_blockers"] = secondary
        case["candidate_snapshot"] = sorted({canonical_json(item): item for item in case["candidate_snapshot"]}.values(), key=canonical_json)
        case["evidence"] = sorted({canonical_json(item): item for item in case["evidence"]}.values(), key=canonical_json)
        output.append(finalize_case(case, registry))
    return sorted(output, key=lambda case: case["case_key"])


def build_queue(*, alias: str, corpus_id: str, tenant_key: str, proposal_dir: Path, registry_path: Path, audit_paths: Iterable[Path] = ()) -> dict[str, Any]:
    registry, registry_warnings = load_registry(registry_path)
    db_cases, db_counts = _db_cases(alias, corpus_id, tenant_key)
    evidence_cases = _proposal_cases(proposal_dir)
    source_blockers = _proposal_source_blockers(proposal_dir)
    for case in db_cases:
        version_id = str(case.get("version_id", ""))
        inherited = source_blockers.get(version_id, [])
        if inherited:
            case["secondary_blockers"] = [
                *case.get("secondary_blockers", []),
                *(item["blocker"] for item in inherited),
            ]
            case.setdefault("evidence", []).extend(
                {"kind": "proposal_source_blocker", **item} for item in inherited
            )
    # Existing audit artifacts are provenance inputs; their paths are retained
    # in the summary, while DB state remains authoritative for suppression.
    audit_files = [path for path in audit_paths if path.exists()]
    audit_inputs = [{"path": str(path), "sha256": _file_sha256(path)} for path in audit_files]
    cases = _merge_cases([*db_cases, *evidence_cases], registry)
    counts_by_group: dict[str, dict[str, int]] = {group: {"actionable": 0, "not_actionable": 0} for group in GROUP_PRIORITY}
    for case in cases:
        bucket = counts_by_group.setdefault(case["primary_root_cause"], {"actionable": 0, "not_actionable": 0})
        bucket["actionable" if case["actionable"] else "not_actionable"] += 1
    latest = _latest_dispositions(registry)
    return {
        "schema": SCHEMA,
        "mode": "dry_run",
        "policy_version": POLICY_VERSION,
        "scope": {"tenant_key": tenant_key, "corpus_id": corpus_id, "ticker_count": db_counts["ticker_count"], "expected_ticker_count": 401},
        "counts": {**db_counts, "proposal_case_inputs": len(evidence_cases), "queue_cases": len(cases), "actionable_cases": sum(1 for case in cases if case["actionable"]), "not_actionable_cases": sum(1 for case in cases if not case["actionable"]), "registry_dispositions": len(latest)},
        "summary_by_primary_group": counts_by_group,
        "registry": {"path": str(registry_path), "warnings": registry_warnings, "dispositions_visible": sorted(latest), "suppression_requires_exact_fingerprint": True},
        "audit_inputs": audit_inputs,
        "cases": cases,
        "safety": {"database_writes": False, "model_calls": False, "automatic_approvals": False, "automatic_deletes": False, "canonical_entity_overwrites": False},
        "registry_schema_example": DISPOSITION_SCHEMA_DOCUMENT,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus-id", default=os.getenv("AI_KNOWLEDGE_CORPUS_ID", DEFAULT_CORPUS_ID))
    parser.add_argument("--tenant-key", default="public")
    parser.add_argument("--settings-module", default=DEFAULT_SETTINGS)
    parser.add_argument("--database-alias", default="knowledge")
    parser.add_argument("--proposal-dir", type=Path, default=DEFAULT_PROPOSAL_DIR)
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--audit-input", type=Path, action="append", default=list(DEFAULT_AUDIT_INPUTS))
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", args.settings_module)
    import django

    django.setup()
    result = build_queue(alias=args.database_alias, corpus_id=args.corpus_id, tenant_key=args.tenant_key, proposal_dir=args.proposal_dir, registry_path=args.registry, audit_paths=args.audit_input)
    encoded = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True, default=str) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        if args.output.exists():
            raise RuntimeError(f"refusing to overwrite existing queue artifact: {args.output}")
        args.output.write_text(encoded, encoding="utf-8", newline="\n")
    sys.stdout.reconfigure(encoding="utf-8")
    print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
