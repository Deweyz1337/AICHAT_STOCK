"""Supervise the bounded, synthetic R4 P5 real-PostgreSQL wall-time soak.

The runtime is deliberately gated by a new combined P4/P5 review receipt. The
sealed ownership checkpoints remain read-only historical inputs; the combined
receipt binds their hashes, current source hashes, two Sol reviews, and the
narrow P4 PostgreSQL/browser acceptance receipts before this script creates a
cluster.
"""
from __future__ import annotations

# Scenario boundaries must record any ordinary application failure and keep
# running independent bounded cases; broad catches below are deliberate.
# ruff: noqa: BLE001
import argparse
import ctypes
import errno
import hashlib
import importlib.util
import inspect
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
SUSTAINED_ROOT = ROOT / "output" / "r4_sustained_20261011_to20261012"
P5_RUNS_ROOT = SUSTAINED_ROOT / "p5_soak_runs"
P4_CHECKPOINT_DEFAULT = SUSTAINED_ROOT / "native_surface" / "checkpoint.json"
P5_CHECKPOINT_DEFAULT = SUSTAINED_ROOT / "soak_foundation" / "checkpoint.json"
COMPATIBILITY_CHECKPOINT_DEFAULT = SUSTAINED_ROOT / "native_surface" / "inventory_compatibility" / "checkpoint.json"
COMBINED_CHECKPOINT_DEFAULT = SUSTAINED_ROOT / "soak_foundation" / "combined_checkpoint_attempt004.json"
RUNTIME_GATE_AMENDMENT = SUSTAINED_ROOT / "review" / "P5_RUNTIME_GATE_AND_RESOURCE_AMENDMENT_20261012_attempt004.json"
OLD_HELPER_PATH = ROOT / "scripts" / "check_r4_sustained_acceptance.py"
PG_BIN = Path(r"C:\Program Files\PostgreSQL\17\bin")
VENV_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
DEFAULT_TARGET_UTC = datetime(2026, 10, 12, 6, 0, tzinfo=timezone.utc)
UTC = timezone.utc
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
ENV_ALLOWLIST = frozenset({
    "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP",
    "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA",
})
EXPLICIT_ENV = {
    "DJANGO_SETTINGS_MODULE": "config.settings_research_test",
    "R4_TEST_PG_DB": "r4_isolated",
}
MAX_CLIENTS = 64
MAX_OWNED_SCENARIO_CHILDREN = 4
MAX_OWNED_CRASH_CHILDREN = 1
MAX_UNKNOWN_HOLD_CASES = 32
MAX_OUTPUT_BYTES = 1024 ** 3
MAX_POST_CAP_EVIDENCE_GROWTH_BYTES = 16 * 1024 ** 2
MAX_TERMINAL_PROOF_BYTES = 512 * 1024
PROGRESS_REPLACE_RETRY_WINERRORS = frozenset({5, 32, 33})
PROGRESS_REPLACE_MAX_ATTEMPTS = 12
PROGRESS_REPLACE_RETRY_WINDOW_SECONDS = 1.0
PROGRESS_REPLACE_RETRY_BASE_SECONDS = 0.01
PROGRESS_REPLACE_RETRY_MAX_SECONDS = 0.1
MAX_PROCESS_WORKING_SET_BYTES = 3 * 1024 ** 3
STARTUP_MIN_AVAILABLE_BYTES = 1024 ** 3
TIER32_MIN_AVAILABLE_BYTES = 1024 ** 3
TIER64_MIN_AVAILABLE_BYTES = 1536 * 1024 ** 2
STEADY_MIN_AVAILABLE_BYTES = 512 * 1024 ** 2
PORT_CLOSED_TIMEOUT_SECONDS = 5.0
GENERAL_OWNER_SLOTS = 112
EPOCH_FAULT_OWNER_SLOTS = (112, 113, 114, 115, 116, 117)
V1_SENTINEL_OWNER_SLOT = 123
PENDING_LIMIT_PER_OWNER = 2
DAILY_PREPARATION_LIMIT_PER_OWNER = 20
MAX_PREPARATIONS_PER_OWNER = 18
MAX_RUN_SECONDS = 60 * 60 * 18
P4_RUNTIME_RECEIPT_STATUS = "P4_P5_RUNTIME_APPROVED"
SOL_READY_STATUSES = {"READY_FOR_RUNTIME"}
P4_POSTGRES_SCHEMA = "r4-native-surface-postgres-acceptance/v1"
P4_BROWSER_SCHEMA = "r4-unmounted-card-browser-acceptance/v1"
P4_BOUND_CARD_PATH = "frontend/src/pages/company/ResearchJobCard.tsx"
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
INVENTORY_TRANSFER_PATH = "backend/ai_chat/tests_research_prepared_job.py"
P4_CHECKPOINT_REF = {
    "path": "output/r4_sustained_20261011_to20261012/native_surface/checkpoint.json",
    "sha256": "a87ace37de4d45d25e8db51b75b57d12fa20cc598215a202f5404add4e7f9e37",
}
P5_CHECKPOINT_REF = {
    "path": "output/r4_sustained_20261011_to20261012/soak_foundation/checkpoint.json",
    "sha256": "963e822724f5e9d497721298bf457000139235b591298d23d2e002ad0a0e97a4",
}
COMPATIBILITY_CHECKPOINT_REF = {
    "path": "output/r4_sustained_20261011_to20261012/native_surface/inventory_compatibility/checkpoint.json",
    "sha256": "51b62dff4ff940a2b616408cf20d53af401874396bb290e675a998914439072f",
}
COMBINED_CHECKPOINT_REF = {
    "path": "output/r4_sustained_20261011_to20261012/soak_foundation/combined_checkpoint_attempt004.json",
    "sha256": "30f0a4a7b1e0f5b86149674165c22f97f05c1263a6fb7a423b023aab38f97261",
}
RUNTIME_GATE_AMENDMENT_SHA256 = "2b03e684b6cfb4d69fe50c3c4f3f14d58e1e27fce591e6dd739e8aba1aaad8ca"
CHECKPOINT_REF_KEYS = (
    "p4_checkpoint", "p5_checkpoint", "compatibility_checkpoint", "combined_checkpoint",
)
EXPECTED_P4_PATHS = frozenset({
    "backend/ai_chat/research_store/views.py",
    "backend/ai_chat/application/research/preparation.py",
    "backend/ai_chat/infrastructure/research_sources.py",
    "frontend/src/pages/company/ResearchJobCard.tsx",
    "backend/ai_chat/tests_research_api.py",
    "backend/ai_chat/tests_research_native_axes.py",
    "scripts/check_r4_unmounted_card.cjs",
    "scripts/check_r4_native_surface.py",
    "docs/AI_TOOLS/refactor/R4_SUSTAINED_EXECUTION_20261011_TO20261012.md",
})
EXPECTED_P5_PATHS = frozenset({
    "backend/ai_chat/tests_research_prepared_soak.py",
    "scripts/run_r4_native_v2_soak.py",
    "scripts/r4_native_v2_crash_child.py",
})


class SoakError(RuntimeError):
    pass


class AgeTierNotRun(RuntimeError):
    """A scheduled actual-time tier was no longer achievable at its bound."""


class ResourceCapStop(RuntimeError):
    """The resource latch suppresses a new write-heavy scenario."""


class OwnedRuntimeStop(RuntimeError):
    """A bounded cooperative stop interrupted an owned background scenario."""


def _load_safe_helper():
    spec = importlib.util.spec_from_file_location("r4_sustained_acceptance_safe_helpers", OLD_HELPER_PATH)
    if spec is None or spec.loader is None:
        raise SoakError("reviewed R4 safe-helper module is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SAFE_HELPERS = _load_safe_helper()


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _json_default(value):
    if isinstance(value, (datetime,)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "__str__"):
        return str(value)
    raise TypeError(f"unsupported JSON value type {type(value).__name__}")


def _json_bytes(value, *, pretty=False) -> bytes:
    if pretty:
        return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, default=_json_default) + "\n").encode("utf-8")
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=_json_default, allow_nan=False) + "\n").encode("utf-8")


def _semantic_value_sha256(value) -> str:
    """Hash a JSON value independent of on-disk JSONL newline formatting."""
    canonical = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SoakError(f"required review evidence is unreadable: {path}") from exc
    if type(value) is not dict:
        raise SoakError(f"review evidence is not a JSON object: {path}")
    return value


def _repo_file(relative: str) -> Path:
    candidate = Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise SoakError("review receipt contains an unsafe repository-relative path")
    path = (ROOT / candidate).resolve(strict=True)
    root = ROOT.resolve(strict=True)
    if not path.is_relative_to(root):
        raise SoakError("review receipt path resolved outside the repository")
    return path


def _normalize_hash_map(value, label: str) -> dict[str, str]:
    if type(value) is not dict or not value:
        raise SoakError(f"combined review lacks {label}")
    result = {}
    for path, digest in value.items():
        if type(path) is not str or type(digest) is not str or not SHA_RE.fullmatch(digest):
            raise SoakError(f"combined review has an invalid {label} entry")
        normalized = path.replace("\\", "/")
        if normalized in result:
            raise SoakError(f"combined review has a duplicate normalized path in {label}")
        result[normalized] = digest
    return result


def _checkpoint_file_map(checkpoint: dict) -> dict[str, str | None]:
    files = checkpoint.get("files")
    if type(files) is not list:
        raise SoakError("sealed ownership checkpoint has no exact owned-file inventory")
    result: dict[str, str | None] = {}
    for item in files:
        if (type(item) is not dict or type(item.get("path")) is not str
                or set(item) != {"path", "before"}):
            raise SoakError("sealed ownership checkpoint has a malformed file inventory")
        path = item["path"].replace("\\", "/")
        path_parts = path.split("/")
        if (not path or path.startswith("/") or ":" in path_parts[0]
                or any(part in {"", ".", ".."} for part in path_parts)):
            raise SoakError("sealed ownership checkpoint has an unsafe repository-relative path")
        if path in result:
            raise SoakError("sealed ownership checkpoint repeats a path")
        before = item["before"]
        if before is not None and (type(before) is not str or not SHA_RE.fullmatch(before)):
            raise SoakError("sealed ownership checkpoint has an invalid before hash")
        result[path] = before
    if not result:
        raise SoakError("sealed ownership checkpoint inventory is empty")
    return result


def _checkpoint_file_paths(checkpoint: dict) -> set[str]:
    return set(_checkpoint_file_map(checkpoint))


def _require_checkpoint_predecessors(checkpoint: dict, expected: list[dict], label: str) -> None:
    actual = checkpoint.get("predecessor_checkpoints")
    if type(actual) is not list:
        raise SoakError(f"{label} checkpoint has no predecessor identity list")
    normalized = []
    for item in actual:
        if (type(item) is not dict or set(item) != {"path", "sha256"}
                or type(item["path"]) is not str or type(item["sha256"]) is not str):
            raise SoakError(f"{label} checkpoint has a malformed predecessor identity")
        normalized.append({"path": item["path"].replace("\\", "/"), "sha256": item["sha256"]})
    if normalized != expected:
        raise SoakError(f"{label} checkpoint has a changed or unapproved ancestor identity")


def _validate_checkpoint_lineage(p4: dict, p5: dict, compatibility: dict, combined: dict) -> set[str]:
    """Prove the one authorized inventory transfer and exact P4/P5 union."""
    p4_files = _checkpoint_file_map(p4)
    p5_files = _checkpoint_file_map(p5)
    compatibility_files = _checkpoint_file_map(compatibility)
    combined_files = _checkpoint_file_map(combined)
    concurrent_p4_paths = p5.get("concurrent_authorized_paths")
    if (p4.get("schema_version") != "r4-foundation-checkpoint/v1"
            or p4.get("phase") != "P4_NATIVE_SURFACE_PREREQUISITES"
            or p4.get("runtime_status") != "NOT_RUN"
            or set(p4_files) != EXPECTED_P4_PATHS):
        raise SoakError("original P4 checkpoint scope differs from the exact nine approved paths")
    if (p5.get("schema_version") != "r4-foundation-checkpoint/v1"
            or p5.get("phase") != "P5_SYNTHETIC_REAL_PG_WALL_TIME_HARNESS_CODING"
            or p5.get("runtime_status") != "NOT_RUN_PENDING_P4_COMBINED_FREEZE"
            or p5.get("concurrent_checkpoint") != P4_CHECKPOINT_REF["path"]
            or p5.get("concurrent_checkpoint_sha256") != P4_CHECKPOINT_REF["sha256"]
            or type(concurrent_p4_paths) is not list
            or set(concurrent_p4_paths) != EXPECTED_P4_PATHS
            or len(concurrent_p4_paths) != len(EXPECTED_P4_PATHS)
            or set(p5_files) != EXPECTED_P5_PATHS):
        raise SoakError("original P5 checkpoint scope differs from the exact three approved paths")

    expected_compatibility_paths = EXPECTED_P4_PATHS | {INVENTORY_TRANSFER_PATH}
    parallel_p5_paths = compatibility.get("parallel_p5_owned_paths")
    if (compatibility.get("schema_version") != "r4-foundation-checkpoint/v1"
            or compatibility.get("phase") != "P4_INVENTORY_COMPATIBILITY_SUPPLEMENT"
            or set(compatibility_files) != expected_compatibility_paths
            or compatibility.get("additional_owned_paths") != [INVENTORY_TRANSFER_PATH]
            or type(parallel_p5_paths) is not list
            or set(parallel_p5_paths) != EXPECTED_P5_PATHS
            or len(parallel_p5_paths) != len(EXPECTED_P5_PATHS)):
        raise SoakError("compatibility checkpoint includes an unapproved, missing or misowned path")
    p4_identity = {"path": P4_CHECKPOINT_REF["path"], "sha256": P4_CHECKPOINT_REF["sha256"]}
    p5_identity = {"path": P5_CHECKPOINT_REF["path"], "sha256": P5_CHECKPOINT_REF["sha256"]}
    _require_checkpoint_predecessors(compatibility, [p4_identity, p5_identity], "compatibility")

    original_inventory_hash = p4.get("protected_before", {}).get(INVENTORY_TRANSFER_PATH)
    transfer = compatibility.get("protected_to_owned_transfer")
    expected_transfer = {
        "path": INVENTORY_TRANSFER_PATH,
        "before_sha256": original_inventory_hash,
        "from": "P2 frozen pure test, protected in original P4/P5 checkpoints",
        "to": "r4_luna_surface_acceptance",
        "allowed_change": (
            "Only numeric inventory expectations inside existing checkout-relative inventory test; "
            "current legacy scanner208baseline+63prepared=271. No other method, app gate, historical runner or budget edit."
        ),
    }
    if (not isinstance(original_inventory_hash, str) or not SHA_RE.fullmatch(original_inventory_hash)
            or transfer != expected_transfer
            or compatibility_files[INVENTORY_TRANSFER_PATH] != original_inventory_hash):
        raise SoakError("compatibility checkpoint changes or broadens the one protected pure-test transfer")
    if any(compatibility_files[path] != p4_files[path] for path in EXPECTED_P4_PATHS):
        raise SoakError("compatibility checkpoint changed an original P4 before-image")

    p4_ownership = p4.get("ownership")
    p5_ownership = p5.get("ownership")
    if type(p4_ownership) is not dict or type(p5_ownership) is not dict:
        raise SoakError("original ownership checkpoint is missing its path-owner map")
    expected_compatibility_ownership = {owner: list(paths) for owner, paths in p4_ownership.items()}
    owners_of_transfer = expected_compatibility_ownership.get("r4_luna_surface_acceptance")
    if type(owners_of_transfer) is not list:
        raise SoakError("inventory transfer has no authorized P4 test owner")
    if INVENTORY_TRANSFER_PATH not in owners_of_transfer:
        owners_of_transfer.append(INVENTORY_TRANSFER_PATH)
    if compatibility.get("ownership") != expected_compatibility_ownership:
        raise SoakError("compatibility checkpoint changed an unrelated P4 path owner")

    expected_combined_paths = expected_compatibility_paths | EXPECTED_P5_PATHS
    if (combined.get("schema_version") != "r4-foundation-checkpoint/v1"
            or combined.get("phase") != "P4_P5_COMBINED_INVENTORY_COMPATIBILITY"
            or combined.get("runtime") != "NOT_RUN"
            or combined.get("original_checkpoints_immutable") is not True
            or set(combined_files) != expected_combined_paths
            or combined.get("additional_owned_paths") != [INVENTORY_TRANSFER_PATH]):
        raise SoakError("combined checkpoint differs from the exact 13-path frozen scope")
    _require_checkpoint_predecessors(
        combined,
        [p4_identity, p5_identity,
         {"path": COMPATIBILITY_CHECKPOINT_REF["path"], "sha256": COMPATIBILITY_CHECKPOINT_REF["sha256"]}],
        "combined",
    )
    expected_combined_before = {**compatibility_files, **p5_files}
    if combined_files != expected_combined_before:
        raise SoakError("combined checkpoint changed a predecessor before-image or added an unapproved path")
    expected_combined_ownership = {
        **expected_compatibility_ownership,
        **{owner: list(paths) for owner, paths in p5_ownership.items()},
    }
    if (combined.get("ownership") != expected_combined_ownership
            or combined.get("only_approved_protected_transfer") != transfer):
        raise SoakError("combined checkpoint changes ownership or broadens the protected-test transfer")
    return expected_combined_paths


def _validate_sol_review_payload(
    receipt: dict,
    *,
    current_hashes: dict[str, str],
    checkpoint_bindings: dict[str, dict[str, str]],
) -> str:
    status = str(receipt.get("status", receipt.get("acceptance_status", receipt.get("result", "")))).upper()
    if status not in SOL_READY_STATUSES:
        raise SoakError("P5 Sol review is not READY_FOR_RUNTIME")
    bound = _normalize_hash_map(receipt.get("bound_files_sha256"), "Sol bound_files_sha256")
    if bound != current_hashes:
        raise SoakError("P5 Sol review does not bind every current byte in the exact 13-path map")
    checkpoints = receipt.get("checkpoint_bindings")
    if type(checkpoints) is not dict or set(checkpoints) != set(CHECKPOINT_REF_KEYS):
        raise SoakError("P5 Sol review does not bind all four checkpoint identities")
    for key in CHECKPOINT_REF_KEYS:
        value = checkpoints.get(key)
        expected = checkpoint_bindings[key]
        if type(value) is not dict or set(value) != {"path", "sha256"} or value != expected:
            raise SoakError("P5 Sol review checkpoint identities do not match the current four references")
    reviewer = receipt.get("reviewer_id", receipt.get("reviewer", receipt.get("agent")))
    if type(reviewer) is not str or not reviewer.strip():
        raise SoakError("P5 Sol review is missing its reviewer identity")
    return reviewer.strip()


def _sol_reviewer_role(receipt: dict, reviewer: str) -> str:
    role = receipt.get("reviewer_role", receipt.get("reviewer_type", receipt.get("role")))
    if role is None:
        identity = reviewer.casefold()
        if "architecture" in identity:
            role = "architecture"
        elif "independent" in identity:
            role = "independent"
    if type(role) is not str or role.casefold().strip() not in {"architecture", "independent"}:
        raise SoakError("P5 Sol review identity must identify architecture or independent review")
    return role.casefold().strip()


def _referenced_json(entry: dict, *, label: str) -> tuple[Path, dict]:
    if (type(entry) is not dict or not {"path", "sha256"} <= set(entry)
            or type(entry["path"]) is not str or type(entry["sha256"]) is not str):
        raise SoakError(f"combined review lacks the {label} receipt identity")
    path = _repo_file(entry["path"])
    if not SHA_RE.fullmatch(entry["sha256"]) or _sha256_file(path) != entry["sha256"]:
        raise SoakError(f"{label} receipt hash no longer matches its file")
    return path, _read_json(path)


def _validate_p4_postgres_receipt(receipt: dict) -> dict:
    """Accept only the P4 PostgreSQL PASS while preserving Redis as NOT_RUN."""
    if receipt.get("schema_version") != P4_POSTGRES_SCHEMA:
        raise SoakError("P4 PostgreSQL receipt has an unexpected schema")
    if (receipt.get("overall_status") != "PARTIAL_REDIS_NOT_RUN"
            or receipt.get("postgres_integration_status") != "PASS"):
        raise SoakError("P4 receipt does not report PostgreSQL PASS with Redis still NOT_RUN")
    if receipt.get("planned_tests") != 277:
        raise SoakError("P4 PostgreSQL receipt does not cover the frozen 277-test suite")
    counts = receipt.get("test_counts")
    if type(counts) is not dict:
        raise SoakError("P4 PostgreSQL receipt has no test-count summary")
    expected_counts = {
        "planned": 277,
        "ran": 277,
        "passed": 273,
        "failures": 0,
        "errors": 0,
        "skipped": 4,
        "postgres_skip_markers": 0,
        "redis_skip_markers": 4,
        "process_exit_code": 0,
    }
    if any(counts.get(key) != value for key, value in expected_counts.items()):
        raise SoakError("P4 PostgreSQL test counts are incomplete or contain failures/skips drift")
    if (counts.get("status") != "PASS" or counts.get("summary_found") is not True
            or counts.get("process_timed_out") is not False
            or counts.get("cleanup_complete") is not True
            or counts.get("redis_test_status") != "NOT_RUN"):
        raise SoakError("P4 PostgreSQL test process, cleanup or Redis disposition is not accepted")
    if counts.get("baseline_expected") != 208 or counts.get("prepared_v2_expected") != 63:
        raise SoakError("P4 PostgreSQL receipt changed its baseline/prepared-v2 inventory")
    if counts.get("native_axes_expected") != 6:
        raise SoakError("P4 PostgreSQL receipt changed its native-axis inventory")
    inventory = receipt.get("inventory")
    if (type(inventory) is not dict
            or inventory.get("schema_version") != "r4-native-surface-test-inventory/v1"
            or inventory.get("total") != 277
            or inventory.get("groups") != {"baseline": 208, "prepared_v2": 63, "native_axes": 6}
            or inventory.get("redis_status") != "NOT_RUN"
            or any(inventory.get(key) != 0 for key in ("provider_calls", "warehouse_reads", "warehouse_writes"))):
        raise SoakError("P4 PostgreSQL receipt does not bind the expected test inventory")
    postgres = receipt.get("postgres")
    if (type(postgres) is not dict or postgres.get("host") != "127.0.0.1"
            or postgres.get("database") != "r4_isolated"
            or postgres.get("settings") != "config.settings_research_test"
            or postgres.get("knowledge_database_connected") is not False):
        raise SoakError("P4 PostgreSQL receipt does not prove the isolated loopback database")
    redis = receipt.get("redis")
    if type(redis) is not dict or redis.get("status") != "NOT_RUN" or redis.get("expected_skip_markers") != 4:
        raise SoakError("P4 PostgreSQL receipt must leave Redis explicitly NOT_RUN")
    if any(receipt.get(key) != 0 for key in ("provider_calls", "warehouse_reads", "warehouse_writes")):
        raise SoakError("P4 PostgreSQL receipt includes a provider or warehouse effect")
    cleanup = receipt.get("cleanup")
    if (type(cleanup) is not dict or cleanup.get("postgres_cluster_removed") is not True
            or cleanup.get("postgres_port_state") != "CLOSED_CONNECTION_REFUSED"
            or cleanup.get("postgres_stop_command") != "PASS"):
        raise SoakError("P4 PostgreSQL cleanup lacks stop, explicit refusal and owned-cluster removal proof")
    commands = receipt.get("commands")
    stop_commands = [item for item in commands if type(item) is dict and item.get("label") == "postgres_stop"] \
        if type(commands) is list else []
    if (len(stop_commands) != 1 or stop_commands[0].get("status") != "PASS"
            or stop_commands[0].get("exit_code") != 0 or stop_commands[0].get("timed_out") is not False):
        raise SoakError("P4 PostgreSQL receipt lacks one successful owned stop command")
    test_commands = [item for item in commands if type(item) is dict and item.get("label") == "r4_native_surface_django"] \
        if type(commands) is list else []
    if (len(test_commands) != 1 or test_commands[0].get("status") != "PASS"
            or test_commands[0].get("exit_code") != 0 or test_commands[0].get("timed_out") is not False):
        raise SoakError("P4 PostgreSQL receipt lacks one successful, non-timeout Django test process")
    return {"status": "PASS", "overall_status": receipt["overall_status"],
            "postgres_integration_status": receipt["postgres_integration_status"]}


def _validate_p4_browser_receipt(receipt: dict, *, bound_files: dict[str, str]) -> dict:
    """Require the generated-card browser run and its actual owned cleanup."""
    if receipt.get("schema_version") != P4_BROWSER_SCHEMA or receipt.get("status") != "PASS":
        raise SoakError("P4 browser receipt does not report the expected schema and PASS")
    if receipt.get("component") != P4_BOUND_CARD_PATH:
        raise SoakError("P4 browser receipt does not identify the bound ResearchJobCard component")
    component_hash = bound_files.get(P4_BOUND_CARD_PATH)
    if (not component_hash or not SHA_RE.fullmatch(component_hash)
            or receipt.get("source_sha256") != component_hash):
        raise SoakError("P4 browser receipt source hash differs from the current bound component")
    if (receipt.get("generated_page_only") is not True or receipt.get("app_mount") is not False
            or receipt.get("production_vite") is not False):
        raise SoakError("P4 browser receipt is not limited to the generated component page")
    if (receipt.get("browser_closed") is not True or receipt.get("server_closed") is not True
            or receipt.get("cleanup_status") != "PASS" or receipt.get("cleanup_errors") != []):
        raise SoakError("P4 browser receipt lacks successful owned browser/server cleanup")
    if (receipt.get("external_request_count") != 0 or receipt.get("outside_requests") != []
            or receipt.get("provider_calls") != 0 or receipt.get("warehouse_reads") != 0):
        raise SoakError("P4 browser receipt includes an external request or source/provider effect")
    checks = receipt.get("checks")
    if (type(checks) is not list or not checks
            or any(type(check) is not dict or check.get("status") != "PASS" for check in checks)):
        raise SoakError("P4 browser receipt contains an omitted or nonpassing acceptance check")
    return {"status": "PASS", "component": P4_BOUND_CARD_PATH,
            "source_sha256": component_hash, "cleanup_status": receipt["cleanup_status"]}


def _native_guard_postimage_hashes(
    guard_record: dict,
    *,
    expected_paths: set[str],
    combined_checkpoint_ref: dict[str, str],
    combined_ownership: dict,
) -> dict[str, str]:
    """Extract current files from the native postimage-record schema."""
    if type(guard_record) is not dict:
        raise SoakError("combined guard record is not a JSON object")
    if guard_record.get("schema_version") != "r4-foundation-postimage-report/v2":
        raise SoakError("combined guard record does not use the native postimage-report schema")
    if guard_record.get("guard_status_at_record") != "CLEAN":
        raise SoakError("combined guard record was not CLEAN when recorded")
    if (guard_record.get("manifest_path") != combined_checkpoint_ref["path"]
            or guard_record.get("manifest_sha256") != combined_checkpoint_ref["sha256"]):
        raise SoakError("combined guard record is not bound to the authorized combined checkpoint")
    if guard_record.get("ownership") != combined_ownership:
        raise SoakError("combined guard record ownership differs from the combined checkpoint")
    rows = guard_record.get("owned_postimages")
    if type(rows) is not dict or set(rows) != expected_paths:
        raise SoakError("combined guard record does not contain exactly the thirteen owned postimages")
    result = {}
    for relative, row in rows.items():
        if type(row) is not dict or set(row) != {"before", "postimage"}:
            raise SoakError(f"combined guard record has a malformed owned postimage: {relative}")
        before = row["before"]
        if before is not None and (type(before) is not str or not SHA_RE.fullmatch(before)):
            raise SoakError(f"combined guard record has an invalid before-image: {relative}")
        postimage = row["postimage"]
        if type(postimage) is not str or not SHA_RE.fullmatch(postimage):
            raise SoakError(f"combined guard record has an invalid postimage hash: {relative}")
        result[relative] = postimage
    return result


def _assert_native_guard_verification(
    verification: dict,
    *,
    expected_paths: set[str],
    guard_record: dict,
) -> None:
    """Require the native verify output to show a clean exact current image."""
    expected_keys = {
        "schema_version", "comparison_status", "owned_postimage_status",
        "authorized_owned_overlap", "protected_status", "protected_diff_from_baseline",
        "protected_diff_since_record", "secret_or_database_content_printed", "rollback_available",
    }
    if type(verification) is not dict or set(verification) != expected_keys:
        raise SoakError("combined guard verification does not match the native verifier schema")
    if (verification.get("schema_version") != "r4-foundation-postimage-report/v2"
            or verification.get("comparison_status") != "CLEAN"):
        raise SoakError("native combined guard verification is not CLEAN")
    owned = verification.get("owned_postimage_status")
    if type(owned) is not dict or set(owned) != expected_paths or any(value != "MATCH" for value in owned.values()):
        raise SoakError("native combined guard verification does not match all thirteen current postimages")
    if verification.get("authorized_owned_overlap") != guard_record.get("authorized_owned_overlap"):
        raise SoakError("native combined guard verification changed the authorized overlap inventory")
    protected = verification.get("protected_status")
    recorded_protected = guard_record.get("protected_postimages")
    if (type(protected) is not dict or type(recorded_protected) is not dict
            or set(protected) != set(recorded_protected)):
        raise SoakError("native combined guard verification omits protected postimage rows")
    if any(
        type(value) is not dict or set(value) != {"baseline", "postimage"}
        or value.get("baseline") != "MATCH" or value.get("postimage") != "MATCH"
        for value in protected.values()
    ):
        raise SoakError("native combined guard verification found a protected-file difference")
    if (verification.get("protected_diff_from_baseline") != []
            or verification.get("protected_diff_since_record") != []
            or verification.get("secret_or_database_content_printed") is not False
            or verification.get("rollback_available") is not False):
        raise SoakError("native combined guard verification has differences or unexpected effects")


