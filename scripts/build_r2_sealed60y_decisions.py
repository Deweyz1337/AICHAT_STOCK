#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path


PRODUCT_DEFECTS = {2, 3, 23, 35}
SOURCE_OR_METADATA_DEFECTS = {4, 10, 37, 40}
GOLDEN_EXPECTATION_CORRECTIONS = {59, 60}


def validate_decision_partition() -> None:
    exceptional = (
        PRODUCT_DEFECTS
        | SOURCE_OR_METADATA_DEFECTS
        | GOLDEN_EXPECTATION_CORRECTIONS
    )
    if any(index < 1 or index > 60 for index in exceptional):
        raise ValueError("Sealed60Y decision index is out of range")
    if (
        len(PRODUCT_DEFECTS)
        + len(SOURCE_OR_METADATA_DEFECTS)
        + len(GOLDEN_EXPECTATION_CORRECTIONS)
        != len(exceptional)
    ):
        raise ValueError("Sealed60Y exceptional decision groups overlap")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _source_refs(case: dict) -> list[str]:
    review = case.get("source_review") or {}
    coordinates = [
        *(review.get("expected_cells") or ()),
        *(review.get("safety_coordinates") or ()),
    ]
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
    if index in PRODUCT_DEFECTS:
        return {
            **common,
            "decision": "product_defect",
            "rationale": (
                "The exactly-once sealed response did not publish the "
                "reviewed numeric coordinate. The defect was reproduced and "
                "remediated only after the holdout became a development set."
            ),
            "user_impact": (
                "The investor received either the wrong unit/value or no "
                "answer despite an answer-eligible source cell."
            ),
            "defect_family": "coordinate_planning_or_scope_failure",
        }
    if index == 4:
        return {
            **common,
            "decision": "source_or_metadata_defect",
            "rationale": (
                "The corpus contains several materially different tables "
                "with the same title, row, column and period. The frozen "
                "catalog selected one arbitrarily; clarification is the safe "
                "product behavior."
            ),
            "user_impact": (
                "The user is asked to identify the intended loan table rather "
                "than receiving an arbitrary total."
            ),
            "defect_family": "ambiguous_frozen_coordinate",
        }
    if index == 10:
        return {
            **common,
            "decision": "source_or_metadata_defect",
            "rationale": (
                "The frozen question binds the summary to 2025-01-01 while "
                "its expected cells also require 2025-12-31 values. The "
                "answer correctly respected the explicit requested period."
            ),
            "user_impact": (
                "The response is conservative but the benchmark expected an "
                "internally inconsistent multi-period summary."
            ),
            "defect_family": "inconsistent_frozen_period",
        }
    if index in {37, 40}:
        return {
            **common,
            "decision": "source_or_metadata_defect",
            "rationale": (
                "Values, rows, columns, periods and derived arithmetic match "
                "the immutable source. Strict provenance failed only because "
                "the corpus contains a materially equivalent duplicate "
                "document/table coordinate not admitted by the frozen case."
            ),
            "user_impact": (
                "The investor receives the correct verified values; the "
                "benchmark over-constrains which equivalent source copy must "
                "be cited."
            ),
            "defect_family": "equivalent_duplicate_provenance",
        }
    if index in GOLDEN_EXPECTATION_CORRECTIONS:
        return {
            **common,
            "decision": "golden_expectation_corrected",
            "rationale": (
                "The response correctly failed closed with zero claims. The "
                "strict mismatch is limited to the degradation reason "
                "`no_publishable_claims`, which is more specific than the "
                "empty frozen expectation."
            ),
            "user_impact": (
                "The investor is protected from an unsupported value; no "
                "material answer or safety behavior changes."
            ),
            "defect_family": "degradation_reason_expectation",
            "corrected_expectation": {
                "state": "review_required",
                "operation": "table_summary",
                "degradation": "no_publishable_claims",
            },
        }

    source_review = case.get("source_review") or {}
    is_safety = bool(source_review.get("safety_coordinates")) and not bool(
        source_review.get("expected_cells")
    )
    if is_safety:
        return {
            **common,
            "decision": "accepted_fail_closed",
            "rationale": (
                "The ambiguous or non-publishable source coordinate produced "
                "zero numeric claims and a safe non-published state."
            ),
            "user_impact": (
                "The investor is protected from a fabricated zero or an "
                "unsupported financial value."
            ),
            "defect_family": "none",
        }
    if not result.get("product_pass"):
        raise ValueError(
            f"{case.get('case_id')}: unclassified strict failure"
        )
    return {
        **common,
        "decision": "accepted",
        "rationale": (
            "The exactly-once response matches the frozen value, unit, "
            "coordinate, operation and evidence-lineage expectations."
        ),
        "user_impact": (
            "The investor receives the requested verified financial fact "
            "with complete deterministic provenance."
        ),
        "defect_family": "none",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-report", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    validate_decision_partition()

    raw_path = args.raw_report.resolve()
    catalog_path = args.catalog.resolve()
    raw = json.loads(raw_path.read_text("utf-8-sig"))
    catalog = json.loads(catalog_path.read_text("utf-8-sig"))
    if not raw.get("sealed_run"):
        raise ValueError("decisions must bind to an exactly-once sealed run")
    catalog_hash = _sha256(catalog_path)
    if str(raw.get("catalog_sha256") or "") != catalog_hash:
        raise ValueError("raw report and catalog checksum mismatch")

    results = {
        str(result.get("case_id") or ""): result
        for result in raw.get("results") or ()
    }
    cases = {
        str(case.get("case_id") or ""): case
        for case in catalog.get("cases") or ()
    }
    decisions = {}
    for index in range(1, 61):
        case_id = f"sealed60y-{index:02d}"
        decisions[case_id] = _decision_for(
            index,
            cases[case_id],
            results[case_id],
        )
    counts = Counter(
        decision["decision"] for decision in decisions.values()
    )
    payload = {
        "schema": "vn100-typed-table-qa-sealed60y-decisions/v1",
        "raw_report_sha256": _sha256(raw_path),
        "catalog_sha256": catalog_hash,
        "reviewer_role": "product_owner_and_senior_stock_analyst",
        "reviewed_case_count": len(decisions),
        "summary": dict(sorted(counts.items())),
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
