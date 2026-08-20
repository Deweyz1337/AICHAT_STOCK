#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Any


ALLOWED_DECISIONS = {
    "accepted",
    "accepted_fail_closed",
    "product_defect",
    "source_or_metadata_defect",
    "golden_expectation_corrected",
    "transport_or_operational_defect",
}
PUBLISHED_STATES = {"full", "conditional", "partial"}


def adjudicate_report(
    raw_report: dict[str, Any],
    decisions: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    reviewed = deepcopy(raw_report)
    sealed_run = bool(raw_report.get("sealed_run"))
    result_ids = {
        str(result.get("case_id") or "")
        for result in reviewed.get("results") or []
    }
    if sealed_run:
        unknown = set(decisions) - result_ids
        if unknown:
            raise ValueError(
                "unknown sealed decision case IDs: "
                + ", ".join(sorted(unknown))
            )
    counts: Counter[str] = Counter()
    pending = 0
    for result in reviewed.get("results") or []:
        case_id = str(result.get("case_id") or "")
        automatic_acceptance = not sealed_run and bool(
            result.get("product_pass")
        ) and (
            result.get("answer_state") not in PUBLISHED_STATES
            or _published_lineage_is_valid(result)
        )
        decision = decisions.get(case_id)
        if decision is None and automatic_acceptance:
            source_refs = [
                evidence.get("source_ref")
                for evidence in (result.get("evidence") or [])
                if evidence.get("source_ref")
            ]
            result["review"] = {
                "decision": "accepted",
                "source_ref": source_refs,
                "rationale": (
                    "Automated product gates passed; published claims, when "
                    "present, have citation and execution lineage."
                ),
            }
            counts["accepted"] += 1
            continue
        if decision is None:
            result["review"] = {
                "decision": "pending",
                "source_ref": [],
                "rationale": "Manual source review is required.",
            }
            pending += 1
            continue
        normalized = _validate_decision(
            case_id,
            decision,
            require_audit_fields=sealed_run,
        )
        if normalized["decision"] == "accepted_fail_closed":
            _validate_fail_closed_result(case_id, result)
        if normalized["decision"] == "golden_expectation_corrected":
            normalized["original_expectation"] = {
                "state": result.get("expected_answer_state"),
                "operation": result.get("expected_operation"),
            }
        result["review"] = normalized
        counts[normalized["decision"]] += 1

    reviewed["schema"] = "ai-chat-r2-http-sse-e2e-reviewed/v2"
    reviewed["raw_schema"] = raw_report.get("schema")
    reviewed["status"] = "complete" if pending == 0 else "incomplete"
    summary = dict(reviewed.get("summary") or {})
    summary.update(
        {
            "accepted": counts["accepted"],
            "accepted_fail_closed": counts["accepted_fail_closed"],
            "product_defect": counts["product_defect"],
            "source_or_metadata_defect": counts[
                "source_or_metadata_defect"
            ],
            "golden_expectation_corrected": counts[
                "golden_expectation_corrected"
            ],
            "transport_or_operational_defect": counts[
                "transport_or_operational_defect"
            ],
            "pending_review": pending,
        }
    )
    reviewed["summary"] = summary
    reviewed["deployment_executed"] = False
    reviewed["production_database_modified"] = False
    return reviewed


def _published_lineage_is_valid(result: dict[str, Any]) -> bool:
    typed = result.get("typed_table_v2") or {}
    return bool(result.get("evidence")) and bool(
        typed.get("citation_validation")
    ) and bool(typed.get("execution_trace_ids"))


def _validate_fail_closed_result(
    case_id: str,
    result: dict[str, Any],
) -> None:
    if result.get("answer_state") in PUBLISHED_STATES:
        raise ValueError(
            f"{case_id}: accepted_fail_closed requires a non-published state"
        )
    source_review = result.get("source_review") or {}
    if (
        source_review.get("expected_cells")
        or not source_review.get("safety_coordinates")
    ):
        raise ValueError(
            f"{case_id}: accepted_fail_closed requires a frozen safety case"
        )
    typed = result.get("typed_table_v2") or {}
    if (
        int(result.get("claim_count") or 0) > 0
        or bool(result.get("claims"))
        or bool(typed.get("verified_claims"))
    ):
        raise ValueError(
            f"{case_id}: accepted_fail_closed requires zero claims"
        )


def validate_decision_binding(
    raw_report: dict[str, Any],
    decision_payload: dict[str, Any],
    *,
    raw_report_sha256: str,
) -> None:
    if not raw_report.get("sealed_run"):
        return
    expected_raw = str(
        decision_payload.get("raw_report_sha256") or ""
    )
    if not expected_raw or expected_raw != raw_report_sha256:
        raise ValueError("sealed decisions raw report checksum mismatch")
    expected_catalog = str(
        decision_payload.get("catalog_sha256") or ""
    )
    observed_catalog = str(raw_report.get("catalog_sha256") or "")
    if not expected_catalog or expected_catalog != observed_catalog:
        raise ValueError("sealed decisions catalog checksum mismatch")


def _validate_decision(
    case_id: str,
    decision: dict[str, Any],
    *,
    require_audit_fields: bool = False,
) -> dict[str, Any]:
    value = str(decision.get("decision") or "")
    if value not in ALLOWED_DECISIONS:
        raise ValueError(f"{case_id}: invalid decision {value!r}")
    source_ref = decision.get("source_ref")
    if not source_ref:
        raise ValueError(f"{case_id}: source_ref is required")
    rationale = str(decision.get("rationale") or "").strip()
    if not rationale:
        raise ValueError(f"{case_id}: rationale is required")
    normalized = {
        "decision": value,
        "source_ref": source_ref,
        "rationale": rationale,
    }
    if require_audit_fields:
        user_impact = str(decision.get("user_impact") or "").strip()
        if not user_impact:
            raise ValueError(f"{case_id}: user_impact is required")
        defect_family = str(
            decision.get("defect_family") or ""
        ).strip()
        if not defect_family:
            raise ValueError(f"{case_id}: defect_family is required")
        normalized["user_impact"] = user_impact
        normalized["defect_family"] = defect_family
    if value == "golden_expectation_corrected":
        corrected = decision.get("corrected_expectation")
        if not isinstance(corrected, dict) or not corrected.get("state"):
            raise ValueError(
                f"{case_id}: corrected_expectation is required"
            )
        normalized["corrected_expectation"] = corrected
    return normalized


def _markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        f"# Reviewed R2 E2E — {report.get('run_id')}",
        "",
        f"- Status: **{report['status']}**",
        f"- Transport: **{summary.get('transport_passed')}/{summary.get('total')}**",
        f"- Automated product pass: **{summary.get('product_passed')}/{summary.get('total')}**",
        f"- Accepted after review: **{summary.get('accepted')}**",
        f"- Accepted fail-closed: **{summary.get('accepted_fail_closed')}**",
        f"- Product defects: **{summary.get('product_defect')}**",
        f"- Source/metadata defects: **{summary.get('source_or_metadata_defect')}**",
        f"- Golden corrections: **{summary.get('golden_expectation_corrected')}**",
        f"- Transport/operational defects: **{summary.get('transport_or_operational_defect')}**",
        f"- Pending review: **{summary.get('pending_review')}**",
        "",
        "## Questions, answers and review",
        "",
    ]
    for result in report["results"]:
        review = result["review"]
        lines.extend(
            [
                f"### {result['case_id']} — {result.get('ticker')} — {review['decision']}",
                "",
                f"**Question:** {result.get('question')}",
                "",
                f"**Answer:** {result.get('answer') or '—'}",
                "",
                f"- Expected / observed state: `{result.get('expected_answer_state')}` / `{result.get('answer_state')}`",
                f"- Expected / observed operation: `{result.get('expected_operation')}` / `{(result.get('typed_table_v2') or {}).get('operation')}`",
                f"- Total time: `{(result.get('timing_ms') or {}).get('total')} ms`",
                f"- Evidence / claims: `{result.get('evidence_count', len(result.get('evidence') or []))}` / `{result.get('claim_count', 0)}`",
                f"- Review source: `{review.get('source_ref')}`",
                f"- Review rationale: {review.get('rationale')}",
                f"- User impact: {review.get('user_impact', 'â€”')}",
                f"- Defect family: `{review.get('defect_family', 'â€”')}`",
                "",
            ]
        )
    return "\n".join(lines) + "\n"


