"""Follow-up evidence checks for the answer-output contract audit.

This runner is intentionally artifact-only.  It reuses the controlled checks
from :mod:`audit_output_contract`, performs GET-only history and SSE replay
reads for the six saved turns, and renders two already-saved MSN quote claims
through the existing React component.  It never submits a turn, calls a
model, or changes application code.

The output directory is separate from the original 47-case audit so that a
follow-up can be compared with the earlier result without overwriting it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from http.cookiejar import LWPCookieJar
from pathlib import Path
from typing import Any, Mapping
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener

import audit_output_contract as base


ROOT = base.ROOT
FOLLOWUP_RUN_ID = "answer_contract_audit_20260913_followup_final"
FIXTURE_PATHS = (
    ROOT / "scripts" / "fixtures" / "answer_contract_semantics.v1.json",
    ROOT / "scripts" / "fixtures" / "answer_contract_numeric.v1.json",
    ROOT / "scripts" / "fixtures" / "answer_contract_channels.v1.json",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical(value: Any) -> str:
    return json.dumps(base.json_safe(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest_json(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def relative(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def parse_json_bytes(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8-sig", errors="replace"))
    except (ValueError, UnicodeDecodeError):
        return None


def body_mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    if isinstance(value, str):
        return base.parse_body(value)
    return {}


def answer_projection(turn: Mapping[str, Any]) -> dict[str, Any]:
    """Return fields whose history contract must equal the saved snapshot."""

    answer = body_mapping(turn.get("answer"))
    evidence = turn.get("evidence")
    evidence_ids = [
        str(item.get("evidence_id"))
        for item in (evidence if isinstance(evidence, list) else ())
        if isinstance(item, Mapping) and item.get("evidence_id") is not None
    ]
    claims = answer.get("claims")
    if not isinstance(claims, list):
        claims = []
    return {
        "turn_id": str(turn.get("turn_id") or ""),
        "text": str(answer.get("text") or ""),
        "state": answer.get("state"),
        "evidence_ids": evidence_ids,
        "claims": claims,
    }


def projection_summary(projection: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if projection is None:
        return None
    text = str(projection.get("text") or "")
    evidence_ids = list(projection.get("evidence_ids") or ())
    claims = list(projection.get("claims") or ())
    return {
        "turn_id": projection.get("turn_id"),
        "text_sha256": base.sha256_bytes(text.encode("utf-8")),
        "text_bytes": len(text.encode("utf-8")),
        "state": projection.get("state"),
        "evidence_id_count": len(evidence_ids),
        "evidence_ids_sha256": digest_json(evidence_ids),
        "claim_count": len(claims),
        "claims_sha256": digest_json(claims),
    }


def projection_equal(left: Mapping[str, Any] | None, right: Mapping[str, Any] | None) -> dict[str, bool]:
    if left is None or right is None:
        return {"text": False, "state": False, "evidence_ids": False, "claims": False, "all": False}
    fields = {field: left.get(field) == right.get(field) for field in ("text", "state", "evidence_ids", "claims")}
    fields["all"] = all(fields.values())
    return fields


def history_turns(payload: Any) -> list[Mapping[str, Any]]:
    if not isinstance(payload, Mapping):
        return []
    turns = payload.get("turns")
    if isinstance(turns, list):
        return [item for item in turns if isinstance(item, Mapping)]
    # Keep this tolerant of a future envelope while avoiding a recursive walk
    # through answer text or evidence metadata.
    for key in ("data", "results", "items"):
        candidate = payload.get(key)
        if isinstance(candidate, list):
            return [item for item in candidate if isinstance(item, Mapping)]
    if payload.get("turn_id"):
        return [payload]
    return []


def http_read_raw(opener, url: str, *, headers: Mapping[str, str] | None = None) -> tuple[dict[str, Any], bytes, Any]:
    started = time.monotonic()
    request_headers = {"Accept": "application/json", **(headers or {})}
    try:
        response = opener.open(Request(url, method="GET", headers=request_headers), timeout=30)
    except HTTPError as exc:
        response = exc
    except (URLError, OSError, TimeoutError) as exc:
        return {"http_status": 0, "error": str(exc), "elapsed_ms": round((time.monotonic() - started) * 1000)}, b"", None
    with response:
        raw = response.read()
        item = {
            "http_status": response.code,
            "elapsed_ms": round((time.monotonic() - started) * 1000),
            "body_sha256": base.sha256_bytes(raw),
            "body_bytes": len(raw),
        }
    return item, raw, parse_json_bytes(raw)


def saved_history_projection(row: Mapping[str, Any]) -> dict[str, Any]:
    snapshot = base.live_snap(row)
    return answer_projection(snapshot)


def saved_event_projection(row: Mapping[str, Any], *, after: int) -> list[dict[str, Any]]:
    events = []
    for event in base.live_events(row):
        sequence = str(event.get("sequence") or "")
        if sequence.isdigit() and int(sequence) > after:
            events.append({
                "sequence": sequence,
                "event": event.get("event"),
                "data": event.get("data"),
            })
    return events


def read_followup_http(live_dir: Path, rows: Mapping[str, Any], base_url: str) -> tuple[dict[str, Any], dict[str, Any]]:
    cookie_path = live_dir / "session.cookies.local"
    if not cookie_path.exists():
        raise base.Blocked(f"missing local cookie jar: {cookie_path}")
    jar = LWPCookieJar(str(cookie_path))
    try:
        jar.load(ignore_discard=True, ignore_expires=True)
    except (OSError, ValueError) as exc:
        raise base.Blocked(f"could not load local cookie jar: {exc}") from exc
    opener = build_opener(HTTPCookieProcessor(jar))
    history: dict[str, Any] = {}
    replay: dict[str, Any] = {}
    for case_id in base.LIVE_CASE_IDS:
        row = rows[case_id]
        snapshot = base.live_snap(row)
        conversation_id = snapshot.get("conversation_id")
        events_url = str(snapshot.get("events_url") or "")
        saved = saved_history_projection(row)
        if not conversation_id or not events_url:
            history[case_id] = {"http_status": 0, "error": "missing conversation_id/events_url", "saved": projection_summary(saved), "history": None, "equal": projection_equal(saved, None)}
            replay[case_id] = {"http_status": 0, "error": "missing events_url", "cursor": 1, "saved_suffix_event_count": len(saved_event_projection(row, after=1)), "exact_suffix_equal": False}
            continue

        history_item, _, history_payload = http_read_raw(
            opener,
            base_url.rstrip("/") + f"/api/v2/ai/chat/conversations/{conversation_id}/turns",
        )
        matching_turn = next(
            (turn for turn in history_turns(history_payload) if str(turn.get("turn_id") or "") == str(row.get("turn_id") or "")),
            None,
        )
        observed = answer_projection(matching_turn) if matching_turn is not None else None
        equal = projection_equal(saved, observed)
        history[case_id] = {
            **history_item,
            "saved": projection_summary(saved),
            "history": projection_summary(observed),
            "field_equal": equal,
            "history_turn_count": len(history_turns(history_payload)),
            "matching_turn_found": matching_turn is not None,
        }

        saved_suffix = saved_event_projection(row, after=1)
        replay_url = events_url + ("&" if "?" in events_url else "?") + "after=1"
        replay_item, replay_raw, _ = http_read_raw(
            opener,
            base_url.rstrip("/") + replay_url,
            headers={"Accept": "text/event-stream", "Last-Event-ID": "1"},
        )
        replay_events = base.parse_sse(replay_raw.decode("utf-8", errors="replace"))
        replay_suffix = [
            {"sequence": str(event.get("sequence") or ""), "event": event.get("event"), "data": event.get("data")}
            for event in replay_events
        ]
        replay[case_id] = {
            **replay_item,
            "cursor": 1,
            "request_last_event_id": "1",
            "saved_suffix_event_count": len(saved_suffix),
            "replay_suffix_event_count": len(replay_suffix),
            "saved_suffix_sequences": [item["sequence"] for item in saved_suffix],
            "replay_suffix_sequences": [item["sequence"] for item in replay_suffix],
            "saved_suffix_sha256": digest_json(saved_suffix),
            "replay_suffix_sha256": digest_json(replay_suffix),
            "exact_suffix_equal": saved_suffix == replay_suffix,
        }
    return history, replay


def result_from_observed(case: Mapping[str, Any], *, group: str, target: Mapping[str, Any], observed: Mapping[str, Any], status: str, failures: list[str] | None = None, error: str | None = None, elapsed_ms: float = 0.0, evidence_type: str) -> dict[str, Any]:
    return {
        "run_id": FOLLOWUP_RUN_ID,
        "case_id": str(case.get("id")),
        "group": group,
        "clause_ids": list(case.get("clause_ids") or ()),
        "evidence_type": evidence_type,
        "status": status,
        "target": dict(target),
        "observed": dict(observed),
        "failures": list(failures or ()),
        "error": error,
        "elapsed_ms": round(elapsed_ms, 3),
    }


def evidence_type_for(case: Mapping[str, Any], group: str) -> str:
    case_id = str(case.get("id"))
    if case_id == "SEM-019":
        return "code_only"
    if group in {"semantics", "numeric"}:
        return "controlled_experiment"
    if group == "channels":
        return "saved_runtime_artifact"
    return "controlled_experiment"


def run_msn_ssr() -> dict[str, Any]:
    script = ROOT / "scripts" / "audit_output_contract_msn_ssr.ts"
    candidates = [ROOT / "frontend" / "node_modules" / ".bin" / "tsx.cmd", ROOT / "frontend" / "node_modules" / ".bin" / "tsx"]
    executable = next((path for path in candidates if path.is_file()), None)
    if executable is None:
        raise base.Blocked("MSN SSR control unavailable: frontend/node_modules/.bin/tsx is missing")
    try:
        completed = subprocess.run(
            [str(executable), str(script)], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60, check=False,
        )
    except (OSError, subprocess.SubprocessError, TimeoutError) as exc:
        raise base.Blocked(f"MSN SSR control could not run: {exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip().splitlines()
        raise base.Blocked(f"MSN SSR control exited {completed.returncode}: {' '.join(detail[-3:])}")
    try:
        payload = json.loads(completed.stdout.strip())
    except json.JSONDecodeError as exc:
        raise base.Blocked(f"MSN SSR control returned invalid JSON: {exc}") from exc
    if not isinstance(payload, Mapping):
        raise base.Blocked("MSN SSR control returned a non-object payload")
    return dict(payload)


def source_hashes() -> dict[str, str | None]:
    paths = [
        Path(__file__),
        ROOT / "scripts" / "audit_output_contract.py",
        ROOT / "scripts" / "audit_output_contract_frontend.ts",
        ROOT / "scripts" / "audit_output_contract_msn_ssr.ts",
        *FIXTURE_PATHS,
        ROOT / "backend" / "ai_chat" / "application" / "answer_validation.py",
        ROOT / "backend" / "ai_chat" / "application" / "financial_arithmetic.py",
        ROOT / "backend" / "ai_chat" / "application" / "request_normalization.py",
        ROOT / "backend" / "ai_chat" / "application" / "routing.py",
        ROOT / "backend" / "ai_chat" / "application" / "executor.py",
        ROOT / "backend" / "ai_chat" / "application" / "extended_handlers.py",
        ROOT / "frontend" / "src" / "pages" / "company" / "ChatMarkdown.tsx",
        ROOT / "frontend" / "src" / "pages" / "company" / "ChatSources.tsx",
        ROOT / "output" / "general_refinement_20260913" / "traces_guard" / "profile.json",
    ]
    result: dict[str, str | None] = {}
    for path in paths:
        result[relative(path)] = base.sha256_file(path) if path.is_file() else None
    return result


def followup_summary(results: list[dict[str, Any]], profile: Mapping[str, Any], *, history: Mapping[str, Any], replay: Mapping[str, Any], msn_ssr: Mapping[str, Any] | None, output_dir: Path, command: list[str]) -> dict[str, Any]:
    all_counts = Counter(str(item.get("status")) for item in results)
    by_evidence: dict[str, Counter[str]] = {}
    for item in results:
        by_evidence.setdefault(str(item.get("evidence_type") or "unspecified"), Counter())[str(item.get("status"))] += 1
    experimental = Counter()
    code_only = Counter()
    for item in results:
        target_counter = code_only if item.get("evidence_type") == "code_only" else experimental
        target_counter[str(item.get("status"))] += 1
    return {
        "schema": "answer-contract-audit-followup/v1",
        "generated_at": utc_now(),
        "run_id": FOLLOWUP_RUN_ID,
        "command": command,
        "total_checks": len(results),
        "status_counts": dict(all_counts),
        "experimental_and_runtime_status_counts": dict(experimental),
        "code_only_status_counts": dict(code_only),
        "status_counts_by_evidence_type": {key: dict(value) for key, value in by_evidence.items()},
        "failed_case_ids": [item["case_id"] for item in results if item.get("status") == "fail"],
        "blocked_case_ids": [item["case_id"] for item in results if item.get("status") == "blocked"],
        "code_only_case_ids": [item["case_id"] for item in results if item.get("evidence_type") == "code_only"],
        "history_cases": len(history),
        "history_all_fields_equal": all(item.get("field_equal", {}).get("all", False) for item in history.values()) if history else False,
        "replay_cases": len(replay),
        "replay_all_exact_suffix_equal": all(item.get("exact_suffix_equal", False) for item in replay.values()) if replay else False,
        "msn_ssr_status_counts": (msn_ssr or {}).get("status_counts", {}),
        "financial_truth": "not_graded",
        "profile_checked_count": profile.get("checked_count", 0),
        "profile_mismatch_count": len(profile.get("mismatches", {})),
        "output_dir": relative(output_dir),
        "limitations": [
            "SEM-019 is code-only evidence and is excluded from experimental/runtime status counts; it is not a live behavior claim.",
            "History and replay use GET only with the pre-existing local cookie jar. No cookie contents are written to artifacts.",
            "The MSN SSR controls render saved Q001 quote claims and do not grade independent financial truth.",
            "CHAN-013 cancellation and a full post-presenter invariant remain blocked unless a separately authorized pending-turn/presenter artifact exists.",
            "The answers.md header date is a report label; per-turn known_as_of remains null and no effective cutoff is inferred.",
        ],
    }


def markdown_report(results: list[dict[str, Any]], summary: Mapping[str, Any], profile: Mapping[str, Any], history: Mapping[str, Any], replay: Mapping[str, Any]) -> str:
    lines = [
        "# Answer output contract follow-up",
        "",
        f"Run `{summary.get('run_id')}` generated `{summary.get('generated_at')}`.",
        "",
        "This follow-up reuses the original controlled fixtures, reads six saved turns, performs GET-only history/replay reads, and renders the two saved MSN Q001 quote claims through the existing React component. It makes no model calls and does not edit runtime, frontend, database, or schema code.",
        "",
        f"Checks: **{summary.get('total_checks')}**; all statuses `{json.dumps(summary.get('status_counts'), ensure_ascii=False, sort_keys=True)}`; experimental/runtime `{json.dumps(summary.get('experimental_and_runtime_status_counts'), ensure_ascii=False, sort_keys=True)}`; code-only `{json.dumps(summary.get('code_only_status_counts'), ensure_ascii=False, sort_keys=True)}`.",
        f"Exact history projection equality: **{summary.get('history_all_fields_equal')}** across {summary.get('history_cases')} cases. Exact replay suffix equality after cursor 1: **{summary.get('replay_all_exact_suffix_equal')}** across {summary.get('replay_cases')} cases.",
        f"Runtime profile: {profile.get('checked_count', 0)} loaded modules resolved and checked; {len(profile.get('mismatches', {}))} disk/process mismatches; {len(profile.get('unresolved_modules', []))} unresolved.",
        "",
        "| Case | Evidence type | Clauses | Status | Failure/evidence note |",
        "|---|---|---|---|---|",
    ]
    for item in results:
        note = "; ".join(str(value) for value in item.get("failures") or ()) or "target satisfied"
        if item.get("case_id") == "SEM-016":
            note = "controlled predicate target gap; predicate metadata is not consumed (not a saved-source relation inversion)"
        lines.append(f"| `{item.get('case_id')}` | `{item.get('evidence_type')}` | {', '.join(item.get('clause_ids') or ())} | **{item.get('status')}** | {note} |")
    lines.extend([
        "",
        "## Exact live comparisons",
        "",
        "The history artifact compares saved snapshot text, state, evidence-ID list, and claims list by field equality and records only hashes/counts. The replay artifact compares the complete parsed SSE event list after cursor 1, including sequence, event, and data, by canonical-list equality and hash.",
        "",
        "| Case | History fields | Replay suffix |",
        "|---|---|---|",
    ])
    for case_id in base.LIVE_CASE_IDS:
        h = history.get(case_id, {})
        r = replay.get(case_id, {})
        lines.append(f"| `{case_id}` | `{h.get('field_equal', {}).get('all', False)}` | `{r.get('exact_suffix_equal', False)}` ({r.get('saved_suffix_event_count', 0)} saved / {r.get('replay_suffix_event_count', 0)} replay) |")
    lines.extend([
        "",
        "## Limitations",
        "",
        "- `SEM-019` is reported as `code_only`; its failure is separated from runtime/experimental failures.",
        "- `SEM-016` injects a synthetic `HAS_SHAREHOLDER` predicate against an `associates` obligation. The observed acceptance demonstrates that this predicate is not consumed by the validator; it does not establish an inverted relation in the saved MSN source.",
        "- Cancellation and a complete presenter/post-presenter invariant are blocked because this audit did not create a pending turn or a replacement presenter artifact.",
        "- Saved live numeric values and receipts remain ungraded for independent financial truth except for the parent-reviewed SSI Q006 artifact.",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output" / "answer_contract_audit_20260913" / "followup_final")
    parser.add_argument("--live-dir", type=Path, default=ROOT / "output" / "answer_contract_audit_20260913" / "live")
    parser.add_argument("--base-url", default="http://127.0.0.1:8008")
    parser.add_argument("--fetch-history", action="store_true", help="GET history and replay with the pre-existing local cookie jar")
    parser.add_argument("--allow-failures", action="store_true")
    args = parser.parse_args()
    args.output_dir = args.output_dir.resolve()
    args.live_dir = args.live_dir.resolve()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, *sys.argv]

    rows = base.load_live_rows(args.live_dir)
    if set(rows) != set(base.LIVE_CASE_IDS):
        missing = sorted(set(base.LIVE_CASE_IDS) - set(rows))
        raise SystemExit(f"live artifacts missing required cases: {', '.join(missing)}")
    trace_copies = base.copy_live_traces(args.output_dir, rows)
    base.write_json(args.output_dir / "live_trace_manifest.json", trace_copies)
    profile = base.reconcile_profile(args.output_dir)
    base.write_json(args.output_dir / "runtime_profile_reconciled.json", profile)
    base.write_json(args.output_dir / "live_context_observation.json", base.observe_live_cutoff(args.live_dir, rows))

    history: dict[str, Any] = {}
    replay: dict[str, Any] = {}
    fetch_error: str | None = None
    if args.fetch_history:
        try:
            history, replay = read_followup_http(args.live_dir, rows, args.base_url)
        except base.Blocked as exc:
            fetch_error = str(exc)
    base.write_json(args.output_dir / "history_comparison.json", {"schema": "answer-contract-history-comparison/v1", "generated_at": utc_now(), "cases": history, "error": fetch_error})
    base.write_json(args.output_dir / "replay_comparison.json", {"schema": "answer-contract-replay-comparison/v1", "generated_at": utc_now(), "cursor": 1, "cases": replay, "error": fetch_error})

    http_reads = {
        "history": {case_id: {key: value for key, value in item.items() if key in {"http_status", "elapsed_ms", "body_sha256", "body_bytes"}} for case_id, item in history.items()},
        "replay": {case_id: {key: value for key, value in item.items() if key in {"http_status", "elapsed_ms", "body_sha256", "body_bytes"}} for case_id, item in replay.items()},
    }
    context = {"rows": rows, "trace_copies": trace_copies, "profile": profile, "http_reads": http_reads}
    fixtures = [(path, base.load_fixture(path)) for path in FIXTURE_PATHS]
    results: list[dict[str, Any]] = []
    for path, fixture in fixtures:
        group = str(fixture.get("fixture_set") or path.stem)
        for case in fixture.get("cases", ()):
            item = base.audit_case(case, group=group, live_dir=args.live_dir, live_context=context)
            item["run_id"] = FOLLOWUP_RUN_ID
            item["evidence_type"] = evidence_type_for(case, group)
            results.append(item)
            if str(case.get("id")) == "SEM-016":
                item["assessment"] = "target_gap_predicate_not_consumed"
                item["limitation"] = "Synthetic HAS_SHAREHOLDER predicate is unsupported by the current validator; this is not evidence of an inverted relation in saved MSN source."
            if str(case.get("id")) == "SEM-019":
                item["assessment"] = "code_only_static_guard"
                item["limitation"] = "Static source evidence is separated from runtime/experimental result counts."
            if str(case.get("id")) == "CHAN-008":
                started = time.monotonic()
                observed = {
                    "observed": all(item.get("http_status") == 200 for item in history.values()) if history else False,
                    "history_all_fields_equal": all(item.get("field_equal", {}).get("all", False) for item in history.values()) if history else False,
                    "per_case": {case_id: {"http_status": item.get("http_status"), "field_equal": item.get("field_equal", {}), "matching_turn_found": item.get("matching_turn_found", False)} for case_id, item in history.items()},
                }
                target = {"history_all_fields_equal": True}
                passed, failures = base.evaluate_target(observed, target)
                status = "pass" if passed else ("blocked" if not history else "fail")
                if not history:
                    failures = [fetch_error or "history GET not performed; rerun with --fetch-history"]
                results[-1] = result_from_observed(case, group=group, target=target, observed=observed, status=status, failures=failures, error=failures[0] if status == "blocked" else None, elapsed_ms=(time.monotonic() - started) * 1000, evidence_type="saved_runtime_artifact")
            elif str(case.get("id")) == "CHAN-009":
                started = time.monotonic()
                observed = {
                    "observed": all(item.get("http_status") == 200 for item in replay.values()) if replay else False,
                    "replay_all_exact_suffix_equal": all(item.get("exact_suffix_equal", False) for item in replay.values()) if replay else False,
                    "per_case": {case_id: {"http_status": item.get("http_status"), "exact_suffix_equal": item.get("exact_suffix_equal", False), "saved_suffix_event_count": item.get("saved_suffix_event_count", 0), "replay_suffix_event_count": item.get("replay_suffix_event_count", 0)} for case_id, item in replay.items()},
                }
                target = {"replay_all_exact_suffix_equal": True}
                passed, failures = base.evaluate_target(observed, target)
                status = "pass" if passed else ("blocked" if not replay else "fail")
                if not replay:
                    failures = [fetch_error or "replay GET not performed; rerun with --fetch-history"]
                results[-1] = result_from_observed(case, group=group, target=target, observed=observed, status=status, failures=failures, error=failures[0] if status == "blocked" else None, elapsed_ms=(time.monotonic() - started) * 1000, evidence_type="saved_runtime_artifact")
    try:
        msn_ssr = run_msn_ssr()
    except base.Blocked as exc:
        msn_ssr = {"schema": "answer-contract-msn-ssr-controls/v1", "status_counts": {}, "error": str(exc), "controls": []}
    base.write_json(args.output_dir / "msn_ssr_controls.json", msn_ssr)
    for control in msn_ssr.get("controls", ()):
        results.append({
            "run_id": FOLLOWUP_RUN_ID,
            "case_id": str(control.get("id")),
            "group": "frontend_ssr",
            "clause_ids": list(control.get("clause_ids") or ()),
            "evidence_type": "frontend_ssr_saved_artifact",
            "status": str(control.get("status") or "fail"),
            "target": control.get("target") or {},
            "observed": control.get("observed") or {},
            "failures": [] if control.get("status") == "pass" else ["MSN SSR control target mismatch"],
            "error": None,
            "elapsed_ms": 0.0,
        })
    if not msn_ssr.get("controls"):
        for control_id in ("MSN-SSR-001", "MSN-SSR-002"):
            results.append({
                "run_id": FOLLOWUP_RUN_ID,
                "case_id": control_id,
                "group": "frontend_ssr",
                "clause_ids": ["OC06", "OC07", "OC08"],
                "evidence_type": "frontend_ssr_saved_artifact",
                "status": "blocked",
                "target": {},
                "observed": {},
                "failures": [str(msn_ssr.get("error") or "MSN SSR control unavailable")],
                "error": str(msn_ssr.get("error") or "MSN SSR control unavailable"),
                "elapsed_ms": 0.0,
            })

    summary = followup_summary(results, profile, history=history, replay=replay, msn_ssr=msn_ssr, output_dir=args.output_dir, command=command)
    manifest = {
        "schema": "answer-contract-followup-manifest/v1",
        "run_id": FOLLOWUP_RUN_ID,
        "generated_at": utc_now(),
        "exact_argv": command,
        "base_url": args.base_url if args.fetch_history else None,
        "fetch_history_requested": bool(args.fetch_history),
        "no_model_calls": True,
        "no_runtime_edits": True,
        "source_hashes_sha256": source_hashes(),
        "saved_live_case_ids": list(base.LIVE_CASE_IDS),
        "saved_live_turn_ids": {case_id: rows[case_id].get("turn_id") for case_id in base.LIVE_CASE_IDS},
        "output_files": [
            "followup_checks.json", "followup_summary.json", "followup_report.md", "history_comparison.json", "replay_comparison.json", "msn_ssr_controls.json", "live_trace_manifest.json", "runtime_profile_reconciled.json", "live_context_observation.json",
        ],
    }
    base.write_json(args.output_dir / "followup_checks.json", results)
    base.write_json(args.output_dir / "followup_summary.json", summary)
    base.write_json(args.output_dir / "followup_manifest.json", manifest)
    (args.output_dir / "followup_report.md").write_text(markdown_report(results, summary, profile, history, replay), encoding="utf-8")
    print(json.dumps({"summary": summary, "output_dir": str(args.output_dir), "manifest": relative(args.output_dir / "followup_manifest.json")}, ensure_ascii=False, indent=2))
    return 0 if args.allow_failures or not summary["status_counts"].get("fail") else 1


if __name__ == "__main__":
    raise SystemExit(main())
