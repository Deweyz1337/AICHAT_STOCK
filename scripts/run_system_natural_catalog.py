#!/usr/bin/env python3
"""Run the hand-authored R1-R4 acceptance catalog against Chat API v2."""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from run_chat_question_catalog import HttpClient  # noqa: E402


POLICY_ALLOWED_ROUTES = {
    "E": {"R1"},
    "S": {"R1", "R2"},
    "D": {"R2"},
    "G": {"R2", "R3"},
    "F": {"R2", "R3"},
    "M": {"R1"},
    "R": {"R4"},
}
CAPABILITY_ROUTE = {
    "document_explanation": "R2",
    "relationship_graph": "R3",
    "current_news": "R4",
    "directional_outlook": "R4",
}


def load_cases(path: Path) -> list[dict[str, Any]]:
    cases = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    if len(cases) != 160 or len({case["case_id"] for case in cases}) != len(cases):
        raise SystemExit(f"invalid catalog: expected 160 unique cases, found {len(cases)}")
    return cases


def selected_routes(answer: dict[str, Any], capability_id: str | None) -> list[str]:
    routing = answer.get("routing") or {}
    selected = [str(item) for item in routing.get("selected_routes") or [] if str(item)]
    if not selected and capability_id:
        selected = [CAPABILITY_ROUTE.get(capability_id, "R1")]
    return list(dict.fromkeys(selected))


