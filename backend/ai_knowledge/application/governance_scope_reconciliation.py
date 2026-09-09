"""Guarded execution helpers for reviewed governance scope fixes.

This module handles relation candidates and relation-set coverage only. It
never changes issuer entities, company scope, source gates, or the shared
exact-plan applier.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any, Mapping, Sequence

from django.db import connections

from ai_knowledge.application.graph_gate_review import (
    load_review_artifact,
    refresh_candidate_gate_state,
)
from ai_knowledge.models import (
    GraphCompletenessStatus,
    GraphReviewStatus,
    KnowledgeChunk,
    KnowledgeDocumentVersion,
    KnowledgeEntity,
    KnowledgeGraphSourceGateDecision,
    KnowledgeRelationCandidate,
    KnowledgeRelationReviewDecision,
    KnowledgeRelationSetCoverage,
    KnowledgeRelationSetReviewDecision,
)

SCHEMA = "ai-knowledge-r3-governance-scope-reconciliation/v1"
EXECUTION_SCHEMA = "ai-knowledge-r3-governance-scope-execution/v1"
GATE_ARTIFACT_SCHEMA = "ai-knowledge-graph-gate-review/v1"
EXPECTED_DB_HOST = "127.0.0.1"
EXPECTED_DB_PORT = "15434"
EXPECTED_DB_NAME = "tradingweb_knowledge_r2_evaluation_1103_20260829"
EXPECTED_CORPUS_ID = "vn-financial-reports-r2-combined-wave2-20260813-v3"
PREDICATE = "HAS_EXECUTIVE"
REVIEWER_ID = "codex-local-governance-scope-reconciliation-luna-high"

TARGETS: Mapping[str, Mapping[str, str]] = {
    "CHP": {
        "version_id": "sha256:f45b67e3539e4cd475094e97e0ad5241ac536ae9a3721ee12ce1fccd78162950",
        "period": "2025-12-31",
    },
    "VID": {
        "version_id": "sha256:13363759c447a2c4b036da101d3894bd917dd1145ea908f321388d0d0fd7ac34",
        "period": "2024-12-31",
    },
    "SVT": {
        "version_id": "sha256:3facadae8c59d546ed16b77ae480181e4c05df530c091e31962c506e39609ef3",
        "period": "2024-12-31",
    },
    "DLG": {
        "version_id": "sha256:3e5988008139f788026ea78b55c9085370ab3938d5c4c5c7ddcbf98d9b7eebc8",
        "period": "2025-12-31",
    },
    "MHC": {
        "version_id": "sha256:de9bd6194b04f838656ead6cab1f15e0523e18607419968bcf202df75dd84379",
        "period": "2024-12-31",
    },
}

# The original five-target set is intentionally immutable. New reviewed
# records use explicit target-set entries instead of widening that replay.
PDV_TARGETS: Mapping[str, Mapping[str, str]] = {
    "PDV:2025-12-31": {
        "ticker": "PDV",
        "version_id": "sha256:8dd75bfd33cbe3bfb6ce0cb0cb02a8a980c3cced40b75e51bc872c2edcc74eb5",
        "period": "2025-12-31",
        "predicate": "HAS_EXECUTIVE",
        "corpus_id": EXPECTED_CORPUS_ID,
    },
}
LHG_TARGETS: Mapping[str, Mapping[str, str]] = {
    "LHG:2024-12-31": {
        "ticker": "LHG",
        "version_id": "sha256:85707780115af3c935e7fb0bf949174fcb130709360f933265c2eea5625cd884",
        "period": "2024-12-31",
        "predicate": "HAS_BOARD_MEMBER",
        "corpus_id": EXPECTED_CORPUS_ID,
    },
    "LHG:2025-12-31": {
        "ticker": "LHG",
        "version_id": "sha256:999250f2b9164e17a74d79fbb3bfeb3c51deec4a06c25d601f50ae366deabe59",
        "period": "2025-12-31",
        "predicate": "HAS_BOARD_MEMBER",
        "corpus_id": EXPECTED_CORPUS_ID,
    },
}
TARGET_SETS: Mapping[str, Mapping[str, Mapping[str, str]]] = {
    "historical": TARGETS,
    "pdv": PDV_TARGETS,
    "lhg": LHG_TARGETS,
}

_HONORIFIC_RE = re.compile(r"^(?:ông|bà|mr\.?|ms\.?|mrs\.?)\s+", re.IGNORECASE)


class GovernanceScopeExecutionError(ValueError):
    """A fail-closed artifact or live-DB mismatch."""


def strict_name(value: str) -> str:
    value = re.sub(r"\*\*|__", "", str(value)).strip(" .;:-")
    value = _HONORIFIC_RE.sub("", value)
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def _fold(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(value).casefold().replace("đ", "d"))
    plain = "".join(char for char in normalized if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", plain).strip()


def _role_from_raw_line(raw_line: str) -> str:
    cells = [cell.strip() for cell in str(raw_line).strip().strip("|").split("|")]
    return cells[1] if len(cells) == 2 else ""


def exclusion_reason(role: str, predicate: str = PREDICATE) -> str | None:
    """Classify only explicit, non-inferential non-executive roles."""

    folded = _fold(role)
    if predicate == "HAS_EXECUTIVE" and "ke toan truong" in folded:
        return "literal_role_is_chief_accountant_not_executive"
    if predicate == "HAS_EXECUTIVE" and "truong phong tc kt" in folded and "ke toan" in folded:
        return "literal_role_is_finance_accounting_department_head_not_executive"
    if predicate == "HAS_EXECUTIVE" and "phu trach ke toan" in folded and "tong giam doc" not in folded:
        return "literal_role_is_accounting_head_not_executive"
    if predicate == "HAS_EXECUTIVE" and "chu tich hdqt" in folded and not re.search(r"(?:tong|pho) giam doc", folded):
        return "literal_role_is_board_chair_legal_representative_not_executive"
    if predicate == "HAS_BOARD_MEMBER" and "thu ky" in folded and not re.search(
        r"(?:thanh vien|chu tich|pho chu tich)", folded
    ):
        return "literal_role_is_board_secretary_not_board_member"
    return None


def _json_bytes(value: Mapping[str, Any]) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _record_files(directory: Path, targets: Mapping[str, Mapping[str, str]]) -> list[Path]:
    files = sorted(directory.glob("*.json"))
    if len(files) != len(targets):
        raise GovernanceScopeExecutionError(
            f"reconciliation directory must contain exactly {len(targets)} record JSON files"
        )
    return files


def load_reconciliation_records(
    directory: Path,
    *,
    targets: Mapping[str, Mapping[str, str]] = TARGETS,
) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for path in _record_files(directory, targets):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise GovernanceScopeExecutionError(f"invalid reconciliation artifact: {path}") from exc
        ticker = str(payload.get("ticker", "")).upper()
        record_key = str(payload.get("target_key") or ticker)
        target = targets.get(record_key)
        if target is None or record_key in records:
            raise GovernanceScopeExecutionError(f"unexpected or duplicate reconciliation target: {record_key!r}")
        if str(target.get("ticker", record_key)).upper() != ticker:
            raise GovernanceScopeExecutionError(f"target ticker mismatch for {record_key}")
        if payload.get("schema") not in {None, SCHEMA}:
            raise GovernanceScopeExecutionError(f"wrong reconciliation schema for {record_key}")
        if payload.get("proposal_status") != "blocked_pending_only_scope_reconciliation":
            raise GovernanceScopeExecutionError(f"reconciliation is not the reviewed blocked form for {record_key}")
        if payload.get("source_version_id") != target["version_id"] or payload.get("reporting_period_end") != target["period"]:
            raise GovernanceScopeExecutionError(f"target source/period mismatch for {record_key}")
        if payload.get("predicate") != target.get("predicate", PREDICATE) or payload.get("exact_review_plan") is not None:
            raise GovernanceScopeExecutionError(f"target predicate or review-plan shape mismatch for {record_key}")
        if payload.get("corpus_id", target.get("corpus_id", EXPECTED_CORPUS_ID)) != target.get("corpus_id", EXPECTED_CORPUS_ID):
            raise GovernanceScopeExecutionError(f"target corpus mismatch for {record_key}")
        source = payload.get("source_evidence", {})
        if str(source.get("official_url", "")) != "urn:local-md:chunk:" + str(source.get("disclosure_chunk_id", "")):
            raise GovernanceScopeExecutionError(f"disclosure chunk and official URL disagree for {record_key}")
        records[record_key] = payload
    if set(records) != set(targets):
        raise GovernanceScopeExecutionError(f"reconciliation set must be exactly {sorted(targets)}")
    return records


def assert_local_eval_db(alias: str) -> None:
    settings = connections[alias].settings_dict
    host = str(settings.get("HOST") or "127.0.0.1")
    port = str(settings.get("PORT") or "")
    name = str(settings.get("NAME") or "")
    if host != EXPECTED_DB_HOST or port != EXPECTED_DB_PORT or name != EXPECTED_DB_NAME:
        raise GovernanceScopeExecutionError(
            f"refusing non-evaluation database host={host!r} port={port!r} name={name!r}"
        )


def _candidate_role(candidate: KnowledgeRelationCandidate) -> str:
    attrs = candidate.attributes if isinstance(candidate.attributes, dict) else {}
    for key in ("role", "qualifier", "relation_role", "position"):
        if attrs.get(key):
            return str(attrs[key]).strip()
    return _role_from_raw_line(str(attrs.get("raw_line") or ""))


def _artifact_evidence(record: Mapping[str, Any]) -> list[str]:
    source = record["source_evidence"]
    return [
        f"urn:local-md:chunk:{source['roster_chunk_id']}",
        f"urn:local-md:chunk:{source['disclosure_chunk_id']}",
        f"source-version:{record['source_version_id']}",
    ]


def _candidate_action(record: Mapping[str, Any], row: Mapping[str, Any]) -> tuple[str, str]:
    excluded_ids = {str(item["candidate_id"]) for item in record["pending_only_exclusions"]}
    candidate_id = str(row["candidate_id"])
    if candidate_id in excluded_ids:
        reason_code = next(
            str(item["reason_code"])
            for item in record["pending_only_exclusions"]
            if str(item["candidate_id"]) == candidate_id
        )
        return "rejected", reason_code
    return "accepted", "exact_source_roster_row_verified_after_scope_exclusions"


def build_gate_artifact(
    *,
    record: Mapping[str, Any],
    gate: str,
    target_id: str,
    decision: str,
    reviewer_id: str,
    reason: str,
    expected_cardinality: int | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema": GATE_ARTIFACT_SCHEMA,
        "gate": gate,
        "target_id": target_id,
        "decision": decision,
        "passed": decision == "accepted",
        "reviewer_id": reviewer_id,
        "reason": reason,
        "evidence_artifacts": _artifact_evidence(record),
    }
    if expected_cardinality is not None:
        payload["expected_cardinality"] = expected_cardinality
    return payload


def _artifact_path(artifact_dir: Path, ticker: str, gate: str, target_id: str, decision: str) -> Path:
    safe_id = re.sub(r"[^A-Za-z0-9-]", "_", target_id)
    return artifact_dir / f"{ticker}-{gate}-{safe_id}-{decision}.json"


def _current_latest_gate(version: KnowledgeDocumentVersion, gate: str, alias: str):
    return (
        KnowledgeGraphSourceGateDecision.objects.using(alias)
        .filter(version=version, gate=gate)
        .order_by("-created_at", "-id")
        .first()
    )


def validate_exclusion_classification(
    candidate_rows: Sequence[Mapping[str, Any]],
    exclusions: Sequence[Mapping[str, Any]],
    *,
    predicate: str = PREDICATE,
) -> dict[str, str]:
    """Require exact equality between literal role classifications and exclusions."""

    exclusion_ids = [str(item["candidate_id"]) for item in exclusions]
    if len(exclusion_ids) != len(set(exclusion_ids)):
        raise GovernanceScopeExecutionError("duplicate pending exclusion candidate ID")
    actual = {
        str(row["candidate_id"]): exclusion_reason(str(row["role_literal"]), predicate)
        for row in candidate_rows
        if exclusion_reason(str(row["role_literal"]), predicate) is not None
    }
    proposed = {str(item["candidate_id"]): str(item["reason_code"]) for item in exclusions}
    if set(actual) != set(proposed):
        raise GovernanceScopeExecutionError(
            f"exclusion set differs from mechanically classified roles: expected={sorted(actual)} proposed={sorted(proposed)}"
        )
    for candidate_id, reason in actual.items():
        if proposed[candidate_id] != reason:
            raise GovernanceScopeExecutionError(f"exclusion reason differs for {candidate_id}")
    return actual


def _live_group(record: Mapping[str, Any], alias: str, *, lock: bool = False) -> dict[str, Any]:
    ticker = str(record["ticker"])
    period = date.fromisoformat(str(record["reporting_period_end"]))
    predicate = str(record.get("predicate") or PREDICATE)
    corpus_id = str(record.get("corpus_id") or EXPECTED_CORPUS_ID)
    version_query = KnowledgeDocumentVersion.objects.using(alias).select_related("document")
    if lock:
        version_query = version_query.select_for_update()
    try:
        version = version_query.get(version_id=str(record["source_version_id"]), document__ticker=ticker)
    except KnowledgeDocumentVersion.DoesNotExist as exc:
        raise GovernanceScopeExecutionError(f"source version not found for {ticker}") from exc
    if str(version.document.corpus_id) != corpus_id or str(version.document.tenant_key) != "public":
        raise GovernanceScopeExecutionError(f"source document scope changed for {ticker}")
    for field in ("source_sha256", "content_sha256", "parser_version", "normalizer_version", "chunker_version"):
        expected = record.get(field)
        if expected is not None and str(getattr(version, field)) != str(expected):
            raise GovernanceScopeExecutionError(f"source {field} changed for {ticker}")
    candidate_query = KnowledgeRelationCandidate.objects.using(alias)
    if lock:
        candidate_query = candidate_query.select_for_update()
    candidates = list(
        candidate_query
        .select_related("subject", "object", "source_chunk", "source_version")
        .filter(
            tenant_key="public",
            corpus_id=corpus_id,
            source_version=version,
            predicate=predicate,
            reporting_period_end=period,
        )
        .order_by("id")
    )
    expected_rows = {str(row["candidate_id"]): row for row in record.get("candidates", [])}
    if len(expected_rows) != len(record.get("candidates", [])):
        raise GovernanceScopeExecutionError(f"duplicate candidate snapshot for {ticker}")
    live_ids = {str(row.id) for row in candidates}
    if live_ids != set(expected_rows):
        raise GovernanceScopeExecutionError(
            f"candidate set changed for {ticker}: artifact={sorted(expected_rows)} live={sorted(live_ids)}"
        )
    chunk_ids = {str(row.source_chunk_id) for row in candidates}
    if chunk_ids != {str(record["source_evidence"]["roster_chunk_id"])}:
        raise GovernanceScopeExecutionError(f"source roster chunk changed for {ticker}")
    roster_chunk = candidates[0].source_chunk if candidates else None
    if lock and roster_chunk is not None:
        list(
            KnowledgeChunk.objects.using(alias)
            .select_for_update()
            .filter(pk=roster_chunk.chunk_id)
        )
        list(
            KnowledgeEntity.objects.using(alias)
            .select_for_update()
            .filter(
                pk__in=sorted(
                    {
                        str(candidate.subject_id)
                        for candidate in candidates
                    }
                    | {
                        str(candidate.object_id)
                        for candidate in candidates
                    }
                )
            )
        )
    source_evidence = record["source_evidence"]
    if (
        roster_chunk is None
        or str(roster_chunk.content_sha256) != str(source_evidence["roster_content_sha256"])
        or hashlib.sha256(str(roster_chunk.content).encode("utf-8")).hexdigest()
        != str(roster_chunk.content_sha256)
    ):
        raise GovernanceScopeExecutionError(f"roster source snapshot hash changed for {ticker}")
    disclosure_chunk_id = str(source_evidence.get("disclosure_chunk_id") or "")
    if disclosure_chunk_id:
        disclosure_query = KnowledgeChunk.objects.using(alias).filter(
            version=version, chunk_id=disclosure_chunk_id
        )
        if lock:
            disclosure_query = disclosure_query.select_for_update()
        disclosure_chunk = disclosure_query.first()
        if disclosure_chunk is None:
            raise GovernanceScopeExecutionError(f"disclosure source chunk changed for {ticker}")
        expected_disclosure_hash = source_evidence.get("disclosure_content_sha256")
        if expected_disclosure_hash is not None and str(disclosure_chunk.content_sha256) != str(expected_disclosure_hash):
            raise GovernanceScopeExecutionError(f"disclosure source snapshot hash changed for {ticker}")
    excluded_ids = {str(item["candidate_id"]) for item in record["pending_only_exclusions"]}
    if not excluded_ids.issubset(live_ids):
        raise GovernanceScopeExecutionError(f"exclusion references non-live candidate for {ticker}")
    validate_exclusion_classification(
        [
            {
                "candidate_id": str(candidate.id),
                "role_literal": _candidate_role(candidate),
            }
            for candidate in candidates
        ],
        record["pending_only_exclusions"],
        predicate=predicate,
    )
    for candidate in candidates:
        evidence = expected_rows[str(candidate.id)]
        attrs = candidate.attributes if isinstance(candidate.attributes, dict) else {}
        raw_line = str(attrs.get("raw_line", ""))
        target_status = "rejected" if str(candidate.id) in excluded_ids else "accepted"
        if (
            str(candidate.review_status) not in {str(evidence["status"]), target_status}
            or str(candidate.object.canonical_name) != str(evidence["display_name"])
            or strict_name(str(candidate.object.canonical_name)) != str(evidence["strict_normalized_name"])
            or _candidate_role(candidate) != str(evidence["role_literal"])
            or raw_line != str(evidence["raw_line"])
            or not raw_line
            or raw_line not in str(candidate.source_chunk.content)
        ):
            raise GovernanceScopeExecutionError(f"candidate source snapshot changed for {ticker}/{candidate.id}")
        reason = exclusion_reason(_candidate_role(candidate), predicate)
        if reason and str(candidate.id) not in excluded_ids:
            raise GovernanceScopeExecutionError(f"mechanically excluded role omitted for {ticker}/{candidate.id}")
        if reason and reason != next(
            str(item["reason_code"])
            for item in record["pending_only_exclusions"]
            if str(item["candidate_id"]) == str(candidate.id)
        ):
                raise GovernanceScopeExecutionError(f"exclusion reason changed for {ticker}/{candidate.id}")
    coverage_rows = list(
        (KnowledgeRelationSetCoverage.objects.using(alias).select_for_update() if lock else KnowledgeRelationSetCoverage.objects.using(alias)).filter(
            tenant_key="public",
            corpus_id=corpus_id,
            subject_id=candidates[0].subject_id if candidates else None,
            predicate=predicate,
            reporting_period_end=period,
        )
    )
    if len(coverage_rows) != 1:
        raise GovernanceScopeExecutionError(f"expected one exact coverage row for {ticker}, found {len(coverage_rows)}")
    coverage = coverage_rows[0]
    remaining = [row for row in candidates if str(row.id) not in excluded_ids]
    if not remaining:
        raise GovernanceScopeExecutionError(f"empty remaining executive set for {ticker}")
    target_decisions = {
        str(row.id): ("rejected" if str(row.id) in excluded_ids else "accepted")
        for row in candidates
    }
    candidate_states = {str(row.id): str(row.review_status) for row in candidates}
    already_applied = (
        candidate_states == target_decisions
        and coverage.expected_cardinality == len(remaining)
        and coverage.extracted_cardinality == len(remaining)
        and str(coverage.completeness_status) == str(GraphCompletenessStatus.COMPLETE)
        and str(coverage.review_status) == str(GraphReviewStatus.ACCEPTED)
    )
    if not already_applied:
        if any(state != "pending" for state in candidate_states.values()):
            raise GovernanceScopeExecutionError(f"non-pending candidate already changed for {ticker}")
        if coverage.extracted_cardinality != len(candidates):
            raise GovernanceScopeExecutionError(f"coverage extracted count changed for {ticker}")
    return {
        "ticker": ticker,
        "target_key": str(record.get("target_key") or ticker),
        "version": version,
        "candidates": candidates,
        "coverage": coverage,
        "excluded_ids": excluded_ids,
        "remaining": remaining,
        "already_applied": already_applied,
        "subject_id": str(candidates[0].subject_id),
        "predicate": predicate,
        "corpus_id": corpus_id,
        "source_gate_state": {
            gate: (
                {"decision": str(row.decision), "review_id": str(row.id)}
                if row is not None
                else None
            )
            for gate in ("temporal", "rights")
            for row in [_current_latest_gate(version, gate, alias)]
        },
        "pending_entity_ids": sorted({
            str(entity.id)
            for candidate in remaining
            for entity in (candidate.subject, candidate.object)
            if str(entity.review_status) != str(GraphReviewStatus.ACCEPTED)
        }),
    }


def validate_all(
    records: Mapping[str, Mapping[str, Any]],
    alias: str,
    *,
    lock: bool = False,
    targets: Mapping[str, Mapping[str, str]] = TARGETS,
) -> list[dict[str, Any]]:
    if set(records) != set(targets):
        raise GovernanceScopeExecutionError(
            f"execution requires exactly {sorted(targets)} trusted targets"
        )
    return [_live_group(records[key], alias, lock=lock) for key in sorted(targets)]


def _candidate_reason(decision: str) -> str:
    return (
        "Reject only the explicitly non-executive source role in the reviewed roster; preserve the candidate row for audit."
        if decision == "rejected"
        else "Accept only the remaining exact source roster rows after the reviewed non-executive exclusions."
    )


def _coverage_reason(group: Mapping[str, Any]) -> str:
    return (
        f"Rebased exact source roster after {len(group['excluded_ids'])} explicit non-executive exclusions; "
        f"literal source rows retained={len(group['remaining'])}; rejected candidate rows remain auditable."
    )


def prepare_artifacts(
    records: Mapping[str, Mapping[str, Any]],
    live_groups: Sequence[Mapping[str, Any]],
    artifact_dir: Path,
    *,
    reviewer_id: str,
) -> dict[str, Any]:
    if artifact_dir.exists() and (not artifact_dir.is_dir() or any(artifact_dir.iterdir())):
        raise GovernanceScopeExecutionError(f"artifact directory must be new or empty: {artifact_dir}")
    artifact_dir.mkdir(parents=True, exist_ok=True)
    actions: list[dict[str, Any]] = []
    for group in live_groups:
        ticker = str(group["ticker"])
        record = records[str(group.get("target_key") or ticker)]
        for candidate in group["candidates"]:
            row = next(row for row in record["candidates"] if str(row["candidate_id"]) == str(candidate.id))
            decision, reason_code = _candidate_action(record, row)
            reason = _candidate_reason(decision)
            path = _artifact_path(artifact_dir, ticker, "relation", str(candidate.id), decision)
            path.write_bytes(_json_bytes(build_gate_artifact(
                record=record,
                gate="relation",
                target_id=str(candidate.id),
                decision=decision,
                reviewer_id=reviewer_id,
                reason=reason,
            )))
            actions.append({
                "ticker": ticker,
                "gate": "relation",
                "target_id": str(candidate.id),
                "decision": decision,
                "reason_code": reason_code,
                "artifact": str(path.resolve()),
            })
        coverage = group["coverage"]
        path = _artifact_path(artifact_dir, ticker, "completeness", str(coverage.id), "accepted")
        path.write_bytes(_json_bytes(build_gate_artifact(
            record=record,
            gate="completeness",
            target_id=str(coverage.id),
            decision="accepted",
            reviewer_id=reviewer_id,
            reason=_coverage_reason(group),
            expected_cardinality=len(group["remaining"]),
        )))
        actions.append({
            "ticker": ticker,
            "gate": "completeness",
            "target_id": str(coverage.id),
            "decision": "accepted",
            "reason_code": "reconciled_source_roster_cardinality",
            "expected_cardinality": len(group["remaining"]),
            "artifact": str(path.resolve()),
        })
    return {
        "schema": EXECUTION_SCHEMA,
        "execution_status": "prepared",
        "reviewer_id": reviewer_id,
        "corpus_id": EXPECTED_CORPUS_ID,
        "db_write_performed": False,
        "candidate_action_count": sum(item["gate"] == "relation" for item in actions),
        "coverage_action_count": sum(item["gate"] == "completeness" for item in actions),
        "actions": actions,
    }


def _artifact_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _latest_relation_review(candidate: KnowledgeRelationCandidate, alias: str):
    return (
        KnowledgeRelationReviewDecision.objects.using(alias)
        .filter(candidate=candidate)
        .order_by("-created_at", "-id")
        .first()
    )


def _latest_coverage_review(coverage: KnowledgeRelationSetCoverage, alias: str):
    return (
        KnowledgeRelationSetReviewDecision.objects.using(alias)
        .filter(coverage=coverage)
        .order_by("-created_at", "-id")
        .first()
    )


def _repeat_audit_is_exact(
    group: Mapping[str, Any],
    record: Mapping[str, Any],
    artifact_dir: Path,
    *,
    reviewer_id: str,
    alias: str,
) -> bool:
    """Allow a no-op only when all prior append-only audits match this run."""

    for candidate in group["candidates"]:
        row = next(row for row in record["candidates"] if str(row["candidate_id"]) == str(candidate.id))
        decision, reason_code = _candidate_action(record, row)
        reason = _candidate_reason(decision)
        path = _artifact_path(artifact_dir, str(group["ticker"]), "relation", str(candidate.id), decision)
        if not path.is_file():
            return False
        review = _latest_relation_review(candidate, alias)
        if (
            review is None
            or str(review.decision) != decision
            or str(review.reviewer_id) != reviewer_id
            or str(review.reason_code) != reason_code
            or str(review.artifact_path) != str(path.resolve())
            or str(review.artifact_sha256) != _artifact_sha256(path)
        ):
            return False
    coverage = group["coverage"]
    path = _artifact_path(artifact_dir, str(group["ticker"]), "completeness", str(coverage.id), "accepted")
    review = _latest_coverage_review(coverage, alias)
    return bool(
        path.is_file()
        and review is not None
        and str(review.decision) == "accepted"
        and str(review.reviewer_id) == reviewer_id
        and str(review.reason_code) == "reconciled_source_roster_cardinality"
        and str(review.artifact_path) == str(path.resolve())
        and str(review.artifact_sha256) == _artifact_sha256(path)
        and review.expected_cardinality == len(group["remaining"])
    )


def apply_groups(
    records: Mapping[str, Mapping[str, Any]],
    live_groups: Sequence[Mapping[str, Any]],
    artifact_dir: Path,
    *,
    reviewer_id: str,
    alias: str,
) -> dict[str, Any]:
    applied_candidates = 0
    applied_coverages = 0
    for group in live_groups:
        if group.get("already_applied"):
            if not _repeat_audit_is_exact(
                group,
                records[str(group.get("target_key") or group["ticker"])],
                artifact_dir,
                reviewer_id=reviewer_id,
                alias=alias,
            ):
                raise GovernanceScopeExecutionError(
                    f"already-applied state lacks exact prior audit artifacts for {group['ticker']}"
                )
            continue
        ticker = str(group["ticker"])
        record = records[str(group.get("target_key") or ticker)]
        for candidate in group["candidates"]:
            row = next(row for row in record["candidates"] if str(row["candidate_id"]) == str(candidate.id))
            decision, reason_code = _candidate_action(record, row)
            reason = _candidate_reason(decision)
            path = _artifact_path(artifact_dir, ticker, "relation", str(candidate.id), decision)
            artifact = load_review_artifact(
                path,
                gate="relation",
                target_id=str(candidate.id),
                decision=decision,
                reviewer_id=reviewer_id,
                reason=reason,
            )
            candidate.review_status = decision
            candidate.graph_eligible = False
            candidate.ineligibility_code = "relation_rejected" if decision == "rejected" else "gate_refresh_required"
            candidate.save(using=alias, update_fields=["review_status", "graph_eligible", "ineligibility_code"])
            refresh_candidate_gate_state(candidate, database_alias=alias)
            KnowledgeRelationReviewDecision.objects.using(alias).create(
                candidate=candidate,
                decision=decision,
                reviewer_id=reviewer_id,
                reason_code=reason_code,
                reason=reason,
                artifact_path=str(artifact.path),
                artifact_sha256=artifact.sha256,
                metadata={
                    "scope_reconciliation": True,
                    "source_version_id": record["source_version_id"],
                    "source_chunk_id": record["source_evidence"]["roster_chunk_id"],
                    "evidence_artifacts": artifact.payload["evidence_artifacts"],
                },
            )
            applied_candidates += 1
        coverage = KnowledgeRelationSetCoverage.objects.using(alias).select_for_update().get(pk=group["coverage"].id)
        expected = len(group["remaining"])
        reason = _coverage_reason(group)
        path = _artifact_path(artifact_dir, ticker, "completeness", str(coverage.id), "accepted")
        artifact = load_review_artifact(
            path,
            gate="completeness",
            target_id=str(coverage.id),
            decision="accepted",
            reviewer_id=reviewer_id,
            reason=reason,
        )
        previous_evidence = coverage.evidence
        coverage.expected_cardinality = expected
        coverage.extracted_cardinality = expected
        coverage.completeness_status = GraphCompletenessStatus.COMPLETE
        coverage.review_status = GraphReviewStatus.ACCEPTED
        coverage.evidence = [
            {
                "chunk_id": record["source_evidence"]["roster_chunk_id"],
                "candidate_id": str(candidate.id),
                "document_version_id": record["source_version_id"],
            }
            for candidate in group["remaining"]
        ]
        coverage.save(
            using=alias,
            update_fields=[
                "expected_cardinality",
                "extracted_cardinality",
                "completeness_status",
                "review_status",
                "evidence",
            ],
        )
        KnowledgeRelationSetReviewDecision.objects.using(alias).create(
            coverage=coverage,
            decision=GraphReviewStatus.ACCEPTED,
            expected_cardinality=expected,
            reviewer_id=reviewer_id,
            reason_code="reconciled_source_roster_cardinality",
            reason=reason,
            artifact_path=str(artifact.path),
            artifact_sha256=artifact.sha256,
            metadata={
                "scope_reconciliation": True,
                "source_version_id": record["source_version_id"],
                "source_chunk_id": record["source_evidence"]["roster_chunk_id"],
                "previous_evidence": previous_evidence,
                "rejected_candidate_ids": sorted(group["excluded_ids"]),
                "evidence_artifacts": artifact.payload["evidence_artifacts"],
            },
        )
        applied_coverages += 1
    return {
        "schema": EXECUTION_SCHEMA,
        "execution_status": "applied",
        "reviewer_id": reviewer_id,
        "corpus_id": EXPECTED_CORPUS_ID,
        "db_write_performed": True,
        "candidate_action_count": applied_candidates,
        "coverage_action_count": applied_coverages,
        "publishable": False,
        "publishability_note": "Issuer/entity identity and source gates remain outside this scoped command.",
    }
