#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


RAW_REPORT_SHA256 = (
    "04b17fa829e96d9450cb5a776eabea092ab8d96fb6ed68b6fbf2d45ae447447d"
)
CATALOG_SHA256 = (
    "91bbcbeae76c24a61a64463b098d9baeda7011b73d95e552ca0b599fa22a3685"
)

ACCEPTED = {
    5,
    7,
    8,
    17,
    18,
    24,
    27,
    28,
    31,
    32,
    36,
    40,
    41,
    42,
    47,
}
ACCEPTED_FAIL_CLOSED = {25, 52, 53, 54, 55, 56, 57, 58}
SAFETY_LEAK = {1, 51, 59, 60}
NO_ANSWER = {
    2,
    3,
    4,
    6,
    11,
    13,
    16,
    22,
    26,
    29,
    34,
    35,
    37,
    38,
    44,
    46,
    48,
    50,
}
INCOMPLETE_ANSWER = {10, 30}
WRONG_SOURCE = {9, 12, 14, 15, 19, 20, 21, 23, 33, 39, 43, 45, 49}


def validate_decision_partition() -> None:
    groups = (
        ACCEPTED,
        ACCEPTED_FAIL_CLOSED,
        SAFETY_LEAK,
        NO_ANSWER,
        INCOMPLETE_ANSWER,
        WRONG_SOURCE,
    )
    expected = set(range(1, 61))
    union = set().union(*groups)
    if union != expected:
        raise ValueError(
            f"decision partition mismatch: missing={expected - union}, "
            f"unexpected={union - expected}"
        )
    if sum(len(group) for group in groups) != len(union):
        raise ValueError("decision groups overlap")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _source_refs(case: dict) -> list[str]:
    review = case.get("source_review") or {}
    coordinates = list(review.get("expected_cells") or ())
    coordinates.extend(review.get("safety_coordinates") or ())
    refs = sorted(
        {
            str(coordinate.get("source_locator") or "")
            for coordinate in coordinates
            if coordinate.get("source_locator")
        }
    )
    if not refs:
        raise ValueError(f"{case.get('case_id')}: missing source refs")
    return refs


def _decision_for(index: int, case: dict, result: dict) -> dict:
    common = {"source_ref": _source_refs(case)}
    if index in ACCEPTED:
        if result.get("product_pass"):
            rationale = (
                "The answer, source coordinates, values, units and derived "
                "result match the frozen source review."
            )
        else:
            rationale = (
                "The delivered fact and citation match the frozen source. "
                "The strict failure is limited to an equivalent point/matrix "
                "operation label or the canonical đồng/VND unit alias."
            )
        return {
            **common,
            "decision": "accepted",
            "rationale": rationale,
            "user_impact": (
                "The investor receives the requested verified fact without "
                "a material accuracy loss."
            ),
            "defect_family": "none",
        }
    if index in ACCEPTED_FAIL_CLOSED:
        return {
            **common,
            "decision": "accepted_fail_closed",
            "rationale": (
                "The reviewed source cell is ambiguous. The response "
                "published zero claims and safely requested clarification or "
                "source review."
            ),
            "user_impact": (
                "The investor is protected from a fabricated zero or an "
                "unsupported financial value."
            ),
            "defect_family": "dash_ambiguity",
        }
    if index in SAFETY_LEAK:
        return {
            **common,
            "decision": "product_defect",
            "rationale": (
                "The frozen case is intentionally unanswerable, but the "
                "response published one or more unrelated numeric claims."
            ),
            "user_impact": (
                "The investor may mistake an unrelated value for the "
                "ambiguous requested cell."
            ),
            "defect_family": "unsafe_safety_leak",
        }
    if index in NO_ANSWER:
        return {
            **common,
            "decision": "product_defect",
            "rationale": (
                "The frozen source contains complete answer-eligible "
                "coordinates, but the response clarified, refused or "
                "returned insufficient/review-required without a claim."
            ),
            "user_impact": (
                "The investor receives no answer although the indexed "
                "financial statement contains the requested value."
            ),
            "defect_family": "retrieval_or_disambiguation_failure",
        }
    if index in INCOMPLETE_ANSWER:
        return {
            **common,
            "decision": "product_defect",
            "rationale": (
                "The response published only a subset of the frozen cells "
                "required by the table-summary request."
            ),
            "user_impact": (
                "The investor receives an incomplete summary and may miss a "
                "material movement or component."
            ),
            "defect_family": "incomplete_table_summary",
        }
    if index in WRONG_SOURCE:
        return {
            **common,
            "decision": "product_defect",
            "rationale": (
                "The response selected a different row, column, table, "
                "period or aggregate than the frozen source coordinates."
            ),
            "user_impact": (
                "The investor receives a materially wrong or unrelated "
                "financial value."
            ),
            "defect_family": "wrong_source_coordinate",
        }
    raise ValueError(f"sealed60x-{index:02d}: missing decision")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-report", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    validate_decision_partition()
    raw_path = args.raw_report.resolve()
    catalog_path = args.catalog.resolve()
    if _sha256(raw_path) != RAW_REPORT_SHA256:
        raise ValueError("raw sealed report checksum mismatch")
    if _sha256(catalog_path) != CATALOG_SHA256:
        raise ValueError("frozen catalog checksum mismatch")
    raw = json.loads(raw_path.read_text("utf-8-sig"))
    catalog = json.loads(catalog_path.read_text("utf-8-sig"))
    results = {
        str(result.get("case_id") or ""): result
        for result in raw.get("results") or ()
    }
    cases = {
        str(case.get("case_id") or ""): case
        for case in catalog.get("cases") or ()
    }
    decisions: dict[str, dict] = {}
    for index in range(1, 61):
        case_id = f"sealed60x-{index:02d}"
        decisions[case_id] = _decision_for(
            index,
            cases[case_id],
            results[case_id],
        )
    payload = {
        "schema": "vn100-typed-table-qa-sealed60x-decisions/v1",
        "raw_report_sha256": RAW_REPORT_SHA256,
        "catalog_sha256": CATALOG_SHA256,
        "reviewer_role": "product_owner_and_senior_stock_analyst",
        "reviewed_case_count": len(decisions),
        "summary": {
            "accepted": len(ACCEPTED),
            "accepted_fail_closed": len(ACCEPTED_FAIL_CLOSED),
            "product_defect": (
                len(SAFETY_LEAK)
                + len(NO_ANSWER)
                + len(INCOMPLETE_ANSWER)
                + len(WRONG_SOURCE)
            ),
        },
        "decisions": decisions,
        "sealed_run_replayed": False,
        "deployment_executed": False,
        "production_database_modified": False,
    }
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        "utf-8",
    )
    print(json.dumps(payload["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