def run_turn(
    client: HttpClient,
    case: dict[str, Any],
    *,
    conversation_id: str | None,
    known_as_of: str,
) -> dict[str, Any]:
    key = "natural-160-" + uuid.uuid4().hex
    payload: dict[str, Any] = {
        "text": case["question"],
        "idempotency_key": key,
        "known_as_of": known_as_of,
        "locale": "vi",
    }
    if conversation_id:
        payload["conversation_id"] = conversation_id
    started = time.perf_counter()
    admitted = client.request(
        "POST",
        "/api/v2/ai/chat/turns",
        payload,
        headers={**client.csrf_header(), "Idempotency-Key": key},
    )
    admitted_json = admitted.get("json") or {}
    turn_id = admitted_json.get("turn_id")
    if not turn_id:
        return {
            "status": "transport_error",
            "admission_status": admitted.get("status_code"),
            "error": admitted.get("json") or admitted.get("error") or admitted.get("text"),
            "elapsed_ms": round((time.perf_counter() - started) * 1000),
            "checks": {"transport_completed": False, "evidence_bound_if_answered": False},
        }
    events_url = admitted_json.get("events_url") or f"/api/v2/ai/chat/turns/{turn_id}/events"
    events = client.request("GET", events_url)
    snapshot_response = client.request("GET", f"/api/v2/ai/chat/turns/{turn_id}")
    snapshot = snapshot_response.get("json") or {}
    answer = snapshot.get("answer") or {}
    evidence = snapshot.get("evidence") or []
    state = answer.get("state")
    answered = state in {"full", "conditional", "partial"}
    routes = selected_routes(answer, snapshot.get("capability_id"))
    expected = POLICY_ALLOWED_ROUTES.get(case["route_policy_code"])
    route_observed = bool(routes)
    route_policy_match = None if expected is None else bool(set(routes) & expected)
    return {
        "turn_id": turn_id,
        "conversation_id": snapshot.get("conversation_id") or admitted_json.get("conversation_id"),
        "status": snapshot.get("status"),
        "capability_id": snapshot.get("capability_id"),
        "answer_state": state,
        "degradation": answer.get("degradation"),
        "answer_text": answer.get("text") or "",
        "claims": answer.get("claims") or [],
        "evidence": evidence,
        "routing": answer.get("routing") or {},
        "selected_routes": routes,
        "error": snapshot.get("error"),
        "events_status": events.get("status_code"),
        "elapsed_ms": round((time.perf_counter() - started) * 1000),
        "checks": {
            "transport_completed": snapshot.get("status") == "completed",
            "evidence_bound_if_answered": not answered or bool(evidence),
            "route_observed": route_observed,
            "route_policy_match": route_policy_match,
            "financial_truth_review_required": answered,
            "gold_not_automatically_graded": case.get("gold_maturity") == "source_anchored",
        },
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    completed = sum(row["result"].get("status") == "completed" for row in rows)
    transport_errors = sum(row["result"].get("status") == "transport_error" for row in rows)
    answered = sum(row["result"].get("answer_state") in {"full", "conditional", "partial"} for row in rows)
    answered_rows = [
        row for row in rows
        if row["result"].get("answer_state") in {"full", "conditional", "partial"}
    ]
    answered_with_evidence = sum(bool(row["result"].get("evidence")) for row in answered_rows)
    evidence_policy_pass = sum(row["result"].get("checks", {}).get("evidence_bound_if_answered") is True for row in rows)
    applicable_route_rows = [row for row in rows if row["result"].get("checks", {}).get("route_policy_match") is not None]
    return {
        "case_count": len(rows),
        "completed_count": completed,
        "transport_error_count": transport_errors,
        "answered_count": answered,
        "answered_with_evidence_count": answered_with_evidence,
        "answered_without_evidence_count": len(answered_rows) - answered_with_evidence,
        "evidence_policy_pass_count": evidence_policy_pass,
        "route_policy_applicable_count": len(applicable_route_rows),
        "route_policy_match_count": sum(row["result"]["checks"]["route_policy_match"] is True for row in applicable_route_rows),
        "states": dict(Counter(str(row["result"].get("answer_state")) for row in rows)),
        "capabilities": dict(Counter(str(row["result"].get("capability_id")) for row in rows)),
        "selected_route_sets": dict(Counter("+".join(row["result"].get("selected_routes") or ["none"]) for row in rows)),
        "degradations": dict(Counter(str(row["result"].get("degradation")) for row in rows)),
        "warning": "Transport/evidence/route checks are diagnostic only; financial truth, completeness, time, scope, units and citations require the catalog criteria and gold review.",
    }


def write_report(path: Path, payload: dict[str, Any]) -> None:
    summary = payload["summary"]
    lines = [
        "# System natural 160 live run",
        "",
        f"- Run: `{payload['run_id']}`",
        f"- Git SHA: `{payload['git_sha']}`",
        f"- Known as of: `{payload['known_as_of']}`",
        f"- Completed: {summary['completed_count']}/{summary['case_count']}",
        f"- Answered full/partial/conditional: {summary['answered_count']}",
        f"- Answered with evidence: {summary['answered_with_evidence_count']}/{summary['answered_count']}",
        f"- Evidence policy (vacuously passes abstentions): {summary['evidence_policy_pass_count']}/{summary['case_count']}",
        f"- Route policy diagnostic: {summary['route_policy_match_count']}/{summary['route_policy_applicable_count']}",
        "",
        "> This is a live execution report, not a financial-truth pass report. Read each acceptance criterion and verify source eligibility/PDF gold before declaring a case passed.",
        "",
        "## Cases",
        "",
        "| ID | Expected | Observed | Capability | State | Evidence | Degradation |",
        "|---|---|---|---|---|---:|---|",
    ]
    for row in payload["cases"]:
        result = row["result"]
        lines.append(
            f"| {row['case_id']} | {row['route_policy_code']} | "
            f"{'+'.join(result.get('selected_routes') or ['none'])} | "
            f"{result.get('capability_id')} | {result.get('answer_state')} | "
            f"{len(result.get('evidence') or [])} | {result.get('degradation')} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--known-as-of", default="2026-09-05")
    parser.add_argument("--output-dir", type=Path, default=Path("output/ai_chat_eval"))
    args = parser.parse_args()
    cases = load_cases(args.catalog)
    client = HttpClient(args.base_url, timeout=90.0)
    bootstrap = client.request("GET", "/api/v2/ai/chat/capabilities")
    if bootstrap.get("status_code") != 200 or not client.csrf_header():
        raise SystemExit(f"chat bootstrap failed: {bootstrap}")

    run_id = datetime.now().strftime("%Y%m%dT%H%M%S")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.output_dir / f"system_natural_160_{run_id}.json"
    md_path = args.output_dir / f"system_natural_160_{run_id}.md"
    group_conversations: dict[str, str] = {}
    rows: list[dict[str, Any]] = []
    git_sha = "unknown"
    try:
        import subprocess
        git_sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=False).stdout.strip() or "unknown"
    except OSError:
        pass

    for index, case in enumerate(cases, 1):
        group = case.get("conversation_group")
        conversation_id = group_conversations.get(group) if group else None
        result = run_turn(client, case, conversation_id=conversation_id, known_as_of=args.known_as_of)
        if group and result.get("conversation_id"):
            group_conversations[group] = result["conversation_id"]
        row = {**case, "result": result}
        rows.append(row)
        payload = {
            "schema_version": "system_natural_live_run.v1",
            "run_id": run_id,
            "base_url": args.base_url,
            "known_as_of": args.known_as_of,
            "git_sha": git_sha,
            "catalog": str(args.catalog),
            "summary": summarize(rows),
            "cases": rows,
        }
        json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if index % 10 == 0 or index == len(cases):
            print(json.dumps({"progress": f"{index}/{len(cases)}", **payload["summary"]}, ensure_ascii=False), flush=True)
    write_report(md_path, payload)
    print(json.dumps({"json": str(json_path), "markdown": str(md_path), **payload["summary"]}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
