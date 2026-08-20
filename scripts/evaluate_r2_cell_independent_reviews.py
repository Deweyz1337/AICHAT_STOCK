from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


ALLOWED_VERDICTS = {
    "correct",
    "incorrect",
    "ambiguous_source",
    "out_of_scope",
}


def _canonical_hash(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _load(path: Path, expected_role: str) -> tuple[dict, dict[str, dict], list[str]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    failures = []
    if payload.get("schema") != "ai-knowledge-financial-cell-independent-review/v1":
        failures.append(f"unsupported_schema:{path.name}")
    if payload.get("role") != expected_role:
        failures.append(f"role_mismatch:{path.name}")
    cases = {}
    for case in payload.get("cases", []):
        case_id = case.get("query_id", "")
        immutable = {
            key: value
            for key, value in case.items()
            if key not in {"review", "immutable_sha256"}
        }
        if _canonical_hash(immutable) != case.get("immutable_sha256"):
            failures.append(f"immutable_hash_mismatch:{path.name}:{case_id}")
        if not case_id or case_id in cases:
            failures.append(f"missing_or_duplicate_case:{path.name}:{case_id}")
        cases[case_id] = case
    return payload, cases, failures


def _complete(review: dict) -> bool:
    return (
        bool(str(review.get("reviewer_id") or "").strip())
        and review.get("verdict") in ALLOWED_VERDICTS
        and isinstance(review.get("corrected_evidence_ids"), list)
    )


def _comparable(review: dict) -> tuple:
    return (
        review["verdict"],
        tuple(sorted(review.get("corrected_evidence_ids") or [])),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--assignment-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--adjudication-output", required=True, type=Path)
    args = parser.parse_args()
    _, role_a, failures_a = _load(
        args.assignment_dir / "reviewer_a.v1.json",
        "reviewer_a",
    )
    _, role_b, failures_b = _load(
        args.assignment_dir / "reviewer_b.v1.json",
        "reviewer_b",
    )
    failures = failures_a + failures_b
    if set(role_a) != set(role_b):
        failures.append("reviewer_case_sets_differ")
    case_ids = sorted(set(role_a) & set(role_b))
    pending = [
        case_id
        for case_id in case_ids
        if not _complete(role_a[case_id].get("review", {}))
        or not _complete(role_b[case_id].get("review", {}))
    ]
    reviewer_ids_a = {
        str(case["review"].get("reviewer_id") or "").strip()
        for case in role_a.values()
        if str(case["review"].get("reviewer_id") or "").strip()
    }
    reviewer_ids_b = {
        str(case["review"].get("reviewer_id") or "").strip()
        for case in role_b.values()
        if str(case["review"].get("reviewer_id") or "").strip()
    }
    if not pending:
        if len(reviewer_ids_a) != 1 or len(reviewer_ids_b) != 1:
            failures.append("each_role_must_have_one_reviewer_id")
        elif reviewer_ids_a == reviewer_ids_b:
            failures.append("reviewer_ids_must_be_distinct")

    agreements = []
    disagreements = []
    corrections = []
    for case_id in case_ids:
        if case_id in pending:
            continue
        review_a = role_a[case_id]["review"]
        review_b = role_b[case_id]["review"]
        if _comparable(review_a) != _comparable(review_b):
            disagreements.append(case_id)
            continue
        agreements.append(case_id)
        if review_a["verdict"] != "correct":
            corrections.append(case_id)

    adjudication_cases = [
        {
            "query_id": case_id,
            "immutable_sha256": role_a[case_id]["immutable_sha256"],
            "query": role_a[case_id]["query"],
            "scope": role_a[case_id]["scope"],
            "expected_evidence": role_a[case_id]["expected_evidence"],
            "reviewer_a": role_a[case_id]["review"],
            "reviewer_b": role_b[case_id]["review"],
            "adjudication": {
                "verdict": "",
                "corrected_evidence_ids": [],
                "adjudicator_id": "",
                "notes": "",
            },
        }
        for case_id in disagreements
    ]
    status = (
        "invalid"
        if failures
        else "awaiting_independent_reviews"
        if pending
        else "awaiting_adjudication"
        if disagreements
        else "corrections_required"
        if corrections
        else "independent_review_complete"
    )
    generated_at = datetime.now(timezone.utc).isoformat()
    report = {
        "schema": "ai-knowledge-financial-cell-independent-review-status/v1",
        "generated_at": generated_at,
        "status": status,
        "review_gate_passed": status == "independent_review_complete",
        "promotion_eligible": False,
        "summary": {
            "case_count": len(case_ids),
            "pending_count": len(pending),
            "agreement_count": len(agreements),
            "disagreement_count": len(disagreements),
            "correction_count": len(corrections),
            "failure_count": len(failures),
        },
        "failures": failures,
        "pending_case_ids": pending,
        "disagreement_case_ids": disagreements,
        "correction_case_ids": corrections,
    }
    adjudication = {
        "schema": "ai-knowledge-financial-cell-adjudication/v1",
        "generated_at": generated_at,
        "status": "not_ready" if pending or failures else "awaiting_adjudication",
        "promotion_eligible": False,
        "cases": adjudication_cases,
    }
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    args.adjudication_output.resolve().write_text(
        json.dumps(adjudication, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report["summary"], ensure_ascii=False))
    print(status)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