def _load_foundation_guard_helper():
    helper_path = _repo_file("scripts/check_r4_foundation_checkpoint.py")
    spec = importlib.util.spec_from_file_location("r4_foundation_checkpoint_native_guard", helper_path)
    if spec is None or spec.loader is None:
        raise SoakError("native foundation guard verifier is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _verify_combined_guard(
    guard: dict,
    *,
    expected_paths: set[str],
    current_hashes: dict[str, str],
    combined_checkpoint: dict,
) -> dict:
    """Bind the raw native record and its native semantic verifier evidence."""
    expected_guard_keys = {"status", "path", "sha256", "bound_files_sha256", "verification"}
    if (type(guard) is not dict or set(guard) != expected_guard_keys
            or guard.get("status") != "CLEAN"):
        raise SoakError("combined review does not carry the exact CLEAN current-guard record")
    guard_hashes = _normalize_hash_map(guard.get("bound_files_sha256"), "current_guard.bound_files_sha256")
    if guard_hashes != current_hashes:
        raise SoakError("CLEAN combined guard is not bound to the same exact 13 current files")
    guard_path, guard_record = _referenced_json(
        {"path": guard["path"], "sha256": guard["sha256"]}, label="current combined guard",
    )
    recorded_hashes = _native_guard_postimage_hashes(
        guard_record,
        expected_paths=expected_paths,
        combined_checkpoint_ref=COMBINED_CHECKPOINT_REF,
        combined_ownership=combined_checkpoint.get("ownership"),
    )
    if recorded_hashes != current_hashes:
        raise SoakError("native combined guard postimages differ from the exact current 13-file map")

    verification_entry = guard.get("verification")
    if type(verification_entry) is not dict or set(verification_entry) != {"path", "sha256"}:
        raise SoakError("combined guard lacks its separately hashed native verification receipt")
    verification_path, verification_receipt = _referenced_json(
        verification_entry, label="current combined guard verification",
    )
    _assert_native_guard_verification(
        verification_receipt, expected_paths=expected_paths, guard_record=guard_record,
    )
    helper = _load_foundation_guard_helper()
    native_result = helper.verify(
        ROOT,
        COMBINED_CHECKPOINT_REF["path"],
        guard_path.relative_to(ROOT).as_posix(),
    )
    if native_result != verification_receipt:
        raise SoakError("referenced native guard verification is stale or differs from a fresh check")
    return {
        "path": guard_path.relative_to(ROOT).as_posix(),
        "sha256": guard["sha256"],
        "verification": {
            "path": verification_path.relative_to(ROOT).as_posix(),
            "sha256": verification_entry["sha256"],
        },
    }


def verify_runtime_approval(
    *,
    p4_checkpoint_path: Path,
    p5_checkpoint_path: Path,
    compatibility_checkpoint_path: Path,
    combined_checkpoint_path: Path,
    review_receipt_path: Path,
) -> dict:
    """Bind the four immutable checkpoint identities and exact current 13-path scope."""
    amendment_path = _repo_file(RUNTIME_GATE_AMENDMENT.relative_to(ROOT).as_posix())
    if _sha256_file(amendment_path) != RUNTIME_GATE_AMENDMENT_SHA256:
        raise SoakError("P5 runtime gate/resource amendment changed after authorization")
    p4_path = _repo_file(p4_checkpoint_path.relative_to(ROOT).as_posix())
    p5_path = _repo_file(p5_checkpoint_path.relative_to(ROOT).as_posix())
    compatibility_path = _repo_file(compatibility_checkpoint_path.relative_to(ROOT).as_posix())
    combined_path = _repo_file(combined_checkpoint_path.relative_to(ROOT).as_posix())
    review_path = _repo_file(review_receipt_path.relative_to(ROOT).as_posix())
    paths = {
        "p4_checkpoint": p4_path,
        "p5_checkpoint": p5_path,
        "compatibility_checkpoint": compatibility_path,
        "combined_checkpoint": combined_path,
    }
    expected_refs = {
        "p4_checkpoint": P4_CHECKPOINT_REF,
        "p5_checkpoint": P5_CHECKPOINT_REF,
        "compatibility_checkpoint": COMPATIBILITY_CHECKPOINT_REF,
        "combined_checkpoint": COMBINED_CHECKPOINT_REF,
    }
    checkpoint_bindings = {}
    checkpoint_values = {}
    for key, path in paths.items():
        expected = expected_refs[key]
        if path.relative_to(ROOT).as_posix() != expected["path"]:
            raise SoakError(f"{key} argument differs from the authorized four-checkpoint ancestry")
        digest = _sha256_file(path)
        if digest != expected["sha256"]:
            raise SoakError(f"{key} bytes differ from the authorized immutable checkpoint")
        checkpoint_bindings[key] = {"path": expected["path"], "sha256": expected["sha256"]}
        checkpoint_values[key] = _read_json(path)

    p4_checkpoint = checkpoint_values["p4_checkpoint"]
    p5_checkpoint = checkpoint_values["p5_checkpoint"]
    compatibility_checkpoint = checkpoint_values["compatibility_checkpoint"]
    combined_checkpoint = checkpoint_values["combined_checkpoint"]
    expected_paths = _validate_checkpoint_lineage(
        p4_checkpoint, p5_checkpoint, compatibility_checkpoint, combined_checkpoint,
    )
    review = _read_json(review_path)
    if review.get("status") != P4_RUNTIME_RECEIPT_STATUS:
        raise SoakError(f"runtime requires a new {P4_RUNTIME_RECEIPT_STATUS} receipt")

    root_checkpoint_bindings = review.get("checkpoint_bindings")
    if type(root_checkpoint_bindings) is not dict or set(root_checkpoint_bindings) != set(CHECKPOINT_REF_KEYS):
        raise SoakError("root runtime approval must bind exactly the four authorized checkpoint references")
    for key in CHECKPOINT_REF_KEYS:
        binding = root_checkpoint_bindings.get(key)
        if type(binding) is not dict:
            raise SoakError(f"combined review lacks {key} identity")
        if set(binding) != {"path", "sha256"} or binding != checkpoint_bindings[key]:
            raise SoakError(f"combined review {key} is stale or points to another checkpoint")
    if root_checkpoint_bindings != checkpoint_bindings:
        raise SoakError("root runtime approval checkpoint_bindings differ from its four exact references")

    current_hashes = _normalize_hash_map(review.get("bound_files_sha256"), "bound_files_sha256")
    if set(current_hashes) != expected_paths:
        raise SoakError("combined review file map must cover every and only the exact 13-path P4/P5 scope")
    for relative, expected in current_hashes.items():
        if _sha256_file(_repo_file(relative)) != expected:
            raise SoakError(f"reviewed source changed since combined approval: {relative}")

    guard = review.get("current_guard")
    verified_guard = _verify_combined_guard(
        guard,
        expected_paths=expected_paths,
        current_hashes=current_hashes,
        combined_checkpoint=combined_checkpoint,
    )

    sol_entries = review.get("sol_review_receipts")
    if type(sol_entries) is not list or len(sol_entries) != 2:
        raise SoakError("combined review must bind exactly two independent Sol reviews")
    sol_reviews = []
    reviewers = set()
    reviewer_roles = set()
    for index, entry in enumerate(sol_entries):
        path, receipt = _referenced_json(entry, label=f"P5 Sol review {index + 1}")
        if set(entry) != {"path", "sha256"}:
            raise SoakError("P5 Sol review entry contains unreviewed fields")
        reviewer = _validate_sol_review_payload(
            receipt, current_hashes=current_hashes, checkpoint_bindings=checkpoint_bindings,
        )
        if reviewer in reviewers:
            raise SoakError("combined review must bind two distinct independent P5 Sol reviewers")
        reviewers.add(reviewer)
        role = _sol_reviewer_role(receipt, reviewer)
        if role in reviewer_roles:
            raise SoakError("combined review must bind one architecture and one independent P5 Sol reviewer")
        reviewer_roles.add(role)
        sol_reviews.append({
            "path": entry["path"], "sha256": entry["sha256"],
            "status": "READY_FOR_RUNTIME", "reviewer": reviewer, "reviewer_role": role,
        })
    if (len({item["sha256"] for item in sol_reviews}) != 2
            or len({item["path"] for item in sol_reviews}) != 2
            or reviewer_roles != {"architecture", "independent"}):
        raise SoakError("combined review must bind distinct architecture and independent Sol receipts")

    acceptance = review.get("actual_p4_acceptance_receipts")
    if type(acceptance) is not dict or set(acceptance) != {"postgres", "browser"}:
        raise SoakError("combined review must bind the actual P4 PostgreSQL and browser receipts")
    postgres_path, postgres_receipt = _referenced_json(acceptance["postgres"], label="P4 postgres acceptance")
    browser_path, browser_receipt = _referenced_json(acceptance["browser"], label="P4 browser acceptance")
    postgres_result = _validate_p4_postgres_receipt(postgres_receipt)
    browser_result = _validate_p4_browser_receipt(browser_receipt, bound_files=current_hashes)
    p4_receipts = {
        "postgres": {"path": acceptance["postgres"]["path"], "sha256": acceptance["postgres"]["sha256"],
                     **postgres_result},
        "browser": {"path": acceptance["browser"]["path"], "sha256": acceptance["browser"]["sha256"],
                    **browser_result},
    }
    if postgres_path == browser_path:
        raise SoakError("combined review must bind separate PostgreSQL and browser receipt files")
    if len({item["sha256"] for item in p4_receipts.values()}) != 2:
        raise SoakError("combined review must bind distinct P4 PostgreSQL and browser receipts")
    return {
        "status": P4_RUNTIME_RECEIPT_STATUS,
        "review_receipt": {"path": review_path.relative_to(ROOT).as_posix(), "sha256": _sha256_file(review_path)},
        "checkpoint_bindings": checkpoint_bindings,
        "current_guard": verified_guard,
        "bound_files_sha256": current_hashes,
        "sol_review_receipts": sol_reviews,
        "p4_acceptance_receipts": p4_receipts,
    }


def _safe_runtime_environment(*, pg_port: int | None = None) -> dict[str, str]:
    environment = {key: value for key, value in os.environ.items() if key in ENV_ALLOWLIST}
    environment.update(EXPLICIT_ENV)
    if pg_port is not None:
        environment["R4_TEST_PG_PORT"] = str(pg_port)
    return environment


def _install_safe_environment(environment: dict[str, str]) -> None:
    # The supervisor itself also drops ambient provider, source, cache and PG
    # configuration before Django is imported. Every child receives this same
    # allowlist plus only its explicit owned port and isolated settings.
    os.environ.clear()
    os.environ.update(environment)


def _install_backend_import_path() -> Path:
    """Add only the checked repository backend path before Django imports."""
    backend = SAFE_HELPERS._checked_path(BACKEND, ROOT)
    if not backend.is_dir():
        raise SoakError("validated backend import path is not an ordinary directory")
    backend_text = str(backend)
    if backend_text not in sys.path:
        sys.path.insert(0, backend_text)
    return backend


def _ensure_child_env(environment: dict[str, str]) -> None:
    unexpected = sorted(set(environment) - ENV_ALLOWLIST - set(EXPLICIT_ENV) - {"R4_TEST_PG_PORT"})
    if unexpected:
        raise SoakError(f"runtime environment contains non-allowlisted keys: {unexpected}")
    if environment.get("DJANGO_SETTINGS_MODULE") != "config.settings_research_test":
        raise SoakError("runtime settings identity is not the isolated R4 test profile")
    if environment.get("R4_TEST_PG_DB") != "r4_isolated" or "R4_TEST_PG_PORT" not in environment:
        raise SoakError("runtime lacks its own explicit PostgreSQL binding")


def _strict_port_state(port: int, *, timeout: float = PORT_CLOSED_TIMEOUT_SECONDS) -> str:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return "OPEN"
    except ConnectionRefusedError:
        return "CLOSED"
    except OSError as exc:
        if exc.errno == errno.ECONNREFUSED or getattr(exc, "winerror", None) == 10061:
            return "CLOSED"
        if isinstance(exc, TimeoutError) or exc.errno in {errno.ETIMEDOUT, errno.EWOULDBLOCK}:
            return "UNKNOWN"
        return "UNKNOWN"


def _contained_run_root() -> Path:
    output = SAFE_HELPERS._ensure_directory(ROOT / "output", ROOT)
    sustained = SAFE_HELPERS._ensure_directory(SUSTAINED_ROOT, output)
    runs = SAFE_HELPERS._ensure_directory(P5_RUNS_ROOT, sustained)
    if not runs.resolve(strict=True).is_relative_to(ROOT.resolve(strict=True)):
        raise SoakError("P5 runtime output escaped the repository")
    return runs


def _create_run_directory(runs_root: Path) -> tuple[str, Path]:
    for _ in range(5):
        run_id = str(uuid4())
        run_dir = runs_root / run_id
        checked = SAFE_HELPERS._checked_path(run_dir, runs_root, allow_missing_final=True)
        try:
            checked.mkdir()
        except FileExistsError:
            continue
        SAFE_HELPERS._checked_path(checked, runs_root)
        return run_id, checked
    raise SoakError("could not allocate an exclusive P5 UUID run directory")


def _write_exclusive_json(path: Path, value: dict) -> None:
    checked = SAFE_HELPERS._checked_path(path, path.parent, allow_missing_final=True)
    with checked.open("xb") as stream:
        stream.write(_json_bytes(value, pretty=True))
        stream.flush()
        os.fsync(stream.fileno())


def _append_jsonl(path: Path, value: dict) -> None:
    checked = SAFE_HELPERS._checked_path(path, path.parent)
    encoded = _json_bytes(value)
    descriptor = os.open(checked, os.O_APPEND | os.O_WRONLY)
    try:
        view = memoryview(encoded)
        while view:
            written = os.write(descriptor, view)
            view = view[written:]
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _atomic_progress(path: Path, value: dict) -> None:
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    parent = SAFE_HELPERS._checked_path(path.parent, ROOT)
    parent_info = parent.lstat()
    if (not stat.S_ISDIR(parent_info.st_mode)
            or stat.S_ISLNK(parent_info.st_mode)
            or getattr(parent_info, "st_file_attributes", 0) & reparse_flag):
        raise SoakError("mutable progress parent is not an existing ordinary directory")
    checked = SAFE_HELPERS._checked_path(path, parent, allow_missing_final=True)
    try:
        initial_target_info = checked.lstat()
    except FileNotFoundError:
        initial_target_info = None
    if initial_target_info is not None and (
        not stat.S_ISREG(initial_target_info.st_mode)
        or stat.S_ISLNK(initial_target_info.st_mode)
        or getattr(initial_target_info, "st_file_attributes", 0) & reparse_flag
    ):
        raise SoakError("mutable progress target must be a regular file and not a reparse point when it exists")
    target_identity = (
        None if initial_target_info is None
        else (initial_target_info.st_dev, initial_target_info.st_ino)
    )
    temp = SAFE_HELPERS._checked_path(
        parent / f".{checked.name}.{os.getpid()}.tmp", parent, allow_missing_final=True,
    )
    try:
        temp.lstat()
    except FileNotFoundError:
        pass
    else:
        raise SoakError("mutable progress temporary path unexpectedly exists")
    encoded = _json_bytes(value, pretty=True)
    with temp.open("xb") as stream:
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())
    initial_temp_info = temp.lstat()
    temp_identity = (initial_temp_info.st_dev, initial_temp_info.st_ino)

    def revalidate_replacement_paths() -> tuple[Path, Path]:
        checked_parent = SAFE_HELPERS._checked_path(path.parent, ROOT)
        current_parent_info = checked_parent.lstat()
        if (not stat.S_ISDIR(current_parent_info.st_mode)
                or stat.S_ISLNK(current_parent_info.st_mode)
                or getattr(current_parent_info, "st_file_attributes", 0) & reparse_flag):
            raise SoakError("mutable progress parent changed before atomic replacement")
        if (current_parent_info.st_dev, current_parent_info.st_ino) != (
            parent_info.st_dev, parent_info.st_ino,
        ):
            raise SoakError("mutable progress parent identity changed before atomic replacement")
        checked_target = SAFE_HELPERS._checked_path(path, checked_parent, allow_missing_final=True)
        try:
            current_target_info = checked_target.lstat()
        except FileNotFoundError:
            current_target_info = None
        if current_target_info is not None and (
            not stat.S_ISREG(current_target_info.st_mode)
            or stat.S_ISLNK(current_target_info.st_mode)
            or getattr(current_target_info, "st_file_attributes", 0) & reparse_flag
        ):
            raise SoakError("mutable progress target changed to a non-regular path before replacement")
        current_target_identity = (
            None if current_target_info is None
            else (current_target_info.st_dev, current_target_info.st_ino)
        )
        if current_target_identity != target_identity:
            raise SoakError("mutable progress target identity changed before atomic replacement")
        checked_temp = SAFE_HELPERS._checked_path(temp, checked_parent)
        current_temp_info = checked_temp.lstat()
        if (not stat.S_ISREG(current_temp_info.st_mode)
                or stat.S_ISLNK(current_temp_info.st_mode)
                or getattr(current_temp_info, "st_file_attributes", 0) & reparse_flag):
            raise SoakError("mutable progress temporary path changed to a non-regular file")
        if (current_temp_info.st_dev, current_temp_info.st_ino) != temp_identity:
            raise SoakError("mutable progress temporary file identity changed before replacement")
        if current_temp_info.st_size != len(encoded) or checked_temp.read_bytes() != encoded:
            raise SoakError("mutable progress temporary bytes changed before replacement")
        return checked_target, checked_temp

    retry_deadline = time.monotonic() + PROGRESS_REPLACE_RETRY_WINDOW_SECONDS
    attempts = 0
    last_retryable_error: PermissionError | None = None
    last_retryable_traceback = None
    while True:
        if last_retryable_error is not None and time.monotonic() >= retry_deadline:
            raise last_retryable_error.with_traceback(last_retryable_traceback)
        checked, temp = revalidate_replacement_paths()
        if last_retryable_error is not None and time.monotonic() >= retry_deadline:
            raise last_retryable_error.with_traceback(last_retryable_traceback)
        attempts += 1
        try:
            os.replace(temp, checked)
            break
        except PermissionError as exc:
            if (os.name != "nt"
                    or getattr(exc, "winerror", None) not in PROGRESS_REPLACE_RETRY_WINERRORS):
                raise
            last_retryable_error = exc
            last_retryable_traceback = exc.__traceback__
            if attempts >= PROGRESS_REPLACE_MAX_ATTEMPTS:
                raise
            remaining = retry_deadline - time.monotonic()
            if remaining <= 0:
                raise
            delay = min(
                PROGRESS_REPLACE_RETRY_MAX_SECONDS,
                PROGRESS_REPLACE_RETRY_BASE_SECONDS * (2 ** min(attempts - 1, 4)),
                remaining,
            )
            time.sleep(delay)
    if os.name == "nt":
        # Directory fsync is unavailable on the supported Windows runtime.
        return
    descriptor = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _directory_bytes(path: Path) -> int:
    total = 0
    for current, directories, files in os.walk(path, topdown=True, followlinks=False):
        current_path = Path(current)
        for name in directories + files:
            item = current_path / name
            info = item.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
                raise SoakError("P5 output tree contains a reparse point")
            if stat.S_ISREG(info.st_mode):
                total += info.st_size
    return total


def _global_memory() -> dict:
    if os.name != "nt":
        return {"available_bytes": None, "total_bytes": None, "load_percent": None, "status": "UNAVAILABLE"}

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", wintypes.DWORD),
            ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    state = MEMORYSTATUSEX()
    state.dwLength = ctypes.sizeof(state)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MEMORYSTATUSEX)]
    kernel32.GlobalMemoryStatusEx.restype = wintypes.BOOL
    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(state)):
        return {"available_bytes": None, "total_bytes": None, "load_percent": None, "status": "UNKNOWN"}
    return {
        "available_bytes": int(state.ullAvailPhys),
        "total_bytes": int(state.ullTotalPhys),
        "load_percent": int(state.dwMemoryLoad),
        "status": "PASS",
    }


def _required_available_for_burst_tier(tier: int) -> int:
    if tier == 32:
        return TIER32_MIN_AVAILABLE_BYTES
    if tier == 64:
        return TIER64_MIN_AVAILABLE_BYTES
    raise SoakError(f"unsupported PostgreSQL client tier: {tier}")


def _available_memory_meets(memory: dict, required_bytes: int) -> bool:
    return (memory.get("status") == "PASS"
            and type(memory.get("available_bytes")) is int
            and memory["available_bytes"] >= required_bytes)


def _process_working_set(process: subprocess.Popen | None) -> int | None:
    """Read working set from an owned Popen handle or this process handle."""
    if os.name != "nt":
        return None

    class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
            ("PrivateUsage", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    if process is None:
        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        handle = kernel32.GetCurrentProcess()
    else:
        raw_handle = getattr(process, "_handle", None)
        handle = wintypes.HANDLE(int(raw_handle)) if raw_handle is not None else None
    if not handle:
        return None
    counters = PROCESS_MEMORY_COUNTERS_EX()
    counters.cb = ctypes.sizeof(counters)
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS_EX), wintypes.DWORD]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    ok = psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
    # The current-process pseudo-handle and Popen handles remain owned by
    # their respective Python/runtime owners; this function only borrows.
    return int(counters.WorkingSetSize) if ok else None


def _process_creation_filetime(handle) -> str | None:
    """Read creation time from one exact Windows process handle."""
    if os.name != "nt" or not handle:
        return None

    class FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    creation, exit_time, kernel, user = FILETIME(), FILETIME(), FILETIME(), FILETIME()
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetProcessTimes.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME),
        ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME),
    ]
    kernel32.GetProcessTimes.restype = wintypes.BOOL
    raw_handle = getattr(handle, "value", handle)
    ok = kernel32.GetProcessTimes(
        wintypes.HANDLE(int(raw_handle)), ctypes.byref(creation), ctypes.byref(exit_time),
        ctypes.byref(kernel), ctypes.byref(user),
    )
    if not ok:
        return None
    ticks = (int(creation.dwHighDateTime) << 32) | int(creation.dwLowDateTime)
    return f"{ticks:016x}"


def _owned_process_creation_filetime(process: subprocess.Popen) -> str | None:
    """Read creation time through the exact Popen-owned launcher handle."""
    if os.name != "nt" or not hasattr(process, "_handle"):
        return None
    return _process_creation_filetime(process._handle)


def _filetime_ticks(value: str) -> int:
    try:
        ticks = int(value, 16)
    except (TypeError, ValueError) as exc:
        raise SoakError("owned process creation time is not a canonical FILETIME") from exc
    if ticks <= 0 or f"{ticks:016x}" != value:
        raise SoakError("owned process creation time is not a canonical FILETIME")
    return ticks


def _utc_filetime_ticks(value: str) -> int:
    try:
        actual = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise SoakError("owned child ACK timestamp is invalid") from exc
    if actual.tzinfo is None or actual.utcoffset() is None:
        raise SoakError("owned child ACK timestamp must include a timezone")
    actual = actual.astimezone(UTC)
    epoch = datetime(1601, 1, 1, tzinfo=UTC)
    delta = actual - epoch
    return ((delta.days * 86400 + delta.seconds) * 10_000_000) + delta.microseconds * 10


def _same_existing_file(left, right) -> bool:
    try:
        return os.path.samefile(Path(left).resolve(strict=True), Path(right).resolve(strict=True))
    except (OSError, RuntimeError, TypeError, ValueError):
        if os.name != "nt":
            return False
        try:
            def normalized_existing(value):
                raw = os.fspath(value)
                raw = raw.removeprefix("\\\\?\\")
                path = Path(os.path.normpath(os.path.abspath(raw)))
                return os.path.normcase(str(path)) if path.is_file() else None

            left_path = normalized_existing(left)
            right_path = normalized_existing(right)
            return left_path is not None and left_path == right_path
        except (OSError, RuntimeError, TypeError, ValueError):
            return False


def _expected_python_image_paths() -> tuple[Path, ...]:
    candidates = [VENV_PYTHON]
    cfg_path = VENV_PYTHON.parent.parent / "pyvenv.cfg"
    try:
        lines = cfg_path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise SoakError("venv identity file could not be read for child ownership proof") from exc
    executable_values = [
        line.split("=", 1)[1].strip()
        for line in lines
        if line.partition("=")[0].strip().casefold() == "executable" and "=" in line
    ]
    if len(executable_values) > 1:
        raise SoakError("venv identity file contains duplicate executable bindings")
    if executable_values:
        candidates.append(Path(executable_values[0]))
    existing = []
    for candidate in candidates:
        try:
            resolved = Path(os.path.normpath(os.path.abspath(candidate)))
        except (OSError, RuntimeError) as exc:
            raise SoakError("expected Python executable cannot be resolved") from exc
        if not resolved.is_file():
            raise SoakError("expected Python executable is not an ordinary file")
        if all(not _same_existing_file(resolved, prior) for prior in existing):
            existing.append(resolved)
    return tuple(existing)


