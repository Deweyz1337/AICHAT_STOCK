#!/usr/bin/env python3
"""Run the R3 graph-readiness JSONL catalog against Chat API v2."""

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


CAPABILITY_ROUTE = {
    "document_explanation": "R2",
    "relationship_graph": "R3",
    "current_news": "R4",
    "directional_outlook": "R4",
}


def load_cases(path: Path) -> list[dict[str, Any]]:
    cases = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    ids = [str(case.get("id") or "") for case in cases]
    if not cases or any(not value for value in ids) or len(set(ids)) != len(ids):
        raise SystemExit("catalog must contain non-empty unique ids")
    return cases


def observed_routes(answer: dict[str, Any], capability_id: str | None) -> dict[str, list[str]]:
    routing = answer.get("routing") or {}
    attempted = [
        str(item)
        for item in routing.get("attempted_routes") or routing.get("selected_routes") or []
        if str(item)
    ]
    qualified = [str(item) for item in routing.get("coverage_qualified_routes") or [] if str(item)]
    answering = [str(item) for item in routing.get("answering_routes") or [] if str(item)]
    fallback_route = CAPABILITY_ROUTE.get(capability_id, "R1") if capability_id else None
    if not attempted and fallback_route:
        attempted = [fallback_route]
    if "answering_routes" not in routing and answer.get("evidence") and answer.get("state") in {"full", "conditional", "partial"} and fallback_route:
        answering = [fallback_route]
    return {
        "attempted": list(dict.fromkeys(attempted)),
        "qualified": list(dict.fromkeys(qualified)),
        "answering": list(dict.fromkeys(answering)),
    }


def expected_route_match(expected: str, actual: list[str]) -> bool:
    if expected == "R2_R3_FUSION":
        return {"R2", "R3"}.issubset(actual)
    return expected in actual


