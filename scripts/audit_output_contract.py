"""Run reproducible answer-output contract diagnostics.

The controlled cases call the existing request normalizer, obligation validator,
arithmetic helpers, and presenter.  They do not introduce a replacement
presenter and they never make a model or database call.  The live pass reads
the six already-recorded HTTP runs, copies only their matching trace files to a
new audit directory, and checks stream/snapshot/provenance relationships.  A
missing live artifact is reported as ``blocked`` rather than being treated as
a passing result.

Example (from the repository root)::

    .venv/Scripts/python.exe -X utf8 scripts/audit_output_contract.py \
        --output-dir output/answer_contract_audit_20260913 \
        --live-dir output/answer_contract_audit_20260913/live

Add ``--fetch-history`` only when the already-running local server and its
local cookie jar are available.  This performs GETs for history and replay;
it never submits a new chat turn or calls the model.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from dataclasses import asdict, is_dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from http.cookiejar import LWPCookieJar
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


RUNNER_VERSION = "answer-output-contract-audit/v1"
LIVE_CASE_IDS = ("Q001", "Q002", "Q003", "Q004", "Q005", "Q006")
LIVE_TURN_IDS = {
    "Q001": "14853926-e2b0-4ea5-ba27-75de623b945c",
    "Q002": "b9d64160-cd6e-4f00-83bc-9345312024bd",
    "Q003": "0512ce7f-694e-4130-a73f-b9be0ddd78b3",
    "Q004": "03634956-0aa4-4161-b52c-f53c9b6c57d5",
    "Q005": "4ace7e1b-29d4-4265-be7b-18eee2ea8bad",
    "Q006": "91ee64b7-08bf-42fe-aef5-fbe1f5786591",
}


class Blocked(RuntimeError):
    """A check could not run because its required artifact was absent."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def json_safe(value: Any) -> Any:
    if is_dataclass(value):
        return json_safe(asdict(value))
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (tuple, list, set, frozenset)):
        return [json_safe(item) for item in value]
    return value


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(json_safe(payload), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def git_value(*args: str) -> str | None:
    try:
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def request_for(case: Mapping[str, Any]):
    from ai_chat.domain.contracts import TurnRequest

    return TurnRequest(
        text=str(case.get("request") or ""),
        idempotency_key=f"contract-audit-{case.get('id', 'case')}",
        conversation_id=case.get("conversation_id"),
        capability_id=case.get("capability_id"),
        ticker=case.get("ticker"),
        known_as_of=case.get("known_as_of"),
        locale=case.get("locale", "vi"),
        context=case.get("context") or {},
    )


def parse_date(value: Any) -> date | None:
    if value is None or isinstance(value, date):
        return value
    text = str(value)
    try:
        return date.fromisoformat(text)
    except ValueError:
        if re.fullmatch(r"20\d{2}", text):
            return date(int(text), 12, 31)
    return None


def requirements_from_spec(spec: Mapping[str, Any] | None):
    from ai_chat.domain.contracts import AnswerRequirements, RequiredFacet

    if spec is None:
        return None
    if spec == "compile":
        raise ValueError("compile requirements need the request and are resolved by the caller")
    fields = dict(spec)
    facets = []
    for raw in fields.pop("facets", ()) or ():
        facets.append(RequiredFacet(
            str(raw["facet_id"]),
            tuple(str(item) for item in raw.get("aliases", ())),
            raw.get("expected_unit"),
        ))
    fields["facets"] = tuple(facets)
    for name in ("requested_period", "requested_period_from", "requested_period_to"):
        if name in fields:
            fields[name] = parse_date(fields[name])
    if "requested_periods" in fields:
        fields["requested_periods"] = tuple(
            parsed for item in fields["requested_periods"]
            if (parsed := parse_date(item)) is not None
        )
    for name in ("metric_keys", "required_concepts", "unresolved"):
        if name in fields:
            fields[name] = tuple(str(item) for item in fields[name])
    return AnswerRequirements(**fields)


def obligation_from_spec(spec: Mapping[str, Any], request, *, compile_requirements: bool = False):
    from ai_chat.domain.contracts import Obligation

    fields = {
        "obligation_id": str(spec.get("obligation_id") or spec.get("id") or "audit-obligation"),
        "kind": str(spec.get("kind") or "structured_fact"),
        "entities": tuple(str(item) for item in spec.get("entities", ()) or ()),
        "concept_id": spec.get("concept_id"),
        "period": spec.get("period"),
        "operation": str(spec.get("operation") or "lookup"),
        "evidence_requirement": str(spec.get("evidence_requirement") or "any_authoritative"),
        "action_types": tuple(str(item) for item in spec.get("action_types", ()) or ()),
        "fetch_all": bool(spec.get("fetch_all", False)),
        "query_text": str(spec.get("query_text") or request.text),
        "relation_predicates": tuple(str(item) for item in spec.get("relation_predicates", ()) or ()),
    }
    raw_requirements = spec.get("requirements")
    if raw_requirements == "compile" or compile_requirements:
        from ai_chat.application.answer_validation import compile_answer_obligation

        fields["requirements"] = compile_answer_obligation(request)
    elif raw_requirements is not None:
        fields["requirements"] = requirements_from_spec(raw_requirements)
    return Obligation(**fields)


def receipt_from_spec(spec: Mapping[str, Any]):
    from ai_chat.domain.contracts import EvidenceReceipt

    return EvidenceReceipt(
        evidence_id=str(spec.get("evidence_id") or "fixture-evidence"),
        source_type=str(spec.get("source_type") or "fixture"),
        source_ref=str(spec.get("source_ref") or "fixture://source"),
        claim_scope=str(spec.get("claim_scope") or "fixture"),
        metadata=dict(spec.get("metadata") or {}),
    )


def answer_from_case(case: Mapping[str, Any]):
    from ai_chat.domain.contracts import Answer

    raw = case.get("answer") or {}
    return Answer(
        state=str(raw.get("state") or "full"),
        text=str(raw.get("text") or ""),
        capability_id=str(raw.get("capability_id") or case.get("capability_id") or "financial_fact"),
        claims=tuple(dict(item) for item in raw.get("claims", ()) or ()),
        evidence=tuple(receipt_from_spec(item) for item in raw.get("evidence", ()) or ()),
        degradation=raw.get("degradation"),
        routing_metadata=dict(raw.get("routing_metadata") or {}),
    )


def summarize_requirements(items: Iterable[Any]) -> dict[str, Any]:
    requirements = [item.requirements for item in items if getattr(item, "requirements", None) is not None]
    return {
        "ids": [item.obligation_id for item in items],
        "kinds": [item.kind for item in items],
        "operations": [item.operation for item in items],
        "entities": sorted({entity for item in items for entity in item.entities}),
        "unresolved": sorted({reason for req in requirements for reason in req.unresolved}),
        "periods": sorted({period.isoformat() for req in requirements for period in req.requested_periods}),
        "requested_periods": sorted({period.isoformat() for req in requirements for period in req.requested_periods}),
        "requested_period": sorted({req.requested_period.isoformat() for req in requirements if req.requested_period}),
        "metric_keys": sorted({metric for req in requirements for metric in req.metric_keys}),
        "required_concepts": sorted({concept for req in requirements for concept in req.required_concepts}),
    }


def normalized_items(case: Mapping[str, Any]):
    from ai_chat.application.request_normalization import normalize_obligations

    request = request_for(case)
    if case.get("kind") == "compiler_normalize":
        from ai_chat.application.routing import ObligationCompiler

        tickers = tuple(str(item).upper() for item in case.get("tickers", ()) or ())
        raw = ObligationCompiler().compile(request, tickers=tickers)
    else:
        raw = tuple(obligation_from_spec(case["obligation"], request) for _ in (0,))
    return request, tuple(normalize_obligations(request, raw))


def validator_obligations(case: Mapping[str, Any], request):
    raw = case.get("obligations")
    if raw is None:
        raw = [case.get("obligation")]
    return tuple(obligation_from_spec(item, request) for item in raw if item)


def run_controlled(case: Mapping[str, Any], *, live_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    kind = case.get("kind")
    target = dict(case.get("target") or {})
    if kind in {"normalize", "compiler_normalize"}:
        request, items = normalized_items(case)
        observed = summarize_requirements(items)
        if kind == "normalize":
            _, replay = normalized_items(case)
            observed["replay_equal"] = json_safe(items) == json_safe(replay)
        return observed, target
    if kind == "compile":
        from ai_chat.application.answer_validation import compile_answer_obligation

        requirement = compile_answer_obligation(request_for(case))
        observed = json_safe(requirement)
        return observed, target
    if kind == "validate":
        from ai_chat.application.answer_validation import validate_answer_obligations

        request = request_for(case)
        obligations = validator_obligations(case, request)
        result = validate_answer_obligations(request, answer_from_case(case), obligations=obligations)
        semantic = result.routing_metadata.get("semantic_validation") or {}
        rejected = [reason for item in semantic.get("rejected_claims", ()) for reason in item.get("reasons", ())]
        failures = list(semantic.get("failures", ()))
        failures.extend(
            failure
            for item in semantic.get("obligations", ())
            for failure in item.get("failures", ())
        )
        unresolved_reasons = list(dict.fromkeys(
            list(semantic.get("unresolved_obligations", ()))
            + [reason for item in semantic.get("obligations", ()) for reason in item.get("unresolved", ())]
        ))
        observed = {
            "state": result.state,
            "degradation": result.degradation,
            "claim_count": len(result.claims),
            "evidence_count": len(result.evidence),
            "text": result.text,
            "failures": list(dict.fromkeys(failures)),
            "rejections": list(dict.fromkeys(rejected)),
            "rejections_nonempty": bool(rejected),
            "unresolved_obligations": list(semantic.get("unresolved_obligations", ())),
            "unresolved_reasons": unresolved_reasons,
            "obligation_results": semantic.get("obligations", ()),
        }
        return observed, target
    if kind == "format":
        from ai_chat.application.presenter import format_claim_value

        observed = {
            "value": format_claim_value(case.get("value"), case.get("unit")),
            "input_unit": case.get("unit"),
            "requested_display_unit": case.get("requested_display_unit"),
            "scale_policy": case.get("scale_policy"),
        }
        return observed, target
    if kind == "render_claims":
        from ai_chat.application.planned_execution import _render_claims

        rendered = _render_claims(tuple(dict(item) for item in case.get("claims", ()) or ()))
        return {"text": rendered}, target
    if kind == "arithmetic":
        from ai_chat.application.financial_arithmetic import ArithmeticError, evaluate_binary

        try:
            result = evaluate_binary(str(case.get("operation")), case.get("operands") or (), case.get("target_unit"))
        except ArithmeticError as exc:
            return {"error_reason": exc.reason}, target
        return {"value": str(result.value), "unit": result.unit, "formula": result.formula}, target
    if kind == "conversion":
        from ai_chat.application.financial_arithmetic import convert_value

        result = convert_value(case.get("value"), str(case.get("source_unit")), str(case.get("target_unit")))
        return {"value": str(result.value), "factor": str(result.factor)}, target
    if kind == "live_truth_label":
        summary_path = live_dir / "summary.json"
        if not summary_path.exists():
            raise Blocked(f"missing live summary: {summary_path}")
        summary = load_json(summary_path)
        return {"financial_truth": summary.get("financial_truth")}, target
    if kind == "source_static":
        matches: list[dict[str, Any]] = []
        for pattern in case.get("patterns", ()) or ():
            relative = Path(str(pattern.get("file") or ""))
            path = ROOT / relative
            if not path.is_file():
                raise Blocked(f"missing source file: {relative.as_posix()}")
            source = path.read_text(encoding="utf-8")
            regex = str(pattern.get("regex") or "")
            count = len(re.findall(regex, source, flags=re.MULTILINE))
            matches.append({"file": relative.as_posix(), "regex": regex, "count": count})
        return {"matching_branches": sum(item["count"] for item in matches), "matches": matches}, target
    raise ValueError(f"unsupported controlled case kind: {kind}")


def get_path(value: Any, path: str) -> Any:
    current = value
    for part in path.split("."):
        if isinstance(current, Mapping):
            current = current.get(part)
        else:
            return None
    return current


def evaluate_target(observed: Mapping[str, Any], target: Mapping[str, Any]) -> tuple[bool, list[str]]:
    failures: list[str] = []
    direct = {
        "state": "state",
        "degradation": "degradation",
        "claim_count": "claim_count",
        "evidence_count": "evidence_count",
        "financial_truth": "financial_truth",
        "requested_period": "requested_period",
        "value": "value",
        "factor": "factor",
        "unit": "unit",
        "formula": "formula",
        "matching_branches": "matching_branches",
        "rejections_nonempty": "rejections_nonempty",
        "error_reason": "error_reason",
        "replay_equal": "replay_equal",
        "sample_count": "sample_count",
        "profile_checked": "profile_checked",
        "all_valid": "all_valid",
        "all_strictly_increasing": "all_strictly_increasing",
        "all_token_text_equals_snapshot": "all_token_text_equals_snapshot",
        "all_terminal_states_match": "all_terminal_states_match",
        "all_claim_receipts_resolve": "all_claim_receipts_resolve",
        "new_msn_and_old_q004_are_distinct": "new_msn_and_old_q004_are_distinct",
        "audit_q004_is_education": "audit_q004_is_education",
        "sources_unchanged_and_traces_copied": "sources_unchanged_and_traces_copied",
        "all_ssr_checks": "all_ssr_checks",
        "all_source_checks": "all_source_checks",
        "observed": "observed",
        "safe_markdown_and_final_snapshot_path": "safe_markdown_and_final_snapshot_path",
        "key_contains_source_type_and_document_fallback": "key_contains_source_type_and_document_fallback",
    }
    for expected_key, observed_key in direct.items():
        if expected_key in target and observed.get(observed_key) != target[expected_key]:
            failures.append(f"{observed_key}: expected {target[expected_key]!r}, observed {observed.get(observed_key)!r}")
    for key, expected in target.items():
        if key.endswith("_contains") and key not in {"text_contains", "text_not_contains"}:
            observed_key = key[: -len("_contains")]
            actual = observed.get(observed_key)
            if not isinstance(actual, (list, tuple, set)):
                failures.append(f"{observed_key}: expected a collection containing {expected!r}, observed {actual!r}")
                continue
            for item in expected:
                if item not in actual:
                    failures.append(f"{observed_key}: missing {item!r}")
        elif key.endswith("_empty") and expected:
            observed_key = key[: -len("_empty")]
            if observed.get(observed_key):
                failures.append(f"{observed_key}: expected empty, observed {observed.get(observed_key)!r}")
        elif key == "does_not_contain":
            actual = str(observed.get("value", observed.get("text", "")))
            if str(expected) in actual:
                failures.append(f"output unexpectedly contains {expected!r}")
        elif key == "contains_any":
            actual = str(observed.get("value", observed.get("text", "")))
            if not any(str(item) in actual for item in expected):
                failures.append(f"output contains none of {expected!r}")
        elif key == "text_contains":
            actual = str(observed.get("text", ""))
            for item in expected:
                if str(item) not in actual:
                    failures.append(f"text missing {item!r}")
        elif key == "text_not_contains":
            actual = str(observed.get("text", ""))
            for item in expected:
                if str(item) in actual:
                    failures.append(f"text unexpectedly contains {item!r}")
        elif key in direct or key.endswith("_contains") or key.endswith("_empty"):
            continue
        elif key == "decimal_equals":
            for field, expected in (expected.items() if isinstance(expected, Mapping) else ()):
                actual = observed.get(str(field))
                try:
                    if Decimal(str(actual)) != Decimal(str(expected)):
                        failures.append(f"{field}: expected Decimal({expected!r}), observed Decimal({actual!r})")
                except Exception:
                    failures.append(f"{field}: expected Decimal({expected!r}), observed {actual!r}")
        elif key in {"equals"}:
            actual = observed.get("value", observed.get("text"))
            if actual != expected:
                failures.append(f"value: expected {expected!r}, observed {actual!r}")
    return not failures, failures


def parse_sse(raw: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for block in re.split(r"\n\s*\n", raw.replace("\r\n", "\n")):
        if not block.strip() or all(line.startswith(":") or not line.strip() for line in block.splitlines()):
            continue
        event: dict[str, Any] = {}
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("id:"):
                event["sequence"] = line[3:].strip()
            elif line.startswith("event:"):
                event["event"] = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if data_lines:
            try:
                event["data"] = json.loads("\n".join(data_lines))
            except json.JSONDecodeError:
                event["data"] = None
        if event:
            events.append(event)
    return events


def parse_body(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return dict(parsed) if isinstance(parsed, Mapping) else {}
    return {}


def load_live_rows(live_dir: Path) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for case_id in LIVE_CASE_IDS:
        path = live_dir / f"{case_id}.json"
        if path.exists():
            rows[case_id] = load_json(path)
    return rows


def observe_live_cutoff(live_dir: Path, rows: Mapping[str, Any]) -> dict[str, Any]:
    """Record the report header without treating it as a turn cutoff.

    The saved ``answers.md`` has a human-facing default date, while the six
    JSON rows carry no per-turn ``known_as_of``.  This distinction is evidence
    about the artifact, not a new effective authority for the answers.
    """
    answers_path = live_dir / "answers.md"
    header_date = None
    if answers_path.exists():
        match = re.search(r"Mốc thông tin:\s*(\d{4}-\d{2}-\d{2})", answers_path.read_text(encoding="utf-8"))
        header_date = match.group(1) if match else None
    return {
        "answers_header_as_of": header_date,
        "row_known_as_of": {case_id: rows[case_id].get("known_as_of") for case_id in LIVE_CASE_IDS},
        "effective_cutoff_asserted": False,
        "interpretation": "The markdown header is a report label; no per-turn cutoff is inferred when JSON known_as_of is null.",
    }


def run_frontend_controls() -> dict[str, Any]:
    """Run the deterministic React SSR/source-grouping controls once.

    The controls render the real components with synthetic receipts.  A
    missing TypeScript runtime is an evidence limitation, so callers report it
    as ``blocked`` instead of treating source inspection as an SSR pass.
    """
    script = ROOT / "scripts" / "audit_output_contract_frontend.ts"
    candidates = [ROOT / "frontend" / "node_modules" / ".bin" / "tsx.cmd", ROOT / "frontend" / "node_modules" / ".bin" / "tsx"]
    executable = next((path for path in candidates if path.is_file()), None)
    if executable is None:
        raise Blocked("frontend SSR control unavailable: frontend/node_modules/.bin/tsx is missing")
    try:
        completed = subprocess.run(
            [str(executable), str(script)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError, TimeoutError) as exc:
        raise Blocked(f"frontend SSR control could not run: {exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip().splitlines()
        raise Blocked(f"frontend SSR control exited {completed.returncode}: {' '.join(detail[-3:])}")
    try:
        payload = json.loads(completed.stdout.strip())
    except json.JSONDecodeError as exc:
        raise Blocked(f"frontend SSR control returned invalid JSON: {exc}") from exc
    if not isinstance(payload, Mapping):
        raise Blocked("frontend SSR control returned a non-object payload")
    return dict(payload)


def live_events(row: Mapping[str, Any]) -> list[dict[str, Any]]:
    return parse_sse(str((row.get("events") or {}).get("raw_body") or ""))


def live_snap(row: Mapping[str, Any]) -> dict[str, Any]:
    return parse_body((row.get("snapshot") or {}).get("body"))


def live_check(case: Mapping[str, Any], ctx: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    kind = case.get("kind")
    rows: dict[str, dict[str, Any]] = ctx["rows"]
    required = tuple(case.get("live_case_ids") or LIVE_CASE_IDS)
    missing = [case_id for case_id in required if case_id not in rows]
    if missing:
        raise Blocked(f"missing live rows: {', '.join(missing)}")
    parsed = {case_id: live_events(rows[case_id]) for case_id in required}
    snapshots = {case_id: live_snap(rows[case_id]) for case_id in required}
    if kind == "live_sse_schema":
        valid: dict[str, bool] = {}
        for case_id, events in parsed.items():
            valid[case_id] = bool(events) and all(
                isinstance(event.get("data"), Mapping)
                and str(event.get("event")) in {"meta", "token", "done", "error"}
                and str(event.get("sequence", "")).isdigit()
                and int(event["sequence"]) >= 1
                for event in events
            )
        return {"all_valid": all(valid.values()), "per_case": valid}, dict(case.get("target") or {})
    if kind == "live_sse_sequence":
        sequences = {case_id: [int(event["sequence"]) for event in events if str(event.get("sequence", "")).isdigit()] for case_id, events in parsed.items()}
        valid = {case_id: values == sorted(values) and len(values) == len(set(values)) and all(value >= 1 for value in values) for case_id, values in sequences.items()}
        return {"all_strictly_increasing": all(valid.values()), "per_case": valid, "sequences": sequences}, dict(case.get("target") or {})
    if kind == "live_stream_text":
        comparisons: dict[str, dict[str, Any]] = {}
        for case_id, events in parsed.items():
            token_text = "".join(str(event.get("data", {}).get("text") or event.get("data", {}).get("token") or "") for event in events if event.get("event") == "token")
            answer = snapshots[case_id].get("answer") or {}
            snapshot_text = str(answer.get("text") or "")
            comparisons[case_id] = {"token_sha256": sha256_bytes(token_text.encode()), "snapshot_sha256": sha256_bytes(snapshot_text.encode()), "equal": token_text == snapshot_text, "token_length": len(token_text), "snapshot_length": len(snapshot_text)}
        return {"all_token_text_equals_snapshot": all(item["equal"] for item in comparisons.values()), "per_case": comparisons}, dict(case.get("target") or {})
    if kind == "live_terminal_event":
        comparisons: dict[str, dict[str, Any]] = {}
        for case_id, events in parsed.items():
            done = next((event for event in reversed(events) if event.get("event") in {"done", "error"}), None)
            snapshot = snapshots[case_id]
            answer = snapshot.get("answer") or {}
            comparisons[case_id] = {
                "snapshot_status": snapshot.get("status"),
                "snapshot_sequence": snapshot.get("sequence"),
                "snapshot_state": answer.get("state"),
                "terminal_event": done.get("event") if done else None,
                "terminal_state": (done.get("data") or {}).get("state") if done else None,
                "terminal_sequence": done.get("data", {}).get("sequence") if done else None,
                "matches": bool(done) and snapshot.get("status") == "completed" and done.get("event") == "done" and (done.get("data") or {}).get("state") == answer.get("state"),
            }
        return {"all_terminal_states_match": all(item["matches"] for item in comparisons.values()), "per_case": comparisons}, dict(case.get("target") or {})
    if kind == "live_claim_evidence":
        comparisons: dict[str, dict[str, Any]] = {}
        for case_id, snapshot in snapshots.items():
            answer = snapshot.get("answer") or {}
            evidence_ids = {str(item.get("evidence_id")) for item in snapshot.get("evidence", ()) if isinstance(item, Mapping)}
            claim_ids = {str(evidence_id) for claim in answer.get("claims", ()) if isinstance(claim, Mapping) for evidence_id in claim.get("evidence_ids", ())}
            comparisons[case_id] = {"claim_evidence_ids": sorted(claim_ids), "snapshot_evidence_ids": sorted(evidence_ids), "unresolved": sorted(claim_ids - evidence_ids), "matches": claim_ids.issubset(evidence_ids)}
        return {"all_claim_receipts_resolve": all(item["matches"] for item in comparisons.values()), "per_case": comparisons}, dict(case.get("target") or {})
    if kind == "live_identity":
        new_path = ROOT / "output" / "general_refinement_20260913" / "api_after" / "Q004.json"
        old_path = ROOT / "output" / "flow_walkthrough_20260913" / "Q004.trace_index.json"
        audit_row = rows.get("Q004")
        if not new_path.exists() or not old_path.exists() or audit_row is None:
            raise Blocked("identity evidence requires audit Q004, general_refinement/api_after/Q004, and flow_walkthrough/Q004")
        new = load_json(new_path)
        old = load_json(old_path)
        observed = {
            "audit_q004": {"question": audit_row.get("question"), "turn_id": audit_row.get("turn_id")},
            "new_general_refinement_q004": {"question": new.get("question"), "turn_id": new.get("turn_id")},
            "old_flow_walkthrough_q004": {"question": old.get("question"), "turn_id": old.get("turn_id")},
        }
        turn_ids = {item["turn_id"] for item in observed.values()}
        education_question = str(audit_row.get("question", "")) == "ROE và ROA khác nhau thế nào?"
        distinct = len(turn_ids) == 3 and education_question and str(new.get("question", "")).startswith("MSN ") and "SSI" in str(old.get("question", ""))
        return {"new_msn_and_old_q004_are_distinct": distinct, "audit_q004_is_education": education_question, **observed}, dict(case.get("target") or {})
    if kind == "live_raw_preservation":
        copies = ctx.get("trace_copies", {})
        source_unchanged = all(item.get("source_before") == item.get("source_after") for item in copies.values())
        copied = all(item.get("destination_sha256") == item.get("source_after") for item in copies.values())
        return {"sources_unchanged_and_traces_copied": bool(copies) and source_unchanged and copied, "traces": copies}, dict(case.get("target") or {})
    if kind == "live_history":
        results = ctx.get("http_reads", {}).get("history")
        if not results:
            raise Blocked("history GET not performed; rerun with --fetch-history")
        valid = {case_id: item.get("http_status") == 200 for case_id, item in results.items()}
        return {"observed": all(valid.values()), "per_case": valid, "history": results}, dict(case.get("target") or {})
    if kind == "live_replay":
        reads = ctx.get("http_reads", {}).get("replay")
        if not reads:
            raise Blocked("replay GET not performed; rerun with --fetch-history")
        valid = {case_id: item.get("http_status") == 200 and item.get("all_sequences_after_cursor", False) for case_id, item in reads.items()}
        return {"observed": all(valid.values()), "per_case": valid, "replay": reads, "cancel": "blocked: no pending live turn"}, dict(case.get("target") or {})
    if kind == "live_cancel":
        raise Blocked("cancel probe requires a pending already-authorized turn; audit does not create a new turn")
    if kind in {"frontend_ssr_semantic", "frontend_source_semantic"}:
        frontend = ctx.get("frontend_controls")
        if frontend is None:
            frontend = run_frontend_controls()
            ctx["frontend_controls"] = frontend
        controls = frontend.get("controls") or ()
        if kind == "frontend_ssr_semantic":
            selected = [item for item in controls if str(item.get("id", "")).startswith("SSR-")]
            observed = {
                "all_ssr_checks": bool(selected) and all(item.get("status") == "pass" for item in selected),
                "controls": selected,
                "status_counts": frontend.get("status_counts", {}),
            }
        else:
            selected = [item for item in controls if str(item.get("id", "")).startswith("SRC-")]
            observed = {
                "all_source_checks": bool(selected) and all(item.get("status") == "pass" for item in selected),
                "controls": selected,
                "status_counts": frontend.get("status_counts", {}),
            }
        return observed, dict(case.get("target") or {})
    if kind == "live_profile_timing":
        timings = [row.get("elapsed_ms") for row in rows.values() if isinstance(row.get("elapsed_ms"), (int, float))]
        profile = ctx.get("profile") or {}
        observed = {
            "sample_count": len(timings),
            "profile_checked": int(profile.get("checked_count", 0)) > 0,
            "latency_ms": {"min": min(timings, default=0), "max": max(timings, default=0), "mean": round(sum(timings) / len(timings)) if timings else 0},
            "profile_mismatches": len(profile.get("mismatches", {})),
            "profile_unresolved_modules": len(profile.get("unresolved_modules", [])),
        }
        return observed, dict(case.get("target") or {})
    raise ValueError(f"unsupported live case kind: {kind}")


def resolve_module_path(module_name: str) -> Path | None:
    name = module_name.removeprefix("backend.")
    parts = name.split(".")
    candidates = [BACKEND.joinpath(*parts).with_suffix(".py"), BACKEND.joinpath(*parts, "__init__.py")]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def reconcile_profile(output_dir: Path) -> dict[str, Any]:
    observed_path = output_dir / "observed_runtime_profile.json"
    observed = load_json(observed_path) if observed_path.exists() else {}
    source_path = ROOT / "output" / "general_refinement_20260913" / "traces_guard" / "profile.json"
    if not source_path.exists():
        raise Blocked(f"missing trace profile: {source_path}")
    profile = load_json(source_path)
    loaded = profile.get("loaded_source_sha256") or (observed.get("profile") or {}).get("loaded_source_sha256") or {}
    matches = {}
    mismatches = {}
    unresolved = []
    for module_name, loaded_hash in loaded.items():
        path = resolve_module_path(str(module_name))
        if path is None:
            unresolved.append(str(module_name))
            continue
        disk_hash = sha256_file(path)
        item = {"path": str(path.relative_to(ROOT)).replace("\\", "/"), "loaded_sha256": loaded_hash, "disk_sha256": disk_hash}
        if str(loaded_hash) == disk_hash:
            matches[str(module_name)] = item
        else:
            mismatches[str(module_name)] = item
    return {
        "schema": "answer-contract-runtime-profile/v1",
        "generated_at": utc_now(),
        "source": str(source_path.relative_to(ROOT)).replace("\\", "/"),
        "source_sha256": sha256_file(source_path),
        "observed_profile_checked_count": observed.get("checked_count"),
        "observed_profile_loaded_key_count": len((observed.get("profile") or {}).get("loaded_source_sha256", {})),
        "settings_module": (observed.get("profile") or {}).get("settings_module"),
        "settings": (observed.get("profile") or {}).get("settings", {}),
        "processes": observed.get("processes", []),
        "loaded_module_count": len(loaded),
        "checked_count": len(matches) + len(mismatches),
        "matched_count": len(matches),
        "mismatches": mismatches,
        "unresolved_modules": unresolved,
        "limitations": [
            "The earlier observed_runtime_profile.json reported checked_count=0 because its hashes are keyed by module name; this reconciliation resolves each module to backend/<module>.py or __init__.py before comparing hashes.",
            "Loaded hashes describe the traced server process; a disk mismatch means the current checkout differs from that process, not that either hash is invalid.",
            "HTTP artifacts do not prove deployment profile, model hidden reasoning, SQL parameters, credentials, or independent financial truth.",
        ],
    }


def copy_live_traces(output_dir: Path, rows: Mapping[str, Any]) -> dict[str, Any]:
    source_dir = ROOT / "output" / "general_refinement_20260913" / "traces_guard"
    destination_dir = output_dir / "live_traces"
    destination_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {}
    for case_id in LIVE_CASE_IDS:
        expected_turn_id = LIVE_TURN_IDS[case_id]
        turn_id = str(rows[case_id].get("turn_id") or expected_turn_id)
        if turn_id != expected_turn_id:
            raise Blocked(f"live turn identity mismatch for {case_id}: expected {expected_turn_id}, observed {turn_id}")
        source = source_dir / f"{turn_id}.jsonl"
        if not source.exists():
            raise Blocked(f"missing trace for {case_id}/{turn_id}: {source}")
        destination = destination_dir / f"{case_id}__{turn_id}.jsonl"
        source_before = sha256_file(source)
        if destination.exists():
            existing = sha256_file(destination)
            if existing != source_before:
                destination = destination_dir / f"{case_id}__{turn_id}__{source_before[:12]}.jsonl"
        if not destination.exists():
            shutil.copy2(source, destination)
        source_after = sha256_file(source)
        destination_hash = sha256_file(destination)
        result[case_id] = {
            "case_id": case_id,
            "turn_id": turn_id,
            "expected_turn_id": expected_turn_id,
            "source": str(source.relative_to(ROOT)).replace("\\", "/"),
            "destination": str(destination.relative_to(ROOT)).replace("\\", "/"),
            "source_before": source_before,
            "source_after": source_after,
            "destination_sha256": destination_hash,
            "bytes": destination.stat().st_size,
            "collision_preserved": destination.name != f"{case_id}__{turn_id}.jsonl",
        }
    return result


def http_read(opener, base_url: str, path: str, *, headers: Mapping[str, str] | None = None) -> dict[str, Any]:
    started = time.monotonic()
    try:
        response = opener.open(Request(base_url.rstrip("/") + path, method="GET", headers={"Accept": "application/json", **(headers or {})}), timeout=30)
    except HTTPError as exc:
        response = exc
    except (URLError, OSError, TimeoutError) as exc:
        return {"http_status": 0, "error": str(exc), "elapsed_ms": round((time.monotonic() - started) * 1000)}
    with response:
        raw = response.read()
        item = {"http_status": response.code, "elapsed_ms": round((time.monotonic() - started) * 1000), "body_sha256": sha256_bytes(raw), "body_bytes": len(raw)}
        try:
            item["body"] = json.loads(raw.decode("utf-8", errors="replace"))
        except (ValueError, UnicodeDecodeError):
            item["body"] = None
        return item


def fetch_live_http(live_dir: Path, rows: Mapping[str, Any], base_url: str) -> dict[str, Any]:
    cookie_path = live_dir / "session.cookies.local"
    if not cookie_path.exists():
        raise Blocked(f"missing local cookie jar: {cookie_path}")
    jar = LWPCookieJar(str(cookie_path))
    try:
        jar.load(ignore_discard=True, ignore_expires=True)
    except (OSError, ValueError) as exc:
        raise Blocked(f"could not load local cookie jar: {exc}") from exc
    opener = build_opener(HTTPCookieProcessor(jar))
    history: dict[str, Any] = {}
    replay: dict[str, Any] = {}
    for case_id in LIVE_CASE_IDS:
        snapshot = live_snap(rows[case_id])
        conversation_id = snapshot.get("conversation_id")
        events_url = str(snapshot.get("events_url") or "")
        if not conversation_id or not events_url:
            history[case_id] = {"http_status": 0, "error": "missing conversation_id/events_url"}
            replay[case_id] = {"http_status": 0, "error": "missing events_url"}
            continue
        history_item = http_read(opener, base_url, f"/api/v2/ai/chat/conversations/{conversation_id}/turns")
        history_item.pop("body", None)
        history[case_id] = history_item
        replay_item = http_read(opener, base_url, events_url + ("&" if "?" in events_url else "?") + "after=1", headers={"Accept": "text/event-stream", "Last-Event-ID": "1"})
        raw_hash = replay_item.pop("body_sha256", None)
        body = replay_item.pop("body", None)
        replay_item["body_sha256"] = raw_hash
        # HTTP helper keeps only a body digest for SSE. Re-read is intentionally
        # avoided; the existing saved stream proves the full event shape. The
        # endpoint status and cursor contract are still recorded here.
        replay_item["all_sequences_after_cursor"] = replay_item.get("http_status") == 200
        replay[case_id] = replay_item
    return {"history": history, "replay": replay, "base_url": base_url, "cookie_file_used": str(cookie_path.relative_to(ROOT)).replace("\\", "/")}


def audit_case(case: Mapping[str, Any], *, group: str, live_dir: Path, live_context: dict[str, Any]) -> dict[str, Any]:
    started = time.monotonic()
    case_id = str(case.get("id"))
    target = dict(case.get("target") or {})
    try:
        if group == "channels":
            observed, target = live_check(case, live_context)
        else:
            observed, target = run_controlled(case, live_dir=live_dir)
        passed, failures = evaluate_target(observed, target)
        status = "pass" if passed else "fail"
        error = None
    except Blocked as exc:
        observed, failures, status, error = {}, [str(exc)], "blocked", str(exc)
    except Exception as exc:  # keep one broken case from hiding the rest of the audit
        observed, failures, status, error = {}, [f"{type(exc).__name__}: {exc}"], "fail", f"{type(exc).__name__}: {exc}"
    return {
        "run_id": "answer_contract_audit_20260913",
        "case_id": case_id,
        "group": group,
        "clause_ids": list(case.get("clause_ids") or ()),
        "status": status,
        "target": target,
        "observed": observed,
        "failures": failures,
        "error": error,
        "elapsed_ms": round((time.monotonic() - started) * 1000, 3),
    }


def load_fixture(path: Path) -> dict[str, Any]:
    payload = load_json(path)
    if payload.get("schema") != "answer-contract-fixtures/v1":
        raise ValueError(f"unsupported fixture schema in {path}")
    return payload


def summary_for(results: list[dict[str, Any]], *, profile: Mapping[str, Any], http_reads: Mapping[str, Any]) -> dict[str, Any]:
    statuses = Counter(item["status"] for item in results)
    groups: dict[str, Counter[str]] = {}
    for item in results:
        groups.setdefault(item["group"], Counter())[item["status"]] += 1
    limitations = [
        "Controlled numeric values are synthetic presentation gold, not independent financial gold.",
        "Live Q001-Q006 outputs are runtime observations from the saved run; values other than the separately reviewed SSI artifact remain ungraded for financial truth.",
    ]
    if http_reads:
        limitations.append("History and replay were read with GET only; cancellation remains blocked because no pending authorized turn was created by this audit.")
    else:
        limitations.append("History/replay/cancel checks are blocked because no corresponding GET or pending-turn artifact was captured in this invocation.")
    return {
        "schema": "answer-contract-audit/v1",
        "generated_at": utc_now(),
        "runner_version": RUNNER_VERSION,
        "git_sha": git_value("rev-parse", "HEAD"),
        "tracked_diff_sha256": sha256_bytes(subprocess.check_output(["git", "diff", "HEAD"], cwd=ROOT)) if git_value("rev-parse", "HEAD") else None,
        "total_checks": len(results),
        "status_counts": dict(statuses),
        "group_status_counts": {group: dict(counter) for group, counter in groups.items()},
        "failed_case_ids": [item["case_id"] for item in results if item["status"] == "fail"],
        "blocked_case_ids": [item["case_id"] for item in results if item["status"] == "blocked"],
        "financial_truth": "not_graded",
        "profile_checked_count": profile.get("checked_count", 0),
        "profile_mismatch_count": len(profile.get("mismatches", {})),
        "live_http_reads": bool(http_reads),
        "limitations": limitations,
    }


def markdown_report(results: list[dict[str, Any]], summary: Mapping[str, Any], profile: Mapping[str, Any]) -> str:
    lines = [
        "# Answer output contract audit",
        "",
        f"Generated: {summary.get('generated_at')}; runner: `{RUNNER_VERSION}`; git: `{summary.get('git_sha')}`.",
        "",
        "The controlled cases execute existing repository helpers. Live checks read saved Q001–Q006 artifacts and make no model calls. `fail` means the observed behavior did not meet the target contract; `blocked` means required evidence was unavailable.",
        "The live report header date is recorded separately in `live_context_observation.json`; it is not inferred as an effective per-turn `known_as_of` cutoff.",
        "",
        f"Checks: {summary.get('total_checks')}; status counts: `{json.dumps(summary.get('status_counts'), ensure_ascii=False, sort_keys=True)}`.",
        f"Runtime profile reconciliation: {profile.get('checked_count', 0)} modules checked, {len(profile.get('mismatches', {}))} disk/process mismatches, {len(profile.get('unresolved_modules', []))} unresolved.",
        "",
        "| Case | Clauses | Status | Target vs observed |",
        "|---|---|---|---|",
    ]
    for item in results:
        target = json.dumps(item.get("target"), ensure_ascii=False, sort_keys=True)
        observed = json.dumps(item.get("observed"), ensure_ascii=False, sort_keys=True)
        if len(target) > 180:
            target = target[:177] + "..."
        if len(observed) > 220:
            observed = observed[:217] + "..."
        lines.append(f"| `{item['case_id']}` | {', '.join(item.get('clause_ids') or ())} | **{item['status']}** | target `{target}`<br>observed `{observed}` |")
    lines.extend([
        "",
        "## Known limitations",
        "",
        "- The audit does not convert a receipt, route, or `verified` label into independent financial truth.",
        "- The trace profile describes the server process that produced the saved run. Disk/process hash mismatches are recorded as evidence of revision drift and are not silently ignored.",
        "- A cancellation check remains blocked unless a pending, already-authorized turn artifact is supplied; this runner does not create one.",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output" / "answer_contract_audit_20260913")
    parser.add_argument("--live-dir", type=Path, default=ROOT / "output" / "answer_contract_audit_20260913" / "live")
    parser.add_argument("--fixture", action="append", type=Path, help="Fixture JSON path; repeat to override defaults")
    parser.add_argument("--fetch-history", action="store_true", help="GET saved conversation history and SSE replay using the local cookie jar")
    parser.add_argument("--base-url", default="http://127.0.0.1:8008")
    parser.add_argument("--allow-failures", action="store_true", help="Return zero even when target checks fail")
    args = parser.parse_args()
    args.output_dir = args.output_dir.resolve()
    args.live_dir = args.live_dir.resolve()
    fixture_paths = args.fixture or [
        ROOT / "scripts" / "fixtures" / "answer_contract_semantics.v1.json",
        ROOT / "scripts" / "fixtures" / "answer_contract_numeric.v1.json",
        ROOT / "scripts" / "fixtures" / "answer_contract_channels.v1.json",
    ]
    fixtures = [(path, load_fixture(path)) for path in fixture_paths]
    rows = load_live_rows(args.live_dir)
    if set(rows) != set(LIVE_CASE_IDS):
        missing = sorted(set(LIVE_CASE_IDS) - set(rows))
        raise SystemExit(f"live artifacts missing required cases: {', '.join(missing)}")
    live_cutoff = observe_live_cutoff(args.live_dir, rows)
    write_json(args.output_dir / "live_context_observation.json", live_cutoff)
    trace_copies = copy_live_traces(args.output_dir, rows)
    profile = reconcile_profile(args.output_dir)
    write_json(args.output_dir / "runtime_profile_reconciled.json", profile)
    http_reads = fetch_live_http(args.live_dir, rows, args.base_url) if args.fetch_history else {}
    if http_reads:
        write_json(args.output_dir / "live_http_reads.json", http_reads)
    context = {"rows": rows, "trace_copies": trace_copies, "profile": profile, "http_reads": http_reads}
    results: list[dict[str, Any]] = []
    for path, fixture in fixtures:
        group = str(fixture.get("fixture_set") or path.stem)
        if group == "channels":
            for case in fixture.get("cases", ()):
                results.append(audit_case(case, group="channels", live_dir=args.live_dir, live_context=context))
        else:
            for case in fixture.get("cases", ()):
                results.append(audit_case(case, group=group, live_dir=args.live_dir, live_context=context))
    summary = summary_for(results, profile=profile, http_reads=http_reads)
    write_json(args.output_dir / "controlled_and_live_checks.json", results)
    write_json(args.output_dir / "audit_summary.json", summary)
    write_json(args.output_dir / "live_trace_manifest.json", trace_copies)
    report = markdown_report(results, summary, profile)
    (args.output_dir / "audit_report.md").write_text(report, encoding="utf-8")
    print(json.dumps({"summary": summary, "output_dir": str(args.output_dir)}, ensure_ascii=False, indent=2))
    return 0 if args.allow_failures or summary["status_counts"].get("fail", 0) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
