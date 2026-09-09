"""Produce read-only, source-local governance scope recommendations.

This is intentionally separate from the exact graph review-plan writer.  The
five deferred groups contain a mechanically identifiable accounting row (and,
for MHC, a board-chair/legal-representative row) inside an executive candidate
group.  The exact plan contract has no candidate exclusion field, so emitting
an approval plan would approve the wrong cardinality.  This command records
pending-only exclusion recommendations and evidence for a human/main review.

No review decisions, corrections, coverage updates, or other database writes
are performed.  It does not invoke an LLM or an apply command.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
SCRIPTS_DIR = REPO_ROOT / "scripts"
for path in (BACKEND_DIR, SCRIPTS_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from propose_r3_source_reviews import (  # noqa: E402
    EXPECTED_CORPUS_ID,
    EXPECTED_DB_HOST,
    EXPECTED_DB_NAME,
    EXPECTED_DB_PORT,
    HAS_EXECUTIVE,
    _assert_fresh_output_dir,
    _assert_local_eval_db,
    _candidate_attributes,
    _candidate_name,
    _candidate_source_chunk_id,
    _candidate_version_id,
    _chunk_content_hash,
    _fold,
    _metadata,
    _source_temporal,
    inspect_roster_table,
    normalize_identity_name,
)

SCHEMA = "ai-knowledge-r3-governance-scope-reconciliation/v1"
REVIEWER_ID = "codex-local-governance-scope-reconciliation-luna-high"
RIGHTS_POLICY = "approved-test"
RIGHTS_SCOPE = "local-development-only"
KNOWN_AS_OF = "2026-09-09T23:59:59+07:00"
DEFAULT_OUTPUT_DIR = Path("output/ai_chat_eval/r3_governance_scope_reconciliation_20260909")
TARGETS: Mapping[str, Mapping[str, Any]] = {
    "CHP": {
        "version_id": "sha256:f45b67e3539e4cd475094e97e0ad5241ac536ae9a3721ee12ce1fccd78162950",
        "case_id": "r3q-3976d404f6b3b4d9c4e5cba2",
        "period": "2025-12-31",
    },
    "VID": {
        "version_id": "sha256:13363759c447a2c4b036da101d3894bd917dd1145ea908f321388d0d0fd7ac34",
        "case_id": "r3q-8e14ebfa580ae76388b8c0d4",
        "period": "2024-12-31",
    },
    "SVT": {
        "version_id": "sha256:3facadae8c59d546ed16b77ae480181e4c05df530c091e31962c506e39609ef3",
        "case_id": "r3q-8db6b69b4c4137f998812f5a",
        "period": "2024-12-31",
    },
    "DLG": {
        "version_id": "sha256:3e5988008139f788026ea78b55c9085370ab3938d5c4c5c7ddcbf98d9b7eebc8",
        "case_id": "r3q-86031f369978b273bf412416",
        "period": "2025-12-31",
    },
    "MHC": {
        "version_id": "sha256:de9bd6194b04f838656ead6cab1f15e0523e18607419968bcf202df75dd84379",
        "case_id": "r3q-54096bdecf65c51897bf6dff",
        "period": "2024-12-31",
    },
}
PROSPECTIVE_TARGET_SETS: Mapping[str, Mapping[str, Mapping[str, Any]]] = {
    "pdv": {
        "PDV:2025-12-31": {
            "ticker": "PDV",
            "version_id": "sha256:8dd75bfd33cbe3bfb6ce0cb0cb02a8a980c3cced40b75e51bc872c2edcc74eb5",
            "case_id": "r3q-pdv-2025-ktt-scope",
            "period": "2025-12-31",
            "predicate": "HAS_EXECUTIVE",
        },
    },
    "lhg": {
        "LHG:2024-12-31": {
            "ticker": "LHG",
            "version_id": "sha256:85707780115af3c935e7fb0bf949174fcb130709360f933265c2eea5625cd884",
            "case_id": "r3q-lhg-2024-board-secretary",
            "period": "2024-12-31",
            "predicate": "HAS_BOARD_MEMBER",
        },
        "LHG:2025-12-31": {
            "ticker": "LHG",
            "version_id": "sha256:999250f2b9164e17a74d79fbb3bfeb3c51deec4a06c25d601f50ae366deabe59",
            "case_id": "r3q-lhg-2025-board-secretary",
            "period": "2025-12-31",
            "predicate": "HAS_BOARD_MEMBER",
        },
    },
}

_HONORIFIC_RE = re.compile(r"^(?:ông|bà|mr\.?|ms\.?|mrs\.?)\s+", re.IGNORECASE)


def _json_default(value: Any) -> str:
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, default=_json_default) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _raw_cells(raw_line: str) -> list[str]:
    return [cell.strip() for cell in str(raw_line).strip().strip("|").split("|")]


def candidate_role(candidate: Any) -> str:
    attrs = _candidate_attributes(candidate)
    for key in ("role", "qualifier", "relation_role", "position"):
        if attrs.get(key):
            return str(attrs[key]).strip()
    cells = _raw_cells(str(attrs.get("raw_line") or ""))
    return cells[1] if len(cells) == 2 else ""


def pending_exclusion_reason(role: str, predicate: str = HAS_EXECUTIVE) -> str | None:
    """Return only literal, non-inferential non-executive classifications."""

    folded = _fold(role)
    if predicate == HAS_EXECUTIVE and "ke toan truong" in folded:
        return "literal_role_is_chief_accountant_not_executive"
    if predicate == HAS_EXECUTIVE and "truong phong tc kt" in folded and "ke toan" in folded:
        return "literal_role_is_finance_accounting_department_head_not_executive"
    if predicate == HAS_EXECUTIVE and "phu trach ke toan" in folded and "tong giam doc" not in folded:
        return "literal_role_is_accounting_head_not_executive"
    if predicate == HAS_EXECUTIVE and "chu tich hdqt" in folded and not re.search(r"(?:tong|pho) giam doc", folded):
        return "literal_role_is_board_chair_legal_representative_not_executive"
    if predicate == "HAS_BOARD_MEMBER" and "thu ky" in folded and not re.search(
        r"(?:thanh vien|chu tich|pho chu tich)", folded
    ):
        return "literal_role_is_board_secretary_not_board_member"
    return None


def _candidate_evidence(candidate: Any, source_chunk: Any) -> dict[str, Any]:
    raw_line = str(_candidate_attributes(candidate).get("raw_line") or "")
    return {
        "candidate_id": str(candidate.id),
        "status": str(candidate.review_status),
        "display_name": _candidate_name(candidate),
        "strict_normalized_name": normalize_identity_name(_candidate_name(candidate)),
        "role_literal": candidate_role(candidate),
        "reporting_period_end": candidate.reporting_period_end.isoformat() if candidate.reporting_period_end else None,
        "source_version_id": _candidate_version_id(candidate),
        "source_chunk_id": _candidate_source_chunk_id(candidate),
        "raw_line": raw_line,
        "raw_line_exactly_in_source": bool(raw_line and raw_line in str(source_chunk.content)),
        "current_graph_eligible": bool(candidate.graph_eligible),
        "current_ineligibility_code": str(candidate.ineligibility_code),
    }


def _coverage_evidence(
    coverages: Sequence[Any], subject_id: str, predicate: str, period_end: date
) -> list[dict[str, Any]]:
    return [
        {
            "coverage_id": str(row.id),
            "subject_id": str(row.subject_id),
            "predicate": str(row.predicate),
            "reporting_period_end": row.reporting_period_end.isoformat() if row.reporting_period_end else None,
            "expected_cardinality": row.expected_cardinality,
            "extracted_cardinality": row.extracted_cardinality,
            "completeness_status": str(row.completeness_status),
            "review_status": str(row.review_status),
        }
        for row in coverages
        if (
            str(row.subject_id) == subject_id
            and str(row.predicate) == predicate
            and row.reporting_period_end == period_end
        )
    ]


def reconcile_group(
    version: Any,
    candidates: Sequence[Any],
    chunks: Sequence[Any],
    coverages: Sequence[Any],
    *,
    target_key: str | None = None,
    target: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    ticker = str(version.document.ticker)
    target = target or TARGETS[ticker]
    predicate = str(target.get("predicate", HAS_EXECUTIVE))
    period_end = date.fromisoformat(str(target["period"]))
    version_chunks = [chunk for chunk in chunks if str(chunk.version_id) == str(version.id)]
    chunks_by_id = {str(chunk.chunk_id): chunk for chunk in version_chunks}
    chunk_ids = sorted({_candidate_source_chunk_id(candidate) for candidate in candidates})
    roster_chunk = chunks_by_id.get(chunk_ids[0]) if len(chunk_ids) == 1 else None
    inspection = inspect_roster_table(
        str(roster_chunk.content) if roster_chunk is not None else "",
        predicate,
        expected_period_end=period_end,
        report_type=str(version.document.report_type),
        chunk_id=str(roster_chunk.chunk_id) if roster_chunk is not None else None,
    )
    literal_rows = [
        {
            "name_literal": row.name,
            "strict_normalized_name": row.normalized_name,
            "role_literal": row.qualifier,
            "raw_line": row.raw_line,
        }
        for row in inspection.rows
    ]
    candidate_rows = [_candidate_evidence(candidate, roster_chunk) for candidate in candidates] if roster_chunk else []
    candidate_names = {row["strict_normalized_name"] for row in candidate_rows}
    literal_names = {row["strict_normalized_name"] for row in literal_rows}
    pending_exclusions = []
    for row in candidate_rows:
        reason = pending_exclusion_reason(row["role_literal"], predicate)
        if reason:
            pending_exclusions.append({
                "candidate_id": row["candidate_id"],
                "current_status": row["status"],
                "predicate": predicate,
                "action": "exclude_from_pending_governance_scope",
                "reason_code": reason,
                "reason": f"Source row role is {row['role_literal']!r}; do not accept this row under {predicate}.",
                "source_chunk_id": row["source_chunk_id"],
                "raw_line": row["raw_line"],
                "strict_normalized_name": row["strict_normalized_name"],
            })
    remaining_names = sorted(candidate_names - {row["strict_normalized_name"] for row in pending_exclusions})
    source_temporal_chunk, publication_date, temporal_blockers, sentence, _context = _source_temporal(version, version_chunks)
    disclosure_id = str(source_temporal_chunk.chunk_id) if source_temporal_chunk is not None else None
    metadata = _metadata(version.source_metadata)
    subject = candidates[0].subject if candidates else None
    subject_id = str(subject.id) if subject is not None else ""
    source_hash_verified = bool(roster_chunk and _chunk_content_hash(roster_chunk))
    blockers = [
        "exact_plan_schema_has_no_candidate_exclusion_field",
        "pending_only_main_review_required",
        "coverage_expected_cardinality_not_reconciled",
    ]
    blockers.extend(f"source_temporal:{code}" for code in temporal_blockers)
    blockers.extend(inspection.blockers)
    if len(candidates) != len(literal_rows):
        blockers.append("candidate_and_literal_row_counts_do_not_match")
    if candidate_names != literal_names:
        blockers.append("strict_normalized_names_do_not_match")
    if not source_hash_verified:
        blockers.append("roster_source_chunk_hash_unverified")
    if any(row["status"] not in {"pending", "accepted"} for row in candidate_rows):
        blockers.append("candidate_status_not_pending_or_alreadyaccepted")
    return {
        "schema": SCHEMA,
        "ticker": ticker,
        "target_key": target_key or ticker,
        "corpus_id": str(getattr(version.document, "corpus_id", EXPECTED_CORPUS_ID)),
        "case_id": target["case_id"],
        "source_version_id": str(version.version_id),
        "source_file": str(version.source_file),
        "reporting_period_end": target["period"],
        "predicate": predicate,
        "source_sha256": str(version.source_sha256),
        "content_sha256": str(version.content_sha256),
        "parser_version": str(version.parser_version),
        "normalizer_version": str(version.normalizer_version),
        "chunker_version": str(version.chunker_version),
        "proposal_status": "blocked_pending_only_scope_reconciliation",
        "source_evidence": {
            "roster_chunk_id": str(roster_chunk.chunk_id) if roster_chunk is not None else None,
            "roster_official_url": f"urn:local-md:chunk:{roster_chunk.chunk_id}" if roster_chunk is not None else None,
            "roster_page_start": getattr(roster_chunk, "page_start", None) if roster_chunk is not None else None,
            "roster_page_end": getattr(roster_chunk, "page_end", None) if roster_chunk is not None else None,
            "roster_content_sha256": str(roster_chunk.content_sha256) if roster_chunk is not None else None,
            "roster_content_hash_verified": source_hash_verified,
            "table_heading": inspection.table_heading,
            "literal_rows": literal_rows,
            "disclosure_chunk_id": disclosure_id,
            "disclosure_content_sha256": str(source_temporal_chunk.content_sha256) if source_temporal_chunk is not None else None,
            "official_url": f"urn:local-md:chunk:{disclosure_id}" if disclosure_id else None,
            "publication_date": publication_date.isoformat() if publication_date else None,
            "disclosure_sentence": sentence,
            "issuer_metadata_name": metadata.get("company_name"),
            "issuer_metadata_ticker": metadata.get("ticker"),
        },
        "cardinality": {
            "literal_source_row_count": len(literal_rows),
            "candidate_row_count": len(candidate_rows),
            "strict_name_match_count": len(candidate_names & literal_names),
            "recommended_exclusion_count": len(pending_exclusions),
            "recommended_remaining_executive_count": len(remaining_names),
            "coverage_rows": _coverage_evidence(coverages, subject_id, predicate, period_end),
        },
        "candidates": candidate_rows,
        "pending_only_exclusions": pending_exclusions,
        "predicate_corrections": [],
        "exact_review_plan": None,
        "blockers": sorted(set(blockers)),
        "scope_guard": {
            "preserve_unrelated_reviewed_scopes": ["AGG", "TDW"],
            "already_accepted_board_scope_not_recreated": ticker == "MHC",
        },
    }


def build_reconciliation(
    inputs: Mapping[str, Any],
    dispositions: Sequence[Mapping[str, Any]],
    targets: Mapping[str, Mapping[str, Any]] = TARGETS,
) -> list[dict[str, Any]]:
    versions = {str(version.version_id): version for version in inputs["versions"]}
    candidates_by_version: defaultdict[str, list[Any]] = defaultdict(list)
    for candidate in inputs["candidates"]:
        candidates_by_version[str(candidate.source_version_id)].append(candidate)
    chunks = list(inputs["chunks"])
    coverage_by_subject = defaultdict(list)
    for coverage in inputs["coverages"]:
        coverage_by_subject[str(coverage.subject_id)].append(coverage)
    disposition_by_case = {str(row.get("case_id")): row for row in dispositions}
    records = []
    for target_key, target in targets.items():
        ticker = str(target.get("ticker", target_key)).upper()
        version = versions.get(str(target["version_id"]))
        if version is None:
            raise RuntimeError(f"target source version missing: {ticker} {target['version_id']}")
        group = [
            candidate for candidate in candidates_by_version.get(str(version.id), [])
            if str(candidate.predicate) == str(target.get("predicate", HAS_EXECUTIVE))
            and str(candidate.reporting_period_end) == str(target["period"])
        ]
        record = reconcile_group(
            version,
            group,
            chunks,
            coverage_by_subject[str(group[0].subject_id)] if group else [],
            target_key=target_key,
            target=target,
        )
        record["stored_disposition"] = disposition_by_case.get(str(target["case_id"]))
        if record["stored_disposition"] is None:
            record["blockers"].append("stored_disposition_missing")
        records.append(record)
    return records


def _load_dispositions(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return list(payload.get("dispositions", []))


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus-id", default=EXPECTED_CORPUS_ID)
    parser.add_argument("--settings-module", default="config.settings_chat_r2_e2e")
    parser.add_argument("--dispositions", type=Path, default=Path("evaluation/graph/r3_review_dispositions.json"))
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--target-set", choices=("historical", "pdv", "lhg"), default="historical")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    output_dir = args.output_dir.resolve()
    _assert_fresh_output_dir(output_dir)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", args.settings_module)
    import django

    django.setup()
    from ai_knowledge.db_router import knowledge_database_alias
    from propose_r3_source_reviews import _load_read_only_inputs

    alias = knowledge_database_alias()
    _assert_local_eval_db(alias)
    targets = TARGETS if args.target_set == "historical" else PROSPECTIVE_TARGET_SETS[args.target_set]
    inputs = _load_read_only_inputs(
        alias,
        args.corpus_id,
        {str(target.get("ticker", key)).upper() for key, target in targets.items()},
    )
    dispositions = _load_dispositions((REPO_ROOT / args.dispositions).resolve() if not args.dispositions.is_absolute() else args.dispositions)
    records = build_reconciliation(inputs, dispositions, targets)
    reconciliation_dir = output_dir / "pending_only_reconciliations"
    blocker_dir = output_dir / "blockers"
    for record in records:
        filename = f"{record['ticker']}_{record['source_version_id'].removeprefix('sha256:')}.json"
        _write_json(reconciliation_dir / filename, record)
        _write_json(blocker_dir / filename, {
            "schema": SCHEMA,
            "proposal_status": record["proposal_status"],
            "ticker": record["ticker"],
            "source_version_id": record["source_version_id"],
            "reporting_period_end": record["reporting_period_end"],
            "predicate": record["predicate"],
            "blockers": record["blockers"],
            "cardinality": record["cardinality"],
            "pending_only_exclusions": record["pending_only_exclusions"],
            "source_evidence": record["source_evidence"],
        })
    result = {
        "schema": SCHEMA,
        "proposal_status": "blocked_pending_only_scope_reconciliation",
        "mode": "read-only-db-dry-run",
        "reviewer_id": REVIEWER_ID,
        "rights_policy": RIGHTS_POLICY,
        "rights_scope": RIGHTS_SCOPE,
        "known_as_of": KNOWN_AS_OF,
        "database": {"alias": alias, "host": EXPECTED_DB_HOST, "port": EXPECTED_DB_PORT, "name": EXPECTED_DB_NAME},
        "corpus_id": args.corpus_id,
            "target_tickers": sorted({str(target.get("ticker", key)).upper() for key, target in targets.items()}),
            "target_keys": sorted(targets),
        "preserved_tickers": ["AGG", "TDW"],
        "source_count": len(records),
        "draft_plan_count": 0,
        "pending_only_reconciliation_count": len(records),
        "output_reconciliations": str(reconciliation_dir),
        "output_blockers": str(blocker_dir),
        "db_write_performed": False,
        "external_ai_called": False,
        "records": records,
    }
    _write_json(output_dir / "readiness.json", result)
    print(json.dumps({key: value for key, value in result.items() if key != "records"}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