class OwnedWindowsProcessHandle:
    """A separately opened, identity-checked handle to one child interpreter."""

    def __init__(self, *, pid: int, handle, creation_filetime: str, identity: dict):
        self.pid = int(pid)
        self._handle = int(getattr(handle, "value", handle))
        self.creation_filetime = creation_filetime
        self.identity = dict(identity)
        self.returncode = None
        self._closed = False

    def poll(self):
        if self._closed:
            raise OSError("owned interpreter handle is already closed")
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        state = kernel32.WaitForSingleObject(wintypes.HANDLE(self._handle), 0)
        if state == 0x00000102:  # WAIT_TIMEOUT, independent of an exit code of 259.
            return None
        if state != 0:
            raise ctypes.WinError(ctypes.get_last_error())
        exit_code = wintypes.DWORD()
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        if not kernel32.GetExitCodeProcess(wintypes.HANDLE(self._handle), ctypes.byref(exit_code)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.returncode = int(exit_code.value)
        return self.returncode

    def kill(self):
        if self.poll() is not None:
            return
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel32.TerminateProcess.restype = wintypes.BOOL
        if (not kernel32.TerminateProcess(wintypes.HANDLE(self._handle), 0xC000013A)
                and self.poll() is None):
            raise ctypes.WinError(ctypes.get_last_error())

    def wait(self, timeout=None):
        if self._closed:
            raise OSError("owned interpreter handle is already closed")
        milliseconds = 0xFFFFFFFF if timeout is None else max(0, min(0xFFFFFFFE, int(timeout * 1000 + 0.999)))
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        state = kernel32.WaitForSingleObject(wintypes.HANDLE(self._handle), milliseconds)
        if state == 0x00000102:
            raise subprocess.TimeoutExpired(str(self.pid), timeout)
        if state != 0:
            raise ctypes.WinError(ctypes.get_last_error())
        exit_code = wintypes.DWORD()
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        if not kernel32.GetExitCodeProcess(wintypes.HANDLE(self._handle), ctypes.byref(exit_code)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.returncode = int(exit_code.value)
        return self.returncode

    def close(self):
        if self._closed:
            return
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        if not kernel32.CloseHandle(wintypes.HANDLE(self._handle)):
            raise ctypes.WinError(ctypes.get_last_error())
        self._closed = True


def _query_owned_process_identity(handle) -> dict:
    if os.name != "nt":
        raise SoakError("owned interpreter proof requires Windows process metadata")

    class PROCESS_BASIC_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("ExitStatus", wintypes.LONG), ("PebBaseAddress", wintypes.LPVOID),
            ("AffinityMask", ctypes.c_size_t), ("BasePriority", wintypes.LONG),
            ("UniqueProcessId", ctypes.c_size_t), ("InheritedFromUniqueProcessId", ctypes.c_size_t),
        ]

    class UNICODE_STRING(ctypes.Structure):
        _fields_ = [
            ("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT),
            ("Buffer", ctypes.c_void_p),
        ]

    raw_handle = int(getattr(handle, "value", handle))
    process_handle = wintypes.HANDLE(raw_handle)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    image_buffer = ctypes.create_unicode_buffer(32768)
    image_length = wintypes.DWORD(len(image_buffer))
    if not kernel32.QueryFullProcessImageNameW(
        process_handle, 0, image_buffer, ctypes.byref(image_length),
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    image_path = image_buffer.value[:image_length.value]

    ntdll = ctypes.WinDLL("ntdll")
    query = ntdll.NtQueryInformationProcess
    query.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG,
        ctypes.POINTER(wintypes.ULONG),
    ]
    query.restype = ctypes.c_long
    returned = wintypes.ULONG()
    basic = PROCESS_BASIC_INFORMATION()
    status = int(query(
        process_handle, 0, ctypes.byref(basic), ctypes.sizeof(basic), ctypes.byref(returned),
    ))
    if status < 0:
        raise SoakError(f"exact interpreter parent metadata query failed (NTSTATUS {status & 0xffffffff:08x})")

    command_buffer = ctypes.create_string_buffer(65536)
    status = int(query(
        process_handle, 60, ctypes.byref(command_buffer), ctypes.sizeof(command_buffer), ctypes.byref(returned),
    ))
    if status < 0 or returned.value < ctypes.sizeof(UNICODE_STRING):
        raise SoakError(f"exact interpreter command-line query failed (NTSTATUS {status & 0xffffffff:08x})")
    command = UNICODE_STRING.from_buffer(command_buffer)
    if command.Length == 0 or command.Length > 65534 or command.Length % 2:
        raise SoakError("exact interpreter command-line length is invalid")
    address = command.Buffer
    if not address:
        raise SoakError("exact interpreter command-line buffer pointer is missing")
    local_start = ctypes.addressof(command_buffer)
    local_end = local_start + ctypes.sizeof(command_buffer)
    if local_start <= address and address + command.Length <= local_end:
        command_line = ctypes.string_at(address, command.Length).decode("utf-16-le", errors="strict")
    else:
        bytes_read = ctypes.c_size_t()
        remote_buffer = ctypes.create_string_buffer(command.Length)
        kernel32.ReadProcessMemory.argtypes = [
            wintypes.HANDLE, wintypes.LPCVOID, wintypes.LPVOID, ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_size_t),
        ]
        kernel32.ReadProcessMemory.restype = wintypes.BOOL
        if not kernel32.ReadProcessMemory(
            process_handle, wintypes.LPCVOID(address), remote_buffer, command.Length, ctypes.byref(bytes_read),
        ) or bytes_read.value != command.Length:
            raise SoakError("exact interpreter command-line bytes could not be read from its handle")
        command_line = remote_buffer.raw[:command.Length].decode("utf-16-le", errors="strict")
    if len(command_line) > 32767:
        raise SoakError("exact interpreter command line exceeds the Windows process bound")
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    shell32.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
    argc = ctypes.c_int()
    argv_pointer = shell32.CommandLineToArgvW(command_line, ctypes.byref(argc))
    if not argv_pointer:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if argc.value < 1 or argc.value > 64:
            raise SoakError("exact interpreter command line has an invalid argument count")
        argv = [argv_pointer[index] for index in range(argc.value)]
    finally:
        kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
        kernel32.LocalFree.restype = wintypes.HLOCAL
        kernel32.LocalFree(argv_pointer)
    created_at = _process_creation_filetime(process_handle)
    if created_at is None:
        raise SoakError("exact interpreter creation time could not be read through its handle")
    return {
        "pid": int(basic.UniqueProcessId),
        "parent_pid": int(basic.InheritedFromUniqueProcessId),
        "creation_filetime_100ns": created_at,
        "image_path": image_path,
        "command_line": command_line,
        "argv": argv,
    }


def _open_verified_interpreter_handle(
    launcher: subprocess.Popen,
    *,
    interpreter_pid: int,
    expected_args: list[str],
    ack_at_utc: str,
    validate_crash_contract: bool = True,
) -> OwnedWindowsProcessHandle:
    """Open only the bound process after exact parent, age, image and argv proof."""
    if os.name != "nt":
        raise SoakError("owned interpreter proof is unavailable outside Windows")
    if type(interpreter_pid) is not int or interpreter_pid <= 0:
        raise SoakError("owned child ACK PID is not a positive integer")
    launcher_created = _owned_process_creation_filetime(launcher)
    if launcher_created is None:
        raise SoakError("owned launcher creation identity is unavailable")
    launch_ticks = _filetime_ticks(launcher_created)
    ack_ticks = _utc_filetime_ticks(ack_at_utc)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    access = 0x00100000 | 0x00001000 | 0x00000400 | 0x00000001 | 0x00000010
    opened = kernel32.OpenProcess(access, False, interpreter_pid)
    if not opened:
        raise ctypes.WinError(ctypes.get_last_error())
    raw_handle = int(getattr(opened, "value", opened))
    try:
        identity = _query_owned_process_identity(raw_handle)
        creation_ticks = _filetime_ticks(identity["creation_filetime_100ns"])
        if identity["pid"] != interpreter_pid:
            raise SoakError("opened interpreter handle PID differs from the ACK")
        if interpreter_pid == launcher.pid:
            if identity["creation_filetime_100ns"] != launcher_created:
                raise SoakError("same-PID interpreter alias differs from the exact launcher creation identity")
        elif identity["parent_pid"] != launcher.pid:
            raise SoakError("split interpreter is not the exact direct child of the recorded launcher")
        elif not launch_ticks < creation_ticks <= ack_ticks:
            raise SoakError("split interpreter creation falls outside the launcher-to-ACK lifetime")
        expected_images = _expected_python_image_paths()
        if not any(_same_existing_file(identity["image_path"], item) for item in expected_images):
            raise SoakError("ACK PID image is not the exact venv Python or its configured interpreter")
        argv = identity["argv"]
        if len(argv) != len(expected_args) or argv[1:] != [str(item) for item in expected_args[1:]]:
            raise SoakError("ACK PID parsed command line differs from the exact parent-owned arguments")
        if not any(_same_existing_file(argv[0], item) for item in expected_images):
            raise SoakError("ACK PID argv executable is outside the exact venv interpreter binding")
        if validate_crash_contract:
            # Verify the exact parsed crash-child contract, including every
            # owned path and source payload, rather than matching a substring.
            parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
            parser.add_argument("--run-id", required=True)
            parser.add_argument("--phase", choices=("after_dispatch", "after_confirmed", "after_publish"), required=True)
            parser.add_argument("--nonce", required=True)
            parser.add_argument("--run-dir", required=True)
            parser.add_argument("--child-dir", required=True)
            parser.add_argument("--ack-path", required=True)
            parser.add_argument("--journal-path", required=True)
            parser.add_argument("--source-spec", required=True)
            parser.add_argument("--pause-timeout-seconds", type=int, required=True)
            try:
                parsed = parser.parse_args(argv[2:])
            except SystemExit as exc:
                raise SoakError("ACK PID command line does not parse as the bounded crash-child contract") from exc
            source_payload = json.loads(parsed.source_spec)
            if (len(argv) < 2 or not _same_existing_file(argv[1], expected_args[1])
                    or parsed.pause_timeout_seconds != 1800
                    or not isinstance(source_payload, dict)):
                raise SoakError("ACK PID parsed script or bounded source contract differs from the launch")
        wrapper = OwnedWindowsProcessHandle(
            pid=interpreter_pid, handle=raw_handle,
            creation_filetime=identity["creation_filetime_100ns"], identity=identity,
        )
        return wrapper
    except BaseException:
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.CloseHandle(wintypes.HANDLE(raw_handle))
        raise


def _verify_bound_interpreter_identity(launcher, interpreter, owned) -> tuple[bool, str]:
    """Revalidate the exact open interpreter handle against its launch record."""
    if interpreter is None or getattr(interpreter, "_closed", True):
        return False, "the independently opened interpreter handle is missing or closed"
    try:
        identity = _query_owned_process_identity(interpreter._handle)
        launcher_creation = _owned_process_creation_filetime(launcher)
        ack_at = owned.get("ack_at_utc")
        if launcher_creation is None or not ack_at:
            return False, "launcher creation or the durable ACK time is unavailable"
        if identity["pid"] != owned.get("interpreter_pid") or identity["pid"] != interpreter.pid:
            return False, "the exact interpreter handle PID differs from its bound identity"
        if (identity["creation_filetime_100ns"] != interpreter.creation_filetime
                or identity["creation_filetime_100ns"] != owned.get("interpreter_creation_filetime_100ns")):
            return False, "the exact interpreter creation identity changed"
        if not _same_existing_file(identity["image_path"], owned.get("interpreter_image_path", "")):
            return False, "the exact interpreter image differs from its bound image"
        argv_hash = hashlib.sha256(_json_bytes(identity["argv"])).hexdigest()
        if argv_hash != owned.get("interpreter_argv_sha256"):
            return False, "the exact interpreter argv differs from its bound command"
        if identity["parent_pid"] != owned.get("interpreter_parent_pid"):
            return False, "the exact interpreter parent identity changed"
        if identity["pid"] == launcher.pid:
            if identity["creation_filetime_100ns"] != launcher_creation:
                return False, "same-PID interpreter alias does not match the launcher creation identity"
        else:
            launch_ticks = _filetime_ticks(launcher_creation)
            child_ticks = _filetime_ticks(identity["creation_filetime_100ns"])
            ack_ticks = _utc_filetime_ticks(ack_at)
            if identity["parent_pid"] != launcher.pid or not launch_ticks < child_ticks <= ack_ticks:
                return False, "split interpreter is outside the exact launcher-to-ACK parent lifetime"
        return True, ""
    except BaseException as exc:
        return False, f"exact interpreter identity could not be revalidated: {type(exc).__name__}: {exc}"


def _installed_research_store_label(app_configs):
    """Resolve only the expected installed research-store AppConfig label."""
    matches = [
        config for config in app_configs
        if getattr(config, "name", None) == "ai_chat.research_store"
    ]
    if len(matches) != 1:
        raise RuntimeError("isolated Django registry must contain exactly one research-store app")
    label = getattr(matches[0], "label", None)
    if label != "ai_chat_research":
        raise RuntimeError("installed research-store app label differs from the reviewed target")
    return label


def _migration_app_labels(app_configs):
    """Keep migration scoped to framework support apps and the installed R4 app."""
    return ("contenttypes", "auth", "sessions", _installed_research_store_label(app_configs))


def _runtime_migration_code() -> str:
    # Embed the same pure selectors exercised by the no-database regression
    # below. The child derives the app label from Django's installed registry,
    # so the migration cannot silently drift back to a package name.
    selector_source = "\n\n".join(
        inspect.getsource(selector).rstrip()
        for selector in (_installed_research_store_label, _migration_app_labels)
    )
    return "\n".join((
        "import os, sys",
        f"sys.path.insert(0, {str(BACKEND)!r})",
        "import django",
        "django.setup()",
        "from django.conf import settings",
        "from django.apps import apps",
        "from django.test.utils import override_settings",
        "from django.core.management import call_command",
        selector_source,
        "assert settings.SETTINGS_MODULE == 'config.settings_research_test'",
        "assert settings.RESEARCH_PENDING_LIMIT == 2 and getattr(settings, 'RESEARCH_PREPARATION_DAILY_LIMIT', 20) == 20",
        "with override_settings(SETTINGS_MODULE='config.settings_research_test', RESEARCH_ENABLED=False, RESEARCH_LIVE_MODE=False, RESEARCH_FIXTURE_MODE=False, RESEARCH_SOURCE_ONLY_MODE=True, RESEARCH_PENDING_LIMIT=2, RESEARCH_PREPARATION_DAILY_LIMIT=20):",
        "    assert settings.RESEARCH_ENABLED is False and settings.RESEARCH_FIXTURE_MODE is False and settings.RESEARCH_LIVE_MODE is False and settings.RESEARCH_SOURCE_ONLY_MODE is True",
        "    assert settings.RESEARCH_PENDING_LIMIT == 2 and settings.RESEARCH_PREPARATION_DAILY_LIMIT == 20",
        "    migration_app_labels = _migration_app_labels(apps.get_app_configs())",
        "    for app_label in migration_app_labels:",
        "        call_command('migrate', app_label, interactive=False, verbosity=1)",
    ))


class RunSupervisor:
    def __init__(self, *, run_id: str, run_dir: Path, port: int, environment: dict[str, str], approval: dict, target: datetime):
        self.run_id = run_id
        self.run_dir = run_dir
        self.port = port
        self.environment = environment
        self.approval = approval
        self.target = target
        self.postgres_started = False
        self.actual_started_utc = _utc_now()
        self.started_monotonic = time.monotonic()
        self.control_lock = threading.RLock()
        self.case_lock = threading.Lock()
        self.case_write_lock = threading.Lock()
        self.owned_child_lock = threading.RLock()
        self.case_seq = 0
        self.owner_cursor = 0
        self.families: dict[str, dict] = {}
        self.case_totals = {"PASS": 0, "FAIL": 0, "NOT_RUN": 0}
        self.first_failure = None
        self.resource_cap_latched = False
        self.resource_cap_events: list[dict] = []
        self._resource_cap_signatures: set[tuple[str, ...]] = set()
        self._resource_cap_failure_recorded = False
        self.post_cap_log_baseline_bytes: int | None = None
        self.log_growth_suppressed_count = 0
        self.log_growth_suppressed_cases: list[dict] = []
        self.log_growth_limit_reached = False
        self.current_phase = "created"
        self.last_audit_utc = None
        self.next_deadlines: list[dict] = []
        self.long_age_cases: list[dict] = []
        self.unknown_hold_ids: list[str] = []
        self.unknown_terminal_watches: dict[str, dict] = {}
        self.completed_watch: dict[str, dict] = {}
        self.completed_audit_cursor = 0
        self.v1_sentinel_watches: list[dict] = []
        self.owned_children: list[dict] = []
        self.owned_child_handles: list[subprocess.Popen] = []
        self.owned_interpreter_handles: list[OwnedWindowsProcessHandle | None] = []
        self.owned_spawn_uncertainties: dict[str, dict] = {}
        self.observed_pg_backend_pids: set[int] = set()
        self.failure_lock = threading.Lock()
        self.background_errors: list[str] = []
        self.family_results: dict[str, list[dict]] = {}
        self.invocation_journal = self.run_dir / "invocations.jsonl"
        self.events_path = self.run_dir / "events.jsonl"
        self.cases_path = self.run_dir / "cases.jsonl"
        self.progress_path = self.run_dir / "progress.json"
        self.terminal_proofs_dir = self.run_dir / "terminal_proofs"
        self.events_lock = threading.Lock()
        self.crash_thread = None
        self._django_setup_attempted = False
        self.stop_requested = threading.Event()
        self.runtime_effects_suppressed = False
        self._runtime_started_attempted = False
        self._runtime_finalization_attempted = False
        self._runtime_cleanup_result = None
        self.cleanup_errors: list[dict] = []
        self.clock_drift_detected = False
        self._last_drift_check_mono = 0.0
        self.case_cutoff_utc = target
        (self.run_dir / "witnesses").mkdir()
        (self.run_dir / "children").mkdir()
        checked_terminal_proofs = SAFE_HELPERS._checked_path(
            self.terminal_proofs_dir, self.run_dir, allow_missing_final=True,
        )
        checked_terminal_proofs.mkdir()
        SAFE_HELPERS._checked_path(checked_terminal_proofs, self.run_dir)
        for path in (self.invocation_journal, self.events_path, self.cases_path):
            with path.open("xb") as stream:
                stream.flush()
                os.fsync(stream.fileno())
        self.family_names = (
            "P5_01_fresh_full_partial_empty", "P5_02_maximum_native_axes",
            "P5_03_duplicate_admission_execution_burst", "P5_04_distinct_owner_intent_burst",
            "P5_05_os_loss_after_dispatch", "P5_06_os_loss_after_confirmed_receipt",
            "P5_07_os_loss_after_publication", "P5_08_long_age_artifact_reads",
            "P5_09_short_current_grant_expiry", "P5_10_source_and_owner_epoch_changes",
            "P5_11_lost_response_and_replay", "P5_12_terminal_holds_and_v1_sentinel",
        )
        for family in self.family_names:
            self.families[family] = {"status": "NOT_RUN", "pass": 0, "fail": 0, "not_run": 0, "cases": []}
            self.family_results[family] = []
        self._event("run_created", {"run_id": run_id, "port": port, "target_utc": target.isoformat()})

    def _post_cap_log_budget(self) -> int | None:
        if not self.resource_cap_latched:
            return None
        if self.post_cap_log_baseline_bytes is None:
            self.post_cap_log_baseline_bytes = _directory_bytes(self.run_dir)
        return max(
            0,
            self.post_cap_log_baseline_bytes + MAX_POST_CAP_EVIDENCE_GROWTH_BYTES
            - _directory_bytes(self.run_dir),
        )

    def _suppress_log_record(self, *, kind: str, case_id: str | None = None, family: str | None = None) -> None:
        self.log_growth_suppressed_count += 1
        self.log_growth_limit_reached = True
        if len(self.log_growth_suppressed_cases) < 32:
            self.log_growth_suppressed_cases.append({
                "kind": kind,
                "case_id": case_id,
                "family": family,
                "at_utc": _utc_now().isoformat(),
            })

    def _event(self, name: str, data: dict | None = None) -> None:
        with self.events_lock:
            event = {
                "event": name, "at_utc": _utc_now().isoformat(),
                "elapsed_monotonic_seconds": round(time.monotonic() - self.started_monotonic, 3),
                "data": data or {},
            }
            budget = self._post_cap_log_budget()
            if budget is not None and budget < len(_json_bytes(event)) + 64:
                self._suppress_log_record(kind="event")
                return
            _append_jsonl(self.events_path, event)

    def _best_effort_event(self, name: str, data: dict | None = None) -> None:
        """Keep cleanup progressing when an event/progress file is unwritable."""
        try:
            self._event(name, data)
        except BaseException as exc:
            self.cleanup_errors.append({
                "step": "diagnostic_event",
                "event": name,
                "error_type": type(exc).__name__,
                "error": str(exc),
            })

    def _note_cleanup_failure(self, step: str, exc: BaseException) -> dict:
        detail = {
            "step": step,
            "error_type": type(exc).__name__,
            "error": str(exc),
            "at_utc": _utc_now().isoformat(),
        }
        self.cleanup_errors.append(detail)
        self.runtime_effects_suppressed = True
        if self.first_failure is None:
            self.first_failure = {
                "family": "owned_runtime_cleanup",
                "at_utc": detail["at_utc"],
                "detail": detail,
            }
        self._best_effort_event("owned_runtime_cleanup_failed", detail)
        return detail

    def _preserve_runtime_exception(self, exc: BaseException) -> None:
        """Latch the first post-start failure before any diagnostic I/O."""
        self.runtime_effects_suppressed = True
        self.stop_requested.set()
        if self.first_failure is None:
            self.first_failure = {
                "family": "owned_runtime_exception",
                "at_utc": _utc_now().isoformat(),
                "detail": {"error_type": type(exc).__name__, "error": str(exc)},
            }
        self._best_effort_event("owned_runtime_exception", {
            "error_type": type(exc).__name__, "error": str(exc),
        })

    def _next_case_id(self, family: str) -> str:
        with self.case_lock:
            self.case_seq += 1
            return f"{family.lower()}-{self.case_seq:06d}-{uuid4().hex[:8]}"

    def _check_runtime_stop(self) -> None:
        if self.runtime_effects_suppressed or self.stop_requested.is_set():
            raise OwnedRuntimeStop("owned runtime shutdown stopped new scenario effects")

    def _next_owner_slot(self) -> int:
        with self.case_lock:
            slot = self.owner_cursor % GENERAL_OWNER_SLOTS
            self.owner_cursor += 1
            return slot

    def set_phase(self, phase: str, **data) -> None:
        with self.control_lock:
            self.current_phase = phase
        self._event("phase", {"phase": phase, **data})
        self.update_progress()

    def _refresh_allocation_latch(self) -> bool:
        self._resource_snapshot()
        return not self.resource_cap_latched

    def _record_case(self, family: str, case_id: str, status: str, witness: dict, *, detail: dict | None = None) -> dict:
        if status not in {"PASS", "FAIL", "NOT_RUN"}:
            raise SoakError("case status is outside the acceptance vocabulary")
        result = {
            "case_id": case_id,
            "family": family,
            "status": status,
            "at_utc": _utc_now().isoformat(),
            "elapsed_monotonic_seconds": round(time.monotonic() - self.started_monotonic, 3),
            "detail": detail or {},
            "witness": witness,
        }
        witness_path = self.run_dir / "witnesses" / f"{case_id}.json"
        with self.case_write_lock:
            case_entry = {**result, "witness_path": witness_path.relative_to(self.run_dir).as_posix()}
            budget = self._post_cap_log_budget()
            estimated_growth = len(_json_bytes(result, pretty=True)) + len(_json_bytes(case_entry)) + 256
            if budget is not None and budget < estimated_growth:
                self._suppress_log_record(kind="case", case_id=case_id, family=family)
                if status == "FAIL" and self.first_failure is None:
                    self.first_failure = {"case_id": case_id, "family": family,
                                          "at_utc": result["at_utc"], "detail": detail or {}}
                self.update_progress()
                return result
            _write_exclusive_json(witness_path, result)
            _append_jsonl(self.cases_path, case_entry)
            with self.control_lock:
                family_entry = self.families[family]
                family_entry["cases"].append(case_id)
                family_entry[{"PASS": "pass", "FAIL": "fail", "NOT_RUN": "not_run"}[status]] += 1
                if status == "FAIL":
                    family_entry["status"] = "FAIL"
                    self.case_totals["FAIL"] += 1
                    if self.first_failure is None:
                        self.first_failure = {"case_id": case_id, "family": family, "at_utc": result["at_utc"], "detail": detail or {}}
                elif status == "PASS":
                    if family_entry["status"] != "FAIL":
                        family_entry["status"] = "PASS"
                    self.case_totals["PASS"] += 1
                else:
                    self.case_totals["NOT_RUN"] += 1
                self.family_results[family].append(result)
        self.update_progress()
        return result

    def record_pass(self, family: str, detail: dict, witness: dict) -> dict:
        return self._record_case(family, self._next_case_id(family), "PASS", witness, detail=detail)

    def record_fail(self, family: str, detail: dict, witness: dict | None = None) -> dict:
        return self._record_case(family, self._next_case_id(family), "FAIL", witness or {}, detail=detail)

    def record_not_run(self, family: str, detail: dict) -> dict:
        return self._record_case(family, self._next_case_id(family), "NOT_RUN", {}, detail=detail)

    def _record_exception(self, family: str, case_id: str, exc: BaseException, witness: dict | None = None):
        detail = {"error_type": type(exc).__name__, "error": str(exc)}
        return self._record_case(family, case_id, "FAIL", witness or {}, detail=detail)

    def update_progress(self) -> None:
        # Component waits/closes and process sampling share the registry lock.
        # This returns a value snapshot, so no reader polls an intentionally
        # closed interpreter after the lock is released.
        owned_working, owned_measurement_limits, owned_records = self._owned_component_snapshot()
        with self.control_lock:
            now = _utc_now()
            memory = _global_memory()
            working_set = _process_working_set(None)
            pg_activity = self._postgres_activity_snapshot()
            if pg_activity.get("status") == "PASS":
                self.observed_pg_backend_pids.update(pg_activity["backend_pids"])
            try:
                output_size = _directory_bytes(self.run_dir)
                output_status = "PASS" if output_size <= MAX_OUTPUT_BYTES else "CAP_EXCEEDED"
            except BaseException as exc:
                output_size = None
                output_status = f"UNKNOWN:{type(exc).__name__}"
            resource = {
                "global_memory": memory,
                "controller_working_set_bytes": working_set,
                "owned_child_working_set_bytes": owned_working,
                "owned_process_measurement_limits": owned_measurement_limits,
                "postgres_activity": pg_activity,
                "observed_postgres_backend_pid_count": len(self.observed_pg_backend_pids),
                "output_tree_bytes": output_size,
                "output_tree_status": output_status,
                "process_cap_bytes": MAX_PROCESS_WORKING_SET_BYTES,
                "output_cap_bytes": MAX_OUTPUT_BYTES,
            }
            elapsed = time.monotonic() - self.started_monotonic
            progress = {
                "schema_version": "r4-p5-soak-progress/v1",
                "run_id": self.run_id,
                "start_actual_utc": self.actual_started_utc.isoformat(),
                "last_actual_utc": now.isoformat(),
                "elapsed_monotonic_seconds": round(elapsed, 3),
                "target_actual_utc": self.target.isoformat(),
                "current_phase": self.current_phase,
                "case_totals": dict(self.case_totals),
                "families": {key: {"status": value["status"], "pass": value["pass"], "fail": value["fail"], "not_run": value["not_run"]}
                              for key, value in self.families.items()},
                "first_failure": self.first_failure,
                "resource_cap_latched": self.resource_cap_latched,
                "resource_cap_events": list(self.resource_cap_events),
                "post_cap_log_baseline_bytes": self.post_cap_log_baseline_bytes,
                "post_cap_log_growth_limit_bytes": MAX_POST_CAP_EVIDENCE_GROWTH_BYTES,
                "log_growth_limit_reached": self.log_growth_limit_reached,
                "log_growth_suppressed_count": self.log_growth_suppressed_count,
                "log_growth_suppressed_cases": list(self.log_growth_suppressed_cases),
                "pending_long_age_cases": [
                    {"case_id": item["case_id"], "run_id": item["case"].run_id,
                     "pending_reads": [due["name"] for due in item["due"] if due["status"] == "PENDING"]}
                    for item in self.long_age_cases
                ],
                "unknown_hold_run_ids": list(self.unknown_hold_ids),
                "owned_pids": owned_records,
                "last_successful_audit_utc": self.last_audit_utc,
                "next_deadlines": list(self.next_deadlines),
                "resources": resource,
            }
            _atomic_progress(self.progress_path, progress)

    def _owned_component_snapshot(self) -> tuple[dict, list[str], list[dict]]:
        """Sample owned process components while wait/close state is stable."""
        measured = {}
        limits = []
        with self.owned_child_lock:
            records = list(self.owned_children)
            launchers = list(self.owned_child_handles)
            interpreters = list(self.owned_interpreter_handles)
            uncertainties = dict(getattr(self, "owned_spawn_uncertainties", {}))
            if len(records) != len(launchers) or len(records) != len(interpreters):
                limits.append("owned_process_registry_lengths_unknown")

            for index, record in enumerate(records):
                key = str(record.get("launcher_pid") or record.get("pid") or record.get("child_id") or index)
                row = {
                    "launcher_pid": record.get("launcher_pid", record.get("pid")),
                    "interpreter_pid": record.get("interpreter_pid"),
                    "launcher_working_set_bytes": None,
                    "interpreter_working_set_bytes": None,
                }
                launcher = launchers[index] if index < len(launchers) else None
                if launcher is None:
                    row["launcher_status"] = "UNKNOWN_MISSING_HANDLE"
                    limits.append(f"owned_launcher_{key}_handle_missing")
                else:
                    launcher_exit = launcher.poll()
                    if launcher_exit is None:
                        row["launcher_status"] = "LIVE"
                        row["launcher_working_set_bytes"] = _process_working_set(launcher)
                        if row["launcher_working_set_bytes"] is None:
                            limits.append(f"owned_launcher_{key}_working_set_unknown")
                        elif row["launcher_working_set_bytes"] > MAX_PROCESS_WORKING_SET_BYTES:
                            limits.append(f"owned_launcher_{key}_working_set_exceeded")
                    else:
                        row["launcher_status"] = "TERMINAL_OBSERVED"
                        row["launcher_exit_code"] = launcher_exit

                interpreter = interpreters[index] if index < len(interpreters) else None
                if interpreter is None:
                    if record.get("interpreter_identity_status") == "PENDING_ACK":
                        row["interpreter_status"] = "PENDING_IDENTITY"
                    else:
                        row["interpreter_status"] = "UNKNOWN_MISSING_HANDLE"
                        limits.append(f"owned_interpreter_{key}_handle_missing")
                elif getattr(interpreter, "_closed", False):
                    proven_terminal = (
                        record.get("interpreter_reaped") is True
                        and record.get("interpreter_handle_closed") is True
                        and type(record.get("interpreter_exit_code")) is int
                    )
                    if proven_terminal:
                        row["interpreter_status"] = "TERMINAL_CLOSED"
                        row["interpreter_exit_code"] = record["interpreter_exit_code"]
                    else:
                        row["interpreter_status"] = "UNKNOWN_CLOSED"
                        limits.append(f"owned_interpreter_{key}_closed_without_terminal_proof")
                else:
                    interpreter_exit = interpreter.poll()
                    if interpreter_exit is None:
                        row["interpreter_status"] = "LIVE"
                        row["interpreter_working_set_bytes"] = _process_working_set(interpreter)
                        if row["interpreter_working_set_bytes"] is None:
                            limits.append(f"owned_interpreter_{key}_working_set_unknown")
                        elif row["interpreter_working_set_bytes"] > MAX_PROCESS_WORKING_SET_BYTES:
                            limits.append(f"owned_interpreter_{key}_working_set_exceeded")
                    else:
                        row["interpreter_status"] = "TERMINAL_OBSERVED"
                        row["interpreter_exit_code"] = interpreter_exit
                measured[key] = row

            registered_handles = {id(item) for item in launchers if item is not None}
            for child_id, pending in uncertainties.items():
                process = pending.get("process")
                row = {"launcher_pid": getattr(process, "pid", None),
                       "launcher_working_set_bytes": None,
                       "interpreter_pid": None, "interpreter_working_set_bytes": None,
                       "interpreter_status": "UNKNOWN_UNREGISTERED_SPAWN"}
                if process is None:
                    row["launcher_status"] = "UNKNOWN_SPAWN_HANDLE"
                elif id(process) in registered_handles:
                    row["launcher_status"] = "ALSO_IN_REGISTERED_PAIR"
                else:
                    launcher_exit = process.poll()
                    if launcher_exit is None:
                        row["launcher_status"] = "LIVE_UNREGISTERED"
                        row["launcher_working_set_bytes"] = _process_working_set(process)
                        if row["launcher_working_set_bytes"] is None:
                            limits.append(f"unregistered_launcher_{child_id}_working_set_unknown")
                    else:
                        row["launcher_status"] = "TERMINAL_UNREGISTERED"
                        row["launcher_exit_code"] = launcher_exit
                measured[f"unregistered:{child_id}"] = row
                limits.append(f"unregistered_spawn_{child_id}_interpreter_identity_unknown")
            record_snapshots = [dict(item) for item in records]
        return measured, sorted(set(limits)), record_snapshots

    def _postgres_activity_snapshot(self) -> dict:
        if not self.postgres_started or not hasattr(self, "soak"):
            return {"status": "NOT_RUN", "reason": "owned PostgreSQL is not ready"}
        try:
            from django.db import connection, transaction
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute("SET LOCAL statement_timeout = '1500ms'")
                cursor.execute("SET LOCAL lock_timeout = '500ms'")
                cursor.execute("SELECT current_database(), inet_server_port(), current_setting('max_connections')")
                database, port, max_connections = cursor.fetchone()
                cursor.execute(
                    "SELECT pid FROM pg_stat_activity WHERE datname = current_database() ORDER BY pid"
                )
                pids = [int(row[0]) for row in cursor.fetchall()]
            if database != "r4_isolated" or port != self.port or int(max_connections) != 80:
                raise SoakError("PostgreSQL activity snapshot is not bound to this owned database and port")
            if any(pid <= 0 for pid in pids) or len(pids) > 80:
                raise SoakError("owned PostgreSQL activity PIDs exceeded the configured connection bound")
            return {"status": "PASS", "database": database, "port": port,
                    "max_connections": int(max_connections), "active_session_count": len(pids),
                    "backend_pids": pids}
        except BaseException as exc:
            return {"status": "UNKNOWN", "error_type": type(exc).__name__, "error": str(exc)}

    def write_manifest(self, *, args) -> None:
        manifest = {
            "schema_version": "r4-p5-synthetic-real-postgres-soak/v1",
            "run_id": self.run_id,
            "created_at_utc": self.actual_started_utc.isoformat(),
            "target_utc": self.target.isoformat(),
            "run_directory": self.run_dir.relative_to(ROOT).as_posix(),
            "postgres": {
                "version_major": 17, "host": "127.0.0.1", "port": self.port,
                "database": "r4_isolated", "user": "r4_test",
                "max_connections": 80, "shared_buffers": "64MB",
                "cluster_directory": (self.run_dir / "pgdata").relative_to(ROOT).as_posix(),
            },
            "django": {
                "settings_module": "config.settings_research_test",
                "research_enabled": False, "research_live_mode": False,
                "research_fixture_mode": False, "research_source_only_mode": True,
                "explicit_test_double_allowed": True,
            },
            "calls": {
                "real_sources": 0, "real_providers": 0, "real_models": 0,
                "real_model_billing": 0, "redis": "NOT_RUN",
                "source_and_model_provenance": "synthetic_test_double",
            },
            "limits": {
                "max_client_connections": MAX_CLIENTS,
                "max_owned_scenario_children": MAX_OWNED_SCENARIO_CHILDREN,
                "max_owned_crash_children": MAX_OWNED_CRASH_CHILDREN,
                "max_fake_owners": 128,
                "max_preparations": 2304,
                "max_preparations_per_owner": MAX_PREPARATIONS_PER_OWNER,
                "max_logical_jobs": 2200,
                "pending_limit_per_owner": PENDING_LIMIT_PER_OWNER,
                "daily_preparation_limit_per_owner": DAILY_PREPARATION_LIMIT_PER_OWNER,
                "max_unknown_hold_cases": MAX_UNKNOWN_HOLD_CASES,
                "max_output_bytes": MAX_OUTPUT_BYTES,
                "max_terminal_proof_bytes": MAX_TERMINAL_PROOF_BYTES,
                "max_post_cap_evidence_growth_bytes": MAX_POST_CAP_EVIDENCE_GROWTH_BYTES,
                "max_owned_process_working_set_bytes": MAX_PROCESS_WORKING_SET_BYTES,
            },
            "review_gate": self.approval,
            "mode": "partial_smoke" if args.smoke_seconds is not None else "full_target",
            "manual_until_override": args.until.isoformat() if args.until else None,
        }
        _write_exclusive_json(self.run_dir / "run_manifest.json", manifest)

    def command(self, label: str, args: list, *, env: dict[str, str], timeout_seconds: int, cwd: Path | None = None) -> dict:
        log_path = SAFE_HELPERS._checked_path(self.run_dir / f"{label}.log", self.run_dir, allow_missing_final=True)
        if log_path.exists():
            raise SoakError(f"runtime command log already exists: {label}")
        with log_path.open("x", encoding="utf-8", newline="\n") as log:
            try:
                completed = subprocess.run(
                    [str(value) for value in args],
                    cwd=str(cwd or BACKEND),
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    timeout=timeout_seconds,
                    creationflags=NO_WINDOW,
                    check=False,
                )
                result = {"label": label, "exit_code": completed.returncode, "timed_out": False}
            except subprocess.TimeoutExpired:
                result = {"label": label, "exit_code": None, "timed_out": True}
        result["log_path"] = log_path.relative_to(self.run_dir).as_posix()
        result["status"] = "PASS" if not result["timed_out"] and result["exit_code"] == 0 else "FAIL"
        try:
            self._event("runtime_command", result)
        except BaseException as exc:
            if label != "pg_stop":
                raise
            self._note_cleanup_failure("pg_stop_diagnostic", exc)
        if result["status"] != "PASS":
            raise SoakError(f"owned runtime command failed: {label}; see {result['log_path']}")
        return result

    def start_postgres(self) -> None:
        pgdata = self.run_dir / "pgdata"
        if pgdata.exists():
            raise SoakError("owned PostgreSQL path must be fresh for this UUID run")
        if not (PG_BIN / "initdb.exe").is_file() or not (PG_BIN / "pg_ctl.exe").is_file() or not (PG_BIN / "createdb.exe").is_file():
            raise SoakError("PostgreSQL 17 tools are missing at the reviewed local path")
        # Every owned PostgreSQL/Django child gets the same minimal OS
        # bootstrap plus this run's explicit isolated profile and port.
        base_env = self._child_environment()
        self.command("pg_initdb", [PG_BIN / "initdb.exe", "-D", pgdata, "-U", "r4_test", "-A", "trust", "--no-instructions", "-E", "UTF8"],
                     env=base_env, timeout_seconds=120, cwd=self.run_dir)
        port_env = _safe_runtime_environment(pg_port=self.port)
        _ensure_child_env(port_env)
        options = f"-h 127.0.0.1 -p {self.port} -c listen_addresses=127.0.0.1 -c max_connections=80 -c shared_buffers=64MB"
        self.command("pg_start", [PG_BIN / "pg_ctl.exe", "-D", pgdata, "-o", options, "-l", self.run_dir / "postgres.log", "-w", "start"],
                     env=port_env, timeout_seconds=90, cwd=self.run_dir)
        self.postgres_started = True
        self.command("pg_createdb", [PG_BIN / "createdb.exe", "-h", "127.0.0.1", "-p", str(self.port), "-U", "r4_test", "r4_isolated"],
                     env=port_env, timeout_seconds=60, cwd=self.run_dir)
        migrate_code = _runtime_migration_code()
        self.command("django_migrate", [VENV_PYTHON, "-c", migrate_code], env=port_env, timeout_seconds=180, cwd=BACKEND)
        self._event("postgres_ready", {"host": "127.0.0.1", "port": self.port, "database": "r4_isolated"})

    def setup_django(self):
        _install_safe_environment(_safe_runtime_environment(pg_port=self.port))
        _install_backend_import_path()
        self._django_setup_attempted = True
        import django
        django.setup()
        from ai_chat.tests_research_prepared_soak import isolated_profile
        self.profile_context = isolated_profile()
        self.profile_context.__enter__()
        self.soak = __import__("ai_chat.tests_research_prepared_soak", fromlist=["CASE_FAMILIES"])
        self.soak.require_isolated_profile()

    def close_django(self):
        failures = []
        if not getattr(self, "_django_setup_attempted", False):
            # Startup can fail during initdb/migrate before the parent imports
            # Django. In that state it has no parent connection wrappers to
            # close; importing django.db here would bootstrap an unconfigured
            # settings module and may create a new wrapper during cleanup.
            return {
                "status": "PASS",
                "failures": [],
                "connection_close": "NOT_REQUIRED",
                "reason": "parent Django setup was never attempted; no parent database clients were created",
            }
        try:
            _install_safe_environment(_safe_runtime_environment(pg_port=self.port))
            _install_backend_import_path()
        except BaseException as exc:
            failures.append(self._note_cleanup_failure("django_cleanup_bootstrap", exc))
        context = getattr(self, "profile_context", None)
        if context is not None:
            self.profile_context = None
            try:
                context.__exit__(None, None, None)
            except BaseException as exc:
                failures.append(self._note_cleanup_failure("django_profile_exit", exc))
        try:
            from django.db import connections
            connections.close_all()
        except BaseException as exc:
            failures.append(self._note_cleanup_failure("django_connections_close", exc))
        return {"status": "FAIL" if failures else "PASS", "failures": failures}

    def _case(self, family: str, *, objectives=("dividends_paid",), entities=("SSI",), seed: int | None = None,
              missing_pairs=(), owner_slot: int | None = None):
        self._check_runtime_stop()
        case_id = self._next_case_id(family)
        if seed is None:
            seed = int(uuid4().hex[:8], 16)
        if owner_slot is None:
            owner_slot = self._next_owner_slot()
        return self.soak.create_synthetic_case(
            case_id,
            objectives=tuple(objectives),
            entities=tuple(entities),
            seed=seed,
            missing_pairs=tuple(missing_pairs),
            journal_path=self.invocation_journal,
            owner_slot=owner_slot,
        )

    def _remember_completed(self, case, witness: dict) -> None:
        self.completed_watch[case.run_id] = {
            "case": case,
            "immutable": self._immutable_success_image(witness),
            "initial_witness_hash": hashlib.sha256(_json_bytes(witness)).hexdigest(),
        }

    @staticmethod
    def _immutable_success_image(witness: dict) -> dict:
        return {
            "preparation": witness["preparation"],
            "plan": witness["plan"],
            "reservation": witness["reservation"],
            "attempts": witness["attempts"],
            "checkpoints": witness["checkpoints"],
            "outbox": witness["outbox"],
            "events": witness["events"],
            "artifact": witness["artifact"],
            "settlement": witness["settlement"],
        }

    @staticmethod
    def _unknown_economic_image(witness: dict) -> dict:
        run = witness["run"]
        attempt_keys = (
            "id", "step_id", "ordinal", "allowance", "allocated_usage", "actual_cost",
            "actual_usage", "provider_receipt_hash", "output_hash", "usage_rows",
            "cost_outcome", "state", "lease_epoch",
        )
        return {
            "preparation": witness["preparation"],
            "run": {key: run[key] for key in (
                "id", "owner_id", "request_hash", "request_payload_hash", "plan_payload_hash",
                "plan_version", "answer_state", "deadline", "cancellation_epoch", "recovery_count",
                "attempt_set_closed", "usage",
            )},
            "plan": witness["plan"],
            "reservation": witness["reservation"],
            "attempts": [{key: item.get(key) for key in attempt_keys} for item in witness["attempts"]],
            "checkpoints": witness["checkpoints"],
            "outbox": witness["outbox"],
            "artifact": witness["artifact"],
            "settlement": witness["settlement"],
            "finalizer_invocations": witness["finalizer_invocations"],
            "reconciliation": witness.get("reconciliation"),
            "reconciliation_error": witness.get("reconciliation_error"),
        }

    @classmethod
    def _assert_unknown_retry_acquire(
        cls, before: dict, after: dict, *, hold_before: dict, hold_after: dict,
        retry_started_utc: datetime, retry_finished_utc: datetime, authority,
    ) -> dict:
        """Allow only acquire_prepared's documented one-lease transition."""
        if cls._unknown_economic_image(before) != cls._unknown_economic_image(after):
            raise AssertionError("unknown-dispatch retry changed immutable plan, allocation, usage, receipt or hold records")
        before_run, after_run = before["run"], after["run"]
        if (before_run["state"] != "queued" or before_run["lease_until"] is not None
                or after_run["state"] != "running"
                or after_run["lease_epoch"] != before_run["lease_epoch"] + 1
                or after_run["recovery_count"] != before_run["recovery_count"]
                or after_run["lease_authorization_epoch"] != authority.authorization_epoch
                or after_run["lease_policy_epoch"] != authority.policy_epoch
                or after_run["deadline"] != before_run["deadline"]):
            raise AssertionError("unknown retry did not make exactly one authority-bound lease acquisition")
        deadline = datetime.fromisoformat(before_run["deadline"])
        lease_until = datetime.fromisoformat(after_run["lease_until"])
        start = retry_started_utc.astimezone(UTC)
        finish = retry_finished_utc.astimezone(UTC)
        deadline = deadline.astimezone(UTC)
        lease_until = lease_until.astimezone(UTC)
        if finish < start:
            raise AssertionError("unknown retry completed before it started")
        earliest_production_lease = min(start + timedelta(seconds=120), deadline)
        latest_production_lease = min(finish + timedelta(seconds=120), deadline)
        if not earliest_production_lease <= lease_until <= latest_production_lease:
            raise AssertionError("unknown retry lease is outside the production 120-second/deadline clock bracket")
        old_events, new_events = before["events"], after["events"]
        if (after_run["event_sequence"] != before_run["event_sequence"] + 1
                or new_events[:len(old_events)] != old_events
                or len(new_events) != len(old_events) + 1
                or new_events[-1]["sequence"] != after_run["event_sequence"]
                or new_events[-1]["event_type"] != "running"
                or new_events[-1]["payload"] != {"state": "running"}):
            raise AssertionError("unknown retry added an event outside the single production acquire transition")
        hold_fields = (
            "attempt", "pending_hold", "refundable_amount", "settlement_ready",
            "settlements", "artifacts", "finalizer_invocations",
        )
        if any(hold_before.get(key) != hold_after.get(key) for key in hold_fields):
            raise AssertionError("unknown retry changed the held attempt, amount, settlement or model-entry count")
        try:
            positive_hold = Decimal(str(hold_before.get("pending_hold"))) > 0
        except (InvalidOperation, TypeError, ValueError):
            positive_hold = False
        if (hold_before.get("run_state") != before_run["state"]
                or hold_after.get("run_state") != after_run["state"]
                or not positive_hold
                or hold_before.get("refundable_amount") is not None
                or hold_before.get("settlement_ready") is not False
                or hold_before.get("settlements") != 0
                or hold_before.get("artifacts") != 0
                or hold_before.get("finalizer_invocations") != 1
                or hold_before.get("attempt") != hold_after.get("attempt")):
            raise AssertionError("unknown finalizer retry did not preserve its positive unresolved hold")
        if before.get("finalizer_invocations") != 1 or after.get("finalizer_invocations") != 1:
            raise AssertionError("unknown retry changed the exactly-one model-entry marker")
        return {
            "immutable_economic_image_sha256": _semantic_value_sha256(cls._unknown_economic_image(after)),
            "single_running_event_sequence": after_run["event_sequence"],
            "lease_epoch_advance": after_run["lease_epoch"],
            "lease_until_utc": after_run["lease_until"],
            "model_entry_count_before_and_after": 1,
            "positive_unsettled_hold_preserved": True,
        }

    @classmethod
    def _assert_dispatch_recovery_metadata(cls, before: dict, after: dict) -> dict:
        before_run, after_run = before["run"], after["run"]
        if before.get("finalizer_invocations") != 1 or after.get("finalizer_invocations") != 1:
            raise AssertionError("unknown-dispatch recovery changed the exactly-one model-entry marker")
        if (after_run["state"] != "queued" or before_run["state"] not in {"running", "validating", "publishing"}
                or after_run["lease_until"] is not None
                or after_run["lease_epoch"] != before_run["lease_epoch"] + 1
                or after_run["recovery_count"] != before_run["recovery_count"] + 1
                or after_run["usage"] != before_run["usage"]
                or after_run["plan_payload_hash"] != before_run["plan_payload_hash"]
                or after_run["deadline"] != before_run["deadline"]):
            raise AssertionError("typed unknown-dispatch recovery changed usage, budget plan or deadline")
        if (after["preparation"] != before["preparation"] or after["plan"] != before["plan"]
                or after["reservation"] != before["reservation"]
                or after["checkpoints"] != before["checkpoints"]
                or after["artifact"] is not None or after["settlement"] is not None):
            raise AssertionError("typed unknown-dispatch recovery changed immutable preparation/economic records")
        before_attempts, after_attempts = before["attempts"], after["attempts"]
        if len(before_attempts) != len(after_attempts):
            raise AssertionError("typed unknown-dispatch recovery created or removed a step attempt")
        for old, new in zip(before_attempts, after_attempts):
            economic_fields = (
                "id", "step_id", "ordinal", "allowance", "allocated_usage", "actual_cost",
                "actual_usage", "provider_receipt_hash", "output_hash", "usage_rows",
            )
            if any(old.get(key) != new.get(key) for key in economic_fields):
                raise AssertionError("typed unknown-dispatch recovery changed attempt allocation or receipt")
            if old["step_id"] == "finalize":
                if (old["state"] != "in_flight" or old["cost_outcome"] != "in_flight"
                        or new["state"] != "abandoned" or new["cost_outcome"] != "unknown"):
                    raise AssertionError("unknown final attempt did not receive only its expected recovery classification")
            elif old["state"] != new["state"] or old["cost_outcome"] != new["cost_outcome"]:
                raise AssertionError("confirmed load attempt changed during unknown final recovery")
        old_events, new_events = before["events"], after["events"]
        if new_events[:len(old_events)] != old_events or len(new_events) != len(old_events) + 1:
            raise AssertionError("unknown-dispatch recovery changed prior events or added an unexpected event")
        recovered_event = new_events[-1]
        if (recovered_event["event_type"] != "recovery"
                or recovered_event["payload"] != {"state": "queued", "reason_code": "worker_lost"}):
            raise AssertionError("unknown-dispatch recovery event is not the expected worker-lost metadata")
        old_outbox, new_outbox = before["outbox"], after["outbox"]
        if (new_outbox[:len(old_outbox)] != old_outbox or len(new_outbox) != len(old_outbox) + 1
                or new_outbox[-1][0] != after_run["recovery_count"]):
            raise AssertionError("unknown-dispatch recovery changed prior outbox or added an unexpected generation")
        return {
            "same_plan_budget_usage_reservation_and_attempt_economics": True,
            "model_entry_count_before_and_after_recovery": 1,
            "recovery_event": recovered_event,
            "recovery_outbox_generation": new_outbox[-1][0],
            "prior_events_preserved": len(old_events),
            "attempt_count_unchanged": len(after_attempts),
        }

    def _record_success(self, family, case, *, detail, witness=None):
        if witness is None:
            witness = self.soak.persisted_witness(case, invocation_journal=self.invocation_journal)
        result = self._record_case(family, case.case_id, "PASS", witness, detail=detail)
        if witness.get("run", {}).get("state") == "completed":
            self._remember_completed(case, witness)
        return result

    def _record_failure(self, family, case_id, exc, witness=None):
        result = self._record_case(
            family, case_id, "FAIL", witness or {},
            detail={"error_type": type(exc).__name__, "error": str(exc)},
        )
        return result

    def _run_fresh_cycle(self, cycle_index: int) -> None:
        if not self._refresh_allocation_latch():
            mode = ("full", "partial", "empty", "maximum")[cycle_index % 4]
            family = "P5_02_maximum_native_axes" if mode == "maximum" else "P5_01_fresh_full_partial_empty"
            self.record_not_run(family, {
                "shape": mode,
                "reason": "latched resource cap suppresses new preparations and jobs",
                "resource_cap_events": self.resource_cap_events,
            })
            return
        family01 = "P5_01_fresh_full_partial_empty"
        family02 = "P5_02_maximum_native_axes"
        mode = ("full", "partial", "empty", "maximum")[cycle_index % 4]
        if mode == "full":
            family, objectives, entities, missing = family01, ("dividends_paid",), ("SSI",), ()
        elif mode == "partial":
            family, objectives, entities, missing = family01, ("dividends_paid", "net_revenue"), ("SSI", "ABC"), (("ABC", "net_revenue"),)
        elif mode == "empty":
            family, objectives, entities, missing = family01, ("repayments_of_borrowings",), ("SSI",), (("SSI", "repayments_of_borrowings"),)
        else:
            family, objectives, entities, missing = family02, ("dividends_paid", "net_revenue", "total_assets"), ("SSI", "ABC"), ()
        case_id = self._next_case_id(family)
        try:
            case = self._case(family, objectives=objectives, entities=entities, missing_pairs=missing,
                              seed=cycle_index + int(uuid4().hex[:5], 16), owner_slot=self._next_owner_slot())
            artifact = self.soak.execute_case(case, journal_path=self.invocation_journal)
            witness = self.soak.assert_successful_case(case, invocation_journal=self.invocation_journal)
            expected_roots, expected_missing = self.soak.expected_source_root_matrix(
                objectives, entities, missing,
            )
            actual_roots = set(witness["plan"]["root_obligation_ids"])
            if actual_roots != expected_roots:
                raise AssertionError("native source axes differ from the exact requested objective/entity matrix")
            if set(witness["plan"]["source_missing_obligations"]) != expected_missing:
                raise AssertionError("native plan gaps differ from the exact synthetic missing metric/excerpt roots")
            if set(case.snapshot.missing_obligations) != expected_missing:
                raise AssertionError("prepared source gaps differ from the exact synthetic missing metric/excerpt roots")
            if set(artifact.source_missing_obligations) != expected_missing:
                raise AssertionError("published artifact gaps differ from the exact synthetic missing metric/excerpt roots")
            expected_state = "full" if not expected_missing else (
                "insufficient" if expected_missing == expected_roots else "partial"
            )
            if artifact.answer_state != expected_state:
                raise AssertionError(f"case expected {expected_state} coverage, got {artifact.answer_state}")
            if len(expected_roots) != 2 * len(objectives) * len(entities):
                raise AssertionError("native source axes do not have exactly two roots per objective/entity")
            self._record_case(family, case_id, "PASS", witness, detail={
                "cycle_index": cycle_index, "shape": mode, "answer_state": artifact.answer_state,
                "objectives": list(objectives), "entities": list(entities),
                "root_count": len(expected_roots), "missing": sorted(expected_missing),
                "artifact_hash": artifact.content_hash,
            })
            self._remember_completed(case, witness)
        except BaseException as exc:
            self._record_failure(family, case_id, exc)

    def _run_short_grant_case(self) -> None:
        family = "P5_09_short_current_grant_expiry"
        if not self._refresh_allocation_latch():
            self.record_not_run(family, {"reason": "latched resource cap suppresses new preparations and jobs"})
            return
        case_id = self._next_case_id(family)
        try:
            case = self._case(family, owner_slot=self._next_owner_slot(), seed=int(uuid4().hex[:8], 16))
            witness = self.soak.run_short_grant_expiry(
                case,
                journal_path=self.invocation_journal,
                dispatch_owner_slot=self._next_owner_slot(),
            )
            self._record_case(family, case_id, "PASS", witness, detail={"case_run_id": case.run_id})
            self._remember_completed(case, self.soak.persisted_witness(case, invocation_journal=self.invocation_journal))
        except BaseException as exc:
            self._record_failure(family, case_id, exc)

    def _run_epoch_source_cases(self) -> None:
        family = "P5_10_source_and_owner_epoch_changes"
        if not self._refresh_allocation_latch():
            self.record_not_run(family, {"reason": "latched resource cap suppresses source/owner fault allocations"})
            return
        case_id = self._next_case_id(family)
        collected = []
        completed_cases = []

        def capture(name, operation):
            try:
                result = operation()
                collected.append({"subcase": name, "status": "PASS", "witness": result})
                return True
            except Exception as exc:
                collected.append({
                    "subcase": name, "status": "FAIL",
                    "error_type": type(exc).__name__, "error": str(exc),
                })
                self._event("independent_epoch_subcase_failed", {
                    "subcase": name, "error_type": type(exc).__name__, "error": str(exc),
                })
                return False

        def source_revocation():
            case = self._case(family, owner_slot=EPOCH_FAULT_OWNER_SLOTS[0], seed=int(uuid4().hex[:8], 16))
            artifact = self.soak.execute_case(case, journal_path=self.invocation_journal)
            baseline = self.soak.assert_successful_case(case, invocation_journal=self.invocation_journal)
            self.soak.mutate_synthetic_source(case, revoked=True)
            code = self.soak.assert_expected_denial(
                lambda: case.repository.read_prepared_artifact(
                    case.run_id, case.authority, case.preparations, case.source, clock=self.soak.utc_now,
                ), ("source_forbidden", "source_changed", "not_found", "source_expired"),
            )
            stored = self.soak.PublishedResearchArtifact.objects.get(run_id=case.run_id)
            if stored.content_hash != artifact.content_hash:
                raise AssertionError("source revoke changed the immutable published artifact")
            completed_cases.append(case)
            return {"run_id": case.run_id, "denial_code": code, "artifact_hash": artifact.content_hash,
                    "settlement_id": baseline["settlement"]["id"]}

        def source_version_bump():
            case = self._case(family, owner_slot=EPOCH_FAULT_OWNER_SLOTS[1], seed=int(uuid4().hex[:8], 16))
            artifact = self.soak.execute_case(case, journal_path=self.invocation_journal)
            self.soak.assert_successful_case(case, invocation_journal=self.invocation_journal)
            self.soak.mutate_synthetic_source(case, version_bump=True)
            code = self.soak.assert_expected_denial(
                lambda: case.repository.read_prepared_artifact(
                    case.run_id, case.authority, case.preparations, case.source, clock=self.soak.utc_now,
                ), ("source_forbidden", "source_changed", "not_found", "source_expired"),
            )
            stored = self.soak.PublishedResearchArtifact.objects.get(run_id=case.run_id)
            if stored.content_hash != artifact.content_hash:
                raise AssertionError("source version change rewrote the immutable published artifact")
            completed_cases.append(case)
            return {"run_id": case.run_id, "denial_code": code, "artifact_hash": artifact.content_hash,
                    "source_version": case.source_spec.source_version}

        def owner_epoch_bump():
            case = self._case(family, owner_slot=EPOCH_FAULT_OWNER_SLOTS[2], seed=int(uuid4().hex[:8], 16))
            artifact = self.soak.execute_case(case, journal_path=self.invocation_journal)
            baseline = self.soak.assert_successful_case(case, invocation_journal=self.invocation_journal)
            new_authority = self.soak.bump_owner_authority(case, allowed=True)
            stale_code = self.soak.assert_expected_denial(
                lambda: case.repository.read_prepared_artifact(
                    case.run_id, case.authority, case.preparations, case.source, clock=self.soak.utc_now,
                ), ("authorization_changed", "source_forbidden", "source_expired", "not_found"),
            )
            current_code = self.soak.assert_expected_denial(
                lambda: case.repository.read_prepared_artifact(
                    case.run_id, new_authority, case.preparations, case.source, clock=self.soak.utc_now,
                ), ("authorization_changed", "source_forbidden", "source_changed", "source_expired", "not_found"),
            )
            if self.soak.PublishedResearchArtifact.objects.get(run_id=case.run_id).content_hash != artifact.content_hash:
                raise AssertionError("new owner epoch rewrote immutable evidence")
            if baseline["settlement"] is None:
                raise AssertionError("owner epoch test lost its completed economics")
            completed_cases.append(case)
            return {"run_id": case.run_id, "stale_authority_code": stale_code,
                    "new_authority_code": current_code,
                    "authorization_epoch": new_authority.authorization_epoch,
                    "policy_epoch": new_authority.policy_epoch,
                    "artifact_hash": artifact.content_hash}

        def denied_owner_epoch():
            case = self._case(family, owner_slot=EPOCH_FAULT_OWNER_SLOTS[3], seed=int(uuid4().hex[:8], 16))
            artifact = self.soak.execute_case(case, journal_path=self.invocation_journal)
            new_authority = self.soak.bump_owner_authority(case, allowed=False)
            code = self.soak.assert_expected_denial(
                lambda: case.repository.read_prepared_artifact(
                    case.run_id, new_authority, case.preparations, case.source, clock=self.soak.utc_now,
                ), ("authorization_changed", "source_forbidden", "not_found", "source_expired"),
            )
            if self.soak.PublishedResearchArtifact.objects.get(run_id=case.run_id).content_hash != artifact.content_hash:
                raise AssertionError("denied owner epoch changed immutable artifact bytes")
            completed_cases.append(case)
            return {"run_id": case.run_id, "denial_code": code, "allowed": new_authority.allowed,
                    "authorization_epoch": new_authority.authorization_epoch,
                    "artifact_hash": artifact.content_hash}

        def cancellation_after_known_model_result():
            case = self._case(family, owner_slot=EPOCH_FAULT_OWNER_SLOTS[4], seed=int(uuid4().hex[:8], 16))
            pipeline, _double = self.soak.make_pipeline(
                case,
                journal_path=self.invocation_journal,
                after_result=lambda _result: case.repository.cancel(case.run_id, case.authority),
            )
            try:
                pipeline.execute(case.run_id, case.authority, clock=self.soak.utc_now)
            except self.soak.ResearchContractError as exc:
                denial = exc.code
            else:
                raise AssertionError("cancellation after the known model result did not suppress output")
            run = self.soak.ChatResearchRun.objects.get(pk=case.run_id)
            final = self.soak.ResearchStepAttempt.objects.get(run_id=case.run_id, step_id="finalize")
            if (not run.cancel_requested or final.cost_outcome != "confirmed"
                    or final.actual_usage is None or final.output_payload is not None
                    or self.soak.ResearchUsageRecord.objects.filter(attempt=final).count() != 1):
                raise AssertionError("cancellation must retain one known usage receipt and suppress output")
            self.soak.assert_test_double_final_usage(final.actual_usage)
            if (self.soak.PublishedResearchArtifact.objects.filter(run_id=case.run_id).exists()
                    or self.soak.ResearchEvent.objects.filter(run_id=case.run_id, event_type="completed").exists()):
                raise AssertionError("cancelled known usage published an artifact or completed event")
            if self.soak.invocation_count(self.invocation_journal, case.run_id) != 1:
                raise AssertionError("cancelled finalizer was entered more than once")
            case.repository.terminate(case.run_id, case.authority, state="cancelled", reason_code="cancelled", now=self.soak.utc_now())
            reconciliation = case.repository.settle(case.run_id, case.authority)
            if not reconciliation.settlement_ready:
                raise AssertionError("cancelled known usage did not reach real terminal reconciliation")
            terminal_state = self.soak.ChatResearchRun.objects.get(pk=case.run_id).state
            if terminal_state != "cancelled" or reconciliation.pending_hold != 0:
                raise AssertionError("cancelled known usage did not close into a terminal zero-hold state")
            settlement_count = self.soak.ResearchSettlement.objects.filter(reservation__run_id=case.run_id).count()
            if settlement_count != 1:
                raise AssertionError("cancelled known usage did not close one reservation settlement")
            return {"run_id": case.run_id, "denial_code": denial, "attempt_id": str(final.pk),
                    "cost_outcome": final.cost_outcome, "actual_usage": final.actual_usage,
                    "output_payload": None, "artifact_count": 0, "completed_events": 0,
                    "finalizer_invocations": 1, "settlement_count": settlement_count,
                    "settlement_ready": reconciliation.settlement_ready,
                    "confirmed_charge": str(reconciliation.confirmed_charge),
                    "pending_hold": str(reconciliation.pending_hold),
                    "refundable_amount": None if reconciliation.refundable_amount is None else str(reconciliation.refundable_amount)}

        def late_source_revocation_after_known_receipt():
            case = self._case(family, owner_slot=EPOCH_FAULT_OWNER_SLOTS[5], seed=int(uuid4().hex[:8], 16))
            pipeline, _double = self.soak.make_pipeline(case, journal_path=self.invocation_journal)
            original_checkpoint = case.repository.checkpoint_prepared

            def revoke_before_final_checkpoint(*args, **kwargs):
                completed = tuple(args[2]) if len(args) > 2 else tuple(kwargs.get("completed_step_ids", ()))
                if "finalize" in completed:
                    self.soak.mutate_synthetic_source(case, revoked=True)
                return original_checkpoint(*args, **kwargs)

            case.repository.checkpoint_prepared = revoke_before_final_checkpoint
            try:
                try:
                    pipeline.execute(case.run_id, case.authority, clock=self.soak.utc_now)
                except self.soak.ResearchContractError as exc:
                    denial = exc.code
                else:
                    raise AssertionError("late source revoke did not suppress final checkpoint and publication")
            finally:
                case.repository.checkpoint_prepared = original_checkpoint
            final = self.soak.ResearchStepAttempt.objects.get(run_id=case.run_id, step_id="finalize")
            if final.cost_outcome != "confirmed" or final.actual_usage is None or final.output_payload is None:
                raise AssertionError("known bounded final usage did not persist before the source denial")
            self.soak.assert_test_double_final_usage(final.actual_usage)
            if (self.soak.PublishedResearchArtifact.objects.filter(run_id=case.run_id).exists()
                    or self.soak.ResearchEvent.objects.filter(run_id=case.run_id, event_type="completed").exists()):
                raise AssertionError("late source denial published output or a completed event")
            if (self.soak.ResearchUsageRecord.objects.filter(attempt=final).count() != 1
                    or self.soak.invocation_count(self.invocation_journal, case.run_id) != 1):
                raise AssertionError("late source denial changed the one known model usage receipt")
            case.repository.terminate(case.run_id, case.authority, state="failed", reason_code="source_forbidden", now=self.soak.utc_now())
            reconciliation = case.repository.settle(case.run_id, case.authority)
            if not reconciliation.settlement_ready:
                raise AssertionError("late source-denied known usage did not reconcile")
            if (self.soak.ChatResearchRun.objects.get(pk=case.run_id).state != "failed"
                    or reconciliation.pending_hold != 0):
                raise AssertionError("late source denial did not close into a terminal zero-hold state")
            if self.soak.ResearchSettlement.objects.filter(reservation__run_id=case.run_id).count() != 1:
                raise AssertionError("late source denial did not persist one terminal settlement")
            return {"run_id": case.run_id, "denial_code": denial, "attempt_id": str(final.pk),
                    "cost_outcome": final.cost_outcome, "actual_usage": final.actual_usage,
                    "known_output_receipt_hash": self.soak._sha256(final.output_payload),
                    "artifact_count": 0, "completed_events": 0,
                    "finalizer_invocations": self.soak.invocation_count(self.invocation_journal, case.run_id),
                    "settlement_ready": reconciliation.settlement_ready,
                    "confirmed_charge": str(reconciliation.confirmed_charge),
                    "pending_hold": str(reconciliation.pending_hold),
                    "refundable_amount": None if reconciliation.refundable_amount is None else str(reconciliation.refundable_amount)}

        subcases = (
            ("source_revocation", source_revocation),
            ("source_version_bump", source_version_bump),
            ("owner_authorization_and_policy_epoch_bump", owner_epoch_bump),
            ("owner_denied", denied_owner_epoch),
            ("cancellation_after_known_model_result", cancellation_after_known_model_result),
            ("late_source_revocation_after_known_receipt", late_source_revocation_after_known_receipt),
        )
        for name, operation in subcases:
            capture(name, operation)
        for case in completed_cases:
            self._remember_completed(case, self.soak.persisted_witness(case, invocation_journal=self.invocation_journal))
        passed = sum(item["status"] == "PASS" for item in collected)
        if passed == len(subcases):
            self._record_case(family, case_id, "PASS", {"checks": collected}, detail={"subcases": passed})
        else:
            self._record_case(family, case_id, "FAIL", {"checks": collected},
                              detail={"subcases": len(subcases), "passed_subcases": passed,
                                      "failed_subcases": len(subcases) - passed})

    def _start_long_age_case(self) -> None:
        family = "P5_08_long_age_artifact_reads"
        if not self._refresh_allocation_latch():
            self.record_not_run(family, {"reason": "latched resource cap suppresses a new long-age seed job"})
            return
        case_id = self._next_case_id(family)
        try:
            case = self._case(family, owner_slot=self._next_owner_slot(), seed=int(uuid4().hex[:8], 16))
            lease_capture = self.soak.IssuedLeaseCapture(case.run_id)
            artifact = self.soak.execute_case(
                case, journal_path=self.invocation_journal, issued_lease_capture=lease_capture,
            )
            issued_lease = lease_capture.require_winner()
            witness = self.soak.assert_successful_case(case, invocation_journal=self.invocation_journal)
            run_row = self.soak.ChatResearchRun.objects.get(pk=case.run_id)
            due = [
                {"name": "deadline_plus_1s", "at": run_row.deadline + timedelta(seconds=1), "status": "PENDING"},
                {"name": "deadline_plus_5m", "at": run_row.deadline + timedelta(minutes=5), "status": "PENDING"},
                {"name": "deadline_plus_1h", "at": run_row.deadline + timedelta(hours=1), "status": "PENDING"},
                {"name": "before_target", "at": self.target - timedelta(seconds=60), "status": "PENDING"},
            ]
            for item in due:
                if item["at"] < self.actual_started_utc:
                    item["status"] = "NOT_RUN"
            self.long_age_cases.append({"family": family, "case_id": case_id, "case": case,
                                        "artifact_hash": artifact.content_hash,
                                        "artifact_expiry": artifact.expires_at,
                                        "issued_lease": issued_lease,
                                        "initial_witness": witness, "due": due})
            self._record_case(family, case_id, "PASS", witness, detail={
                "created_utc": _utc_now().isoformat(),
                "job_deadline": run_row.deadline.isoformat(),
                "immutable_artifact_expiry": artifact.expires_at.isoformat(),
                "scheduled_reads": [{"name": item["name"], "at_utc": item["at"].isoformat()} for item in due],
            })
            self._remember_completed(case, witness)
            self.next_deadlines.extend({"run_id": case.run_id, "case": item["name"], "at_utc": item["at"].isoformat()} for item in due)
        except BaseException as exc:
            self._record_failure(family, case_id, exc)

    def _run_replay_at_age(self, pending: dict, due: dict) -> dict:
        if self.resource_cap_latched:
            raise ResourceCapStop("latched resource cap suppresses replay/admission work")
        case = pending["case"]
        read_start = _utc_now()
        if due["name"] == "before_target" and read_start >= self.target:
            raise AgeTierNotRun("before-target replay started after the real target")
        before = self.soak.persisted_witness(case, invocation_journal=self.invocation_journal)
        duplicate, is_duplicate = case.repository.admit_prepared(
            case.job_request, case.authority, case.preparations, case.source,
            allowance=__import__("decimal").Decimal("2"),
            pending_limit=self.soak.settings.RESEARCH_PENDING_LIMIT,
            clock=self.soak.utc_now,
        )
        if not is_duplicate or duplicate.run_id != case.run_id:
            raise AssertionError("semantic replay did not return the original native run")
        pipeline = self.soak.PreparedResearchPipeline(
            case.repository, case.preparations, case.source,
            self.soak.JournaledSelectionDouble(journal_path=self.invocation_journal, run_id=case.run_id),
            test_double_allowed=True,
        )
        pipeline.execute(case.run_id, case.authority, clock=self.soak.utc_now)
        artifact = case.repository.read_prepared_artifact(
            case.run_id, case.authority, case.preparations, case.source, clock=self.soak.utc_now,
        )
        case.repository.publish_prepared(
            pending["issued_lease"], case.authority, artifact, case.preparations, case.source,
            clock=self.soak.utc_now,
        )
        after = self.soak.persisted_witness(case, invocation_journal=self.invocation_journal)
        read_end = _utc_now()
        if due["name"] == "before_target" and read_end >= self.target:
            raise AgeTierNotRun("before-target replay did not finish strictly before the real target")
        if artifact.content_hash != pending["artifact_hash"] or artifact.expires_at != pending["artifact_expiry"]:
            raise AssertionError("age-based artifact replay changed its immutable hash or expiry")
        if self._immutable_success_image(before) != self._immutable_success_image(after):
            raise AssertionError("age-based replay changed immutable attempts, events, budget or settlement")
        if after["finalizer_invocations"] != 1:
            raise AssertionError("age-based replay entered finalizer a second time")
        return {"age_case": due["name"], "actual_utc": self.soak.utc_now().isoformat(),
                "read_started_utc": read_start.isoformat(), "read_finished_utc": read_end.isoformat(),
                "artifact_hash": artifact.content_hash, "expires_at": artifact.expires_at.isoformat(),
                "before_image_hash": hashlib.sha256(_json_bytes(self._immutable_success_image(before))).hexdigest(),
                "after_image_hash": hashlib.sha256(_json_bytes(self._immutable_success_image(after))).hexdigest(),
                "same_immutable_image": True, "finalizer_invocations": after["finalizer_invocations"],
                "duplicate_admission": True}

    def _read_completed_at_age(self, pending: dict, due: dict) -> dict:
        case = pending["case"]
        read_start = _utc_now()
        if due["name"] == "before_target" and read_start >= self.target:
            raise AgeTierNotRun("before-target artifact read started after the real target")
        before = self.soak.read_only_persisted_witness(
            case, invocation_journal=self.invocation_journal,
        )
        artifact = case.repository.read_prepared_artifact(
            case.run_id, case.authority, case.preparations, case.source, clock=self.soak.utc_now,
        )
        after = self.soak.read_only_persisted_witness(
            case, invocation_journal=self.invocation_journal,
        )
        read_end = _utc_now()
        if due["name"] == "before_target" and read_end >= self.target:
            raise AgeTierNotRun("before-target artifact read did not finish strictly before the real target")
        if artifact.content_hash != pending["artifact_hash"] or artifact.expires_at != pending["artifact_expiry"]:
            raise AssertionError("read-only age audit changed the immutable artifact hash or expiry")
        if (self._immutable_success_image(before) != self._immutable_success_image(after)
                or before["finalizer_invocations"] != 1 or after["finalizer_invocations"] != 1):
            raise AssertionError("read-only age audit changed completed economics or model invocation count")
        return {
            "age_case": due["name"], "read_only_resource_cap_mode": True,
            "read_started_utc": read_start.isoformat(), "read_finished_utc": read_end.isoformat(),
            "artifact_hash": artifact.content_hash, "expires_at": artifact.expires_at.isoformat(),
            "immutable_image_sha256": hashlib.sha256(
                _json_bytes(self._immutable_success_image(after))
            ).hexdigest(),
            "same_immutable_image": True, "finalizer_invocations": after["finalizer_invocations"],
        }

    def _process_due_long_age(self) -> None:
        self._resource_snapshot()
        now = _utc_now()
        for pending in self.long_age_cases:
            for due in pending["due"]:
                if due["status"] != "PENDING" or now < due["at"]:
                    continue
                if due["name"] == "before_target" and now >= self.target:
                    due["status"] = "NOT_RUN"
                    for family in ("P5_08_long_age_artifact_reads", "P5_11_lost_response_and_replay"):
                        self.record_not_run(family, {
                            "source_case_id": pending["case_id"], "age_case": due["name"],
                            "scheduled_utc": due["at"].isoformat(), "actual_utc": now.isoformat(),
                            "reason": "actual target already passed; no pretarget read may be backdated",
                        })
                    self.update_progress()
                    continue
                if self.resource_cap_latched:
                    family = "P5_08_long_age_artifact_reads"
                    if self._post_cap_log_budget() < 256 * 1024:
                        due["status"] = "NOT_RUN"
                        for suppressed_family in (family, "P5_11_lost_response_and_replay"):
                            self._suppress_log_record(
                                kind="age_tier", family=suppressed_family,
                            )
                        self.update_progress()
                        continue
                    case_id = self._next_case_id(family)
                    try:
                        witness = self._read_completed_at_age(pending, due)
                        self._record_case(family, case_id, "PASS", witness, detail={
                            "source_case_id": pending["case_id"], "scheduled_age_case": due["name"],
                        })
                    except AgeTierNotRun as exc:
                        self._record_case(family, case_id, "NOT_RUN", {}, detail={
                            "source_case_id": pending["case_id"], "scheduled_age_case": due["name"],
                            "reason": str(exc),
                        })
                    except BaseException as exc:
                        self._record_failure(family, case_id, exc, {"source_case_id": pending["case_id"]})
                    self.record_not_run("P5_11_lost_response_and_replay", {
                        "source_case_id": pending["case_id"], "age_case": due["name"],
                        "reason": "latched resource cap permits read-only audit but suppresses replay/admission",
                    })
                    due["status"] = "NOT_RUN"
                    self.update_progress()
                    continue
                for family in ("P5_08_long_age_artifact_reads", "P5_11_lost_response_and_replay"):
                    case_id = self._next_case_id(family)
                    try:
                        witness = self._run_replay_at_age(pending, due)
                        self._record_case(family, case_id, "PASS", witness,
                                          detail={"source_case_id": pending["case_id"], "scheduled_age_case": due["name"]})
                    except AgeTierNotRun as exc:
                        self.record_not_run(family, {
                            "source_case_id": pending["case_id"], "scheduled_age_case": due["name"],
                            "reason": str(exc),
                        })
                        due["status"] = "NOT_RUN"
                        for remaining_family in ("P5_08_long_age_artifact_reads", "P5_11_lost_response_and_replay"):
                            if remaining_family != family:
                                self.record_not_run(remaining_family, {
                                    "source_case_id": pending["case_id"], "scheduled_age_case": due["name"],
                                    "reason": "pretarget tier missed its actual-time bound",
                                })
                        break
                    except ResourceCapStop as exc:
                        self.record_not_run(family, {
                            "source_case_id": pending["case_id"], "scheduled_age_case": due["name"],
                            "reason": str(exc),
                        })
                        due["status"] = "NOT_RUN"
                        for remaining_family in ("P5_08_long_age_artifact_reads", "P5_11_lost_response_and_replay"):
                            if remaining_family != family:
                                self.record_not_run(remaining_family, {
                                    "source_case_id": pending["case_id"], "scheduled_age_case": due["name"],
                                    "reason": "latched resource cap suppresses replay/admission",
                                })
                        break
                    except BaseException as exc:
                        self._record_failure(family, case_id, exc, {"source_case_id": pending["case_id"], "scheduled_age_case": due["name"]})
                        due["status"] = "FAIL"
                        break
                else:
                    due["status"] = "PASS"
                self.update_progress()

    def _capture_due_unknown_terminal_preimages(self) -> dict[str, dict]:
        captured = {}
        observed_at = self.soak.utc_now()
        for run_id, watch in self.unknown_terminal_watches.items():
            deadline = datetime.fromisoformat(watch["deadline_utc"])
            if observed_at < deadline:
                watch["pre_recovery_status"] = "NOT_DUE"
                watch["pre_recovery_utc"] = observed_at.isoformat()
                continue
            image = self.soak.read_terminal_unknown_image(
                watch["case"], invocation_journal=self.invocation_journal,
            )
            watch["pre_recovery"] = image
            watch["pre_recovery_utc"] = observed_at.isoformat()
            watch["pre_recovery_status"] = "CAPTURED"
            captured[run_id] = image
        return captured

    def _mark_captured_terminal_preimages_not_run(self, status: str) -> None:
        for watch in self.unknown_terminal_watches.values():
            if watch.get("pre_recovery_status") == "CAPTURED":
                watch["pre_recovery_status"] = status
                watch["status"] = status

    def _post_terminal_preimage_effect_gate(self) -> bool:
        try:
            self._check_runtime_stop()
            if not self._refresh_allocation_latch():
                self._mark_captured_terminal_preimages_not_run("NOT_RUN_RESOURCE_CAP")
                return False
            self._check_runtime_stop()
        except OwnedRuntimeStop:
            self._mark_captured_terminal_preimages_not_run("NOT_RUN_RUNTIME_STOP")
            raise
        return True

    def _terminal_evidence_relative_path(self, run_id: str, recovery_case_id: str) -> str:
        identity = hashlib.sha256(f"{run_id}:{recovery_case_id}".encode()).hexdigest()
        return f"terminal_proofs/{identity}.json"

    def _persist_terminal_unknown_evidence(
        self, run_id: str, watch: dict, before: dict, after: dict,
        v1_expected_image: dict, v1_after_image: dict, proof: dict,
        *, recovery_case_id: str,
    ) -> dict:
        relative_path = self._terminal_evidence_relative_path(run_id, recovery_case_id)
        proof_dir = SAFE_HELPERS._checked_path(self.run_dir / "terminal_proofs", self.run_dir)
        path = SAFE_HELPERS._checked_path(
            self.run_dir / relative_path, self.run_dir, allow_missing_final=True,
        )
        if path.parent != proof_dir:
            raise SoakError("terminal proof path escaped its owned evidence directory")
        images = {
            "original": watch["original_image"],
            "pre_recovery": before,
            "terminal": after,
        }
        image_hashes = {key: self.soak._sha256(value) for key, value in images.items()}
        base_proof = {key: value for key, value in proof.items() if key != "raw_evidence"}
        v1_hashes = {
            "expected": self.soak._sha256(v1_expected_image),
            "after": self.soak._sha256(v1_after_image),
        }
        payload = {
            "schema_version": "r4-p5-terminal-unknown-proof/v1",
            "run_id": run_id,
            "source_case_id": watch["case_id"],
            "recovery_case_id": recovery_case_id,
            "claim": proof["claim"],
            "timestamps": {
                "deadline_utc": proof["deadline_utc"],
                "pre_recovery_at_utc": proof["pre_recovery_at_utc"],
                "observed_at_utc": proof["observed_at_utc"],
            },
            "recovery_changes": list(proof["recovery_changes"]),
            "terminal_event": proof["terminal_event"],
            "images": images,
            "image_sha256": image_hashes,
            "v1": {
                "run_id": proof["v1_run_id"],
                "expected_image": v1_expected_image,
                "after_image": v1_after_image,
                "image_sha256": v1_hashes,
            },
            "proof": base_proof,
        }
        encoded = _json_bytes(payload, pretty=True)
        if len(encoded) > MAX_TERMINAL_PROOF_BYTES:
            raise SoakError("complete terminal proof exceeds its bounded evidence size")
        _write_exclusive_json(path, payload)
        saved = _read_json(path)
        if _semantic_value_sha256(saved) != _semantic_value_sha256(payload):
            raise SoakError("terminal proof readback differed from the complete captured images")
        if (path.stat().st_size != len(encoded)
                or any(self.soak._sha256(saved["images"][key]) != image_hashes[key] for key in images)
                or any(self.soak._sha256(saved["v1"][key + "_image"]) != v1_hashes[key]
                       for key in ("expected", "after"))):
            raise SoakError("terminal proof readback failed canonical image or size verification")
        return {
            "path": relative_path,
            "sha256": _sha256_file(path),
            "bytes": path.stat().st_size,
            "image_sha256": image_hashes,
            "v1_image_sha256": v1_hashes,
        }

    def _read_verified_terminal_unknown_evidence(self, run_id: str, watch: dict, proof: dict) -> dict:
        evidence_ref = proof.get("raw_evidence")
        if not isinstance(evidence_ref, dict):
            raise SoakError("terminal proof has no persisted raw evidence reference")
        recovery_case_id = evidence_ref.get("recovery_case_id")
        expected_relative = self._terminal_evidence_relative_path(run_id, recovery_case_id)
        if evidence_ref.get("path") != expected_relative:
            raise SoakError("terminal proof raw path is not the expected owned UUID evidence path")
        proof_dir = SAFE_HELPERS._checked_path(self.run_dir / "terminal_proofs", self.run_dir)
        path = SAFE_HELPERS._checked_path(self.run_dir / expected_relative, self.run_dir)
        if path.parent != proof_dir:
            raise SoakError("terminal proof raw evidence escaped its owned evidence directory")
        size = path.stat().st_size
        if size <= 0 or size > MAX_TERMINAL_PROOF_BYTES or evidence_ref.get("bytes") != size:
            raise SoakError("terminal proof raw evidence has an invalid bounded size")
        raw_hash = _sha256_file(path)
        if evidence_ref.get("sha256") != raw_hash:
            raise SoakError("terminal proof raw evidence hash changed")
        saved = _read_json(path)
        base_proof = {key: value for key, value in proof.items() if key != "raw_evidence"}
        if (saved.get("schema_version") != "r4-p5-terminal-unknown-proof/v1"
                or saved.get("run_id") != run_id
                or saved.get("source_case_id") != watch.get("case_id")
                or saved.get("recovery_case_id") != recovery_case_id
                or saved.get("proof") != base_proof):
            raise SoakError("terminal proof raw evidence does not bind the saved case and proof")
        images = saved.get("images")
        v1 = saved.get("v1")
        if type(images) is not dict or set(images) != {"original", "pre_recovery", "terminal"}:
            raise SoakError("terminal proof raw evidence is missing a complete native image set")
        if type(v1) is not dict or set(v1) != {"run_id", "expected_image", "after_image", "image_sha256"}:
            raise SoakError("terminal proof raw evidence is missing the full v1 comparison images")
        image_hashes = {key: self.soak._sha256(images[key]) for key in images}
        v1_hashes = {
            "expected": self.soak._sha256(v1["expected_image"]),
            "after": self.soak._sha256(v1["after_image"]),
        }
        expected_timestamps = {
            "deadline_utc": proof.get("deadline_utc"),
            "pre_recovery_at_utc": proof.get("pre_recovery_at_utc"),
            "observed_at_utc": proof.get("observed_at_utc"),
        }
        if (saved.get("timestamps") != expected_timestamps
                or saved.get("claim") != proof.get("claim")
                or saved.get("recovery_changes") != proof.get("recovery_changes")
                or saved.get("terminal_event") != proof.get("terminal_event")
                or saved.get("image_sha256") != image_hashes
                or evidence_ref.get("image_sha256") != image_hashes
                or saved.get("v1", {}).get("image_sha256") != v1_hashes
                or evidence_ref.get("v1_image_sha256") != v1_hashes
                or image_hashes["terminal"] != proof.get("terminal_image_sha256")
                or v1.get("run_id") != proof.get("v1_run_id")
                or v1_hashes["expected"] != proof.get("v1_image_sha256")
                or v1_hashes["after"] != proof.get("v1_image_sha256")
                or v1_hashes["expected"] != v1_hashes["after"]):
            raise SoakError("terminal proof raw image, event, timestamp, or v1 binding failed readback")
        return saved

    def _verify_due_unknown_terminal_watches(
        self, recovery_changes: list[str], *, recovery_case_id: str | None = None,
    ) -> list[dict]:
        proofs = []
        observed_at = self.soak.utc_now()
        for run_id in self.unknown_terminal_watches:
            watch = self.unknown_terminal_watches[run_id]
            if watch.get("pre_recovery_status") != "CAPTURED":
                continue
            before = watch["pre_recovery"]
            already_terminal = before["model"]["run"]["state"] == "expired"
            try:
                after = self.soak.read_terminal_unknown_image(
                    watch["case"], invocation_journal=self.invocation_journal,
                )
                sentinel = {
                    "run_id": watch["v1_run_id"],
                    "image": watch["v1_image"],
                    "image_hash": watch["v1_image_hash"],
                }
                v1_after_image = self.soak.v1_state_image(sentinel["run_id"])
                proof = self.soak.assert_terminal_unknown_transition(
                    watch["original_image"], before, after,
                    observed_at=observed_at,
                    pre_recovery_at=datetime.fromisoformat(watch["pre_recovery_utc"]),
                    recovery_changes=recovery_changes,
                    v1_run_id=sentinel["run_id"],
                    v1_expected_image=sentinel["image"],
                    v1_after_image=v1_after_image,
                    was_terminal_before=already_terminal,
                )
                evidence_ref = self._persist_terminal_unknown_evidence(
                    run_id, watch, before, after, sentinel["image"], v1_after_image, proof,
                    recovery_case_id=recovery_case_id or watch["case_id"],
                )
                proof["raw_evidence"] = {
                    **evidence_ref,
                    "recovery_case_id": recovery_case_id or watch["case_id"],
                }
                watch.update({
                    "proof": proof,
                    "terminal_image": after,
                    "terminal_image_sha256": proof["terminal_image_sha256"],
                    "status": "PASS",
                })
                proofs.append(proof)
            except BaseException as exc:
                watch["status"] = "FAIL"
                watch["proof_error"] = {"type": type(exc).__name__, "error": str(exc)}
                raise
        return proofs

    def _audit_unknown_terminal_watches(self) -> list[dict]:
        failures = []
        for run_id, watch in self.unknown_terminal_watches.items():
            proof = watch.get("proof")
            if not isinstance(proof, dict) or proof.get("status") != "PASS":
                continue
            try:
                current = self.soak.read_terminal_unknown_image(
                    watch["case"], invocation_journal=self.invocation_journal,
                )
                if current != watch["terminal_image"]:
                    failures.append({"run_id": run_id, "error": "terminal unknown lifecycle/economic image drifted"})
                    watch["status"] = "FAIL"
                self._read_verified_terminal_unknown_evidence(run_id, watch, proof)
                sentinel = next((item for item in self.v1_sentinel_watches
                                 if item["run_id"] == watch["v1_run_id"]), None)
                if sentinel is None:
                    failures.append({"run_id": run_id, "error": "terminal proof lost its v1 sentinel binding"})
                    watch["status"] = "FAIL"
                else:
                    current_v1 = self.soak.v1_state_image(sentinel["run_id"])
                    if current_v1 != watch["v1_image"] or self.soak._sha256(current_v1) != watch["v1_image_hash"]:
                        failures.append({"run_id": run_id, "error": "v1 sentinel drifted during terminal watch"})
                        watch["status"] = "FAIL"
            except BaseException as exc:
                failures.append({"run_id": run_id, "error": str(exc)})
                watch["status"] = "FAIL"
        return failures

    def _audit_terminal_watch(self) -> None:
        audit_fails = []
        for run_id in list(self.unknown_hold_ids):
            try:
                self.soak.ChatResearchRun.objects.only("pk").get(pk=run_id)
                attempts = list(self.soak.ResearchStepAttempt.objects.filter(run_id=run_id).order_by("step_id", "ordinal"))
                final_attempts = [item for item in attempts if item.step_id == "finalize"]
                if (len(final_attempts) != 1
                        or final_attempts[0].cost_outcome not in {"unknown", "in_flight"}
                        or final_attempts[0].actual_cost is not None
                        or final_attempts[0].actual_usage is not None
                        or final_attempts[0].output_payload is not None):
                    audit_fails.append({"run_id": run_id, "error": "unknown hold disappeared or became known"})
                elif self.soak.ResearchUsageRecord.objects.filter(attempt=final_attempts[0]).exists():
                    audit_fails.append({"run_id": run_id, "error": "unknown hold gained a usage receipt"})
                if self.soak.invocation_count(self.invocation_journal, run_id) != 1:
                    audit_fails.append({"run_id": run_id, "error": "unknown hold model-entry count changed from exactly one"})
                if self.soak.ResearchSettlement.objects.filter(reservation__run_id=run_id).exists():
                    audit_fails.append({"run_id": run_id, "error": "unknown hold gained a settlement"})
                if self.soak.PublishedResearchArtifact.objects.filter(run_id=run_id).exists():
                    audit_fails.append({"run_id": run_id, "error": "unknown hold gained output"})
            except BaseException as exc:
                audit_fails.append({"run_id": run_id, "error": str(exc)})
        audit_fails.extend(self._audit_unknown_terminal_watches())
        watched_runs = list(self.completed_watch.items())
        if watched_runs:
            start = self.completed_audit_cursor % len(watched_runs)
            batch = [watched_runs[(start + offset) % len(watched_runs)]
                     for offset in range(min(64, len(watched_runs)))]
            self.completed_audit_cursor = (start + len(batch)) % len(watched_runs)
        else:
            batch = []
        for run_id, record in batch:
            try:
                case = record["case"]
                current = self.soak.persisted_witness(case, invocation_journal=self.invocation_journal)
                if self._immutable_success_image(current) != record["immutable"]:
                    audit_fails.append({"run_id": run_id, "error": "completed immutable state drifted"})
                if current["finalizer_invocations"] != 1:
                    audit_fails.append({"run_id": run_id, "error": "completed finalizer journal count changed"})
            except BaseException as exc:
                audit_fails.append({"run_id": run_id, "error": str(exc)})
        for sentinel in self.v1_sentinel_watches:
            try:
                current = self.soak.v1_state_image(sentinel["run_id"])
                if current != sentinel["image"] or self.soak._sha256(current) != sentinel["image_hash"]:
                    audit_fails.append({"run_id": sentinel["run_id"], "error": "v1 sentinel changed during native-only audits"})
            except BaseException as exc:
                audit_fails.append({"run_id": sentinel["run_id"], "error": str(exc)})
        self.last_audit_utc = _utc_now().isoformat()
        self._event("terminal_hold_and_completion_audit", {
            "unknown_hold_count": len(self.unknown_hold_ids),
            "completed_count": len(self.completed_watch),
            "completed_batch_ids": [run_id for run_id, _record in batch],
            "v1_sentinel_count": len(self.v1_sentinel_watches),
            "failures": audit_fails,
        })
        if audit_fails:
            self._record_failure("P5_12_terminal_holds_and_v1_sentinel", self._next_case_id("P5_12"),
                                 AssertionError("terminal economic audit found drift"), {"failures": audit_fails})
        self.update_progress()

    def _run_v1_sentinel_case(self, case, family_case_id):
        family = "P5_12_terminal_holds_and_v1_sentinel"
        if self.runtime_effects_suppressed or self.stop_requested.is_set():
            self.record_not_run(family, {"reason": "owned runtime shutdown suppressed v1 sentinel effects"})
            return
        if not self._refresh_allocation_latch():
            self._record_case(family, family_case_id, "NOT_RUN", {}, detail={
                "reason": "latched resource cap suppresses new v1 sentinel admission",
            })
            return
        try:
            sentinel_authority = self.soak.synthetic_authority_for_slot(V1_SENTINEL_OWNER_SLOT)
            witness = self.soak.audit_hold_and_v1_sentinel(
                case,
                invocation_journal=self.invocation_journal,
                v1_authority=sentinel_authority,
            )
            self.v1_sentinel_watches.append({
                "run_id": witness["v1_sentinel_run_id"],
                "image": witness["v1_image"],
                "image_hash": witness["v1_image_hash_at_admission"],
            })
            unknown_watch = self.unknown_terminal_watches.get(case.run_id)
            if unknown_watch is not None:
                unknown_watch.update({
                    "v1_run_id": witness["v1_sentinel_run_id"],
                    "v1_image": witness["v1_image"],
                    "v1_image_hash": witness["v1_image_hash_at_admission"],
                })
            self._record_case(family, family_case_id, "PASS", witness, detail={"run_id": case.run_id})
        except BaseException as exc:
            self._record_failure(family, family_case_id, exc)

    def _child_environment(self) -> dict[str, str]:
        environment = _safe_runtime_environment(pg_port=self.port)
        _ensure_child_env(environment)
        return environment

    def _wait_owned_child_ack(self, process, ack_path: Path, *, timeout_seconds: float) -> dict:
        stop = time.monotonic() + timeout_seconds
        while time.monotonic() < stop:
            self._check_runtime_stop()
            if ack_path.exists():
                return _read_json(ack_path)
            if process.poll() is not None:
                raise SoakError(f"owned crash child exited before its boundary ACK ({process.returncode})")
            self.update_progress()
            self.stop_requested.wait(0.5)
        raise SoakError("owned crash child did not reach its boundary within the bounded wait")

    def _bind_owned_interpreter(self, process, owned, args, ack):
        interpreter = _open_verified_interpreter_handle(
            process,
            interpreter_pid=ack["pid"],
            expected_args=[str(item) for item in args],
            ack_at_utc=ack["at_utc"],
        )
        try:
            with self.owned_child_lock:
                matches = [
                    index for index, (record, handle) in enumerate(
                        zip(self.owned_children, self.owned_child_handles)
                    ) if record is owned and handle is process
                ]
                if len(matches) != 1:
                    raise SoakError("owned interpreter could not be bound to one stable launcher registry slot")
                index = matches[0]
                if len(self.owned_interpreter_handles) != len(self.owned_children):
                    raise SoakError("owned launcher/interpreter registry lengths differ during identity binding")
                if self.owned_interpreter_handles[index] is not None:
                    raise SoakError("owned launcher registry slot already has an interpreter handle")
                self.owned_interpreter_handles[index] = interpreter
                owned.update({
                    "interpreter_pid": interpreter.pid,
                    "interpreter_creation_filetime_100ns": interpreter.creation_filetime,
                    "interpreter_parent_pid": interpreter.identity["parent_pid"],
                    "interpreter_image_path": interpreter.identity["image_path"],
                    "interpreter_argv_sha256": hashlib.sha256(
                        _json_bytes(interpreter.identity["argv"])
                    ).hexdigest(),
                    "ack_at_utc": ack["at_utc"],
                    "interpreter_identity_status": "BOUND",
                    "interpreter_reaped": False,
                    "interpreter_handle_closed": False,
                    "same_pid_alias": interpreter.pid == process.pid,
                })
        except BaseException:
            interpreter.close()
            raise
        return interpreter

    def _terminate_owned_pair(self, process, owned, interpreter, *, expected_kill: bool) -> dict:
        """Terminate and reap only the bound interpreter and its exact Popen launcher."""
        errors = []
        # The component lock makes the wait-result copy and CloseHandle one
        # atomic transition relative to progress/resource readers. It is
        # released before launcher reap so the still-live launcher remains
        # visible and measurable during that interval.
        with self.owned_child_lock:
            if interpreter is None:
                errors.append("actual interpreter identity was never bound from a valid ACK")
            else:
                try:
                    interpreter_exit = interpreter.poll()
                    if interpreter_exit is None:
                        identity_ok, reason = _verify_bound_interpreter_identity(process, interpreter, owned)
                        if not identity_ok:
                            raise SoakError(reason)
                        if not expected_kill:
                            owned["interpreter_cleanup_kill"] = True
                        interpreter.kill()
                        interpreter_exit = interpreter.wait(timeout=10)
                        if not expected_kill:
                            errors.append("actual interpreter survived its boundary and was killed during cleanup")
                    elif expected_kill:
                        errors.append("actual interpreter exited before the supervised boundary kill")
                    owned["interpreter_exit_code"] = interpreter_exit
                    owned["interpreter_reaped"] = interpreter_exit is not None
                    if interpreter_exit is not None:
                        try:
                            interpreter.close()
                            owned["interpreter_handle_closed"] = True
                        except BaseException as exc:
                            errors.append(f"actual interpreter handle could not be closed: {type(exc).__name__}: {exc}")
                except (OSError, subprocess.TimeoutExpired, SoakError) as exc:
                    errors.append(f"actual interpreter was not proven reaped: {type(exc).__name__}: {exc}")
                except BaseException as exc:
                    errors.append(f"actual interpreter handle failed: {type(exc).__name__}: {exc}")

        try:
            launcher_creation = _owned_process_creation_filetime(process)
            launcher_identity_ok = (
                process.pid == owned.get("launcher_pid")
                and launcher_creation is not None
                and launcher_creation == owned.get("windows_creation_filetime_100ns")
            )
            launcher_exit = process.poll()
            if launcher_exit is None:
                if not launcher_identity_ok:
                    raise SoakError("exact Popen launcher creation identity could not be revalidated")
                if not expected_kill:
                    with self.owned_child_lock:
                        owned["launcher_cleanup_kill"] = True
                process.kill()
                launcher_exit = process.wait(timeout=10)
                if not expected_kill:
                    errors.append("Popen launcher survived its boundary and was killed during cleanup")
            elif not launcher_identity_ok:
                errors.append("terminal Popen launcher creation identity could not be revalidated")
            with self.owned_child_lock:
                owned["launcher_exit_code"] = launcher_exit
                owned["launcher_reaped"] = launcher_exit is not None
                owned["exit_code"] = launcher_exit
        except (OSError, subprocess.TimeoutExpired, SoakError) as exc:
            errors.append(f"Popen launcher was not proven reaped: {type(exc).__name__}: {exc}")
        except BaseException as exc:
            errors.append(f"Popen launcher handle failed: {type(exc).__name__}: {exc}")

        with self.owned_child_lock:
            owned["reaped"] = bool(owned.get("launcher_reaped") and owned.get("interpreter_reaped"))
            owned["ended_utc"] = _utc_now().isoformat()
            owned["expected_kill"] = bool(expected_kill and owned["reaped"])
            if errors:
                owned["reap_errors"] = list(errors)
            reaped = owned["reaped"]
        return {"reaped": reaped, "errors": errors}

    def _spawn_registered_launcher(self, args, *, cwd, env, stdout, owned, spawn_state):
        """Keep a successful Popen accounted before any fallible identity query."""
        child_id = owned["child_id"]
        with self.owned_child_lock:
            pending = {
                "child_id": child_id,
                "process": None,
                "record": owned,
                "status": "PENDING_POPEN",
            }
            if child_id in self.owned_spawn_uncertainties:
                raise SoakError("owned spawn uncertainty key already exists")
            self.owned_spawn_uncertainties[child_id] = pending
            try:
                process = subprocess.Popen(
                    args,
                    cwd=cwd,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=stdout,
                    stderr=subprocess.STDOUT,
                    creationflags=NO_WINDOW,
                    close_fds=True,
                )
            except BaseException:
                if self.owned_spawn_uncertainties.get(child_id) is pending:
                    del self.owned_spawn_uncertainties[child_id]
                raise

            # The dict slot and prebuilt run row already exist. Retain the
            # returned exact Popen object before reading PID/creation metadata.
            pending["process"] = process
            pending["status"] = "SPAWNED_UNBOUND"
            spawn_state["process"] = process
            owned["spawn_accounting_status"] = "SPAWNED_UNBOUND"
            with self.control_lock:
                self.owned_children.append(owned)
                self.owned_child_handles.append(process)
                self.owned_interpreter_handles.append(None)
                if len([item for item in self.owned_children if not item["reaped"]]) > MAX_OWNED_SCENARIO_CHILDREN:
                    raise SoakError("owned scenario child cap exceeded")

            launcher_pid = process.pid
            if type(launcher_pid) is not int or launcher_pid <= 0:
                raise SoakError("successful Popen returned an invalid launcher PID")
            owned["pid"] = launcher_pid
            owned["launcher_pid"] = launcher_pid
            creation = _owned_process_creation_filetime(process)
            if not isinstance(creation, str) or not creation:
                raise SoakError("successful Popen launcher creation identity is unavailable")
            owned["windows_creation_filetime_100ns"] = creation
            owned["spawn_accounting_status"] = "LAUNCHER_BOUND_INTERPRETER_PENDING"
            pending["status"] = "LAUNCHER_BOUND_INTERPRETER_PENDING"
            if self.owned_spawn_uncertainties.get(child_id) is not pending:
                raise SoakError("owned spawn uncertainty changed during launcher binding")
            del self.owned_spawn_uncertainties[child_id]
            return process

    def _launch_and_kill_boundary(self, case, *, phase: str) -> dict:
        self._check_runtime_stop()
        if not self._refresh_allocation_latch():
            raise ResourceCapStop("latched resource cap suppresses a new owned crash child")
        active_crash_children = sum(
            1 for item in self.owned_children
            if item.get("phase") in {"after_dispatch", "after_confirmed", "after_publish"} and not item["reaped"]
        )
        if active_crash_children >= MAX_OWNED_CRASH_CHILDREN:
            raise SoakError("P5 permits only one concurrently active owned crash child")
        child_id = str(uuid4())
        child_dir = self.run_dir / "children" / child_id
        SAFE_HELPERS._checked_path(child_dir, self.run_dir / "children", allow_missing_final=True)
        child_dir.mkdir()
        ack_path = child_dir / "ack.json"
        log_path = child_dir / "child.log"
        nonce = str(uuid4())
        child_script = ROOT / "scripts" / "r4_native_v2_crash_child.py"
        source_spec_raw = json.dumps(case.source_spec.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if len(source_spec_raw) > 20000:
            raise SoakError("synthetic source specification exceeds child argument bound")
        args = [
            str(VENV_PYTHON), str(child_script),
            "--run-id", case.run_id,
            "--phase", phase,
            "--nonce", nonce,
            "--run-dir", str(self.run_dir),
            "--child-dir", str(child_dir),
            "--ack-path", str(ack_path),
            "--journal-path", str(self.invocation_journal),
            "--source-spec", source_spec_raw,
            "--pause-timeout-seconds", "1800",
        ]
        child_env = self._child_environment()
        child_script_hash = _sha256_file(child_script)
        opened_log = log_path.open("xb")
        interpreter = None
        spawn_state = {}
        owned = {
            "pid": None,
            "launcher_pid": None,
            "windows_creation_filetime_100ns": None,
            "child_id": child_id,
            "run_id": case.run_id,
            "phase": phase,
            "nonce": nonce,
            "script_sha256": child_script_hash,
            "source_spec_sha256": hashlib.sha256(source_spec_raw.encode("utf-8")).hexdigest(),
            "started_utc": _utc_now().isoformat(),
            "child_dir": child_dir.relative_to(self.run_dir).as_posix(),
            "log_path": log_path.relative_to(self.run_dir).as_posix(),
            "ack_path": ack_path.relative_to(self.run_dir).as_posix(),
            "reaped": False,
            "launcher_reaped": False,
            "interpreter_reaped": False,
            "interpreter_identity_status": "PENDING_ACK",
            "spawn_accounting_status": "PENDING_SPAWN",
        }
        try:
            self._check_runtime_stop()
            process = self._spawn_registered_launcher(
                args, cwd=BACKEND, env=child_env, stdout=opened_log,
                owned=owned, spawn_state=spawn_state,
            )
        except BaseException as original_exc:
            process = spawn_state.get("process")
            if process is not None:
                # If metadata binding failed, exact Popen ownership remains
                # represented but interpreter identity is unknown. This call
                # may reap only when the stored launcher identity verifies;
                # the uncertainty row remains until binding completed.
                pair_result = self._terminate_owned_pair(
                    process, owned, None, expected_kill=False,
                )
                if pair_result["errors"]:
                    with self.owned_child_lock:
                        owned["spawn_binding_reap_errors"] = list(pair_result["errors"])
            opened_log.close()
            self._best_effort_event("owned_child_spawn_binding_failed", {
                **owned, "original_error_type": type(original_exc).__name__,
                "original_error": str(original_exc),
            })
            raise
        self._event("owned_child_started", owned)
        self.update_progress()
        try:
            ack = self._wait_owned_child_ack(process, ack_path, timeout_seconds=60)
            expected_stage = {
                "after_dispatch": "after_dispatch_after_model_entry",
                "after_confirmed": "after_confirmed",
                "after_publish": "after_publish",
            }[phase]
            required_ack_fields = {
                "schema_version", "nonce", "run_id", "attempt_id", "stage", "pid", "at_utc",
                "script_sha256", "source_spec_sha256", "witness",
            }
            if (set(ack) != required_ack_fields
                    or ack.get("schema_version") != "r4-p5-owned-child-ack/v1"
                    or ack.get("nonce") != nonce or ack.get("run_id") != case.run_id
                    or type(ack.get("pid")) is not int or ack.get("pid", 0) <= 0
                    or ack.get("stage") != expected_stage or ack.get("script_sha256") != child_script_hash
                    or not isinstance(ack.get("witness"), dict)):
                raise SoakError("owned crash child ACK did not match the immutable run-bound launch contract")
            expected_attempt = phase in {"after_dispatch", "after_confirmed"}
            if expected_attempt != (isinstance(ack.get("attempt_id"), str) and bool(ack.get("attempt_id"))):
                raise SoakError("owned crash child ACK has an invalid boundary attempt identity")
            expected_source_hash = hashlib.sha256(source_spec_raw.encode("utf-8")).hexdigest()
            if ack.get("source_spec_sha256") != expected_source_hash or owned.get("source_spec_sha256") != expected_source_hash:
                raise SoakError("owned crash child ACK source specification hash changed")
            expected_child_options = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
            expected_child_options.add_argument("--run-id", required=True)
            expected_child_options.add_argument("--phase", choices=("after_dispatch", "after_confirmed", "after_publish"), required=True)
            expected_child_options.add_argument("--nonce", required=True)
            expected_child_options.add_argument("--run-dir", required=True)
            expected_child_options.add_argument("--child-dir", required=True)
            expected_child_options.add_argument("--ack-path", required=True)
            expected_child_options.add_argument("--journal-path", required=True)
            expected_child_options.add_argument("--source-spec", required=True)
            expected_child_options.add_argument("--pause-timeout-seconds", type=int, required=True)
            try:
                expected_parsed = expected_child_options.parse_args([str(item) for item in args][2:])
            except SystemExit as exc:
                raise SoakError("parent-owned arguments do not parse as the bounded crash-child contract") from exc
            if (expected_parsed.run_id != case.run_id or expected_parsed.phase != phase
                    or expected_parsed.nonce != nonce
                    or Path(expected_parsed.run_dir).resolve(strict=True) != self.run_dir.resolve(strict=True)
                    or Path(expected_parsed.child_dir).resolve(strict=True) != child_dir.resolve(strict=True)
                    or Path(expected_parsed.ack_path).resolve(strict=False) != ack_path.resolve(strict=False)
                    or Path(expected_parsed.journal_path).resolve(strict=True) != self.invocation_journal.resolve(strict=True)
                    or expected_parsed.source_spec != source_spec_raw
                    or hashlib.sha256(expected_parsed.source_spec.encode("utf-8")).hexdigest() != expected_source_hash
                    or expected_parsed.pause_timeout_seconds != 1800):
                raise SoakError("parent-owned crash-child arguments do not bind exact paths and source payload")
            interpreter = self._bind_owned_interpreter(process, owned, args, ack)
            if interpreter.poll() is not None:
                raise SoakError("owned interpreter exited before independent PostgreSQL verification")
            database_witness = self._independent_boundary_witness(case, phase)
            witnessed_attempts = [item for item in database_witness["attempts"] if item["step_id"] == "finalize"]
            if expected_attempt and (
                len(witnessed_attempts) != 1 or ack.get("attempt_id") != witnessed_attempts[0]["id"]
            ):
                raise SoakError("owned child ACK attempt does not match the independently read committed row")
            if phase == "after_dispatch" and (
                ack.get("witness", {}).get("model_entry_count") != 1
                or database_witness.get("finalizer_invocations") != 1
            ):
                raise SoakError("dispatch-loss ACK or independent journal check lacks exactly one model entry")
            # Kill the ACK-bound interpreter through its independently opened
            # exact-process handle, then separately reap the launcher Popen.
            pair_result = self._terminate_owned_pair(
                process, owned, interpreter, expected_kill=True,
            )
            if pair_result["errors"] or not pair_result["reaped"]:
                raise SoakError(
                    "owned launcher/interpreter boundary was not fully reaped: "
                    + "; ".join(pair_result["errors"])
                )
            opened_log.close()
            self._event("owned_child_killed_and_reaped", {**owned, "ack": ack, "database_witness": database_witness})
            return {
                "ack": ack, "database_witness": database_witness,
                "exit_code": owned.get("interpreter_exit_code"),
                "launcher_exit_code": owned.get("launcher_exit_code"),
                "owned_child": dict(owned),
            }
        except BaseException as original_exc:
            if interpreter is None:
                with self.owned_child_lock:
                    slots = [
                        index for index, (record, handle) in enumerate(
                            zip(self.owned_children, self.owned_child_handles)
                        ) if record is owned and handle is process
                    ]
                    interpreter = (self.owned_interpreter_handles[slots[0]]
                                   if len(slots) == 1 and slots[0] < len(self.owned_interpreter_handles)
                                   else None)
            pair_result = self._terminate_owned_pair(
                process, owned, interpreter, expected_kill=False,
            )
            if pair_result["errors"]:
                self._note_cleanup_failure(
                    "owned_boundary_pair_reap",
                    SoakError("; ".join(pair_result["errors"])),
                )
            opened_log.close()
            self._best_effort_event("owned_child_boundary_failed", {
                **owned, "original_error_type": type(original_exc).__name__,
                "original_error": str(original_exc),
            })
            raise

    def _reap_owned_children(self) -> dict:
        failures = []
        if not self.owned_child_lock.acquire(timeout=5):
            result = {
                "status": "FAIL", "owned_count": len(self.owned_children),
                "reaped_count": sum(1 for item in self.owned_children if item.get("reaped")),
                "safe_to_stop": False,
                "failures": [{"error": "owned process registry lock remained busy for five seconds"}],
            }
            self._note_cleanup_failure("owned_process_reap", SoakError(json.dumps(result, sort_keys=True)))
            return result
        try:
            launchers = list(self.owned_child_handles)
            interpreters = list(self.owned_interpreter_handles)
            records = list(self.owned_children)
            uncertainties = dict(getattr(self, "owned_spawn_uncertainties", {}))
        finally:
            self.owned_child_lock.release()

        if uncertainties:
            failures.append({
                "error": "one or more successful owned spawns remain unbound or uncertain",
                "spawn_ids": sorted(uncertainties),
                "spawn_statuses": {
                    key: value.get("status", "UNKNOWN") for key, value in uncertainties.items()
                },
            })

        registry_complete = len(launchers) == len(records) == len(interpreters)
        if not registry_complete:
            failures.append({
                "error": "owned record, launcher and interpreter registry lengths differ",
                "record_count": len(records), "launcher_count": len(launchers),
                "interpreter_count": len(interpreters),
            })

        pair_identity = []
        launcher_terminal = []
        interpreter_terminal = []
        seen_launcher_handles = set()
        seen_interpreter_handles = set()
        seen_launcher_pids = set()
        seen_interpreter_pids = set()

        for index, owned in enumerate(records):
            process = launchers[index] if index < len(launchers) else None
            interpreter = interpreters[index] if index < len(interpreters) else None
            launcher_identity_ok = False
            interpreter_identity_ok = False

            if process is None:
                failures.append({"index": index, "error": "owned Popen launcher handle is missing"})
            else:
                try:
                    launcher_pid = process.pid
                    launcher_creation = _owned_process_creation_filetime(process)
                    launcher_identity_ok = (
                        id(process) not in seen_launcher_handles
                        and launcher_pid not in seen_launcher_pids
                        and launcher_pid == owned.get("launcher_pid", owned.get("pid"))
                        and launcher_pid == owned.get("pid")
                        and launcher_creation is not None
                        and launcher_creation == owned.get("windows_creation_filetime_100ns")
                    )
                    seen_launcher_handles.add(id(process))
                    seen_launcher_pids.add(launcher_pid)
                except BaseException as exc:
                    failures.append({
                        "index": index,
                        "error": f"owned Popen launcher identity could not be proven: {type(exc).__name__}: {exc}",
                    })
                if not launcher_identity_ok:
                    failures.append({
                        "index": index, "pid": getattr(process, "pid", None),
                        "error": "owned Popen launcher handle does not match its unique recorded identity",
                    })

            if interpreter is None:
                failures.append({"index": index, "error": "ACK-bound interpreter handle is missing"})
            else:
                try:
                    interpreter_pid = interpreter.pid
                    interpreter_creation = interpreter.creation_filetime
                    stored_identity = interpreter.identity
                    interpreter_identity_ok = (
                        id(interpreter) not in seen_interpreter_handles
                        and interpreter_pid not in seen_interpreter_pids
                        and owned.get("interpreter_identity_status") == "BOUND"
                    )
                    interpreter_identity_ok = bool(
                        interpreter_identity_ok
                        and interpreter_pid == owned.get("interpreter_pid")
                        and interpreter_creation == owned.get("interpreter_creation_filetime_100ns")
                        and stored_identity.get("pid") == interpreter_pid
                        and stored_identity.get("creation_filetime_100ns") == interpreter_creation
                        and stored_identity.get("parent_pid") == owned.get("interpreter_parent_pid")
                        and _same_existing_file(stored_identity.get("image_path", ""),
                                                owned.get("interpreter_image_path", ""))
                        and hashlib.sha256(_json_bytes(stored_identity.get("argv"))).hexdigest()
                        == owned.get("interpreter_argv_sha256")
                    )
                    if launcher_identity_ok and interpreter_pid == process.pid:
                        interpreter_identity_ok = bool(
                            interpreter_identity_ok
                            and owned.get("same_pid_alias") is True
                            and interpreter_creation == owned.get("windows_creation_filetime_100ns")
                        )
                    elif launcher_identity_ok:
                        try:
                            interpreter_identity_ok = bool(
                                interpreter_identity_ok
                                and owned.get("same_pid_alias") is False
                                and stored_identity.get("parent_pid") == process.pid
                                and _filetime_ticks(owned["windows_creation_filetime_100ns"])
                                < _filetime_ticks(interpreter_creation)
                                <= _utc_filetime_ticks(owned["ack_at_utc"])
                            )
                        except (KeyError, TypeError, ValueError, SoakError):
                            interpreter_identity_ok = False
                    seen_interpreter_handles.add(id(interpreter))
                    seen_interpreter_pids.add(interpreter_pid)
                except BaseException as exc:
                    failures.append({
                        "index": index,
                        "error": f"ACK-bound interpreter identity could not be proven: {type(exc).__name__}: {exc}",
                    })
                if not interpreter_identity_ok:
                    failures.append({
                        "index": index, "pid": getattr(interpreter, "pid", None),
                        "error": "ACK-bound interpreter does not match its exact launcher/creation/image/argv proof",
                    })

            pair_identity.append(launcher_identity_ok and interpreter_identity_ok)

            # A verified, open interpreter handle is the only authority used
            # to stop the executing process. If the handle's identity or
            # liveness is unknown, leave it open and retain the PG cluster.
            with self.owned_child_lock:
                interpreter_done = False
                if interpreter is not None and interpreter_identity_ok:
                    try:
                        if getattr(interpreter, "_closed", False):
                            interpreter_done = (
                                owned.get("interpreter_reaped") is True
                                and owned.get("interpreter_handle_closed") is True
                                and type(owned.get("interpreter_exit_code")) is int
                            )
                        else:
                            interpreter_exit = interpreter.poll()
                            if interpreter_exit is None:
                                revalidated, reason = _verify_bound_interpreter_identity(process, interpreter, owned)
                                if not revalidated:
                                    raise SoakError(reason)
                                owned["interpreter_cleanup_kill"] = True
                                interpreter.kill()
                                interpreter_exit = interpreter.wait(timeout=10)
                                failures.append({
                                    "index": index, "pid": interpreter.pid,
                                    "error": "actual interpreter survived its boundary and was killed during cleanup",
                                })
                            owned["interpreter_exit_code"] = interpreter_exit
                            owned["interpreter_reaped"] = interpreter_exit is not None
                            if interpreter_exit is not None:
                                interpreter.close()
                                owned["interpreter_handle_closed"] = True
                                interpreter_done = True
                        if not interpreter_done:
                            failures.append({
                                "index": index, "pid": getattr(interpreter, "pid", None),
                                "error": "actual interpreter liveness or handle closure is not proven",
                            })
                    except (OSError, subprocess.TimeoutExpired, SoakError) as exc:
                        failures.append({
                            "index": index, "pid": getattr(interpreter, "pid", None),
                            "error": f"actual interpreter could not be safely reaped: {type(exc).__name__}: {exc}",
                        })
                    except BaseException as exc:
                        failures.append({
                            "index": index, "pid": getattr(interpreter, "pid", None),
                            "error": f"actual interpreter handle inspection failed: {type(exc).__name__}: {exc}",
                        })
                elif interpreter is not None and getattr(interpreter, "_closed", False):
                    # A previously signaled handle may be closed only after its
                    # exact wait result was durably copied into this run-local row.
                    interpreter_done = (
                        owned.get("interpreter_reaped") is True
                        and owned.get("interpreter_handle_closed") is True
                        and type(owned.get("interpreter_exit_code")) is int
                    )

            launcher_done = False
            if process is not None:
                try:
                    launcher_exit = process.poll()
                    if launcher_exit is None:
                        if not launcher_identity_ok:
                            raise SoakError("exact Popen launcher identity is unknown; refusing launcher kill")
                        with self.owned_child_lock:
                            owned["launcher_cleanup_kill"] = True
                        process.kill()
                        launcher_exit = process.wait(timeout=10)
                        failures.append({
                            "index": index, "pid": process.pid,
                            "error": "Popen launcher survived its boundary and was killed during cleanup",
                        })
                    with self.owned_child_lock:
                        owned["launcher_exit_code"] = launcher_exit
                        owned["exit_code"] = owned.get("interpreter_exit_code")
                        owned["launcher_reaped"] = launcher_exit is not None
                    launcher_done = launcher_exit is not None and process.returncode == launcher_exit
                    if not launcher_done:
                        failures.append({
                            "index": index, "pid": process.pid,
                            "error": "Popen launcher terminal state is not proven by its exact handle",
                        })
                except (OSError, subprocess.TimeoutExpired, SoakError) as exc:
                    failures.append({
                        "index": index, "pid": getattr(process, "pid", None),
                        "error": f"Popen launcher could not be safely reaped: {type(exc).__name__}: {exc}",
                    })
                except BaseException as exc:
                    failures.append({
                        "index": index, "pid": getattr(process, "pid", None),
                        "error": f"Popen launcher handle inspection failed: {type(exc).__name__}: {exc}",
                    })

            with self.owned_child_lock:
                owned["launcher_reaped"] = bool(owned.get("launcher_reaped") or launcher_done)
                owned["interpreter_reaped"] = bool(owned.get("interpreter_reaped") or interpreter_done)
                owned["reaped"] = bool(owned["launcher_reaped"] and owned["interpreter_reaped"])
                owned["ended_utc"] = owned.get("ended_utc") or _utc_now().isoformat()
            launcher_terminal.append(launcher_done)
            interpreter_terminal.append(interpreter_done)

        registry_stable = False
        if self.owned_child_lock.acquire(timeout=5):
            try:
                current_launchers = list(self.owned_child_handles)
                current_interpreters = list(self.owned_interpreter_handles)
                current_records = list(self.owned_children)
                current_uncertainties = dict(getattr(self, "owned_spawn_uncertainties", {}))
                registry_stable = (
                    len(current_launchers) == len(launchers)
                    and len(current_interpreters) == len(interpreters)
                    and len(current_records) == len(records)
                    and all(current is original for current, original in zip(current_launchers, launchers))
                    and all(current is original for current, original in zip(current_interpreters, interpreters))
                    and all(current is original for current, original in zip(current_records, records))
                    and set(current_uncertainties) == set(uncertainties)
                    and all(current_uncertainties[key] is original for key, original in uncertainties.items())
                )
            finally:
                self.owned_child_lock.release()
        if not registry_stable:
            failures.append({"error": "launcher/interpreter registry changed or could not be revalidated after reap"})

        safe_to_stop = (
            registry_complete and registry_stable and not uncertainties
            and len(pair_identity) == len(records) and all(pair_identity)
            and len(launcher_terminal) == len(records) and all(launcher_terminal)
            and len(interpreter_terminal) == len(records) and all(interpreter_terminal)
        )
        result = {
            "status": "PASS" if not failures and all(item.get("reaped") is True for item in records) else "FAIL",
            "owned_count": len(records),
            "launcher_reaped_count": sum(bool(item.get("launcher_reaped")) for item in records),
            "interpreter_reaped_count": sum(bool(item.get("interpreter_reaped")) for item in records),
            "reaped_count": sum(1 for item in records if item.get("reaped") is True),
            "safe_to_stop": safe_to_stop,
            "registry_complete": registry_complete,
            "registry_stable": registry_stable,
            "pending_spawn_uncertainties": sorted(uncertainties),
            "failures": failures,
        }
        if result["status"] != "PASS":
            self._note_cleanup_failure("owned_process_reap", SoakError(json.dumps(result, sort_keys=True)))
        return result

    def _independent_boundary_witness(self, case, phase: str) -> dict:
        from django.db import close_old_connections
        close_old_connections()
        run = self.soak.ChatResearchRun.objects.get(pk=case.run_id)
        attempts = list(self.soak.ResearchStepAttempt.objects.filter(run_id=case.run_id).order_by("step_id", "ordinal"))
        checkpoints = list(self.soak.ResearchCheckpoint.objects.filter(run_id=case.run_id).order_by("sequence"))
        if phase == "after_dispatch":
            final = self.soak.ResearchStepAttempt.objects.get(run_id=case.run_id, step_id="finalize")
            load = self.soak.ResearchStepAttempt.objects.get(run_id=case.run_id, step_id="load-prepared")
            if (final.cost_outcome not in {"in_flight", "unknown"} or final.actual_cost is not None
                    or final.actual_usage is not None or final.output_payload is not None
                    or final.state != "in_flight"):
                raise SoakError("dispatch pause did not preserve a genuinely unknown in-flight final attempt")
            if [(item.step_id, item.ordinal) for item in attempts] != [("finalize", 1), ("load-prepared", 1)]:
                raise SoakError("dispatch pause created an unexpected attempt record")
            if load.cost_outcome != "confirmed" or len(checkpoints) != 1 or checkpoints[0].payload["completed_step_ids"] != ["load-prepared"]:
                raise SoakError("dispatch pause lacks the durable load receipt and single load checkpoint")
            if self.soak.ResearchUsageRecord.objects.filter(attempt=final).exists():
                raise SoakError("unknown final dispatch already has a usage receipt")
            if self.soak.invocation_count(self.invocation_journal, case.run_id) != 1:
                raise SoakError("dispatch-loss pause lacks exactly one fsynced model-entry journal marker")
        elif phase == "after_confirmed":
            final = self.soak.ResearchStepAttempt.objects.get(run_id=case.run_id, step_id="finalize")
            if (final.cost_outcome != "confirmed" or final.actual_cost != 0 or final.actual_usage is None
                    or final.output_payload is None or self.soak.ResearchUsageRecord.objects.filter(attempt=final).count() != 1):
                raise SoakError("confirmed receipt process-loss boundary is not durable")
            if len(checkpoints) != 1 or checkpoints[0].payload["completed_step_ids"] != ["load-prepared"]:
                raise SoakError("confirmed receipt pause occurred after final checkpoint")
            if self.soak.invocation_count(self.invocation_journal, case.run_id) != 1:
                raise SoakError("confirmed receipt boundary has an invalid invocation count")
        elif phase == "after_publish":
            artifact = self.soak.PublishedResearchArtifact.objects.get(run_id=case.run_id)
            settlements = self.soak.ResearchSettlement.objects.filter(reservation__run_id=case.run_id)
            if run.state != "completed" or settlements.count() != 1 or self.soak.ResearchEvent.objects.filter(run_id=case.run_id, event_type="completed").count() != 1:
                raise SoakError("publication boundary did not commit exactly once")
            if self.soak.invocation_count(self.invocation_journal, case.run_id) != 1:
                raise SoakError("publication boundary has an invalid model-entry count")
        else:
            raise SoakError("unknown process-loss boundary")
        return {
            "run_id": case.run_id,
            "run_state": run.state,
            "lease_until": run.lease_until.isoformat() if run.lease_until else None,
            "deadline": run.deadline.isoformat(),
            "attempts": [{
                "id": str(item.pk), "step_id": item.step_id, "ordinal": item.ordinal,
                "state": item.state, "cost_outcome": item.cost_outcome,
                "allowance": str(item.allowance), "allocated_usage": item.allocated_usage,
                "actual_cost": str(item.actual_cost) if item.actual_cost is not None else None,
                "actual_usage": item.actual_usage, "output_hash": _semantic_value_sha256(item.output_payload) if item.output_payload is not None else None,
                "provider_receipt_hash": _semantic_value_sha256(item.provider_receipt) if item.provider_receipt is not None else None,
                "usage_rows": self.soak.ResearchUsageRecord.objects.filter(attempt=item).count(),
            } for item in attempts],
            "checkpoint_completed": [item.payload["completed_step_ids"] for item in checkpoints],
            "artifact": None if phase != "after_publish" else {"id": str(artifact.pk), "content_hash": artifact.content_hash},
            "settlement_count": self.soak.ResearchSettlement.objects.filter(reservation__run_id=case.run_id).count(),
            "finalizer_invocations": self.soak.invocation_count(self.invocation_journal, case.run_id),
        }

    def _wait_actual_lease_expiry(self, case, *, reserve_seconds: float = 15.0) -> dict:
        run = self.soak.ChatResearchRun.objects.get(pk=case.run_id)
        lease_until = run.lease_until
        if lease_until is None:
            raise SoakError("lost-worker run has no durable lease expiry")
        deadline = run.deadline
        start_utc, start_monotonic = _utc_now(), time.monotonic()
        if lease_until >= deadline:
            raise SoakError("lease expiry is not before the unchanged job deadline")
        while True:
            now = _utc_now()
            mono_elapsed = time.monotonic() - start_monotonic
            utc_elapsed = (now - start_utc).total_seconds()
            if abs(utc_elapsed - mono_elapsed) > 5.0:
                raise SoakError("wall clock drift exceeded the five-second audit bound")
            if now >= lease_until:
                break
            if now >= deadline - timedelta(seconds=reserve_seconds):
                raise SoakError("insufficient real deadline margin remains for typed recovery")
            wait_seconds = min(20.0, max(0.2, (lease_until - now).total_seconds()))
            self.next_deadlines = [{"case_run_id": case.run_id, "lease_until_utc": lease_until.isoformat(), "kind": "actual_lease_expiry"}]
            self.update_progress()
            if self.stop_requested.wait(wait_seconds):
                raise OwnedRuntimeStop("owned runtime shutdown interrupted the real lease-expiry wait")
        return {
            "lease_until_utc": lease_until.isoformat(),
            "recovery_started_utc": _utc_now().isoformat(),
            "wait_utc_seconds": round((_utc_now() - start_utc).total_seconds(), 3),
            "wait_monotonic_seconds": round(time.monotonic() - start_monotonic, 3),
            "unchanged_deadline_utc": deadline.isoformat(),
            "remaining_deadline_seconds": round((deadline - _utc_now()).total_seconds(), 3),
        }

    def _run_os_loss_case(self, family: str, phase: str, *, owner_slot: int, seed: int) -> tuple[object, dict]:
        if self.runtime_effects_suppressed or self.stop_requested.is_set():
            self.record_not_run(family, {"phase": phase, "reason": "owned runtime shutdown suppressed new process-loss effects"})
            return None, {}
        if not self._refresh_allocation_latch():
            self.record_not_run(family, {"phase": phase, "reason": "latched resource cap suppresses new process-loss case"})
            return None, {}
        case_id = self._next_case_id(family)
        case = None
        try:
            case = self._case(family, owner_slot=owner_slot, seed=seed)
            child = self._launch_and_kill_boundary(case, phase=phase)
            child["real_wait"] = None
            if self.resource_cap_latched and phase in {"after_dispatch", "after_confirmed"}:
                if phase == "after_dispatch" and case.run_id not in self.unknown_hold_ids:
                    self.unknown_hold_ids.append(case.run_id)
                self._record_case(family, case_id, "NOT_RUN", {
                    "phase": phase,
                    "ack": child["ack"],
                    "independently_verified_before_kill": child["database_witness"],
                    "actual_process_exit_code": child["exit_code"],
                    "owned_child": child["owned_child"],
                }, detail={"reason": "latched resource cap suppresses recovery writes and retry effects"})
                return case, child
            pre_recovery = None
            if phase in {"after_dispatch", "after_confirmed"}:
                pre_recovery = self.soak.read_only_persisted_witness(
                    case, invocation_journal=self.invocation_journal,
                )
                child["real_wait"] = self._wait_actual_lease_expiry(case)
                self._check_runtime_stop()
                if self.resource_cap_latched:
                    if phase == "after_dispatch" and case.run_id not in self.unknown_hold_ids:
                        self.unknown_hold_ids.append(case.run_id)
                    if phase == "after_confirmed":
                        for watch in self.unknown_terminal_watches.values():
                            watch["pre_recovery_status"] = "NOT_RUN_RESOURCE_CAP"
                    self._record_case(family, case_id, "NOT_RUN", {
                        "phase": phase,
                        "ack": child["ack"],
                        "independently_verified_before_kill": child["database_witness"],
                        "actual_process_exit_code": child["exit_code"],
                        "owned_child": child["owned_child"],
                        "real_lease_wait": child["real_wait"],
                    }, detail={"reason": "latched resource cap suppresses typed recovery writes"})
                    return case, child
                if phase == "after_confirmed":
                    # This is the actual-clock preimage immediately before the
                    # existing typed prepared-only recovery call. No synthetic
                    # clock or direct terminal-field write is involved.
                    child["unknown_terminal_preimages"] = self._capture_due_unknown_terminal_preimages()
                    if not self._post_terminal_preimage_effect_gate():
                        child["terminal_recovery_status"] = "NOT_RUN_RESOURCE_CAP"
                        self._record_case(family, case_id, "NOT_RUN", {
                            "phase": phase,
                            "ack": child["ack"],
                            "independently_verified_before_kill": child["database_witness"],
                            "actual_process_exit_code": child["exit_code"],
                            "owned_child": child["owned_child"],
                            "real_lease_wait": child["real_wait"],
                            "terminal_preimages_captured": sorted(child["unknown_terminal_preimages"]),
                        }, detail={"reason": "latched resource cap suppressed typed recovery after terminal preimage capture"})
                        return case, child
                changes = case.repository.recover_prepared(clock=self.soak.utc_now, max_recoveries=3, limit=32)
                if case.run_id not in changes:
                    raise AssertionError("typed native-v2 recovery did not process the real expired lease")
                child["recovery_changes"] = changes
                if phase == "after_confirmed":
                    child["unknown_terminal_proofs"] = self._verify_due_unknown_terminal_watches(
                        changes, recovery_case_id=case_id,
                    )
                post_recovery = self.soak.read_only_persisted_witness(
                    case, invocation_journal=self.invocation_journal,
                )
                if phase == "after_dispatch":
                    child["recovery_metadata_audit"] = self._assert_dispatch_recovery_metadata(
                        pre_recovery, post_recovery,
                    )
            if phase == "after_dispatch":
                hold_before = self.soak.assert_unknown_hold(case, invocation_journal=self.invocation_journal)
                self._check_runtime_stop()
                before_retry = self.soak.read_only_persisted_witness(
                    case, invocation_journal=self.invocation_journal,
                )
                self._check_runtime_stop()
                retry_started_utc = _utc_now()
                try:
                    pipeline = self.soak.PreparedResearchPipeline(
                        case.repository, case.preparations, case.source,
                        self.soak.JournaledSelectionDouble(journal_path=self.invocation_journal, run_id=case.run_id),
                        test_double_allowed=True,
                    )
                    retry_result = pipeline.execute(case.run_id, case.authority, clock=self.soak.utc_now)
                except self.soak.ResearchContractError as exc:
                    child["retry_denial_code"] = exc.code
                    child["retry_disposition"] = "denied"
                    if exc.code != "unknown_usage":
                        raise AssertionError(
                            f"unknown-dispatch retry reached an unexpected denial before the durable unknown guard: {exc.code}"
                        ) from exc
                else:
                    if retry_result is not None:
                        raise AssertionError("unknown final usage retry produced a replacement output")
                    raise AssertionError("unknown-dispatch retry unexpectedly returned without its typed unknown-usage denial")
                retry_finished_utc = _utc_now()
                hold_after = self.soak.assert_unknown_hold(case, invocation_journal=self.invocation_journal)
                after_retry = self.soak.read_only_persisted_witness(
                    case, invocation_journal=self.invocation_journal,
                )
                child["retry_disposition"] = "denied_unknown_usage"
                child["retry_immutable_economics"] = self._assert_unknown_retry_acquire(
                    before_retry,
                    after_retry,
                    hold_before=hold_before,
                    hold_after=hold_after,
                    retry_started_utc=retry_started_utc,
                    retry_finished_utc=retry_finished_utc,
                    authority=case.authority,
                )
                child["economic_hold"] = hold_after
                if case.run_id not in self.unknown_hold_ids:
                    self.unknown_hold_ids.append(case.run_id)
                original_image = self.soak.read_terminal_unknown_image(
                    case, invocation_journal=self.invocation_journal,
                )
                self.unknown_terminal_watches[case.run_id] = {
                    "case": case,
                    "case_id": case.case_id,
                    "deadline_utc": original_image["model"]["run"]["deadline"],
                    "original_image": original_image,
                    "status": "WAITING_FOR_REAL_DEADLINE_RECOVERY",
                    "pre_recovery_status": "NOT_CAPTURED",
                }
                if len(self.unknown_hold_ids) > MAX_UNKNOWN_HOLD_CASES:
                    raise AssertionError("P5 unknown hold case cap exceeded")
            elif phase == "after_confirmed":
                final_before_kill = next(
                    item for item in child["database_witness"]["attempts"] if item["step_id"] == "finalize"
                )
                child["recovered_witness"] = self.soak.assert_confirmed_receipt_recovered(
                    case, journal_path=self.invocation_journal, expected_final_attempt=final_before_kill,
                )
            else:
                artifact = case.repository.read_prepared_artifact(
                    case.run_id, case.authority, case.preparations, case.source, clock=self.soak.utc_now,
                )
                child["replay_artifact_hash"] = artifact.content_hash
                child["finalizer_invocations"] = self.soak.invocation_count(self.invocation_journal, case.run_id)
                if child["finalizer_invocations"] != 1:
                    raise AssertionError("post-publication replay invoked finalizer again")
            witness = {
                "phase": phase,
                "ack": child["ack"],
                "independently_verified_before_kill": child["database_witness"],
                "actual_process_exit_code": child["exit_code"],
                "owned_child": child["owned_child"],
                "real_lease_wait": child["real_wait"],
                "recovery_changes": child.get("recovery_changes"),
                "unknown_terminal_proofs": child.get("unknown_terminal_proofs"),
                "economic_hold": child.get("economic_hold"),
                "recovered_witness": child.get("recovered_witness"),
                "retry_denial_code": child.get("retry_denial_code"),
                "retry_disposition": child.get("retry_disposition"),
                "replay_artifact_hash": child.get("replay_artifact_hash"),
                "finalizer_invocations": self.soak.invocation_count(self.invocation_journal, case.run_id),
                "post_child_state": self.soak.persisted_witness(case, invocation_journal=self.invocation_journal),
            }
            self._record_case(family, case_id, "PASS", witness, detail={"run_id": case.run_id, "phase": phase})
            if phase != "after_dispatch":
                self._remember_completed(case, witness["post_child_state"])
            return case, witness
        except OwnedRuntimeStop as exc:
            self.record_not_run(family, {
                "phase": phase,
                "run_id": case.run_id if case else None,
                "reason": str(exc),
            })
            return case, {"owned_runtime_interrupted": True}
        except ResourceCapStop as exc:
            self.record_not_run(family, {
                "phase": phase,
                "run_id": case.run_id if case else None,
                "reason": str(exc),
            })
            return case, {"resource_cap_interrupted": True}
        except BaseException as exc:
            self._record_failure(family, case_id, exc, {"run_id": case.run_id if case else None})
            raise

    def _run_process_loss_sequence(self) -> None:
        case05 = None
        if self.runtime_effects_suppressed or self.stop_requested.is_set():
            for family in (
                "P5_05_os_loss_after_dispatch", "P5_06_os_loss_after_confirmed_receipt",
                "P5_07_os_loss_after_publication", "P5_12_terminal_holds_and_v1_sentinel",
            ):
                self.record_not_run(family, {"reason": "owned runtime shutdown suppressed background process-loss cases"})
            return
        try:
            case05, _ = self._run_os_loss_case(
                "P5_05_os_loss_after_dispatch", "after_dispatch",
                owner_slot=120, seed=int(uuid4().hex[:8], 16),
            )
        except BaseException as exc:
            self._best_effort_event("independent_process_loss_case_failed", {
                "family": "P5_05_os_loss_after_dispatch",
                "error_type": type(exc).__name__, "error": str(exc),
            })
        if case05 is not None and not self.stop_requested.is_set():
            try:
                case12_id = self._next_case_id("P5_12_terminal_holds_and_v1_sentinel")
                self._run_v1_sentinel_case(case05, case12_id)
            except BaseException as exc:
                self._best_effort_event("independent_process_loss_case_failed", {
                    "family": "P5_12_terminal_holds_and_v1_sentinel",
                    "error_type": type(exc).__name__, "error": str(exc),
                })
        else:
            self.record_not_run("P5_12_terminal_holds_and_v1_sentinel", {
                "reason": "required retained unknown hold was unavailable after dispatch-loss failure",
            })
        for family, phase, owner_slot in (
            ("P5_06_os_loss_after_confirmed_receipt", "after_confirmed", 121),
            ("P5_07_os_loss_after_publication", "after_publish", 122),
        ):
            if self.runtime_effects_suppressed or self.stop_requested.is_set():
                self.record_not_run(family, {"phase": phase, "reason": "owned runtime shutdown suppressed later process-loss effects"})
                continue
            try:
                self._run_os_loss_case(family, phase, owner_slot=owner_slot, seed=int(uuid4().hex[:8], 16))
            except BaseException as exc:
                self._best_effort_event("independent_process_loss_case_failed", {
                    "family": family,
                    "error_type": type(exc).__name__, "error": str(exc),
                })

    def _run_duplicate_burst(self, tier: int) -> None:
        family = "P5_03_duplicate_admission_execution_burst"
        case_id = self._next_case_id(family)
        try:
            case = self._case(family, seed=int(uuid4().hex[:8], 16), owner_slot=self._next_owner_slot())
            witness = self.soak.duplicate_admission_and_execution_burst(
                case, client_count=tier, invocation_journal=self.invocation_journal,
            )
            self._record_case(family, case_id, "PASS", witness,
                              detail={"tier": tier, "distinct_admission_pids": len(set(witness["admission_backend_pids"])),
                                      "distinct_execution_pids": len(set(witness["execution_backend_pids"]))})
            self._remember_completed(case, witness["witness"])
        except BaseException as exc:
            self._record_failure(family, case_id, exc, {"tier": tier})

    def _run_distinct_owner_burst(self, tier: int) -> None:
        family = "P5_04_distinct_owner_intent_burst"
        case_id = self._next_case_id(family)
        base_slot = (self.owner_cursor + 1) % GENERAL_OWNER_SLOTS
        try:
            cases = []
            for index in range(tier):
                slot = (base_slot + index) % GENERAL_OWNER_SLOTS
                cases.append(self._case(family, seed=int(uuid4().hex[:8], 16), owner_slot=slot))
            self.owner_cursor = (base_slot + tier) % GENERAL_OWNER_SLOTS
            witness = self.soak.distinct_owner_execution_burst(cases, invocation_journal=self.invocation_journal)
            self._record_case(family, case_id, "PASS", witness,
                              detail={"tier": tier, "distinct_backend_pids": len(set(witness["backend_pids"])),
                                      "distinct_fake_owners": len(set(witness["owner_ids"])),
                                      "independent_jobs": len(witness["run_ids"])})
            for case, image in zip(cases, witness["witnesses"]):
                self._remember_completed(case, image)
        except BaseException as exc:
            self._record_failure(family, case_id, exc, {"tier": tier, "created_cases": len(cases) if "cases" in locals() else 0})

    def _run_hourly_bursts(self, tier: int) -> None:
        if not self._refresh_allocation_latch():
            reason = "latched resource cap suppresses new database burst work"
            self.record_not_run("P5_03_duplicate_admission_execution_burst", {"tier": tier, "reason": reason})
            self.record_not_run("P5_04_distinct_owner_intent_burst", {"tier": tier, "reason": reason})
            return
        memory = _global_memory()
        required = _required_available_for_burst_tier(tier)
        if not _available_memory_meets(memory, required):
            measured = memory.get("available_bytes")
            reason = ("global_memory_measurement_unavailable" if memory.get("status") != "PASS"
                      or type(measured) is not int else f"tier_requires_{required}_available_bytes")
            self.record_not_run("P5_03_duplicate_admission_execution_burst", {
                "tier": tier, "required_available_bytes": required,
                "measured_available_bytes": measured, "reason": reason,
            })
            self.record_not_run("P5_04_distinct_owner_intent_burst", {
                "tier": tier, "required_available_bytes": required,
                "measured_available_bytes": measured, "reason": reason,
            })
            return
        self.set_phase("hourly_database_burst", tier=tier)
        self._run_duplicate_burst(tier)
        self._run_distinct_owner_burst(tier)
        self._audit_terminal_watch()

    def _audit_fresh_run(self) -> None:
        try:
            from django.db import close_old_connections
            close_old_connections()
            self._audit_terminal_watch()
        except BaseException as exc:
            family = "P5_12_terminal_holds_and_v1_sentinel"
            self._record_failure(family, self._next_case_id(family), exc)

    def _resource_snapshot(self, *, startup: bool = False) -> dict:
        memory = _global_memory()
        working = _process_working_set(None)
        pg_activity = self._postgres_activity_snapshot()
        output_size = _directory_bytes(self.run_dir)
        limits = []
        if memory.get("status") != "PASS":
            limits.append("global_memory_measurement_unavailable")
        elif type(memory.get("available_bytes")) is not int:
            limits.append("global_available_memory_measurement_unavailable")
        elif memory["available_bytes"] < STEADY_MIN_AVAILABLE_BYTES:
            limits.append("available_memory_below_512MiB_steady_latch")
        elif startup and memory["available_bytes"] < STARTUP_MIN_AVAILABLE_BYTES:
            limits.append("startup_available_memory_below_1GiB")
        if working is None:
            limits.append("controller_working_set_measurement_unavailable")
        elif working > MAX_PROCESS_WORKING_SET_BYTES:
            limits.append("controller_working_set_exceeded")
        if self.postgres_started and pg_activity.get("status") != "PASS":
            limits.append("owned_postgres_activity_measurement_unknown")
        if pg_activity.get("status") == "PASS" and pg_activity.get("active_session_count", 0) > 80:
            limits.append("owned_postgres_connections_exceeded")
        if output_size > MAX_OUTPUT_BYTES:
            limits.append("run_output_exceeded")
        owned_processes, owned_measurement_limits, _owned_records = self._owned_component_snapshot()
        limits.extend(owned_measurement_limits)
        if limits:
            signature = tuple(sorted(set(limits)))
            if not self.resource_cap_latched:
                self.post_cap_log_baseline_bytes = output_size
            self.resource_cap_latched = True
            if signature not in self._resource_cap_signatures:
                self._resource_cap_signatures.add(signature)
                cap_event = {
                    "at_utc": _utc_now().isoformat(),
                    "elapsed_monotonic_seconds": round(time.monotonic() - self.started_monotonic, 3),
                    "limits": list(signature),
                    "output_tree_bytes": output_size,
                    "controller_working_set_bytes": working,
                    "owned_child_working_set_bytes": owned_processes,
                    "postgres_activity": pg_activity,
                    "global_memory": memory,
                }
                self.resource_cap_events.append(cap_event)
                self._event("resource_cap_latched", cap_event)
                if self.first_failure is None:
                    self.first_failure = {"family": "resource_cap", "at_utc": cap_event["at_utc"],
                                          "detail": cap_event}
                if not self._resource_cap_failure_recorded:
                    self._resource_cap_failure_recorded = True
                    self._record_failure("P5_01_fresh_full_partial_empty",
                                         self._next_case_id("P5_01_fresh_full_partial_empty"),
                                         SoakError("resource cap or required resource measurement was exceeded"),
                                         cap_event)
        return {"global_memory": memory, "controller_working_set_bytes": working,
                "owned_child_working_set_bytes": owned_processes,
                "owned_process_measurement_limits": owned_measurement_limits,
                "postgres_activity": pg_activity,
                "observed_postgres_backend_pid_count": len(self.observed_pg_backend_pids),
                "output_tree_bytes": output_size, "cap_events": limits,
                "resource_cap_latched": self.resource_cap_latched}

    def _set_smoke_until(self, smoke_until: datetime | None) -> None:
        self._smoke_until = smoke_until

    def _check_clock_drift(self) -> None:
        mono = time.monotonic()
        if mono - self._last_drift_check_mono < 5.0:
            return
        self._last_drift_check_mono = mono
        utc_elapsed = (_utc_now() - self.actual_started_utc).total_seconds()
        mono_elapsed = mono - self.started_monotonic
        drift = utc_elapsed - mono_elapsed
        if abs(drift) <= 5.0 or self.clock_drift_detected:
            return
        self.clock_drift_detected = True
        detail = {
            "utc_elapsed_seconds": round(utc_elapsed, 3),
            "monotonic_elapsed_seconds": round(mono_elapsed, 3),
            "drift_seconds": round(drift, 3),
        }
        self._event("actual_clock_drift_detected", detail)
        self._record_failure(
            "P5_01_fresh_full_partial_empty",
            self._next_case_id("P5_01_fresh_full_partial_empty"),
            SoakError("actual UTC drifted from monotonic elapsed time by more than five seconds"),
            detail,
        )

    def _finalize_owned_runtime(self) -> dict:
        if self._runtime_finalization_attempted:
            return self._runtime_cleanup_result or {
                "status": "FAIL", "cluster_retained": True,
                "reason": "owned runtime cleanup was already entered without a result",
            }
        self._runtime_finalization_attempted = True
        self.runtime_effects_suppressed = True
        self.stop_requested.set()
        worker = self.crash_thread
        worker_stopped = True
        if worker is not None and worker.is_alive() and worker is not threading.current_thread():
            try:
                worker.join(timeout=30)
                worker_stopped = not worker.is_alive()
            except BaseException as exc:
                worker_stopped = False
                self._note_cleanup_failure("scenario_thread_join", exc)
        elif worker is not None and worker.is_alive():
            worker_stopped = False
            self._note_cleanup_failure(
                "scenario_thread_join", SoakError("runtime finalizer cannot join its own scenario thread"),
            )
        if not worker_stopped:
            self._note_cleanup_failure(
                "scenario_thread_stop", SoakError("owned scenario thread did not stop within 30 seconds; cluster retained"),
            )

        try:
            child_reap = self._reap_owned_children()
        except BaseException as exc:
            child_reap = {"status": "FAIL", "owned_count": len(self.owned_children),
                          "reaped_count": sum(bool(item.get("reaped")) for item in self.owned_children),
                          "failures": [{"error_type": type(exc).__name__, "error": str(exc)}]}
            self._note_cleanup_failure("owned_process_reap", exc)
        try:
            django_close = self.close_django()
        except BaseException as exc:
            django_close = {"status": "FAIL", "failures": [{
                "error_type": type(exc).__name__, "error": str(exc),
            }]}
            self._note_cleanup_failure("django_close", exc)

        pgdata = self.run_dir / "pgdata"
        child_safety_proven = child_reap.get("safe_to_stop") is True
        may_stop_cluster = worker_stopped and child_safety_proven
        if may_stop_cluster:
            try:
                postgres_cleanup = self.stop_and_clean_postgres()
            except BaseException as exc:
                postgres_cleanup = {"status": "FAIL", "cluster_retained": True,
                                    "error_type": type(exc).__name__, "error": str(exc)}
                self._note_cleanup_failure("postgres_stop_and_clean", exc)
        else:
            postgres_cleanup = {
                "status": "FAIL", "cluster_retained": pgdata.exists(),
                "reason": "live scenario thread or owned-child liveness/registry identity is not proven; cluster retained",
            }
        if postgres_cleanup.get("status") == "FAIL":
            self._note_cleanup_failure(
                "postgres_stop_and_clean",
                SoakError(json.dumps(postgres_cleanup, sort_keys=True)),
            )
        pg_clean = postgres_cleanup.get("status") == "PASS" or (
            postgres_cleanup.get("status") == "NOT_RUN" and not pgdata.exists()
        )
        close_clean = django_close.get("status", "PASS") == "PASS"
        cleanup_ok = (
            worker_stopped and child_reap.get("status") == "PASS" and child_safety_proven and close_clean and pg_clean
        )
        result = {
            "status": "PASS" if cleanup_ok else "FAIL",
            "cluster_retained": bool(postgres_cleanup.get("cluster_retained", False)),
            "scenario_thread_stopped": worker_stopped,
            "owned_children_safe_to_stop": child_safety_proven,
            "owned_child_reap": child_reap,
            "django_close": django_close,
            "postgres": postgres_cleanup,
            "cleanup_errors": list(self.cleanup_errors),
        }
        self._runtime_cleanup_result = result
        self._best_effort_event("owned_runtime_finalized", result)
        if self.cleanup_errors:
            result["status"] = "FAIL"
            result["cleanup_errors"] = list(self.cleanup_errors)
            self._runtime_cleanup_result = result
        return result

    def run_loop(self, *, until: datetime, smoke: bool) -> dict:
        runtime_exception = None
        try:
            return self._run_loop_impl(until=until, smoke=smoke)
        except BaseException as exc:
            runtime_exception = exc
            if self._runtime_started_attempted:
                self._preserve_runtime_exception(exc)
            raise
        finally:
            if self._runtime_started_attempted and not self._runtime_finalization_attempted:
                self.stop_requested.set()
                try:
                    self._finalize_owned_runtime()
                except BaseException as exc:
                    self.cleanup_errors.append({
                        "step": "runtime_finalizer", "error_type": type(exc).__name__, "error": str(exc),
                    })
                    if self._runtime_cleanup_result is None:
                        self._runtime_cleanup_result = {
                            "status": "FAIL", "cluster_retained": True,
                            "reason": "owned runtime finalizer raised",
                        }
            if runtime_exception is not None and self._runtime_started_attempted and hasattr(self, "families"):
                summary_path = self.run_dir / "summary.json"
                if not summary_path.exists():
                    try:
                        summary = self.build_summary(
                            until=until,
                            smoke=smoke,
                            cleanup=self._runtime_cleanup_result or {
                                "status": "FAIL", "cluster_retained": True,
                                "reason": "runtime finalizer result unavailable",
                            },
                        )
                        summary["runtime_exception"] = {
                            "error_type": type(runtime_exception).__name__,
                            "error": str(runtime_exception),
                        }
                        _write_exclusive_json(summary_path, summary)
                    except BaseException as summary_exc:
                        self.cleanup_errors.append({
                            "step": "exception_summary_write",
                            "error_type": type(summary_exc).__name__, "error": str(summary_exc),
                        })

    def _run_loop_impl(self, *, until: datetime, smoke: bool) -> dict:
        self._smoke_until = until if smoke else None
        preflight = self._resource_snapshot(startup=True)
        self._event("resource_preflight", preflight)
        self.update_progress()
        if self.resource_cap_latched:
            for family in self.family_names:
                if self.families[family]["status"] == "NOT_RUN":
                    self.record_not_run(family, {
                        "reason": "preflight resource cap prevents isolated PostgreSQL startup and new effects",
                        "resource_cap_events": self.resource_cap_events,
                    })
            while _utc_now() < until:
                self.current_phase = "preflight_resource_cap_wait"
                self.update_progress()
                time.sleep(min(5.0, max(0.1, (until - _utc_now()).total_seconds())))
            cleanup = {"status": "FAIL", "cluster_retained": False,
                       "reason": "preflight resource cap prevented PostgreSQL startup"}
            summary = self.build_summary(until=until, smoke=smoke, cleanup=cleanup)
            _write_exclusive_json(self.run_dir / "summary.json", summary)
            self.update_progress()
            return summary
        try:
            self._runtime_started_attempted = True
            self.start_postgres()
            self.setup_django()
        except BaseException as exc:
            detail = {"error_type": type(exc).__name__, "error": str(exc)}
            self._event("runtime_startup_failed", detail)
            self._record_failure(
                "P5_01_fresh_full_partial_empty",
                self._next_case_id("P5_01_fresh_full_partial_empty"),
                exc,
            )
            for family in self.family_names:
                if self.families[family]["status"] == "NOT_RUN":
                    self.record_not_run(family, {"reason": "isolated PostgreSQL/Django startup failed"})
            cleanup = self._finalize_owned_runtime()
            summary = self.build_summary(until=until, smoke=smoke, cleanup=cleanup)
            _write_exclusive_json(self.run_dir / "summary.json", summary)
            return summary
        self._event("actual_runtime_started", {
            "actual_utc": self.actual_started_utc.isoformat(),
            "monotonic": self.started_monotonic,
            "process_id": os.getpid(),
            "global_memory": _global_memory(),
        })
        post_start_resource = self._resource_snapshot()
        self._event("post_start_resource_snapshot", post_start_resource)
        self.current_phase = "startup_cases"
        crash_allowed_until = self.target - timedelta(minutes=6)
        self.case_cutoff_utc = until if smoke else crash_allowed_until
        crash_thread = None
        smoke_has_fault_window = not smoke or (until - _utc_now()).total_seconds() >= 6 * 60
        if (not self.resource_cap_latched and _utc_now() < crash_allowed_until
                and smoke_has_fault_window):
            crash_thread = threading.Thread(target=self._run_process_loss_sequence, name="p5-owned-process-loss", daemon=False)
            self.crash_thread = crash_thread
            crash_thread.start()
        else:
            for family in ("P5_05_os_loss_after_dispatch", "P5_06_os_loss_after_confirmed_receipt", "P5_07_os_loss_after_publication"):
                self.record_not_run(family, {"reason": "less_than_six_real_minutes_remain_for_new_fault_cases"})
            self.record_not_run("P5_12_terminal_holds_and_v1_sentinel", {"reason": "process-loss hold audit did not start"})

        # One fresh preparation/job every minute, rotating full, partial,
        # empty and max-12-root axes. This is a scenario matrix, not a unittest
        # pass-count loop.
        cycle_index = 0
        next_fresh = _utc_now()
        next_burst = _utc_now()
        burst_index = 0
        last_audit_mono = 0.0
        long_age_started = False
        short_grant_started = False
        epoch_started = False
        while _utc_now() < until:
            self._check_clock_drift()
            now = _utc_now()
            phase = "ordinary_cycle"
            if not long_age_started:
                if not self.clock_drift_detected and now < self.case_cutoff_utc:
                    self.set_phase("P5_08_long_age_seed")
                    self._start_long_age_case()
                long_age_started = True
            if not short_grant_started:
                if not self.clock_drift_detected and now < self.case_cutoff_utc:
                    self.set_phase("P5_09_short_current_grant_expiry")
                    self._run_short_grant_case()
                short_grant_started = True
            if not epoch_started:
                if not self.clock_drift_detected and now < self.case_cutoff_utc:
                    self.set_phase("P5_10_source_and_owner_epoch_changes")
                    self._run_epoch_source_cases()
                epoch_started = True
            if (not self.clock_drift_detected and not self.resource_cap_latched
                    and now >= next_burst and now < crash_allowed_until):
                tier = 32 if burst_index % 2 == 0 else 64
                self._run_hourly_bursts(tier)
                burst_index += 1
                next_burst = now + timedelta(hours=1)
            if now >= next_fresh and now < self.case_cutoff_utc:
                self.set_phase(phase, cycle_index=cycle_index, clock_drift_detected=self.clock_drift_detected)
                if self.clock_drift_detected:
                    mode = ("full", "partial", "empty", "maximum")[cycle_index % 4]
                    family = "P5_02_maximum_native_axes" if mode == "maximum" else "P5_01_fresh_full_partial_empty"
                    self.record_not_run(family, {"reason": "actual clock drift suppresses new prepared executions"})
                elif self.resource_cap_latched:
                    # Stop the allocation schedule once; final coverage records
                    # capture every missing shape without emitting a case per minute.
                    next_fresh = until
                else:
                    self._run_fresh_cycle(cycle_index)
                cycle_index += 1
                if not self.resource_cap_latched:
                    next_fresh = now + timedelta(seconds=60)
            elif now >= self.case_cutoff_utc:
                next_fresh = until
            if not self.clock_drift_detected:
                self._process_due_long_age()
            mono = time.monotonic() - self.started_monotonic
            if mono - last_audit_mono >= 60:
                self._audit_fresh_run()
                last_audit_mono = mono
            self._resource_snapshot()
            self.update_progress()
            remain = (until - _utc_now()).total_seconds()
            if remain > 0:
                time.sleep(min(5.0, remain, max(0.5, (next_fresh - _utc_now()).total_seconds())))

        self.set_phase("target_reached_or_smoke_end", actual_utc=_utc_now().isoformat())
        if crash_thread is not None:
            # This sequence uses two real lease-expiry waits and a real v1
            # lease-expiry observation. Keep progress visible and PostgreSQL
            # alive until the owned case worker has completed its bounded work.
            while crash_thread.is_alive():
                crash_thread.join(timeout=10)
                self.update_progress()
            if self.background_errors:
                for error in self.background_errors:
                    self._event("background_failure", {"error": error})
        if not self.clock_drift_detected:
            self._process_due_long_age()
        self._mark_future_ages_not_run(until)
        self._record_missing_matrix_tiers()
        self._audit_fresh_run()
        cleanup = self._finalize_owned_runtime()
        summary = self.build_summary(until=until, smoke=smoke, cleanup=cleanup)
        _write_exclusive_json(self.run_dir / "summary.json", summary)
        return summary

    def _record_missing_matrix_tiers(self) -> None:
        cases01 = self.family_results["P5_01_fresh_full_partial_empty"]
        seen_shapes = {item["detail"].get("shape") for item in cases01 if item["status"] == "PASS"}
        for shape in ("full", "partial", "empty"):
            if shape not in seen_shapes:
                self.record_not_run("P5_01_fresh_full_partial_empty", {
                    "shape": shape,
                    "reason": "scheduled actual-time scenario did not complete before the new-case cutoff",
                })
        if not any(item["status"] == "PASS" for item in self.family_results["P5_02_maximum_native_axes"]):
            self.record_not_run("P5_02_maximum_native_axes", {
                "reason": "maximum-axis case did not complete before the new-case cutoff",
            })
        for family in ("P5_03_duplicate_admission_execution_burst", "P5_04_distinct_owner_intent_burst"):
            seen_tiers = {
                item["detail"].get("tier") for item in self.family_results[family]
                if item["status"] == "PASS"
            }
            for tier in (32, 64):
                if tier not in seen_tiers:
                    self.record_not_run(family, {
                        "tier": tier,
                        "reason": "required hourly client barrier tier did not complete",
                    })
        if not self.long_age_cases:
            for family in ("P5_08_long_age_artifact_reads", "P5_11_lost_response_and_replay"):
                self.record_not_run(family, {"reason": "no completed long-age artifact seed was created"})
        if not self.family_results["P5_09_short_current_grant_expiry"]:
            self.record_not_run("P5_09_short_current_grant_expiry", {"reason": "short current-grant expiry case did not start"})
        if not self.family_results["P5_10_source_and_owner_epoch_changes"]:
            self.record_not_run("P5_10_source_and_owner_epoch_changes", {"reason": "source/owner epoch cases did not start"})

    def _mark_future_ages_not_run(self, until: datetime) -> None:
        family_read = "P5_08_long_age_artifact_reads"
        family_replay = "P5_11_lost_response_and_replay"
        for pending in self.long_age_cases:
            for due in pending["due"]:
                if due["status"] == "PENDING":
                    due["status"] = "NOT_RUN"
                    for family in (family_read, family_replay):
                        self.record_not_run(family, {
                            "source_case_id": pending["case_id"],
                            "age_case": due["name"],
                            "scheduled_utc": due["at"].isoformat(),
                            "run_stopped_utc": _utc_now().isoformat(),
                            "stop_bound_utc": until.isoformat(),
                            "reason": "scheduled actual wall-time age was not reached",
                        })

    def stop_and_clean_postgres(self) -> dict:
        pgdata = self.run_dir / "pgdata"
        try:
            owned_runs = SAFE_HELPERS._checked_path(P5_RUNS_ROOT, ROOT)
            run_directory = SAFE_HELPERS._checked_path(self.run_dir, owned_runs)
            if (self.run_id != run_directory.name
                    or run_directory.parent.resolve(strict=True) != owned_runs.resolve(strict=True)):
                raise SoakError("cleanup run directory is not this UUID under the P5 owned root")
            cluster = SAFE_HELPERS._checked_path(pgdata, run_directory, allow_missing_final=True)
            if not cluster.exists():
                return {"status": "NOT_RUN", "reason": "cluster was not created"}
            cluster_info = cluster.lstat()
            reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            if (not stat.S_ISDIR(cluster_info.st_mode)
                    or stat.S_ISLNK(cluster_info.st_mode)
                    or getattr(cluster_info, "st_file_attributes", 0) & reparse_flag):
                raise SoakError("owned PostgreSQL path is not a normal directory")
            root_real = ROOT.resolve(strict=True)
            run_real = run_directory.resolve(strict=True)
            cluster_real = cluster.resolve(strict=True)
            runs_real = owned_runs.resolve(strict=True)
            if (run_real == runs_real or not run_real.is_relative_to(runs_real)
                    or not run_real.is_relative_to(root_real)
                    or cluster_real == run_real or not cluster_real.is_relative_to(run_real)
                    or cluster_real == root_real or not cluster_real.is_relative_to(root_real)):
                raise SoakError("owned PostgreSQL path failed pre-stop containment validation")
        except BaseException as exc:
            result = {
                "status": "FAIL", "cluster_retained": True,
                "stop_not_attempted": True,
                "reason": "owned run/cluster path was not proven before pg_ctl stop",
                "error_type": type(exc).__name__, "error": str(exc),
            }
            self._best_effort_event("cleanup_blocked", result)
            return result
        environment = self._child_environment()
        try:
            stop_command = self.command("pg_stop", [PG_BIN / "pg_ctl.exe", "-D", cluster, "-m", "fast", "-w", "stop"],
                                        env=environment, timeout_seconds=60, cwd=self.run_dir)
        except BaseException as exc:
            result = {
                "status": "FAIL", "cluster_retained": True,
                "pg_ctl_stop_error_type": type(exc).__name__, "pg_ctl_stop_error": str(exc),
                "loopback_port_state": _strict_port_state(self.port),
            }
            self._best_effort_event("cleanup_blocked", result)
            return result
        state = _strict_port_state(self.port)
        result = {"pg_ctl_stop": stop_command, "loopback_port_state": state}
        if state != "CLOSED":
            result["status"] = "FAIL"
            result["cluster_retained"] = True
            self._best_effort_event("cleanup_blocked", result)
            return result
        cluster = SAFE_HELPERS._checked_path(cluster, run_directory)
        root_real = ROOT.resolve(strict=True)
        run_real = self.run_dir.resolve(strict=True)
        cluster_real = cluster.resolve(strict=True)
        if (cluster_real == root_real or not cluster_real.is_relative_to(root_real)
                or cluster_real == run_real or not cluster_real.is_relative_to(run_real)):
            result.update({"status": "FAIL", "cluster_retained": True, "reason": "cluster containment failed"})
            self._best_effort_event("cleanup_blocked", result)
            return result
        for current, directories, files in os.walk(cluster, topdown=True, followlinks=False):
            for name in directories + files:
                item = Path(current) / name
                info = item.lstat()
                if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
                    result.update({"status": "FAIL", "cluster_retained": True, "reason": "reparse point in own pgdata"})
                    self._best_effort_event("cleanup_blocked", result)
                    return result
        shutil.rmtree(cluster)
        result.update({"status": "PASS", "cluster_retained": False, "cluster_deleted": True})
        self._best_effort_event("own_cluster_removed_after_stop_and_port_proof", result)
        return result

    def _apply_terminal_unknown_coverage(self, families: dict, coverage_gaps: list[str]) -> dict:
        proofs = []
        for run_id, watch in self.unknown_terminal_watches.items():
            proof = watch.get("proof")
            if watch.get("status") != "PASS" or not isinstance(proof, dict) or proof.get("status") != "PASS":
                continue
            try:
                self._read_verified_terminal_unknown_evidence(run_id, watch, proof)
                if (proof.get("run_id") != run_id
                        or proof.get("v1_run_id") != watch.get("v1_run_id")
                        or proof.get("terminal_image_sha256") != watch.get("terminal_image_sha256")):
                    raise SoakError("terminal proof summary binding does not match the persisted image")
            except BaseException as exc:
                watch["status"] = "FAIL"
                watch["evidence_error"] = {"type": type(exc).__name__, "error": str(exc)}
                continue
            proofs.append({
                "run_id": run_id,
                "claim": proof["claim"],
                "deadline_utc": proof["deadline_utc"],
                "pre_recovery_at_utc": proof["pre_recovery_at_utc"],
                "observed_at_utc": proof["observed_at_utc"],
                "terminal_image_sha256": proof["terminal_image_sha256"],
                "v1_run_id": proof["v1_run_id"],
                "v1_image_sha256": proof["v1_image_sha256"],
                "recovery_changes": proof["recovery_changes"],
                "raw_evidence": proof["raw_evidence"],
            })
        required_ids = set(self.unknown_hold_ids)
        watch_ids = set(self.unknown_terminal_watches)
        proof_ids = {item["run_id"] for item in proofs}
        has_watch_failure = any(
            item.get("status") == "FAIL" for item in self.unknown_terminal_watches.values()
        )
        if has_watch_failure:
            status = "FAIL"
        elif required_ids and required_ids == watch_ids == proof_ids:
            status = "PASS"
        else:
            status = "NOT_PROVEN"
        if status != "PASS":
            coverage_gaps.append(
                "P5_12 native unknown terminal lifecycle proof failed"
                if status == "FAIL" else "P5_12 native unknown terminal lifecycle is NOT_PROVEN"
            )
            family = families["P5_12_terminal_holds_and_v1_sentinel"]
            if status == "FAIL":
                family["status"] = "FAIL"
            elif family["status"] != "FAIL":
                family["status"] = "NOT_PROVEN"
        return {
            "status": status,
            "required": True,
            "watch_count": len(self.unknown_terminal_watches),
            "proofs": proofs,
            "unproven_run_ids": sorted((required_ids | watch_ids) - proof_ids),
            "registered_unknown_hold_run_ids": sorted(required_ids),
            "watch_registry_matches_unknown_holds": required_ids == watch_ids,
        }

    def build_summary(self, *, until: datetime, smoke: bool, cleanup: dict) -> dict:
        families = {key: dict(value) for key, value in self.families.items()}
        coverage_gaps = []
        if any(item["status"] != "PASS" for item in families.values()):
            coverage_gaps.append("one or more required scenario families lack a PASS")
        if self.case_totals["NOT_RUN"]:
            coverage_gaps.append(f"{self.case_totals['NOT_RUN']} required case/tier records are NOT_RUN")
        if self.log_growth_suppressed_count:
            coverage_gaps.append(
                f"{self.log_growth_suppressed_count} log records exceeded the bounded post-cap evidence reserve"
            )

        def successful_details(family):
            return [item for item in self.family_results[family] if item["status"] == "PASS"]

        shapes = {item["detail"].get("shape") for item in successful_details("P5_01_fresh_full_partial_empty")}
        for required_shape in ("full", "partial", "empty"):
            if required_shape not in shapes:
                coverage_gaps.append(f"P5_01 lacks a successful {required_shape} source shape")

        max_cases = successful_details("P5_02_maximum_native_axes")
        if not any(
            item["detail"].get("root_count") == 12
            and len(item["detail"].get("objectives", ())) == 3
            and len(item["detail"].get("entities", ())) == 2
            for item in max_cases
        ):
            coverage_gaps.append("P5_02 lacks the exact 3-objective by 2-entity 12-root case")

        for family, backend_key, client_key in (
            ("P5_03_duplicate_admission_execution_burst", "distinct_execution_pids", "tier"),
            ("P5_04_distinct_owner_intent_burst", "distinct_backend_pids", "tier"),
        ):
            tiers = set()
            for item in successful_details(family):
                tier = item["detail"].get(client_key)
                if tier in {32, 64} and item["detail"].get(backend_key) == tier:
                    tiers.add(tier)
            for tier in (32, 64):
                if tier not in tiers:
                    coverage_gaps.append(f"{family} lacks a successful {tier}-client distinct-PID barrier")

        for family in ("P5_05_os_loss_after_dispatch", "P5_06_os_loss_after_confirmed_receipt", "P5_07_os_loss_after_publication"):
            if not any(
                isinstance(item["witness"].get("actual_process_exit_code"), int)
                and item["witness"].get("owned_child", {}).get("reaped") is True
                and item["witness"].get("owned_child", {}).get("expected_kill") is True
                for item in successful_details(family)
            ):
                coverage_gaps.append(f"{family} lacks an actual owned-child kill and reap witness")

        if not self.long_age_cases or any(
            due["status"] != "PASS"
            for pending in self.long_age_cases
            for due in pending["due"]
        ):
            coverage_gaps.append("P5_08/P5_11 lacks one or more real deadline/+5m/+1h/pre-target read and replay tiers")
        if not any(
            item["detail"].get("subcases") == 6
            for item in successful_details("P5_10_source_and_owner_epoch_changes")
        ):
            coverage_gaps.append("P5_10 lacks all six independent source, owner and cancellation checks")
        terminal_unknown_coverage = self._apply_terminal_unknown_coverage(families, coverage_gaps)
        if not any(
            item["witness"].get("v1_unchanged") is True
            and item["witness"].get("v1_image_hash_before") == item["witness"].get("v1_image_hash_after")
            for item in successful_details("P5_12_terminal_holds_and_v1_sentinel")
        ):
            coverage_gaps.append("P5_12 lacks the expired real v1 sentinel and retained-hold audit")

        all_pass = not coverage_gaps
        cleanup_ok = cleanup.get("status") == "PASS"
        actual_end = _utc_now()
        elapsed = time.monotonic() - self.started_monotonic
        full_duration = actual_end >= DEFAULT_TARGET_UTC and self.actual_started_utc < DEFAULT_TARGET_UTC and elapsed >= (DEFAULT_TARGET_UTC - self.actual_started_utc).total_seconds()
        if smoke:
            acceptance = "PARTIAL_SMOKE"
        elif actual_end < DEFAULT_TARGET_UTC:
            acceptance = "NOT_RUN_TARGET_NOT_REACHED"
        elif all_pass and cleanup_ok and full_duration and self.first_failure is None:
            acceptance = "PASS"
        else:
            acceptance = "FAIL_OR_INCOMPLETE"
        return {
            "schema_version": "r4-p5-soak-summary/v1",
            "run_id": self.run_id,
            "acceptance_status": acceptance,
            "start_actual_utc": self.actual_started_utc.isoformat(),
            "end_actual_utc": actual_end.isoformat(),
            "target_utc": DEFAULT_TARGET_UTC.isoformat(),
            "requested_until_utc": until.isoformat(),
            "elapsed_monotonic_seconds": round(elapsed, 3),
            "full_target_duration_proven": full_duration,
            "smoke_run": smoke,
            "case_totals": dict(self.case_totals),
            "coverage_complete": not coverage_gaps,
            "coverage_gaps": coverage_gaps,
            "first_failure": self.first_failure,
            "resource_cap_latched": self.resource_cap_latched,
            "resource_cap_events": list(self.resource_cap_events),
            "post_cap_log_baseline_bytes": self.post_cap_log_baseline_bytes,
            "post_cap_log_growth_limit_bytes": MAX_POST_CAP_EVIDENCE_GROWTH_BYTES,
            "log_growth_limit_reached": self.log_growth_limit_reached,
            "log_growth_suppressed_count": self.log_growth_suppressed_count,
            "log_growth_suppressed_cases": list(self.log_growth_suppressed_cases),
            "background_errors": list(self.background_errors),
            "family_results": families,
            "unknown_hold_run_ids": list(self.unknown_hold_ids),
            "terminal_unknown_coverage": terminal_unknown_coverage,
            "long_age_tiers": [
                {"run_id": item["case"].run_id,
                 "tiers": [{"name": due["name"], "scheduled_utc": due["at"].isoformat(), "status": due["status"]}
                           for due in item["due"]]}
                for item in self.long_age_cases
            ],
            "owned_children": list(self.owned_children),
            "cleanup": cleanup,
            "limitations": [
                "synthetic governed MemoryWarehouse rows and an explicit in-process selection double only",
                "real provider/model/source/billing/holdout remain NOT_RUN and DEFERRED",
                "Redis broker/worker, Chat mount, public native-v2 enablement, R3 and deployment remain NOT_RUN",
                "process-loss coverage is owned Windows child termination, not host power or disk-loss coverage",
            ],
        }


def parse_utc(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    result = datetime.fromisoformat(text)
    if result.tzinfo is None or result.utcoffset() is None:
        raise argparse.ArgumentTypeError("UTC timestamp must include an explicit offset")
    return result.astimezone(UTC)


def _validate_smoke_and_until(args) -> tuple[datetime, bool]:
    now = _utc_now()
    if args.smoke_seconds is not None:
        if not 60 <= args.smoke_seconds <= 600:
            raise SoakError("short smoke duration must be between 60 and 600 actual seconds")
        if args.until is not None:
            raise SoakError("use either --smoke-seconds or --until, not both")
        smoke_until = now + timedelta(seconds=args.smoke_seconds)
        if smoke_until > DEFAULT_TARGET_UTC:
            raise SoakError("smoke duration cannot continue past the fixed 06:00Z target")
        return smoke_until, True
    if args.until is not None:
        if args.until <= now or args.until > DEFAULT_TARGET_UTC:
            raise SoakError("manual stop must be in the future and cannot exceed the fixed 06:00Z target")
        if (args.until - now).total_seconds() > 600:
            raise SoakError("an earlier manual stop is restricted to the reviewed ten-minute smoke window")
        return args.until, True
    if (DEFAULT_TARGET_UTC - now).total_seconds() > MAX_RUN_SECONDS:
        raise SoakError("full soak start is outside the bounded eighteen-hour run window")
    return DEFAULT_TARGET_UTC, False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p4-checkpoint", type=Path, default=P4_CHECKPOINT_DEFAULT)
    parser.add_argument("--p5-checkpoint", type=Path, default=P5_CHECKPOINT_DEFAULT)
    parser.add_argument("--compatibility-checkpoint", type=Path, default=COMPATIBILITY_CHECKPOINT_DEFAULT)
    parser.add_argument("--combined-checkpoint", type=Path, default=COMBINED_CHECKPOINT_DEFAULT)
    parser.add_argument("--review-receipt", type=Path, required=True)
    parser.add_argument("--smoke-seconds", type=int)
    parser.add_argument("--until", type=parse_utc)
    args = parser.parse_args(argv)
    try:
        approval = verify_runtime_approval(
            p4_checkpoint_path=args.p4_checkpoint.resolve(strict=True),
            p5_checkpoint_path=args.p5_checkpoint.resolve(strict=True),
            compatibility_checkpoint_path=args.compatibility_checkpoint.resolve(strict=True),
            combined_checkpoint_path=args.combined_checkpoint.resolve(strict=True),
            review_receipt_path=args.review_receipt.resolve(strict=True),
        )
        until, smoke = _validate_smoke_and_until(args)
        environment = _safe_runtime_environment()
        # Port is selected only after the approval receipt and source hashes pass.
        port = SAFE_HELPERS._free_loopback_port()
        environment = _safe_runtime_environment(pg_port=port)
        _ensure_child_env(environment)
        _install_safe_environment(environment)
        runs_root = _contained_run_root()
        run_id, run_dir = _create_run_directory(runs_root)
        supervisor = RunSupervisor(
            run_id=run_id, run_dir=run_dir, port=port,
            environment=environment, approval=approval, target=DEFAULT_TARGET_UTC,
        )
        supervisor.write_manifest(args=args)
        result = supervisor.run_loop(until=until, smoke=smoke)
        print(json.dumps({"run_directory": run_dir.relative_to(ROOT).as_posix(),
                          "acceptance_status": result["acceptance_status"],
                          "case_totals": result["case_totals"],
                          "first_failure": result["first_failure"]}, ensure_ascii=False))
        return 0 if result["acceptance_status"] in {"PASS", "PARTIAL_SMOKE"} else 1
    except BaseException as exc:
        print(json.dumps({"status": "NOT_STARTED_OR_FAILED", "error_type": type(exc).__name__, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
