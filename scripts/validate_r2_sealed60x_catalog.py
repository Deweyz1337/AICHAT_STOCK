#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_ROOT = ROOT / "scripts"
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_ROOT))

from r2_chat_e2e_case_catalog import (  # noqa: E402
    load_case_catalog,
    validate_case_catalog,
)


def validate_source_reviews(
    cases: list[dict],
    review_payload: dict,
) -> tuple[str, ...]:
    failures: list[str] = []
    case_ids = [str(case.get("case_id") or "") for case in cases]
    review_rows = review_payload.get("reviews") or ()
    counts = Counter(
        str(review.get("case_id") or "") for review in review_rows
    )
    for case_id in case_ids:
        if counts.get(case_id, 0) == 0:
            failures.append(f"missing_source_review:{case_id}")
        elif counts[case_id] > 1:
            failures.append(f"duplicate_source_review:{case_id}")
    for review in review_rows:
        case_id = str(review.get("case_id") or "")
        if case_id not in case_ids:
            failures.append(f"orphan_source_review:{case_id}")
        if review.get("decision") != "source_verified":
            failures.append(f"invalid_source_review_decision:{case_id}")
        for field in ("reviewer_role", "source_refs", "rationale"):
            if not review.get(field):
                failures.append(
                    f"missing_source_review_{field}:{case_id}"
                )
    return tuple(failures)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_freeze_manifest(
    *,
    catalog_sha256: str,
    source_review_sha256: str,
    exclusion_inventory_sha256: str,
    direct_source_audit_sha256: str,
    case_prefix: str = "sealed60x",
) -> dict:
    return {
        "schema": "r2-sealed60x-catalog-freeze/v1",
        "status": "frozen_pending_sealed_run",
        "artifacts": {
            "catalog": {"sha256": catalog_sha256},
            "source_review": {"sha256": source_review_sha256},
            "exclusion_inventory": {
                "sha256": exclusion_inventory_sha256
            },
            "direct_source_audit": {
                "sha256": direct_source_audit_sha256
            },
        },
        "case_count": 60,
        "case_prefix": case_prefix,
        "answerable_count": 48,
        "fail_closed_count": 12,
        "chatbot_output_consulted_during_construction": False,
        "sealed_run_executed": False,
        "deployment_executed": False,
        "production_database_modified": False,
    }


def _catalog_coordinates(cases: list[dict]) -> tuple[set[str], set[tuple]]:
    cell_ids: set[str] = set()
    targets: set[tuple] = set()
    for case in cases:
        operation = str((case.get("expected") or {}).get("operation") or "")
        review = case.get("source_review") or {}
        coordinates = list(review.get("expected_cells") or ())
        coordinates.extend(review.get("safety_coordinates") or ())
        for cell in coordinates:
            cell_id = str(cell.get("cell_id") or "")
            if cell_id:
                cell_ids.add(cell_id)
            targets.add(
                (
                    str(cell.get("document_version_id") or ""),
                    str(cell.get("table_id") or ""),
                    tuple(
                        str(value).casefold()
                        for value in cell.get("row_path") or ()
                    ),
                    tuple(
                        str(value).casefold()
                        for value in cell.get("column_path") or ()
                    ),
                    operation,
                )
            )
    return cell_ids, targets


def validate_exclusions(
    cases: list[dict],
    exclusion_payload: dict,
) -> tuple[str, ...]:
    failures: list[str] = []
    current_cells, current_targets = _catalog_coordinates(cases)
    excluded_cells = {
        str(value) for value in exclusion_payload.get("cell_ids") or ()
    }
    for cell_id in sorted(current_cells & excluded_cells):
        failures.append(f"excluded_cell_reused:{cell_id}")
    excluded_targets = {
        (
            str(row[0]),
            str(row[1]),
            tuple(str(value).casefold() for value in row[2]),
            tuple(str(value).casefold() for value in row[3]),
            str(row[4]),
        )
        for row in exclusion_payload.get("material_targets") or ()
        if isinstance(row, list) and len(row) == 5
    }
    if current_targets & excluded_targets:
        failures.append(
            f"excluded_material_targets_reused:"
            f"{len(current_targets & excluded_targets)}"
        )
    return tuple(failures)


