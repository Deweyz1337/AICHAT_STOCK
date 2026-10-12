"""Run a separately approved provider-independent R4 memory-recovery soak.

This extension imports the frozen P5 supervisor without changing its file or
default 06:00Z target. A new approval binds the exact 16 source files, all four
sealed checkpoints, current guard, two fresh Sol reviews, a fresh root readiness
receipt, a new fixed target, and the existing contained P5 run root.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
RECOVERY_ROOT = ROOT / "output" / "r4_memory_recovery_20261012"
PROFILE_NAME = "full_recovery_4h30"
PROFILE_SECONDS = 16_200
PROFILE_MAX_APPROVAL_LEAD_SECONDS = 18_000
MAX_APPROVAL_AGE_SECONDS = 30 * 60
MAX_TELEMETRY_BYTES = 16 * 1024 * 1024
TELEMETRY_INTERVAL_SECONDS = 60.0
MAX_BURST_SLOT_DUE_WAIT_SECONDS = 5 * 60.0
BURST_SLOT_PROGRESS_INTERVAL_SECONDS = 15.0
REQUIRED_BURST_TIERS = (32, 64, 32, 64, 32)
BURST_FAMILIES = (
    "P5_03_duplicate_admission_execution_burst",
    "P5_04_distinct_owner_intent_burst",
)
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
UTC = timezone.utc

OLD_SOURCE_PATHS = frozenset({
    "backend/ai_chat/research_store/views.py",
    "backend/ai_chat/application/research/preparation.py",
    "backend/ai_chat/infrastructure/research_sources.py",
    "frontend/src/pages/company/ResearchJobCard.tsx",
    "backend/ai_chat/tests_research_api.py",
    "backend/ai_chat/tests_research_native_axes.py",
    "scripts/check_r4_unmounted_card.cjs",
    "scripts/check_r4_native_surface.py",
    "docs/AI_TOOLS/refactor/R4_SUSTAINED_EXECUTION_20261011_TO20261012.md",
    "backend/ai_chat/tests_research_prepared_soak.py",
    "scripts/run_r4_native_v2_soak.py",
    "scripts/r4_native_v2_crash_child.py",
    "backend/ai_chat/tests_research_prepared_job.py",
})
NEW_SOURCE_PATHS = frozenset({
    "scripts/run_r4_memory_recovery.py",
    "scripts/r4_memory_diagnostics.py",
    "backend/ai_chat/tests_r4_memory_recovery.py",
})
EXPECTED_SOURCE_PATHS = OLD_SOURCE_PATHS | NEW_SOURCE_PATHS
CHECKPOINT_KEYS = (
    "p4_checkpoint", "p5_checkpoint", "compatibility_checkpoint", "combined_checkpoint",
)


class RecoveryGateError(RuntimeError):
    """A stale or malformed recovery gate fails before run-directory creation."""


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                        separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _ordinary_repo_file(relative: str) -> Path:
    candidate = Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts or not relative:
        raise RecoveryGateError("approval includes an unsafe repository-relative path")
    current = ROOT
    for piece in candidate.parts:
        current = current / piece
        info = current.lstat()
        if current.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
            raise RecoveryGateError("approval path contains a symlink or reparse point")
    # Use lexical normalization after the component-by-component lstat walk.
    # Windows can deny final-path resolution while a reader has the file open;
    # that should not turn a readable, ordinary source file into an unknown
    # identity or make the frozen-source verification flaky.
    normalized_root = os.path.normcase(os.path.abspath(ROOT))
    normalized = Path(os.path.abspath(current))
    try:
        contained = os.path.commonpath((normalized_root, os.path.normcase(str(normalized)))) == normalized_root
    except ValueError:
        contained = False
    if not contained or not normalized.is_file():
        raise RecoveryGateError("approval path is not an ordinary repository file")
    return normalized


def _file_identity(info) -> tuple[int, int, int, int]:
    if (not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & 0x400):
        raise RecoveryGateError("review reference is not an ordinary file")
    device, inode, size = int(info.st_dev), int(info.st_ino), int(info.st_size)
    modified = int(getattr(info, "st_mtime_ns", -1))
    if inode <= 0 or size < 0 or modified < 0:
        raise RecoveryGateError("review reference identity metadata is incomplete")
    # Windows reports different ctime semantics for path stat and handle fstat;
    # stable file ID, exact size, and modification time are compared instead.
    return device, inode, size, modified


def _read_bounded_ordinary_file(relative: str, *, maximum_bytes: int) -> tuple[Path, bytes]:
    """Read one contained file through a verified handle with a strict byte cap."""
    path = _ordinary_repo_file(relative)
    before = path.lstat()
    before_identity = _file_identity(before)
    if before_identity[2] > maximum_bytes:
        raise RecoveryGateError("review reference exceeds its bounded read size")
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0)
                         | getattr(os, "O_NOINHERIT", 0))
    try:
        opened = os.fstat(descriptor)
        opened_identity = _file_identity(opened)
        if opened_identity != before_identity:
            raise RecoveryGateError("review reference changed before its file handle was opened")

        def read_bounded() -> bytes:
            chunks = []
            remaining = maximum_bytes + 1
            while remaining:
                chunk = os.read(descriptor, remaining)
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            return b"".join(chunks)

        first = read_bounded()
        if len(first) > maximum_bytes:
            raise RecoveryGateError("review reference grew beyond its bounded read size")
        os.lseek(descriptor, 0, os.SEEK_SET)
        second = read_bounded()
        if first != second:
            raise RecoveryGateError("review reference bytes changed while being read")
        after_handle = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    after_path = _ordinary_repo_file(relative).lstat()
    after_identity = _file_identity(after_path)
    if (before_identity != opened_identity or opened_identity != _file_identity(after_handle)
            or _file_identity(after_handle) != after_identity
            or len(first) != after_identity[2]):
        raise RecoveryGateError("review reference was replaced or changed during its bounded read")
    return path, first


def _unique_json_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise RecoveryGateError("review JSON contains a duplicate object key")
        value[key] = item
    return value


def _decode_json_object(raw: bytes, *, label: str) -> dict:
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_json_object)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RecoveryGateError(f"{label} is not valid UTF-8 JSON") from exc
    if type(value) is not dict:
        raise RecoveryGateError(f"{label} must be a JSON object")
    return value


def _ordinary_telemetry_identity(path: Path, *, allow_missing_final: bool = False):
    """Prove the recovery telemetry path is contained and has ordinary components."""
    candidate = Path(os.path.abspath(path))
    try:
        root_text = os.path.normcase(os.path.abspath(ROOT))
        candidate_text = os.path.normcase(str(candidate))
        if os.path.commonpath((root_text, candidate_text)) != root_text:
            raise RecoveryGateError("memory telemetry path escaped the repository")
        relative = candidate.relative_to(ROOT)
        current = ROOT
        for index, piece in enumerate(relative.parts):
            current = current / piece
            final = index == len(relative.parts) - 1
            try:
                info = current.lstat()
            except FileNotFoundError:
                if allow_missing_final and final:
                    return None
                raise
            if current.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
                raise RecoveryGateError("memory telemetry path contains a symlink or reparse point")
            if final:
                return _file_identity(info)
            if not stat.S_ISDIR(info.st_mode):
                raise RecoveryGateError("memory telemetry parent is not an ordinary directory")
    except RecoveryGateError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise RecoveryGateError("memory telemetry path identity could not be proven") from exc
    raise RecoveryGateError("memory telemetry path is empty")


def _stream_identity(stream) -> tuple[int, int, int, int]:
    try:
        return _file_identity(os.fstat(stream.fileno()))
    except (OSError, ValueError, AttributeError) as exc:
        raise RecoveryGateError("memory telemetry handle identity could not be proven") from exc


def _read_json_ref(reference: dict, *, label: str, maximum_bytes: int = 8 * 1024 * 1024) -> tuple[Path, dict]:
    if (type(reference) is not dict or set(reference) != {"path", "sha256"}
            or type(reference.get("path")) is not str
            or type(reference.get("sha256")) is not str
            or not SHA_RE.fullmatch(reference["sha256"])):
        raise RecoveryGateError(f"{label} reference is malformed")
    path, raw = _read_bounded_ordinary_file(reference["path"], maximum_bytes=maximum_bytes)
    if _sha256_bytes(raw) != reference["sha256"]:
        raise RecoveryGateError(f"{label} changed after approval")
    value = _decode_json_object(raw, label=label)
    return path, value


def _normalize_hash_map(value, *, label: str, expected_paths: frozenset[str]) -> dict[str, str]:
    if type(value) is not dict or set(value) != expected_paths:
        raise RecoveryGateError(f"{label} must bind exactly the approved {len(expected_paths)} files")
    result = {}
    for raw_path, digest in value.items():
        if type(raw_path) is not str or type(digest) is not str or not SHA_RE.fullmatch(digest):
            raise RecoveryGateError(f"{label} contains a malformed path or SHA-256")
        path = raw_path.replace("\\", "/")
        if path in result:
            raise RecoveryGateError(f"{label} contains duplicate normalized paths")
        result[path] = digest
    if set(result) != expected_paths:
        raise RecoveryGateError(f"{label} path normalization changed its exact scope")
    return result


def _validate_checkpoint_bindings(value: dict, runner) -> dict:
    if type(value) is not dict or set(value) != set(CHECKPOINT_KEYS):
        raise RecoveryGateError("recovery approval must bind all four immutable checkpoint references")
    expected = {
        "p4_checkpoint": runner.P4_CHECKPOINT_REF,
        "p5_checkpoint": runner.P5_CHECKPOINT_REF,
        "compatibility_checkpoint": runner.COMPATIBILITY_CHECKPOINT_REF,
        "combined_checkpoint": runner.COMBINED_CHECKPOINT_REF,
    }
    normalized = {}
    for key in CHECKPOINT_KEYS:
        ref = value.get(key)
        if type(ref) is not dict or set(ref) != {"path", "sha256"} or ref != expected[key]:
            raise RecoveryGateError(f"recovery approval has a stale {key} identity")
        normalized[key] = dict(ref)
    return normalized


def _parse_utc(value, *, label: str) -> datetime:
    if type(value) is not str:
        raise RecoveryGateError(f"{label} must be an explicit UTC timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RecoveryGateError(f"{label} is malformed") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise RecoveryGateError(f"{label} must use an explicit UTC offset")
    return parsed.astimezone(UTC)


def validate_profile_window(now: datetime, target: datetime, *, duration_seconds: int = PROFILE_SECONDS) -> None:
    """Require a future fixed target with enough real time for the full profile."""
    if now.tzinfo is None or target.tzinfo is None:
        raise RecoveryGateError("recovery target arithmetic requires timezone-aware UTC values")
    remaining = (target.astimezone(UTC) - now.astimezone(UTC)).total_seconds()
    if remaining < duration_seconds:
        raise RecoveryGateError("new target cannot prove the full actual monotonic recovery duration")
    if remaining > PROFILE_MAX_APPROVAL_LEAD_SECONDS:
        raise RecoveryGateError("new target exceeds the bounded recovery start window")


def _validate_common_review(
    review: dict,
    *,
    target_text: str,
    source_bindings: dict[str, str],
    checkpoint_bindings: dict,
    owned_run_root: str,
    expected_status: str,
    label: str,
) -> None:
    if (review.get("status") != expected_status
            or review.get("profile") != {"name": PROFILE_NAME, "duration_seconds": PROFILE_SECONDS}
            or review.get("target_utc") != target_text
            or review.get("owned_run_root") != owned_run_root):
        raise RecoveryGateError(f"{label} status/profile/target/run-root binding is stale")
    bound = _normalize_hash_map(
        review.get("bound_files_sha256"), label=f"{label} bound_files_sha256",
        expected_paths=EXPECTED_SOURCE_PATHS,
    )
    if bound != source_bindings or review.get("checkpoint_bindings") != checkpoint_bindings:
        raise RecoveryGateError(f"{label} does not bind the same exact 16 files and four checkpoints")


def _validate_guard(guard_ref: dict, *, source_bindings: dict[str, str]) -> dict:
    if (type(guard_ref) is not dict
            or set(guard_ref) != {"path", "sha256", "status", "bound_files_sha256"}
            or guard_ref.get("status") != "CLEAN"):
        raise RecoveryGateError("recovery approval lacks its exact CLEAN current guard")
    bound = _normalize_hash_map(
        guard_ref.get("bound_files_sha256"), label="current guard bound_files_sha256",
        expected_paths=EXPECTED_SOURCE_PATHS,
    )
    if bound != source_bindings:
        raise RecoveryGateError("current guard does not bind the exact current 16-file map")
    path, record = _read_json_ref({"path": guard_ref["path"], "sha256": guard_ref["sha256"]},
                                  label="current memory recovery guard")
    if record.get("schema_version") == "r4-p5-memory-recovery-current-guard/v1":
        raw_bound = _normalize_hash_map(
            record.get("bound_files_sha256"), label="guard record bound_files_sha256",
            expected_paths=EXPECTED_SOURCE_PATHS,
        )
        if record.get("status") != "CLEAN" or raw_bound != source_bindings:
            raise RecoveryGateError("memory recovery guard record is not CLEAN for these exact source bytes")
    elif record.get("schema_version") == "r4-foundation-postimage-report/v2":
        if record.get("guard_status_at_record") != "CLEAN":
            raise RecoveryGateError("native guard record was not CLEAN when recorded")
        rows = record.get("owned_postimages")
        if type(rows) is not dict or set(rows) != EXPECTED_SOURCE_PATHS:
            raise RecoveryGateError("native guard record does not cover the exact 16 source paths")
        postimages = {}
        for relative, item in rows.items():
            if type(item) is not dict or set(item) != {"before", "postimage"}:
                raise RecoveryGateError("native guard record has a malformed postimage row")
            postimages[relative] = item["postimage"]
        if postimages != source_bindings:
            raise RecoveryGateError("native guard postimages differ from the recovery source map")
    else:
        raise RecoveryGateError("current guard uses an unrecognized recovery guard schema")
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": guard_ref["sha256"],
            "status": "CLEAN", "bound_files_sha256": source_bindings}


def _validate_root_readiness(
    reference: dict,
    *,
    target_text: str,
    source_bindings: dict[str, str],
    checkpoint_bindings: dict,
    owned_run_root: str,
    now: datetime,
) -> dict:
    path, readiness = _read_json_ref(reference, label="fresh root recovery readiness")
    if readiness.get("schema_version") != "r4-p5-memory-recovery-readiness/v1":
        raise RecoveryGateError("root readiness has an unrecognized schema")
    _validate_common_review(
        readiness, target_text=target_text, source_bindings=source_bindings,
        checkpoint_bindings=checkpoint_bindings, owned_run_root=owned_run_root,
        expected_status="READY_FOR_RUNTIME", label="root readiness",
    )
    created = _parse_utc(readiness.get("created_at_utc"), label="root readiness created_at_utc")
    age = (now - created).total_seconds()
    if age < 0 or age > MAX_APPROVAL_AGE_SECONDS:
        raise RecoveryGateError("root readiness is future-dated or stale")
    preflight = readiness.get("host_memory_preflight")
    if type(preflight) is not dict:
        raise RecoveryGateError("root readiness lacks its fresh host-memory prerequisite")
    measured_at = _parse_utc(preflight.get("captured_at_utc"), label="host memory captured_at_utc")
    if (now - measured_at).total_seconds() < 0 or (now - measured_at).total_seconds() > 5 * 60:
        raise RecoveryGateError("host-memory prerequisite is stale or future-dated")
    if (preflight.get("status") != "PASS"
            or type(preflight.get("physical_available_bytes")) is not int
            or preflight["physical_available_bytes"] < 1536 * 1024 ** 2):
        raise RecoveryGateError("host-memory prerequisite is below the unchanged 64-client floor")
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": reference["sha256"],
            "host_memory_preflight": preflight}


def _validate_sol_reviews(
    entries: list,
    *,
    target_text: str,
    source_bindings: dict[str, str],
    checkpoint_bindings: dict,
    owned_run_root: str,
    now: datetime,
) -> list[dict]:
    if type(entries) is not list or len(entries) != 2:
        raise RecoveryGateError("recovery approval must bind exactly two fresh Sol reviews")
    validated = []
    roles = set()
    reviewers = set()
    paths = set()
    for index, entry in enumerate(entries):
        path, review = _read_json_ref(entry, label=f"memory recovery Sol review {index + 1}")
        if review.get("schema_version") != "r4-p5-memory-recovery-sol-review/v1":
            raise RecoveryGateError("memory recovery Sol review has an unrecognized schema")
        _validate_common_review(
            review, target_text=target_text, source_bindings=source_bindings,
            checkpoint_bindings=checkpoint_bindings, owned_run_root=owned_run_root,
            expected_status="READY_FOR_RUNTIME", label=f"memory recovery Sol review {index + 1}",
        )
        created = _parse_utc(review.get("created_at_utc"), label="Sol review created_at_utc")
        age = (now - created).total_seconds()
        if age < 0 or age > MAX_APPROVAL_AGE_SECONDS:
            raise RecoveryGateError("one or more recovery Sol reviews are future-dated or stale")
        role = review.get("reviewer_role")
        reviewer = review.get("reviewer_id")
        if role not in {"architecture", "independent"} or type(reviewer) is not str or not reviewer.strip():
            raise RecoveryGateError("recovery Sol review lacks its required role or reviewer identity")
        roles.add(role)
        reviewers.add(reviewer.strip())
        paths.add(path)
        validated.append({"path": path.relative_to(ROOT).as_posix(), "sha256": entry["sha256"],
                          "reviewer_role": role, "reviewer_id": reviewer.strip()})
    if roles != {"architecture", "independent"} or len(reviewers) != 2 or len(paths) != 2:
        raise RecoveryGateError("recovery reviews must be two distinct architecture/independent receipts")
    return validated


def _hash_source_map() -> dict[str, str]:
    hashes = {}
    for relative in EXPECTED_SOURCE_PATHS:
        _path, raw = _read_bounded_ordinary_file(relative, maximum_bytes=16 * 1024 * 1024)
        hashes[relative] = hashlib.sha256(raw).hexdigest()
    return hashes


def _load_base_runner(expected_sha256: str):
    relative = "scripts/run_r4_native_v2_soak.py"
    path, raw = _read_bounded_ordinary_file(relative, maximum_bytes=16 * 1024 * 1024)
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise RecoveryGateError("frozen P5 supervisor bytes differ from the approved source map")
    spec = importlib.util.spec_from_file_location("r4_native_v2_soak_frozen_for_memory_recovery", path)
    if spec is None or spec.loader is None:
        raise RecoveryGateError("frozen P5 supervisor could not be loaded")
    module = importlib.util.module_from_spec(spec)
    previous_dont_write_bytecode = sys.dont_write_bytecode
    try:
        # Loading the frozen implementation is read-only: do not create or
        # update a __pycache__ entry alongside its protected source file.
        sys.dont_write_bytecode = True
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous_dont_write_bytecode
    expected_runs_root = os.path.normcase(os.path.abspath(
        ROOT / "output" / "r4_sustained_20261011_to20261012" / "p5_soak_runs"))
    actual_runs_root = os.path.normcase(os.path.abspath(module.P5_RUNS_ROOT))
    if (module.DEFAULT_TARGET_UTC != datetime(2026, 10, 12, 6, 0, tzinfo=UTC)
            or actual_runs_root != expected_runs_root):
        raise RecoveryGateError("frozen P5 target default or contained run-root identity changed")
    return module


def verify_recovery_approval(path: Path, *, now: datetime | None = None) -> tuple[dict, object]:
    """Validate new target, fresh reviews, frozen provenance, and all 16 bytes."""
    now = now or _utc_now()
    try:
        approval_path_abs = Path(os.path.abspath(path))
        if not approval_path_abs.is_relative_to(ROOT):
            raise RecoveryGateError("recovery approval must be inside this repository")
        approval_path, approval_raw = _read_bounded_ordinary_file(
            approval_path_abs.relative_to(ROOT).as_posix(), maximum_bytes=8 * 1024 * 1024,
        )
        approval = _decode_json_object(approval_raw, label="recovery approval")
    except RecoveryGateError:
        raise
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RecoveryGateError("recovery approval could not be read") from exc
    required_keys = {
        "schema_version", "status", "profile", "target_utc", "issued_at_utc",
        "expires_at_utc", "owned_run_root", "base_review_receipt", "source_bindings",
        "checkpoint_bindings", "current_guard", "sol_review_receipts", "root_readiness",
    }
    if type(approval) is not dict or set(approval) != required_keys:
        raise RecoveryGateError("recovery approval has missing or unexpected top-level fields")
    if (approval.get("schema_version") != "r4-p5-memory-recovery-runtime-approval/v1"
            or approval.get("status") != "MEMORY_RECOVERY_RUNTIME_APPROVED"
            or approval.get("profile") != {"name": PROFILE_NAME, "duration_seconds": PROFILE_SECONDS}):
        raise RecoveryGateError("recovery approval schema, status, or actual-time profile is not approved")
    target = _parse_utc(approval.get("target_utc"), label="recovery target_utc")
    target_text = target.isoformat()
    if approval.get("target_utc") != target_text:
        raise RecoveryGateError("recovery target timestamp is not canonical UTC")
    validate_profile_window(now, target)
    issued = _parse_utc(approval.get("issued_at_utc"), label="approval issued_at_utc")
    expires = _parse_utc(approval.get("expires_at_utc"), label="approval expires_at_utc")
    if issued > now or expires <= now or expires <= issued or (expires - issued).total_seconds() > MAX_APPROVAL_AGE_SECONDS:
        raise RecoveryGateError("recovery approval is expired, future-dated, or has an excessive validity window")
    if (now - issued).total_seconds() > MAX_APPROVAL_AGE_SECONDS:
        raise RecoveryGateError("recovery approval is stale")
    owned_run_root = approval.get("owned_run_root")
    expected_owned_run_root = "output/r4_sustained_20261011_to20261012/p5_soak_runs"
    if owned_run_root != expected_owned_run_root:
        raise RecoveryGateError("recovery approval points outside the existing contained P5 run root")

    source_bindings = _normalize_hash_map(
        approval.get("source_bindings"), label="recovery source_bindings",
        expected_paths=EXPECTED_SOURCE_PATHS,
    )
    current_sources = _hash_source_map()
    if source_bindings != current_sources:
        raise RecoveryGateError("recovery source hashes do not match all exact current 16 files")
    runner = _load_base_runner(source_bindings["scripts/run_r4_native_v2_soak.py"])
    checkpoint_bindings = _validate_checkpoint_bindings(approval.get("checkpoint_bindings"), runner)
    old_source_bindings = {key: source_bindings[key] for key in OLD_SOURCE_PATHS}

    base_path, _base_record = _read_json_ref(approval.get("base_review_receipt"),
                                             label="frozen P4/P5 provenance review")
    base_result = runner.verify_runtime_approval(
        p4_checkpoint_path=Path(os.path.abspath(runner.P4_CHECKPOINT_DEFAULT)),
        p5_checkpoint_path=Path(os.path.abspath(runner.P5_CHECKPOINT_DEFAULT)),
        compatibility_checkpoint_path=Path(os.path.abspath(runner.COMPATIBILITY_CHECKPOINT_DEFAULT)),
        combined_checkpoint_path=Path(os.path.abspath(runner.COMBINED_CHECKPOINT_DEFAULT)),
        review_receipt_path=base_path,
    )
    if base_result.get("status") != "P4_P5_RUNTIME_APPROVED" or base_result.get("bound_files_sha256") != old_source_bindings:
        raise RecoveryGateError("prior base review is not limited to validating the unchanged frozen P4/P5 provenance")

    guard = _validate_guard(approval.get("current_guard"), source_bindings=source_bindings)
    readiness = _validate_root_readiness(
        approval.get("root_readiness"), target_text=target_text,
        source_bindings=source_bindings, checkpoint_bindings=checkpoint_bindings,
        owned_run_root=owned_run_root, now=now,
    )
    sol_reviews = _validate_sol_reviews(
        approval.get("sol_review_receipts"), target_text=target_text,
        source_bindings=source_bindings, checkpoint_bindings=checkpoint_bindings,
        owned_run_root=owned_run_root, now=now,
    )
    return ({
        "status": approval["status"],
        "profile": dict(approval["profile"]),
        "target_utc": target.isoformat(),
        "issued_at_utc": issued.isoformat(),
        "expires_at_utc": expires.isoformat(),
        "owned_run_root": owned_run_root,
        "approval_path": approval_path.relative_to(ROOT).as_posix(),
            "approval_sha256": hashlib.sha256(approval_raw).hexdigest(),
        "base_review_receipt": base_result["review_receipt"],
        "checkpoint_bindings": checkpoint_bindings,
        "source_bindings": source_bindings,
        "current_guard": guard,
        "root_readiness": readiness,
        "sol_review_receipts": sol_reviews,
    }, runner)


def _verify_approval_footprint(approval_path: Path, expected_sha256: str) -> tuple[dict, dict[str, str]]:
    """Rehash the approved document, all direct receipts/checkpoints, and all 16 sources."""
    relative = Path(os.path.abspath(approval_path)).relative_to(ROOT).as_posix()
    _path, raw = _read_bounded_ordinary_file(relative, maximum_bytes=8 * 1024 * 1024)
    if _sha256_bytes(raw) != expected_sha256:
        raise RecoveryGateError("recovery approval bytes changed at the final effects boundary")
    document = _decode_json_object(raw, label="recovery approval")
    source_bindings = _normalize_hash_map(
        document.get("source_bindings"), label="final recovery source_bindings",
        expected_paths=EXPECTED_SOURCE_PATHS,
    )
    references = [
        ("frozen P4/P5 provenance", document.get("base_review_receipt")),
        ("root readiness", document.get("root_readiness")),
    ]
    reviews = document.get("sol_review_receipts")
    if type(reviews) is not list or len(reviews) != 2:
        raise RecoveryGateError("final approval footprint lacks exactly two Sol review references")
    references.extend((f"Sol review {index + 1}", item) for index, item in enumerate(reviews))
    checkpoints = document.get("checkpoint_bindings")
    if type(checkpoints) is not dict or set(checkpoints) != set(CHECKPOINT_KEYS):
        raise RecoveryGateError("final approval footprint lacks the exact four checkpoints")
    references.extend((f"checkpoint {key}", item) for key, item in checkpoints.items())
    for label, reference in references:
        _read_json_ref(reference, label=f"final {label}")
    # The approval's current_guard envelope deliberately includes status and
    # bound_files_sha256 beside path/SHA. Validate that complete contract and
    # re-read its referenced record through the dedicated guard validator.
    _validate_guard(document.get("current_guard"), source_bindings=source_bindings)
    if _hash_source_map() != source_bindings:
        raise RecoveryGateError("final approval source bytes changed before effects")
    return document, source_bindings


def _final_pre_run_directory_gate(approval_path: Path, prior: dict, diagnostics) -> dict:
    """Refresh all semantic approval checks and memory before making the owned UUID directory."""
    fresh, _base = verify_recovery_approval(approval_path)
    if fresh["approval_sha256"] != prior["approval_sha256"]:
        raise RecoveryGateError("recovery approval changed while the pre-run directory gate was refreshed")
    document, sources = _verify_approval_footprint(approval_path, fresh["approval_sha256"])
    if sources != fresh["source_bindings"]:
        raise RecoveryGateError("final source references differ from the semantically verified source map")
    resource = _launch_resource_prerequisite(diagnostics)
    latest, _latest_base = verify_recovery_approval(approval_path)
    if latest["approval_sha256"] != fresh["approval_sha256"]:
        raise RecoveryGateError("approval changed during the final physical-memory capture")
    document, sources = _verify_approval_footprint(approval_path, latest["approval_sha256"])
    if sources != latest["source_bindings"]:
        raise RecoveryGateError("source bytes changed during final reference verification")
    target = _parse_utc(latest["target_utc"], label="final recovery target_utc")
    now = _utc_now()
    validate_profile_window(now, target)
    issued = _parse_utc(document.get("issued_at_utc"), label="final approval issued_at_utc")
    expires = _parse_utc(document.get("expires_at_utc"), label="final approval expires_at_utc")
    if issued > now or expires <= now or (now - issued).total_seconds() > MAX_APPROVAL_AGE_SECONDS:
        raise RecoveryGateError("approval expired or became stale during the final memory/reference checks")
    host = latest["root_readiness"].get("host_memory_preflight", {})
    measured_at = _parse_utc(host.get("captured_at_utc"), label="final root memory timestamp")
    if (host.get("status") != "PASS"
            or type(host.get("physical_available_bytes")) is not int
            or host["physical_available_bytes"] < 1536 * 1024 ** 2
            or (now - measured_at).total_seconds() < 0
            or (now - measured_at).total_seconds() > 5 * 60):
        raise RecoveryGateError("root readiness memory evidence is stale or below the unchanged 64-client floor")
    return {"approval": latest, "resource_prerequisite": resource}


def validate_ordered_burst_slots(ledger: list[dict]) -> list[str]:
    """Return truthful gaps for the five full-profile actual-time obligations."""
    gaps = []
    if type(ledger) is not list:
        return ["recovery burst-slot ledger is malformed"]
    if len(ledger) != len(REQUIRED_BURST_TIERS):
        gaps.append(f"expected five actual hourly burst slots; recorded {len(ledger)}")
    previous = None
    seen_case_ids = set()
    for index, expected_tier in enumerate(REQUIRED_BURST_TIERS):
        if index >= len(ledger):
            gaps.append(f"hourly burst slot {index + 1} ({expected_tier}) was not run")
            continue
        slot = ledger[index]
        if type(slot) is not dict or slot.get("ordinal") != index + 1:
            gaps.append(f"hourly burst slot {index + 1} ordinal is invalid")
            continue
        if slot.get("expected_tier") != expected_tier or slot.get("tier") != expected_tier:
            gaps.append(f"hourly burst slot {index + 1} did not run the ordered {expected_tier}-client tier")
        elapsed = slot.get("elapsed_monotonic_seconds")
        if type(elapsed) not in {int, float} or elapsed < 0:
            gaps.append(f"hourly burst slot {index + 1} has no actual monotonic timestamp")
        elif previous is not None and elapsed - previous < 3600.0:
            gaps.append(f"hourly burst slot {index + 1} was accelerated before one real hour elapsed")
        elif index == 0 and elapsed > 3600.0:
            gaps.append("first hourly burst slot started more than one real hour into the profile")
        elif index == len(REQUIRED_BURST_TIERS) - 1 and elapsed >= PROFILE_SECONDS - 360.0:
            gaps.append("last hourly burst slot started after the six-minute new-effect cutoff")
        if type(elapsed) in {int, float}:
            previous = elapsed
        try:
            _parse_utc(slot.get("started_at_utc"), label=f"hourly burst slot {index + 1} UTC")
        except RecoveryGateError:
            gaps.append(f"hourly burst slot {index + 1} lacks a valid actual UTC timestamp")
        families = slot.get("families")
        if type(families) is not dict or set(families) != set(BURST_FAMILIES):
            gaps.append(f"hourly burst slot {index + 1} lacks both native burst families")
            continue
        for family in BURST_FAMILIES:
            result = families[family]
            if (type(result) is not dict or result.get("status") != "PASS"
                    or result.get("tier") != expected_tier
                    or result.get("reported_distinct_backend_pids") != expected_tier
                    or type(result.get("case_id")) is not str or not result.get("case_id")):
                gaps.append(f"hourly burst slot {index + 1} {family} did not pass at the expected tier")
                continue
            if result["case_id"] in seen_case_ids:
                gaps.append(f"hourly burst slot {index + 1} reused a prior case identifier")
            seen_case_ids.add(result["case_id"])
    return gaps


def _retained_state_counts(supervisor) -> dict:
    return {
        "completed_watch_items": len(supervisor.completed_watch),
        "family_result_items": sum(len(items) for items in supervisor.family_results.values()),
        "family_case_ids": sum(len(item.get("cases", ())) for item in supervisor.families.values()),
        "unknown_terminal_watches": len(supervisor.unknown_terminal_watches),
        "long_age_cases": len(supervisor.long_age_cases),
        "v1_sentinel_watches": len(supervisor.v1_sentinel_watches),
    }


def count_distinct_maximum_axis_successes(results: list[dict]) -> int:
    """Count separately identified exact 12-root 3-by-2 PASS cases."""
    if type(results) is not list:
        return 0
    identifiers = set()
    for item in results:
        if type(item) is not dict or item.get("status") != "PASS":
            continue
        detail = item.get("detail")
        case_id = item.get("case_id")
        if (type(detail) is dict and type(case_id) is str and case_id
                and detail.get("root_count") == 12
                and len(detail.get("objectives", ())) == 3
                and len(detail.get("entities", ())) == 2):
            identifiers.add(case_id)
    return len(identifiers)


def make_recovery_supervisor_class(base_runner):
    """Build a versioned subclass without patching the frozen supervisor file."""

    class RecoveryRunSupervisor(base_runner.RunSupervisor):
        """P5 case/oracle methods stay inherited unchanged."""

        def __init__(self, *, diagnostics, run_id: str, run_dir: Path,
                     port: int, environment: dict[str, str], approval: dict,
                     target: datetime, telemetry_path: Path):
            self._diagnostics = diagnostics
            self._telemetry_path = telemetry_path
            self._telemetry_stream = None
            self._telemetry_identity = None
            self._telemetry_size = 0
            self._telemetry_problem = None
            self._memory_sample_lock = __import__("threading").Lock()
            self._last_memory_sample_mono = None
            self._last_memory_sample = None
            self._first_postgres_memory_sample = False
            self._expected_postmaster_identity = None
            self._memory_sample_count = 0
            self._memory_unknown_count = 0
            self._memory_postgres_sample_count = 0
            self._memory_min_physical_available = None
            self._memory_min_commit_headroom = None
            self._memory_peak_controller_ws = 0
            self._memory_peak_controller_private = 0
            self._memory_peak_postmaster_ws = 0
            self._memory_peak_postmaster_private = 0
            self._memory_peak_postgres_ws_total = 0
            self._memory_peak_postgres_private_total = 0
            self._memory_first_controller = None
            self._memory_first_postgres = None
            self._memory_last_controller = None
            self._memory_last_postgres = None
            self._memory_diagnostic_failure_recorded = False
            self._controller_working_set_cap_recorded = False
            self._last_recovery_burst_started_mono = None
            self.recovery_burst_slots = []
            super().__init__(run_id=run_id, run_dir=run_dir, port=port,
                             environment=environment, approval=approval, target=target)
            if _ordinary_telemetry_identity(telemetry_path, allow_missing_final=True) is not None:
                raise RecoveryGateError("memory telemetry path already exists")
            self._telemetry_stream = telemetry_path.open("x+b")
            try:
                opened = _stream_identity(self._telemetry_stream)
                path_identity = _ordinary_telemetry_identity(telemetry_path)
                if path_identity != opened:
                    raise RecoveryGateError("new memory telemetry path does not match its exclusive handle")
                self._telemetry_identity = opened[:2]
                self._telemetry_stream.flush()
                os.fsync(self._telemetry_stream.fileno())
            except BaseException:
                try:
                    self._telemetry_stream.close()
                except BaseException:  # noqa: BLE001, S110 - preserve the first constructor failure
                    pass
                raise

        def _verify_telemetry_file(self, *, expected_size: int) -> None:
            if self._telemetry_stream is None or self._telemetry_stream.closed:
                raise RecoveryGateError("memory telemetry handle is closed")
            handle_identity = _stream_identity(self._telemetry_stream)
            path_identity = _ordinary_telemetry_identity(self._telemetry_path)
            if (handle_identity[:2] != self._telemetry_identity
                    or path_identity[:2] != self._telemetry_identity
                    or handle_identity != path_identity
                    or handle_identity[2] != expected_size):
                raise RecoveryGateError("memory telemetry path or bytes changed outside the owned handle")

        def _append_telemetry(self, payload: bytes) -> None:
            if self._telemetry_size + len(payload) > MAX_TELEMETRY_BYTES:
                raise RecoveryGateError("bounded memory telemetry byte limit was reached")
            self._verify_telemetry_file(expected_size=self._telemetry_size)
            written = self._telemetry_stream.write(payload)
            if written != len(payload):
                raise RecoveryGateError("memory telemetry handle wrote an incomplete sample")
            self._telemetry_stream.flush()
            os.fsync(self._telemetry_stream.fileno())
            new_size = self._telemetry_size + len(payload)
            self._verify_telemetry_file(expected_size=new_size)
            self._telemetry_size = new_size

        def _read_telemetry_digest(self) -> tuple[int, str]:
            self._telemetry_stream.flush()
            os.fsync(self._telemetry_stream.fileno())
            self._verify_telemetry_file(expected_size=self._telemetry_size)
            before = _stream_identity(self._telemetry_stream)
            if before[2] > MAX_TELEMETRY_BYTES:
                raise RecoveryGateError("memory diagnostics exceeded the bounded telemetry size")
            digest = hashlib.sha256()
            self._telemetry_stream.seek(0)
            total = 0
            while total <= MAX_TELEMETRY_BYTES:
                chunk = self._telemetry_stream.read(min(64 * 1024, MAX_TELEMETRY_BYTES + 1 - total))
                if not chunk:
                    break
                digest.update(chunk)
                total += len(chunk)
            after = _stream_identity(self._telemetry_stream)
            if (total != self._telemetry_size or total > MAX_TELEMETRY_BYTES
                    or before != after or _ordinary_telemetry_identity(self._telemetry_path) != after):
                raise RecoveryGateError("memory telemetry changed during its bounded same-handle digest")
            self._telemetry_stream.seek(0, os.SEEK_END)
            return total, digest.hexdigest()

        def write_manifest(self, *, args):
            return super().write_manifest(args=args)

        def _resource_snapshot(self, *, startup: bool = False, force_memory_sample: bool = False) -> dict:
            snapshot = super()._resource_snapshot(startup=startup)
            with self._memory_sample_lock:
                now_mono = time.monotonic()
                force_postgres_sample = self.postgres_started and not self._first_postgres_memory_sample
                if (self._last_memory_sample_mono is not None and not force_postgres_sample
                        and not force_memory_sample
                        and now_mono - self._last_memory_sample_mono < TELEMETRY_INTERVAL_SECONDS):
                    return snapshot
                activity = snapshot.get("postgres_activity", {"status": "NOT_RUN"})
                sample = self._diagnostics.capture_sample(
                    run_dir=self.run_dir,
                    runs_root=base_runner.P5_RUNS_ROOT,
                    expected_port=self.port,
                    postgres_activity=activity,
                    expected_postgres_image=base_runner.PG_BIN / "postgres.exe",
                    minimum_creation_filetime=self._diagnostics.utc_to_filetime_hex(
                        self.actual_started_utc,
                    ),
                    expected_postmaster_identity=self._expected_postmaster_identity,
                )
                sample["elapsed_monotonic_seconds"] = round(now_mono - self.started_monotonic, 3)
                sample["retained_state_counts"] = _retained_state_counts(self)
                controller = sample.get("controller")
                controller_ws = (controller.get("working_set_bytes")
                                 if type(controller) is dict else None)
                controller_ws_known = (
                    type(controller) is dict
                    and controller.get("status") == "PASS"
                    and type(controller_ws) is int
                    and controller_ws >= 0
                )
                if not controller_ws_known:
                    if type(controller) is not dict:
                        controller = {"status": "UNKNOWN", "working_set_bytes": None}
                        sample["controller"] = controller
                    elif controller.get("status") == "PASS":
                        controller["status"] = "UNKNOWN"
                    sample["status"] = "UNKNOWN"
                    sample.setdefault("errors", []).append({
                        "component": "controller_working_set",
                        "error_type": "UnknownWorkingSet",
                        "error": "controller working-set bytes were not a known nonnegative integer",
                    })
                if sample.get("owned_postgres", {}).get("status") == "PASS":
                    identity = sample["owned_postgres"].get("postmaster_identity")
                    if type(identity) is not dict:
                        sample["status"] = "UNKNOWN"
                        sample.setdefault("errors", []).append({
                            "component": "owned_postgres_identity_latch",
                            "error_type": "DiagnosticsError",
                            "error": "passing PostgreSQL sample lacked a stable postmaster identity",
                        })
                    else:
                        self._expected_postmaster_identity = identity
                try:
                    payload = _json_bytes(sample)
                    self._append_telemetry(payload)
                except Exception as exc:  # noqa: BLE001 - any sample persistence error must latch diagnostics UNKNOWN
                    self._telemetry_problem = self._telemetry_problem or {
                        "error_type": type(exc).__name__, "error": str(exc),
                    }
                    sample["status"] = "UNKNOWN"
                    sample.setdefault("errors", []).append({
                        "component": "telemetry_persistence", "error_type": type(exc).__name__,
                        "error": str(exc),
                    })
                self._last_memory_sample_mono = now_mono
                self._memory_sample_count += 1
                if sample.get("owned_postgres", {}).get("status") == "PASS":
                    self._first_postgres_memory_sample = True
                self._last_memory_sample = sample
                self._accumulate_memory_sample(sample)
                available = sample.get("system", {}).get("physical_available_bytes")
                required_floor = (base_runner.STARTUP_MIN_AVAILABLE_BYTES if startup
                                  else base_runner.STEADY_MIN_AVAILABLE_BYTES)
                if (sample.get("status") == "PASS" and type(available) is int
                        and available < required_floor and not self.resource_cap_latched):
                    self._latch_fresh_resource_floor(
                        available=available, required=required_floor, sample=sample,
                        boundary="startup" if startup else "steady_state",
                    )
                snapshot["memory_recovery_sample"] = {
                    "status": sample.get("status"),
                    "sample_index": self._memory_sample_count,
                    "telemetry_path": self._telemetry_path.relative_to(ROOT).as_posix(),
                }
                if sample.get("status") != "PASS":
                    self._latch_memory_diagnostic_failure(sample)
                if controller_ws_known and controller_ws > base_runner.MAX_PROCESS_WORKING_SET_BYTES:
                    self._latch_controller_working_set_cap(
                        working_set=controller_ws, sample=sample,
                    )
            return snapshot

        def _accumulate_memory_sample(self, sample: dict) -> None:
            if sample.get("status") != "PASS":
                self._memory_unknown_count += 1
            system = sample.get("system", {})
            physical = system.get("physical_available_bytes")
            commit = system.get("commit_headroom_bytes")
            if type(physical) is int:
                self._memory_min_physical_available = (
                    physical if self._memory_min_physical_available is None
                    else min(self._memory_min_physical_available, physical)
                )
            if type(commit) is int:
                self._memory_min_commit_headroom = (
                    commit if self._memory_min_commit_headroom is None
                    else min(self._memory_min_commit_headroom, commit)
                )
            controller = sample.get("controller", {})
            if controller.get("status") == "PASS":
                ws, private = controller.get("working_set_bytes"), controller.get("private_bytes")
                self._memory_peak_controller_ws = max(self._memory_peak_controller_ws, ws or 0)
                self._memory_peak_controller_private = max(self._memory_peak_controller_private, private or 0)
                point = {"working_set_bytes": ws, "private_bytes": private,
                         "elapsed_monotonic_seconds": sample["elapsed_monotonic_seconds"]}
                if self._memory_first_controller is None:
                    self._memory_first_controller = point
                self._memory_last_controller = point
            pg = sample.get("owned_postgres", {})
            if pg.get("status") == "PASS":
                self._memory_postgres_sample_count += 1
                postmaster = pg.get("postmaster", {})
                ws = postmaster.get("working_set_bytes")
                private = postmaster.get("private_bytes")
                if type(ws) is int:
                    self._memory_peak_postmaster_ws = max(self._memory_peak_postmaster_ws, ws)
                if type(private) is int:
                    self._memory_peak_postmaster_private = max(self._memory_peak_postmaster_private, private)
                totals = pg.get("memory_totals", {})
                total_ws, total_private = totals.get("working_set_bytes"), totals.get("private_bytes")
                if type(total_ws) is int:
                    self._memory_peak_postgres_ws_total = max(self._memory_peak_postgres_ws_total, total_ws)
                if type(total_private) is int:
                    self._memory_peak_postgres_private_total = max(
                        self._memory_peak_postgres_private_total, total_private,
                    )
                point = {"postmaster_working_set_bytes": ws, "postmaster_private_bytes": private,
                         "postmaster_and_sampled_db_backends_working_set_bytes": total_ws,
                         "postmaster_and_sampled_db_backends_private_bytes": total_private,
                         "backend_process_count": totals.get("process_count", 0) - 1,
                         "elapsed_monotonic_seconds": sample["elapsed_monotonic_seconds"]}
                if self._memory_first_postgres is None:
                    self._memory_first_postgres = point
                self._memory_last_postgres = point

        def _latch_memory_diagnostic_failure(self, sample: dict) -> None:
            self.resource_cap_latched = True
            event = {
                "at_utc": sample.get("captured_at_utc"),
                "elapsed_monotonic_seconds": sample.get("elapsed_monotonic_seconds"),
                "limits": ["recovery_memory_diagnostic_unknown"],
                "sample_index": self._memory_sample_count,
                "system": sample.get("system"),
                "controller": sample.get("controller"),
                "owned_postgres_status": sample.get("owned_postgres", {}).get("status"),
                "errors": sample.get("errors"),
            }
            if not self._memory_diagnostic_failure_recorded:
                self._memory_diagnostic_failure_recorded = True
                self.resource_cap_events.append(event)
                if self.first_failure is None:
                    self.first_failure = {
                        "family": "recovery_memory_diagnostics",
                        "at_utc": event["at_utc"], "detail": event,
                    }
                self._best_effort_event("recovery_memory_diagnostics_unknown", event)
                try:
                    self._record_failure(
                        "P5_01_fresh_full_partial_empty",
                        self._next_case_id("P5_01_fresh_full_partial_empty"),
                        RecoveryGateError("required memory diagnostics became unknown"),
                        {"memory_sample_index": self._memory_sample_count,
                         "diagnostic_errors": sample.get("errors", [])},
                    )
                except Exception as exc:  # noqa: BLE001 - preserve the original failure and record logging failure
                    self._best_effort_event("recovery_memory_diagnostic_failure_log_failed", {
                        "error_type": type(exc).__name__, "error": str(exc),
                    })

        def _latch_fresh_resource_floor(self, *, available: int, required: int,
                                        sample: dict, boundary: str) -> None:
            self.resource_cap_latched = True
            event = {
                "at_utc": sample.get("captured_at_utc"),
                "elapsed_monotonic_seconds": sample.get("elapsed_monotonic_seconds"),
                "limits": [f"fresh_physical_available_below_{boundary}_floor"],
                "required_available_bytes": required,
                "measured_available_bytes": available,
                "sample_index": self._memory_sample_count,
            }
            self.resource_cap_events.append(event)
            self._best_effort_event("recovery_fresh_resource_floor_latched", event)
            if self.first_failure is None:
                self.first_failure = {"family": "resource_cap", "at_utc": event["at_utc"],
                                      "detail": event}
            try:
                self._record_failure(
                    "P5_01_fresh_full_partial_empty",
                    self._next_case_id("P5_01_fresh_full_partial_empty"),
                    base_runner.SoakError("fresh physical-memory sample fell below an unchanged effect floor"),
                    event,
                )
            except Exception as exc:  # noqa: BLE001 - failure recording cannot erase the cap latch
                self._best_effort_event("recovery_fresh_resource_floor_log_failed", {
                    "error_type": type(exc).__name__, "error": str(exc),
                })

        def _latch_controller_working_set_cap(self, *, working_set: int, sample: dict) -> None:
            """Latch the frozen controller working-set cap from a fresh sample."""
            self.resource_cap_latched = True
            if self._controller_working_set_cap_recorded:
                return
            self._controller_working_set_cap_recorded = True
            event = {
                "at_utc": sample.get("captured_at_utc"),
                "elapsed_monotonic_seconds": sample.get("elapsed_monotonic_seconds"),
                "limits": ["controller_working_set_above_unchanged_cap"],
                "maximum_working_set_bytes": base_runner.MAX_PROCESS_WORKING_SET_BYTES,
                "measured_working_set_bytes": working_set,
                "sample_index": self._memory_sample_count,
            }
            self.resource_cap_events.append(event)
            self._best_effort_event("recovery_controller_working_set_cap_latched", event)
            if self.first_failure is None:
                self.first_failure = {"family": "resource_cap", "at_utc": event["at_utc"],
                                      "detail": event}
            try:
                self._record_failure(
                    "P5_01_fresh_full_partial_empty",
                    self._next_case_id("P5_01_fresh_full_partial_empty"),
                    base_runner.SoakError("controller working set exceeded the unchanged memory cap"),
                    event,
                )
            except Exception as exc:  # noqa: BLE001 - the latch survives failure-recording errors
                self._best_effort_event("recovery_controller_working_set_cap_log_failed", {
                    "error_type": type(exc).__name__, "error": str(exc),
                })

        def _fresh_effect_gate(self, *, boundary: str, tier: int | None = None,
                               slot_ordinal: int | None = None) -> tuple[bool, str]:
            """Refresh physical/owned diagnostics, then recheck time and every effect latch."""
            if self.runtime_effects_suppressed or self.stop_requested.is_set():
                return False, "owned runtime shutdown suppressed new effects"
            if self.resource_cap_latched:
                return False, "latched resource cap suppressed new effects"
            if slot_ordinal is not None and not self._wait_for_burst_slot_due(slot_ordinal):
                return False, "hourly burst slot was not due within its bounded monotonic wait"
            self._resource_snapshot(force_memory_sample=True)
            sample = self._last_memory_sample or {}
            if self.resource_cap_latched:
                return False, "fresh sample latched a resource cap before new effects"
            system = sample.get("system", {})
            if sample.get("status") != "PASS":
                return False, "fresh bounded memory or owned-process diagnostics are unknown"
            available = system.get("physical_available_bytes")
            if type(available) is not int:
                self._latch_memory_diagnostic_failure(sample)
                return False, "fresh physical-availability value is unknown"
            required = (base_runner._required_available_for_burst_tier(tier)
                        if tier is not None else base_runner.STEADY_MIN_AVAILABLE_BYTES)
            if available < required:
                if available < base_runner.STEADY_MIN_AVAILABLE_BYTES:
                    self._latch_fresh_resource_floor(
                        available=available, required=base_runner.STEADY_MIN_AVAILABLE_BYTES,
                        sample=sample, boundary=boundary,
                    )
                return False, f"fresh physical memory is below the {boundary} floor"

            now_mono = time.monotonic()
            now_utc = _utc_now()
            elapsed = now_mono - self.started_monotonic
            utc_elapsed = (now_utc - self.actual_started_utc).total_seconds()
            if elapsed < 0 or abs(utc_elapsed - elapsed) > 5.0:
                if not self.clock_drift_detected:
                    self.clock_drift_detected = True
                    detail = {"utc_elapsed_seconds": round(utc_elapsed, 3),
                              "monotonic_elapsed_seconds": round(elapsed, 3),
                              "drift_seconds": round(utc_elapsed - elapsed, 3)}
                    self._event("actual_clock_drift_detected", detail)
                    self._record_failure(
                        "P5_01_fresh_full_partial_empty",
                        self._next_case_id("P5_01_fresh_full_partial_empty"),
                        base_runner.SoakError("actual UTC drifted from monotonic elapsed time by more than five seconds"),
                        detail,
                    )
                return False, "actual wall clock and monotonic time differ beyond the five-second bound"
            if (self.runtime_effects_suppressed or self.stop_requested.is_set()
                    or self.resource_cap_latched or self.clock_drift_detected):
                return False, "effect suppression or resource latch changed during diagnostics"
            cutoff = getattr(self, "case_cutoff_utc", self.target - timedelta(minutes=6))
            if now_utc >= cutoff:
                return False, "new-effect cutoff has passed"
            if slot_ordinal is not None and now_mono < self._burst_slot_due_monotonic(slot_ordinal):
                return False, "monotonic schedule has not reached this hourly burst slot"
            return True, "fresh diagnostics and actual-time guards passed"

        def _burst_slot_due_monotonic(self, slot_ordinal: int) -> float:
            if type(slot_ordinal) is not int or not 1 <= slot_ordinal <= len(REQUIRED_BURST_TIERS):
                raise RecoveryGateError("hourly burst slot ordinal is outside the exact five-slot profile")
            phase_due = self.started_monotonic + (slot_ordinal - 1) * 3600.0
            previous = self._last_recovery_burst_started_mono
            if previous is None:
                return phase_due
            if type(previous) not in {int, float} or previous < self.started_monotonic:
                raise RecoveryGateError("previous hourly burst monotonic start is malformed")
            return max(phase_due, previous + 3600.0)

        def _wait_for_burst_slot_due(self, slot_ordinal: int) -> bool:
            due = self._burst_slot_due_monotonic(slot_ordinal)
            started_waiting = time.monotonic()
            remaining = due - started_waiting
            if remaining <= 0:
                return True
            if remaining > MAX_BURST_SLOT_DUE_WAIT_SECONDS:
                return False
            last_progress = started_waiting
            while True:
                self._check_runtime_stop()
                if (self.runtime_effects_suppressed or self.stop_requested.is_set()
                        or self.resource_cap_latched):
                    return False
                now_mono = time.monotonic()
                if now_mono >= due:
                    return True
                if _utc_now() >= getattr(self, "case_cutoff_utc", self.target - timedelta(minutes=6)):
                    return False
                remaining = due - now_mono
                if remaining > MAX_BURST_SLOT_DUE_WAIT_SECONDS:
                    return False
                time.sleep(min(1.0, remaining))
                if time.monotonic() - last_progress >= BURST_SLOT_PROGRESS_INTERVAL_SECONDS:
                    self.update_progress()
                    last_progress = time.monotonic()

        def _run_fresh_cycle(self, cycle_index: int) -> None:
            mode = ("full", "partial", "empty", "maximum")[cycle_index % 4]
            family = ("P5_02_maximum_native_axes" if mode == "maximum"
                      else "P5_01_fresh_full_partial_empty")
            allowed, reason = self._fresh_effect_gate(boundary="ordinary_case")
            if not allowed:
                self.record_not_run(family, {"shape": mode, "reason": reason})
                return
            return super()._run_fresh_cycle(cycle_index)

        def _run_short_grant_case(self) -> None:
            allowed, reason = self._fresh_effect_gate(boundary="short_current_grant")
            if not allowed:
                self.record_not_run("P5_09_short_current_grant_expiry", {"reason": reason})
                return
            return super()._run_short_grant_case()

        def _run_epoch_source_cases(self) -> None:
            allowed, reason = self._fresh_effect_gate(boundary="source_owner_epoch")
            if not allowed:
                self.record_not_run("P5_10_source_and_owner_epoch_changes", {"reason": reason})
                return
            return super()._run_epoch_source_cases()

        def _start_long_age_case(self) -> None:
            allowed, reason = self._fresh_effect_gate(boundary="long_age_seed")
            if not allowed:
                self.record_not_run("P5_08_long_age_artifact_reads", {"reason": reason})
                return
            return super()._start_long_age_case()

        def _run_os_loss_case(self, family: str, phase: str, *, owner_slot: int, seed: int):
            allowed, reason = self._fresh_effect_gate(boundary=f"{family}:{phase}")
            if not allowed:
                self.record_not_run(family, {"phase": phase, "reason": reason})
                return None, {}
            return super()._run_os_loss_case(family, phase, owner_slot=owner_slot, seed=seed)

        def _run_v1_sentinel_case(self, case, family_case_id):
            allowed, reason = self._fresh_effect_gate(boundary="v1_sentinel")
            if not allowed:
                self._record_case("P5_12_terminal_holds_and_v1_sentinel", family_case_id,
                                  "NOT_RUN", {}, detail={"reason": reason})
                return
            return super()._run_v1_sentinel_case(case, family_case_id)

        def _wait_actual_lease_expiry(self, case, *, reserve_seconds: float = 15.0):
            wait = super()._wait_actual_lease_expiry(case, reserve_seconds=reserve_seconds)
            allowed, reason = self._fresh_effect_gate(boundary="typed_recovery_after_real_lease_expiry")
            if not allowed:
                raise base_runner.ResourceCapStop(reason)
            return wait

        def _post_terminal_preimage_effect_gate(self) -> bool:
            try:
                self._check_runtime_stop()
            except base_runner.OwnedRuntimeStop:
                self._mark_captured_terminal_preimages_not_run("NOT_RUN_RUNTIME_STOP")
                raise
            allowed, _reason = self._fresh_effect_gate(boundary="terminal_recovery_after_preimage")
            if not allowed:
                status = ("NOT_RUN_RESOURCE_CAP" if self.resource_cap_latched
                          else "NOT_RUN_EFFECT_GUARD")
                self._mark_captured_terminal_preimages_not_run(status)
                return False
            self._check_runtime_stop()
            return True

        def _run_hourly_bursts(self, tier: int) -> None:
            ordinal = len(self.recovery_burst_slots) + 1
            expected = REQUIRED_BURST_TIERS[ordinal - 1] if ordinal <= len(REQUIRED_BURST_TIERS) else None
            starts = {family: len(self.family_results[family]) for family in BURST_FAMILIES}
            slot = {
                "ordinal": ordinal, "expected_tier": expected, "tier": tier,
                "started_at_utc": _utc_now().isoformat(),
                "elapsed_monotonic_seconds": round(
                    time.monotonic() - self.started_monotonic, 3,
                ),
                "families": {},
            }
            try:
                allowed, reason = self._fresh_effect_gate(
                    boundary="hourly_burst", tier=tier, slot_ordinal=ordinal,
                )
                if allowed:
                    slot["started_at_utc"] = _utc_now().isoformat()
                    slot["elapsed_monotonic_seconds"] = round(
                        time.monotonic() - self.started_monotonic, 3,
                    )
                    self._last_recovery_burst_started_mono = time.monotonic()
                    super()._run_hourly_bursts(tier)
                else:
                    for family in BURST_FAMILIES:
                        self.record_not_run(family, {
                            "tier": tier, "slot_ordinal": ordinal, "reason": reason,
                        })
            finally:
                for family in BURST_FAMILIES:
                    rows = self.family_results[family][starts[family]:]
                    if len(rows) == 1:
                        result = rows[0]
                        slot["families"][family] = {
                            "case_id": result["case_id"], "status": result["status"],
                            "tier": result.get("detail", {}).get("tier"),
                            "reported_distinct_backend_pids": result.get("detail", {}).get(
                                "distinct_execution_pids",
                                result.get("detail", {}).get("distinct_backend_pids"),
                            ),
                        }
                    else:
                        slot["families"][family] = {
                            "case_id": None, "status": "MISSING_OR_MULTIPLE_RECORDS",
                            "tier": None, "record_count": len(rows),
                        }
                self.recovery_burst_slots.append(slot)

        def _memory_diagnostics_summary(self) -> dict:
            size = None
            digest = None
            try:
                size, digest = self._read_telemetry_digest()
            except Exception as exc:  # noqa: BLE001 - expose uncertainty without replacing original runtime failures
                self._telemetry_problem = self._telemetry_problem or {
                    "error_type": type(exc).__name__, "error": str(exc),
                }
            self._close_telemetry_safely()
            return {
                "status": "PASS" if (self._memory_sample_count > 0
                                      and self._memory_unknown_count == 0
                                      and self._memory_postgres_sample_count > 0
                                      and self._telemetry_problem is None
                                      and size is not None and digest is not None) else "UNKNOWN",
                "sample_count": self._memory_sample_count,
                "owned_postgres_sample_count": self._memory_postgres_sample_count,
                "unknown_sample_count": self._memory_unknown_count,
                "sample_interval_seconds": TELEMETRY_INTERVAL_SECONDS,
                "max_telemetry_bytes": MAX_TELEMETRY_BYTES,
                "minimum_global_physical_available_bytes": self._memory_min_physical_available,
                "minimum_global_commit_headroom_bytes": self._memory_min_commit_headroom,
                "controller_peak_working_set_bytes": self._memory_peak_controller_ws,
                "controller_peak_private_bytes": self._memory_peak_controller_private,
                "controller_first_sample": self._memory_first_controller,
                "controller_last_sample": self._memory_last_controller,
                "owned_postmaster_peak_working_set_bytes": self._memory_peak_postmaster_ws,
                "owned_postmaster_peak_private_bytes": self._memory_peak_postmaster_private,
                "postmaster_and_sampled_db_backends_peak_working_set_bytes": self._memory_peak_postgres_ws_total,
                "postmaster_and_sampled_db_backends_peak_private_bytes": self._memory_peak_postgres_private_total,
                "postmaster_and_sampled_db_backends_first_sample": self._memory_first_postgres,
                "postmaster_and_sampled_db_backends_last_sample": self._memory_last_postgres,
                "telemetry_path": self._telemetry_path.relative_to(ROOT).as_posix(),
                "telemetry_bytes": size,
                "telemetry_sha256": digest,
                "telemetry_problem": self._telemetry_problem,
                "attribution_limit": (
                    "Host pressure and owned-process measurements are observed separately; "
                    "correlation does not establish causation. PostgreSQL totals cover only "
                    "the exact postmaster and identity-proven processes active in the isolated "
                    "database snapshot, not every PostgreSQL process or background worker."
                ),
            }

        def build_summary(self, *, until: datetime, smoke: bool, cleanup: dict) -> dict:
            summary = super().build_summary(until=until, smoke=smoke, cleanup=cleanup)
            gaps = validate_ordered_burst_slots(self.recovery_burst_slots)
            max_axis_successes = count_distinct_maximum_axis_successes(
                self.family_results["P5_02_maximum_native_axes"]
            )
            if max_axis_successes < 2:
                gaps.append(f"maximum 12-root 3-by-2 native-axis repeat coverage is {max_axis_successes}; two are required")
            elapsed = summary.get("elapsed_monotonic_seconds")
            if type(elapsed) not in {int, float} or elapsed < PROFILE_SECONDS:
                gaps.append("recovery profile did not reach 16,200 actual monotonic seconds")
            memory = self._memory_diagnostics_summary()
            if memory["status"] != "PASS":
                gaps.append("required bounded physical/commit/controller/owned-PostgreSQL diagnostics are incomplete")
            summary["memory_recovery_profile"] = {
                "name": PROFILE_NAME,
                "duration_seconds_minimum": PROFILE_SECONDS,
                "target_utc": until.isoformat(),
                "burst_slots": list(self.recovery_burst_slots),
                "burst_slot_gaps": gaps[:10],
                "maximum_axis_successes": max_axis_successes,
                "memory_diagnostics": memory,
                "old_full016_gate_reused_as_runtime_authority": False,
                "old_p5_oracles_and_resource_limits_modified": False,
                "provider_source_model_calls": 0,
                "native_case_and_witness_storage": "unchanged frozen P5 supervisor; complete on-disk case/witness ledger",
            }
            if gaps:
                summary["coverage_gaps"] = list(summary.get("coverage_gaps", [])) + gaps
                summary["coverage_complete"] = False
                if not smoke and summary.get("acceptance_status") == "PASS":
                    summary["acceptance_status"] = "FAIL_OR_INCOMPLETE"
            summary["recovery_profile_acceptance_status"] = (
                "PASS" if not gaps and summary.get("acceptance_status") == "PASS" else "FAIL_OR_INCOMPLETE"
            )
            return summary

        def run_loop(self, *, until: datetime, smoke: bool) -> dict:
            try:
                return super().run_loop(until=until, smoke=smoke)
            finally:
                self._close_telemetry_safely()

        def _close_telemetry_safely(self) -> None:
            stream = getattr(self, "_telemetry_stream", None)
            if stream is None or stream.closed:
                return
            first_error = None
            try:
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException as exc:  # noqa: BLE001 - always attempt close and preserve first telemetry error
                first_error = exc
            try:
                stream.close()
            except BaseException as exc:  # noqa: BLE001 - close is independent of flush/fsync
                if first_error is None:
                    first_error = exc
            if first_error is not None and self._telemetry_problem is None:
                self._telemetry_problem = {
                    "error_type": type(first_error).__name__, "error": str(first_error),
                }

    return RecoveryRunSupervisor


def _create_recovery_telemetry_dir(base_runner, run_id: str) -> Path:
    try:
        UUID(run_id)
    except (ValueError, TypeError, AttributeError) as exc:
        raise RecoveryGateError("run identifier is not an exclusive UUID") from exc
    safe_root = base_runner.SAFE_HELPERS._ensure_directory(RECOVERY_ROOT, ROOT)
    target = safe_root / run_id
    checked = base_runner.SAFE_HELPERS._checked_path(target, safe_root, allow_missing_final=True)
    checked.mkdir()
    return base_runner.SAFE_HELPERS._checked_path(checked, safe_root)


def _write_exclusive(path: Path, value) -> None:
    payload = _json_bytes(value)
    with path.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())


def _launch_resource_prerequisite(diagnostics) -> dict:
    system = diagnostics.system_memory_snapshot()
    controller = diagnostics.current_process_memory()
    required = 1536 * 1024 ** 2
    if (system.get("status") != "PASS"
            or type(system.get("physical_available_bytes")) is not int
            or system["physical_available_bytes"] < required
            or controller.get("status") != "PASS"):
        raise RecoveryGateError("fresh launch resource prerequisite does not meet the unchanged 64-client floor")
    return {"captured_at_utc": _utc_now().isoformat(), "status": "PASS",
            "physical_available_bytes": system["physical_available_bytes"],
            "commit_headroom_bytes": system.get("commit_headroom_bytes"),
            "controller_working_set_bytes": controller.get("working_set_bytes"),
            "controller_private_bytes": controller.get("private_bytes"),
            "required_physical_available_bytes": required}


def run_with_scoped_target(base_runner, supervisor, *, target: datetime, smoke: bool) -> dict:
    """Apply the new target only for this run-loop call and always restore it."""
    previous = base_runner.DEFAULT_TARGET_UTC
    try:
        base_runner.DEFAULT_TARGET_UTC = target
        return supervisor.run_loop(until=target, smoke=smoke)
    finally:
        base_runner.DEFAULT_TARGET_UTC = previous


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recovery-approval", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        approval, base = verify_recovery_approval(args.recovery_approval)
        diagnostics_path, diagnostics_raw = _read_bounded_ordinary_file(
            "scripts/r4_memory_diagnostics.py", maximum_bytes=16 * 1024 * 1024,
        )
        expected_diagnostics_hash = approval["source_bindings"]["scripts/r4_memory_diagnostics.py"]
        if hashlib.sha256(diagnostics_raw).hexdigest() != expected_diagnostics_hash:
            raise RecoveryGateError("memory diagnostics bytes changed after recovery approval")
        spec = importlib.util.spec_from_file_location("r4_memory_recovery_diagnostics", diagnostics_path)
        if spec is None or spec.loader is None:
            raise RecoveryGateError("approved memory diagnostic module could not be loaded")
        diagnostics = importlib.util.module_from_spec(spec)
        previous_dont_write_bytecode = sys.dont_write_bytecode
        try:
            sys.dont_write_bytecode = True
            spec.loader.exec_module(diagnostics)
        finally:
            sys.dont_write_bytecode = previous_dont_write_bytecode
        target = datetime.fromisoformat(approval["target_utc"].replace("Z", "+00:00")).astimezone(UTC)
        now = _utc_now()
        validate_profile_window(now, target)
        # Rehash all sources immediately before selecting a port or creating a
        # directory. A gate-only hash check is not sufficient at this boundary.
        if _hash_source_map() != approval["source_bindings"]:
            raise RecoveryGateError("one or more of the exact 16 approved source files changed before launch")
        environment = base._safe_runtime_environment()
        port = base.SAFE_HELPERS._free_loopback_port()
        environment = base._safe_runtime_environment(pg_port=port)
        base._ensure_child_env(environment)
        runs_root = base._contained_run_root()
        if os.path.normcase(os.path.abspath(runs_root)) != os.path.normcase(os.path.abspath(base.P5_RUNS_ROOT)):
            raise RecoveryGateError("contained P5 run root differs from the fresh approved run-root identity")
        final_gate = _final_pre_run_directory_gate(args.recovery_approval, approval, diagnostics)
        approval = final_gate["approval"]
        resource_prerequisite = final_gate["resource_prerequisite"]
        base._install_safe_environment(environment)
        run_id, run_dir = base._create_run_directory(runs_root)
        telemetry_dir = _create_recovery_telemetry_dir(base, run_id)
        telemetry_path = telemetry_dir / "memory_samples.jsonl"
        supervisor_class = make_recovery_supervisor_class(base)
        supervisor = supervisor_class(
            diagnostics=diagnostics, run_id=run_id, run_dir=run_dir,
            port=port, environment=environment, approval={
                "base_p5_provenance": approval["base_review_receipt"],
                "memory_recovery_approval": {
                    "path": approval["approval_path"], "sha256": approval["approval_sha256"],
                    "profile": approval["profile"], "target_utc": approval["target_utc"],
                },
                "checkpoint_bindings": approval["checkpoint_bindings"],
                "current_guard": approval["current_guard"],
                "sol_review_receipts": approval["sol_review_receipts"],
                "root_readiness": approval["root_readiness"],
            },
            target=target, telemetry_path=telemetry_path,
        )
        manifest_arguments = SimpleNamespace(smoke_seconds=None, until=None)
        supervisor.write_manifest(args=manifest_arguments)
        _write_exclusive(telemetry_dir / "recovery_manifest.json", {
            "schema_version": "r4-p5-memory-recovery-manifest/v1",
            "run_id": run_id,
            "profile": approval["profile"],
            "target_utc": target.isoformat(),
            "actual_launch_resource_prerequisite": resource_prerequisite,
            "owned_run_root": approval["owned_run_root"],
            "p5_run_directory": run_dir.relative_to(ROOT).as_posix(),
            "recovery_approval": {
                "path": approval["approval_path"], "sha256": approval["approval_sha256"],
            },
            "base_review_receipt": approval["base_review_receipt"],
            "source_bindings": approval["source_bindings"],
            "checkpoint_bindings": approval["checkpoint_bindings"],
            "current_guard": approval["current_guard"],
            "sol_review_receipts": approval["sol_review_receipts"],
            "root_readiness": approval["root_readiness"],
            "resource_limits_unchanged": True,
            "provider_source_model_calls": 0,
        })
        # The frozen supervisor consults this module-level target when it
        # assesses duration. Scope the override to this invocation only.
        result = run_with_scoped_target(base, supervisor, target=target, smoke=False)
        _write_exclusive(telemetry_dir / "recovery_summary.json", result)
        print(json.dumps({
            "run_directory": run_dir.relative_to(ROOT).as_posix(),
            "recovery_telemetry_directory": telemetry_dir.relative_to(ROOT).as_posix(),
            "acceptance_status": result.get("acceptance_status"),
            "recovery_profile_acceptance_status": result.get("recovery_profile_acceptance_status"),
            "case_totals": result.get("case_totals"),
            "first_failure": result.get("first_failure"),
        }, ensure_ascii=False))
        return 0 if result.get("recovery_profile_acceptance_status") == "PASS" else 1
    except Exception as exc:  # noqa: BLE001 - serialize unexpected startup/runtime errors without catching BaseException
        print(json.dumps({"status": "NOT_STARTED_OR_FAILED",
                          "error_type": type(exc).__name__, "error": str(exc)},
                         ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
