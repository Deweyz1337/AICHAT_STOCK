from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


REVIEW_BOOLEAN_FIELDS = (
    "boundary_correct",
    "note_context_correct",
    "unit_correct",
    "grouping_correct",
    "row_labels_correct",
)
ALLOWED_DECISIONS = {"accept", "reject", "adjudication_required"}


def _canonical_hash(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _load_role(directory: Path) -> tuple[dict[str, dict], list[str]]:
    cases: dict[str, dict] = {}
    failures: list[str] = []
    for path in sorted(directory.glob("batch_*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        for case in payload.get("cases", []):
            case_id = case["case_id"]
            immutable = {
                key: value
                for key, value in case.items()
                if key not in {"review", "immutable_payload_sha256"}
            }
            if _canonical_hash(immutable) != case.get("immutable_payload_sha256"):
                failures.append(f"immutable_hash_mismatch:{path.name}:{case_id}")
            if case_id in cases:
                failures.append(f"duplicate_case:{case_id}")
            cases[case_id] = case
    return cases, failures


def _complete(review: dict) -> bool:
    return (
        all(isinstance(review.get(field), bool) for field in REVIEW_BOOLEAN_FIELDS)
        and review.get("decision") in ALLOWED_DECISIONS
        and bool(str(review.get("reviewer") or "").strip())
        and bool(str(review.get("reviewed_at") or "").strip())
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--assignment-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--adjudication-output", required=True, type=Path)
    args = parser.parse_args()
    role_a, failures_a = _load_role(args.assignment_dir / "reviewer_a")
    role_b, failures_b = _load_role(args.assignment_dir / "reviewer_b")
    failures = failures_a + failures_b
    if set(role_a) != set(role_b):
        failures.append("reviewer_case_sets_differ")
    case_ids = sorted(set(role_a) & set(role_b))
    pending = [
        case_id
        for case_id in case_ids
        if not _complete(role_a[case_id]["review"])
        or not _complete(role_b[case_id]["review"])
    ]
    reviewer_ids_a = {
        str(case["review"].get("reviewer") or "").strip()
        for case in role_a.values()
        if str(case["review"].get("reviewer") or "").strip()
    }
    reviewer_ids_b = {
        str(case["review"].get("reviewer") or "").strip()
        for case in role_b.values()
        if str(case["review"].get("reviewer") or "").strip()
    }
    if not pending:
        if len(reviewer_ids_a) != 1 or len(reviewer_ids_b) != 1:
            failures.append("each_role_must_have_one_reviewer_id")
        elif reviewer_ids_a == reviewer_ids_b:
            failures.append("reviewer_ids_must_be_distinct")

    agreements = []
    disagreements = []
    for case_id in case_ids:
        if case_id in pending:
            continue
        review_a = role_a[case_id]["review"]
        review_b = role_b[case_id]["review"]
        comparable_a = {
            field: review_a[field] for field in (*REVIEW_BOOLEAN_FIELDS, "decision")
        }
        comparable_b = {
            field: review_b[field] for field in (*REVIEW_BOOLEAN_FIELDS, "decision")
        }
        if comparable_a == comparable_b:
            agreements.append(case_id)
        else:
            disagreements.append(case_id)

    adjudication_cases = [
        {
            "case_id": case_id,
            "immutable_payload_sha256": role_a[case_id]["immutable_payload_sha256"],
            "document": role_a[case_id]["document"],
            "table": role_a[case_id]["table"],
            "reviewer_a": role_a[case_id]["review"],
            "reviewer_b": role_b[case_id]["review"],
            "adjudication": {
                "decision": None,
                "adjudicator": None,
                "adjudicated_at": None,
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
        else "independent_review_complete"
    )
    report = {
        "schema": "ai-knowledge-note-table-independent-review-status/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "promotion_eligible": status == "independent_review_complete",
        "summary": {
            "case_count": len(case_ids),
            "pending_count": len(pending),
            "agreement_count": len(agreements),
            "disagreement_count": len(disagreements),
            "failure_count": len(failures),
        },
        "failures": failures,
        "pending_case_ids": pending,
        "disagreement_case_ids": disagreements,
    }
    adjudication = {
        "schema": "ai-knowledge-note-table-adjudication/v1",
        "generated_at": report["generated_at"],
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
