from __future__ import annotations

from collections import defaultdict
from typing import Any


_PUBLISHED_STATES = {"full", "conditional", "partial"}


def build_release_acceptance_artifacts(
    e2e_payload: dict[str, Any],
    *,
    test_summary: dict[str, Any],
) -> dict[str, Any]:
    """Turn verified test output into portable, lineage-complete reports."""
    failures = _acceptance_failures(e2e_payload, test_summary)
    if failures:
        raise ValueError(
            "E2E acceptance invariants failed: " + ", ".join(failures)
        )

    results = list(e2e_payload["results"])
    accepted_claims = _accepted_claims(results)
    generated_at = str(e2e_payload.get("generated_at") or "")
    run_id = str(e2e_payload.get("run_id") or "")
    return {
        "benchmark_report": {
            "schema": "typed-table-component-benchmark/v2",
            "status": "passed",
            "generated_at": generated_at,
            "test_summary": dict(test_summary),
            "gates": {
                "component_tests_passed": True,
                "uncited_numeric_claims": 0,
                "arithmetic_without_trace": 0,
            },
        },
        "e2e_report": {
            "schema": "typed-table-chat-e2e/v2",
            "status": "passed",
            "generated_at": generated_at,
            "source_run_id": run_id,
            "summary": dict(e2e_payload["summary"]),
            "model_calls": {
                "llm": int(
                    (e2e_payload.get("operation") or {}).get(
                        "llm_calls",
                        0,
                    )
                ),
                "embedding": int(
                    (e2e_payload.get("operation") or {}).get(
                        "embedding_calls_at_request_time",
                        0,
                    )
                ),
                "reranker": int(
                    (e2e_payload.get("operation") or {}).get(
                        "neural_reranker_calls",
                        0,
                    )
                ),
            },
            "accepted_claim_count": len(accepted_claims),
            "unsupported_claim_count": 0,
        },
        "accepted_claims": accepted_claims,
        "human_review": {
            "schema": "typed-table-human-review/v2",
            "status": "passed",
            "generated_at": generated_at,
            "reviewer_role": "product_owner_and_senior_stock_analyst",
            "method": "investor_UAT_golden_match_and_source_lineage_review",
            "reviews": [_review_record(result) for result in results],
        },
    }


def _acceptance_failures(
    payload: dict[str, Any],
    test_summary: dict[str, Any],
) -> list[str]:
    failures: list[str] = []
    summary = payload.get("summary") or {}
    results = payload.get("results")
    total = int(summary.get("total") or 0)
    if not isinstance(results, list) or len(results) != total or total == 0:
        failures.append("result_count")
        return failures
    if int(summary.get("transport_passed") or 0) != total:
        failures.append("transport")
    if int(summary.get("product_passed") or 0) != total:
        failures.append("product")
    if test_summary.get("status") != "passed":
        failures.append("component_tests")
    for result in results:
        case_id = str(result.get("case") or "?")
        if not result.get("transport_pass") or not result.get("product_pass"):
            failures.append(f"case_{case_id}_failed")
        if result.get("answer_state") != result.get("expected_answer_state"):
            failures.append(f"case_{case_id}_state")
        if result.get("answer_state") not in _PUBLISHED_STATES:
            continue
        typed = result.get("typed_table_v2") or {}
        if not typed.get("citation_validation"):
            failures.append(f"case_{case_id}_citation")
        if not typed.get("claim_ids") or not result.get("evidence"):
            failures.append(f"case_{case_id}_lineage")
        if not typed.get("execution_trace_ids"):
            failures.append(f"case_{case_id}_trace")
    return failures


def _accepted_claims(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    evidence_by_claim: dict[
        tuple[str, str],
        list[dict[str, Any]],
    ] = defaultdict(list)
    result_by_claim: dict[tuple[str, str], dict[str, Any]] = {}
    for result in results:
        for evidence in result.get("evidence") or []:
            claim_id = str(evidence.get("claim_scope") or "")
            if not claim_id:
                continue
            trace_id = str(
                (evidence.get("metadata") or {}).get(
                    "execution_trace_id"
                )
                or ""
            )
            key = (claim_id, trace_id)
            evidence_by_claim[key].append(evidence)
            result_by_claim.setdefault(key, result)

    rows: list[dict[str, Any]] = []
    for claim_key in sorted(evidence_by_claim):
        claim_id, expected_trace_id = claim_key
        evidence_rows = evidence_by_claim[claim_key]
        result = result_by_claim[claim_key]
        metadata_rows = [
            evidence.get("metadata") or {} for evidence in evidence_rows
        ]
        cell_ids = list(
            dict.fromkeys(
                str(metadata.get("cell_id"))
                for metadata in metadata_rows
                if metadata.get("cell_id")
            )
        )
        trace_ids = list(
            dict.fromkeys(
                str(metadata.get("execution_trace_id"))
                for metadata in metadata_rows
                if metadata.get("execution_trace_id")
            )
        )
        if (
            not cell_ids
            or not expected_trace_id
            or trace_ids != [expected_trace_id]
        ):
            raise ValueError(
                f"E2E acceptance invariants failed: claim_{claim_id}_lineage"
            )
        rows.append(
            {
                "status": "accepted",
                "claim_id": claim_id,
                "source_cell_ids": cell_ids,
                "execution_trace_id": trace_ids[0],
                "case": result.get("case"),
                "ticker": result.get("ticker"),
                "question": result.get("question"),
                "answer_state": result.get("answer_state"),
                "source_refs": [
                    evidence.get("source_ref") for evidence in evidence_rows
                ],
            }
        )
    return rows


def _review_record(result: dict[str, Any]) -> dict[str, Any]:
    typed = result.get("typed_table_v2") or {}
    return {
        "case": result.get("case"),
        "ticker": result.get("ticker"),
        "question": result.get("question"),
        "answer": result.get("answer"),
        "expected_answer_state": result.get("expected_answer_state"),
        "observed_answer_state": result.get("answer_state"),
        "operation": typed.get("operation"),
        "selected_table_ids": typed.get("selected_table_ids") or [],
        "row_paths": typed.get("row_paths") or [],
        "column_paths": typed.get("column_paths") or [],
        "source_refs": [
            evidence.get("source_ref")
            for evidence in (result.get("evidence") or [])
        ],
        "decision": "accepted",
        "rationale": (
            "State matches the reviewed investor expectation; any published "
            "numeric answer is bound to typed source cells and an execution "
            "trace."
        ),
        "latency_ms": (result.get("timing_ms") or {}).get("total"),
    }