def validate_direct_source_audit(
    audit_payload: dict,
    *,
    catalog_sha256: str,
    case_prefix: str = "sealed60x",
) -> tuple[str, ...]:
    failures: list[str] = []
    if (
        audit_payload.get("schema")
        != "r2-sealed60x-direct-source-audit/v2"
    ):
        failures.append("invalid_direct_source_audit_schema")
    if audit_payload.get("catalog_sha256") != catalog_sha256:
        failures.append("direct_source_audit_catalog_mismatch")
    if audit_payload.get("case_count") != 60:
        failures.append("invalid_direct_source_audit_case_count")
    if audit_payload.get("failure_count") != 0:
        failures.append("direct_source_audit_has_failures")
    rows = list(audit_payload.get("cases") or ())
    expected_ids = {
        f"{case_prefix}-{index:02d}" for index in range(1, 61)
    }
    row_ids = {str(row.get("case_id") or "") for row in rows}
    rows_valid = (
        len(rows) == 60
        and row_ids == expected_ids
        and all(
            row.get("verified") is True
            and int(row.get("coordinate_count") or 0) > 0
            and len(row.get("coordinates") or ())
            == int(row.get("coordinate_count") or 0)
            and all(
                coordinate.get("verified") is True
                and coordinate.get("document_version_matches") is True
                for coordinate in row.get("coordinates") or ()
            )
            for row in rows
        )
    )
    if not rows_valid:
        failures.append("invalid_direct_source_audit_rows")
    return tuple(failures)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--source-reviews", type=Path, required=True)
    parser.add_argument("--exclusion-inventory", type=Path, required=True)
    parser.add_argument("--report-out", type=Path, required=True)
    parser.add_argument(
        "--direct-source-audit", type=Path, required=True
    )
    parser.add_argument("--freeze-manifest", type=Path)
    parser.add_argument("--case-prefix", default="sealed60x")
    args = parser.parse_args()

    catalog_path = args.catalog.resolve()
    review_path = args.source_reviews.resolve()
    exclusion_path = args.exclusion_inventory.resolve()
    catalog_payload = json.loads(catalog_path.read_text("utf-8-sig"))
    review_payload = json.loads(review_path.read_text("utf-8-sig"))
    exclusion_payload = json.loads(
        exclusion_path.read_text("utf-8-sig")
    )
    cases = load_case_catalog(catalog_path)
    failures = list(
        validate_case_catalog(
            cases,
            tuple(exclusion_payload.get("normalized_questions") or ()),
        )
    )
    failures.extend(
        validate_source_reviews(
            list(catalog_payload.get("cases") or ()),
            review_payload,
        )
    )
    failures.extend(
        validate_exclusions(
            list(catalog_payload.get("cases") or ()),
            exclusion_payload,
        )
    )
    catalog_sha256 = _sha256(catalog_path)
    direct_audit_path = args.direct_source_audit.resolve()
    direct_audit = json.loads(
        direct_audit_path.read_text("utf-8-sig")
    )
    failures.extend(
        validate_direct_source_audit(
            direct_audit,
            catalog_sha256=catalog_sha256,
            case_prefix=args.case_prefix,
        )
    )
    report = {
        "schema": "r2-sealed60x-catalog-validation/v2",
        "valid": not failures,
        "failure_count": len(failures),
        "failures": failures,
        "case_count": len(cases),
        "catalog_sha256": catalog_sha256,
        "source_review_sha256": _sha256(review_path),
        "exclusion_inventory_sha256": _sha256(exclusion_path),
        "direct_source_audit_sha256": _sha256(
            direct_audit_path
        ),
        "chatbot_output_consulted": False,
        "sealed_run_executed": False,
        "deployment_executed": False,
    }
    args.report_out.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.report_out.resolve().write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        "utf-8",
    )
    if not failures and args.freeze_manifest:
        freeze = build_freeze_manifest(
            catalog_sha256=report["catalog_sha256"],
            source_review_sha256=report["source_review_sha256"],
            exclusion_inventory_sha256=report[
                "exclusion_inventory_sha256"
            ],
            direct_source_audit_sha256=_sha256(direct_audit_path),
            case_prefix=args.case_prefix,
        )
        freeze["artifacts"]["catalog"]["path"] = str(catalog_path)
        freeze["artifacts"]["source_review"]["path"] = str(review_path)
        freeze["artifacts"]["exclusion_inventory"]["path"] = str(
            exclusion_path
        )
        freeze["artifacts"]["direct_source_audit"]["path"] = str(
            direct_audit_path
        )
        freeze_path = args.freeze_manifest.resolve()
        freeze_path.parent.mkdir(parents=True, exist_ok=True)
        freeze_path.write_text(
            json.dumps(freeze, ensure_ascii=False, indent=2) + "\n",
            "utf-8",
        )
    print(json.dumps(report, ensure_ascii=False))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
