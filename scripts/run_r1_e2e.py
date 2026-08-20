#!/usr/bin/env python3
"""Run local HTTP/SSE R1 Chat v2 E2E against PostgreSQL through the VPS tunnel.

The runner writes a v1-style JSON/Markdown report under output/ai_chat_eval and
cleans only the v2 rows created by this run. It never deletes legacy rows.
"""

from __future__ import annotations

import argparse
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, build_opener

import psycopg
from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "output" / "ai_chat_eval"


@dataclass
class HttpClient:
    base_url: str
    timeout: float = 45.0
    jar: CookieJar = field(default_factory=CookieJar)

    def __post_init__(self) -> None:
        self.opener = build_opener()
        self.opener.add_handler(__import__("urllib.request", fromlist=["HTTPCookieProcessor"]).HTTPCookieProcessor(self.jar))

    def request(self, method: str, path: str, payload: dict[str, Any] | None = None, *, headers: dict[str, str] | None = None) -> dict[str, Any]:
        url = urljoin(self.base_url.rstrip("/") + "/", path.lstrip("/"))
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        request_headers = {"Accept": "application/json", **(headers or {})}
        if body is not None:
            request_headers["Content-Type"] = "application/json"
        request = Request(url, data=body, headers=request_headers, method=method.upper())
        started = time.perf_counter()
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                raw = response.read()
                status = int(response.status)
                content_type = response.headers.get("Content-Type", "")
        except HTTPError as exc:
            raw = exc.read()
            status = int(exc.code)
            content_type = exc.headers.get("Content-Type", "") if exc.headers else ""
        except (URLError, TimeoutError, OSError) as exc:
            return {"status_code": 0, "elapsed_ms": round((time.perf_counter() - started) * 1000), "error": type(exc).__name__ + ": " + str(exc)}
        text = raw.decode("utf-8", errors="replace")
        parsed: Any = None
        if "json" in content_type or text.lstrip().startswith(("{", "[")):
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                parsed = None
        return {"status_code": status, "elapsed_ms": round((time.perf_counter() - started) * 1000), "json": parsed, "text": text[:20000]}

    def csrf_header(self) -> dict[str, str]:
        for cookie in self.jar:
            if cookie.name == "csrftoken":
                return {"X-CSRFToken": cookie.value}
        return {}


