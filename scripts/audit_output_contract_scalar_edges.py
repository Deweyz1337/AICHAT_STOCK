"""Audit scalar presentation edge cases against the existing backend helper.

This is a bounded, read-only diagnostic.  It calls the repository's actual
``ai_chat.application.presenter.format_claim_value`` and (for input-kind
controls) the actual ``financial_arithmetic.decimal_value``.  It performs no
model, retrieval, database, HTTP, or browser work.  Expected values are loaded
from a checked-in fixture and are never replaced with observed output.

Example::

    .venv/Scripts/python.exe -X utf8 scripts/audit_output_contract_scalar_edges.py \
        --allow-failures
"""

from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from decimal import (
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    Decimal,
    localcontext,
)
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
PRESENTER_PATH = BACKEND / "ai_chat" / "application" / "presenter.py"
ARITHMETIC_PATH = BACKEND / "ai_chat" / "application" / "financial_arithmetic.py"
DEFAULT_OUTPUT_DIR = ROOT / "output" / "answer_contract_audit_20260913" / "scalar_edges"
DEFAULT_FIXTURE_PATH = DEFAULT_OUTPUT_DIR / "fixtures.v1.json"
RUNNER_VERSION = "answer-output-contract-scalar-edges/v1"
DEFAULT_PRECISION = 28
ROUNDINGS = {
    "ROUND_HALF_EVEN": ROUND_HALF_EVEN,
    "ROUND_HALF_UP": ROUND_HALF_UP,
}
APPROXIMATION_SIGNALS = ("≈", "~", "xấp xỉ", "approximately", "approx")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_sha256(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def load_fixture(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if payload.get("schema") != "answer-contract-scalar-edge-fixtures/v1":
        raise ValueError(f"unsupported fixture schema: {path}")
    cases = payload.get("cases")
    if not isinstance(cases, list) or not 1 <= len(cases) <= 7:
        raise ValueError("scalar edge fixture must contain between one and seven cases")
    if not payload.get("expected_values_are_fixed") or not payload.get("no_dynamic_actual_to_gold"):
        raise ValueError("fixture must declare fixed, non-dynamic expectations")
    return payload


def relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def git_head() -> str | None:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def capture_format(format_claim_value, value: Any, unit: str | None, *, rounding: str | None = None, precision: int = DEFAULT_PRECISION) -> dict[str, Any]:
    """Call the real formatter and retain any exception as evidence."""

    try:
        if rounding is None:
            rendered = format_claim_value(value, unit)
        else:
            if rounding not in ROUNDINGS:
                raise ValueError(f"unsupported rounding fixture: {rounding}")
            with localcontext() as context:
                context.prec = precision
                context.rounding = ROUNDINGS[rounding]
                rendered = format_claim_value(value, unit)
    except Exception as exc:  # the edge audit must expose, rather than hide, product exceptions
        return {
            "rendered": None,
            "rendered_type": None,
            "exception_caught": True,
            "exception_type": type(exc).__name__,
            "exception_message": str(exc),
        }
    return {
        "rendered": rendered,
        "rendered_type": type(rendered).__name__,
        "exception_caught": False,
        "exception_type": None,
        "exception_message": None,
    }


def context_details(spec: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "name": spec.get("name"),
        "rounding": spec.get("rounding"),
        "precision": spec.get("precision", DEFAULT_PRECISION),
    }


def run_context_invariance(case: Mapping[str, Any], format_claim_value) -> tuple[dict[str, Any], list[str]]:
    input_spec = copy.deepcopy(case["input"])
    observations = []
    for spec in case.get("contexts", []):
        context = context_details(spec)
        call = capture_format(
            format_claim_value,
            input_spec.get("value"),
            input_spec.get("unit"),
            rounding=str(context["rounding"]),
            precision=int(context["precision"]),
        )
        observations.append({"context": context, "input": copy.deepcopy(input_spec), "unit": input_spec.get("unit"), **call})

    rendered = [item["rendered"] for item in observations if not item["exception_caught"]]
    observed = {
        "input": input_spec,
        "unit": input_spec.get("unit"),
        "contexts": observations,
        "same_rendered": len(rendered) == len(observations) and len(set(rendered)) == 1,
        "exception_caught": any(item["exception_caught"] for item in observations),
    }
    expected = case["expected"]
    failures: list[str] = []
    if observed["same_rendered"] != expected.get("same_rendered"):
        failures.append(f"same_rendered expected {expected.get('same_rendered')!r}, observed {observed['same_rendered']!r}")
    if expected.get("expected_rendered") is not None and rendered and any(value != expected["expected_rendered"] for value in rendered):
        failures.append(f"rendered expected {expected['expected_rendered']!r} in all contexts, observed {rendered!r}")
    if observed["exception_caught"] != expected.get("exception_caught"):
        failures.append(f"exception_caught expected {expected.get('exception_caught')!r}, observed {observed['exception_caught']!r}")
    return observed, failures


def run_huge_value(case: Mapping[str, Any], format_claim_value) -> tuple[dict[str, Any], list[str]]:
    input_spec = copy.deepcopy(case["input"])
    context = context_details(case["context"])
    call = capture_format(
        format_claim_value,
        input_spec.get("value"),
        input_spec.get("unit"),
        rounding=str(context["rounding"]),
        precision=int(context["precision"]),
    )
    observed = {"input": input_spec, "unit": input_spec.get("unit"), "context": context, **call}
    expected = case["expected"]
    failures: list[str] = []
    if observed["exception_caught"] != expected.get("exception_caught"):
        failures.append(
            f"exception_caught expected {expected.get('exception_caught')!r}, observed {observed['exception_caught']!r} ({observed.get('exception_type')})"
        )
    if expected.get("rendered_type") and observed["rendered_type"] != expected["rendered_type"]:
        failures.append(f"rendered_type expected {expected['rendered_type']!r}, observed {observed['rendered_type']!r}")
    return observed, failures


def run_tiny_nonzero(case: Mapping[str, Any], format_claim_value, decimal_value) -> tuple[dict[str, Any], list[str]]:
    input_spec = copy.deepcopy(case["input"])
    numeric = decimal_value(input_spec.get("value"))
    call = capture_format(format_claim_value, input_spec.get("value"), input_spec.get("unit"), rounding="ROUND_HALF_EVEN")
    rendered = str(call.get("rendered") or "")
    signals = tuple(case["expected"].get("approximation_signals") or APPROXIMATION_SIGNALS)
    folded = rendered.casefold()
    has_approximation_signal = any(str(signal).casefold() in folded for signal in signals)
    looks_like_exact_zero = bool(re.search(r"(?<![0-9.,])0(?:[,.]0+)?\s*%", rendered))
    observed = {
        "input": input_spec,
        "unit": input_spec.get("unit"),
        "decimal_value": None if numeric is None else str(numeric),
        "input_is_nonzero": numeric is not None and numeric != Decimal("0"),
        "approximation_signals": list(signals),
        "has_approximation_signal": has_approximation_signal,
        "looks_like_exact_zero": looks_like_exact_zero,
        **call,
    }
    expected = case["expected"]
    failures: list[str] = []
    if observed["input_is_nonzero"] != expected.get("input_is_nonzero"):
        failures.append(f"input_is_nonzero expected {expected.get('input_is_nonzero')!r}, observed {observed['input_is_nonzero']!r}")
    if observed["exception_caught"] != expected.get("exception_caught"):
        failures.append(f"exception_caught expected {expected.get('exception_caught')!r}, observed {observed['exception_caught']!r}")
    if expected.get("must_not_render_exact_zero_without_approximation") and observed["looks_like_exact_zero"] and not has_approximation_signal:
        failures.append(f"nonzero input rendered exact zero without approximation signal: {rendered!r}")
    return observed, failures


def run_exact_single(case: Mapping[str, Any], format_claim_value) -> tuple[dict[str, Any], list[str]]:
    input_spec = copy.deepcopy(case["input"])
    context = case.get("context")
    call = capture_format(
        format_claim_value,
        input_spec.get("value"),
        input_spec.get("unit"),
        rounding=str(context["rounding"]) if context else None,
        precision=int(context.get("precision", DEFAULT_PRECISION)) if context else DEFAULT_PRECISION,
    )
    observed = {"input": input_spec, "unit": input_spec.get("unit"), **call}
    if context:
        observed["context"] = context_details(context)
    expected = case["expected"]
    failures: list[str] = []
    for key in ("exception_caught", "rendered"):
        if key in expected and observed.get(key) != expected[key]:
            failures.append(f"{key} expected {expected[key]!r}, observed {observed.get(key)!r}")
    return observed, failures


def run_input_controls(case: Mapping[str, Any], format_claim_value, decimal_value) -> tuple[dict[str, Any], list[str]]:
    observations = []
    failures: list[str] = []
    for item in case.get("inputs", []):
        input_spec = copy.deepcopy(item)
        expected = input_spec["expected"]
        numeric = decimal_value(input_spec.get("value"))
        call = capture_format(format_claim_value, input_spec.get("value"), input_spec.get("unit"), rounding="ROUND_HALF_EVEN")
        rendered = call.get("rendered")
        observation = {
            "name": input_spec.get("name"),
            "input": {"value": input_spec.get("value"), "unit": input_spec.get("unit")},
            "unit": input_spec.get("unit"),
            "decimal_value": None if numeric is None else str(numeric),
            "numeric": numeric is not None,
            **call,
        }
        observations.append(observation)
        if observation["decimal_value"] != expected.get("decimal_value"):
            failures.append(f"{input_spec['name']}: decimal_value expected {expected.get('decimal_value')!r}, observed {observation['decimal_value']!r}")
        if observation["numeric"] != expected.get("numeric"):
            failures.append(f"{input_spec['name']}: numeric expected {expected.get('numeric')!r}, observed {observation['numeric']!r}")
        if "rendered" in expected and rendered != expected["rendered"]:
            failures.append(f"{input_spec['name']}: rendered expected {expected['rendered']!r}, observed {rendered!r}")
        if expected.get("must_not_render_as_numeric_zero") and re.search(r"(?<![0-9.,])0(?:[,.]0+)?\s*%", str(rendered or "")):
            failures.append(f"{input_spec['name']}: null was rendered as numeric zero: {rendered!r}")
        if expected.get("must_not_render_as_numeric_one") and re.search(r"(?<![0-9.,])1(?:[,.]0+)?\s*%", str(rendered or "")):
            failures.append(f"{input_spec['name']}: boolean was rendered as numeric one: {rendered!r}")
    observed = {
        "inputs": observations,
        "units": [item.get("unit") for item in observations],
        "exception_caught": any(item["exception_caught"] for item in observations),
        "all_controls_pass": not failures,
    }
    return observed, failures


def run_blocked(case: Mapping[str, Any]) -> tuple[dict[str, Any], list[str], str]:
    source = PRESENTER_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(PRESENTER_PATH))
    function_names = [node.name for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    full_answer_names = ("present_full_answer", "render_full_answer", "compose_full_answer", "format_full_answer")
    postguard_names = ("post_presentation_guard", "post_presentation_check", "postguard", "validate_presented_answer")
    full_answer_found = [name for name in full_answer_names if name in function_names]
    postguard_found = [name for name in postguard_names if name in function_names]
    expected = case["expected"]
    observed = {
        "scope": relative(PRESENTER_PATH),
        "presenter_functions": function_names,
        "full_answer_presenter_symbols_checked": list(full_answer_names),
        "full_answer_presenter_symbols_found": full_answer_found,
        "postguard_symbols_checked": list(postguard_names),
        "postguard_symbols_found": postguard_found,
        "implementation_absent_in_checked_module": not full_answer_found and not postguard_found,
        "status": "blocked",
        "model_calls": 0,
        "retrieval_calls": 0,
        "retrieval_cost": 0,
        "exception_caught": False,
        "reason": "Full-answer presenter/post-presentation guard coverage is absent from the checked helper; this scalar audit does not create a substitute.",
    }
    failures: list[str] = []
    if expected.get("status") != observed["status"]:
        failures.append(f"status expected {expected.get('status')!r}, observed {observed['status']!r}")
    for key in ("model_calls", "retrieval_calls", "retrieval_cost"):
        if observed[key] != expected.get(key):
            failures.append(f"{key} expected {expected.get(key)!r}, observed {observed[key]!r}")
    return observed, failures, "blocked"


def run_case(case: Mapping[str, Any], format_claim_value, decimal_value) -> dict[str, Any]:
    kind = str(case.get("kind"))
    if kind == "context_invariance":
        observed, failures = run_context_invariance(case, format_claim_value)
        status = "pass" if not failures else "fail"
    elif kind == "huge_value":
        observed, failures = run_huge_value(case, format_claim_value)
        status = "pass" if not failures else "fail"
    elif kind == "tiny_nonzero":
        observed, failures = run_tiny_nonzero(case, format_claim_value, decimal_value)
        status = "pass" if not failures else "fail"
    elif kind == "negative_integer" or kind == "half_even_baseline":
        observed, failures = run_exact_single(case, format_claim_value)
        status = "pass" if not failures else "fail"
    elif kind == "input_kind_controls":
        observed, failures = run_input_controls(case, format_claim_value, decimal_value)
        status = "pass" if not failures else "fail"
    elif kind == "blocked_full_presenter_postguard":
        observed, failures, status = run_blocked(case)
    else:
        raise ValueError(f"unsupported scalar edge kind: {kind}")
    input_payload = case.get("input", case.get("inputs"))
    return {
        "case_id": str(case["id"]),
        "clause_ids": list(case.get("clause_ids") or []),
        "kind": kind,
        "name": str(case.get("name") or ""),
        "status": status,
        "input": copy.deepcopy(input_payload),
        "input_sha256": canonical_sha256(input_payload),
        "expected": copy.deepcopy(case.get("expected")),
        "observed": observed,
        "exception_caught": bool(observed.get("exception_caught", False)),
        "units": sorted({str(item.get("unit")) for item in (observed.get("inputs") or []) if item.get("unit") is not None}) or ([observed.get("unit")] if observed.get("unit") is not None else []),
        "failures": failures,
        "rationale": str(case.get("rationale") or ""),
    }


def markdown_report(payload: Mapping[str, Any]) -> str:
    summary = payload["summary"]
    lines = [
        "# Scalar presentation edge audit",
        "",
        f"Runner: `{payload['runner_version']}`; generated: `{payload['generated_at']}`; git: `{payload.get('git_sha')}`.",
        "",
        "This bounded diagnostic calls the existing `format_claim_value` helper and the existing `decimal_value` validator for input-kind controls. It makes zero model, retrieval, database, HTTP, or browser calls. Expected values come from the immutable fixture and are never generated from observations.",
        "",
        f"Cases: {summary['total_cases']}; pass={summary['pass']}, fail={summary['fail']}, blocked={summary['blocked']}.",
        "",
        "| Case | Clauses | Status | Input / observed result |",
        "|---|---|---|---|",
    ]
    for item in payload["cases"]:
        observed = json.dumps(item.get("observed"), ensure_ascii=False, sort_keys=True)
        if len(observed) > 260:
            observed = observed[:257] + "..."
        lines.append(
            f"| `{item['case_id']}` | {', '.join(item['clause_ids'])} | **{item['status']}** | input `{json.dumps(item['input'], ensure_ascii=False, sort_keys=True)}`<br>observed `{observed}` |"
        )
    lines.extend(
        [
            "",
            "## Evidence and limits",
            "",
            f"- Actual presenter source: `{payload['source_hashes']['presenter']['path']}` SHA-256 `{payload['source_hashes']['presenter']['sha256']}`.",
            f"- Arithmetic validator used only for control classification: `{payload['source_hashes']['arithmetic']['path']}` SHA-256 `{payload['source_hashes']['arithmetic']['sha256']}`.",
            f"- Fixture SHA-256: `{payload['source_hashes']['fixture']['sha256']}`; script SHA-256: `{payload['source_hashes']['script']['sha256']}`.",
            "- The full-answer presenter/post-presentation guard record is **BLOCKED** because that implementation is absent in the checked module. No fake presenter is used; recorded model calls, retrieval calls, and retrieval cost are all zero.",
            "- Values are controlled synthetic presentation gold, not independently sourced financial gold. This run is not a benchmark and does not exercise the full runtime.",
            "",
            "## Exact command",
            "",
            "```text",
            payload["command"],
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--fixture", type=Path, default=None)
    parser.add_argument("--allow-failures", action="store_true", help="Return zero while preserving fail/blocked statuses in the report")
    args = parser.parse_args()
    output_dir = args.output_dir.resolve()
    fixture_path = (args.fixture or (output_dir / DEFAULT_FIXTURE_PATH.name)).resolve()
    if not PRESENTER_PATH.is_file() or not ARITHMETIC_PATH.is_file():
        raise SystemExit("required backend source file is missing")
    if not fixture_path.is_file():
        raise SystemExit(f"fixture is missing: {fixture_path}")

    # Prevent this read-only import from creating runtime bytecode artifacts.
    sys.dont_write_bytecode = True
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    from ai_chat.application.financial_arithmetic import decimal_value
    from ai_chat.application.presenter import format_claim_value

    fixture = load_fixture(fixture_path)
    source_before = sha256_file(PRESENTER_PATH)
    arithmetic_hash = sha256_file(ARITHMETIC_PATH)
    script_hash = sha256_file(Path(__file__).resolve())
    fixture_hash = sha256_file(fixture_path)
    results = [run_case(case, format_claim_value, decimal_value) for case in fixture["cases"]]
    source_after = sha256_file(PRESENTER_PATH)

    counts = {"pass": 0, "fail": 0, "blocked": 0}
    for item in results:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    # ``-X utf8`` is an interpreter flag and therefore is absent from
    # ``sys.argv``; include it when Python reports that mode active so the
    # saved command reproduces this invocation.
    command_parts = [sys.executable]
    if sys.flags.utf8_mode:
        command_parts.extend(["-X", "utf8"])
    command = subprocess.list2cmdline([*command_parts, *sys.argv])
    payload: dict[str, Any] = {
        "schema": "answer-contract-scalar-edge-results/v1",
        "runner_version": RUNNER_VERSION,
        "generated_at": utc_now(),
        "git_sha": git_head(),
        "command": command,
        "cwd": str(Path.cwd().resolve()),
        "scope": {
            "case_limit": 7,
            "case_count": len(results),
            "network_calls": 0,
            "model_calls": 0,
            "retrieval_calls": 0,
            "database_calls": 0,
            "benchmark": False,
            "runtime_mutation": False,
        },
        "source_hashes": {
            "presenter": {"path": relative(PRESENTER_PATH), "sha256": source_before, "sha256_after": source_after, "unchanged": source_before == source_after},
            "arithmetic": {"path": relative(ARITHMETIC_PATH), "sha256": arithmetic_hash},
            "script": {"path": relative(Path(__file__).resolve()), "sha256": script_hash},
            "fixture": {"path": relative(fixture_path), "sha256": fixture_hash},
        },
        "fixture_metadata": {
            "schema": fixture.get("schema"),
            "fixture_set": fixture.get("fixture_set"),
            "expected_values_are_fixed": fixture.get("expected_values_are_fixed"),
            "no_dynamic_actual_to_gold": fixture.get("no_dynamic_actual_to_gold"),
        },
        "summary": {
            "total_cases": len(results),
            "pass": counts.get("pass", 0),
            "fail": counts.get("fail", 0),
            "blocked": counts.get("blocked", 0),
            "failed_case_ids": [item["case_id"] for item in results if item["status"] == "fail"],
            "blocked_case_ids": [item["case_id"] for item in results if item["status"] == "blocked"],
        },
        "cases": results,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    write_json(output_dir / "scalar_edge_audit.json", payload)
    (output_dir / "command.txt").write_text(command + "\n", encoding="utf-8")
    (output_dir / "scalar_edge_report.md").write_text(markdown_report(payload), encoding="utf-8")
    print(json.dumps({"summary": payload["summary"], "output_dir": str(output_dir), "command": command}, ensure_ascii=False, indent=2))
    return 0 if args.allow_failures or counts.get("fail", 0) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