def run_turn(
    client: HttpClient,
    case: dict[str, Any],
    *,
    conversation_id: str | None,
    default_known_as_of: str,
) -> dict[str, Any]:
    key = "r3-live-" + uuid.uuid4().hex
    payload: dict[str, Any] = {
        "text": case["question"],
        "idempotency_key": key,
        "known_as_of": case.get("as_of") or default_known_as_of,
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
            "error": admitted.get("json") or admitted.get("error") or admitted.get("text"),
            "elapsed_ms": round((time.perf_counter() - started) * 1000),
        }
    events_url = admitted_json.get("events_url") or f"/api/v2/ai/chat/turns/{turn_id}/events"
    events = client.request("GET", events_url)
    snapshot_response = client.request("GET", f"/api/v2/ai/chat/turns/{turn_id}")
    snapshot = snapshot_response.get("json") or {}
    answer = snapshot.get("answer") or {}
    evidence = snapshot.get("evidence") or []
    routes = observed_routes(answer, snapshot.get("capability_id"))
    state = answer.get("state")
    answered = state in {"full", "conditional", "partial"}
    return {
        "turn_id": turn_id,
        "conversation_id": snapshot.get("conversation_id") or admitted_json.get("conversation_id"),
        "status": snapshot.get("status"),
        "capability_id": snapshot.get("capability_id"),
        "answer_state": state,
        "degradation": answer.get("degradation"),
        "answer_text": answer.get("text") or "",
        "evidence": evidence,
        "routing": answer.get("routing") or {},
        "selected_routes": routes["attempted"],
        "attempted_routes": routes["attempted"],
        "coverage_qualified_routes": routes["qualified"],
        "answering_routes": routes["answering"],
        "error": snapshot.get("error"),
        "events_status": events.get("status_code"),
        "elapsed_ms": round((time.perf_counter() - started) * 1000),
        "checks": {
            "transport_completed": snapshot.get("status") == "completed",
            "evidence_bound_if_answered": not answered or bool(evidence),
            "expected_route_attempted": expected_route_match(
                str(case["expected_route"]), routes["attempted"]
            ),
            "expected_route_qualified": expected_route_match(
                str(case["expected_route"]), routes["qualified"]
            ),
            "expected_route_answered": expected_route_match(
                str(case["expected_route"]), routes["answering"]
            ),
            # Backward-compatible name used by existing report consumers.
            "expected_route_match": expected_route_match(
                str(case["expected_route"]), routes["attempted"]
            ),
        },
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    planners = [
        row["result"].get("routing", {}).get("semantic_planner") or {}
        for row in rows
    ]
    successes = [planner for planner in planners if planner.get("status") in {"shadow", "selected"}]
    answered = [
        row for row in rows
        if row["result"].get("answer_state") in {"full", "conditional", "partial"}
    ]
    return {
        "case_count": len(rows),
        "completed_count": sum(row["result"].get("status") == "completed" for row in rows),
        "answered_count": len(answered),
        "answered_with_evidence_count": sum(bool(row["result"].get("evidence")) for row in answered),
        "expected_route_match_count": sum(
            row["result"].get("checks", {}).get("expected_route_match") is True
            for row in rows
        ),
        "expected_route_qualified_count": sum(
            row["result"].get("checks", {}).get("expected_route_qualified") is True
            for row in rows
        ),
        "expected_route_answered_count": sum(
            row["result"].get("checks", {}).get("expected_route_answered") is True
            for row in rows
        ),
        "states": dict(Counter(str(row["result"].get("answer_state")) for row in rows)),
        "selected_route_sets": dict(Counter(
            "+".join(row["result"].get("selected_routes") or ["none"])
            for row in rows
        )),
        "coverage_qualified_route_sets": dict(Counter(
            "+".join(row["result"].get("coverage_qualified_routes") or ["none"])
            for row in rows
        )),
        "answering_route_sets": dict(Counter(
            "+".join(row["result"].get("answering_routes") or ["none"])
            for row in rows
        )),
        "degradations": dict(Counter(str(row["result"].get("degradation")) for row in rows)),
        "semantic_planner_statuses": dict(Counter(str(planner.get("status")) for planner in planners)),
        "semantic_planner_error_types": dict(Counter(
            str(planner.get("error_type"))
            for planner in planners
            if planner.get("error_type")
        )),
        "semantic_obligation_kinds": dict(Counter(
            str(kind)
            for planner in successes
            for kind in planner.get("obligation_kinds") or []
        )),
        "semantic_input_tokens": sum(
            int((planner.get("usage") or {}).get("input_tokens") or 0)
            for planner in successes
        ),
        "semantic_output_tokens": sum(
            int((planner.get("usage") or {}).get("output_tokens") or 0)
            for planner in successes
        ),
        "warning": (
            "Route/evidence checks are diagnostics. Financial truth and completeness "
            "still require source-grounded gold review."
        ),
    }


def write_markdown(path: Path, payload: dict[str, Any]) -> None:
    summary = payload["summary"]
    lines = [
        "# R3 live catalog run",
        "",
        f"- Run: `{payload['run_id']}`",
        f"- Completed: {summary['completed_count']}/{summary['case_count']}",
        f"- Expected route match: {summary['expected_route_match_count']}/{summary['case_count']}",
        f"- Expected route data-qualified: {summary['expected_route_qualified_count']}/{summary['case_count']}",
        f"- Expected route answered: {summary['expected_route_answered_count']}/{summary['case_count']}",
        f"- Answered: {summary['answered_count']}",
        f"- Answered with evidence: {summary['answered_with_evidence_count']}/{summary['answered_count']}",
        f"- Semantic planner: `{json.dumps(summary['semantic_planner_statuses'], ensure_ascii=False)}`",
        f"- Semantic errors: `{json.dumps(summary['semantic_planner_error_types'], ensure_ascii=False)}`",
        "",
        "| ID | Expected | Attempted | Qualified | Answering | State | Evidence | Degradation |",
        "|---|---|---|---|---|---|---:|---|",
    ]
    for row in payload["cases"]:
        result = row["result"]
        lines.append(
            f"| {row['id']} | {row['expected_route']} | "
            f"{'+'.join(result.get('attempted_routes') or ['none'])} | "
            f"{'+'.join(result.get('coverage_qualified_routes') or ['none'])} | "
            f"{'+'.join(result.get('answering_routes') or ['none'])} | "
            f"{result.get('answer_state')} | {len(result.get('evidence') or [])} | "
            f"{result.get('degradation')} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--known-as-of", default="2026-09-05")
    parser.add_argument("--limit", type=int)
    parser.add_argument(
        "--delay-sec",
        type=float,
        default=2.5,
        help="Delay between LLM-backed turns to stay below provider burst limits",
    )
    parser.add_argument("--output-dir", type=Path, default=Path("output/ai_chat_eval"))
    args = parser.parse_args()
    cases = load_cases(args.catalog)
    if args.limit is not None:
        if args.limit < 1:
            raise SystemExit("--limit must be positive")
        cases = cases[: args.limit]

    client = HttpClient(args.base_url, timeout=90.0)
    bootstrap = client.request("GET", "/api/v2/ai/chat/capabilities")
    if bootstrap.get("status_code") != 200 or not client.csrf_header():
        raise SystemExit(f"chat bootstrap failed: {bootstrap}")

    run_id = datetime.now().strftime("%Y%m%dT%H%M%S")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    suffix = f"_{len(cases)}" if args.limit is not None else ""
    json_path = args.output_dir / f"r3_live{suffix}_{run_id}.json"
    md_path = args.output_dir / f"r3_live{suffix}_{run_id}.md"
    conversations: dict[str, str] = {}
    rows: list[dict[str, Any]] = []
    for index, case in enumerate(cases, 1):
        group = str(case.get("conversation_id") or "")
        result = run_turn(
            client,
            case,
            conversation_id=conversations.get(group) if group else None,
            default_known_as_of=args.known_as_of,
        )
        if group and result.get("conversation_id"):
            conversations[group] = result["conversation_id"]
        rows.append({**case, "result": result})
        payload = {
            "schema": "ai-chat-r3-live-eval/v1",
            "run_id": run_id,
            "base_url": args.base_url,
            "catalog": str(args.catalog),
            "summary": summarize(rows),
            "cases": rows,
        }
        json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if index % 10 == 0 or index == len(cases):
            print(json.dumps({"progress": f"{index}/{len(cases)}", **payload["summary"]}, ensure_ascii=False), flush=True)
        if args.delay_sec > 0 and index != len(cases):
            time.sleep(args.delay_sec)
    write_markdown(md_path, payload)
    print(json.dumps({"json": str(json_path), "markdown": str(md_path), **payload["summary"]}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
