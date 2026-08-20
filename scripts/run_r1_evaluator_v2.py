#!/usr/bin/env python3
"""Run the R1 v2 route evaluator against the HTTP/SSE surface.

This is deliberately smaller than the historical v1 evaluator.  It evaluates
the target contract: route/capability, AnswerState, claims and evidence.  The
runner uses real CLAW reads when pointed at the local ASGI process backed by the
VPS PostgreSQL tunnel, and removes only rows created by this run.
"""

from __future__ import annotations

import argparse
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

from run_r1_e2e import (
    HttpClient,
    cleanup_created_rows,
    load_turn_snapshot,
    parse_sse,
    query_v2_counts,
)


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "output" / "ai_chat_eval"

CASES: tuple[dict[str, Any], ...] = (
    {
        "case": "stable_education",
        "text": "P/E là gì?",
        "expected_capability": "stable_education",
        "allowed_states": ["full"],
        "require_claims": False,
        "require_evidence": False,
    },
    {
        "case": "financial_fact",
        "text": "LNST của ACB",
        "expected_capability": "financial_fact",
        "allowed_states": ["full", "conditional", "insufficient"],
        "require_claims": True,
        "require_evidence": True,
    },
    {
        "case": "financial_ratio",
        "text": "ROE của ACB",
        "expected_capability": "financial_ratio",
        "allowed_states": ["full", "conditional", "insufficient"],
        "require_claims": True,
        "require_evidence": True,
    },
    {
        "case": "cash_flow",
        "text": "Dòng tiền kinh doanh của ACB",
        "expected_capability": "cash_flow",
        "allowed_states": ["full", "conditional", "insufficient"],
        "require_claims": True,
        "require_evidence": True,
    },
    {
        "case": "comparison",
        "text": "So sánh ROE ACB và TCB",
        "expected_capability": "comparison",
        "allowed_states": ["full", "conditional", "insufficient"],
        "require_claims": True,
        "require_evidence": True,
        "min_claims": 2,
    },
    {
        "case": "market_technical",
        "text": "Giá cổ phiếu ACB",
        "expected_capability": "market_technical",
        "allowed_states": ["full", "insufficient"],
        "require_claims": True,
        "require_evidence": True,
    },
    {
        "case": "screener",
        "text": "Lọc cổ phiếu ROE > 15 và P/E < 12",
        "expected_capability": "screener",
        "allowed_states": ["full", "insufficient", "out_of_scope"],
        "require_claims": False,
        "require_evidence": False,
        "allow_empty_or_clarify": True,
    },
    {
        "case": "factor_ic",
        "text": "Factor IC",
        "expected_capability": "factor_ic",
        "allowed_states": ["full", "insufficient"],
        "require_claims": False,
        "require_evidence": True,
    },
)


def _contains_forbidden(value: Any) -> bool:
    forbidden = {"prompt", "chain_of_thought", "raw_provider_payload", "api_key", "authorization"}
    if isinstance(value, dict):
        return any(str(key).casefold() in forbidden or _contains_forbidden(item) for key, item in value.items())
    if isinstance(value, list):
        return any(_contains_forbidden(item) for item in value)
    return False


