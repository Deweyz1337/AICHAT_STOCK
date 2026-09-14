"""Write bounded evidence for the saved answer-output contract audit.

This runner is deliberately diagnostic.  It reads the already-recorded baseline,
Markdown documents, six live JSON artifacts, deep traces, and the independently
reviewed SSI PDF.  It does not start a server, call a model, make HTTP requests,
touch the database, or change runtime/frontend/schema/Trading Agent files.

The runtime inventory is the same narrow inventory captured by
``output/answer_contract_audit_20260913/baseline.json``: Python files under
``backend`` (including ``aiagents`` and ``vendor/tradingagents``), TypeScript
source files under ``frontend/src``, the v2 chat contracts, and the ten
non-Python paths that were present in that baseline.  Package metadata, tests,
configuration outside that manifest, and other contract families are reported
as outside scope rather than silently treated as unchanged.

Example::

    .venv/Scripts/python.exe -X utf8 scripts/audit_output_contract_evidence.py \
        --output-dir output/answer_contract_audit_20260913/evidence_final
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]
AUDIT_DIR = ROOT / "output" / "answer_contract_audit_20260913"
DEFAULT_OUTPUT_DIR = AUDIT_DIR / "evidence_final"
DEFAULT_BASELINE = AUDIT_DIR / "baseline.json"
DEFAULT_LIVE_DIR = AUDIT_DIR / "live"
DEFAULT_TRACE_DIR = AUDIT_DIR / "live_traces"
DEFAULT_TRACE_MANIFEST = AUDIT_DIR / "live_trace_manifest.json"
DEFAULT_PROFILE = AUDIT_DIR / "runtime_profile_reconciled.json"
DEFAULT_SOURCE_PROFILE = ROOT / "output" / "general_refinement_20260913" / "traces_guard" / "profile.json"
SSI_PDF = ROOT / "output" / "ssi_margin_20260912" / "SSI_2025_exchange_copy.pdf"
SSI_PROVENANCE = ROOT / "output" / "ssi_margin_20260912" / "SSI_2025_exchange_copy.pdf.provenance.json"
SSI_PAGE_IMAGE = AUDIT_DIR / "ssi_source_page50.png"

LIVE_CASE_IDS = ("Q001", "Q002", "Q003", "Q004", "Q005", "Q006")
LIVE_TURN_IDS = {
    "Q001": "14853926-e2b0-4ea5-ba27-75de623b945c",
    "Q002": "b9d64160-cd6e-4f00-83bc-9345312024bd",
    "Q003": "0512ce7f-694e-4130-a73f-b9be0ddd78b3",
    "Q004": "03634956-0aa4-4161-b52c-f53c9b6c57d5",
    "Q005": "4ace7e1b-29d4-4265-be7b-18eee2ea8bad",
    "Q006": "91ee64b7-08bf-42fe-aef5-fbe1f5786591",
}

DOC_PATHS = (
    ROOT / "docs" / "CHAT_ANSWER_OUTPUT_CONTRACT.md",
    ROOT / "docs" / "CHAT_ANSWER_OUTPUT_EXAMPLES.md",
    ROOT / "docs" / "CHAT_ANSWER_ACCEPTANCE.md",
    ROOT / "docs" / "CHAT_SYSTEM_EVAL.md",
)

TRACE_METHODS = (
    "OpenAICompatibleSemanticPlanner.plan",
    "DeterministicExecutor.execute",
    "ChatTurnRepository.publish",
)

INLINE_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)\n]+)\)")
REFERENCE_LINK_RE = re.compile(r"^\s*\[[^\]]+\]:\s*(\S+)")
HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*$")
MALFORMED_HEADING_RE = re.compile(r"^\s*#{1,6}\S")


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
    if isinstance(value, Mapping):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (tuple, list, set, frozenset)):
        return [json_safe(item) for item in value]
    return value


def load_json(path: Path) -> Any:
    if not path.is_file():
        raise FileNotFoundError(path)
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(json_safe(payload), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def relative(path: Path) -> str:
    return path.resolve().relative_to(ROOT.resolve()).as_posix()


def safe_regular_file(path: Path) -> bool:
    """Return true only for a regular, non-symlink file inside this workspace."""

    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError):
        return False
    try:
        resolved.relative_to(ROOT.resolve())
    except ValueError:
        return False
    return path.is_file() and not path.is_symlink()


def git_value(*args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip()


def normalized_baseline(payload: Mapping[str, Any]) -> dict[str, str]:
    raw = payload.get("runtime_hashes")
    if not isinstance(raw, Mapping):
        raise ValueError("baseline.json has no runtime_hashes mapping")
    result: dict[str, str] = {}
    for path, digest in raw.items():
        normalized = str(path).replace("\\", "/")
        if not normalized or Path(normalized).is_absolute() or ".." in Path(normalized).parts:
            raise ValueError(f"unsafe baseline path: {path!r}")
        result[normalized] = str(digest)
    return result


def enumerate_runtime_paths(baseline: Mapping[str, str]) -> tuple[set[str], dict[str, Any]]:
    """Recreate the captured runtime scope and preserve baseline non-code paths."""

    current: set[str] = set()
    skipped_symlinks: list[str] = []
    outside_candidates: list[str] = []
    root_resolved = ROOT.resolve()

    def add_tree(tree: Path, suffixes: set[str]) -> None:
        if not tree.is_dir():
            return
        for candidate in tree.rglob("*"):
            try:
                path_rel = candidate.relative_to(ROOT).as_posix()
            except ValueError:
                outside_candidates.append(str(candidate))
                continue
            if candidate.is_symlink():
                skipped_symlinks.append(path_rel)
                continue
            if candidate.is_file() and candidate.suffix.lower() in suffixes:
                if safe_regular_file(candidate):
                    current.add(path_rel)

    # The baseline captured every backend Python module, including vendored
    # Trading Agent modules, and every source TS/TSX/Python file.
    add_tree(ROOT / "backend", {".py"})
    add_tree(ROOT / "frontend" / "src", {".ts", ".tsx", ".py"})
    add_tree(ROOT / "contracts" / "ai_chat" / "v2", {".json", ".yaml", ".yml"})

    # Ten baseline files are runtime-adjacent JSON/YAML assets outside those
    # extension roots. Keep them in the comparison without broadening scope to
    # all data, package metadata, or other contract families.
    auto_paths = set(current)
    baseline_extras = sorted(set(baseline) - auto_paths)
    missing_extra_candidates: list[str] = []
    for path_rel in baseline_extras:
        candidate = ROOT / Path(path_rel)
        if safe_regular_file(candidate):
            current.add(path_rel)
        else:
            missing_extra_candidates.append(path_rel)

    # Only consider current paths inside the same explicit roots. A new Python
    # or frontend source file is therefore visible; unrelated files remain
    # outside the captured manifest and are called out as a limitation.
    policy = {
        "backend_python_recursive": "backend/**/*.py, regular files only, including backend/aiagents and backend/vendor/tradingagents",
        "frontend_source": "frontend/src/**/*.{ts,tsx,py}, regular files only",
        "chat_contracts": "contracts/ai_chat/v2/*.{json,yaml,yml}, regular files only",
        "baseline_extra_files": baseline_extras,
        "root": str(root_resolved),
        "symlinks_skipped": sorted(set(skipped_symlinks)),
        "outside_root_candidates_skipped": sorted(set(outside_candidates)),
        "missing_baseline_extra_candidates": missing_extra_candidates,
    }
    return current, policy


def deterministic_hash_manifest(hashes: Mapping[str, str]) -> str:
    text = "".join(f"{path}\t{hashes[path]}\n" for path in sorted(hashes))
    return sha256_bytes(text.encode("utf-8"))


def build_integrity(baseline_path: Path) -> dict[str, Any]:
    baseline_payload = load_json(baseline_path)
    baseline = normalized_baseline(baseline_payload)
    current_paths, policy = enumerate_runtime_paths(baseline)
    current: dict[str, str] = {}
    unreadable: list[dict[str, str]] = []
    for path_rel in sorted(current_paths):
        candidate = ROOT / Path(path_rel)
        if not safe_regular_file(candidate):
            unreadable.append({"path": path_rel, "reason": "not a safe regular file at hash time"})
            continue
        try:
            current[path_rel] = sha256_file(candidate)
        except OSError as exc:
            unreadable.append({"path": path_rel, "reason": f"{type(exc).__name__}: {exc}"})

    changed = [
        {
            "path": path,
            "baseline_sha256": baseline[path],
            "current_sha256": current.get(path),
        }
        for path in sorted(set(baseline) & set(current))
        if baseline[path] != current[path]
    ]
    missing = sorted(set(baseline) - set(current))
    new = sorted(set(current) - set(baseline))

    def subset(prefix: str) -> dict[str, Any]:
        b_paths = {path for path in baseline if path.startswith(prefix)}
        c_paths = {path for path in current if path.startswith(prefix)}
        return {
            "baseline_count": len(b_paths),
            "current_count": len(c_paths),
            "unchanged_count": sum(1 for path in b_paths & c_paths if baseline[path] == current[path]),
            "changed_count": sum(1 for path in b_paths & c_paths if baseline[path] != current[path]),
            "missing_count": len(b_paths - c_paths),
            "new_count": len(c_paths - b_paths),
            "changed_paths": [item for item in changed if item["path"].startswith(prefix)],
            "missing_paths": sorted(b_paths - c_paths),
            "new_paths": sorted(c_paths - b_paths),
        }

    status = git_value("status", "--short") or ""
    return {
        "schema": "answer-contract-audit-integrity/v1",
        "generated_at": utc_now(),
        "baseline": {
            "path": relative(baseline_path),
            "sha256": sha256_file(baseline_path),
            "captured_at": baseline_payload.get("captured_at"),
            "branch": baseline_payload.get("branch"),
            "head": baseline_payload.get("head"),
            "runtime_file_count": len(baseline),
            "runtime_hash_manifest_sha256": deterministic_hash_manifest(baseline),
        },
        "measurement": {
            "head": git_value("rev-parse", "HEAD"),
            "branch": git_value("branch", "--show-current"),
            "runtime_file_count": len(current),
            "runtime_hash_manifest_sha256": deterministic_hash_manifest(current),
            "hash_algorithm": "sha256 over raw file bytes",
            "enumeration_policy": policy,
            "unreadable_paths": unreadable,
        },
        "comparison": {
            "baseline_count": len(baseline),
            "current_count": len(current),
            "unchanged_count": len(baseline) - len(changed) - len(missing),
            "changed_count": len(changed),
            "missing_count": len(missing),
            "new_count": len(new),
            "changed_paths": changed,
            "missing_paths": missing,
            "new_paths": new,
            "all_captured_paths_present_and_unchanged": not changed and not missing and not unreadable,
        },
        "scopes": {
            "backend/": subset("backend/"),
            "backend/aiagents/": subset("backend/aiagents/"),
            "backend/vendor/tradingagents/": subset("backend/vendor/tradingagents/"),
            "frontend/src/": subset("frontend/src/"),
            "contracts/ai_chat/v2/": subset("contracts/ai_chat/v2/"),
        },
        "dirty_tree_observation": {
            "status_read_before_evidence_writes": True,
            "status_line_count": len(status.splitlines()),
            "status_short_sha256": sha256_bytes(status.encode("utf-8")),
            "write_scope": "This runner writes only evidence_final/*.json; existing dirty files are read and not reverted or normalized.",
        },
        "outside_manifest_not_checked": [
            "frontend package metadata, lockfiles, build/test configuration, and tests outside frontend/src",
            "backend non-Python assets except the ten baseline extra files listed by enumeration_policy",
            "contracts outside contracts/ai_chat/v2",
            "docs and generated output artifacts except those explicitly read by the other evidence sections",
        ],
        "limitations": [
            "A zero result applies only to the 830 paths captured in baseline.json and the explicit recreation policy; it does not certify package/config/docs or other contract files.",
            "No runtime, frontend, schema, database, index, model, service topology, or Trading Agent file was modified by this runner.",
        ],
    }


def heading_slug(text: str) -> str:
    """Best-effort GFM slug, retained only as an informational check."""

    value = unicodedata.normalize("NFKC", text).strip().lower()
    value = re.sub(r"[^\w\- ]", "", value, flags=re.UNICODE)
    return re.sub(r"[\s\-]+", "-", value).strip("-")


def parse_link_target(raw: str) -> str:
    target = raw.strip()
    if target.startswith("<") and ">" in target:
        target = target[1 : target.index(">")]
    else:
        target = target.split()[0] if target else ""
    return target


def inspect_markdown(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"path": relative(path), "exists": False, "error": "missing"}
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    headings: list[dict[str, Any]] = []
    malformed_headings: list[dict[str, Any]] = []
    links: list[dict[str, Any]] = []
    fenced = False
    fence_marker: str | None = None
    for line_number, line in enumerate(lines, 1):
        fence = re.match(r"^\s*(`{3,}|~{3,})", line)
        if fence:
            marker = fence.group(1)[0]
            if not fenced:
                fenced = True
                fence_marker = marker
            elif marker == fence_marker:
                fenced = False
                fence_marker = None
            continue
        if fenced:
            continue

        heading_match = HEADING_RE.match(line)
        if heading_match:
            heading_text = re.sub(r"[ \t]+#+[ \t]*$", "", heading_match.group(2)).strip()
            headings.append(
                {
                    "line": line_number,
                    "level": len(heading_match.group(1)),
                    "text": heading_text,
                    "slug": heading_slug(heading_text),
                }
            )
        elif MALFORMED_HEADING_RE.match(line):
            malformed_headings.append({"line": line_number, "text": line})

        for match in INLINE_LINK_RE.finditer(line):
            links.append({"line": line_number, "kind": "inline", "raw_target": match.group(1)})
        reference_match = REFERENCE_LINK_RE.match(line)
        if reference_match:
            links.append({"line": line_number, "kind": "reference_definition", "raw_target": reference_match.group(1)})

    root_resolved = ROOT.resolve()
    local_targets: list[dict[str, Any]] = []
    external_targets: list[dict[str, Any]] = []
    unsafe_targets: list[dict[str, Any]] = []
    for link in links:
        target = parse_link_target(str(link["raw_target"]))
        link_item = {"line": link["line"], "kind": link["kind"], "target": target}
        if not target:
            link_item.update({"classification": "empty", "exists": False})
            local_targets.append(link_item)
            continue
        if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", target) and not target.startswith("./"):
            external_targets.append({**link_item, "classification": "external"})
            continue
        file_part, separator, fragment = target.partition("#")
        candidate = (path.parent / Path(unquote(file_part))).resolve() if file_part else path.resolve()
        item = {
            **link_item,
            "classification": "local",
            "file_target": file_part or path.name,
            "fragment": fragment if separator else None,
            "resolved_path": str(candidate),
            "resolved_relative_path": None,
            "exists": False,
            "fragment_check": "not_applicable" if not separator else "informational_only",
        }
        try:
            item["resolved_relative_path"] = candidate.relative_to(root_resolved).as_posix()
        except ValueError:
            item["classification"] = "unsafe"
            unsafe_targets.append(item)
            continue
        item["exists"] = candidate.is_file()
        if separator and item["exists"]:
            # Keep the file target authoritative. Fragment slug verification is
            # informational because renderers can differ on Vietnamese Unicode
            # slugging; this audit has no fragment links in the four documents.
            item["fragment_check"] = "target_file_verified; heading_slug_not_asserted"
        local_targets.append(item)

    heading_counter = Counter(item["text"] for item in headings)
    duplicate_headings = {
        text_value: count for text_value, count in sorted(heading_counter.items()) if count > 1
    }
    heading_levels = [item["level"] for item in headings]
    jumps = [
        {
            "from_line": headings[index - 1]["line"],
            "from_level": headings[index - 1]["level"],
            "to_line": headings[index]["line"],
            "to_level": headings[index]["level"],
        }
        for index in range(1, len(headings))
        if headings[index]["level"] > headings[index - 1]["level"] + 1
    ]
    broken = [item for item in local_targets if not item.get("exists")]
    return {
        "path": relative(path),
        "exists": True,
        "sha256": sha256_file(path),
        "utf8_bytes": len(text.encode("utf-8")),
        "line_count": len(lines),
        "headings": {
            "count": len(headings),
            "level_counts": dict(sorted(Counter(heading_levels).items())),
            "first": headings[0] if headings else None,
            "last": headings[-1] if headings else None,
            "duplicate_text": duplicate_headings,
            "malformed": malformed_headings,
            "level_jumps": jumps,
            "all_checks_pass": bool(headings) and not duplicate_headings and not malformed_headings and not jumps,
        },
        "links": {
            "total": len(links),
            "local_total": len(local_targets),
            "external_total": len(external_targets),
            "unsafe_total": len(unsafe_targets),
            "resolved_local": sum(1 for item in local_targets if item.get("exists")),
            "broken_local": len(broken),
            "targets": local_targets,
            "external": external_targets,
            "unsafe": unsafe_targets,
            "broken_targets": broken,
            "all_target_files_exist": not broken and not unsafe_targets,
        },
    }


def inspect_markdown_docs() -> dict[str, Any]:
    docs = [inspect_markdown(path) for path in DOC_PATHS]
    return {
        "schema": "answer-contract-markdown-evidence/v1",
        "generated_at": utc_now(),
        "documents": docs,
        "document_count": len(docs),
        "all_documents_present": all(item.get("exists") for item in docs),
        "all_headings_valid": all(item.get("headings", {}).get("all_checks_pass") for item in docs),
        "all_local_target_files_exist": all(item.get("links", {}).get("all_target_files_exist") for item in docs),
        "report_status_note": "BAO_CAO_AUDIT.md may still be receiving parent-agent sections; report completeness is intentionally not asserted here. Rerun this evidence runner after the parent report is final if a report snapshot is needed.",
        "limitations": [
            "The check verifies local target files and records fragments as informational; it does not depend on a renderer-specific Vietnamese anchor slug.",
            "Only the four named contract documents are checked; this is not a repository-wide Markdown lint.",
        ],
    }


def parse_sse(raw: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    current: dict[str, Any] = {}
    for line in raw.splitlines():
        if line.startswith("event:"):
            current["event"] = line[6:].strip()
        elif line.startswith("data:"):
            value = line[5:].strip()
            try:
                current["data"] = json.loads(value)
            except json.JSONDecodeError:
                current["data_parse_error"] = value
        elif not line.strip() and current:
            events.append(current)
            current = {}
    if current:
        events.append(current)
    return events


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def nearest_rank(values: list[float], percentile: float) -> dict[str, Any]:
    ordered = sorted(values)
    rank = max(1, math.ceil((percentile / 100.0) * len(ordered)))
    return {
        "percentile": percentile,
        "method": "nearest-rank",
        "rank_formula": "ceil(p/100 * n), one-based rank",
        "n": len(ordered),
        "rank": rank,
        "value_ms": ordered[rank - 1] if ordered else None,
        "ordered_values_ms": ordered,
    }


def trace_evidence(path: Path, case_id: str, trace_manifest: Mapping[str, Any] | None, snapshot: Mapping[str, Any]) -> dict[str, Any]:
    calls: dict[str, dict[str, Any]] = {}
    returns: dict[str, dict[str, Any]] = {}
    call_lines: dict[str, int] = {}
    return_lines: dict[str, int] = {}
    method_returns: dict[str, list[dict[str, Any]]] = {method: [] for method in TRACE_METHODS}
    sql_parent_ids: list[str | None] = []
    invalid_json_lines: list[int] = []
    timestamp_errors: list[int] = []
    line_count = 0
    event_counts: Counter[str] = Counter()
    duplicate_call_ids: list[str] = []

    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            line_count = line_number
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                invalid_json_lines.append(line_number)
                continue
            event = str(item.get("event") or "")
            event_counts[event] += 1
            if event == "call":
                call_id = str(item.get("call_id") or "")
                if call_id in calls:
                    duplicate_call_ids.append(call_id)
                calls[call_id] = item
                call_lines[call_id] = line_number
                try:
                    datetime.fromisoformat(str(item.get("at_utc")).replace("Z", "+00:00"))
                except (TypeError, ValueError):
                    timestamp_errors.append(line_number)
            elif event == "return":
                call_id = str(item.get("call_id") or "")
                returns[call_id] = item
                return_lines[call_id] = line_number
                method = str(item.get("method") or "")
                if method in method_returns:
                    method_returns[method].append(item)
                try:
                    datetime.fromisoformat(str(item.get("at_utc")).replace("Z", "+00:00"))
                except (TypeError, ValueError):
                    timestamp_errors.append(line_number)
            elif event == "sql":
                sql_parent_ids.append(item.get("parent_call_id"))

    unmatched_calls = sorted(set(calls) - set(returns))
    unmatched_returns = sorted(set(returns) - set(calls))
    bad_parent_ids = sorted(
        {
            str(item.get("parent_call_id"))
            for item in list(calls.values()) + list(returns.values())
            if item.get("parent_call_id") is not None and str(item.get("parent_call_id")) not in calls
        }
        | {
            str(parent)
            for parent in sql_parent_ids
            if parent is not None and str(parent) not in calls
        }
    )
    ordering_errors = sorted(
        call_id for call_id in set(calls) & set(returns) if call_lines[call_id] >= return_lines[call_id]
    )
    manifest_match = None
    manifest_item: Mapping[str, Any] | None = None
    if trace_manifest:
        manifest_item = trace_manifest.get(case_id) if isinstance(trace_manifest, Mapping) else None
        if isinstance(manifest_item, Mapping):
            expected_hash = manifest_item.get("destination_sha256")
            manifest_match = expected_hash == sha256_file(path)

    snapshot_turn = str(snapshot.get("turn_id") or "")
    expected_turn = LIVE_TURN_IDS.get(case_id)
    planner_returns = method_returns["OpenAICompatibleSemanticPlanner.plan"]
    planner_metadata = (snapshot.get("answer") or {}).get("routing", {}).get("semantic_planner", {})
    planner_trace_usage = []
    for item in planner_returns:
        result = item.get("result") or {}
        planner_trace_usage.append(
            {
                "elapsed_ms": item.get("elapsed_ms"),
                "provider": result.get("provider") if isinstance(result, Mapping) else None,
                "model": result.get("model") if isinstance(result, Mapping) else None,
                "usage": result.get("usage") if isinstance(result, Mapping) else None,
                "diagnostics": result.get("diagnostics") if isinstance(result, Mapping) else None,
            }
        )
    balanced = not invalid_json_lines and not duplicate_call_ids and not unmatched_calls and not unmatched_returns and not bad_parent_ids and not ordering_errors
    trace_shape_reliable = balanced and not timestamp_errors and bool(planner_returns) and manifest_match is not False
    return {
        "path": relative(path),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "case_id": case_id,
        "turn_id": snapshot_turn,
        "expected_turn_id": expected_turn,
        "turn_id_matches_case": snapshot_turn == expected_turn,
        "line_count": line_count,
        "event_counts": dict(sorted(event_counts.items())),
        "call_count": len(calls),
        "return_count": len(returns),
        "sql_event_count": event_counts.get("sql", 0),
        "sql_elapsed_ms_sum": None,
        "json_lines_valid": not invalid_json_lines,
        "invalid_json_lines": invalid_json_lines,
        "duplicate_call_ids": duplicate_call_ids,
        "unmatched_call_ids": unmatched_calls,
        "unmatched_return_ids": unmatched_returns,
        "bad_parent_ids": bad_parent_ids,
        "call_return_ordering_errors": ordering_errors,
        "timestamp_errors": timestamp_errors,
        "balanced_call_return_tree": balanced,
        "trace_manifest_hash_match": manifest_match,
        "planner_returns": planner_trace_usage,
        "selected_method_return_ms": {
            method: [item.get("elapsed_ms") for item in items]
            for method, items in method_returns.items()
        },
        "planner_metadata_matches_trace": bool(planner_returns)
        and all(
            (item.get("usage") == planner_metadata.get("usage"))
            and (item.get("provider") == planner_metadata.get("provider"))
            and (item.get("model") == planner_metadata.get("model"))
            for item in planner_trace_usage
        ),
        "reliable_for_stage_metrics": trace_shape_reliable,
        "trace_scope_note": "Deep trace starts at service lifecycle calls; selected return timings are nested diagnostics and must not be added to serial elapsed_ms.",
    }


def build_measurements(live_dir: Path, trace_dir: Path, trace_manifest_path: Path, profile_path: Path, source_profile_path: Path) -> dict[str, Any]:
    rows: dict[str, Mapping[str, Any]] = {}
    artifacts: list[dict[str, Any]] = []
    for case_id in LIVE_CASE_IDS:
        path = live_dir / f"{case_id}.json"
        payload = load_json(path)
        if not isinstance(payload, Mapping):
            raise ValueError(f"{path} is not an object")
        rows[case_id] = payload
        artifacts.append(
            {
                "case_id": case_id,
                "path": relative(path),
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
            }
        )

    trace_manifest = load_json(trace_manifest_path) if trace_manifest_path.is_file() else None
    per_case: list[dict[str, Any]] = []
    elapsed: list[float] = []
    provider_attempts_total = 0
    total_input_tokens = 0
    total_output_tokens = 0
    provider_rows: list[dict[str, Any]] = []
    education_statuses: Counter[str] = Counter()
    education_display_source: Counter[str] = Counter()
    trace_rows: list[dict[str, Any]] = []
    for case_id in LIVE_CASE_IDS:
        row = rows[case_id]
        snapshot = row.get("snapshot") or {}
        snapshot_body = snapshot.get("body") or {}
        answer = snapshot_body.get("answer") or {}
        answer_text = str(answer.get("text") or "")
        raw_snapshot = str(snapshot.get("raw_body") or "")
        raw_events = str((row.get("events") or {}).get("raw_body") or "")
        sse_events = parse_sse(raw_events)
        token_text = "".join(
            str((event.get("data") or {}).get("text") or (event.get("data") or {}).get("token") or "")
            for event in sse_events
            if event.get("event") == "token"
        )
        routing = answer.get("routing") or {}
        planner = routing.get("semantic_planner") or {}
        usage = planner.get("usage") or {}
        attempts = ((planner.get("diagnostics") or {}).get("provider_attempts") or [])
        provider_attempts_total += len(attempts)
        total_input_tokens += int(usage.get("input_tokens") or 0)
        total_output_tokens += int(usage.get("output_tokens") or 0)
        provider_rows.append(
            {
                "case_id": case_id,
                "called": planner.get("called"),
                "provider": planner.get("provider"),
                "model": planner.get("model"),
                "mode": planner.get("mode"),
                "status": planner.get("status"),
                "usage": {
                    "input_tokens": usage.get("input_tokens"),
                    "output_tokens": usage.get("output_tokens"),
                },
                "provider_attempt_count": len(attempts),
                "provider_attempts": attempts,
            }
        )
        for evidence in snapshot_body.get("evidence") or []:
            if not isinstance(evidence, Mapping) or evidence.get("source_type") != "curated_education":
                continue
            metadata = evidence.get("metadata") or {}
            education_statuses[str(metadata.get("review_status") or "missing")] += 1
            education_display_source[str(metadata.get("display_source"))] += 1

        elapsed_ms = row.get("elapsed_ms")
        if not isinstance(elapsed_ms, (int, float)):
            raise ValueError(f"{case_id} has no numeric serial elapsed_ms")
        elapsed.append(float(elapsed_ms))
        trace_path = trace_dir / f"{case_id}__{LIVE_TURN_IDS[case_id]}.jsonl"
        trace_item = trace_evidence(trace_path, case_id, trace_manifest, snapshot_body)
        trace_rows.append(trace_item)
        per_case.append(
            {
                "case_id": case_id,
                "question": row.get("question"),
                "turn_id": row.get("turn_id"),
                "conversation_id": snapshot_body.get("conversation_id"),
                "execution": row.get("execution"),
                "snapshot_http_status": snapshot.get("http_status"),
                "snapshot_status": snapshot_body.get("status"),
                "snapshot_sequence": snapshot_body.get("sequence"),
                "state": answer.get("state"),
                "degradation": answer.get("degradation"),
                "capability_id": answer.get("capability_id"),
                "attempted_routes": routing.get("attempted_routes"),
                "elapsed_ms": elapsed_ms,
                "final_text_utf8_bytes": len(answer_text.encode("utf-8")),
                "final_text_sha256": sha256_bytes(answer_text.encode("utf-8")),
                "final_payload_utf8_bytes": len(raw_snapshot.encode("utf-8")),
                "final_payload_sha256": sha256_bytes(raw_snapshot.encode("utf-8")),
                "final_payload_definition": "UTF-8 bytes of the saved snapshot.raw_body wire payload string",
                "final_payload_canonical_utf8_bytes": len(canonical_json_bytes(snapshot_body)),
                "final_answer_payload_canonical_utf8_bytes": len(canonical_json_bytes(answer)),
                "event_stream_utf8_bytes": len(raw_events.encode("utf-8")),
                "event_token_text_utf8_bytes": len(token_text.encode("utf-8")),
                "event_token_text_equals_snapshot_text": token_text == answer_text,
                "event_count": len(sse_events),
                "terminal_event": next((event.get("event") for event in reversed(sse_events) if event.get("event") in {"done", "error"}), None),
            }
        )

    ordered_elapsed = sorted(elapsed)
    serial_rank = {"n": len(elapsed), "order": [item["case_id"] for item in per_case]}
    profile = load_json(profile_path) if profile_path.is_file() else {}
    source_profile = load_json(source_profile_path) if source_profile_path.is_file() else {}
    source_profile_inner = source_profile.get("profile") if isinstance(source_profile, Mapping) else {}
    profile_reference = {
        "reconciled_path": relative(profile_path) if profile_path.is_file() else relative(profile_path),
        "reconciled_sha256": sha256_file(profile_path) if profile_path.is_file() else None,
        "source_path": relative(source_profile_path),
        "source_sha256": sha256_file(source_profile_path) if source_profile_path.is_file() else None,
        "settings_module": (profile or {}).get("settings_module") or (source_profile_inner or {}).get("settings_module"),
        "settings": (profile or {}).get("settings") or (source_profile_inner or {}).get("settings") or {},
        "processes": (profile or {}).get("processes") or (source_profile_inner or {}).get("processes") or [],
        "checked_count": (profile or {}).get("checked_count"),
        "matched_count": (profile or {}).get("matched_count"),
        "mismatch_count": len((profile or {}).get("mismatches") or {}),
        "unresolved_module_count": len((profile or {}).get("unresolved_modules") or []),
        "limitations": (profile or {}).get("limitations") or (source_profile_inner or {}).get("limitations") or [],
    }
    state_counts = Counter(str(item["state"]) for item in per_case)
    degradation_counts = Counter(str(item["degradation"]) for item in per_case)
    routes = Counter(route for item in per_case for route in (item.get("attempted_routes") or []))
    all_trace_reliable = all(item.get("reliable_for_stage_metrics") for item in trace_rows)
    trace_planner_rows = []
    for item in trace_rows:
        trace_planner_rows.append(
            {
                "case_id": item["case_id"],
                "planner_return_ms": (item.get("selected_method_return_ms") or {}).get("OpenAICompatibleSemanticPlanner.plan", []),
                "provider_attempt_elapsed_ms": [
                    attempt.get("elapsed_ms")
                    for provider in provider_rows
                    if provider["case_id"] == item["case_id"]
                    for attempt in provider.get("provider_attempts") or []
                ],
                "trace_reliable": item.get("reliable_for_stage_metrics"),
            }
        )
    return {
        "schema": "answer-contract-audit-measurements/v1",
        "generated_at": utc_now(),
        "source_run": {
            "audit_dir": relative(AUDIT_DIR),
            "live_dir": relative(live_dir),
            "trace_dir": relative(trace_dir),
            "trace_manifest": relative(trace_manifest_path),
            "case_ids": list(LIVE_CASE_IDS),
            "saved_artifact_count": len(per_case),
            "new_model_calls": 0,
            "network_requests": 0,
            "database_writes": 0,
        },
        "artifacts": artifacts,
        "per_case": per_case,
        "serial_latency_ms": {
            "n": len(elapsed),
            "measurement_source": "saved Q*.json top-level elapsed_ms",
            "case_order": [item["case_id"] for item in per_case],
            "values_ms": [item["elapsed_ms"] for item in per_case],
            "ordered_values_ms": ordered_elapsed,
            "min_ms": min(elapsed),
            "max_ms": max(elapsed),
            "mean_ms": sum(elapsed) / len(elapsed),
            "mean_ms_rounded": round(sum(elapsed) / len(elapsed)),
            "percentiles": {
                "p50": nearest_rank(elapsed, 50),
                "p95": nearest_rank(elapsed, 95),
            },
            "serial_observation_note": "Six already-saved serial cases; no concurrency, cold/warm separation, load test, or new run was performed.",
        },
        "provider_usage_metadata": {
            "source": "answer.routing.semantic_planner metadata in saved snapshots",
            "provider_call_count": provider_attempts_total,
            "semantic_planner_called_count": sum(1 for item in provider_rows if item.get("called") is True),
            "total_input_tokens": total_input_tokens,
            "total_output_tokens": total_output_tokens,
            "total_reported_tokens": total_input_tokens + total_output_tokens,
            "per_case": provider_rows,
            "no_billing_or_hidden_reasoning_claim": True,
        },
        "upstream_stage_metrics": {
            "available": all_trace_reliable,
            "aggregation_policy": "provider attempt timing and planner return timing are nested diagnostics; never add them to serial elapsed_ms",
            "per_case": trace_planner_rows,
            "retrieval_call_counts": None,
            "retrieval_call_counts_note": "Not reported because repeated probes/search branches in the deep trace could be double-counted; no reliable aggregate was needed for this evidence.",
            "trace_reliability": trace_rows,
        },
        "answer_state_counts": dict(sorted(state_counts.items())),
        "degradation_counts": dict(sorted(degradation_counts.items())),
        "attempted_route_counts": dict(sorted(routes.items())),
        "education_review": {
            "evidence_count": sum(education_statuses.values()),
            "review_status_counts": dict(sorted(education_statuses.items())),
            "display_source_counts": dict(sorted(education_display_source.items())),
            "observed_status": "pending_product_review" if education_statuses == Counter({"pending_product_review": 2}) else dict(sorted(education_statuses.items())),
            "claim": "Q004 education receipts remain pending product review; this is a review-state observation, not a financial-source grade.",
        },
        "runtime_profile_reference": profile_reference,
        "exact_commands": [
            ".venv/Scripts/python.exe -X utf8 scripts/audit_output_contract_evidence.py --output-dir output/answer_contract_audit_20260913/evidence_final",
            "git status --short (read-only observation captured before evidence writes)",
            "sha256 over raw bytes for each baseline/runtime/PDF/PNG artifact (implemented by this runner)",
        ],
        "limitations": [
            "Measurements read only saved artifacts; no model call, provider request, HTTP request, database write, synthetic benchmark, or full-presenter run was made.",
            "Top-level elapsed_ms is the serial runner observation from each saved Q*.json; it is not a new server timing instrument and should not be decomposed by summing nested trace spans.",
            "Reported provider usage is metadata returned in saved answers; it does not establish billing, quota permanence, hidden reasoning, or token cost.",
            "Deep traces start at service lifecycle calls and selected stages are nested; retrieval aggregate counts are intentionally omitted.",
            "The parent report may still be receiving sections; this evidence runner does not certify BAO_CAO_AUDIT.md completeness.",
        ],
    }


def build_source_gold(live_dir: Path) -> dict[str, Any]:
    provenance = load_json(SSI_PROVENANCE) if SSI_PROVENANCE.is_file() else {}
    pdf_hash = sha256_file(SSI_PDF) if SSI_PDF.is_file() else None
    pdf_bytes = SSI_PDF.stat().st_size if SSI_PDF.is_file() else None
    image_hash = sha256_file(SSI_PAGE_IMAGE) if SSI_PAGE_IMAGE.is_file() else None
    image_bytes = SSI_PAGE_IMAGE.stat().st_size if SSI_PAGE_IMAGE.is_file() else None
    q006_path = live_dir / "Q006.json"
    q006 = load_json(q006_path)
    snapshot = q006.get("snapshot") or {}
    body = snapshot.get("body") or {}
    answer = body.get("answer") or {}
    claims = answer.get("claims") or []
    claim = claims[0] if claims else {}
    evidence = (body.get("evidence") or [{}])[0]
    metadata = evidence.get("metadata") or {}
    local_pdf_expected = "fbf744a2e4182e47e95c2c28e5db9fa74084c8b503970a97e86380f14dfd76a3"
    gold_values = {
        "closing_book_vnd": "38616232016646",
        "closing_fair_vnd": "38616220084561",
        "opening_book_vnd": "21815317990320",
        "opening_fair_vnd": "21815204945512",
    }
    live_claim = {
        "value": str(claim.get("value")) if claim.get("value") is not None else None,
        "unit": claim.get("unit"),
        "ticker": claim.get("ticker"),
        "period": claim.get("period"),
        "scope": claim.get("scope"),
        "subject": claim.get("subject"),
        "predicate": claim.get("predicate"),
        "position": metadata.get("position"),
        "column_path": metadata.get("column_path"),
        "row_path": metadata.get("row_path"),
        "table_title": metadata.get("table_title"),
        "document_version_id": metadata.get("document_version_id"),
        "source_locator": metadata.get("source_locator"),
        "verification_status": claim.get("verification_status"),
    }
    expected_claim = {
        "value": gold_values["closing_book_vnd"],
        "unit": "VND",
        "ticker": "SSI",
        "period": "2025-12-31",
        "scope": "consolidated",
        "subject": "Cho vay hoạt động ký quỹ (1)",
        "predicate": "carrying_amount",
        "position": "closing",
        "column_path": ["Số cuối năm", "Giá trị ghi sổ"],
        "table_title": "7.4 Các khoản cho vay",
    }
    comparisons = {
        field: live_claim.get(field) == expected_claim.get(field)
        for field in expected_claim
    }
    local_pdf_hash_equal_expected = pdf_hash == local_pdf_expected
    receipt_hash = str(metadata.get("document_version_id") or "")
    receipt_hash_equal_local_pdf = receipt_hash.removeprefix("sha256:") == (pdf_hash or "")
    return {
        "schema": "answer-contract-source-gold/v1",
        "generated_at": utc_now(),
        "source_scope": "one reviewed SSI claim cell plus three neighboring controls",
        "source_artifact": {
            "path": relative(SSI_PDF),
            "sha256": pdf_hash,
            "expected_sha256_from_task": local_pdf_expected,
            "sha256_matches_expected": local_pdf_hash_equal_expected,
            "bytes": pdf_bytes,
            "provenance_path": relative(SSI_PROVENANCE),
            "provenance_sha256": sha256_file(SSI_PROVENANCE) if SSI_PROVENANCE.is_file() else None,
            "provenance_url": provenance.get("url"),
            "provenance_declared_sha256": provenance.get("sha256"),
            "provenance_hash_matches_local": provenance.get("sha256") == pdf_hash,
            "publication_verification_now": "not_performed",
        },
        "visual_review_artifact": {
            "path": relative(SSI_PAGE_IMAGE),
            "sha256": image_hash,
            "bytes": image_bytes,
            "reviewed_by": "parent_agent_visual_review",
            "review_status": "reviewed",
            "review_scope": "physical PDF page 50 / printed page 46, note 7.4, row and four displayed values",
        },
        "reviewed_location": {
            "physical_page": 50,
            "printed_page": 46,
            "note": "7.4 Các khoản cho vay",
            "unit": "VND",
            "row": "Cho vay hoạt động ký quỹ (1)",
        },
        "gold_cells": {
            "closing_book_vnd": {
                "value": gold_values["closing_book_vnd"],
                "display_value": "38.616.232.016.646",
                "role": "claim_gold",
                "claimable_as_independent_gold": True,
            },
            "closing_fair_vnd": {
                "value": gold_values["closing_fair_vnd"],
                "display_value": "38.616.220.084.561",
                "role": "neighbor_control",
                "claimable_as_independent_gold": False,
            },
            "opening_book_vnd": {
                "value": gold_values["opening_book_vnd"],
                "display_value": "21.815.317.990.320",
                "role": "neighbor_control",
                "claimable_as_independent_gold": False,
            },
            "opening_fair_vnd": {
                "value": gold_values["opening_fair_vnd"],
                "display_value": "21.815.204.945.512",
                "role": "neighbor_control",
                "claimable_as_independent_gold": False,
            },
        },
        "live_q006": {
            "artifact_path": relative(q006_path),
            "turn_id": q006.get("turn_id"),
            "claim": live_claim,
            "expected_claim_fields": expected_claim,
            "field_matches": comparisons,
            "all_requested_fields_match": all(comparisons.values()),
            "live_receipt_source_type": evidence.get("source_type"),
            "live_receipt_source_ref": evidence.get("source_ref"),
            "local_pdf_byte_hash": pdf_hash,
            "live_receipt_document_version_id": metadata.get("document_version_id"),
            "receipt_hash_equals_local_pdf_byte_hash": receipt_hash_equal_local_pdf,
            "hash_interpretation": "The live receipt document/version hash and local PDF byte hash are different artifact identifiers; they are recorded separately and are not equated.",
        },
        "financial_truth_scope": {
            "reviewed_claims": 1,
            "neighbor_controls": 3,
            "all_financial_gold": False,
            "ungraded_live_cases": ["Q001", "Q002", "Q003", "Q004", "Q005"],
            "no_fresh_publication_verification": True,
            "statement": "This manifest supports one visually reviewed Q006 cell and three stored neighbor controls. It does not grade the full financial corpus, all BCTC values, latest publication status, or unrelated live claims.",
        },
        "limitations": [
            "Review is recorded as parent-agent visual inspection of the saved PDF page image; no new PDF edit or network fetch occurred.",
            "The provenance URL is retained from the saved artifact; publication recency was not rechecked in this run.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--live-dir", type=Path, default=DEFAULT_LIVE_DIR)
    parser.add_argument("--trace-dir", type=Path, default=DEFAULT_TRACE_DIR)
    parser.add_argument("--trace-manifest", type=Path, default=DEFAULT_TRACE_MANIFEST)
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    parser.add_argument("--source-profile", type=Path, default=DEFAULT_SOURCE_PROFILE)
    args = parser.parse_args()
    args.output_dir = args.output_dir.resolve()
    args.baseline = args.baseline.resolve()
    args.live_dir = args.live_dir.resolve()
    args.trace_dir = args.trace_dir.resolve()
    args.trace_manifest = args.trace_manifest.resolve()
    args.profile = args.profile.resolve()
    args.source_profile = args.source_profile.resolve()

    integrity = build_integrity(args.baseline)
    markdown = inspect_markdown_docs()
    measurements = build_measurements(args.live_dir, args.trace_dir, args.trace_manifest, args.profile, args.source_profile)
    source_gold = build_source_gold(args.live_dir)
    write_json(args.output_dir / "integrity.json", integrity)
    write_json(args.output_dir / "markdown_docs.json", markdown)
    write_json(args.output_dir / "measurements.json", measurements)
    write_json(args.output_dir / "source_gold.json", source_gold)
    result = {
        "output_dir": relative(args.output_dir),
        "files": [
            relative(args.output_dir / "integrity.json"),
            relative(args.output_dir / "markdown_docs.json"),
            relative(args.output_dir / "measurements.json"),
            relative(args.output_dir / "source_gold.json"),
        ],
        "runtime_unchanged": integrity["comparison"]["all_captured_paths_present_and_unchanged"],
        "markdown_targets_exist": markdown["all_local_target_files_exist"],
        "live_case_count": measurements["source_run"]["saved_artifact_count"],
        "financial_gold_q006_match": source_gold["live_q006"]["all_requested_fields_match"],
        "new_model_calls": measurements["source_run"]["new_model_calls"],
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
