"""Verify saved Chat v2 runs without submitting new turns.

The runner is intentionally read-only against the live service.  It checks
each saved SSE stream and snapshot, optionally reads the normal history and
replay endpoints with the saved cookie jar, reconciles observer traces, and
compares accepted claim identifiers with a previous saved run when the same
question is present.  No turn identifiers are embedded in the code; all
matching is derived from the rows and their saved conversation metadata.

Independent financial truth is outside this runner.  The one explicit
numeric control is the reviewed SSI margin-lending value supplied by the
audit brief; completion and identifier stability do not establish truth for
the other claims.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from http.cookiejar import LWPCookieJar
from pathlib import Path
import re
import sys
import time
import unicodedata
from typing import Any, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import HTTPCookieProcessor, Request, build_opener


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LIVE_DIR = ROOT / "output" / "answer_contract_audit_20260913" / "live"
DEFAULT_BASELINE_DIR = DEFAULT_LIVE_DIR
SSI_MARGIN_LENDING_GOLD = Decimal("38616232016646")
SSE_EVENT_NAMES = {"meta", "token", "done", "error"}
SOURCE_MODULE_PATHS = {
    "ai_chat.application.presenter": ROOT / "backend" / "ai_chat" / "application" / "presenter.py",
    "ai_chat.application.financial_arithmetic": ROOT / "backend" / "ai_chat" / "application" / "financial_arithmetic.py",
    "ai_chat.application.answer_composition": ROOT / "backend" / "ai_chat" / "application" / "answer_composition.py",
    "ai_chat.application.request_normalization": ROOT / "backend" / "ai_chat" / "application" / "request_normalization.py",
    "ai_chat.domain.contracts": ROOT / "backend" / "ai_chat" / "domain" / "contracts.py",
    "ai_chat.application.executor": ROOT / "backend" / "ai_chat" / "application" / "executor.py",
    "ai_chat.application.planned_execution": ROOT / "backend" / "ai_chat" / "application" / "planned_execution.py",
    "ai_chat.application.service": ROOT / "backend" / "ai_chat" / "application" / "service.py",
    "ai_chat.application.answer_validation": ROOT / "backend" / "ai_chat" / "application" / "answer_validation.py",
    "ai_chat.application.qualitative_documents": ROOT / "backend" / "ai_chat" / "application" / "qualitative_documents.py",
}
PRESENTATION_FUNCTIONS = {"format_claim_value", "present_claims", "apply_presentation_policy"}
AUTHORITY_FUNCTIONS = {"compose_answer", "reconcile_answer_obligations", "reconcile_answer_authority"}
GUARD_FUNCTIONS = {"guard_presentation"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def digest_json(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def digest_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def relative(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    temporary.replace(path)


def parse_json(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, bytes):
        value = value.decode("utf-8-sig", errors="replace")
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return None
    return None


def mapping(value: Any) -> dict[str, Any]:
    parsed = parse_json(value)
    return dict(parsed) if isinstance(parsed, Mapping) else {}


def parse_sse(raw: str) -> list[dict[str, Any]]:
    """Parse SSE blocks while preserving sequence, event, and decoded data."""

    events: list[dict[str, Any]] = []
    normalized = raw.replace("\r\n", "\n")
    for block in re.split(r"\n\s*\n", normalized):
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
            event["data"] = parse_json("\n".join(data_lines))
        if event:
            events.append(event)
    return events


def response_body(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        return mapping(value)
    if isinstance(value.get("body"), Mapping):
        return dict(value["body"])
    if isinstance(value.get("body"), str):
        return mapping(value["body"])
    if "http_status" in value and isinstance(value.get("raw_body"), str):
        return mapping(value.get("raw_body"))
    return dict(value)


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def load_rows(directory: Path) -> dict[str, dict[str, Any]]:
    """Load saved turn rows by their data-defined case IDs."""

    rows: dict[str, dict[str, Any]] = {}
    if not directory.is_dir():
        return rows
    for path in sorted(directory.glob("Q*.json")):
        try:
            value = load_json(path)
        except (OSError, ValueError):
            continue
        if not isinstance(value, Mapping):
            continue
        case_id = str(value.get("id") or path.stem)
        if case_id in rows:
            raise ValueError(f"duplicate saved case id: {case_id}")
        rows[case_id] = dict(value)
    return rows


def snapshot(row: Mapping[str, Any]) -> dict[str, Any]:
    return response_body(row.get("snapshot") or {})


def events(row: Mapping[str, Any]) -> list[dict[str, Any]]:
    saved = row.get("events")
    if isinstance(saved, Mapping):
        parsed = saved.get("parsed")
        if isinstance(parsed, list):
            return [dict(item) for item in parsed if isinstance(item, Mapping)]
        raw = saved.get("raw_body")
        if isinstance(raw, str):
            return parse_sse(raw)
    return []


def answer_of(turn: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(turn, Mapping):
        return {}
    answer = turn.get("answer")
    if isinstance(answer, str):
        answer = parse_json(answer)
    return dict(answer) if isinstance(answer, Mapping) else {}


def evidence_ids(turn: Mapping[str, Any] | None) -> list[str]:
    if not isinstance(turn, Mapping):
        return []
    evidence = turn.get("evidence")
    if not isinstance(evidence, list):
        evidence = answer_of(turn).get("evidence")
    if not isinstance(evidence, list):
        return []
    return [str(item.get("evidence_id")) for item in evidence if isinstance(item, Mapping) and item.get("evidence_id") is not None]


def answer_projection(turn: Mapping[str, Any] | None) -> dict[str, Any]:
    answer = answer_of(turn)
    claims = answer.get("claims")
    return {
        "turn_id": str((turn or {}).get("turn_id") or ""),
        "status": (turn or {}).get("status"),
        "sequence": (turn or {}).get("sequence"),
        "capability_id": (turn or {}).get("capability_id"),
        "error": (turn or {}).get("error"),
        "text": str(answer.get("text") or ""),
        "state": answer.get("state"),
        "evidence_ids": evidence_ids(turn),
        "claims": claims if isinstance(claims, list) else [],
    }


def projection_equal(left: Mapping[str, Any], right: Mapping[str, Any] | None) -> dict[str, bool]:
    if right is None:
        return {name: False for name in ("status", "sequence", "capability_id", "error", "text", "state", "evidence_ids", "claims", "all")}
    result = {name: left.get(name) == right.get(name) for name in ("status", "sequence", "capability_id", "error", "text", "state", "evidence_ids", "claims")}
    result["all"] = all(result.values())
    return result


def projection_summary(value: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if value is None:
        return None
    text = str(value.get("text") or "")
    ids = list(value.get("evidence_ids") or ())
    claims = list(value.get("claims") or ())
    return {
        "turn_id_sha256": digest_bytes(str(value.get("turn_id") or "").encode()),
        "status": value.get("status"),
        "sequence": value.get("sequence"),
        "capability_id": value.get("capability_id"),
        "error": value.get("error"),
        "text_sha256": digest_bytes(text.encode()),
        "text_bytes": len(text.encode()),
        "state": value.get("state"),
        "evidence_id_count": len(ids),
        "evidence_ids_sha256": digest_json(ids),
        "claim_count": len(claims),
        "claims_sha256": digest_json(claims),
    }


def normalized_event(event: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "sequence": str(event.get("sequence") or ""),
        "event": event.get("event"),
        "data": event.get("data"),
    }


def saved_event_suffix(row: Mapping[str, Any], cursor: int) -> list[dict[str, Any]]:
    result = []
    for event in events(row):
        sequence = str(event.get("sequence") or "")
        if sequence.isdigit() and int(sequence) > cursor:
            result.append(normalized_event(event))
    return result


def numeric_claim_value(claim: Mapping[str, Any]) -> Decimal | None:
    value = claim.get("value")
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return parsed if parsed.is_finite() else None


def folded_text(value: Any) -> str:
    text = str(value or "").translate({0x0111: "d", 0x0110: "D"})
    return "".join(
        char
        for char in unicodedata.normalize("NFD", text).casefold()
        if unicodedata.category(char) != "Mn"
    )


def accepted_claims(answer: Mapping[str, Any]) -> list[dict[str, Any]]:
    claims = answer.get("claims")
    if not isinstance(claims, list):
        return []
    return [dict(claim) for claim in claims if isinstance(claim, Mapping) and str(claim.get("status") or "accepted") == "accepted"]


def accepted_claim_projection(claim: Mapping[str, Any]) -> dict[str, Any]:
    """Retain the numeric and provenance identity fields used for reruns."""

    return {
        "metric": claim.get("metric"),
        "predicate": claim.get("predicate"),
        "ticker": claim.get("ticker"),
        "period": claim.get("period"),
        "scope": claim.get("scope"),
        "value": None if claim.get("value") is None else str(claim.get("value")),
        "unit": claim.get("unit"),
        "claim_id": claim.get("claim_id"),
        "evidence_ids": list(claim.get("evidence_ids") or ()) if isinstance(claim.get("evidence_ids"), list) else [],
        "source_cell_ids": list(claim.get("source_cell_ids") or ()) if isinstance(claim.get("source_cell_ids"), list) else [],
    }


def claim_semantic_projection(claim: Mapping[str, Any]) -> dict[str, Any]:
    """Fields expected to remain stable when a saved question is rerun."""

    return {
        key: claim.get(key)
        for key in ("metric", "predicate", "ticker", "period", "scope", "value", "unit")
    }


def claim_sort_key(claim: Mapping[str, Any]) -> str:
    return canonical({key: claim.get(key) for key in ("metric", "predicate", "ticker", "period", "scope", "value", "unit")})


def direct_value_reference(answer: Mapping[str, Any]) -> dict[str, Any]:
    """Check that numeric claim display text came from the shared presenter."""

    text = str(answer.get("text") or "")
    claims = accepted_claims(answer)
    numeric = []
    missing: list[dict[str, Any]] = []
    # Import only when this verifier runs inside the repository environment;
    # saved-artifact checks remain usable even if Django is not installed.
    try:
        backend = ROOT / "backend"
        if str(backend) not in sys.path:
            sys.path.insert(0, str(backend))
        from ai_chat.application.presenter import format_claim_value
    except Exception as exc:  # pragma: no cover - environment limitation
        return {"status": "blocked", "reason": f"presenter import unavailable: {type(exc).__name__}", "numeric_claim_count": 0}
    for claim in claims:
        number = numeric_claim_value(claim)
        if number is None:
            continue
        rendered = format_claim_value(claim.get("value"), claim.get("unit"))
        item = {
            "claim_key": claim_sort_key(claim),
            "rendered_sha256": digest_bytes(rendered.encode()),
            "present_in_text": rendered in text,
        }
        numeric.append(item)
        if rendered not in text:
            missing.append(item)
    if not numeric:
        return {"status": "blocked", "reason": "no accepted numeric claims to compare", "numeric_claim_count": 0, "missing": []}
    return {
        "status": "pass" if not missing else "fail",
        "numeric_claim_count": len(numeric),
        "missing": missing,
        "claims": numeric,
    }


def find_trace_path(trace_dir: Path, turn_id: str) -> Path | None:
    if not turn_id:
        return None
    direct = trace_dir / f"{turn_id}.jsonl"
    if direct.is_file():
        return direct
    matches = list(trace_dir.rglob(f"{turn_id}.jsonl")) if trace_dir.is_dir() else []
    return matches[0] if matches else None


def _guard_return_passes(value: Any) -> bool:
    if value is True:
        return True
    if isinstance(value, Mapping):
        for key in ("passed", "pass", "ok", "valid"):
            if value.get(key) is True:
                return True
        for key in ("status", "result"):
            status = value.get(key)
            if isinstance(status, str) and status.casefold() in {"pass", "passed", "ok", "valid", "accepted"}:
                return True
            if isinstance(status, Mapping) and _guard_return_passes(status):
                return True
    return False


def read_trace(path: Path) -> tuple[set[str], list[dict[str, Any]], str]:
    methods: set[str] = set()
    payloads: list[dict[str, Any]] = []
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for raw in stream:
            digest.update(raw)
            try:
                item = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                continue
            if not isinstance(item, Mapping):
                continue
            item = dict(item)
            method = item.get("method")
            if method:
                methods.add(str(method))
            # Keep only small serialized return/call metadata for diagnostics;
            # trace files themselves remain outside the new output directory.
            payloads.append(item)
    return methods, payloads, digest.hexdigest()


def profile_observation(trace_dir: Path) -> dict[str, Any]:
    profile_path = trace_dir / "profile.json"
    if not profile_path.is_file():
        return {"status": "blocked", "reason": "trace profile.json is missing", "loaded_source_sha256": {}, "mismatches": {}}
    try:
        profile = load_json(profile_path)
    except (OSError, ValueError) as exc:
        return {"status": "blocked", "reason": f"invalid trace profile: {type(exc).__name__}", "loaded_source_sha256": {}, "mismatches": {}}
    loaded = profile.get("loaded_source_sha256") if isinstance(profile, Mapping) else {}
    loaded = dict(loaded) if isinstance(loaded, Mapping) else {}
    checked: dict[str, Any] = {}
    mismatches: dict[str, Any] = {}
    for module_name, path in SOURCE_MODULE_PATHS.items():
        observed = loaded.get(module_name)
        disk = digest_bytes(path.read_bytes()) if path.is_file() else None
        checked[module_name] = {"path": relative(path), "loaded_sha256": observed, "disk_sha256": disk, "loaded": observed is not None}
        if observed is not None and disk is not None and observed != disk:
            mismatches[module_name] = checked[module_name]
    captured = profile.get("captured_methods") if isinstance(profile, Mapping) else []
    captured = [str(item) for item in captured] if isinstance(captured, list) else []
    observer_errors = profile.get("observer_errors") if isinstance(profile, Mapping) else []
    observer_errors = list(observer_errors) if isinstance(observer_errors, list) else []
    unresolved = [module_name for module_name, item in checked.items() if not item["loaded"]]
    return {
        "status": "fail" if mismatches else ("blocked" if unresolved or observer_errors else "pass"),
        "deep_trace": bool(profile.get("deep_trace")) if isinstance(profile, Mapping) else False,
        "captured_methods": captured,
        "loaded_source_sha256": loaded,
        "checked_modules": checked,
        "mismatches": mismatches,
        "unresolved_modules": unresolved,
        "observer_errors": observer_errors,
    }


def trace_contract_observation(trace_dir: Path, row: Mapping[str, Any]) -> dict[str, Any]:
    turn_id = str(row.get("turn_id") or snapshot(row).get("turn_id") or "")
    path = find_trace_path(trace_dir, turn_id)
    if path is None:
        return {"status": "blocked", "reason": "saved turn trace is missing", "trace_present": False}
    methods, payloads, trace_hash = read_trace(path)
    method_names = {method.rsplit(".", 1)[-1] for method in methods}
    presenter = bool(method_names.intersection(PRESENTATION_FUNCTIONS))
    authority = bool(method_names.intersection(AUTHORITY_FUNCTIONS))
    guard = bool(method_names.intersection(GUARD_FUNCTIONS))
    guard_call_ids = {
        str(item.get("call_id"))
        for item in payloads
        if item.get("event") == "call" and str(item.get("method") or "").rsplit(".", 1)[-1] in GUARD_FUNCTIONS and item.get("call_id")
    }
    guard_return_events = [
        (index, item)
        for index, item in enumerate(payloads)
        if item.get("event") == "return"
        and str(item.get("method") or "").rsplit(".", 1)[-1] in GUARD_FUNCTIONS
    ]
    guard_call_id_pairs_valid = bool(guard_return_events) and all(
        str(item.get("call_id") or "") in guard_call_ids for _, item in guard_return_events
    )
    guard_returns = [
        (index, item) for index, item in guard_return_events
        if str(item.get("call_id") or "") in guard_call_ids
    ]
    passing_guard_returns = [(index, item) for index, item in guard_returns if _guard_return_passes(item.get("result"))]
    guard_pass = bool(passing_guard_returns)
    publish_calls = [
        (index, item) for index, item in enumerate(payloads)
        if item.get("event") == "call" and str(item.get("method") or "").rsplit(".", 1)[-1] == "publish"
    ]
    first_guard_index, first_guard = passing_guard_returns[0] if passing_guard_returns else (None, {})
    first_publish_index, first_publish = publish_calls[0] if publish_calls else (None, {})
    guard_before_publish = bool(
        first_guard_index is not None and first_publish_index is not None and first_guard_index < first_publish_index
    )
    answer = answer_of(snapshot(row))
    requires_presenter = bool(accepted_claims(answer) and any(numeric_claim_value(claim) is not None for claim in accepted_claims(answer)))
    missing = []
    if requires_presenter and not presenter:
        missing.append("presentation observer")
    if not authority:
        missing.append("final authority/composer observer")
    if not guard:
        missing.append("post-presentation guard observer")
    elif not guard_pass:
        missing.append("post-presentation guard did not return pass")
    elif not guard_call_id_pairs_valid:
        missing.append("post-presentation guard return call ID pairing is invalid")
    elif not guard_before_publish:
        missing.append("guard return was not observed before repository publish")
    return {
        "status": "pass" if not missing else "blocked",
        "trace_present": True,
        "trace_path": relative(path),
        "trace_sha256": trace_hash,
        "observed_method_count": len(methods),
        "presentation_observed": presenter,
        "presentation_observer_required": requires_presenter,
        "authority_or_composer_observed": authority,
        "guard_observed": guard,
        "guard_return_count": len(guard_returns),
        "guard_call_id_pairs_valid": guard_call_id_pairs_valid,
        "guard_return_pass": guard_pass,
        "guard_before_publish": guard_before_publish,
        "guard_order_observation": {
            "guard_return_trace_index": first_guard_index,
            "guard_return_call_id": first_guard.get("call_id"),
            "guard_return_at_utc": first_guard.get("at_utc"),
            "publish_call_trace_index": first_publish_index,
            "publish_call_id": first_publish.get("call_id"),
            "publish_call_at_utc": first_publish.get("at_utc"),
            "ordering_basis": "trace line order and wrapper call IDs",
        },
        "missing": missing,
    }


def presentation_protocol(answer: Mapping[str, Any], snapshot_body: Mapping[str, Any]) -> dict[str, Any]:
    """Assert the serialized answer-content and authority protocol.

    These checks intentionally inspect the final payload rather than treating
    a function name or an arbitrary ``presentation`` key as proof.  They keep
    the source-to-block references closed over the saved claims/evidence and
    ensure a reference-only authority result cannot be published as full.
    """

    routing = answer.get("routing")
    routing = routing if isinstance(routing, Mapping) else {}
    presentation = routing.get("presentation")
    failures: list[str] = []
    if not isinstance(presentation, Mapping):
        failures.append("answer.routing.presentation missing")
        presentation = {}
    if presentation.get("version") != "answer-content-v1":
        failures.append("presentation version is not answer-content-v1")
    if presentation.get("policy_version") != "answer-content-v1":
        failures.append("presentation policy_version is not answer-content-v1")
    if presentation.get("state") != answer.get("state"):
        failures.append("presentation state differs from answer state")
    source_evidence = set(evidence_ids(snapshot_body))
    claims = answer.get("claims")
    claims = claims if isinstance(claims, list) else []
    refs = presentation.get("claim_refs")
    refs = refs if isinstance(refs, list) else []
    ref_ids: set[str] = set()
    ref_indexes: list[int] = []
    if len(refs) != len(claims):
        failures.append("presentation claim_refs count differs from claims")
    for ref in refs:
        if not isinstance(ref, Mapping):
            failures.append("presentation claim_ref is not an object")
            continue
        ref_id = str(ref.get("ref_id") or "")
        index = ref.get("index")
        if not ref_id or ref_id in ref_ids:
            failures.append("presentation claim_ref id is empty or duplicated")
        ref_ids.add(ref_id)
        if not isinstance(index, int) or index < 0 or index >= len(claims):
            failures.append("presentation claim_ref index is outside claims")
        else:
            ref_indexes.append(index)
            ref_evidence = {str(value) for value in ref.get("evidence_ids") or ()}
            if not ref_evidence.issubset(source_evidence):
                failures.append("presentation claim_ref references unknown evidence")
            claim_evidence = {str(value) for value in (claims[index].get("evidence_ids") or ())} if isinstance(claims[index], Mapping) else set()
            if not claim_evidence.issubset(ref_evidence):
                failures.append("presentation claim_ref drops claim evidence reference")
    if sorted(set(ref_indexes)) != list(range(len(claims))):
        failures.append("presentation claim_refs do not cover every claim")
    blocks = presentation.get("blocks")
    blocks = blocks if isinstance(blocks, list) else []
    represented: list[int] = []
    for block in blocks:
        if not isinstance(block, Mapping):
            failures.append("presentation block is not an object")
            continue
        block_claim_ids = [str(value) for value in block.get("claim_ids") or ()]
        block_indexes = []
        for value in block.get("claim_indices") or ():
            try:
                block_indexes.append(int(value))
            except (TypeError, ValueError):
                failures.append("presentation block claim index is not numeric")
        if any(index < 0 or index >= len(claims) for index in block_indexes):
            failures.append("presentation block claim index is outside claims")
        expected_indexes = [int(ref.get("index")) for ref in refs if isinstance(ref, Mapping) and str(ref.get("ref_id") or "") in block_claim_ids and isinstance(ref.get("index"), int)]
        if expected_indexes != block_indexes:
            failures.append("presentation block claim refs do not match indexes")
        represented.extend(block_indexes)
        block_evidence = {str(value) for value in block.get("evidence_ids") or ()}
        if not block_evidence.issubset(source_evidence):
            failures.append("presentation block references unknown evidence")
        for index in block_indexes:
            if 0 <= index < len(claims):
                claim_evidence = {str(value) for value in (claims[index].get("evidence_ids") or ())} if isinstance(claims[index], Mapping) else set()
                if not claim_evidence.issubset(block_evidence):
                    failures.append("presentation block drops claim evidence reference")
    if sorted(set(represented)) != list(range(len(claims))):
        failures.append("presentation blocks do not cover every claim")
    guard = presentation.get("guard")
    guard_status = guard.get("status") if isinstance(guard, Mapping) else None
    if guard_status != "passed":
        failures.append("presentation guard status is not passed")

    authority = routing.get("answer_authority")
    direct_indexes: set[int] = set()
    reference_indexes: set[int] = set()
    authority_final_state = None
    if isinstance(authority, Mapping):
        authority_final_state = authority.get("final_state")
        if authority_final_state is not None and authority_final_state != answer.get("state"):
            failures.append("answer authority final_state differs from answer state")
        for item in authority.get("obligations") or ():
            if not isinstance(item, Mapping):
                failures.append("answer authority obligation is not an object")
                continue
            for key, target in (("direct_claim_indices", direct_indexes), ("reference_claim_indices", reference_indexes)):
                for value in item.get(key) or ():
                    try:
                        index = int(value)
                    except (TypeError, ValueError):
                        failures.append(f"answer authority {key} has a nonnumeric index")
                        continue
                    if index < 0 or index >= len(claims):
                        failures.append(f"answer authority {key} points outside claims")
                    else:
                        target.add(index)
            if item.get("direct_claim_indices") and item.get("passed") is not True and answer.get("state") == "full":
                failures.append("full answer contains a failed direct authority result")
        for value in authority.get("reference_claim_indices") or ():
            try:
                index = int(value)
            except (TypeError, ValueError):
                failures.append("answer authority reference_claim_indices has a nonnumeric index")
                continue
            if index < 0 or index >= len(claims):
                failures.append("answer authority reference_claim_indices points outside claims")
            else:
                reference_indexes.add(index)
        if not direct_indexes and reference_indexes and answer.get("state") != "insufficient":
            failures.append("reference-only authority result is not insufficient")
        if claims and not direct_indexes and not reference_indexes and answer.get("state") != "insufficient":
            failures.append("authority has no direct/reference claims but answer is not insufficient")
        if direct_indexes and answer.get("state") == "insufficient":
            failures.append("direct authority result is incorrectly classified as insufficient")
        if direct_indexes.intersection(reference_indexes):
            failures.append("authority marks a claim as both direct and reference")
    elif claims and not (
        routing.get("provenance_followup")
        or all(str(claim.get("output_type") or "") in {"education", "provenance_followup"} for claim in claims if isinstance(claim, Mapping))
    ):
        failures.append("answer authority missing for a claimed result")
    return {
        "status": "pass" if not failures else "fail",
        "version": presentation.get("version"),
        "state": presentation.get("state"),
        "guard_status": guard_status,
        "claim_ref_count": len(refs),
        "block_count": len(blocks),
        "direct_claim_indices": sorted(direct_indexes),
        "reference_claim_indices": sorted(reference_indexes),
        "authority_final_state": authority_final_state,
        "failures": failures,
    }


def local_saved_checks(row: Mapping[str, Any], trace_dir: Path) -> dict[str, Any]:
    saved = snapshot(row)
    answer = answer_of(saved)
    stream = events(row)
    failures: list[str] = []
    presentation = presentation_protocol(answer, saved)
    failures.extend(presentation.get("failures") or ())
    sequences = [str(event.get("sequence") or "") for event in stream]
    if not stream:
        failures.append("saved SSE stream is empty")
    if any(not sequence.isdigit() or int(sequence) < 1 for sequence in sequences):
        failures.append("SSE sequence is missing or below 1")
    if any(int(left) >= int(right) for left, right in zip(sequences, sequences[1:]) if left.isdigit() and right.isdigit()):
        failures.append("SSE sequence is not strictly increasing")
    if any(event.get("event") not in SSE_EVENT_NAMES for event in stream):
        failures.append("SSE event name is outside the contract")
    if any(not isinstance(event.get("data"), Mapping) for event in stream):
        failures.append("SSE data is not an object")
    token_text = "".join(str((event.get("data") or {}).get("text") or "") for event in stream if event.get("event") == "token")
    answer_text = str(answer.get("text") or "")
    if token_text != answer_text:
        failures.append("token text differs from saved snapshot answer.text")
    if stream and stream[-1].get("event") not in {"done", "error"}:
        failures.append("SSE stream has no terminal done/error event")
    if row.get("execution") == "completed" and saved.get("status") != "completed":
        failures.append("saved execution completed but snapshot status is not completed")
    if stream and stream[-1].get("event") == "done" and saved.get("status") == "completed":
        terminal_state = (stream[-1].get("data") or {}).get("state")
        if terminal_state is not None and terminal_state != answer.get("state"):
            failures.append("terminal state differs from snapshot answer state")
    saved_evidence = set(evidence_ids(saved))
    rejected_links: list[str] = []
    for claim in accepted_claims(answer):
        for evidence_id in claim.get("evidence_ids") or ():
            if str(evidence_id) not in saved_evidence:
                rejected_links.append(str(evidence_id))
    if rejected_links:
        failures.append("accepted claim references evidence absent from snapshot")
    direct = direct_value_reference(answer)
    if direct.get("status") == "fail":
        failures.append("formatted numeric claim is absent from answer text")
    trace = trace_contract_observation(trace_dir, row)
    status = "fail" if failures else ("blocked" if trace.get("status") == "blocked" else "pass")
    return {
        "case_id": str(row.get("id") or ""),
        "status": status,
        "execution": row.get("execution"),
        "turn_id_sha256": digest_bytes(str(row.get("turn_id") or saved.get("turn_id") or "").encode()),
        "stream": {
            "event_count": len(stream),
            "sequences": sequences,
            "terminal_event": stream[-1].get("event") if stream else None,
            "token_text_sha256": digest_bytes(token_text.encode()),
            "snapshot_text_sha256": digest_bytes(answer_text.encode()),
            "token_snapshot_text_equal": token_text == answer_text,
        },
        "accepted_claim_count": len(accepted_claims(answer)),
        "evidence_id_count": len(saved_evidence),
        "numeric_display_value_reference": direct,
        "presentation_protocol": presentation,
        "trace": trace,
        "failures": failures + list(trace.get("missing") or ()) if status == "blocked" else failures,
    }


def history_turns(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [dict(item) for item in payload if isinstance(item, Mapping)]
    if isinstance(payload, Mapping):
        for key in ("turns", "items", "results"):
            candidate = payload.get(key)
            if isinstance(candidate, list):
                return [dict(item) for item in candidate if isinstance(item, Mapping)]
        data = payload.get("data")
        if isinstance(data, list):
            return [dict(item) for item in data if isinstance(item, Mapping)]
        if isinstance(data, Mapping):
            return history_turns(data)
        if payload.get("turn_id"):
            return [dict(payload)]
    return []


def http_get(opener, url: str, *, headers: Mapping[str, str] | None = None) -> tuple[dict[str, Any], bytes, Any]:
    started = time.monotonic()
    try:
        response = opener.open(Request(url, method="GET", headers={"Accept": "application/json", **(headers or {})}), timeout=30)
    except HTTPError as exc:
        response = exc
    except (URLError, OSError, TimeoutError) as exc:
        return {"http_status": 0, "error": str(exc), "elapsed_ms": round((time.monotonic() - started) * 1000)}, b"", None
    with response:
        raw = response.read()
        return {
            "http_status": response.code,
            "elapsed_ms": round((time.monotonic() - started) * 1000),
            "body_sha256": digest_bytes(raw),
            "body_bytes": len(raw),
        }, raw, parse_json(raw)


def fetch_history_and_replay(live_dir: Path, rows: Mapping[str, Mapping[str, Any]], base_url: str, cursor: int) -> tuple[dict[str, Any], dict[str, Any], str | None]:
    cookie_path = live_dir / "session.cookies.local"
    if not cookie_path.is_file():
        return {}, {}, f"saved cookie jar is missing: {relative(cookie_path)}"
    jar = LWPCookieJar(str(cookie_path))
    try:
        jar.load(ignore_discard=True, ignore_expires=True)
    except (OSError, ValueError) as exc:
        return {}, {}, f"saved cookie jar could not be loaded: {type(exc).__name__}"
    opener = build_opener(HTTPCookieProcessor(jar))
    history: dict[str, Any] = {}
    replay: dict[str, Any] = {}
    for case_id, row in rows.items():
        saved = snapshot(row)
        conversation_id = str(saved.get("conversation_id") or "")
        events_url = str(saved.get("events_url") or row.get("admission", {}).get("body", {}).get("events_url") or "")
        if not conversation_id:
            history[case_id] = {"http_status": 0, "error": "saved conversation_id is missing", "matching_turn_found": False}
        else:
            url = urljoin(base_url.rstrip("/") + "/", f"api/v2/ai/chat/conversations/{conversation_id}/turns")
            item, _, payload = http_get(opener, url)
            candidates = history_turns(payload)
            turn_id = str(row.get("turn_id") or saved.get("turn_id") or "")
            match = next((candidate for candidate in candidates if str(candidate.get("turn_id") or candidate.get("id") or "") == turn_id), None)
            saved_projection = answer_projection(saved)
            observed_projection = answer_projection(match) if match is not None else None
            history[case_id] = {
                **item,
                "matching_turn_found": match is not None,
                "history_turn_count": len(candidates),
                "saved": projection_summary(saved_projection),
                "history": projection_summary(observed_projection),
                "field_equal": projection_equal(saved_projection, observed_projection),
            }
        if not events_url:
            replay[case_id] = {"http_status": 0, "error": "saved events_url is missing", "exact_suffix_equal": False, "cursor": cursor}
            continue
        replay_url = urljoin(base_url.rstrip("/") + "/", events_url.lstrip("/") + ("&" if "?" in events_url else "?") + f"after={cursor}")
        item, raw, _ = http_get(opener, replay_url, headers={"Accept": "text/event-stream", "Last-Event-ID": str(cursor)})
        replay_events = [normalized_event(event) for event in parse_sse(raw.decode("utf-8", errors="replace"))]
        saved_suffix = saved_event_suffix(row, cursor)
        replay[case_id] = {
            **item,
            "cursor": cursor,
            "request_last_event_id": str(cursor),
            "saved_suffix_event_count": len(saved_suffix),
            "replay_suffix_event_count": len(replay_events),
            "saved_suffix_sequences": [item["sequence"] for item in saved_suffix],
            "replay_suffix_sequences": [item["sequence"] for item in replay_events],
            "saved_suffix_sha256": digest_json(saved_suffix),
            "replay_suffix_sha256": digest_json(replay_events),
            "exact_suffix_equal": item.get("http_status") == 200 and saved_suffix == replay_events,
        }
    return history, replay, None


def baseline_compare(rows: Mapping[str, Mapping[str, Any]], baseline_dir: Path) -> dict[str, Any]:
    baseline = load_rows(baseline_dir)
    by_question: dict[str, list[Mapping[str, Any]]] = {}
    for row in baseline.values():
        question = str(row.get("question") or row.get("request", {}).get("text") or "")
        if question:
            by_question.setdefault(question, []).append(row)
    comparisons: dict[str, Any] = {}
    for case_id, row in rows.items():
        question = str(row.get("question") or row.get("request", {}).get("text") or "")
        candidates = by_question.get(question) or []
        if not candidates:
            comparisons[case_id] = {"status": "blocked", "reason": "no comparable question in baseline", "baseline_dir": relative(baseline_dir)}
            continue
        current_claims = sorted((accepted_claim_projection(item) for item in accepted_claims(answer_of(snapshot(row)))), key=claim_sort_key)
        current_semantics = [claim_semantic_projection(item) for item in current_claims]
        baseline_claim_sets = []
        baseline_semantic_sets = []
        for candidate in candidates:
            candidate_claims = sorted((accepted_claim_projection(item) for item in accepted_claims(answer_of(snapshot(candidate)))), key=claim_sort_key)
            baseline_claim_sets.append(candidate_claims)
            baseline_semantic_sets.append([claim_semantic_projection(item) for item in candidate_claims])
        matching_index = next((index for index, candidate in enumerate(baseline_semantic_sets) if candidate == current_semantics), None)
        identity_differences: list[dict[str, Any]] = []
        if matching_index is not None:
            baseline_claims = baseline_claim_sets[matching_index]
            for index, (current, previous) in enumerate(zip(current_claims, baseline_claims)):
                for field in ("claim_id", "evidence_ids", "source_cell_ids"):
                    if current.get(field) != previous.get(field):
                        identity_differences.append({
                            "index": index,
                            "field": field,
                            "current_sha256": digest_json(current.get(field)),
                            "baseline_sha256": digest_json(previous.get(field)),
                            "comparison": "informational",
                        })
        comparisons[case_id] = {
            "status": "pass" if matching_index is not None else "fail",
            "baseline_candidate_count": len(candidates),
            "current_semantic_claims_sha256": digest_json(current_semantics),
            "baseline_semantic_claims_sha256": [digest_json(item) for item in baseline_semantic_sets],
            "accepted_numeric_claims_equal": matching_index is not None,
            "identity_differences": identity_differences,
            "request_local_identifiers_equal": not any(item["field"] in {"claim_id", "evidence_ids"} for item in identity_differences),
            "stable_source_coordinates_equal": not any(item["field"] == "source_cell_ids" for item in identity_differences),
            "identity_difference_note": "Claim/evidence IDs may be request-local. Source-cell IDs are reported separately; identifier changes are visible and non-fatal when semantic numeric fields remain equal.",
        }
    comparable_count = sum(item.get("baseline_candidate_count", 0) > 0 for item in comparisons.values())
    return {
        "status": "fail" if any(item.get("status") == "fail" for item in comparisons.values()) else ("pass" if comparable_count else "blocked"),
        "baseline_dir": relative(baseline_dir),
        "baseline_case_count": len(baseline),
        "comparable_case_count": sum(item.get("baseline_candidate_count", 0) > 0 for item in comparisons.values()),
        "cases": comparisons,
        "limitations": "Accepted numeric semantic fields are required to match. Claim/evidence IDs and source-cell coordinates are compared separately and retained as visible diagnostics; request-local identifier changes do not by themselves fail a semantically equal rerun. A missing baseline question is blocked, and this does not grade financial truth.",
    }


def ssi_golden(rows: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    matches = []
    mismatches = []
    ungraded = []
    for case_id, row in rows.items():
        question = folded_text(row.get("question") or row.get("request", {}).get("text") or "")
        reviewed_question = (
            "ssi" in question
            and any(token in question for token in ("cho vay ky quy", "margin"))
            and any(token in question for token in ("2025", "2025-12-31"))
            and any(token in question for token in ("gia tri ghi so", "carrying amount", "book value"))
            and any(token in question for token in ("cuoi nam", "closing", "end of year"))
        )
        for claim in accepted_claims(answer_of(snapshot(row))):
            number = numeric_claim_value(claim)
            ticker = str(claim.get("ticker") or "").upper()
            metric = folded_text(claim.get("metric"))
            subject = folded_text(claim.get("subject"))
            is_ssi_margin_claim = ticker == "SSI" and (
                metric == "margin_lending"
                or "margin" in metric
                or "margin" in subject
                or "ky quy" in subject
            )
            if not is_ssi_margin_claim:
                continue
            claim_targets_2025 = str(claim.get("period") or "") == "2025-12-31"
            if not reviewed_question and not claim_targets_2025:
                ungraded.append({
                    "case_id": case_id,
                    "metric": claim.get("metric"),
                    "period": claim.get("period"),
                    "reason": "SSI margin claim is outside the explicitly reviewed 2025 closing-book control",
                })
                continue
            saved = snapshot(row)
            receipt_by_id = {
                str(item.get("evidence_id")): item
                for item in saved.get("evidence") or ()
                if isinstance(item, Mapping) and item.get("evidence_id") is not None
            }
            coordinate_evidence = []
            for evidence_id in claim.get("evidence_ids") or ():
                receipt = receipt_by_id.get(str(evidence_id))
                metadata = receipt.get("metadata") if isinstance(receipt, Mapping) else None
                if not isinstance(metadata, Mapping):
                    continue
                raw_row_path = metadata.get("row_path") or ()
                raw_column_path = metadata.get("column_path") or ()
                row_path = (
                    " ".join(str(value) for value in raw_row_path)
                    if isinstance(raw_row_path, (list, tuple))
                    else str(raw_row_path)
                )
                column_path = (
                    " ".join(str(value) for value in raw_column_path)
                    if isinstance(raw_column_path, (list, tuple))
                    else str(raw_column_path)
                )
                period = metadata.get("period") or metadata.get("period_end")
                coordinate_evidence.append(
                    {
                        "scope": folded_text(metadata.get("scope")),
                        "period": str(period or ""),
                        "position": folded_text(metadata.get("position")),
                        "row_path": folded_text(row_path),
                        "column_path": folded_text(column_path),
                    }
                )
            exact_source_coordinate = any(
                item["scope"] == "consolidated"
                and item["period"] == "2025-12-31"
                and item["position"] == "closing"
                and "cho vay hoat dong ky quy" in item["row_path"]
                and "so cuoi nam" in item["column_path"]
                and "gia tri ghi so" in item["column_path"]
                for item in coordinate_evidence
            )
            exact_coordinate = (
                claim.get("unit") == "VND"
                and claim.get("period") == "2025-12-31"
                and claim.get("scope") == "consolidated"
                and claim.get("predicate") == "carrying_amount"
                and exact_source_coordinate
            )
            if number == SSI_MARGIN_LENDING_GOLD and exact_coordinate:
                matches.append({"case_id": case_id, "metric": claim.get("metric"), "unit": claim.get("unit"), "value_sha256": digest_bytes(str(claim.get("value")).encode()), "claim_id_sha256": digest_bytes(str(claim.get("claim_id") or "").encode())})
            else:
                mismatches.append({
                    "case_id": case_id,
                    "metric": claim.get("metric"),
                    "unit": claim.get("unit"),
                    "period": claim.get("period"),
                    "scope": claim.get("scope"),
                    "predicate": claim.get("predicate"),
                    "value_sha256": digest_bytes(str(claim.get("value")).encode()),
                    "reason": "SSI margin-lending claim does not match the reviewed value and coordinate",
                })
    return {
        "status": (
            "pass" if matches and not mismatches
            else "fail" if mismatches
            else "not_applicable" if ungraded
            else "blocked"
        ),
        "matching_claim_count": len(matches),
        "matches": matches,
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
        "ungraded_count": len(ungraded),
        "ungraded": ungraded,
        "gold_value_sha256": digest_bytes(str(SSI_MARGIN_LENDING_GOLD).encode()),
        "scope": "financial truth control for explicit SSI 2025 closing-book questions or claims carrying the 2025 coordinate; other SSI periods are ungraded",
    }


def source_hashes() -> dict[str, str | None]:
    result = {
        relative(Path(__file__)): digest_bytes(Path(__file__).read_bytes()),
        relative(ROOT / "scripts" / "serve_investor_diagnostics.py"): digest_bytes(
            (ROOT / "scripts" / "serve_investor_diagnostics.py").read_bytes()
        ),
    }
    for path in SOURCE_MODULE_PATHS.values():
        result[relative(path)] = digest_bytes(path.read_bytes()) if path.is_file() else None
    return result


def markdown_report(summary: Mapping[str, Any], checks: Mapping[str, Any], history: Mapping[str, Any], replay: Mapping[str, Any], baseline: Mapping[str, Any], gold: Mapping[str, Any], profile: Mapping[str, Any]) -> str:
    lines = [
        "# Answer contract runtime verification",
        "",
        f"Generated `{summary.get('generated_at')}` from `{summary.get('live_dir')}`.",
        "",
        "This runner reads saved turns and, when requested, performs GET-only history and SSE replay reads with the saved cookie jar. It does not submit turns or restart the server.",
        "",
        f"Saved rows: **{summary.get('saved_case_count')}**; local statuses: **{json.dumps(summary.get('status_counts'), ensure_ascii=False, sort_keys=True)}**; history exact equality: **{summary.get('history_all_exact')}**; replay exact suffix equality: **{summary.get('replay_all_exact')}**; accepted-claim baseline comparison: **{baseline.get('status')}**; SSI numeric control: **{gold.get('status')}** ({gold.get('ungraded_count', 0)} ungraded).",
        "",
        "| Case | Status | Stream | Numeric display reference | Trace observers | Failures |",
        "|---|---|---|---|---|---|",
    ]
    for case_id, item in checks.items():
        direct = item.get("numeric_display_value_reference") or {}
        presentation = item.get("presentation_protocol") or {}
        trace = item.get("trace") or {}
        failures = "; ".join(item.get("failures") or ()) or "—"
        lines.append(f"| `{case_id}` | **{item.get('status')}** | {item.get('stream', {}).get('event_count', 0)} events / `{item.get('stream', {}).get('token_snapshot_text_equal', False)}` text | `{direct.get('status')}` | protocol `{presentation.get('status')}`, presentation `{trace.get('presentation_observed', False)}`, authority `{trace.get('authority_or_composer_observed', False)}`, guard `{trace.get('guard_observed', False)}` / pass `{trace.get('guard_return_pass', False)}` before publish `{trace.get('guard_before_publish', False)}` | {failures} |")
    lines.extend([
        "",
        "## HTTP equality",
        "",
        "The history comparison compares status, sequence, capability, error, answer text/state, evidence IDs, and claims exactly (with hashes in the artifact). Replay compares every parsed event after the requested cursor, including sequence, event, and data.",
        "",
        "| Case | History | Replay |",
        "|---|---|---|",
    ])
    for case_id in sorted(set(history) | set(replay)):
        lines.append(f"| `{case_id}` | `{history.get(case_id, {}).get('field_equal', {}).get('all', False)}` | `{replay.get(case_id, {}).get('exact_suffix_equal', False)}` ({replay.get(case_id, {}).get('saved_suffix_event_count', 0)} / {replay.get(case_id, {}).get('replay_suffix_event_count', 0)}) |")
    lines.extend([
        "",
        "## Limitations",
        "",
        "- A blocked trace observer means the saved artifact did not prove the final presentation policy, authority/composer, and post-presentation guard path; it is not treated as a pass from static source presence.",
        "- Baseline comparison is only made for questions present in the selected baseline. Numeric semantic fields must match; claim/evidence IDs and source-cell coordinates are reported separately so request-local identity changes remain visible without becoming automatic semantic failures.",
        "- The SSI value is the sole financial gold control. Completion, stream equality, and identifier stability are operational evidence, not independent financial verification.",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-dir", type=Path, required=True, help="Saved run directory containing Q*.json and session.cookies.local")
    parser.add_argument("--trace-dir", type=Path, required=True, help="Trace directory produced by the instrumented server")
    parser.add_argument("--output-dir", type=Path, required=True, help="New directory for verification artifacts")
    parser.add_argument("--baseline-dir", type=Path, default=DEFAULT_BASELINE_DIR, help="Previous saved run used for exact accepted-claim comparison")
    parser.add_argument("--base-url", default=None, help="Running server base URL; defaults to saved manifest base_url or http://127.0.0.1:8008")
    parser.add_argument("--fetch-history", action="store_true", help="GET normal history and SSE replay with the saved cookie jar")
    parser.add_argument("--cursor", type=int, default=1, help="Last SSE sequence supplied to replay (default: 1)")
    parser.add_argument("--allow-failures", action="store_true", help="Write artifacts and return zero even when a check fails")
    args = parser.parse_args()
    if args.cursor < 0:
        parser.error("--cursor must be nonnegative")
    live_dir = args.live_dir.resolve()
    trace_dir = args.trace_dir.resolve()
    output_dir = args.output_dir.resolve()
    baseline_dir = args.baseline_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    rows = load_rows(live_dir)
    if not rows:
        parser.error(f"no saved Q*.json rows in {live_dir}")
    try:
        manifest = load_json(live_dir / "manifest.json") if (live_dir / "manifest.json").is_file() else {}
    except (OSError, ValueError):
        manifest = {}
    base_url = args.base_url or str(manifest.get("base_url") or "http://127.0.0.1:8008")
    checks = {case_id: local_saved_checks(row, trace_dir) for case_id, row in rows.items()}
    profile = profile_observation(trace_dir)
    history: dict[str, Any] = {}
    replay: dict[str, Any] = {}
    fetch_error = None
    if args.fetch_history:
        history, replay, fetch_error = fetch_history_and_replay(live_dir, rows, base_url, args.cursor)
    baseline = baseline_compare(rows, baseline_dir)
    gold = ssi_golden(rows)
    history_all_exact = bool(history) and all(item.get("field_equal", {}).get("all", False) for item in history.values())
    replay_all_exact = bool(replay) and all(item.get("exact_suffix_equal", False) for item in replay.values())
    status_counts = Counter(str(item.get("status")) for item in checks.values())
    summary = {
        "schema": "answer-contract-runtime-verification/v1",
        "generated_at": utc_now(),
        "live_dir": relative(live_dir),
        "trace_dir": relative(trace_dir),
        "output_dir": relative(output_dir),
        "base_url": base_url if args.fetch_history else None,
        "fetch_history_requested": bool(args.fetch_history),
        "saved_case_count": len(rows),
        "status_counts": dict(status_counts),
        "history_case_count": len(history),
        "history_all_exact": history_all_exact,
        "replay_case_count": len(replay),
        "replay_all_exact": replay_all_exact,
        "fetch_error": fetch_error,
        "profile_status": profile.get("status"),
        "baseline_status": baseline.get("status"),
        "ssi_golden_status": gold.get("status"),
        "financial_truth": "only SSI_MARGIN_LENDING_GOLD is checked; all other values are ungraded",
        "limitations": [
            "Trace verification requires the instrumented server to observe final presentation, authority/composer, and guard call names or payloads.",
            "No model call, turn admission, database write, or server restart is performed by this runner.",
            "Completion and cross-channel equality do not establish independent financial correctness.",
        ],
    }
    write_json(output_dir / "runtime_checks.json", {"cases": checks})
    write_json(output_dir / "history_comparison.json", {"schema": "answer-contract-runtime-history/v1", "generated_at": utc_now(), "cases": history, "error": fetch_error})
    write_json(output_dir / "replay_comparison.json", {"schema": "answer-contract-runtime-replay/v1", "generated_at": utc_now(), "cursor": args.cursor, "cases": replay, "error": fetch_error})
    write_json(output_dir / "accepted_claim_baseline_comparison.json", baseline)
    write_json(output_dir / "ssi_numeric_control.json", gold)
    write_json(output_dir / "runtime_profile.json", profile)
    write_json(output_dir / "runtime_verification_summary.json", summary)
    manifest_out = {
        "schema": "answer-contract-runtime-verification-manifest/v1",
        "generated_at": summary["generated_at"],
        "exact_argv": [sys.executable, *sys.argv],
        "live_dir": relative(live_dir),
        "trace_dir": relative(trace_dir),
        "output_dir": relative(output_dir),
        "baseline_dir": relative(baseline_dir),
        "base_url": base_url if args.fetch_history else None,
        "fetch_history_requested": bool(args.fetch_history),
        "cursor": args.cursor,
        "saved_case_ids": sorted(rows),
        "saved_turn_id_sha256": {case_id: digest_bytes(str(row.get("turn_id") or "").encode()) for case_id, row in rows.items()},
        "source_hashes_sha256": source_hashes(),
        "no_turn_submission": True,
        "no_server_restart": True,
        "no_cookie_contents_written": True,
    }
    write_json(output_dir / "manifest.json", manifest_out)
    (output_dir / "runtime_verification_report.md").write_text(markdown_report(summary, checks, history, replay, baseline, gold, profile), encoding="utf-8")
    print(json.dumps({"summary": summary, "output_dir": str(output_dir)}, ensure_ascii=False, indent=2))
    failed = (
        status_counts.get("fail", 0)
        or baseline.get("status") == "fail"
        or profile.get("status") == "fail"
        or gold.get("status") == "fail"
        or (args.fetch_history and (not history_all_exact or not replay_all_exact))
    )
    return 0 if args.allow_failures or not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
