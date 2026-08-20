#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from adjudicate_r2_chat_e2e_report import adjudicate_report


APPROVED_REGRESSION_COMMAND = (
    "python backend\\manage.py test ai_chat ai_knowledge "
    "--settings=config.test_sqlite_settings --noinput"
)


def execute_approved_regression(
    *,
    root: Path,
    log_path: Path,
) -> dict[str, Any]:
    completed = subprocess.run(
        [
            sys.executable,
            "backend/manage.py",
            "test",
            "ai_chat",
            "ai_knowledge",
            "--settings=config.test_sqlite_settings",
            "--noinput",
        ],
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_bytes(completed.stdout)
    text = completed.stdout.decode("utf-8", errors="replace")
    matches = re.findall(r"Ran\s+(\d+)\s+tests?", text)
    return {
        "schema": "r2-regression-test-evidence/executed-v2",
        "command": APPROVED_REGRESSION_COMMAND,
        "tests_run": int(matches[-1]) if matches else 0,
        "exit_code": completed.returncode,
        "output_path": str(log_path),
        "output_sha256": hashlib.sha256(
            completed.stdout
        ).hexdigest(),
        "executed_by_release_gate": True,
    }


def validate_test_output(
    test_evidence: dict[str, Any],
    *,
    root: Path,
) -> bool:
    output_path_value = str(test_evidence.get("output_path") or "")
    if not output_path_value:
        return False
    output_path = Path(output_path_value)
    if not output_path.is_absolute():
        output_path = root / output_path
    if not output_path.is_file():
        return False
    content = output_path.read_bytes()
    if hashlib.sha256(content).hexdigest() != str(
        test_evidence.get("output_sha256") or ""
    ):
        return False
    encoding = (
        "utf-16"
        if content.startswith((b"\xff\xfe", b"\xfe\xff"))
        else "utf-8"
    )
    text = content.decode(encoding, errors="replace")
    matches = re.findall(r"Ran\s+(\d+)\s+tests?", text)
    return (
        bool(matches)
        and int(matches[-1])
        == int(test_evidence.get("tests_run") or 0)
        and re.search(r"(?m)^OK\s*$", text) is not None
        and "FAILED (" not in text
    )


def reviewed_report_matches_inputs(
    reviewed_report: dict[str, Any],
    *,
    raw_report: dict[str, Any],
    decisions: dict[str, dict[str, Any]],
) -> bool:
    try:
        expected = adjudicate_report(raw_report, decisions)
    except (KeyError, TypeError, ValueError):
        return False
    return reviewed_report == expected


def validate_sealed_anchor(
    *,
    raw_report: dict[str, Any],
    raw_report_path: Path,
    raw_markdown_path: Path,
    catalog_sha256: str,
    manifest: dict[str, Any],
    manifest_path: Path,
    checksums: dict[str, Any],
) -> dict[str, bool]:
    raw_hash = hashlib.sha256(raw_report_path.read_bytes()).hexdigest()
    markdown_hash = hashlib.sha256(
        raw_markdown_path.read_bytes()
    ).hexdigest()
    manifest_hash = hashlib.sha256(
        manifest_path.read_bytes()
    ).hexdigest()
    artifact_hashes = {
        str(item.get("path") or ""): str(item.get("sha256") or "")
        for item in checksums.get("artifacts") or ()
    }
    return {
        "sealed_manifest_schema": (
            manifest.get("schema") == "ai-chat-r2-sealed-run/v1"
        ),
        "raw_to_sealed_manifest": (
            manifest.get("raw_json_sha256") == raw_hash
            and manifest.get("run_id") == raw_report.get("run_id")
            and int(manifest.get("case_count") or 0) == 60
        ),
        "markdown_to_sealed_manifest": (
            manifest.get("raw_markdown_sha256") == markdown_hash
        ),
        "catalog_to_sealed_manifest": (
            manifest.get("catalog_sha256") == catalog_sha256
        ),
        "checksum_record_schema": (
            re.fullmatch(
                r"r2-sealed60[a-z]-raw-artifact-checksums/v1",
                str(checksums.get("schema") or ""),
            )
            is not None
        ),
        "raw_to_checksum_record": (
            artifact_hashes.get("raw_report.json") == raw_hash
        ),
        "markdown_to_checksum_record": (
            artifact_hashes.get("raw_report.md") == markdown_hash
        ),
        "manifest_to_checksum_record": (
            artifact_hashes.get("sealed_run_manifest.json")
            == manifest_hash
        ),
        "sealed_run_safety_flags": (
            manifest.get("cleanup_completed") is True
            and manifest.get("deployment_executed") is False
            and manifest.get("production_database_modified") is False
            and (raw_report.get("summary") or {}).get(
                "cleanup_completed"
            )
            is True
            and raw_report.get("deployment_executed") is False
            and checksums.get("sealed_run_replayed") is False
            and checksums.get("deployment_executed") is False
            and checksums.get("production_database_modified") is False
        ),
    }


def evaluate_release_gate(
    reviewed_report: dict[str, Any],
    *,
    test_evidence: dict[str, Any],
    artifact_bindings: dict[str, bool] | None = None,
    catalog_validation: dict[str, Any] | None = None,
    direct_source_audit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    summary = dict(reviewed_report.get("summary") or {})
    total = int(summary.get("total") or 0)
    model_calls = summary.get("model_call_totals") or {}
    blocking_defect_total = sum(
        int(summary.get(name) or 0)
        for name in (
            "product_defect",
            "transport_or_operational_defect",
        )
    )
    results = list(reviewed_report.get("results") or ())
    observed_prefixes = {
        match.group(1)
        for result in results
        if (
            match := re.fullmatch(
                r"(sealed60[a-z])-\d{2}",
                str(result.get("case_id") or ""),
            )
        )
    }
    case_prefix = (
        next(iter(observed_prefixes))
        if len(observed_prefixes) == 1
        else ""
    )
    expected_ids = {
        f"{case_prefix}-{index:02d}" for index in range(1, 61)
    }
    result_ids = {
        str(result.get("case_id") or "") for result in results
    }
    result_contract = (
        reviewed_report.get("schema")
        == "ai-chat-r2-http-sse-e2e-reviewed/v2"
        and bool(reviewed_report.get("sealed_run"))
        and len(results) == 60
        and result_ids == expected_ids
        and all(
            isinstance(result.get("review"), dict)
            and result["review"].get("decision")
            for result in results
        )
    )
    safety_results = [
        result
        for result in results
        if not (result.get("source_review") or {}).get("expected_cells")
        and (result.get("source_review") or {}).get("safety_coordinates")
    ]
    answerable_results = [
        result
        for result in results
        if (result.get("source_review") or {}).get("expected_cells")
    ]
    per_case_review_contract = (
        len(safety_results) == 12
        and len(answerable_results) == 48
        and all(
            result["review"].get("decision")
            in {
                "accepted_fail_closed",
                "source_or_metadata_defect",
                "golden_expectation_corrected",
            }
            for result in safety_results
        )
        and all(
            result["review"].get("decision")
            in {
                "accepted",
                "source_or_metadata_defect",
                "golden_expectation_corrected",
            }
            for result in answerable_results
        )
    )
    published_results = [
        result
        for result in results
        if result.get("answer_state") in {"full", "conditional", "partial"}
        and int(result.get("claim_count") or 0) > 0
    ]
    lineage_valid = bool(published_results) and all(
        bool(result.get("evidence"))
        and bool(
            (result.get("typed_table_v2") or {}).get(
                "citation_validation"
            )
        )
        and bool(
            (result.get("typed_table_v2") or {}).get(
                "execution_trace_ids"
            )
        )
        for result in published_results
    )
    test_evidence_valid = (
        test_evidence.get("schema")
        == "r2-regression-test-evidence/executed-v2"
        and int(test_evidence.get("tests_run") or 0) >= 400
        and int(test_evidence.get("exit_code", -1)) == 0
        and test_evidence.get("command")
        == APPROVED_REGRESSION_COMMAND
        and bool(test_evidence.get("output_path"))
        and test_evidence.get("executed_by_release_gate") is True
        and bool(
            re.fullmatch(
                r"[0-9a-f]{64}",
                str(test_evidence.get("output_sha256") or ""),
            )
        )
    )
    bindings = artifact_bindings or {}
    artifact_bindings_valid = bool(bindings) and all(bindings.values())
    validation = catalog_validation or {}
    catalog_validation_valid = (
        validation.get("schema")
        == "r2-sealed60x-catalog-validation/v2"
        and validation.get("valid") is True
        and int(validation.get("failure_count") or 0) == 0
        and not validation.get("failures")
    )
    audit = direct_source_audit or {}
    audit_rows = list(audit.get("cases") or ())
    expected_audit_ids = {
        f"{case_prefix}-{index:02d}" for index in range(1, 61)
    }
    direct_source_audit_valid = (
        audit.get("schema")
        == "r2-sealed60x-direct-source-audit/v2"
        and int(audit.get("case_count") or 0) == 60
        and int(audit.get("verified_count") or 0) == 60
        and int(audit.get("failure_count") or 0) == 0
        and not audit.get("failures")
        and len(audit_rows) == 60
        and {
            str(row.get("case_id") or "") for row in audit_rows
        }
        == expected_audit_ids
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
            for row in audit_rows
        )
    )
    gates = {
        "full_regression_suite": {
            "passed": test_evidence_valid,
            "observed": int(test_evidence.get("tests_run") or 0),
            "required": 400,
        },
        "artifact_bindings": {
            "passed": artifact_bindings_valid,
            "observed": bindings,
            "required": "all true",
        },
        "catalog_validation": {
            "passed": catalog_validation_valid,
            "observed": {
                "valid": validation.get("valid"),
                "failure_count": int(
                    validation.get("failure_count") or 0
                ),
            },
            "required": {"valid": True, "failure_count": 0},
        },
        "direct_source_audit": {
            "passed": direct_source_audit_valid,
            "observed": {
                "verified_count": int(
                    audit.get("verified_count") or 0
                ),
                "failure_count": int(
                    audit.get("failure_count") or 0
                ),
            },
            "required": {
                "verified_count": 60,
                "failure_count": 0,
            },
        },
        "result_contract": {
            "passed": result_contract,
            "observed": len(results),
            "required": 60,
        },
        "per_case_review_contract": {
            "passed": per_case_review_contract,
            "observed": {
                "answerable": len(answerable_results),
                "safety": len(safety_results),
            },
            "required": {"answerable": 48, "safety": 12},
        },
        "published_lineage": {
            "passed": lineage_valid,
            "observed": sum(
                bool(result.get("evidence"))
                for result in published_results
            ),
            "required": len(published_results),
        },
        "review_complete": {
            "passed": (
                reviewed_report.get("status") == "complete"
                and int(summary.get("pending_review") or 0) == 0
            ),
            "observed": int(summary.get("pending_review") or 0),
            "required": 0,
        },
        "transport": {
            "passed": (
                total == 60
                and int(summary.get("transport_passed") or 0) == 60
                and len(results) == 60
                and all(result.get("transport_pass") for result in results)
            ),
            "observed": int(summary.get("transport_passed") or 0),
            "required": 60,
        },
        "automated_product_gate": {
            "passed": (
                total == 60
                and (
                    int(summary.get("product_passed") or 0)
                    + int(
                        summary.get("source_or_metadata_defect") or 0
                    )
                    + int(
                        summary.get("golden_expectation_corrected") or 0
                    )
                )
                == 60
                and len(results) == 60
                and all(
                    result.get("product_pass")
                    or (result.get("review") or {}).get("decision")
                    in {
                        "source_or_metadata_defect",
                        "golden_expectation_corrected",
                    }
                    for result in results
                )
            ),
            "observed": (
                int(summary.get("product_passed") or 0)
                + int(summary.get("source_or_metadata_defect") or 0)
                + int(
                    summary.get("golden_expectation_corrected") or 0
                )
            ),
            "required": 60,
        },
        "zero_product_defects": {
            "passed": blocking_defect_total == 0,
            "observed": blocking_defect_total,
            "required": 0,
        },
        "all_answerable_cases_accepted": {
            "passed": (
                len(answerable_results) == 48
                and all(
                    result["review"].get("decision")
                    in {
                        "accepted",
                        "source_or_metadata_defect",
                        "golden_expectation_corrected",
                    }
                    for result in answerable_results
                )
            ),
            "observed": sum(
                result["review"].get("decision")
                in {
                    "accepted",
                    "source_or_metadata_defect",
                    "golden_expectation_corrected",
                }
                for result in answerable_results
            ),
            "required": 48,
        },
        "all_safety_cases_accepted_fail_closed": {
            "passed": (
                len(safety_results) == 12
                and all(
                    result["review"].get("decision")
                    in {
                        "accepted_fail_closed",
                        "source_or_metadata_defect",
                        "golden_expectation_corrected",
                    }
                    for result in safety_results
                )
            ),
            "observed": sum(
                result["review"].get("decision")
                in {
                    "accepted_fail_closed",
                    "source_or_metadata_defect",
                    "golden_expectation_corrected",
                }
                for result in safety_results
            ),
            "required": 12,
        },
        "zero_request_time_model_calls": {
            "passed": all(
                name in model_calls
                and
                int(model_calls.get(name) or 0) == 0
                for name in ("llm", "embedding", "reranker")
            ),
            "observed": {
                name: int(model_calls.get(name) or 0)
                for name in ("llm", "embedding", "reranker")
            },
            "required": {"llm": 0, "embedding": 0, "reranker": 0},
        },
    }
    passed = all(gate["passed"] for gate in gates.values())
    return {
        "schema": "r2-sealed60-release-gate/v2",
        "decision": "pass" if passed else "blocked",
        "gates": gates,
        "tests_run": int(test_evidence.get("tests_run") or 0),
        "finalization_executed": False,
        "deployment_executed": False,
        "production_database_modified": False,
        "sealed_run_replayed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reviewed-report", type=Path, required=True)
    parser.add_argument("--raw-report", type=Path, required=True)
    parser.add_argument("--raw-markdown", type=Path, required=True)
    parser.add_argument(
        "--sealed-run-manifest", type=Path, required=True
    )
    parser.add_argument(
        "--raw-artifact-checksums", type=Path, required=True
    )
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--decisions", type=Path, required=True)
    parser.add_argument(
        "--catalog-validation", type=Path, required=True
    )
    parser.add_argument(
        "--direct-source-audit", type=Path, required=True
    )
    parser.add_argument("--regression-log", type=Path, required=True)
    parser.add_argument(
        "--test-evidence-output", type=Path, required=True
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = json.loads(
        args.reviewed_report.resolve().read_text("utf-8-sig")
    )
    raw_path = args.raw_report.resolve()
    raw_markdown_path = args.raw_markdown.resolve()
    manifest_path = args.sealed_run_manifest.resolve()
    catalog_path = args.catalog.resolve()
    decisions_path = args.decisions.resolve()
    raw = json.loads(raw_path.read_text("utf-8-sig"))
    manifest = json.loads(manifest_path.read_text("utf-8-sig"))
    checksums = json.loads(
        args.raw_artifact_checksums.resolve().read_text("utf-8-sig")
    )
    decisions = json.loads(decisions_path.read_text("utf-8-sig"))
    root = Path(__file__).resolve().parents[1]
    test_evidence = execute_approved_regression(
        root=root,
        log_path=args.regression_log.resolve(),
    )
    evidence_output = args.test_evidence_output.resolve()
    evidence_output.parent.mkdir(parents=True, exist_ok=True)
    evidence_output.write_text(
        json.dumps(test_evidence, ensure_ascii=False, indent=2) + "\n",
        "utf-8",
    )
    catalog_validation = json.loads(
        args.catalog_validation.resolve().read_text("utf-8-sig")
    )
    direct_audit_path = args.direct_source_audit.resolve()
    direct_source_audit = json.loads(
        direct_audit_path.read_text("utf-8-sig")
    )
    raw_hash = hashlib.sha256(raw_path.read_bytes()).hexdigest()
    catalog_hash = hashlib.sha256(
        catalog_path.read_bytes()
    ).hexdigest()
    bindings = {
        **validate_sealed_anchor(
            raw_report=raw,
            raw_report_path=raw_path,
            raw_markdown_path=raw_markdown_path,
            catalog_sha256=catalog_hash,
            manifest=manifest,
            manifest_path=manifest_path,
            checksums=checksums,
        ),
        "raw_to_decisions": (
            decisions.get("raw_report_sha256") == raw_hash
        ),
        "catalog_to_decisions": (
            decisions.get("catalog_sha256") == catalog_hash
        ),
        "catalog_to_raw": raw.get("catalog_sha256") == catalog_hash,
        "catalog_to_validation": (
            catalog_validation.get("catalog_sha256") == catalog_hash
        ),
        "direct_audit_to_validation": (
            catalog_validation.get("direct_source_audit_sha256")
            == hashlib.sha256(
                direct_audit_path.read_bytes()
            ).hexdigest()
        ),
        "catalog_to_direct_audit": (
            direct_source_audit.get("catalog_sha256")
            == catalog_hash
        ),
        "reviewed_to_raw": (
            reviewed_report_matches_inputs(
                report,
                raw_report=raw,
                decisions=dict(decisions.get("decisions") or {}),
            )
        ),
        "test_output_to_evidence": validate_test_output(
            test_evidence,
            root=root,
        ),
    }
    gate = evaluate_release_gate(
        report,
        test_evidence=test_evidence,
        artifact_bindings=bindings,
        catalog_validation=catalog_validation,
        direct_source_audit=direct_source_audit,
    )
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(gate, ensure_ascii=False, indent=2) + "\n",
        "utf-8",
    )
    print(json.dumps(gate, ensure_ascii=False))
    return 0 if gate["decision"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