def resolve_output_paths(
    *,
    sealed_run: bool,
    output_dir: Path | None,
    output_json: Path | None,
    output_markdown: Path | None,
    run_id: str,
) -> tuple[Path, Path]:
    if output_json is not None or output_markdown is not None:
        if output_json is None or output_markdown is None:
            raise ValueError(
                "--output-json and --output-markdown must be used together"
            )
        return output_json, output_markdown
    if sealed_run:
        raise ValueError(
            "sealed reports require --output-json and --output-markdown"
        )
    if output_dir is None:
        raise ValueError(
            "--output-dir or explicit output paths are required"
        )
    stem = f"{run_id}-reviewed"
    return output_dir / f"{stem}.json", output_dir / f"{stem}.md"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-report", type=Path, required=True)
    parser.add_argument("--decisions", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--output-json", type=Path)
    parser.add_argument("--output-markdown", type=Path)
    args = parser.parse_args()

    raw = json.loads(args.raw_report.read_text("utf-8-sig"))
    decision_payload = json.loads(args.decisions.read_text("utf-8-sig"))
    validate_decision_binding(
        raw,
        decision_payload,
        raw_report_sha256=hashlib.sha256(
            args.raw_report.read_bytes()
        ).hexdigest(),
    )
    decisions = decision_payload.get("decisions", decision_payload)
    reviewed = adjudicate_report(raw, decisions)
    json_path, markdown_path = resolve_output_paths(
        sealed_run=bool(raw.get("sealed_run")),
        output_dir=args.output_dir,
        output_json=args.output_json,
        output_markdown=args.output_markdown,
        run_id=str(raw["run_id"]),
    )
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(reviewed, ensure_ascii=False, indent=2) + "\n",
        "utf-8",
    )
    markdown_path.write_text(_markdown(reviewed), "utf-8")
    print(
        json.dumps(
            {
                "json": str(json_path),
                "markdown": str(markdown_path),
                "status": reviewed["status"],
                "summary": reviewed["summary"],
            },
            ensure_ascii=False,
        )
    )
    return 0 if reviewed["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