def parse_sse(text: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    current: dict[str, Any] = {}
    data_lines: list[str] = []
    for line in text.splitlines() + [""]:
        if not line:
            if current or data_lines:
                data_text = "\n".join(data_lines)
                try:
                    data: Any = json.loads(data_text) if data_text else None
                except json.JSONDecodeError:
                    data = data_text
                events.append({**current, "data": data})
            current = {}
            data_lines = []
            continue
        if line.startswith("id:"):
            current["id"] = line[3:].strip()
        elif line.startswith("event:"):
            current["event"] = line[6:].strip()
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
    return events


def load_turn_snapshot(client: HttpClient, turn_id: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    if not turn_id:
        return {"status_code": 0, "elapsed_ms": 0, "error": "missing turn_id"}, {}
    response = client.request("GET", f"/api/v2/ai/chat/turns/{turn_id}")
    return response, response.get("json") or {}


def cookie_names(client: HttpClient) -> list[str]:
    return sorted(cookie.name for cookie in client.jar)


def query_v2_counts(cfg: dict[str, str]) -> dict[str, int]:
    tables = ("ai_chat_conversations_v2", "ai_chat_turns_v2", "ai_chat_events_v2", "ai_chat_evidence_v2", "ai_chat_usage_ledger_v2")
    result: dict[str, int] = {}
    with psycopg.connect(
        host=cfg.get("POSTGRES_HOST", "127.0.0.1"),
        port=int(cfg.get("POSTGRES_PORT", "15432")),
        dbname=cfg.get("POSTGRES_DB", "openclaw"),
        user=cfg.get("POSTGRES_USER"),
        password=cfg.get("POSTGRES_PASSWORD"),
        connect_timeout=8,
    ) as connection:
        with connection.cursor() as cursor:
            for table in tables:
                cursor.execute(f"SELECT count(*) FROM tradingweb_app.{table}")
                result[table] = int(cursor.fetchone()[0])
    return result


def cleanup_created_rows(cfg: dict[str, str], turn_ids: set[str], conversation_ids: set[str]) -> dict[str, Any]:
    if not turn_ids and not conversation_ids:
        return {"deleted_turns": 0, "deleted_conversations": 0}
    with psycopg.connect(
        host=cfg.get("POSTGRES_HOST", "127.0.0.1"),
        port=int(cfg.get("POSTGRES_PORT", "15432")),
        dbname=cfg.get("POSTGRES_DB", "openclaw"),
        user=cfg.get("POSTGRES_USER"),
        password=cfg.get("POSTGRES_PASSWORD"),
        connect_timeout=8,
    ) as connection:
        with connection.cursor() as cursor:
            turn_values = list(turn_ids)
            if turn_values:
                placeholders = ",".join(["%s"] * len(turn_values))
                for table in ("ai_chat_usage_ledger_v2", "ai_chat_evidence_v2", "ai_chat_events_v2"):
                    cursor.execute(f"DELETE FROM tradingweb_app.{table} WHERE turn_id IN ({placeholders})", turn_values)
                cursor.execute(f"DELETE FROM tradingweb_app.ai_chat_turns_v2 WHERE id IN ({placeholders})", turn_values)
            deleted_turns = cursor.rowcount if turn_values else 0
            conversation_values = list(conversation_ids)
            if conversation_values:
                placeholders = ",".join(["%s"] * len(conversation_values))
                cursor.execute(f"DELETE FROM tradingweb_app.ai_chat_conversations_v2 WHERE id IN ({placeholders})", conversation_values)
            deleted_conversations = cursor.rowcount if conversation_values else 0
        connection.commit()
    return {"deleted_turns": deleted_turns, "deleted_conversations": deleted_conversations}


def case_result(name: str, response: dict[str, Any], *, expected_status: int, predicate: bool, failures: list[str], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "case": name,
        "passed": bool(response.get("status_code") == expected_status and predicate and not failures),
        "status_code": response.get("status_code"),
        "elapsed_ms": response.get("elapsed_ms"),
        "expected_status": expected_status,
        "failures": failures,
        **(extra or {}),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:18001")
    parser.add_argument("--timeout", type=float, default=45.0)
    parser.add_argument("--keep-data", action="store_true", help="Do not delete rows created by this run")
    args = parser.parse_args()

    cfg = {key: value for key, value in dotenv_values(ROOT / ".env").items() if value is not None}
    run_id = "r1-v2-e2e-" + uuid.uuid4().hex[:10]
    generated_at = datetime.now(timezone.utc).isoformat()
    results: list[dict[str, Any]] = []
    created_turn_ids: set[str] = set()
    created_conversation_ids: set[str] = set()
    client = HttpClient(args.base_url, args.timeout)
    second_client = HttpClient(args.base_url, args.timeout)

    def record(name: str, http_response: dict[str, Any], expected_status: int, predicate: bool, failures: list[str], **extra: Any) -> dict[str, Any]:
        result = case_result(name, http_response, expected_status=expected_status, predicate=predicate, failures=failures, extra=extra)
        results.append(result)
        return result

    before_counts: dict[str, int] | None = None
    try:
        before_counts = query_v2_counts(cfg)
    except Exception as exc:
        before_counts = {"query_error": str(exc)}  # type: ignore[assignment]

    capabilities = client.request("GET", "/api/v2/ai/chat/capabilities")
    cap_json = capabilities.get("json") or {}
    record(
        "bootstrap_capabilities",
        capabilities,
        200,
        cap_json.get("version") == "capability_catalog.v1" and "csrftoken" in cookie_names(client) and "tw_chat_session" in cookie_names(client),
        ["CAPABILITY_BOOTSTRAP_INVALID"] if not (cap_json.get("version") == "capability_catalog.v1" and "csrftoken" in cookie_names(client) and "tw_chat_session" in cookie_names(client)) else [],
        response=cap_json,
        cookies=cookie_names(client),
    )

    education_key = f"{run_id}-education"
    education_post = client.request("POST", "/api/v2/ai/chat/turns", {"text": "P/E là gì?", "idempotency_key": education_key}, headers={**client.csrf_header(), "Idempotency-Key": education_key})
    education_json = education_post.get("json") or {}
    if education_json.get("turn_id"):
        created_turn_ids.add(str(education_json["turn_id"]))
        created_conversation_ids.add(str(education_json.get("conversation_id")))
    education_events_response = client.request("GET", education_json.get("events_url", "/missing-events")) if education_json.get("events_url") else {"status_code": 0, "elapsed_ms": 0, "error": "missing events_url"}
    education_events = parse_sse(education_events_response.get("text", ""))
    education_turn_response, education_terminal = load_turn_snapshot(client, education_json.get("turn_id"))
    education_done = any(event.get("event") == "done" for event in education_events)
    record(
        "education_http_sse",
        education_post,
        202,
        education_terminal.get("status") == "completed" and education_turn_response.get("status_code") == 200 and education_done,
        (["TURN_NOT_COMPLETED"] if education_terminal.get("status") != "completed" else [])
        + (["TURN_DETAIL_HTTP_FAILED"] if education_turn_response.get("status_code") != 200 else [])
        + (["SSE_HTTP_FAILED"] if education_events_response.get("status_code") != 200 else [])
        + (["SSE_DONE_MISSING"] if not education_done else []),
        response=education_json,
        events_response=education_events_response,
        turn_detail_response=education_turn_response,
        sse_events=education_events,
        terminal=education_terminal,
    )

    fact_key = f"{run_id}-fact"
    fact_post = client.request("POST", "/api/v2/ai/chat/turns", {"text": "ROE của ACB", "idempotency_key": fact_key}, headers={**client.csrf_header(), "Idempotency-Key": fact_key})
    fact_json = fact_post.get("json") or {}
    if fact_json.get("turn_id"):
        created_turn_ids.add(str(fact_json["turn_id"]))
        created_conversation_ids.add(str(fact_json.get("conversation_id")))
    fact_events_response = client.request("GET", fact_json.get("events_url", "/missing-events")) if fact_json.get("events_url") else {"status_code": 0, "elapsed_ms": 0, "error": "missing events_url"}
    fact_events = parse_sse(fact_events_response.get("text", ""))
    fact_turn_response, fact_terminal = load_turn_snapshot(client, fact_json.get("turn_id"))
    fact_done = any(event.get("event") == "done" for event in fact_events)
    record(
        "financial_fact_real_claw",
        fact_post,
        202,
        fact_terminal.get("status") == "completed" and bool(fact_terminal.get("evidence")) and fact_turn_response.get("status_code") == 200 and fact_done,
        (["TURN_NOT_COMPLETED"] if fact_terminal.get("status") != "completed" else [])
        + (["EVIDENCE_MISSING"] if not fact_terminal.get("evidence") else [])
        + (["TURN_DETAIL_HTTP_FAILED"] if fact_turn_response.get("status_code") != 200 else [])
        + (["SSE_HTTP_FAILED"] if fact_events_response.get("status_code") != 200 else [])
        + (["SSE_DONE_MISSING"] if not fact_done else []),
        response=fact_json,
        turn_detail_response=fact_turn_response,
        sse_events=fact_events,
        terminal=fact_terminal,
    )

    comparison_key = f"{run_id}-comparison"
    comparison_post = client.request("POST", "/api/v2/ai/chat/turns", {"text": "So sánh ROE ACB và TCB", "idempotency_key": comparison_key}, headers={**client.csrf_header(), "Idempotency-Key": comparison_key})
    comparison_json = comparison_post.get("json") or {}
    if comparison_json.get("turn_id"):
        created_turn_ids.add(str(comparison_json["turn_id"]))
        created_conversation_ids.add(str(comparison_json.get("conversation_id")))
    comparison_events_response = client.request("GET", comparison_json.get("events_url", "/missing-events")) if comparison_json.get("events_url") else {"status_code": 0, "elapsed_ms": 0, "error": "missing events_url"}
    comparison_events = parse_sse(comparison_events_response.get("text", ""))
    comparison_turn_response, comparison_terminal = load_turn_snapshot(client, comparison_json.get("turn_id"))
    comparison_done = any(event.get("event") == "done" for event in comparison_events)
    record(
        "comparison_real_claw",
        comparison_post,
        202,
        comparison_terminal.get("status") == "completed" and len(comparison_terminal.get("answer", {}).get("claims", [])) >= 2 and comparison_turn_response.get("status_code") == 200 and comparison_done,
        (["TURN_NOT_COMPLETED"] if comparison_terminal.get("status") != "completed" else [])
        + (["SYMMETRIC_CLAIMS_MISSING"] if len(comparison_terminal.get("answer", {}).get("claims", [])) < 2 else [])
        + (["TURN_DETAIL_HTTP_FAILED"] if comparison_turn_response.get("status_code") != 200 else [])
        + (["SSE_HTTP_FAILED"] if comparison_events_response.get("status_code") != 200 else [])
        + (["SSE_DONE_MISSING"] if not comparison_done else []),
        response=comparison_json,
        turn_detail_response=comparison_turn_response,
        sse_events=comparison_events,
        terminal=comparison_terminal,
    )

    market_key = f"{run_id}-market"
    market_post = client.request("POST", "/api/v2/ai/chat/turns", {"text": "Giá cổ phiếu ACB", "idempotency_key": market_key}, headers={**client.csrf_header(), "Idempotency-Key": market_key})
    market_json = market_post.get("json") or {}
    if market_json.get("turn_id"):
        created_turn_ids.add(str(market_json["turn_id"]))
        created_conversation_ids.add(str(market_json.get("conversation_id")))
    market_events_response = client.request("GET", market_json.get("events_url", "/missing-events")) if market_json.get("events_url") else {"status_code": 0, "elapsed_ms": 0, "error": "missing events_url"}
    market_events = parse_sse(market_events_response.get("text", ""))
    market_turn_response, market_terminal = load_turn_snapshot(client, market_json.get("turn_id"))
    market_done = any(event.get("event") == "done" for event in market_events)
    record(
        "market_snapshot_real_claw",
        market_post,
        202,
        market_terminal.get("status") == "completed" and bool(market_terminal.get("evidence")) and market_turn_response.get("status_code") == 200 and market_done,
        (["TURN_NOT_COMPLETED"] if market_terminal.get("status") != "completed" else [])
        + (["EVIDENCE_MISSING"] if not market_terminal.get("evidence") else [])
        + (["TURN_DETAIL_HTTP_FAILED"] if market_turn_response.get("status_code") != 200 else [])
        + (["SSE_HTTP_FAILED"] if market_events_response.get("status_code") != 200 else [])
        + (["SSE_DONE_MISSING"] if not market_done else []),
        response=market_json,
        turn_detail_response=market_turn_response,
        sse_events=market_events,
        terminal=market_terminal,
    )

    replay = client.request("POST", "/api/v2/ai/chat/turns", {"text": "P/E là gì?", "idempotency_key": education_key}, headers={**client.csrf_header(), "Idempotency-Key": education_key})
    record("idempotency_replay", replay, 200, replay.get("json", {}).get("turn_id") == education_json.get("turn_id"), ["REPLAY_MISMATCH"] if replay.get("json", {}).get("turn_id") != education_json.get("turn_id") else [], response=replay.get("json"))

    conflict = client.request("POST", "/api/v2/ai/chat/turns", {"text": "ROE là gì?", "idempotency_key": education_key}, headers={**client.csrf_header(), "Idempotency-Key": education_key})
    record("idempotency_conflict", conflict, 409, conflict.get("json", {}).get("error", {}).get("code") == "IDEMPOTENCY_CONFLICT", ["CONFLICT_CODE_MISSING"] if conflict.get("json", {}).get("error", {}).get("code") != "IDEMPOTENCY_CONFLICT" else [], response=conflict.get("json"))

    cancel_key = f"{run_id}-cancel"
    cancel_post = client.request("POST", "/api/v2/ai/chat/turns", {"text": "P/E là gì?", "idempotency_key": cancel_key}, headers={**client.csrf_header(), "Idempotency-Key": cancel_key})
    cancel_json = cancel_post.get("json") or {}
    if cancel_json.get("turn_id"):
        created_turn_ids.add(str(cancel_json["turn_id"]))
        created_conversation_ids.add(str(cancel_json.get("conversation_id")))
    cancel_response = client.request("POST", f"/api/v2/ai/chat/turns/{cancel_json.get('turn_id', 'missing')}/cancel", headers=client.csrf_header())
    record("cancel_before_execution", cancel_response, 200, cancel_response.get("json", {}).get("status") == "cancelled", ["CANCEL_NOT_TERMINAL"] if cancel_response.get("json", {}).get("status") != "cancelled" else [], response=cancel_response.get("json"))

    disabled = client.request("POST", "/api/v2/ai/chat/turns", {"text": "Giải thích báo cáo", "capability_id": "document_explanation", "idempotency_key": f"{run_id}-disabled"}, headers={**client.csrf_header(), "Idempotency-Key": f"{run_id}-disabled"})
    record("disabled_document_capability", disabled, 404, disabled.get("json", {}).get("error", {}).get("code") == "CAPABILITY_DISABLED", ["DISABLED_CAPABILITY_FALLBACK"] if disabled.get("json", {}).get("error", {}).get("code") != "CAPABILITY_DISABLED" else [], response=disabled.get("json"))

    unauth_client = HttpClient(args.base_url, args.timeout)
    unauth_client.request("GET", "/api/v2/ai/chat/capabilities")
    for cookie in list(unauth_client.jar):
        if cookie.name == "tw_chat_session":
            unauth_client.jar.clear(cookie.domain, cookie.path, cookie.name)
    unauth = unauth_client.request(
        "POST",
        "/api/v2/ai/chat/turns",
        {"text": "P/E là gì?", "idempotency_key": f"{run_id}-unauth"},
        headers=unauth_client.csrf_header(),
    )
    unauth_json = unauth.get("json") or {}
    record("missing_guest_binding", unauth, 401, unauth_json.get("error", {}).get("code") == "UNAUTHENTICATED", ["UNAUTHENTICATED_NOT_ENFORCED"] if unauth_json.get("error", {}).get("code") != "UNAUTHENTICATED" else [], response=unauth_json)

    second_client.request("GET", "/api/v2/ai/chat/capabilities")
    owner_check = second_client.request("GET", f"/api/v2/ai/chat/turns/{education_json.get('turn_id', 'missing')}")
    owner_json = owner_check.get("json") or {}
    record("cross_guest_turn_isolation", owner_check, 404, owner_json.get("error", {}).get("code") == "NOT_FOUND", ["CROSS_GUEST_ACCESS"] if owner_json.get("error", {}).get("code") != "NOT_FOUND" else [], response=owner_json)

    cleanup: dict[str, Any] = {"skipped": True}
    after_before_cleanup: dict[str, int] | None = None
    if not args.keep_data:
        try:
            after_before_cleanup = query_v2_counts(cfg)
            cleanup = cleanup_created_rows(cfg, created_turn_ids, created_conversation_ids)
            cleanup["after_cleanup_counts"] = query_v2_counts(cfg)
            cleanup["status"] = "pass"
        except Exception as exc:
            cleanup = {"status": "failed", "error": type(exc).__name__ + ": " + str(exc)}

    passed = sum(1 for item in results if item["passed"])
    failed = len(results) - passed
    report = {
        "schema_version": "r1_v2_e2e",
        "generated_at": generated_at,
        "surface": "ai_chat_v2_http_sse",
        "run_id": run_id,
        "transport": {"base_url": args.base_url, "postgres_host": cfg.get("POSTGRES_HOST", "127.0.0.1"), "postgres_port": int(cfg.get("POSTGRES_PORT", "15432")), "tunnel": True},
        "database": {"name": cfg.get("POSTGRES_DB", "openclaw"), "schema": "tradingweb_app", "before_counts": before_counts, "counts_before_cleanup": after_before_cleanup, "cleanup": cleanup},
        "summary": {"total": len(results), "passed": passed, "failed": failed, "pass_rate": round(passed / len(results), 4) if results else 0, "release_gate_passed": failed == 0 and cleanup.get("status") == "pass"},
        "results": results,
    }
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = OUTPUT_DIR / f"r1_v2_e2e_tunnel_{stamp}.json"
    md_path = OUTPUT_DIR / f"r1_v2_e2e_tunnel_{stamp}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    lines = [
        f"# R1 v2 E2E Tunnel Report — {run_id}",
        "",
        f"- Generated: `{generated_at}`",
        f"- Surface: `{report['surface']}`",
        f"- Base URL: `{args.base_url}`",
        f"- PostgreSQL: `{cfg.get('POSTGRES_DB', 'openclaw')}` via `127.0.0.1:{cfg.get('POSTGRES_PORT', '15432')}` tunnel",
        "",
        "## Summary",
        "",
        f"- Total: **{len(results)}**",
        f"- Passed: **{passed}**",
        f"- Failed: **{failed}**",
        f"- Pass rate: **{report['summary']['pass_rate']:.2%}**",
        f"- Release gate: **{'PASS' if report['summary']['release_gate_passed'] else 'BLOCKED'}**",
        f"- Cleanup: **{cleanup.get('status', 'skipped')}**",
        "",
        "## Cases",
        "",
        "| Case | Status | HTTP | Latency | Failures |",
        "|---|---:|---:|---:|---|",
    ]
    for item in results:
        status = "PASS" if item["passed"] else "FAIL"
        lines.append(f"| `{item['case']}` | {status} | `{item.get('status_code')}` | `{item.get('elapsed_ms')} ms` | {', '.join(item.get('failures') or []) or '—'} |")
    lines.extend(["", "## Safety notes", "", "- The runner writes only its own v2 turn/conversation IDs and deletes only those IDs.", "- Legacy `ai_chat_*` and `ai_analysis_*` rows are not touched.", "- `AI_CHAT_V2_ENABLED` must be enabled only for the local test process; production endpoint remains disabled."])
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"json": str(json_path), "markdown": str(md_path), "summary": report["summary"], "cleanup": cleanup}, ensure_ascii=False))
    return 0 if report["summary"]["release_gate_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