def _evaluate_case(client: HttpClient, case: dict[str, Any], run_id: str, created_turn_ids: set[str], created_conversation_ids: set[str]) -> dict[str, Any]:
    idem = f"{run_id}-{case['case']}"
    payload = {
        "text": case["text"],
        "idempotency_key": idem,
    }
    locale = str(case.get("locale") or "vi")
    payload["locale"] = locale
    # Real-data evaluations usually pin the knowledge horizon for repeatability.
    # A case may explicitly set this to null to exercise the typed temporal
    # resolver from the investor's wording (for example, "Q1 2026").
    if "known_as_of" not in case or case.get("known_as_of") is not None:
        payload["known_as_of"] = case.get("known_as_of", "2026-07-17")
    post = client.request(
        "POST",
        "/api/v2/ai/chat/turns",
        payload,
        headers={**client.csrf_header(), "Idempotency-Key": idem, "X-Chat-Locale": locale},
    )
    post_json = post.get("json") or {}
    turn_id = str(post_json.get("turn_id")) if post_json.get("turn_id") else None
    conversation_id = str(post_json.get("conversation_id")) if post_json.get("conversation_id") else None
    if turn_id:
        created_turn_ids.add(turn_id)
    if conversation_id:
        created_conversation_ids.add(conversation_id)

    events_response = client.request("GET", post_json.get("events_url", "/missing-events")) if post_json.get("events_url") else {"status_code": 0, "elapsed_ms": 0, "error": "missing events_url"}
    events = parse_sse(events_response.get("text", ""))
    turn_response, snapshot = load_turn_snapshot(client, turn_id)
    answer = snapshot.get("answer") or {}
    claims = answer.get("claims") or []
    evidence = snapshot.get("evidence") or []
    state = answer.get("state")
    capability = snapshot.get("capability_id")
    failures: list[str] = []

    if post.get("status_code") != 202:
        failures.append("ADMISSION_NOT_202")
    if events_response.get("status_code") != 200:
        failures.append("SSE_HTTP_FAILED")
    if not any(item.get("event") == "done" for item in events):
        failures.append("SSE_DONE_MISSING")
    if turn_response.get("status_code") != 200 or snapshot.get("status") != "completed":
        failures.append("TURN_NOT_COMPLETED")
    if capability != case["expected_capability"]:
        failures.append("ROUTE_MISMATCH")
    if state not in case["allowed_states"]:
        failures.append("ANSWER_STATE_INVALID")
    if case.get("require_claims") and not claims and state not in {"insufficient", "out_of_scope"}:
        failures.append("CLAIMS_MISSING")
    if case.get("require_evidence") and not evidence and state not in {"insufficient", "out_of_scope"}:
        failures.append("EVIDENCE_MISSING")
    if len(claims) < int(case.get("min_claims") or 0):
        failures.append("CLAIM_CARDINALITY_TOO_LOW")
    if case.get("allow_empty_or_clarify") and state == "out_of_scope" and answer.get("degradation") not in {"clarify", "empty_result"}:
        failures.append("SCREEN_DEGRADATION_UNDISCLOSED")
    required_text = case.get("required_text")
    if required_text and str(required_text).casefold() not in str(answer.get("text") or "").casefold():
        failures.append("REQUIRED_GUIDANCE_MISSING")
    if _contains_forbidden(snapshot):
        failures.append("FORBIDDEN_PAYLOAD_LEAK")

    return {
        "case": case["case"],
        "input": case["text"],
        "expected_capability": case["expected_capability"],
        "allowed_states": case["allowed_states"],
        "passed": not failures,
        "failures": failures,
        "status_code": post.get("status_code"),
        "elapsed_ms": post.get("elapsed_ms"),
        "turn_id": turn_id,
        "capability_id": capability,
        "answer_state": state,
        "claims_count": len(claims),
        "evidence_count": len(evidence),
        "answer_text": answer.get("text"),
        "degradation": answer.get("degradation"),
        "sse_event_types": [item.get("event") for item in events],
        "turn_detail_status_code": turn_response.get("status_code"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:18001")
    parser.add_argument("--timeout", type=float, default=45.0)
    parser.add_argument("--keep-data", action="store_true")
    parser.add_argument(
        "--cases-file",
        type=Path,
        help="Optional JSON array of evaluator cases. Each case follows the built-in CASES schema.",
    )
    parser.add_argument(
        "--output-prefix",
        default="r1_v2_evaluator_tunnel",
        help="Prefix for generated report names (default: r1_v2_evaluator_tunnel).",
    )
    args = parser.parse_args()

    cases = CASES
    if args.cases_file:
        try:
            loaded_cases = json.loads(args.cases_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit(f"unable to load cases file {args.cases_file}: {exc}") from exc
        if not isinstance(loaded_cases, list) or not all(isinstance(case, dict) for case in loaded_cases):
            raise SystemExit("cases file must be a JSON array of objects")
        required = {"case", "text", "expected_capability", "allowed_states"}
        invalid = [str(case.get("case", index)) for index, case in enumerate(loaded_cases) if not required.issubset(case)]
        if invalid:
            raise SystemExit(f"cases missing required fields: {', '.join(invalid)}")
        cases = tuple(loaded_cases)

    cfg = {key: value for key, value in dotenv_values(ROOT / ".env").items() if value is not None}
    run_id = "r1-v2-eval-" + uuid.uuid4().hex[:10]
    client = HttpClient(args.base_url, args.timeout)
    created_turn_ids: set[str] = set()
    created_conversation_ids: set[str] = set()
    before_counts: dict[str, Any] | None = None
    try:
        before_counts = query_v2_counts(cfg)
    except Exception as exc:
        before_counts = {"query_error": f"{type(exc).__name__}: {exc}"}

    capabilities = client.request("GET", "/api/v2/ai/chat/capabilities")
    if capabilities.get("status_code") != 200:
        raise SystemExit(f"capability bootstrap failed: {capabilities}")
    results = [_evaluate_case(client, case, run_id, created_turn_ids, created_conversation_ids) for case in cases]

    cleanup: dict[str, Any] = {"status": "skipped"}
    counts_before_cleanup: dict[str, Any] | None = None
    if not args.keep_data:
        try:
            counts_before_cleanup = query_v2_counts(cfg)
            cleanup = cleanup_created_rows(cfg, created_turn_ids, created_conversation_ids)
            cleanup["after_cleanup_counts"] = query_v2_counts(cfg)
            cleanup["status"] = "pass"
        except Exception as exc:
            cleanup = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}

    passed = sum(1 for result in results if result["passed"])
    failed = len(results) - passed
    # A manual browser session may legitimately exist while the evaluator runs.
    # The isolation gate is that this run returns every table count to its own
    # pre-run baseline, not that it deletes unrelated user test data.
    cleanup_empty = (
        cleanup.get("status") == "pass"
        and before_counts is not None
        and cleanup.get("after_cleanup_counts") == before_counts
    )
    report = {
        "schema_version": "r1_v2_evaluator",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "run_id": run_id,
        "surface": "ai_chat_v2_http_sse",
        "transport": {"base_url": args.base_url, "postgres_port": int(cfg.get("POSTGRES_PORT", "15432")), "tunnel": True},
        "manifest": "contracts/ai_chat/v2/eval_manifest.v1.json",
        "strata": {"persona": "internal", "locale": "vi", "answerability": "answerable/partial/insufficient"},
        "summary": {
            "total": len(results),
            "passed": passed,
            "failed": failed,
            "pass_rate": round(passed / len(results), 4) if results else 0,
            "route_accuracy": round(sum(1 for item in results if "ROUTE_MISMATCH" not in item["failures"]) / len(results), 4) if results else 0,
            "hard_zero_forbidden_payload": not any("FORBIDDEN_PAYLOAD_LEAK" in item["failures"] for item in results),
            "cleanup_empty": cleanup_empty,
            "release_gate_passed": failed == 0 and cleanup_empty,
        },
        "database": {"before_counts": before_counts, "counts_before_cleanup": counts_before_cleanup, "cleanup": cleanup},
        "results": results,
    }
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = OUTPUT_DIR / f"{args.output_prefix}_{stamp}.json"
    md_path = OUTPUT_DIR / f"{args.output_prefix}_{stamp}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        f"# R1 v2 Evaluator — {run_id}",
        "",
        f"- Generated: `{report['generated_at']}`",
        f"- Endpoint: `{args.base_url}`",
        "- Data: real CLAW reads via VPS PostgreSQL tunnel",
        "",
        "## Summary",
        "",
        f"- Route cases: **{passed}/{len(results)}**",
        f"- Route accuracy: **{report['summary']['route_accuracy']:.2%}**",
        f"- Hard-zero forbidden payload: **{'PASS' if report['summary']['hard_zero_forbidden_payload'] else 'FAIL'}**",
        f"- Cleanup: **{cleanup.get('status')}**; empty after cleanup: **{cleanup_empty}**",
        f"- Evaluator gate: **{'PASS' if report['summary']['release_gate_passed'] else 'BLOCKED'}**",
        "",
        "## Route results",
        "",
        "| Case | Pass | Capability | State | Claims | Evidence | Failures |",
        "|---|---:|---|---|---:|---:|---|",
    ]
    for item in results:
        lines.append(f"| `{item['case']}` | {'PASS' if item['passed'] else 'FAIL'} | `{item.get('capability_id')}` | `{item.get('answer_state')}` | `{item.get('claims_count')}` | `{item.get('evidence_count')}` | {', '.join(item.get('failures') or []) or '—'} |")
    lines.extend([
        "",
        "## Scope note",
        "",
        "This evaluator validates target v2 AnswerState/claims/evidence semantics for one internal Vietnamese route stratum. It does not replace the required multi-persona/locale holdout evaluator, Nginx failure tests, load/2× burst tests, frontend accessibility checks, or release-owner approvals.",
        "",
        "## Safety",
        "",
        "- Only turn/conversation IDs created by this run are deleted.",
        "- Legacy Chat/Agents tables are not touched.",
        "- `AI_CHAT_V2_ENABLED` is required only in the local test process.",
    ])
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"json": str(json_path), "markdown": str(md_path), "summary": report["summary"], "cleanup": cleanup}, ensure_ascii=False))
    return 0 if report["summary"]["release_gate_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
