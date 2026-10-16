"""Run the pinned, offline B35 native lookup for one DB-loaded G2 snapshot.

This worker deliberately runs in its own process because B35 installs its
public compatibility modules in ``sys.modules``.  It accepts a snapshot read
from the test database; it never extracts source or writes database state.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import re
import tempfile
from datetime import date, datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_chat.infrastructure.g2_ui_manifest_registry import approved_manifest_rule, approved_chat_unit_rule
from ai_chat.infrastructure.g2_ui_review_config_selector import resolve_review_export_binding
from ai_chat.infrastructure.g2_ui_pt01_pair_adapter import (
    BUSINESS_CODE as _PT01_CODE,
    CANONICAL_DOCUMENT_ID as _PT01_DOCUMENT_ID,
    MANIFEST_SHA256 as _PT01_MANIFEST_SHA256,
    PAIR_IDS as _PT01_PAIR_IDS,
    PAIR_NAMES as _PT01_PAIR_NAMES,
    POINT_DAY as _PT01_POINT_DAY,
    RESULT_ID as _PT01_RESULT_ID,
    RULE_ID as _PT01_RULE_ID,
    RULE_VERSION as _PT01_RULE_VERSION,
    SOURCE_VERSION_ID as _PT01_SOURCE_VERSION_ID,
    TICKER as _PT01_TICKER,
)


_PINNED_RUNTIME_ARCHIVE_RELATIVE = Path(
    "output", "r3_g2_acceptance_20261005", "current_chat_new_units_preparation001",
    "pinned_runtime_artifacts001",
)
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")


def _runtime_artifact_archive_root() -> Path:
    """Find the one workspace archive without trusting a request-provided path."""
    for ancestor in Path(__file__).resolve().parents:
        candidate = ancestor / _PINNED_RUNTIME_ARCHIVE_RELATIVE
        if candidate.is_dir():
            return candidate.resolve()
    raise ValueError("runtime_artifact_archive_unavailable")


def _archive_artifact_path(archive_root: Path, sha256: str, relative_name: str) -> Path:
    digest = str(sha256 or "").lower()
    if not _SHA256_RE.fullmatch(digest):
        raise ValueError("runtime_artifact_digest_invalid")
    raw_name = str(relative_name or "")
    relative = PurePosixPath(raw_name)
    windows_relative = PureWindowsPath(raw_name)
    if (
        not raw_name or "\\" in raw_name or relative.is_absolute() or windows_relative.drive
        or any(part in {"", ".", ".."} for part in relative.parts)
    ):
        raise ValueError("runtime_artifact_relative_path_invalid")
    root = archive_root.resolve()
    candidate = (root / digest / Path(*relative.parts)).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("runtime_artifact_path_outside_archive") from exc
    return candidate


def _ftel20_resolve_artifact_pin(
    declared_path: str | Path,
    sha256: str,
    *,
    data_contract: Any,
    label: str,
) -> Path:
    """Resolve an FTEL pin through its exact reviewed relocation contract."""
    original_text = str(declared_path)
    expected = str(sha256 or "").lower()
    if not _SHA256_RE.fullmatch(expected):
        raise ValueError("trusted_artifact_digest_invalid")
    root, mapping = data_contract._validated_relocation_map()
    if (original_text, expected) in mapping:
        # This verifies a readable original before selecting the exact mirror;
        # an original hash mismatch never falls through to the mirror.
        return data_contract._verify_pin(
            {"path": original_text, "sha256": expected},
            f"worker:{label}",
            prefer_mirror=True,
        )
    original = Path(original_text)
    try:
        resolved_original = original.resolve(strict=True)
        resolved_original.relative_to(root.resolve())
    except (OSError, ValueError):
        raise ValueError("ftel20_artifact_pin_not_allowlisted") from None
    try:
        original_raw = resolved_original.read_bytes()
    except OSError:
        raise ValueError("trusted_artifact_original_unavailable") from None
    if hashlib.sha256(original_raw).hexdigest() != expected:
        raise ValueError("trusted_artifact_original_hash_mismatch")
    return resolved_original


def _read_ftel20_verified_bytes(
    declared_path: str | Path,
    sha256: str,
    *,
    data_contract: Any,
    label: str,
) -> tuple[bytes, Path, bool]:
    original = Path(str(declared_path))
    resolved = _ftel20_resolve_artifact_pin(
        declared_path,
        sha256,
        data_contract=data_contract,
        label=label,
    )
    try:
        raw = resolved.read_bytes()
    except OSError:
        raise ValueError("trusted_artifact_relocation_unavailable") from None
    expected = str(sha256 or "").lower()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("trusted_artifact_relocation_hash_mismatch")
    return raw, resolved, resolved != original


def _read_pinned_artifact(
    declared_path: str | Path,
    sha256: str,
    *,
    archive_root: Path,
    archive_relative_name: str | None = None,
    ftel20_data_contract: Any | None = None,
    ftel20_label: str = "worker_artifact",
) -> tuple[bytes, Path, bool]:
    """Read declared bytes first; only OSError permits exact-hash archive fallback."""
    if ftel20_data_contract is not None:
        return _read_ftel20_verified_bytes(
            declared_path,
            sha256,
            data_contract=ftel20_data_contract,
            label=ftel20_label,
        )
    expected = str(sha256 or "").lower()
    if not _SHA256_RE.fullmatch(expected):
        raise ValueError("trusted_artifact_digest_invalid")
    original = Path(str(declared_path))
    try:
        original_raw = original.read_bytes()
    except OSError:
        original_raw = None
    if original_raw is not None:
        if hashlib.sha256(original_raw).hexdigest() != expected:
            raise ValueError("trusted_artifact_original_hash_mismatch")
        return original_raw, original, False

    relative_name = archive_relative_name or original.name
    cached_path = _archive_artifact_path(archive_root, expected, relative_name)
    try:
        cached_raw = cached_path.read_bytes()
    except OSError:
        raise ValueError("trusted_artifact_archive_unavailable") from None
    if hashlib.sha256(cached_raw).hexdigest() != expected:
        raise ValueError("trusted_artifact_archive_hash_mismatch")
    return cached_raw, cached_path, True


def _read_human_approval(
    approval_pin: dict[str, Any],
    *,
    archive_root: Path,
    ftel20_data_contract: Any | None = None,
) -> tuple[bytes, Path, bool]:
    """Keep legacy approval reads direct; FTEL may use only its reviewed map."""
    approval_path = Path(str(approval_pin.get("path", "")))
    expected = str(approval_pin.get("sha256", "")).lower()
    if ftel20_data_contract is None:
        if not approval_path.is_file() or _sha(approval_path.read_bytes()) != expected:
            raise ValueError("trusted_human_approval_pin_mismatch")
        return approval_path.read_bytes(), approval_path, False
    return _read_pinned_artifact(
        approval_path,
        expected,
        archive_root=archive_root,
        archive_relative_name=approval_path.name,
        ftel20_data_contract=ftel20_data_contract,
        ftel20_label="human_approval",
    )


def _same_absolute_windows_path(left: Any, right: Any) -> bool:
    """Compare one declared absolute Windows path despite separator spelling."""

    left_path = PureWindowsPath(str(left or ""))
    right_path = PureWindowsPath(str(right or ""))
    if not left_path.is_absolute() or not right_path.is_absolute():
        return False
    if ".." in left_path.parts or ".." in right_path.parts:
        return False
    return left_path == right_path


def _same_path_bound_mapping(actual: Any, expected: Any) -> bool:
    """Keep exact mapping fields while normalizing only its absolute path."""

    if not isinstance(actual, dict) or not isinstance(expected, dict) or set(actual) != set(expected):
        return False
    for key, value in expected.items():
        if key == "path":
            if not _same_absolute_windows_path(actual.get(key), value):
                return False
        elif actual.get(key) != value:
            return False
    return True


def _validate_tc03_staging_authorization(
    *, snapshot: dict[str, Any], manifest: dict[str, Any],
    rule: dict[str, Any], profile: dict[str, Any],
) -> None:
    """Bind TC03 to Root's staging authorization and formal Native acceptance.

    TC03 has delegated Source/Native review and a separate Root authorization
    for one pending SQLite envelope. It must not pass through the generic
    human-approval transport used by other manifest families.
    """
    from ai_chat.infrastructure.tc03_sqlite_stage_contract import (
        STAGE_AUTH_RELATIVE_PATH,
        STAGE_AUTH_SHA256,
    )

    stage_path = str(rule.get("staging_authorization_path") or "")
    stage_sha = str(rule.get("staging_authorization_sha256") or "").lower()
    workspace_root = next((
        parent.resolve()
        for parent in Path(__file__).resolve().parents
        if (parent / "backend").is_dir() and (parent / "output").is_dir()
    ), None)
    if workspace_root is None:
        raise ValueError("tc03_stage_authorization_workspace_unavailable")
    expected_path = (workspace_root / STAGE_AUTH_RELATIVE_PATH).resolve()
    try:
        expected_path.relative_to(workspace_root)
    except ValueError as exc:
        raise ValueError("tc03_stage_authorization_path_invalid") from exc
    if (
        not _same_absolute_windows_path(stage_path, expected_path)
        or stage_sha != STAGE_AUTH_SHA256
        or not _SHA256_RE.fullmatch(stage_sha)
    ):
        raise ValueError("tc03_stage_authorization_registry_pin_invalid")
    try:
        authorization_raw = expected_path.read_bytes()
        authorization = json.loads(authorization_raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("tc03_stage_authorization_unreadable") from exc
    if _sha(authorization_raw) != stage_sha or not isinstance(authorization, dict):
        raise ValueError("tc03_stage_authorization_pin_mismatch")

    expected_state = authorization.get("expected_state")
    storage = authorization.get("storage_partition")
    product_storage_keys = set(storage) - {"version_id_max_length"} if isinstance(storage, dict) else set()
    rule_storage = rule.get("storage_partition")
    manifest_storage = manifest.get("storage_partition")
    stage_binding = snapshot.get("staging_authorization")
    if (
        authorization.get("schema") != "g2-root-one-tickerless-sqlite-stage-contract-authorization/v1"
        or authorization.get("status") != "AUTHORIZED_SCOPED_IMPLEMENTATION_AND_ONE_PENDING_SQLITE_ENVELOPE_AFTER_ROOT_CANDIDATE_REVIEW"
        or authorization.get("source_ticker") is not None
        or authorization.get("native_query_ticker") != ""
        or authorization.get("source_reporting_scope") != "unknown"
        or authorization.get("postgresql_write_authorized") is not False
        or authorization.get("general_schema_or_migration_authorized") is not False
        or authorization.get("source_native_artifact_change_authorized") is not False
        or authorization.get("live_importer_and_runtime_apply_require_root_exact_review") is not True
        or authorization.get("actual_stage_requires_root_candidate_gate") is not True
        or not isinstance(expected_state, dict)
        or not isinstance(storage, dict)
        or storage.get("version_id_max_length") != 71
        or snapshot.get("staging_authorization") is None
        or not isinstance(stage_binding, dict)
        or set(stage_binding) != {"path", "sha256", "status", "human_direct_fact_approval"}
        or not _same_absolute_windows_path(stage_binding.get("path"), expected_path)
        or stage_binding.get("sha256") != stage_sha
        or stage_binding.get("status") != authorization.get("status")
        or stage_binding.get("human_direct_fact_approval") is not False
        or snapshot.get("storage_partition") != storage
        or not isinstance(rule_storage, dict)
        or set(rule_storage) != product_storage_keys
        or any(rule_storage.get(key) != storage.get(key) for key in product_storage_keys)
        or not isinstance(manifest_storage, dict)
        or set(manifest_storage) != product_storage_keys
        or any(manifest_storage.get(key) != storage.get(key) for key in product_storage_keys)
        or snapshot.get("lifecycle") != expected_state.get("lifecycle")
        or snapshot.get("is_active") is not expected_state.get("is_active")
        or snapshot.get("source_authority_status") != expected_state.get("source_authority_status")
        or snapshot.get("factual_authority_verified") is not expected_state.get("factual_authority_verified")
        or manifest.get("human_direct_fact_approval") is not expected_state.get("human_direct_fact_approval")
        or snapshot.get("complete_source_coverage") is not expected_state.get("complete_source_coverage")
        or snapshot.get("source_ticker") is not None
        or snapshot.get("native_source_ticker") is not None
        or snapshot.get("source_reporting_scope") != "unknown"
        or snapshot.get("source_known_as_of") is not None
        or snapshot.get("publication_at") is not None
        or snapshot.get("valid_from") is not None
        or snapshot.get("valid_to") is not None
        or snapshot.get("synthetic_only") is not False
    ):
        raise ValueError("tc03_stage_authorization_scope_mismatch")

    artifacts = manifest.get("artifacts")
    profile_manifest = profile.get("manifest")
    profile_pins = profile_manifest.get("artifact_pins") if isinstance(profile_manifest, dict) else None
    formal_pin = artifacts.get("formal_source_native_acceptance") if isinstance(artifacts, dict) else None
    profile_formal_pin = profile_pins.get("formal_native_acceptance") if isinstance(profile_pins, dict) else None
    formal_acceptance = profile.get("artifacts", {}).get("formal_native_acceptance") if isinstance(profile.get("artifacts"), dict) else None
    source_authority = profile_manifest.get("source_authority") if isinstance(profile_manifest, dict) else None
    if (
        not isinstance(artifacts, dict)
        or "human_approval" in artifacts
        or not isinstance(snapshot, dict)
        or "human_approval_sha256" in snapshot
        or "human_approval_id" in snapshot
        or not isinstance(formal_pin, dict)
        or set(formal_pin) != {"path", "sha256"}
        or not isinstance(profile_formal_pin, dict)
        or not _same_absolute_windows_path(formal_pin.get("path"), profile_formal_pin.get("path"))
        or str(formal_pin.get("sha256") or "").lower() != str(profile_formal_pin.get("sha256") or "").lower()
        or not isinstance(formal_acceptance, dict)
        or formal_acceptance.get("human_direct_fact_approval") is not False
        or formal_acceptance.get("factual_authority_verified") is not False
        or formal_acceptance.get("source_authority_status") != "NOT_VERIFIED"
        or formal_acceptance.get("complete_source_coverage") is not False
        or not isinstance(source_authority, dict)
        or source_authority.get("human_direct_fact_approval") is not False
        or source_authority.get("factual_authority_verified") is not False
        or source_authority.get("source_authority_status") != "NOT_VERIFIED"
        or source_authority.get("complete_source_coverage") is not False
    ):
        raise ValueError("tc03_formal_acceptance_binding_invalid")


def _validate_tc08_staging_authorization(
    *, snapshot: dict[str, Any], manifest: dict[str, Any],
    rule: dict[str, Any], profile: dict[str, Any],
) -> None:
    """Bind one nonmonetary TC08 envelope to Root authorization and Native004."""
    from ai_chat.infrastructure.tc08_distribution_agency_chat_adapter import (
        DATA_MANIFEST_SHA256,
        STAGE_AUTHORIZATION_SHA256,
    )

    workspace_root = next((
        parent.resolve()
        for parent in Path(__file__).resolve().parents
        if (parent / "backend").is_dir() and (parent / "output").is_dir()
    ), None)
    if workspace_root is None:
        raise ValueError("tc08_stage_authorization_workspace_unavailable")
    expected_path = (workspace_root / "output" / "r3_g2_ui_20261007" / "full_runtime_enable001" / "root_tc08_one_sqlite_stage_contract_authorization001.json").resolve()
    try:
        expected_path.relative_to(workspace_root)
        raw = expected_path.read_bytes()
        authorization = json.loads(raw.decode("utf-8"))
    except (ValueError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("tc08_stage_authorization_unreadable") from exc
    stage_binding = snapshot.get("staging_authorization")
    storage = authorization.get("storage_partition") if isinstance(authorization, dict) else None
    state = authorization.get("expected_state") if isinstance(authorization, dict) else None
    profile_manifest = profile.get("manifest") if isinstance(profile, dict) else None
    profile_pins = profile_manifest.get("artifact_pins") if isinstance(profile_manifest, dict) else None
    artifacts = manifest.get("artifacts") if isinstance(manifest, dict) else None
    formal_pin = artifacts.get("formal_source_native_acceptance") if isinstance(artifacts, dict) else None
    profile_formal = profile_pins.get("native_formal_acceptance") if isinstance(profile_pins, dict) else None
    formal_acceptance = profile.get("artifacts", {}).get("native_formal_acceptance") if isinstance(profile.get("artifacts"), dict) else None
    if (
        _sha(raw) != STAGE_AUTHORIZATION_SHA256
        or STAGE_AUTHORIZATION_SHA256 != "da74821430122d23f9c65e219be9122b95c5174dc2fd83333876aa55bcb3fac8"
        or rule.get("staging_authorization_sha256") != STAGE_AUTHORIZATION_SHA256
        or not _same_absolute_windows_path(rule.get("staging_authorization_path"), expected_path)
        or authorization.get("schema") != "g2-root-one-nonmonetary-sqlite-stage-contract-authorization/v1"
        or authorization.get("status") != "AUTHORIZED_SCOPED_IMPLEMENTATION_AND_ONE_PENDING_SQLITE_ENVELOPE_AFTER_ROOT_CANDIDATE_REVIEW"
        or authorization.get("source_document_partition_ticker") != "HPG"
        or authorization.get("source_document_partition_is_role_entity_alias") is not False
        or authorization.get("caller_ticker") is not None
        or authorization.get("native_query_ticker") != "HPG"
        or authorization.get("nonmonetary_assertion_no_synthetic_amounts") is not True
        or authorization.get("all_source_clocks_null_unknown") is not True
        or authorization.get("postgresql_write_authorized") is not False
        or authorization.get("general_schema_or_migration_authorized") is not False
        or authorization.get("source_native_artifact_change_authorized") is not False
        or authorization.get("live_importer_and_runtime_apply_require_root_exact_review") is not True
        or authorization.get("actual_stage_requires_root_candidate_gate") is not True
        or authorization.get("existing_76_envelopes_must_remain_unchanged") is not True
        or authorization.get("expected_before_envelopes") != 76
        or authorization.get("expected_after_envelopes") != 77
        or authorization.get("expected_before_physical_document_versions") != 25
        or authorization.get("expected_after_physical_document_versions") != 26
        or not isinstance(storage, dict) or not isinstance(state, dict)
        or set(stage_binding or {}) != {"path", "sha256", "status", "human_direct_fact_approval"}
        or not _same_absolute_windows_path(stage_binding.get("path"), expected_path)
        or stage_binding.get("sha256") != STAGE_AUTHORIZATION_SHA256
        or stage_binding.get("status") != authorization.get("status")
        or stage_binding.get("human_direct_fact_approval") is not False
        or snapshot.get("storage_partition") != storage
        or rule.get("storage_partition") != {key: value for key, value in storage.items() if key != "version_id_max_length"}
        or manifest.get("storage_partition") != storage
        or manifest.get("period_end") is not None
        or manifest.get("observed_as_of") is not None
        or manifest.get("source_known_as_of") is not None
        or manifest.get("publication_at") is not None
        or manifest.get("valid_from") is not None
        or manifest.get("valid_to") is not None
        or snapshot.get("lifecycle") != state.get("lifecycle")
        or snapshot.get("is_active") is not state.get("is_active")
        or snapshot.get("source_authority_status") != "NOT_VERIFIED"
        or snapshot.get("factual_authority_verified") is not False
        or snapshot.get("complete_source_coverage") is not False
        or snapshot.get("source_ticker") is not None
        or snapshot.get("native_source_ticker") is not None
        or snapshot.get("source_document_partition_ticker") != "HPG"
        or snapshot.get("source_document_partition_is_role_entity_alias") is not False
        or snapshot.get("source_reporting_scope") != "unknown"
        or snapshot.get("observed_as_of") is not None
        or snapshot.get("source_known_as_of") is not None
        or snapshot.get("publication_at") is not None
        or snapshot.get("valid_from") is not None
        or snapshot.get("valid_to") is not None
        or snapshot.get("synthetic_only") is not False
        or not isinstance(artifacts, dict)
        or "human_approval" in artifacts
        or "human_approval_sha256" in snapshot
        or "human_approval_id" in snapshot
        or not isinstance(formal_pin, dict) or set(formal_pin) != {"path", "sha256", "format"}
        or formal_pin.get("format") != "json"
        or not isinstance(profile_formal, dict)
        or not _same_absolute_windows_path(formal_pin.get("path"), profile_formal.get("path"))
        or str(formal_pin.get("sha256") or "").lower() != str(profile_formal.get("sha256") or "").lower()
        or str(formal_pin.get("sha256") or "").lower() != "d21653a395b05e554a82ee460de4b9675c428567a972d85d1746cb286db82c5f"
        or not isinstance(formal_acceptance, dict)
        or formal_acceptance.get("human_direct_fact_approval") is not False
        or formal_acceptance.get("factual_authority_verified") is not False
        or formal_acceptance.get("source_authority_status") != "NOT_VERIFIED"
        or formal_acceptance.get("complete_source_coverage") is not False
        or profile.get("manifest_sha256") != DATA_MANIFEST_SHA256
    ):
        raise ValueError("tc08_stage_authorization_scope_mismatch")


def _is_live_project_artifact(path: str | Path) -> bool:
    """Identify paths rejected by the pinned public Source runtime."""

    resolved = PureWindowsPath(str(path))
    return resolved.is_absolute() and str(resolved).casefold().startswith("d:\\vscode\\")


def _is_exact_single_document_source_packet(
    canonical: Any, scoped: Any, document_id: str,
) -> bool:
    """Preserve full Source proof bytes only when every record is one-doc bound."""

    if not isinstance(canonical, dict) or not isinstance(scoped, dict):
        return False
    documents = canonical.get("documents")
    if (
        not isinstance(documents, list) or len(documents) != 1
        or not isinstance(documents[0], dict)
        or str(documents[0].get("id") or "") != document_id
    ):
        return False
    # All scoped record collections must already equal the canonical packet.
    # The Source scoper omits observations, so bind those explicitly below.
    for key in (
        "documents", "evidences", "entities", "assertions", "balances",
        "transactions", "events", "derived_results", "coverage",
    ):
        if (canonical.get(key) or []) != (scoped.get(key) or []):
            return False
    document = documents[0]
    source_aliases = {
        str(value) for value in (
            document_id, document.get("source_version_id"),
            document.get("source_sha256"),
        ) if value
    }
    source_sha256 = str(document.get("source_sha256") or "").lower()
    evidence_rows = canonical.get("evidences") or []
    if not isinstance(evidence_rows, list):
        return False
    evidence_by_id = {
        str(item.get("id") or ""): item for item in evidence_rows
        if isinstance(item, dict) and item.get("id")
    }
    if any(
        not isinstance(item, dict) or str(item.get("source_document_id") or "") != document_id
        for item in evidence_rows
    ):
        return False
    entity_ids = {
        str(item.get("id") or "") for item in canonical.get("entities", []) or ()
        if isinstance(item, dict) and item.get("id")
    }
    observations = canonical.get("observations") or []
    if not isinstance(observations, list):
        return False
    for observation in observations:
        if not isinstance(observation, dict):
            return False
        raw = observation.get("raw_payload")
        if not isinstance(raw, dict):
            return False
        raw_source_id = str(raw.get("source_document_id") or "")
        if raw_source_id not in source_aliases:
            return False
        if source_sha256 and str(raw.get("source_sha256") or "").lower() != source_sha256:
            return False
        for field in ("source_version_id", "source_version_pk", "version_id"):
            value = str(raw.get(field) or "")
            if value and value not in source_aliases:
                return False
        evidence_ids = observation.get("evidence_ids")
        if not isinstance(evidence_ids, list) or not evidence_ids:
            return False
        if any(
            str(evidence_id) not in evidence_by_id
            or str(evidence_by_id[str(evidence_id)].get("source_document_id") or "") != document_id
            for evidence_id in evidence_ids
        ):
            return False
        candidate_entities = observation.get("candidate_entity_ids") or []
        if any(str(entity_id) not in entity_ids for entity_id in candidate_entities):
            return False
    return True


def _review_file_pins(bundle_data: dict[str, Any]) -> list[tuple[str, str]]:
    files = bundle_data.get("files")
    if not isinstance(files, dict):
        raise ValueError("review_bundle_shape_invalid")
    result: list[tuple[str, str]] = []
    for item in files.values():
        if not isinstance(item, dict):
            raise ValueError("review_bundle_file_pin_invalid")
        relative_name = str(item.get("path") or "")
        # Reuse the archive path validator for both traversal and path-shape checks.
        _archive_artifact_path(Path("."), "0" * 64, relative_name)
        digest = str(item.get("sha256") or "").lower()
        if not _SHA256_RE.fullmatch(digest):
            raise ValueError("review_bundle_file_digest_invalid")
        result.append((relative_name, digest))
    if not result:
        raise ValueError("review_bundle_files_empty")
    return result


def _write_workspace_file(workspace: Path, relative_name: str, raw: bytes) -> Path:
    relative = PurePosixPath(relative_name)
    if (
        not relative_name or "\\" in relative_name or relative.is_absolute()
        or PureWindowsPath(relative_name).drive
        or any(part in {"", ".", ".."} for part in relative.parts)
    ):
        raise ValueError("runtime_workspace_relative_path_invalid")
    root = workspace.resolve()
    target = (root / Path(*relative.parts)).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError("runtime_workspace_path_outside_root") from exc
    target.parent.mkdir(parents=True, exist_ok=True)
    # Check again after creating parents so a pre-existing link cannot escape.
    target = target.resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError("runtime_workspace_path_outside_root") from exc
    target.write_bytes(raw)
    return target


def _resolve_review_bundle_root(
    bundle_data: dict[str, Any],
    *,
    original_bundle_path: Path,
    bundle_sha256: str,
    archive_root: Path,
    workspace: Path,
    ftel20_data_contract: Any | None = None,
    force_stage: bool = False,
) -> Path:
    """Use readable original siblings, or materialize verified archive siblings."""
    pins = _review_file_pins(bundle_data)
    original_root = original_bundle_path.parent
    original_bytes: dict[str, bytes] = {}
    inaccessible = False
    relocated_any = False
    for relative_name, expected in pins:
        original_file = original_root / Path(*PurePosixPath(relative_name).parts)
        if ftel20_data_contract is not None:
            resolved_file = _ftel20_resolve_artifact_pin(
                original_file,
                expected,
                data_contract=ftel20_data_contract,
                label=f"review_bundle:{relative_name}",
            )
            try:
                original_raw = resolved_file.read_bytes()
            except OSError:
                raise ValueError("review_bundle_relocation_file_unavailable") from None
            if hashlib.sha256(original_raw).hexdigest() != expected:
                raise ValueError("review_bundle_relocation_file_hash_mismatch")
            original_bytes[relative_name] = original_raw
            relocated_any = relocated_any or resolved_file != original_file
            continue
        try:
            original_raw = original_file.read_bytes()
        except OSError:
            inaccessible = True
            continue
        if hashlib.sha256(original_raw).hexdigest() != expected:
            raise ValueError("review_bundle_original_file_hash_mismatch")
        original_bytes[relative_name] = original_raw
    must_stage = force_stage or relocated_any or _is_live_project_artifact(original_root)
    if not inaccessible and not must_stage:
        return original_root

    bundle_root = workspace / "review_bundle"
    for relative_name, expected in pins:
        raw = original_bytes.get(relative_name)
        if raw is None:
            cached_path = _archive_artifact_path(archive_root, bundle_sha256, relative_name)
            try:
                raw = cached_path.read_bytes()
            except OSError:
                raise ValueError("review_bundle_archive_file_unavailable") from None
            if hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError("review_bundle_archive_file_hash_mismatch")
        _write_workspace_file(bundle_root, relative_name, raw)
    return bundle_root.resolve()


def _resolve_runtime_component_config(
    components: Any,
    *,
    archive_root: Path,
    workspace: Path,
    ftel20_data_contract: Any | None = None,
) -> dict[str, dict[str, str]]:
    """Verify pinned components and stage only OSError-inaccessible bytes."""
    if not isinstance(components, dict) or len(components) != 13:
        raise ValueError("current_component_manifest_invalid")
    resolved: dict[str, dict[str, str]] = {}
    for name, pin in components.items():
        if not isinstance(pin, dict):
            raise ValueError("current_component_manifest_invalid")
        declared_path = str(pin.get("path") or "")
        path = Path(declared_path)
        expected = str(pin.get("sha256") or "").lower()
        try:
            raw, verified_path, relocated = _read_pinned_artifact(
                declared_path,
                expected,
                archive_root=archive_root,
                archive_relative_name=path.name,
                ftel20_data_contract=ftel20_data_contract,
                ftel20_label=f"component:{name}",
            )
        except ValueError as exc:
            if str(exc) == "trusted_artifact_original_hash_mismatch":
                raise ValueError(f"current_component_pin_mismatch:{name}") from None
            raise
        if relocated or _is_live_project_artifact(verified_path):
            verified_path = _write_workspace_file(
                workspace / "runtime_components",
                f"{expected}/{path.name}",
                raw,
            )
        resolved[str(name)] = {
            "path": str(verified_path),
            "expected_sha256": expected,
        }
    return resolved


def _resolve_pinned_entrypoint(
    entry: Any,
    *,
    archive_root: Path,
    workspace: Path,
    ftel20_data_contract: Any | None = None,
) -> tuple[Path, str, bool]:
    """Resolve a trusted entrypoint pin, relocating only on an OSError.

    The manifest declaration remains the authority for the original path and
    digest. A readable original with different bytes is always refused. When
    the declared path is missing or inaccessible, the content-addressed
    archive must contain the exact digest before bytes are materialized under
    this worker's scratch directory for import.
    """
    if not isinstance(entry, dict):
        raise ValueError("current_entrypoint_pin_mismatch")
    declared_path = entry.get("path")
    expected = str(entry.get("sha256") or "").lower()
    if not isinstance(declared_path, str) or not declared_path.strip() or not _SHA256_RE.fullmatch(expected):
        raise ValueError("current_entrypoint_pin_mismatch")
    original_path = Path(declared_path)
    try:
        raw, verified_path, relocated = _read_pinned_artifact(
            declared_path,
            expected,
            archive_root=archive_root,
            archive_relative_name=original_path.name,
            ftel20_data_contract=ftel20_data_contract,
            ftel20_label="entrypoint",
        )
    except ValueError as exc:
        if str(exc) == "trusted_artifact_original_hash_mismatch":
            raise ValueError("current_entrypoint_pin_mismatch") from None
        raise
    if relocated:
        resolved_path = _write_workspace_file(
            workspace / "entrypoint",
            f"{expected}/{original_path.name}",
            raw,
        )
    else:
        resolved_path = verified_path
    return resolved_path, expected, relocated


_PREDICATES_BY_CODE = {
    "QT01": "HAS_BOARD_MEMBER",
    "QT02": "HAS_EXECUTIVE",
    "QT05": "HAS_CHIEF_ACCOUNTANT",
    "TS04": "OPERATES",
    "QT03": "HAS_OVERSIGHT_MEMBER",
    "QT04": "HAS_LEGAL_REPRESENTATIVE",
    "SH01": "HAS_SUBSIDIARY",
    "SH02": "HAS_ASSOCIATE",
    "SH04": "HOLDS_EQUITY_IN",
    "QT06": "HAS_OTHER_ROLE",
    "TS05": "INVESTS_IN_PROJECT",
    "TC07": "UNDERWRITES_ISSUANCE",
}
_BALANCE_TYPES_BY_CODE = {
    "TC01": "loan_receivable",
    "CN01": "trade_receivable",
    "CN03": "advance_paid",
}
_CN04_BALANCE_TYPES = frozenset({"contract_deposit_received", "contract_deposit_paid"})
_CN04_MATURITY_BUCKETS = frozenset({"current", "non_current"})
_TRANSACTION_TYPES_BY_CODE = {
    "TC10": "grant_or_other_funding",
}
_MSN_ANNUAL_TOTAL_CODE_TO_TYPES = {
    "TC01": frozenset({"loan_disbursement", "loan_repayment"}),
    "CN05": frozenset({"interest_or_fee"}),
}
_DERIVED_TYPES_BY_CODE = {
    "SH05": "INDIRECT_CONTROL_PATH",
    "PT01": "COMMON_CONTROL",
}
_WORKER_FAILURE_PHASES = frozenset({
    "request_input", "snapshot_validation", "canonical_decode", "review_artifacts",
    "human_approval", "tc03_stage_authorization", "entrypoint_pin", "runtime_components", "entrypoint_runtime",
    "component_runtime", "review_admission", "native_execution", "answer_binding",
    "tc07_stage_authorization",
})
_WORKER_FAILURE_PHASE = "request_input"
_TS04_NATIVE_QUERY_FIELDS = (
    "name",
    "ticker",
    "text",
    "query_text",
    "predicate",
    "operation",
    "fetch_all",
    "subject_entity_ids",
    "subject_scope",
    "direction",
    "document_id",
)


def _set_worker_failure_phase(phase: str) -> None:
    """Keep PermissionError diagnostics to a fixed, non-path phase label."""
    global _WORKER_FAILURE_PHASE
    _WORKER_FAILURE_PHASE = phase if phase in _WORKER_FAILURE_PHASES else "snapshot_validation"


def _selected_typed_balance_record_ids(manifest: dict[str, Any], code: str) -> tuple[str, ...]:
    """Read the exact selected-row contract used by approved balance manifests.

    Legacy TC01/CN01 packets use one selected_record_id. New balance packets
    use selected_record_ids. This does not infer or union records; if both
    spellings are present, they must identify the same single row.
    """
    if not isinstance(manifest, dict):
        return ()
    if "selected_record_ids" not in manifest:
        selected = manifest.get("selected_record_id")
        if code in {"TC01", "CN01"} and isinstance(selected, str) and selected.strip():
            return (selected,)
        return ()
    raw_ids = manifest.get("selected_record_ids")
    if not isinstance(raw_ids, list):
        return ()
    selected_ids = tuple(dict.fromkeys(str(value) for value in raw_ids if value))
    if code in {"TC01", "CN01"} and "selected_record_id" in manifest:
        singular = manifest.get("selected_record_id")
        if len(selected_ids) != 1 or singular != selected_ids[0]:
            return ()
    return selected_ids


def _validate_cn04_worker_request(
    *,
    request: dict[str, Any],
    snapshot: dict[str, Any],
    manifest: dict[str, Any],
    manifest_rule: dict[str, Any],
    manifest_filename: str,
    manifest_sha256: str,
    query: dict[str, Any],
    canonical: dict[str, Any],
):
    """Validate the one trusted unnamed-group point query before Native runs."""
    from ai_chat.infrastructure.cn04_chat_adapter import (
        load_packaged_trusted_cn04_manifest_set,
        select_cn04_snapshot,
    )

    trusted_rows = load_packaged_trusted_cn04_manifest_set()
    trusted = [
        item for item in trusted_rows or ()
        if isinstance(item, dict)
        and item.get("filename") == manifest_filename
        and item.get("sha256") == manifest_sha256
        and item.get("manifest") == manifest
        and item.get("rule") == manifest_rule
    ]
    query_rows = manifest.get("queries")
    selected_ids = _selected_typed_balance_record_ids(manifest, "CN04")
    if (
        len(trusted) != 1
        or manifest_rule.get("g2_cn04_unnamed_group_balance") is not True
        or manifest_rule.get("new_chat_unit") is not True
        or manifest_rule.get("ticker") != "MSN"
        or manifest_rule.get("native_ticker") != "MSN"
        or manifest_rule.get("business_codes") != ["CN04"]
        or manifest.get("business_codes") != ["CN04"]
        or manifest.get("ticker") != "MSN"
        or manifest.get("native_ticker") != "MSN"
        or manifest.get("report_type") != "g2_test_snapshot_cn04"
        or manifest.get("reporting_scope") != "consolidated"
        or manifest.get("source_time_basis") != "point_observation"
        or manifest.get("source_authority_status") != "NOT_VERIFIED"
        or manifest.get("factual_authority_verified") is not False
        or manifest.get("human_direct_fact_approval") is not False
        or manifest.get("complete_source_coverage") is not False
        or manifest.get("source_known_as_of") is not None
        or manifest.get("official_known_as_of") is not None
        or manifest.get("publication_at") is not None
        or not isinstance(query_rows, list)
        or len(query_rows) != 1
        or query != query_rows[0]
        or len(selected_ids) != 1
        or selected_ids != tuple(str(value) for value in manifest_rule.get("selected_record_ids", ()) if value)
        or manifest_rule.get("canonical_sha256") != ((manifest.get("artifacts") or {}).get("canonical") or {}).get("sha256")
    ):
        raise ValueError("cn04_worker_manifest_scope_invalid")

    requested_text = request.get("query_text")
    if not isinstance(requested_text, str) or not requested_text.strip() or request.get("text") != requested_text:
        raise ValueError("cn04_worker_caller_text_invalid")
    if requested_text != str((query_rows[0] or {}).get("text") or ""):
        raise ValueError("cn04_worker_caller_template_mismatch")
    if request.get("period_from") not in (None, "") or request.get("period_to") not in (None, ""):
        raise ValueError("cn04_worker_period_scope_invalid")
    balance_type = str(query.get("balance_type") or "")
    maturity = str(query.get("maturity_bucket") or "")
    point_day = str(manifest.get("observed_as_of") or "")
    from ai_chat.infrastructure.cn04_chat_adapter import classify_cn04_request

    classified = classify_cn04_request(
        text=requested_text,
        ticker=str(request.get("ticker") or ""),
        requested_tickers=request.get("requested_tickers", ()),
        business_code=str(request.get("business_code") or ""),
        operation=str(request.get("operation") or ""),
        fetch_all=request.get("fetch_all"),
        as_of=request.get("as_of"),
        reporting_scope=request.get("reporting_scope"),
        completeness_required=request.get("completeness_required") is True,
        knowledge_as_of=request.get("knowledge_as_of"),
        requested_balance_type=balance_type,
        requested_maturity_bucket=maturity,
        named_counterparty_selectors=request.get("named_counterparty_selectors", ()),
        query_text=requested_text,
    )
    if (
        classified != (balance_type, maturity)
        or balance_type not in _CN04_BALANCE_TYPES
        or maturity not in _CN04_MATURITY_BUCKETS
        or not point_day
        or request.get("business_code") != "CN04"
        or request.get("observed_as_of") != point_day
        or query.get("as_of") != point_day
        or query.get("document_id") != manifest_rule.get("source_document_id")
        or query.get("ticker") != "MSN"
        or query.get("operation") != "lookup"
        or query.get("fetch_all") is not False
        or query.get("record_type") != "balance"
        or query.get("predicate") != "balance"
        or query.get("direction") != "forward"
        or query.get("source_observation_mode") != "source_disclosed_unnamed_group_point_balance"
        or query.get("counterparty_id") is not None
        or query.get("counterparty_name") not in (None, "")
        or query.get("subject_name") in (None, "")
    ):
        raise ValueError("cn04_worker_query_scope_invalid")

    selected_rows = [
        row for row in canonical.get("balances", ())
        if isinstance(row, dict) and row.get("id") in selected_ids
    ]
    documents = canonical.get("documents")
    if not isinstance(documents, list) or len(documents) != 1 or not isinstance(documents[0], dict):
        raise ValueError("cn04_worker_document_scope_invalid")
    document = documents[0]
    if (
        len(selected_rows) != 1
        or document.get("id") != query.get("document_id")
        or document.get("id") != manifest_rule.get("source_document_id")
        or document.get("source_version_id") != manifest_rule.get("source_version_id")
        or document.get("source_sha256") != manifest_rule.get("source_sha256")
        or document.get("ticker") != "MSN"
        or document.get("reporting_scope") != "consolidated"
        or document.get("publication_status") != "report_only"
        or document.get("is_active") is not False
    ):
        raise ValueError("cn04_worker_document_scope_invalid")
    row = selected_rows[0]
    temporal = row.get("temporal")
    reporter_rows = [
        entity for entity in canonical.get("entities", ())
        if isinstance(entity, dict) and entity.get("id") == row.get("reporting_entity_id")
    ]
    if (
        row.get("record_type") != "balance"
        or row.get("balance_type") != balance_type
        or row.get("maturity_bucket") != maturity
        or row.get("as_of") != point_day
        or row.get("reporting_scope") != "consolidated"
        or row.get("counterparty_id") is not None
        or row.get("counterparty_scope") != "unnamed_group"
        or row.get("query_join_eligibility") != "not_eligible_unnamed_group"
        or row.get("direction_status") != "accounting_role_only"
        or not isinstance(temporal, dict)
        or temporal.get("observed_as_of") != point_day
        or temporal.get("observed_as_of_precision") != "day"
        or temporal.get("known_at") is not None
        or temporal.get("publication_at") is not None
        or temporal.get("valid_from") is not None
        or temporal.get("valid_to") is not None
        or temporal.get("validity_status") != "point_observation"
        or len(reporter_rows) != 1
        or reporter_rows[0].get("entity_kind") != "reporting_group"
        or reporter_rows[0].get("display_name") != query.get("subject_name")
        or document.get("id") not in (reporter_rows[0].get("source_document_ids") or ())
    ):
        raise ValueError("cn04_worker_source_record_scope_invalid")

    selected = select_cn04_snapshot(
        [snapshot], trusted_rows or (),
        text=requested_text,
        ticker=str(request.get("ticker") or ""),
        requested_tickers=request.get("requested_tickers", ()),
        business_code=str(request.get("business_code") or ""),
        operation=str(request.get("operation") or ""),
        fetch_all=request.get("fetch_all"),
        as_of=request.get("as_of"),
        reporting_scope=request.get("reporting_scope"),
        completeness_required=request.get("completeness_required") is True,
        knowledge_as_of=request.get("knowledge_as_of"),
        requested_balance_type=balance_type,
        requested_maturity_bucket=maturity,
        named_counterparty_selectors=request.get("named_counterparty_selectors", ()),
        query_text=requested_text,
    )
    if selected is None or selected[0] is not snapshot or selected[1].canonical != canonical or selected[1].query != query:
        raise ValueError("cn04_worker_snapshot_binding_invalid")
    return selected[1]


def _ts04_native_query_contract(template: Any, *, text: str) -> dict[str, Any]:
    """Project a pinned TS04 manifest template onto B35's runtime query DTO.

    The signed manifest also carries UI and source-row selection metadata.
    Those fields remain available to the adapter, but are not Native query
    fields and would invalidate B35's exact report-context projection.
    """
    required = (
        "ticker", "predicate", "operation", "fetch_all", "subject_entity_ids",
        "subject_scope", "direction", "document_id",
    )
    if not isinstance(template, dict) or any(field not in template for field in required) or not text.strip():
        raise ValueError("ts04_native_query_template_invalid")
    projected = {field: template[field] for field in _TS04_NATIVE_QUERY_FIELDS if field in template}
    projected["name"] = str(template.get("name") or "g2_ts04_report_context")
    projected["text"] = text
    projected["query_text"] = text
    if set(projected) != set(_TS04_NATIVE_QUERY_FIELDS):
        raise ValueError("ts04_native_query_template_invalid")
    return projected


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _ts04_native_assertion_selection_matches(native_entry: Any, target_rows: list[dict[str, Any]]) -> bool:
    """Require the Native answer itself to select the validated source rows."""
    if not isinstance(native_entry, dict) or not target_rows:
        return False
    actual = native_entry.get("canonical_assertion_ids")
    expected = [str(row.get("assertion_id") or "") for row in target_rows]
    if (
        not isinstance(actual, list)
        or not all(expected)
        or len(actual) != len(expected)
        or len({str(value) for value in actual}) != len(actual)
    ):
        return False
    return {str(value) for value in actual} == set(expected)


def _json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _tc03_json_transport_native_result(value: Any) -> Any:
    """Apply the TC03 Native JSON boundary, allowing only ISO date values."""
    def encode_date(item: Any) -> str:
        if isinstance(item, datetime):
            return item.isoformat()
        if isinstance(item, date):
            return item.isoformat()
        raise TypeError(f"Object of type {type(item).__name__} is not JSON serializable")

    return json.loads(json.dumps(
        value, ensure_ascii=False, allow_nan=False, default=encode_date,
    ))


def _tc03_native_canonical_scope_sha256(module: Any, canonical: dict[str, Any], profile: dict[str, Any]) -> str:
    """Hash the accepted one-document Native scope while retaining full Source input."""
    try:
        manifest = profile.get("manifest")
        query = manifest.get("approved_native_query") if isinstance(manifest, dict) else None
        projection = manifest.get("source_projection") if isinstance(manifest, dict) else None
        document_id = str(query.get("document_id") or "") if isinstance(query, dict) else ""
        locked_document_id = str(projection.get("source_document_id") or "") if isinstance(projection, dict) else ""
        if not document_id or document_id != locked_document_id:
            raise ValueError("tc03_document_scope_lock_mismatch")
        scoped = module._scope_canonical(canonical, locked_document_id)
        return str(module._record_json_hash(scoped))
    except Exception as exc:
        raise ValueError("tc03_native_document_scope_invalid") from exc


def _tc08_native_canonical_scope_sha256(
    module: Any, canonical: dict[str, Any], profile: dict[str, Any],
) -> str:
    """Hash the accepted TC08 one-document Native projection from full Source input."""
    try:
        manifest = profile.get("manifest")
        query = manifest.get("approved_native_query") if isinstance(manifest, dict) else None
        projection = manifest.get("source_projection") if isinstance(manifest, dict) else None
        document_id = str(query.get("document_id") or "") if isinstance(query, dict) else ""
        locked_document_id = str(projection.get("source_document_id") or "") if isinstance(projection, dict) else ""
        if not document_id or document_id != locked_document_id:
            raise ValueError("tc08_document_scope_lock_mismatch")
        scoped = module._scope_canonical(canonical, locked_document_id)
        if not _is_exact_single_document_source_packet(canonical, scoped, locked_document_id):
            raise ValueError("tc08_single_document_scope_mismatch")
        return str(module._record_json_hash(scoped))
    except Exception as exc:
        raise ValueError("tc08_native_document_scope_invalid") from exc


def _decode_pinned(payload: dict[str, Any], *, label: str) -> bytes:
    try:
        raw = base64.b64decode(str(payload["base64"]), validate=True)
    except Exception as exc:
        raise ValueError(f"{label}_payload_invalid") from exc
    if _sha(raw) != str(payload.get("sha256", "")).lower():
        raise ValueError(f"{label}_hash_mismatch")
    return raw


def _load_entrypoint(path: Path):
    spec = importlib.util.spec_from_file_location("g2_pinned_b35_entrypoint", path)
    if spec is None or spec.loader is None:
        raise ValueError("b35_entrypoint_load_failed")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _bind_qt01_native_claims(
    answer_data: dict[str, Any],
    canonical: dict[str, Any],
    query: dict[str, Any],
    ticker: str,
) -> list[dict[str, Any]]:
    """Bind native board rows to one exact canonical assertion and its receipts."""
    document_id = str(query.get("document_id") or "")
    documents = [
        item for item in canonical.get("documents", [])
        if isinstance(item, dict) and str(item.get("id") or "") == document_id
    ]
    subject_ids = tuple(dict.fromkeys(
        str(value) for value in query.get("subject_entity_ids", []) if value
    ))
    if len(documents) != 1 or len(subject_ids) != 1:
        raise ValueError("qt01_native_membership_scope_mismatch")
    document = documents[0]
    source_version_id = str(document.get("source_version_id") or "")
    subject_id = subject_ids[0]
    if not source_version_id:
        raise ValueError("qt01_native_membership_scope_mismatch")

    entities_by_id: dict[str, list[dict[str, Any]]] = {}
    for entity in canonical.get("entities", []):
        if isinstance(entity, dict) and entity.get("id"):
            entities_by_id.setdefault(str(entity["id"]), []).append(entity)
    evidence_by_id: dict[str, list[dict[str, Any]]] = {}
    for evidence in canonical.get("evidences", []):
        if isinstance(evidence, dict) and evidence.get("id"):
            evidence_by_id.setdefault(str(evidence["id"]), []).append(evidence)

    expected_assertions = [
        item for item in canonical.get("assertions", [])
        if isinstance(item, dict)
        and item.get("record_type") == "assertion"
        and str(item.get("predicate") or "").upper() == "HAS_BOARD_MEMBER"
        and str(item.get("subject_id") or "") == subject_id
    ]
    if not expected_assertions:
        raise ValueError("qt01_native_membership_scope_mismatch")

    expected_by_id: dict[str, dict[str, Any]] = {}
    expected_pairs: set[tuple[str, str]] = set()
    for assertion in expected_assertions:
        assertion_id = str(assertion.get("id") or "")
        object_id = str(assertion.get("object_id") or "")
        role_raw = str((assertion.get("qualifiers") or {}).get("role_raw") or "")
        source_record_ids = {str(value) for value in assertion.get("source_record_ids", []) if value}
        evidence_ids = tuple(dict.fromkeys(
            str(value) for value in assertion.get("evidence_ids", []) if value
        ))
        entities = entities_by_id.get(object_id, [])
        if (
            not assertion_id or assertion_id in expected_by_id
            or not object_id or not role_raw or not evidence_ids
            or source_version_id not in source_record_ids
            or len(entities) != 1
            or str(entities[0].get("display_name") or entities[0].get("name_raw") or "") == ""
        ):
            raise ValueError("qt01_native_membership_scope_mismatch")
        role_evidence = set(
            str(value)
            for value in ((assertion.get("field_evidence") or {}).get("qualifiers") or [])
            if value
        )
        if not role_evidence or not role_evidence.issubset(set(evidence_ids)):
            raise ValueError("qt01_native_membership_scope_mismatch")
        for evidence_id in evidence_ids:
            canonical_evidence = evidence_by_id.get(evidence_id, [])
            if len(canonical_evidence) != 1:
                raise ValueError("qt01_native_membership_scope_mismatch")
            source_evidence = canonical_evidence[0]
            if (
                str(source_evidence.get("source_document_id") or "") != document_id
                or str(source_evidence.get("normalized_fields", {}).get("ticker") or "").upper() != ticker.upper()
                or source_version_id not in {str(value) for value in source_evidence.get("source_record_ids", []) if value}
            ):
                raise ValueError("qt01_native_membership_scope_mismatch")
            expected_pairs.add((assertion_id, evidence_id))
        expected_by_id[assertion_id] = assertion

    native_evidence_by_pair: dict[tuple[str, str], dict[str, Any]] = {}
    for receipt in answer_data.get("evidence", []) or []:
        if not isinstance(receipt, dict):
            raise ValueError("qt01_native_evidence_scope_mismatch")
        metadata = receipt.get("metadata") if isinstance(receipt.get("metadata"), dict) else {}
        evidence_id = str(receipt.get("evidence_id") or "")
        claim_scope = str(receipt.get("claim_scope") or "")
        relation_id = str(metadata.get("relation_id") or "")
        pair = (claim_scope, evidence_id)
        assertion = expected_by_id.get(claim_scope)
        canonical_items = evidence_by_id.get(evidence_id, [])
        if (
            not evidence_id or not claim_scope or claim_scope != relation_id
            or assertion is None or evidence_id not in set(assertion.get("evidence_ids") or [])
            or pair in native_evidence_by_pair or len(canonical_items) != 1
        ):
            raise ValueError("qt01_native_evidence_scope_mismatch")
        canonical_evidence = canonical_items[0]
        if (
            str(metadata.get("evidence_id") or "") != evidence_id
            or str(metadata.get("predicate") or "").upper() != "HAS_BOARD_MEMBER"
            or str(metadata.get("ticker") or "").upper() != ticker.upper()
            or str(metadata.get("source_document_id") or "") != document_id
            or str(metadata.get("document_version_id") or "") != source_version_id
            or str(receipt.get("source_ref") or "") != source_version_id
            or str(metadata.get("source_chunk_id") or "") != str(canonical_evidence.get("source_chunk_id") or "")
            or metadata.get("line_start") != canonical_evidence.get("line_start")
            or metadata.get("line_end") != canonical_evidence.get("line_end")
            or metadata.get("page_start") != canonical_evidence.get("page_start")
            or metadata.get("page_end") != canonical_evidence.get("page_end")
            or str(metadata.get("excerpt_raw") or "") != str(canonical_evidence.get("excerpt_raw") or "")
        ):
            raise ValueError("qt01_native_evidence_scope_mismatch")
        native_evidence_by_pair[pair] = receipt
    if set(native_evidence_by_pair) != expected_pairs:
        raise ValueError("qt01_native_evidence_scope_mismatch")

    bound_claims: list[dict[str, Any]] = []
    bound_assertion_ids: set[str] = set()
    raw_claims = answer_data.get("claims") or []
    if not isinstance(raw_claims, (list, tuple)) or len(raw_claims) != len(expected_assertions):
        raise ValueError("qt01_native_membership_scope_mismatch")
    for raw_claim in raw_claims:
        if not isinstance(raw_claim, dict):
            raise ValueError("qt01_native_membership_scope_mismatch")
        raw_claim_evidence_ids = raw_claim.get("evidence_ids") or []
        if not isinstance(raw_claim_evidence_ids, (list, tuple)):
            raise ValueError("qt01_native_membership_scope_mismatch")
        claim_evidence_ids = tuple(str(value) for value in raw_claim_evidence_ids if value)
        if len(claim_evidence_ids) != len(set(claim_evidence_ids)):
            raise ValueError("qt01_native_membership_scope_mismatch")
        candidates = []
        for assertion_id, assertion in expected_by_id.items():
            entity = entities_by_id[str(assertion.get("object_id"))][0]
            display_name = str(entity.get("display_name") or entity.get("name_raw") or "")
            role_raw = str((assertion.get("qualifiers") or {}).get("role_raw") or "")
            if (
                str(raw_claim.get("predicate") or "").upper() == "HAS_BOARD_MEMBER"
                and str(raw_claim.get("object_id") or "") == str(assertion.get("object_id") or "")
                and str(raw_claim.get("object_name") or "") == display_name
                and str(raw_claim.get("role") or "") == role_raw
                and set(claim_evidence_ids) == set(str(value) for value in assertion.get("evidence_ids", []))
            ):
                candidates.append((assertion_id, assertion))
        if len(candidates) != 1:
            raise ValueError("qt01_native_membership_scope_mismatch")
        assertion_id, assertion = candidates[0]
        if assertion_id in bound_assertion_ids:
            raise ValueError("qt01_native_membership_scope_mismatch")
        bound_assertion_ids.add(assertion_id)
        bound_claim = dict(raw_claim)
        bound_claim["source_observation_assertion_id"] = assertion_id
        bound_claim["claim_scope"] = assertion_id
        bound_claims.append(bound_claim)
    if bound_assertion_ids != set(expected_by_id):
        raise ValueError("qt01_native_membership_scope_mismatch")
    return bound_claims


def _bind_typed_balance_native_claims(
    answer_data: dict[str, Any],
    canonical: dict[str, Any],
    query: dict[str, Any],
    manifest: dict[str, Any],
) -> list[dict[str, Any]]:
    """Bind one typed native balance and its receipts to one reviewed source row."""

    selected_record_ids = _selected_typed_balance_record_ids(
        manifest, str(query.get("business_code") or ""),
    )
    record_id = selected_record_ids[0] if len(selected_record_ids) == 1 else ""
    code = str(query.get("business_code") or "")
    ticker = str(query.get("ticker") or "").upper()
    document_id = str(query.get("document_id") or "")
    expected_type = _BALANCE_TYPES_BY_CODE.get(code)
    if not record_id or not expected_type or not ticker or not document_id:
        raise ValueError("typed_balance_scope_invalid")

    documents = [
        item for item in canonical.get("documents", [])
        if isinstance(item, dict) and str(item.get("id") or "") == document_id
    ]
    rows = [
        item for item in canonical.get("balances", [])
        if isinstance(item, dict) and str(item.get("id") or "") == record_id
    ]
    if len(documents) != 1 or len(rows) != 1:
        raise ValueError("typed_balance_scope_invalid")
    document, row = documents[0], rows[0]
    counterparties = [
        item for item in canonical.get("entities", [])
        if isinstance(item, dict) and str(item.get("id") or "") == str(row.get("counterparty_id") or "")
    ]
    expected_day = str(query.get("as_of") or "")
    expected_party = str(query.get("counterparty_name") or "")
    expected_maturity = str(query.get("maturity_bucket") or "")
    canonical_party = (
        str(counterparties[0].get("display_name") or counterparties[0].get("name_raw") or "")
        if len(counterparties) == 1 else ""
    )
    if (
        str(document.get("ticker") or ticker).upper() != ticker
        or str(row.get("reporting_scope") or "") != str(manifest.get("reporting_scope") or "")
        or row.get("record_type") != "balance"
        or row.get("balance_type") != expected_type
        or len(counterparties) != 1
        or canonical_party != expected_party
        or str(row.get("as_of") or (row.get("temporal") or {}).get("observed_as_of") or "") != expected_day
        or (code == "TC01" and str(row.get("maturity_bucket") or "") != expected_maturity)
        or str(row.get("reporting_entity_id") or "") == ""
        or str(row.get("counterparty_id") or "") == ""
        or row.get("counterparty_scope") != "named_entity"
        or (code == "CN01" and row.get("direction_status") != "accounting_role_only")
        or (row.get("temporal") or {}).get("known_at") is not None
        or (row.get("temporal") or {}).get("publication_at") is not None
        or (row.get("temporal") or {}).get("observed_as_of") != expected_day
    ):
        raise ValueError("typed_balance_source_record_mismatch")

    source_version_id = str(document.get("source_version_id") or "")
    if not source_version_id:
        raise ValueError("typed_balance_source_version_missing")
    amount_rows = row.get("amounts")
    if not isinstance(amount_rows, list) or len(amount_rows) != 1 or not isinstance(amount_rows[0], dict):
        raise ValueError("typed_balance_amount_scope_invalid")
    source_amount = amount_rows[0]
    record_evidence_ids = tuple(dict.fromkeys(
        str(value) for value in row.get("evidence_ids", []) if value
    ))
    amount_evidence_ids = {
        str(value) for value in source_amount.get("evidence_ids", []) if value
    }
    if (
        not record_evidence_ids
        or not amount_evidence_ids.issubset(set(record_evidence_ids))
        or not amount_evidence_ids
    ):
        raise ValueError("typed_balance_evidence_scope_invalid")
    evidence_by_id: dict[str, list[dict[str, Any]]] = {}
    for evidence in canonical.get("evidences", []):
        if isinstance(evidence, dict) and evidence.get("id"):
            evidence_by_id.setdefault(str(evidence["id"]), []).append(evidence)

    raw_claims = answer_data.get("claims")
    if not isinstance(raw_claims, (list, tuple)) or len(raw_claims) != 1 or not isinstance(raw_claims[0], dict):
        raise ValueError("typed_balance_native_claim_count_invalid")
    claim = dict(raw_claims[0])
    claim_amounts = claim.get("amounts")
    if (
        str(claim.get("canonical_record_id") or "") != record_id
        or str(claim.get("record_type") or "") != "balance"
        or str(claim.get("balance_type") or "") != expected_type
        or str(claim.get("counterparty_id") or "") != str(row.get("counterparty_id") or "")
        or str(claim.get("counterparty_name") or "") != expected_party
        or str(claim.get("as_of") or "") != expected_day
        or (code == "TC01" and str((claim.get("qualifiers") or {}).get("maturity_bucket") or "") != expected_maturity)
        or not isinstance(claim_amounts, list)
        or len(claim_amounts) != 1
        or not isinstance(claim_amounts[0], dict)
    ):
        raise ValueError("typed_balance_native_claim_mismatch")
    expected_scope = str(manifest.get("reporting_scope") or "")
    claim_scope = str(claim.get("reporting_scope") or "")
    if not expected_scope or (claim_scope and claim_scope != expected_scope):
        raise ValueError("typed_balance_native_scope_mismatch")
    claim["reporting_scope"] = expected_scope
    native_amount = claim_amounts[0]
    for key in (
        "raw_value", "value", "unit", "unit_multiplier", "currency", "period",
        "measurement_basis", "column_label_raw", "source_line",
    ):
        if native_amount.get(key) != source_amount.get(key):
            raise ValueError("typed_balance_native_amount_mismatch")

    claim_ids = claim.get("evidence_ids") or []
    if not isinstance(claim_ids, (list, tuple)):
        raise ValueError("typed_balance_native_claim_evidence_mismatch")
    claim_evidence_ids = tuple(str(value) for value in claim_ids if value)
    if (
        not claim_evidence_ids
        or len(claim_evidence_ids) != len(set(claim_evidence_ids))
        or not set(claim_evidence_ids).issubset(set(record_evidence_ids))
    ):
        raise ValueError("typed_balance_native_claim_evidence_mismatch")
    native_amount_ids = claim_amounts[0].get("evidence_ids") or []
    if not isinstance(native_amount_ids, (list, tuple)):
        raise ValueError("typed_balance_native_amount_evidence_mismatch")
    native_amount_evidence_ids = tuple(str(value) for value in native_amount_ids if value)
    if (
        not native_amount_evidence_ids
        or len(native_amount_evidence_ids) != len(set(native_amount_evidence_ids))
        or set(native_amount_evidence_ids) != set(claim_evidence_ids)
    ):
        raise ValueError("typed_balance_native_amount_evidence_mismatch")
    native_evidence: dict[str, dict[str, Any]] = {}
    primary_evidence_ids: set[str] = set()
    for receipt in answer_data.get("evidence", []) or []:
        if not isinstance(receipt, dict):
            raise ValueError("typed_balance_native_evidence_invalid")
        evidence_id = str(receipt.get("evidence_id") or "")
        metadata = receipt.get("metadata") if isinstance(receipt.get("metadata"), dict) else {}
        canonical_matches = evidence_by_id.get(evidence_id, [])
        if (
            evidence_id not in set(claim_evidence_ids)
            or evidence_id in native_evidence
            or str(receipt.get("claim_scope") or "") != record_id
            or len(canonical_matches) != 1
        ):
            raise ValueError("typed_balance_native_evidence_scope_invalid")
        evidence = canonical_matches[0]
        metadata_version = str(
            metadata.get("source_version_id") or metadata.get("document_version_id") or ""
        )
        expected_source_ref = (
            f"{document_id}:{evidence.get('source_chunk_id')}:"
            f"{evidence.get('line_start')}"
        )
        if (
            str(evidence.get("source_document_id") or "") != document_id
            or source_version_id not in {str(value) for value in evidence.get("source_record_ids", []) if value}
            or str(metadata.get("source_document_id") or "") != document_id
            or metadata_version != source_version_id
            or str(metadata.get("source_chunk_id") or "") != str(evidence.get("source_chunk_id") or "")
            or metadata.get("line_start") != evidence.get("line_start")
            or metadata.get("line_end") != evidence.get("line_end")
            or ("page_start" in metadata and metadata.get("page_start") != evidence.get("page_start"))
            or ("page_end" in metadata and metadata.get("page_end") != evidence.get("page_end"))
            or str(metadata.get("excerpt_raw") or "") != str(evidence.get("excerpt_raw") or "")
            or str(receipt.get("source_ref") or "") != expected_source_ref
            or metadata.get("source_known_as_of") is not None
            or str(metadata.get("source_observed_as_of") or "") != expected_day
            or str(metadata.get("source_time_basis") or "") != "point_observation"
        ):
            raise ValueError("typed_balance_native_evidence_mismatch")
        if metadata.get("citation_role") == "primary_source_row":
            if (
                evidence.get("line_start") != source_amount.get("source_line")
                or evidence.get("line_end") != source_amount.get("source_line")
                or str(evidence.get("excerpt_raw") or "") != str(metadata.get("excerpt_raw") or "")
            ):
                raise ValueError("typed_balance_primary_row_mismatch")
            primary_evidence_ids.add(evidence_id)
        native_evidence[evidence_id] = receipt
    if (
        set(native_evidence) != set(claim_evidence_ids)
        or primary_evidence_ids != {
            evidence_id for evidence_id, receipt in native_evidence.items()
            if (receipt.get("metadata") or {}).get("citation_role") == "primary_source_row"
        }
        or len(primary_evidence_ids) != 1
    ):
        raise ValueError("typed_balance_primary_row_citation_missing")

    claim["source_known_as_of"] = None
    claim["source_authority_status"] = "NOT_VERIFIED"
    claim["factual_authority_verified"] = False
    claim["complete_source_coverage"] = False
    claim["coverage_status"] = "partial"
    return [claim]


def _bind_msn_annual_total_native_claims(
    answer_data: dict[str, Any], canonical: dict[str, Any],
    query: dict[str, Any], manifest: dict[str, Any], *, code: str,
    manifest_rule: dict[str, Any],
) -> list[dict[str, Any]]:
    """Bind one MSN annual total claim and its citations to one canonical row."""
    selected_ids = tuple(str(value) for value in manifest.get("selected_record_ids", ()) if value)
    if (
        manifest_rule.get("g2_annual_total") is not True
        or manifest_rule.get("ticker") != "MSN"
        or code not in _MSN_ANNUAL_TOTAL_CODE_TO_TYPES
        or len(selected_ids) != 1 or query.get("business_code") != code
        or query.get("ticker") != "MSN" or query.get("record_type") != "transaction"
        or query.get("transaction_type") not in _MSN_ANNUAL_TOTAL_CODE_TO_TYPES[code]
        or query.get("period") != "2025" or query.get("period_start") != "2025-01-01"
        or query.get("period_end") != "2025-12-31" or query.get("aggregation_level") != "period_total"
        or query.get("fetch_all") is not False or query.get("as_of") not in (None, "")
        or query.get("observed_as_of") not in (None, "")
    ):
        raise ValueError("msn_annual_total_query_scope_invalid")
    rows = canonical.get("transactions")
    documents = canonical.get("documents")
    evidence_rows = canonical.get("evidences")
    if not isinstance(rows, list) or not isinstance(documents, list) or len(documents) != 1 or not isinstance(documents[0], dict) or not isinstance(evidence_rows, list):
        raise ValueError("msn_annual_total_canonical_scope_invalid")
    matching = [row for row in rows if isinstance(row, dict) and row.get("id") == selected_ids[0]]
    document = documents[0]
    if (
        len(matching) != 1 or document.get("id") != query.get("document_id")
        or document.get("ticker") != "MSN" or document.get("reporting_scope") != "consolidated"
        or document.get("source_sha256") != (manifest.get("source_binding") or {}).get("source_sha256")
        or document.get("source_version_id") != query.get("source_version_id")
    ):
        raise ValueError("msn_annual_total_source_document_mismatch")
    source_record = matching[0]
    amounts = source_record.get("amounts")
    temporal = source_record.get("temporal")
    if (
        source_record.get("record_type") != "transaction"
        or source_record.get("publication_status") != "report_only"
        or source_record.get("transaction_type") != query.get("transaction_type")
        or source_record.get("aggregation_level") != "period_total"
        or source_record.get("direction_status") != query.get("direction_status")
        or source_record.get("transaction_status") != query.get("transaction_status")
        or source_record.get("reporting_scope") != "consolidated"
        or not isinstance(amounts, list) or len(amounts) != 1 or not isinstance(amounts[0], dict)
        or not isinstance(temporal, dict)
        or temporal.get("reporting_period_start") != "2025-01-01"
        or temporal.get("reporting_period_end") != "2025-12-31"
        or any(temporal.get(key) is not None for key in ("observed_as_of", "known_at", "publication_at", "valid_from", "valid_to"))
    ):
        raise ValueError("msn_annual_total_source_record_mismatch")
    amount = amounts[0]
    if (
        str(amount.get("value")) != str(query.get("amount_value"))
        or amount.get("raw_value") != query.get("raw_amount_value")
        or amount.get("currency") != query.get("currency")
        or amount.get("unit") != query.get("unit")
        or str(amount.get("unit_multiplier")) != str(query.get("unit_multiplier"))
        or amount.get("period") != "2025"
        or amount.get("period_source") != "source_reported_annual_column"
    ):
        raise ValueError("msn_annual_total_source_amount_mismatch")
    expected_participants = [
        {key: item.get(key) for key in ("entity_id", "role", "role_evidence_ids")}
        for item in (source_record.get("participants") or ()) if isinstance(item, dict)
    ]
    claims = answer_data.get("claims")
    if not isinstance(claims, (list, tuple)) or len(claims) != 1 or not isinstance(claims[0], dict):
        raise ValueError("msn_annual_total_native_claim_count_invalid")
    claim = claims[0]
    actual_participants = [
        {key: item.get(key) for key in ("entity_id", "role", "role_evidence_ids")}
        for item in (claim.get("participants") or ()) if isinstance(item, dict)
    ]
    claim_mismatches = [
        field for field, actual, expected in (
            ("canonical_record_id", claim.get("canonical_record_id"), source_record.get("id")),
            ("record_type", claim.get("record_type"), "transaction"),
            ("transaction_type", claim.get("transaction_type"), source_record.get("transaction_type")),
            ("aggregation_level", claim.get("aggregation_level"), source_record.get("aggregation_level")),
            ("direction_status", claim.get("direction_status"), source_record.get("direction_status")),
            ("transaction_status", claim.get("transaction_status"), source_record.get("transaction_status")),
            ("description_raw", claim.get("description_raw"), source_record.get("description_raw")),
            ("reporting_entity_id", claim.get("reporting_entity_id") or claim.get("subject_id"), source_record.get("reporting_entity_id")),
            ("reporting_scope", claim.get("reporting_scope"), source_record.get("reporting_scope")),
            ("reporting_period_start", claim.get("reporting_period_start"), temporal.get("reporting_period_start")),
            ("reporting_period_end", claim.get("reporting_period_end"), temporal.get("reporting_period_end")),
            ("amounts", claim.get("amounts"), amounts),
            ("temporal", claim.get("temporal"), temporal),
            ("participants", actual_participants, expected_participants),
            ("evidence_ids", set(str(value) for value in (claim.get("evidence_ids") or ())),
             set(str(value) for value in (source_record.get("evidence_ids") or ()))),
        ) if actual != expected
    ]
    if claim_mismatches:
        raise ValueError("msn_annual_total_native_claim_mismatch:" + ",".join(claim_mismatches))
    # The pinned Native transaction DTO calls the reporting entity `subject_id`.
    # Normalize that exact, already-verified ID for the Chat financial contract.
    claim["reporting_entity_id"] = str(source_record.get("reporting_entity_id") or "")
    # Keep the Chat participant projection at the canonical field contract.
    # Native's display-name/kind additions were not part of the canonical
    # participant record and are unnecessary beside the separately bound
    # reporter/counterparty projections.
    claim["participants"] = expected_participants
    expected_time_basis = "source_reported_annual_total" if code == "TC01" else "accounting_recognition_period_total"
    if (
        claim.get("source_authority_status") != "NOT_VERIFIED"
        or claim.get("factual_authority_verified") is not False
        or claim.get("complete_source_coverage") is not False
        or claim.get("coverage_status") != "partial"
        or claim.get("source_observed_as_of") is not None
        or claim.get("source_known_as_of") is not None
        or claim.get("source_publication_at") is not None
        or claim.get("valid_from") is not None or claim.get("valid_to") is not None
        or claim.get("source_time_basis") != expected_time_basis
    ):
        raise ValueError("msn_annual_total_native_time_authority_mismatch")
    evidence_by_id = {
        str(item.get("id")): item for item in evidence_rows if isinstance(item, dict) and item.get("id")
    }
    expected_evidence_ids = {str(value) for value in source_record.get("evidence_ids", ()) if value}
    native_receipts = answer_data.get("evidence")
    if not isinstance(native_receipts, (list, tuple)):
        raise ValueError("msn_annual_total_native_evidence_invalid")
    receipt_by_id = {
        str(item.get("evidence_id")): item for item in native_receipts
        if isinstance(item, dict) and item.get("evidence_id")
    }
    if set(receipt_by_id) != expected_evidence_ids or not expected_evidence_ids.issubset(evidence_by_id):
        raise ValueError("msn_annual_total_native_evidence_scope_mismatch")
    for evidence_id in expected_evidence_ids:
        evidence = evidence_by_id[evidence_id]
        receipt = receipt_by_id[evidence_id]
        metadata = receipt.get("metadata") if isinstance(receipt.get("metadata"), dict) else {}
        if (
            evidence.get("source_document_id") != document.get("id")
            or evidence.get("source_version_id") not in (None, document.get("source_version_id"))
            or metadata.get("source_document_id") != document.get("id")
            or metadata.get("source_version_id") != document.get("source_version_id")
            or metadata.get("source_chunk_id") != evidence.get("source_chunk_id")
            or metadata.get("line_start") != evidence.get("line_start")
            or metadata.get("line_end") != evidence.get("line_end")
            or metadata.get("excerpt_raw") != evidence.get("excerpt_raw")
        ):
            raise ValueError("msn_annual_total_native_evidence_binding_invalid")
    return claims


def _bind_typed_transaction_native_claims(
    answer_data: dict[str, Any],
    canonical: dict[str, Any],
    query: dict[str, Any],
    manifest: dict[str, Any],
) -> list[dict[str, Any]]:
    """Bind one public TC10 transaction claim to its reviewed native row."""

    selected_ids = tuple(dict.fromkeys(
        str(value) for value in manifest.get("selected_record_ids", []) if value
    ))
    code = str(query.get("business_code") or "")
    if code != "TC10" or len(selected_ids) != 1:
        raise ValueError("typed_transaction_scope_invalid")
    record_id = selected_ids[0]
    day = str(query.get("as_of") or "")
    document_id = str(query.get("document_id") or "")
    transaction_type = str(query.get("transaction_type") or "")
    rows = [item for item in canonical.get("transactions", [])
            if isinstance(item, dict) and str(item.get("id") or "") == record_id]
    documents = [item for item in canonical.get("documents", [])
                 if isinstance(item, dict) and str(item.get("id") or "") == document_id]
    if len(rows) != 1 or len(documents) != 1 or not day:
        raise ValueError("typed_transaction_source_scope_invalid")
    row, document = rows[0], documents[0]
    temporal = row.get("temporal") if isinstance(row.get("temporal"), dict) else {}
    evidence_by_id: dict[str, list[dict[str, Any]]] = {}
    for item in canonical.get("evidences", []):
        if isinstance(item, dict) and item.get("id"):
            evidence_by_id.setdefault(str(item["id"]), []).append(item)
    row_evidence_ids = tuple(dict.fromkeys(
        str(value) for value in row.get("evidence_ids", []) if value
    ))
    row_evidence = [evidence_by_id.get(evidence_id, []) for evidence_id in row_evidence_ids]
    row_is_bound_to_document = bool(row_evidence_ids) and all(
        len(items) == 1
        and str(items[0].get("source_document_id") or "") == document_id
        for items in row_evidence
    )
    row_document_id = str(row.get("source_document_id") or "")
    if (
        row.get("record_type") != "transaction"
        or row.get("transaction_type") != transaction_type
        or row.get("publication_status") != "report_only"
        or (row_document_id and row_document_id != document_id)
        or not row_is_bound_to_document
        or str(document.get("ticker") or "")
        or str((row.get("temporal") or {}).get("observed_as_of") or "") != day
        or temporal.get("known_at") is not None
        or temporal.get("publication_at") is not None
        or row.get("direction_status") != "explicit"
        or row.get("content_status") != "source_observed"
    ):
        raise ValueError("typed_transaction_source_record_mismatch")
    providers = [p for p in row.get("participants", []) if isinstance(p, dict) and p.get("role") == "funding_provider"]
    recipients = [p for p in row.get("participants", []) if isinstance(p, dict) and p.get("role") == "recipient"]
    if len(providers) != 1 or len(recipients) != 1:
        raise ValueError("typed_transaction_participant_scope_invalid")
    selected_evidence = tuple(dict.fromkeys(str(value) for value in row.get("evidence_ids", []) if value))
    amount_rows = row.get("amounts")
    if not selected_evidence or not isinstance(amount_rows, list) or len(amount_rows) != 1 or not isinstance(amount_rows[0], dict):
        raise ValueError("typed_transaction_evidence_scope_invalid")
    source_amount = amount_rows[0]
    claims = answer_data.get("claims")
    if not isinstance(claims, (list, tuple)) or len(claims) != 1 or not isinstance(claims[0], dict):
        raise ValueError("typed_transaction_native_claim_count_invalid")
    claim = dict(claims[0])
    amounts = claim.get("amounts")
    if (
        str(claim.get("canonical_record_id") or "") != record_id
        or claim.get("record_type") != "transaction"
        or claim.get("transaction_type") != transaction_type
        or str(claim.get("observed_as_of") or "") != day
        or str(claim.get("counterparty_id") or "") != str(recipients[0].get("entity_id") or "")
        or not isinstance(amounts, list) or len(amounts) != 1 or not isinstance(amounts[0], dict)
    ):
        raise ValueError("typed_transaction_native_claim_mismatch")
    for key in ("raw_value", "value", "unit", "unit_multiplier", "currency", "period", "measurement_basis", "source_line"):
        if amounts[0].get(key) != source_amount.get(key):
            raise ValueError("typed_transaction_native_amount_mismatch")
    claim_ids = tuple(str(value) for value in (claim.get("evidence_ids") or []) if value)
    if not claim_ids or len(claim_ids) != len(set(claim_ids)) or not set(claim_ids).issubset(set(selected_evidence)):
        raise ValueError("typed_transaction_claim_evidence_invalid")
    # dataclasses.asdict preserves tuples, so an in-process Native Answer may
    # carry a tuple of serialized receipt dictionaries even though the worker's
    # final JSON output will encode it as an array. Accept that exact sequence
    # shape while keeping the per-receipt dictionary and binding checks below.
    receipts = answer_data.get("evidence")
    if not isinstance(receipts, (list, tuple)):
        raise ValueError("typed_transaction_native_evidence_invalid")
    receipt_ids = []
    for receipt in receipts:
        if not isinstance(receipt, dict):
            raise ValueError("typed_transaction_native_evidence_invalid")
        evidence_id = str(receipt.get("evidence_id") or "")
        metadata = receipt.get("metadata") if isinstance(receipt.get("metadata"), dict) else {}
        native_refs = evidence_by_id.get(evidence_id, [])
        if (
            evidence_id not in claim_ids or len(native_refs) != 1
            or str(receipt.get("claim_scope") or "") != record_id
        ):
            raise ValueError("typed_transaction_evidence_binding_invalid")
        source_evidence = native_refs[0]
        if (
            str(source_evidence.get("source_document_id") or "") != document_id
            or str(metadata.get("source_document_id") or "") != document_id
            or str(metadata.get("source_version_id") or "") != str(document.get("source_version_id") or "")
            or str(metadata.get("source_chunk_id") or "") != str(source_evidence.get("source_chunk_id") or "")
            or metadata.get("line_start") != source_evidence.get("line_start")
            or metadata.get("line_end") != source_evidence.get("line_end")
            or str(metadata.get("excerpt_raw") or "") != str(source_evidence.get("excerpt_raw") or "")
        ):
            raise ValueError("typed_transaction_evidence_mismatch")
        receipt_ids.append(evidence_id)
    if set(receipt_ids) != set(claim_ids) or len(receipt_ids) != len(set(receipt_ids)):
        raise ValueError("typed_transaction_receipt_set_mismatch")
    claim["source_authority_status"] = "NOT_VERIFIED"
    claim["factual_authority_verified"] = False
    claim["source_known_as_of"] = None
    claim["publication_at"] = None
    claim["complete_source_coverage"] = False
    claim["coverage_status"] = "partial"
    claim["g2_test_snapshot"] = True
    return [claim]


def _valid_derived_query_template(query: Any, *, observed_day: str, rule_id: str) -> bool:
    return bool(
        isinstance(query, dict)
        and query.get("observed_as_of") in (None, "")
        and query.get("as_of") == observed_day
        and query.get("record_type") == "derived_result"
        and query.get("rule_id") == rule_id
    )


def _valid_pt01_common_control_template(
    manifest: Any, query: Any, *, manifest_raw: bytes,
) -> bool:
    if not isinstance(manifest, dict) or not isinstance(query, dict):
        return False
    source_binding = manifest.get("source_binding")
    return bool(
        _sha(manifest_raw) == _PT01_MANIFEST_SHA256
        and manifest.get("selected_record_ids") == [_PT01_RESULT_ID]
        and manifest.get("selected_query_result_ids") == []
        and manifest.get("ticker") == _PT01_TICKER
        and manifest.get("native_ticker") == _PT01_TICKER
        and manifest.get("business_codes") == [_PT01_CODE]
        and manifest.get("period_end") == _PT01_POINT_DAY
        and manifest.get("source_time_basis") == "source_point_observation_without_continuous_role_interval"
        and manifest.get("source_known_as_of") is None
        and manifest.get("official_known_as_of") is None
        and manifest.get("publication_at") is None
        and manifest.get("source_authority_status") == "NOT_VERIFIED"
        and manifest.get("factual_authority_verified") is False
        and manifest.get("human_direct_fact_approval") is False
        and isinstance(source_binding, dict)
        and source_binding.get("source_document_id") == _PT01_DOCUMENT_ID
        and source_binding.get("source_version_id") == _PT01_SOURCE_VERSION_ID
        and query.get("business_code") == _PT01_CODE
        and query.get("ticker") == _PT01_TICKER
        and query.get("as_of") == _PT01_POINT_DAY
        and query.get("operation") == "lookup"
        and query.get("fetch_all") is False
        and query.get("record_type") == "derived_result"
        and query.get("rule_id") == _PT01_RULE_ID
        and query.get("rule_version") == _PT01_RULE_VERSION
        and query.get("document_id") == _PT01_DOCUMENT_ID
        and query.get("pair_entity_ids") == list(_PT01_PAIR_IDS)
        and query.get("pair_entity_names") == list(_PT01_PAIR_NAMES)
    )


def _validate_ts05_assertion_query(
    query: dict[str, Any], *, manifest: dict[str, Any], canonical: dict[str, Any],
    manifest_rule: dict[str, Any], request_text: str, observed_day: str,
) -> None:
    """Validate the accepted policy assertion without promoting its dates."""
    from ai_chat.infrastructure.ts05_policy_chat_contract import (
        canonical_packet_supports_ts05,
        is_policy_assertion_question,
        is_ts05_assertion_query,
        ts05_runtime_policy_rule_details,
    )

    details = ts05_runtime_policy_rule_details(manifest_rule)
    document_ids = {
        str(item.get("id") or "")
        for item in canonical.get("documents", ())
        if isinstance(item, dict) and item.get("id")
    }
    selected = tuple(str(value) for value in manifest.get("selected_record_ids", ()) if value)
    if (
        details is None
        or observed_day
        or not is_policy_assertion_question(
            request_text, manifest_rule, tickers=(details["ticker"],),
        )
        or not is_ts05_assertion_query(
            query, policy_rule=manifest_rule, document_ids=document_ids,
        )
        or not canonical_packet_supports_ts05(
            canonical, query, policy_rule=manifest_rule, selected_record_ids=selected,
        )
    ):
        raise ValueError("ts05_policy_assertion_source_query_invalid")


def _validate_qt06_source_role_request(
    query: dict[str, Any], *, manifest_rule: dict[str, Any], request_text: str,
    observed_day: str,
) -> None:
    """Keep QT06 execution on the caller's in-scope question and unknown clock."""
    from ai_chat.infrastructure.qt06_source_role_chat_contract import (
        is_source_role_question,
        query_matches_source_role,
        rule_details,
    )

    if (
        rule_details(manifest_rule) is None
        or observed_day
        or not query_matches_source_role(query, manifest_rule)
        or not is_source_role_question(request_text, manifest_rule)
    ):
        raise ValueError("qt06_source_role_request_scope_invalid")


def _validate_cn06_asset_chat_request(
    request: dict[str, Any],
    *,
    manifest: dict[str, Any],
    manifest_rule: dict[str, Any],
    canonical: dict[str, Any],
):
    """Check the unmodified user question before selecting the Native template."""
    from ai_chat.infrastructure.cn06_asset_allowance_chat_contract import (
        load_packet_for_rule,
        validate_caller_query,
        validate_exact_caller_question,
    )

    if manifest_rule.get("new_chat_unit") is not True or manifest_rule.get("g2_cn06_asset_allowance_chat") is not True:
        raise ValueError("cn06_chat_rule_not_approved")
    packet = load_packet_for_rule(manifest_rule)
    request_text = request.get("query_text")
    requested_tickers = tuple(str(value).upper() for value in request.get("requested_tickers", ()) if value)
    query_template = (manifest.get("queries") or [{}])[0]
    if (
        manifest != packet.manifest
        or canonical != packet.source_canonical
        or query_template != packet.manifest.get("queries", [{}])[0]
        or request.get("observed_as_of") != query_template.get("as_of")
    ):
        raise ValueError("cn06_chat_snapshot_query_binding_invalid")
    validate_exact_caller_question(
        packet,
        text=str(request_text or ""),
        entities=requested_tickers,
        operation=str(query_template.get("operation") or ""),
        fetch_all=bool(query_template.get("fetch_all")),
        knowledge_as_of=request.get("knowledge_as_of"),
        period_from=request.get("period_from"),
        period_to=request.get("period_to"),
        requested_scope="consolidated",
        qualitative_concept="g2_cn06_asset_allowance",
    )
    validate_caller_query(manifest, query_template, canonical)
    return packet


def _run(request: dict[str, Any], *, scratch_root: Path) -> dict[str, Any]:
    _set_worker_failure_phase("snapshot_validation")
    snapshot = request.get("snapshot")
    if not isinstance(snapshot, dict) or snapshot.get("schema") != "g2-ui-chat-snapshot/v1":
        raise ValueError("snapshot_schema_invalid")
    manifest_source = snapshot.get("manifest_source")
    if not isinstance(manifest_source, dict):
        raise ValueError("trusted_manifest_pin_missing")
    manifest_raw = _decode_pinned(manifest_source, label="manifest")
    manifest_sha = _sha(manifest_raw)
    manifest_filename = str(manifest_source.get("filename") or "")
    manifest_rule = approved_manifest_rule(filename=manifest_filename, sha256=manifest_sha)
    if manifest_rule is None:
        manifest_rule = approved_chat_unit_rule(filename=manifest_filename, sha256=manifest_sha)
    if manifest_rule is None:
        raise ValueError("trusted_manifest_pin_refused")
    try:
        trusted_manifest = json.loads(manifest_raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("trusted_manifest_json_invalid") from exc
    manifest = snapshot.get("manifest")
    if manifest != trusted_manifest:
        raise ValueError("embedded_manifest_mismatch")
    tc05_chat_rule = manifest_rule.get("g2_tc05_msn_arrangers_chat") is True
    hpa_tc06_chat_rule = manifest_rule.get("g2_hpa_tc06_ipo_adviser_chat") is True
    if not isinstance(manifest, dict) or not (
        manifest.get("schema") == "g2-temporary-chat-source-manifest/v1"
        or ((tc05_chat_rule or hpa_tc06_chat_rule) and manifest.get("schema") == "g2-current-chat-source-product-manifest/v1")
    ):
        raise ValueError("manifest_schema_invalid")
    ftel20_rule = manifest_rule.get("g2_ftel20_conditional_related_party_balance") is True
    tc03_chat_rule = manifest_rule.get("g2_tc03_debt_holding_chat") is True
    tc08_chat_rule = manifest_rule.get("g2_tc08_distribution_agency_chat") is True
    medco_tc04_chat_rule = manifest_rule.get("g2_medco_tc04_guarantee_chat") is True
    sh09_chat_rule = manifest_rule.get("g2_sh09_hcs_acquisition_chat") is True
    vsh8_chat_rule = manifest_rule.get("g2_vsh8_selected8_balance_chat") is True
    tc07_chat_rule = manifest_rule.get("g2_tc07_mml_underwriter_chat") is True
    expected_corpus_id = (
        str(manifest_rule.get("test_corpus_id") or "")
        if ftel20_rule or tc03_chat_rule or tc08_chat_rule or medco_tc04_chat_rule or sh09_chat_rule or vsh8_chat_rule or tc07_chat_rule or tc05_chat_rule or hpa_tc06_chat_rule
        else "g2-bounded-chat-test-20261005"
    )
    if ftel20_rule and expected_corpus_id != "g2-bounded-chat-test-20261007":
        raise ValueError("ftel20_registry_corpus_scope_invalid")
    if tc03_chat_rule and expected_corpus_id != "g2-bounded-chat-test-20261007":
        raise ValueError("tc03_registry_corpus_scope_invalid")
    if tc08_chat_rule and expected_corpus_id != "g2-bounded-chat-test-20261007":
        raise ValueError("tc08_registry_corpus_scope_invalid")
    if medco_tc04_chat_rule and expected_corpus_id != "g2-bounded-chat-test-20261007":
        raise ValueError("medco_tc04_registry_corpus_scope_invalid")
    if sh09_chat_rule and expected_corpus_id != "g2-bounded-chat-test-20261007":
        raise ValueError("sh09_registry_corpus_scope_invalid")
    if vsh8_chat_rule and expected_corpus_id != "g2-bounded-chat-test-20261007":
        raise ValueError("vsh8_registry_corpus_scope_invalid")
    if tc05_chat_rule and expected_corpus_id != "g2-bounded-chat-test-20261007":
        raise ValueError("tc05_registry_corpus_scope_invalid")
    if tc07_chat_rule and expected_corpus_id != "g2-bounded-chat-test-20261007":
        raise ValueError("tc07_registry_corpus_scope_invalid")
    if hpa_tc06_chat_rule and expected_corpus_id != "g2-bounded-chat-test-20261007":
        raise ValueError("hpa_tc06_registry_corpus_scope_invalid")
    if (
        manifest.get("test_corpus_id") != expected_corpus_id
        or manifest.get("ticker") != manifest_rule["ticker"]
        or tuple(manifest.get("business_codes") or ()) != tuple(manifest_rule["business_codes"])
        or snapshot.get("unit_key") != manifest_rule["unit_key"]
        or snapshot.get("lifecycle") != "staged"
        or snapshot.get("is_active") is not False
        or snapshot.get("synthetic_only") is not False
        or snapshot.get("factual_authority_verified") is not False
        or snapshot.get("source_authority_status") != "NOT_VERIFIED"
    ):
        raise ValueError("snapshot_scope_invalid")

    ftel20_data_contract = None
    sh09_adapter = None
    sh09_data_helper = None
    sh09_profile = None
    sh09_stage_payload = None
    typed_sh09_event = False
    vsh8_profile = None
    vsh8_contract = None
    vsh8_stage_payload = None
    tc05_chat_profile = None
    hpa_tc06_profile = None
    if ftel20_rule:
        # Load the frozen FTEL packet before any C:\Temp artifacts are read.
        # Its contract verifies the complete original-path+SHA relocation map
        # and exposes only exact pins from that reviewed inventory.
        _set_worker_failure_phase("review_artifacts")
        from ai_chat.infrastructure.ftel20_chat_contract import runtime_packet

        _ftel20_runtime_helper, _ftel20_runtime_packet = runtime_packet()
        ftel20_data_contract = _ftel20_runtime_packet.data_contract

    _set_worker_failure_phase("canonical_decode")
    canonical_raw = _decode_pinned(snapshot["canonical"], label="canonical")
    expected_artifacts = manifest.get("artifacts") or {}
    if hpa_tc06_chat_rule:
        artifact_pins = manifest.get("artifact_pins")
        component_pins = manifest.get("component_pins")
        if not isinstance(artifact_pins, dict) or not isinstance(component_pins, dict):
            raise ValueError("hpa_tc06_artifact_pin_map_invalid")
        expected_artifacts = {
            "canonical": artifact_pins.get("source_canonical"),
            "review_bundle": artifact_pins.get("ordinary_review_bundle"),
            "producer_config": artifact_pins.get("native_config"),
            "review_evidence_snapshot": artifact_pins.get("review_evidence_snapshot"),
        }
        if any(not isinstance(value, dict) for value in expected_artifacts.values()):
            raise ValueError("hpa_tc06_artifact_pin_map_invalid")
        native_entrypoint_pin = artifact_pins.get("native_entrypoint")
        native_components = {
            name: component_pins.get(name)
            for name in (
                "adapter", "b33_runtime", "business_contract", "canonical_schema", "catalog",
                "contracts", "extractor", "graph_gate_review", "graph_staging", "native_graph",
                "native_repository", "public_helper", "relationship_roles",
            )
        }
        if not isinstance(native_entrypoint_pin, dict) or any(not isinstance(value, dict) for value in native_components.values()):
            raise ValueError("hpa_tc06_runtime_pin_map_invalid")
        expected_artifacts["entrypoint"] = native_entrypoint_pin
        expected_artifacts["components"] = native_components
    canonical_pin = (
        expected_artifacts.get("source_canonical")
        if tc07_chat_rule else expected_artifacts.get("canonical")
    ) or {}
    expected_canonical_sha = str(canonical_pin.get("sha256", "")).lower()
    if (
        _sha(canonical_raw) != expected_canonical_sha
        or (tc07_chat_rule and str((manifest.get("source_projection") or {}).get("canonical_raw_sha256") or "").lower()
            != expected_canonical_sha)
    ):
        raise ValueError("trusted_canonical_pin_mismatch")
    canonical = json.loads(canonical_raw.decode("utf-8"))
    _set_worker_failure_phase("review_artifacts")
    archive_root = _runtime_artifact_archive_root()
    bundle_pin = (
        expected_artifacts.get("ordinary_review_bundle")
        if tc07_chat_rule else expected_artifacts.get("review_bundle")
    ) or {}
    declared_bundle_path = str(bundle_pin.get("path") or "")
    bundle_raw = _decode_pinned(snapshot["review_bundle"], label="review_bundle")
    bundle_sha = str(bundle_pin.get("sha256", "")).lower()
    if _sha(bundle_raw) != bundle_sha:
        raise ValueError("trusted_review_bundle_pin_mismatch")
    bundle_data = json.loads(bundle_raw.decode("utf-8"))
    if not isinstance(bundle_data, dict) or not isinstance(bundle_data.get("files"), dict):
        raise ValueError("review_bundle_shape_invalid")
    bundle_path = Path(declared_bundle_path)
    if not _same_absolute_windows_path(
        snapshot.get("review_bundle_path"), declared_bundle_path,
    ):
        raise ValueError("trusted_review_bundle_path_mismatch")
    bundle_file_raw, _bundle_resolved_path, _bundle_relocated = _read_pinned_artifact(
        declared_bundle_path,
        bundle_sha,
        archive_root=archive_root,
        archive_relative_name=bundle_path.name,
        ftel20_data_contract=ftel20_data_contract,
        ftel20_label="review_bundle",
    )
    if bundle_file_raw != bundle_raw:
        raise ValueError("review_bundle_snapshot_bytes_mismatch")
    bundle_root = _resolve_review_bundle_root(
        bundle_data,
        original_bundle_path=bundle_path,
        bundle_sha256=bundle_sha,
        archive_root=archive_root,
        workspace=scratch_root,
        ftel20_data_contract=ftel20_data_contract,
        force_stage=_bundle_relocated,
    )
    if tc07_chat_rule:
        # TC07 pins the approved review export in its own Native config.
        producer_pin = expected_artifacts.get("native_config") or {}
        producer_path_text = str(producer_pin.get("path") or "")
        producer_path = Path(producer_path_text)
        producer_raw, _producer_resolved_path, _producer_relocated = _read_pinned_artifact(
            producer_path_text,
            str(producer_pin.get("sha256") or ""),
            archive_root=archive_root,
            archive_relative_name=producer_path.name,
            ftel20_data_contract=ftel20_data_contract,
            ftel20_label="native_config",
        )
        try:
            producer_config = json.loads(producer_raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("trusted_native_config_invalid") from exc
    else:
        producer_pin = expected_artifacts.get("producer_config") or {}
        producer_path_text = str(producer_pin.get("path") or "")
        producer_path = Path(producer_path_text)
        producer_raw, _producer_resolved_path, _producer_relocated = _read_pinned_artifact(
            producer_path_text,
            str(producer_pin.get("sha256") or ""),
            archive_root=archive_root,
            archive_relative_name=producer_path.name,
            ftel20_data_contract=ftel20_data_contract,
            ftel20_label="producer_config",
        )
        try:
            producer_config = json.loads(producer_raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("trusted_producer_config_invalid") from exc
    review_binding = resolve_review_export_binding(
        producer_config,
        producer_config_path=producer_path,
        manifest=manifest,
        canonical=canonical,
    )
    producer_bundle_path = Path(review_binding["review_bundle_path"])
    if (
        not _same_absolute_windows_path(
            str(producer_bundle_path), declared_bundle_path,
        )
        or review_binding["review_export_sha256"]
        != str(snapshot.get("review_export_sha256", "")).lower()
    ):
        raise ValueError("trusted_review_export_digest_mismatch")
    external = (
        snapshot.get("review_evidence_snapshot")
        if tc07_chat_rule else snapshot.get("external_evidence")
    )
    if not isinstance(external, dict):
        raise ValueError("external_evidence_pin_invalid")
    external_pin = expected_artifacts.get("review_evidence_snapshot") or {}
    external_declared_path = str(external_pin.get("path") or "")
    external_sha = str(external_pin.get("sha256") or "").lower()
    if str(external.get("sha256", "")).lower() != external_sha:
        raise ValueError("trusted_external_evidence_pin_mismatch")
    if not _same_absolute_windows_path(
        external.get("path"), external_declared_path,
    ):
        raise ValueError("trusted_external_evidence_path_mismatch")
    external_raw, external_resolved_path, external_relocated = _read_pinned_artifact(
        external_declared_path,
        external_sha,
        archive_root=archive_root,
        archive_relative_name=Path(external_declared_path).name,
        ftel20_data_contract=ftel20_data_contract,
        ftel20_label="review_evidence_snapshot",
    )
    if external_relocated or _is_live_project_artifact(external_resolved_path):
        external_path = _write_workspace_file(
            scratch_root / "external_evidence",
            Path(external_declared_path).name,
            external_raw,
        )
    else:
        external_path = external_resolved_path
    if tc03_chat_rule:
        _set_worker_failure_phase("tc03_stage_authorization")
        from ai_chat.infrastructure.tc03_debt_holding_chat_adapter import (
            _load_registered_profile as _load_tc03_authorized_profile,
            _same_rule as _same_tc03_authorized_rule,
        )

        _registered_tc03_rule, _registered_tc03_profile = _load_tc03_authorized_profile()
        if not _same_tc03_authorized_rule(manifest_rule, _registered_tc03_rule):
            raise ValueError("tc03_registry_rule_binding_invalid")
        _validate_tc03_staging_authorization(
            snapshot=snapshot,
            manifest=manifest,
            rule=manifest_rule,
            profile=_registered_tc03_profile,
        )
    elif tc05_chat_rule:
        _set_worker_failure_phase("tc05_stage_authorization")
        from ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract import (
            _data_adapter as _load_tc05_data_adapter,
            _product_manifest as _load_tc05_product,
            validate_http_payload as _validate_tc05_original_caller,
        )
        from ai_chat.infrastructure.tc05_sqlite_stage_contract import build_tc05_import_payload

        try:
            _tc05_product_manifest, _tc05_registered_rule = _load_tc05_product()
            _tc05_data_profile = _load_tc05_data_adapter().load_verified_profile()
            _tc05_manifest_path = Path(str(manifest_rule.get("manifest_path") or ""))
            _tc05_manifest_raw = _tc05_manifest_path.read_bytes()
            if (
                _sha(_tc05_manifest_raw) != str(manifest_rule.get("sha256") or "").lower()
                or manifest != _tc05_product_manifest
                or manifest_rule != _tc05_registered_rule
                or _tc05_data_profile.get("manifest_sha256") != manifest_rule.get("chat_data_manifest_sha256")
            ):
                raise ValueError("tc05_profile_pin_mismatch")
            _tc05_query_text = str(request.get("query_text") or "")
            _tc05_caller = {"text": _tc05_query_text}
            if "ticker" in request:
                _tc05_caller["ticker"] = request.get("ticker")
            if not _validate_tc05_original_caller(_tc05_caller):
                raise ValueError("tc05_original_caller_refused")
            _tc05_query = _tc05_product_manifest.get("queries", [None])[0]
            _tc05_data_query = _tc05_data_profile.get("artifacts", {}).get("native_config", {}).get("queries", [None])[0]
            if (
                request.get("business_code") != "TC05"
                or request.get("operation") != "lookup"
                or request.get("fetch_all") is not False
                or request.get("requested_tickers", ()) not in ((), [])
                or request.get("tickers", ()) not in ((), [])
                or request.get("observed_as_of") not in (None, "")
                or request.get("knowledge_as_of") not in (None, "")
                or request.get("period_from") not in (None, "")
                or request.get("period_to") not in (None, "")
                or request.get("requested_date") not in (None, "")
                or request.get("requested_scope") not in (None, "")
                or request.get("ticker") not in (None, "", "MSN")
                or not isinstance(_tc05_query, dict)
                or _tc05_query != manifest.get("queries", [None])[0]
                or _tc05_query != _tc05_data_query
                or not isinstance(canonical.get("documents"), list)
                or len(canonical["documents"]) != 1
                or canonical["documents"][0].get("id") != _tc05_query.get("document_id")
                or canonical["documents"][0].get("source_version_id") != _tc05_product_manifest.get("source_projection", {}).get("source_version_id")
                or canonical["documents"][0].get("ticker") != "MSN"
                or _sha(canonical_raw) != str(manifest_rule.get("canonical_sha256") or "").lower()
                or manifest.get("selected_record_ids") != list(manifest_rule.get("selected_record_ids") or ())
                or manifest.get("native_ticker") != "MSN"
            ):
                raise ValueError("tc05_worker_request_scope_invalid")
            _tc05_payload = build_tc05_import_payload(
                _tc05_manifest_path, manifest_raw=_tc05_manifest_raw,
                manifest=_tc05_product_manifest, rule=manifest_rule,
            )
            if snapshot != _tc05_payload.get("snapshot"):
                raise ValueError("tc05_staging_snapshot_binding_invalid")
            tc05_chat_profile = (_tc05_product_manifest, _tc05_registered_rule, _tc05_data_profile)
        except Exception as exc:
            raise ValueError("tc05_stage_or_caller_scope_invalid") from exc
    elif tc08_chat_rule:
        _set_worker_failure_phase("tc08_stage_authorization")
        from ai_chat.infrastructure.tc08_distribution_agency_chat_adapter import (
            _load_registered_profile as _load_tc08_authorized_profile,
            _same_rule as _same_tc08_authorized_rule,
        )

        _registered_tc08_rule, _registered_tc08_profile = _load_tc08_authorized_profile()
        if not _same_tc08_authorized_rule(manifest_rule, _registered_tc08_rule):
            raise ValueError("tc08_registry_rule_binding_invalid")
        _validate_tc08_staging_authorization(
            snapshot=snapshot,
            manifest=manifest,
            rule=manifest_rule,
            profile=_registered_tc08_profile,
        )
    elif medco_tc04_chat_rule:
        _set_worker_failure_phase("medco_tc04_stage_authorization")
        from ai_chat.infrastructure.medco_tc04_guarantee_chat_adapter import (
            _load_registered_profile as _load_medco_tc04_authorized_profile,
            _same_rule as _same_medco_tc04_authorized_rule,
        )
        from ai_chat.infrastructure.medco_tc04_sqlite_stage_contract import build_medco_tc04_import_payload

        _registered_medco_tc04_rule, _registered_medco_tc04_profile = _load_medco_tc04_authorized_profile()
        if not _same_medco_tc04_authorized_rule(manifest_rule, _registered_medco_tc04_rule):
            raise ValueError("medco_tc04_registry_rule_binding_invalid")
        _medco_tc04_manifest_path = Path(str(manifest_rule.get("manifest_path") or ""))
        _medco_tc04_manifest_raw = _medco_tc04_manifest_path.read_bytes()
        if _sha(_medco_tc04_manifest_raw) != str(manifest_rule.get("sha256") or "").lower():
            raise ValueError("medco_tc04_manifest_pin_invalid")
        _medco_tc04_manifest = json.loads(_medco_tc04_manifest_raw.decode("utf-8"))
        _medco_tc04_payload = build_medco_tc04_import_payload(
            _medco_tc04_manifest_path, manifest_raw=_medco_tc04_manifest_raw,
            manifest=_medco_tc04_manifest, rule=manifest_rule,
        )
        if (
            _registered_medco_tc04_profile.get("manifest_sha256")
            != _medco_tc04_payload.get("profile_sha256")
            or snapshot != _medco_tc04_payload.get("snapshot")
        ):
            raise ValueError("medco_tc04_staging_snapshot_binding_invalid")
    elif sh09_chat_rule:
        _set_worker_failure_phase("sh09_stage_authorization")
        from ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter import (
            load_profile as _load_sh09_authorized_profile,
            validate_original_request as _validate_sh09_caller,
        )
        from ai_chat.infrastructure.sh09_sqlite_stage_contract import build_sh09_import_payload

        try:
            _registered_sh09_rule, sh09_profile = _load_sh09_authorized_profile()
            sh09_adapter = __import__(
                "ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter",
                fromlist=["_data_helper"],
            )
            sh09_data_helper = sh09_adapter._data_helper()
            if (
                manifest_rule != _registered_sh09_rule
                or request.get("business_code") != "SH09"
                or set(request) != {
                    "snapshot", "business_code", "query_text", "requested_tickers", "operation",
                    "fetch_all", "observed_as_of", "knowledge_as_of", "period_from", "period_to",
                    "requested_date", "requested_scope", "ticker", "source_role_filter",
                }
                or request.get("operation") != "lookup"
                or request.get("fetch_all") is not False
                or request.get("observed_as_of") not in (None, "")
                or request.get("knowledge_as_of") not in (None, "")
                or request.get("period_from") not in (None, "")
                or request.get("period_to") not in (None, "")
                or request.get("requested_date") not in (None, "")
                or request.get("requested_scope") not in (None, "")
                or request.get("ticker") not in (None, "")
                or request.get("requested_tickers") != []
                or request.get("source_role_filter") != ""
                or manifest.get("ticker") != "SH09"
                or manifest.get("native_ticker") is not None
                or manifest.get("business_codes") != ["SH09"]
                or manifest.get("queries") != [manifest.get("approved_native_query")]
                or _sha(canonical_raw) != str(manifest_rule.get("canonical_sha256") or "").lower()
            ):
                raise ValueError("sh09_worker_request_scope_invalid")
            _validate_sh09_caller(
                {
                    "text": str(request.get("query_text") or ""),
                    "query_text": str(request.get("query_text") or ""),
                    "ticker": request.get("ticker"),
                    "requested_tickers": request.get("requested_tickers"),
                },
                prior_context={},
            )
            sh09_data_helper._validate_source(canonical, sh09_profile)
            _sh09_manifest_path = Path(str(manifest_rule.get("manifest_path") or ""))
            _sh09_manifest_raw = _sh09_manifest_path.read_bytes()
            if _sha(_sh09_manifest_raw) != str(manifest_rule.get("sha256") or "").lower():
                raise ValueError("sh09_product_manifest_pin_invalid")
            _sh09_manifest = json.loads(_sh09_manifest_raw.decode("utf-8"))
            if _sh09_manifest != manifest:
                raise ValueError("sh09_product_manifest_object_mismatch")
            sh09_stage_payload = build_sh09_import_payload(
                _sh09_manifest_path,
                manifest_raw=_sh09_manifest_raw,
                manifest=_sh09_manifest,
                rule=manifest_rule,
                validate_model_schema=False,
            )
            if (
                sh09_profile.get("manifest_sha256") != sh09_stage_payload.get("profile_sha256")
                or snapshot != sh09_stage_payload.get("snapshot")
            ):
                raise ValueError("sh09_staging_snapshot_binding_invalid")
        except Exception as exc:
            raise ValueError("sh09_stage_or_caller_scope_invalid") from exc
    elif vsh8_chat_rule:
        _set_worker_failure_phase("vsh8_stage_authorization")
        from ai_chat.infrastructure.vsh8_current_chat_contract import (
            Vsh8ContractRefusal,
            load_registered_profile as _load_vsh8_profile,
            validate_original_caller as _validate_vsh8_caller,
        )
        from ai_chat.infrastructure import vsh8_current_chat_contract as vsh8_contract
        from ai_chat.infrastructure.vsh8_sqlite_stage_contract import build_vsh8_import_payload

        try:
            _vsh8_manifest, _vsh8_support = _load_vsh8_profile()
            _vsh8_manifest_path = Path(str(manifest_rule.get("manifest_path") or ""))
            _vsh8_manifest_raw = _vsh8_manifest_path.read_bytes()
            if _sha(_vsh8_manifest_raw) != str(manifest_rule.get("sha256") or "").lower() or manifest != _vsh8_manifest:
                raise ValueError("vsh8_product_manifest_pin_invalid")
            _vsh8_query_text = request.get("query_text")
            _vsh8_caller: dict[str, Any] = {"text": _vsh8_query_text}
            if "ticker" in request:
                _vsh8_caller["ticker"] = request.get("ticker")
            for _key in ("requested_tickers", "tickers"):
                if _key in request:
                    _vsh8_caller[_key] = request.get(_key)
            _validate_vsh8_caller(_vsh8_caller)
            if (
                request.get("business_code") != "TC01"
                or request.get("operation") != "lookup"
                or request.get("fetch_all") is not False
                or request.get("observed_as_of") != "2025-12-31"
                or request.get("knowledge_as_of") not in (None, "")
                or request.get("period_from") not in (None, "")
                or request.get("period_to") not in (None, "")
                or request.get("requested_scope") != "consolidated"
                or request.get("concept_id") not in (None, "")
                or request.get("counterparty_name") not in (None, "")
            ):
                raise ValueError("vsh8_worker_request_scope_invalid")
            vsh8_profile = (_vsh8_manifest, _vsh8_support)
            vsh8_stage_payload = build_vsh8_import_payload(
                _vsh8_manifest_path,
                manifest_raw=_vsh8_manifest_raw,
                manifest=_vsh8_manifest,
                rule=manifest_rule,
            )
            if snapshot != vsh8_stage_payload.get("snapshot"):
                raise ValueError("vsh8_staging_snapshot_binding_invalid")
        except Exception as exc:
            raise ValueError("vsh8_stage_or_caller_scope_invalid") from exc
    elif tc07_chat_rule:
        _set_worker_failure_phase("tc07_stage_authorization")
        from ai_chat.infrastructure.tc07_mml_underwriter_current_chat_contract import (
            _load_registered_profile as _load_tc07_authorized_profile,
            _same_rule as _same_tc07_authorized_rule,
        )
        from ai_chat.infrastructure.tc07_sqlite_stage_contract import build_tc07_import_payload

        _registered_tc07_rule, _registered_tc07_profile = _load_tc07_authorized_profile()
        if not _same_tc07_authorized_rule(manifest_rule, _registered_tc07_rule):
            raise ValueError("tc07_registry_rule_binding_invalid")
        _tc07_manifest_path = Path(str(manifest_rule.get("manifest_path") or ""))
        _tc07_expected_payload = build_tc07_import_payload(
            _tc07_manifest_path,
            manifest_raw=manifest_raw,
            manifest=manifest,
            rule=manifest_rule,
        )
        if snapshot != _tc07_expected_payload.get("snapshot"):
            raise ValueError("tc07_staging_snapshot_binding_invalid")
    elif hpa_tc06_chat_rule:
        _set_worker_failure_phase("hpa_tc06_stage_authorization")
        from ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract import (
            PRODUCT_MANIFEST_PATH as _hpa_product_path,
            _data_helper as _load_hpa_data_helper,
            _product as _load_hpa_product,
        )
        from ai_chat.infrastructure.hpa_tc06_sqlite_stage_contract import build_hpa_tc06_import_payload

        try:
            _hpa_manifest, _hpa_rule, _hpa_auth = _load_hpa_product()
            _hpa_profile = _load_hpa_data_helper().load_profile()
            _hpa_manifest_raw = _hpa_product_path.read_bytes()
            if (
                _sha(_hpa_manifest_raw) != str(manifest_rule.get("sha256") or "").lower()
                or manifest != _hpa_manifest
                or manifest_rule != _hpa_rule
                or _hpa_profile.get("manifest_sha256") != manifest_rule.get("chat_data_manifest_sha256")
            ):
                raise ValueError("hpa_tc06_profile_pin_mismatch")
            _hpa_payload = build_hpa_tc06_import_payload(
                _hpa_product_path, manifest_raw=_hpa_manifest_raw,
                manifest=_hpa_manifest, rule=manifest_rule,
            )
            if snapshot != _hpa_payload.get("snapshot"):
                raise ValueError("hpa_tc06_staging_snapshot_binding_invalid")
            hpa_tc06_profile = (_hpa_manifest, _hpa_rule, _hpa_auth, _hpa_profile)
        except Exception as exc:
            raise ValueError("hpa_tc06_stage_authorization_invalid") from exc
    else:
        _set_worker_failure_phase("human_approval")
        approval_pin = expected_artifacts.get("human_approval") or {}
        try:
            approval_raw, _approval_resolved_path, _approval_relocated = _read_human_approval(
                approval_pin,
                archive_root=archive_root,
                ftel20_data_contract=ftel20_data_contract,
            )
            approval = json.loads(approval_raw.decode("utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("trusted_human_approval_invalid") from exc
        expected_approval_id = str(approval.get("approval_id") or approval.get("id") or _sha(approval_raw))
        if (
            snapshot.get("human_approval_sha256") != str(approval_pin.get("sha256", "")).lower()
            or snapshot.get("human_approval_id") != expected_approval_id
        ):
            raise ValueError("trusted_human_approval_metadata_mismatch")
    _set_worker_failure_phase("entrypoint_pin")
    entry = expected_artifacts.get("entrypoint") if hpa_tc06_chat_rule else manifest.get("entrypoint") or {}
    snapshot_entry = snapshot.get("entrypoint")
    if not _same_path_bound_mapping(snapshot_entry, entry):
        raise ValueError("trusted_entrypoint_declaration_mismatch")
    entry_declared_path = str(entry.get("path", ""))
    entry_path, entry_sha, _entry_relocated = _resolve_pinned_entrypoint(
        entry,
        archive_root=archive_root,
        workspace=scratch_root,
        ftel20_data_contract=ftel20_data_contract,
    )
    _set_worker_failure_phase("runtime_components")
    components = expected_artifacts.get("components") if hpa_tc06_chat_rule else manifest.get("components")
    # The entrypoint is pinned independently above; the manifest contains the
    # thirteen imported runtime components.
    if not isinstance(components, dict) or len(components) != 13:
        raise ValueError("current_component_manifest_invalid")
    component_config: dict[str, dict[str, str]] = {}
    snapshot_components = snapshot.get("components")
    if (
        not isinstance(snapshot_components, dict)
        or set(snapshot_components) != set(components)
        or any(
            not _same_path_bound_mapping(snapshot_components.get(name), component)
            for name, component in components.items()
        )
    ):
        raise ValueError("trusted_component_declaration_mismatch")
    component_config = _resolve_runtime_component_config(
        components,
        archive_root=archive_root,
        workspace=scratch_root,
        ftel20_data_contract=ftel20_data_contract,
    )

    code = str(request.get("business_code", ""))
    annual_manifest_mode = bool(manifest_rule.get("g2_annual_total") is True)
    supported_codes = set(_PREDICATES_BY_CODE) | set(_BALANCE_TYPES_BY_CODE) | set(_TRANSACTION_TYPES_BY_CODE) | set(_DERIVED_TYPES_BY_CODE)
    cn04_unnamed_group_balance = bool(
        code == "CN04" and manifest_rule.get("g2_cn04_unnamed_group_balance") is True
    )
    if cn04_unnamed_group_balance:
        supported_codes.add("CN04")
    cn06_asset_allowance = False
    cn06_packet = None
    if code == "CN06":
        cn06_packet = _validate_cn06_asset_chat_request(
            request,
            manifest=manifest,
            manifest_rule=manifest_rule,
            canonical=canonical,
        )
        cn06_asset_allowance = True
        supported_codes.add("CN06")
    medco_tc04_helper = medco_tc04_profile = None
    typed_medco_tc04_assertion = False
    if code == "TC04" and medco_tc04_chat_rule:
        from ai_chat.infrastructure.medco_tc04_guarantee_chat_adapter import (
            _load_registered_profile as _load_medco_tc04_profile,
            _same_rule as _same_medco_tc04_rule,
        )
        from ai_chat.infrastructure import medco_tc04_guarantee_chat_contract as medco_tc04_helper

        _registered_medco_tc04_rule, medco_tc04_profile = _load_medco_tc04_profile()
        if not _same_medco_tc04_rule(manifest_rule, _registered_medco_tc04_rule):
            raise ValueError("medco_tc04_registry_rule_binding_invalid")
        request_text = str(request.get("query_text") or "")
        requested_tickers = request.get("requested_tickers", ())
        approved_query = medco_tc04_profile["manifest"]["approved_native_query"]
        if (
            not isinstance(requested_tickers, (list, tuple))
            or tuple(requested_tickers)
            or request.get("operation", "lookup") != "lookup"
            or request.get("fetch_all", False) is not False
            or request.get("knowledge_as_of") not in (None, "")
            or request.get("period_from") not in (None, "")
            or request.get("period_to") not in (None, "")
            or request.get("requested_date") not in (None, "")
            or request.get("observed_as_of") not in (None, "")
            or request.get("requested_scope") not in (None, "")
            or request.get("ticker") not in (None, "")
            or len(manifest.get("queries") or ()) != 1
            or manifest.get("queries")[0] != approved_query
            or not isinstance(canonical.get("documents"), list)
            or len(canonical["documents"]) != 1
            or canonical["documents"][0].get("id") != approved_query.get("document_id")
            or canonical["documents"][0].get("source_version_id") != medco_tc04_profile["manifest"]["source_projection"]["source_version_id"]
            or canonical["documents"][0].get("ticker") is not None
            or _sha(canonical_raw) != str(manifest_rule.get("canonical_sha256") or "").lower()
            or manifest.get("selected_record_ids") != list(manifest_rule.get("selected_record_ids") or ())
            or manifest.get("native_ticker") is not None
        ):
            raise ValueError("medco_tc04_worker_request_scope_invalid")
        try:
            medco_tc04_helper.validate_original_caller({"text": request_text}, medco_tc04_profile)
        except Exception as exc:
            raise ValueError("medco_tc04_original_caller_refused") from exc
        typed_medco_tc04_assertion = True
        supported_codes.add("TC04")
    if code == "SH09" and sh09_chat_rule:
        if sh09_profile is None or sh09_adapter is None or sh09_data_helper is None:
            raise ValueError("sh09_profile_not_loaded")
        approved_sh09_query = sh09_profile["manifest"]["native_projection"]["approved_query"]
        source_projection = sh09_profile["manifest"]["source_projection"]
        approved_text = sh09_profile["manifest"]["caller_contract"]["approved_text"]
        if (
            not isinstance(approved_sh09_query, dict)
            or manifest.get("queries") != [approved_sh09_query]
            or manifest.get("approved_native_query") != approved_sh09_query
            or request.get("query_text") is None
            or not isinstance(request.get("query_text"), str)
            or approved_sh09_query.get("business_code") != "SH09"
            or approved_sh09_query.get("record_type") != "event"
            or approved_sh09_query.get("event_type") != "equity_acquisition"
            or approved_sh09_query.get("source_observation_mode") != "source_disclosed_named_completed_acquisition_event"
            or approved_sh09_query.get("operation") != "lookup"
            or approved_sh09_query.get("fetch_all") is not False
            or approved_sh09_query.get("ticker") != ""
            or approved_sh09_query.get("document_id") != source_projection.get("source_document_id")
            or approved_sh09_query.get("as_of") not in (None, "")
            or approved_sh09_query.get("observed_as_of") not in (None, "")
            or approved_sh09_query.get("subject_entity_ids") != [source_projection["event_roles"][0]["source_entity_id"]]
            or approved_sh09_query.get("object_entity_ids") != [source_projection["event_roles"][1]["source_entity_id"]]
            or source_projection.get("source_ticker") is not None
            or canonical.get("documents", [{}])[0].get("id") != source_projection.get("source_document_id")
            or canonical.get("documents", [{}])[0].get("source_version_id") != source_projection.get("source_version_id")
            or canonical.get("documents", [{}])[0].get("ticker") is not None
            or tuple(manifest_rule.get("business_codes") or ()) != ("SH09",)
            or manifest_rule.get("ticker") != "SH09"
            or manifest_rule.get("native_ticker") is not None
            or manifest_rule.get("source_ticker") is not None
            or tuple(manifest.get("selected_record_ids") or ()) != tuple(sh09_profile["root_lock"].get("selected_canonical_record_ids") or ())
        ):
            raise ValueError("sh09_worker_request_scope_invalid")
        typed_sh09_event = True
        supported_codes.add("SH09")
    tc05_helper = None
    typed_tc05_arranger = bool(code == "TC05" and tc05_chat_rule)
    if typed_tc05_arranger:
        from ai_chat.infrastructure import tc05_msn_arrangers_chat_product_contract as tc05_helper

        if tc05_chat_profile is None:
            raise ValueError("tc05_registered_profile_missing")
        supported_codes.add("TC05")
    from ai_chat.infrastructure.ts05_policy_chat_contract import ts05_runtime_policy_rule_details

    typed_policy_assertion = bool(
        code == "TS05"
        and manifest_rule.get("new_chat_unit") is True
        and ts05_runtime_policy_rule_details(manifest_rule) is not None
    )
    tc03_helper = tc03_profile = None
    typed_tc03_balance = False
    if code == "TC03" and tc03_chat_rule:
        from ai_chat.infrastructure.tc03_debt_holding_chat_adapter import (
            _load_registered_profile as _load_tc03_profile,
            _same_rule as _same_tc03_rule,
        )

        _registered_rule, tc03_profile = _load_tc03_profile()
        if not _same_tc03_rule(manifest_rule, _registered_rule):
            raise ValueError("tc03_registry_rule_binding_invalid")
        from ai_chat.infrastructure import tc03_debt_holding_chat_contract as tc03_helper

        request_text = str(request.get("query_text") or "")
        requested_tickers = request.get("requested_tickers", ())
        approved_query = tc03_profile["manifest"]["approved_native_query"]
        if (
            not isinstance(requested_tickers, (list, tuple))
            or tuple(requested_tickers)
            or request.get("operation", "lookup") != "lookup"
            or request.get("fetch_all", False) is not False
            or request.get("knowledge_as_of") not in (None, "")
            or request.get("period_from") not in (None, "")
            or request.get("period_to") not in (None, "")
            or request.get("requested_date") not in (None, "")
            or request.get("observed_as_of") != str(approved_query.get("as_of") or "")
            or request.get("requested_scope") not in (None, "")
            or request.get("ticker") not in (None, "")
            or len(manifest.get("queries") or ()) != 1
            or manifest.get("queries")[0] != approved_query
            or request_text != tc03_profile["manifest"]["caller_contract"]["exact_original_text"]
            or not isinstance(canonical.get("documents"), list)
            or len(canonical["documents"]) != 1
            or canonical["documents"][0].get("ticker") is not None
            or _sha(canonical_raw) != str(manifest_rule.get("canonical_sha256") or "").lower()
            or manifest.get("selected_record_ids") != list(manifest_rule.get("selected_record_ids") or ())
            or manifest.get("native_ticker") is not None
        ):
            raise ValueError("tc03_worker_request_scope_invalid")
        try:
            tc03_helper.validate_original_caller({"text": request_text}, tc03_profile)
        except Exception as exc:
            raise ValueError("tc03_original_caller_refused") from exc
        typed_tc03_balance = True
        supported_codes.add("TC03")
    tc08_helper = tc08_profile = None
    typed_tc08_assertion = False
    if code == "TC08" and tc08_chat_rule:
        from ai_chat.infrastructure.tc08_distribution_agency_chat_adapter import (
            _load_registered_profile as _load_tc08_profile,
            _same_rule as _same_tc08_rule,
        )
        from ai_chat.infrastructure import tc08_distribution_agency_chat_contract as tc08_helper

        _registered_rule, tc08_profile = _load_tc08_profile()
        if not _same_tc08_rule(manifest_rule, _registered_rule):
            raise ValueError("tc08_registry_rule_binding_invalid")
        request_text = str(request.get("query_text") or "")
        requested_tickers = request.get("requested_tickers", ())
        approved_query = tc08_profile["manifest"]["approved_native_query"]
        if (
            not isinstance(requested_tickers, (list, tuple))
            or tuple(requested_tickers)
            or request.get("operation", "lookup") != "lookup"
            or request.get("fetch_all", False) is not False
            or request.get("knowledge_as_of") not in (None, "")
            or request.get("period_from") not in (None, "")
            or request.get("period_to") not in (None, "")
            or request.get("requested_date") not in (None, "")
            or request.get("observed_as_of") not in (None, "")
            or request.get("requested_scope") not in (None, "")
            or request.get("ticker") not in (None, "")
            or len(manifest.get("queries") or ()) != 1
            or manifest.get("queries")[0] != approved_query
            or not isinstance(canonical.get("documents"), list)
            or len(canonical["documents"]) != 1
            or canonical["documents"][0].get("id") != approved_query.get("document_id")
            or canonical["documents"][0].get("source_version_id") != tc08_profile["manifest"]["source_projection"]["source_version_id"]
            or canonical["documents"][0].get("ticker") != "HPG"
            or _sha(canonical_raw) != str(manifest_rule.get("canonical_sha256") or "").lower()
            or manifest.get("selected_record_ids") != list(manifest_rule.get("selected_record_ids") or ())
            or manifest.get("native_ticker") is not None
        ):
            raise ValueError("tc08_worker_request_scope_invalid")
        try:
            tc08_helper.validate_original_caller({"text": request_text}, tc08_profile)
        except Exception as exc:
            raise ValueError("tc08_original_caller_refused") from exc
        typed_tc08_assertion = True
        supported_codes.add("TC08")
    tc07_helper = tc07_profile = None
    typed_tc07_assertion = False
    if code == "TC07" and manifest_rule.get("g2_tc07_mml_underwriter_chat") is True:
        from ai_chat.infrastructure.tc07_mml_underwriter_current_chat_contract import (
            _load_registered_profile as _load_tc07_profile,
            _same_rule as _same_tc07_rule,
        )
        from ai_chat.infrastructure import tc07_mml_underwriter_current_chat_contract as tc07_helper

        registered_rule, tc07_profile = _load_tc07_profile()
        if not _same_tc07_rule(manifest_rule, registered_rule):
            raise ValueError("tc07_registry_rule_binding_invalid")
        request_text = str(request.get("query_text") or "")
        requested_tickers = request.get("requested_tickers", ())
        approved_query = tc07_profile["manifest"].get("approved_native_query")
        source_projection = tc07_profile["manifest"].get("source_projection")
        selected_ids = [str(value) for value in (source_projection or {}).get("selected_assertion_ids", ()) if value]
        canonical_docs = canonical.get("documents")
        canonical_assertions = canonical.get("assertions")
        if (
            not isinstance(approved_query, dict)
            or not isinstance(source_projection, dict)
            or not isinstance(requested_tickers, (list, tuple))
            or tuple(requested_tickers)
            or request.get("operation", "lookup") != "lookup"
            or request.get("fetch_all", False) is not False
            or request.get("knowledge_as_of") not in (None, "")
            or request.get("period_from") not in (None, "")
            or request.get("period_to") not in (None, "")
            or request.get("requested_date") not in (None, "")
            or request.get("observed_as_of") not in (None, "")
            or request.get("requested_scope") not in (None, "")
            or request.get("ticker") not in (None, "")
            or len(manifest.get("queries") or ()) != 1
            or manifest["queries"][0] != approved_query
            or len(selected_ids) != 1
            or not isinstance(canonical_docs, list) or len(canonical_docs) != 1
            or canonical_docs[0].get("id") != approved_query.get("document_id")
            or canonical_docs[0].get("source_version_id") != source_projection.get("source_version_id")
            or canonical_docs[0].get("ticker") != "MML"
            or not isinstance(canonical_assertions, list) or len(canonical_assertions) != 1
            or canonical_assertions[0].get("id") != selected_ids[0]
            or canonical_assertions[0].get("predicate") != "UNDERWRITES_ISSUANCE"
            or canonical_assertions[0].get("ticker") not in (None, "")
            or canonical_assertions[0].get("native_ticker") not in (None, "")
            or _sha(canonical_raw) != str(manifest_rule.get("canonical_sha256") or "").lower()
            or manifest.get("native_ticker") is not None
            or request_text != str(approved_query.get("query_text") or "")
        ):
            raise ValueError("tc07_worker_request_scope_invalid")
        try:
            tc07_helper.validate_original_caller({"text": request_text}, prior_context={})
        except Exception as exc:
            raise ValueError("tc07_original_caller_refused") from exc
        typed_tc07_assertion = True
        supported_codes.add("TC07")
    hpa_tc06_helper = None
    typed_hpa_tc06_assertion = False
    if code == "TC06" and hpa_tc06_chat_rule:
        if hpa_tc06_profile is None:
            raise ValueError("hpa_tc06_registered_profile_missing")
        from ai_chat.infrastructure import hpa_tc06_ipo_adviser_chat_product_contract as hpa_tc06_helper

        _hpa_manifest, _hpa_rule, _hpa_auth, _hpa_data_profile = hpa_tc06_profile
        _hpa_query = _hpa_manifest.get("native_projection", {}).get("approved_query")
        _hpa_request_keys = {
            "snapshot", "business_code", "query_text", "original_caller_text", "requested_tickers",
            "operation", "fetch_all", "observed_as_of", "knowledge_as_of", "period_from", "period_to",
            "requested_date", "requested_scope", "ticker",
        }
        _hpa_original_text = request.get("original_caller_text")
        if (
            set(request) != _hpa_request_keys
            or not isinstance(_hpa_original_text, str)
            or request.get("business_code") != "TC06"
            or request.get("operation") != "lookup"
            or request.get("fetch_all") is not False
            or request.get("requested_tickers") != []
            or request.get("observed_as_of") not in (None, "")
            or request.get("knowledge_as_of") not in (None, "")
            or request.get("period_from") not in (None, "")
            or request.get("period_to") not in (None, "")
            or request.get("requested_date") not in (None, "")
            or request.get("requested_scope") not in (None, "")
            or request.get("ticker") is not None
            or not isinstance(_hpa_query, dict)
            or manifest.get("queries") != [_hpa_query]
            or manifest.get("selected_record_ids") != list(manifest_rule.get("selected_record_ids") or ())
            or _sha(canonical_raw) != expected_canonical_sha
            or manifest.get("native_ticker") is not None
            or manifest.get("source_ticker") is not None
            or manifest.get("native_query_ticker") != ""
            or not isinstance(canonical.get("documents"), list)
            or len(canonical["documents"]) != 1
            or canonical["documents"][0].get("id") != _hpa_manifest.get("source_projection", {}).get("source_document_id")
            or canonical["documents"][0].get("source_version_id") != _hpa_manifest.get("source_projection", {}).get("source_version_id")
            or canonical["documents"][0].get("ticker") is not None
            or not isinstance(canonical.get("assertions"), list)
            or len(canonical["assertions"]) != 1
            or canonical["assertions"][0].get("id") != (_hpa_manifest.get("source_projection", {}).get("assertion_ids") or [None])[0]
            or canonical["assertions"][0].get("predicate") != _hpa_query.get("predicate")
            or canonical["assertions"][0].get("temporal", {}).get("observed_as_of") is not None
            or _hpa_query.get("business_code") != "TC06"
            or _hpa_query.get("record_type") != "assertion"
            or _hpa_query.get("ticker") != ""
            or _hpa_query.get("operation") != "lookup"
            or _hpa_query.get("fetch_all") is not False
            or _hpa_query.get("as_of") not in (None, "")
            or _hpa_query.get("observed_as_of") not in (None, "")
            or request.get("query_text") != _hpa_query.get("query_text")
            or manifest_rule.get("g2_hpa_tc06_ipo_adviser_chat") is not True
        ):
            raise ValueError("hpa_tc06_worker_request_scope_invalid")
        try:
            _hpa_data_helper = hpa_tc06_helper._data_helper()
            _hpa_data_helper.validate_original_caller(
                {"text": _hpa_original_text, "ticker": None}, _hpa_data_profile,
            )
            _hpa_data_helper._validate_source(canonical, _hpa_data_profile)
        except Exception as exc:
            raise ValueError("hpa_tc06_source_packet_or_caller_invalid") from exc
        typed_hpa_tc06_assertion = True
        supported_codes.add("TC06")
    ftel20_mode = False
    ftel20_helper = ftel20_packet = ftel20_unit = None
    if manifest_rule.get("g2_ftel20_conditional_related_party_balance") is True:
        from ai_chat.infrastructure.ftel20_chat_contract import (
            resolve_exact_caller as resolve_ftel20_caller,
            unit_for_manifest,
        )

        ftel20_helper, ftel20_packet, ftel20_unit = unit_for_manifest(manifest, manifest_rule)
        request_text = str(request.get("query_text") or "").strip()
        requested_tickers = tuple(
            str(value).upper() for value in request.get("requested_tickers", ()) if value
        )
        caller_helper, caller_packet, caller_unit = resolve_ftel20_caller(
            request_text,
            requested_tickers=requested_tickers,
            operation=str(request.get("operation") or "lookup"),
            fetch_all=bool(request.get("fetch_all", False)),
            knowledge_as_of=request.get("knowledge_as_of"),
            period_from=request.get("period_from"),
            period_to=request.get("period_to"),
            requested_date=request.get("requested_date"),
            observed_as_of=request.get("observed_as_of"),
            requested_scope=request.get("requested_scope"),
        )
        if (
            caller_packet.index_sha256 != ftel20_packet.index_sha256
            or caller_unit.entry != ftel20_unit.entry
            or caller_unit.manifest != manifest
            or caller_unit.query != (manifest.get("queries") or [None])[0]
            or caller_helper is not ftel20_helper
            or code not in {"CN01", "CN03"}
        ):
            raise ValueError("ftel20_caller_manifest_scope_invalid")
        ftel20_mode = True
    qt06_source_role = False
    if code == "QT06" and manifest_rule.get("new_chat_unit") is True:
        from ai_chat.infrastructure.qt06_source_role_chat_contract import rule_details as qt06_rule_details

        qt06_source_role = qt06_rule_details(manifest_rule) is not None
    if typed_policy_assertion:
        supported_codes.add("TS05")
    qt07_pair_mode = False
    qt07_source_chunks: list[dict[str, Any]] = []
    qt07_details = None
    if code == "QT07" and manifest_rule.get("new_chat_unit") is True and manifest_rule.get("g2_qt07_pair_chat") is True:
        from ai_chat.infrastructure.qt07_pair_chat_contract import (
            canonical_packet_supports_pair,
            is_source_pair_question,
            query_matches_source_pair,
            rule_details as qt07_rule_details,
        )

        qt07_details = qt07_rule_details(manifest, manifest_rule)
        if qt07_details is None or not canonical_packet_supports_pair(canonical, manifest, manifest_rule):
            raise ValueError("qt07_canonical_pair_scope_invalid")
        source_input_pin = expected_artifacts.get("source_input") or {}
        source_input = snapshot.get("source_input")
        declared_source_input_path = str(source_input_pin.get("path") or "")
        if (
            not isinstance(source_input, dict)
            or _sha(_decode_pinned(source_input, label="source_input")) != str(source_input_pin.get("sha256") or "").lower()
            or not _same_absolute_windows_path(snapshot.get("source_input_path"), declared_source_input_path)
        ):
            raise ValueError("trusted_source_input_pin_mismatch")
        qt07_source_raw = _decode_pinned(source_input, label="source_input")
        try:
            qt07_source_payload = json.loads(qt07_source_raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("trusted_source_input_invalid") from exc
        request_text = str(request.get("query_text") or "").strip()
        requested_tickers = tuple(str(value).upper() for value in request.get("requested_tickers", ()) if value)
        query_template = (manifest.get("queries") or [{}])[0]
        if (
            not query_matches_source_pair(query_template, manifest, manifest_rule)
            or not is_source_pair_question(
                request_text, manifest, manifest_rule,
                operation="lookup", fetch_all=False, requested_tickers=requested_tickers,
            )
            or request.get("observed_as_of") not in (None, "")
        ):
            raise ValueError("qt07_caller_scope_invalid")
        qt07_pair_mode = True
        supported_codes.add("QT07")
    if annual_manifest_mode:
        supported_codes.update(_MSN_ANNUAL_TOTAL_CODE_TO_TYPES)
    if code not in supported_codes or code not in manifest_rule["business_codes"]:
        raise ValueError("business_code_unsupported")
    typed_annual_total = bool(
        annual_manifest_mode
        and code in _MSN_ANNUAL_TOTAL_CODE_TO_TYPES
        and manifest_rule.get("source_time_basis") == "source_reported_annual_total"
        and manifest_rule.get("ticker") == "MSN"
        and manifest_rule.get("native_ticker") == "MSN"
        and manifest_rule.get("reporting_scope") == "consolidated"
    )
    typed_vsh8_balance = bool(vsh8_chat_rule and code == "TC01")
    typed_balance = (code in _BALANCE_TYPES_BY_CODE and not typed_annual_total and not ftel20_mode and not typed_vsh8_balance) or cn04_unnamed_group_balance
    typed_ftel20_balance = ftel20_mode
    typed_transaction = code in _TRANSACTION_TYPES_BY_CODE
    typed_visual_equity = code == "SH04"
    source_ticker = manifest_rule.get("native_ticker", manifest_rule["ticker"])
    raw_observed_day = request.get("observed_as_of")
    observed_day = str(raw_observed_day) if raw_observed_day not in (None, "") else ""
    required_point_days = {
        "QT02": "2025-12-31", "QT05": "2025-12-31",
        "TC01": "2025-12-31", "CN01": "2025-12-31",
        "CN03": "2025-12-31", "TC10": "2020-03-16",
    }
    if typed_tc03_balance:
        required_point_days[code] = str(tc03_profile["manifest"]["approved_native_query"]["as_of"])
    if ftel20_mode:
        required_point_days[code] = str(ftel20_unit.query.get("as_of") or "")
    if typed_annual_total:
        required_point_days.pop(code, None)
        if observed_day:
            return {"status": "NO_MATCH", "reason": "annual_report_period_is_not_a_point_observation"}
    if code in required_point_days and observed_day != required_point_days[code]:
        return {"status": "NO_MATCH", "reason": "source_observation_date_unavailable"}
    if cn04_unnamed_group_balance and observed_day != str(manifest.get("observed_as_of") or ""):
        return {"status": "NO_MATCH", "reason": "source_observation_date_unavailable"}
    if code in {"QT01", "QT03", "QT04"} and observed_day:
        return {"status": "NO_MATCH", "reason": "report_context_has_no_role_point_date"}
    if code in {"SH01", "SH02", "SH04", "SH05", "PT01"}:
        template_day = str((snapshot.get("query_templates") or [{}])[0].get("observed_as_of") or (snapshot.get("query_templates") or [{}])[0].get("as_of") or "")
        if not template_day or observed_day != template_day:
            return {"status": "NO_MATCH", "reason": "source_observation_date_unavailable"}
    ts04_request = None
    ts04_manifest = None
    ts04_target_rows = []
    if code == "TS04":
        from ai_chat.infrastructure.g2_ui_ts04_snapshot_adapter import (
            _query_targets,
            load_candidate_manifest,
        )

        ts04_request = request.get("ts04_request")
        storage_document = request.get("storage_document")
        if not isinstance(ts04_request, dict) or not isinstance(storage_document, dict):
            raise ValueError("ts04_chat_request_binding_missing")
        if observed_day or ts04_request.get("observed_as_of") not in (None, ""):
            return {"status": "NO_MATCH", "reason": "ts04_report_context_has_no_point_date"}
        manifest_raw = _decode_pinned(manifest_source, label="manifest")
        ts04_manifest = load_candidate_manifest(
            manifest_raw,
            filename=str(manifest_source.get("filename") or ""),
        )
        ts04_target_rows = _query_targets(ts04_manifest, ts04_request)
    templates = snapshot.get("query_templates")
    if not isinstance(templates, list) or templates != manifest.get("queries"):
        raise ValueError("query_templates_invalid")
    matches = [item for item in templates if isinstance(item, dict) and item.get("business_code") == code]
    if len(matches) != 1:
        raise ValueError("query_template_scope_invalid")
    query = (
        _ts04_native_query_contract(
            matches[0],
            text=str((ts04_request or {}).get("text") or ""),
        )
        if code == "TS04" else dict(matches[0])
    )
    cn04_projection = None
    source_table_operation = str(manifest.get("source_table_query_operation") or "")
    if source_table_operation:
        if (
            code != "SH01"
            or source_table_operation not in {"count", "list"}
            or request.get("source_table_query_operation") != source_table_operation
            or query.get("operation") != "lookup"
            or query.get("fetch_all") is not False
            or query.get("predicate") != "HAS_SUBSIDIARY"
            or query.get("source_observation_mode") != "source_disclosed_point"
            or query.get("object_entity_ids") is not None
            or query.get("object_name") not in (None, "")
            or str(query.get("observed_as_of") or "") != observed_day
        ):
            raise ValueError("sh01_source_table_query_contract_invalid")
        # Promote only the native operation inside this exact, pinned table
        # envelope. The original Chat manifest remains lookup-only; this
        # adapter cannot turn unrelated sources into a population query.
        query["operation"] = source_table_operation
        query["fetch_all"] = source_table_operation == "list"
    elif request.get("source_table_query_operation") not in (None, ""):
        raise ValueError("sh01_source_table_query_contract_invalid")
    if typed_annual_total:
        selected_ids = tuple(str(value) for value in manifest.get("selected_record_ids", ()) if value)
        annual_queries = manifest.get("queries")
        if (
            len(selected_ids) != 1
            or not isinstance(annual_queries, list) or len(annual_queries) != 1
            or annual_queries[0] != query
            or query.get("business_code") != code
            or query.get("record_type") != "transaction"
            or query.get("transaction_type") not in _MSN_ANNUAL_TOTAL_CODE_TO_TYPES[code]
            or query.get("ticker") != "MSN"
            or query.get("period") != "2025"
            or query.get("period_start") != "2025-01-01"
            or query.get("period_end") != "2025-12-31"
            or query.get("aggregation_level") != "period_total"
            or query.get("fetch_all") is not False
            or query.get("as_of") not in (None, "")
            or query.get("observed_as_of") not in (None, "")
            or query.get("operation") not in {"lookup", "period_total"}
            or query.get("document_id") not in {
                str(item.get("id")) for item in canonical.get("documents", []) if isinstance(item, dict)
            }
        ):
            raise ValueError("msn_annual_total_template_invalid")
    if typed_tc03_balance:
        approved_query = tc03_profile["manifest"]["approved_native_query"]
        if (
            query != approved_query
            or query.get("business_code") != "TC03"
            or query.get("record_type") != "balance"
            or query.get("balance_type") != "debt_instrument_holding"
            or query.get("ticker") != ""
            or query.get("as_of") != observed_day
            or query.get("operation") != "lookup"
            or query.get("fetch_all") is not False
        ):
            raise ValueError("tc03_query_template_binding_invalid")
        query["text"] = str(query.get("text") or "")
        query["query_text"] = str(query.get("query_text") or query["text"])
    if typed_vsh8_balance:
        approved_vsh8_query = vsh8_profile[0]["queries"][0]
        if (
            manifest_rule.get("ticker") != "TC01"
            or manifest_rule.get("native_ticker") is not None
            or manifest_rule.get("source_ticker") is not None
            or tuple(manifest_rule.get("business_codes") or ()) != ("TC01",)
            or query != approved_vsh8_query
            or query.get("business_code") != "TC01"
            or query.get("ticker") != ""
            or query.get("record_type") != "balance"
            or query.get("balance_type") != "loan_payable"
            or query.get("as_of") != "2025-12-31"
            or query.get("direction") != "forward"
            or query.get("operation") != "lookup"
            or query.get("fetch_all") is not False
            or query.get("document_id") != vsh8_profile[0]["source_projection"]["source_document_id"]
            or tuple(manifest.get("selected_record_ids") or ()) != tuple(manifest_rule.get("selected_record_ids") or ())
            or len(tuple(manifest.get("selected_record_ids") or ())) != 8
            or request.get("observed_as_of") != "2025-12-31"
            or request.get("requested_scope") != "consolidated"
        ):
            raise ValueError("vsh8_query_template_binding_invalid")
    if typed_tc08_assertion:
        approved_query = tc08_profile["manifest"]["approved_native_query"]
        if (
            query != approved_query
            or query.get("business_code") != "TC08"
            or query.get("record_type") != "assertion"
            or query.get("predicate") != "ACTS_AS_INSTRUMENT_AGENT"
            or query.get("direction") != "forward"
            or query.get("ticker") != "HPG"
            or query.get("document_id") != tc08_profile["manifest"]["source_projection"]["source_document_id"]
            or query.get("as_of") not in (None, "")
            or query.get("observed_as_of") not in (None, "")
            or query.get("operation") != "lookup"
            or query.get("fetch_all") is not False
        ):
            raise ValueError("tc08_query_template_binding_invalid")
    if typed_medco_tc04_assertion:
        approved_query = medco_tc04_profile["manifest"]["approved_native_query"]
        if (
            query != approved_query
            or query.get("business_code") != "TC04"
            or query.get("record_type") != "assertion"
            or query.get("predicate") != "GUARANTEES_OBLIGATION"
            or query.get("direction") != "forward"
            or query.get("ticker") != ""
            or query.get("document_id") != medco_tc04_profile["manifest"]["source_projection"]["source_document_id"]
            or query.get("source_observation_mode") != "source_disclosed_named_guarantee_point"
            or query.get("as_of") not in (None, "")
            or query.get("observed_as_of") not in (None, "")
            or query.get("operation") != "lookup"
            or query.get("fetch_all") is not False
        ):
            raise ValueError("medco_tc04_query_template_binding_invalid")
    if typed_sh09_event:
        approved_query = sh09_profile["manifest"]["native_projection"]["approved_query"]
        if (
            query != approved_query
            or query != manifest.get("approved_native_query")
            or query != (manifest.get("queries") or [None])[0]
            or query.get("business_code") != "SH09"
            or query.get("record_type") != "event"
            or query.get("event_type") != "equity_acquisition"
            or query.get("ticker") != ""
            or query.get("document_id") != sh09_profile["manifest"]["source_projection"]["source_document_id"]
            or query.get("source_observation_mode") != "source_disclosed_named_completed_acquisition_event"
            or query.get("as_of") not in (None, "")
            or query.get("observed_as_of") not in (None, "")
            or query.get("operation") != "lookup"
            or query.get("fetch_all") is not False
            or query.get("subject_entity_ids") != [sh09_profile["manifest"]["source_projection"]["event_roles"][0]["source_entity_id"]]
            or query.get("object_entity_ids") != [sh09_profile["manifest"]["source_projection"]["event_roles"][1]["source_entity_id"]]
            or observed_day
            or _sha(canonical_raw) != str(manifest_rule.get("canonical_sha256") or "").lower()
        ):
            raise ValueError("sh09_query_template_binding_invalid")
    if typed_balance:
        if cn04_unnamed_group_balance:
            cn04_projection = _validate_cn04_worker_request(
                request=request,
                snapshot=snapshot,
                manifest=manifest,
                manifest_rule=manifest_rule,
                manifest_filename=manifest_filename,
                manifest_sha256=manifest_sha,
                query=query,
                canonical=canonical,
            )
        else:
            selected_record_ids = _selected_typed_balance_record_ids(manifest, code)
            selected_record_id = selected_record_ids[0] if len(selected_record_ids) == 1 else ""
            expected_type = _BALANCE_TYPES_BY_CODE[code]
            if (
                not selected_record_id
                or query.get("record_type") != "balance"
                or query.get("predicate_or_record_type") != "balance"
                or query.get("balance_type") != expected_type
                or query.get("as_of") != observed_day
                or query.get("direction") != "forward"
                or query.get("operation") != "lookup"
                or query.get("fetch_all") is not False
                or query.get("document_id") not in {
                    str(item.get("id")) for item in canonical.get("documents", []) if isinstance(item, dict)
                }
                or (code in {"TC01", "CN03"} and query.get("maturity_bucket") != "current")
                or query.get("ticker") != source_ticker
            ):
                raise ValueError("typed_balance_template_invalid")
        query["text"] = str(query.get("text") or "")
        query["query_text"] = str(query.get("query_text") or query["text"])
    if typed_transaction:
        selected_record_ids = tuple(str(value) for value in manifest.get("selected_record_ids", []) if value)
        if (
            len(selected_record_ids) != 1
            or query.get("record_type") != "transaction"
            or query.get("transaction_type") != _TRANSACTION_TYPES_BY_CODE[code]
            or query.get("predicate_or_record_type") != _TRANSACTION_TYPES_BY_CODE[code]
            or query.get("as_of") != observed_day
            or query.get("ticker") is not None
            or query.get("operation") != "lookup"
            or query.get("fetch_all") is not False
            or query.get("document_id") not in {str(item.get("id")) for item in canonical.get("documents", []) if isinstance(item, dict)}
        ):
            raise ValueError("typed_transaction_template_invalid")
        query["text"] = str(query.get("text") or "")
        query["query_text"] = str(query.get("query_text") or query["text"])
    source_role_filter = str(request.get("source_role_filter", ""))
    if source_role_filter:
        allowed_roles = {"General Director", "Deputy General Director"} if code == "QT02" else set()
        if source_role_filter not in allowed_roles:
            raise ValueError("source_role_filter_invalid")
        # Keep the native query on the approved source selector. The caller's
        # Vietnamese role wording is applied only as an exact raw-role filter
        # after the admitted native claims are returned.
        native_query_text = str(query.get("text", ""))
    elif typed_annual_total:
        # The user's already-guarded annual intent selects the exact pinned
        # query template; do not let Native reinterpret it as a point date.
        native_query_text = str(query.get("text", ""))
    elif code == "TS04":
        # This user text has already passed the narrow TS04 report-context,
        # direction, issuer, and exact-target validator above. It is needed by
        # B35 to select a named plant instead of returning the whole table.
        native_query_text = str((ts04_request or {}).get("text") or "").strip()
    elif typed_policy_assertion:
        native_query_text = str(request.get("query_text", "")).strip()
    elif typed_tc03_balance:
        # The original caller was checked against the pinned contract before
        # selecting this Native template; forward that exact wording.
        native_query_text = str(request.get("query_text", ""))
        if native_query_text != tc03_profile["manifest"]["caller_contract"]["exact_original_text"]:
            raise ValueError("tc03_original_caller_refused")
    elif typed_tc08_assertion:
        native_query_text = str(query.get("query_text") or query.get("text") or "")
        if not tc08_helper.validate_original_caller({"text": str(request.get("query_text") or "")}, tc08_profile):
            raise ValueError("tc08_original_caller_refused")
    elif typed_tc07_assertion:
        native_query_text = str(query.get("query_text") or query.get("text") or "")
        try:
            tc07_helper.validate_original_caller({"text": str(request.get("query_text") or "")}, prior_context={})
        except Exception as exc:
            raise ValueError("tc07_original_caller_refused") from exc
    elif typed_medco_tc04_assertion:
        native_query_text = str(query.get("query_text") or query.get("text") or "")
        if not medco_tc04_helper.validate_original_caller({"text": str(request.get("query_text") or "")}, medco_tc04_profile):
            raise ValueError("medco_tc04_original_caller_refused")
    elif typed_hpa_tc06_assertion:
        native_query_text = str(hpa_tc06_profile[0]["native_projection"]["approved_query"]["query_text"])
    elif typed_sh09_event:
        native_query_text = str(query.get("query_text") or query.get("text") or "")
        if native_query_text != sh09_profile["manifest"]["native_projection"]["approved_query"].get("query_text"):
            raise ValueError("sh09_native_template_text_changed")
    elif typed_tc05_arranger:
        # The original caller passed the closed TC05 source contract before
        # this exact approved Native query is selected.
        native_query_text = str(query.get("query_text") or query.get("text") or "")
    elif typed_ftel20_balance:
        native_query_text = str(query.get("text", "")).strip()
    elif cn06_asset_allowance:
        # The exact original caller question was checked above before this
        # pinned query-template text is passed into Native.
        native_query_text = str(query.get("text", ""))
    elif qt07_pair_mode:
        # Caller wording was checked against the Source-selected scope above;
        # keep the original hash-pinned Native template unchanged.
        native_query_text = str(query.get("text", "")).strip()
    elif qt06_source_role:
        native_query_text = str(request.get("query_text", "")).strip()
        _validate_qt06_source_role_request(
            query,
            manifest_rule=manifest_rule,
            request_text=native_query_text,
            observed_day=observed_day,
        )
    elif code == "QT01" or typed_balance or typed_transaction or code in _PREDICATES_BY_CODE or code in _DERIVED_TYPES_BY_CODE:
        native_query_text = str(query.get("text", ""))
    else:
        native_query_text = str(request.get("query_text", ""))
    if not cn06_asset_allowance and not typed_medco_tc04_assertion and not typed_tc05_arranger:
        query["text"] = native_query_text
    # The annual MSN query is consumed exactly as its hash-pinned template;
    # adding a convenience alias would make the later full-template binding
    # compare against a mutated object. Preserve a query_text field only when
    # the approved template itself declared one.
    if not cn06_asset_allowance and not typed_medco_tc04_assertion and not typed_tc05_arranger and (
        (not typed_annual_total and not qt07_pair_mode and not typed_ftel20_balance)
        or "query_text" in query
    ):
        query["query_text"] = native_query_text
    expected_document_ids = {
        str(item.get("id")) for item in canonical.get("documents", []) if isinstance(item, dict)
    }
    if (
        not query["text"]
        or (
            query.get("ticker") != source_ticker
            and not (typed_tc03_balance and query.get("ticker") == "")
            and not (typed_tc08_assertion and query.get("ticker") == "HPG")
            and not (typed_tc07_assertion and query.get("ticker") == "MML")
            and not (typed_medco_tc04_assertion and query.get("ticker") == "")
            and not (typed_hpa_tc06_assertion and query.get("ticker") == "")
            and not (typed_sh09_event and query.get("ticker") == "")
            and not (typed_tc05_arranger and query.get("ticker") == "MSN")
            and not (typed_vsh8_balance and query.get("ticker") == "")
        )
        or (query.get("document_id") not in expected_document_ids and not qt07_pair_mode)
        or (
            query.get("operation") != "lookup"
            and not (typed_annual_total and query.get("operation") == "period_total")
            and not (code == "SH01" and source_table_operation in {"count", "list"}
                     and query.get("operation") == source_table_operation)
        )
        or (
            query.get("fetch_all") is not False
            and not (code == "SH01" and source_table_operation == "list" and query.get("fetch_all") is True)
        )
    ):
        raise ValueError("query_template_binding_invalid")
    if typed_tc03_balance:
        from ai_chat.infrastructure.tc03_debt_holding_chat_contract import validate_original_caller

        if (
            query != tc03_profile["manifest"]["approved_native_query"]
            or not validate_original_caller({"text": native_query_text}, tc03_profile)
        ):
            raise ValueError("tc03_query_template_binding_invalid")
    elif typed_tc08_assertion:
        from ai_chat.infrastructure.tc08_distribution_agency_chat_contract import validate_original_caller

        if (
            query != tc08_profile["manifest"]["approved_native_query"]
            or not validate_original_caller({"text": str(request.get("query_text") or "")}, tc08_profile)
            or _sha(canonical_raw) != str(manifest_rule.get("canonical_sha256") or "").lower()
        ):
            raise ValueError("tc08_query_template_binding_invalid")
    elif typed_tc07_assertion:
        if (
            query != tc07_profile["manifest"]["approved_native_query"]
            or query != manifest.get("queries", [{}])[0]
            or query.get("business_code") != "TC07"
            or query.get("record_type") != "assertion"
            or query.get("predicate") != "UNDERWRITES_ISSUANCE"
            or query.get("ticker") != "MML"
            or query.get("document_id") != tc07_profile["manifest"]["source_projection"]["source_document_id"]
            or query.get("as_of") not in (None, "")
            or query.get("observed_as_of") not in (None, "")
            or query.get("operation") != "lookup"
            or query.get("fetch_all") is not False
            or observed_day
        ):
            raise ValueError("tc07_query_template_binding_invalid")
    elif typed_hpa_tc06_assertion:
        approved_query = hpa_tc06_profile[0]["native_projection"]["approved_query"]
        if (
            query != approved_query
            or query != manifest.get("queries", [None])[0]
            or query.get("business_code") != "TC06"
            or query.get("record_type") != "assertion"
            or query.get("predicate") != approved_query.get("predicate")
            or query.get("direction") != "forward"
            or query.get("ticker") != ""
            or query.get("document_id") != hpa_tc06_profile[0].get("source_projection", {}).get("source_document_id")
            or query.get("as_of") not in (None, "")
            or query.get("observed_as_of") not in (None, "")
            or query.get("operation") != "lookup"
            or query.get("fetch_all") is not False
            or observed_day
            or native_query_text != approved_query.get("query_text")
        ):
            raise ValueError("hpa_tc06_query_template_binding_invalid")
    elif typed_ftel20_balance:
        if (
            query != ftel20_unit.query
            or query != manifest.get("queries", [{}])[0]
            or query.get("record_type") != "balance"
            or query.get("business_code") != code
            or query.get("balance_type") != manifest_rule.get("balance_type")
            or query.get("ticker") != manifest_rule.get("ticker")
            or query.get("operation") != "lookup"
            or query.get("fetch_all") is not False
            or query.get("counterparty_scope") != "unresolved"
            or manifest_rule.get("query_join_eligibility") != "not_eligible_unresolved"
            or not isinstance(manifest.get("selected_balance_contract"), dict)
            or manifest["selected_balance_contract"].get("record_id") not in manifest_rule.get("selected_record_ids", ())
            or manifest["selected_balance_contract"].get("query_join_eligibility") != "not_eligible_unresolved"
            or query.get("as_of") != observed_day
            or request.get("operation", "lookup") != "lookup"
            or request.get("fetch_all", False) is not False
        ):
            raise ValueError("ftel20_query_template_binding_invalid")
    elif typed_policy_assertion:
        _validate_ts05_assertion_query(
            query, manifest=manifest, canonical=canonical, manifest_rule=manifest_rule,
            request_text=native_query_text, observed_day=observed_day,
        )
    elif cn06_asset_allowance:
        from ai_chat.infrastructure.cn06_asset_allowance_chat_contract import validate_caller_query

        pinned_queries = manifest.get("queries")
        if (
            cn06_packet is None
            or not isinstance(pinned_queries, list)
            or len(pinned_queries) != 1
            or query != pinned_queries[0]
            or query != cn06_packet.manifest.get("queries", [{}])[0]
            or observed_day != str(query.get("as_of") or "")
        ):
            raise ValueError("cn06_query_template_binding_invalid")
        validate_caller_query(manifest, query, canonical)
    elif typed_annual_total:
        if (
            query != manifest.get("queries", [{}])[0]
            or query.get("record_type") != "transaction"
            or query.get("ticker") != "MSN"
            or query.get("operation") not in {"lookup", "period_total"}
            or query.get("fetch_all") is not False
            or query.get("as_of") not in (None, "")
            or query.get("observed_as_of") not in (None, "")
        ):
            raise ValueError("query_template_binding_invalid")
    elif typed_tc03_balance:
        if (
            query != manifest.get("queries", [{}])[0]
            or query != tc03_profile["manifest"]["approved_native_query"]
            or observed_day != str(query.get("as_of") or "")
            or query.get("ticker") != ""
            or query.get("record_type") != "balance"
            or query.get("balance_type") != "debt_instrument_holding"
            or query.get("operation") != "lookup"
            or query.get("fetch_all") is not False
        ):
            raise ValueError("tc03_query_template_binding_invalid")
    elif typed_medco_tc04_assertion:
        approved_query = medco_tc04_profile["manifest"]["approved_native_query"]
        pinned_queries = manifest.get("queries")
        if (
            not isinstance(pinned_queries, list)
            or len(pinned_queries) != 1
            or query != pinned_queries[0]
            or query != approved_query
            or query.get("business_code") != "TC04"
            or query.get("record_type") != "assertion"
            or query.get("predicate") != "GUARANTEES_OBLIGATION"
            or query.get("direction") != "forward"
            or query.get("ticker") != ""
            or query.get("document_id") != medco_tc04_profile["manifest"]["source_projection"]["source_document_id"]
            or query.get("as_of") not in (None, "")
            or query.get("observed_as_of") not in (None, "")
            or observed_day
            or query.get("operation") != "lookup"
            or query.get("fetch_all") is not False
            or not medco_tc04_helper.validate_original_caller(
                {"text": str(request.get("query_text") or "")}, medco_tc04_profile,
            )
        ):
            raise ValueError("medco_tc04_query_template_binding_invalid")
    elif typed_sh09_event:
        approved_query = sh09_profile["manifest"]["native_projection"]["approved_query"]
        if (
            query != approved_query
            or query != manifest.get("approved_native_query")
            or query != manifest.get("queries", [{}])[0]
            or query.get("business_code") != "SH09"
            or query.get("record_type") != "event"
            or query.get("event_type") != "equity_acquisition"
            or query.get("ticker") != ""
            or query.get("document_id") != sh09_profile["manifest"]["source_projection"]["source_document_id"]
            or query.get("source_observation_mode") != "source_disclosed_named_completed_acquisition_event"
            or query.get("as_of") not in (None, "")
            or query.get("observed_as_of") not in (None, "")
            or query.get("operation") != "lookup"
            or query.get("fetch_all") is not False
            or observed_day
            or not sh09_adapter.validate_original_request({"text": str(request.get("query_text") or "")}, prior_context={})
        ):
            raise ValueError("sh09_query_template_binding_invalid")
    elif typed_tc05_arranger:
        approved_query = tc05_chat_profile[0].get("queries", [None])[0]
        if (
            not isinstance(approved_query, dict)
            or query != approved_query
            or query.get("business_code") != "TC05"
            or query.get("record_type") != "assertion"
            or query.get("predicate") != "ARRANGES_FINANCING"
            or query.get("direction") != "forward"
            or query.get("ticker") != "MSN"
            or query.get("document_id") != tc05_chat_profile[0].get("source_projection", {}).get("source_document_id")
            or query.get("as_of") not in (None, "")
            or query.get("observed_as_of") not in (None, "")
            or observed_day
            or query.get("operation") != "lookup"
            or query.get("fetch_all") is not False
            or not tc05_helper.validate_http_payload({"text": str(request.get("query_text") or ""), "ticker": request.get("ticker")})
        ):
            raise ValueError("tc05_query_template_binding_invalid")
    elif typed_balance:
        if cn04_unnamed_group_balance:
            expected_cn04_query = dict(manifest.get("queries", [{}])[0])
            expected_cn04_query["query_text"] = str(expected_cn04_query.get("text") or "")
            if (
                query != expected_cn04_query
                or query.get("observed_as_of") not in (None, "")
                or query.get("business_code") != "CN04"
                or query.get("as_of") != observed_day
                or query.get("record_type") != "balance"
                or query.get("balance_type") not in _CN04_BALANCE_TYPES
                or query.get("maturity_bucket") not in _CN04_MATURITY_BUCKETS
            ):
                raise ValueError("cn04_query_template_binding_invalid")
        elif (
            query.get("observed_as_of") not in (None, "")
            or query.get("as_of") != observed_day
            or query.get("record_type") != "balance"
            or query.get("predicate_or_record_type") != "balance"
            or query.get("balance_type") != _BALANCE_TYPES_BY_CODE[code]
        ):
            raise ValueError("query_template_binding_invalid")
    elif typed_vsh8_balance:
        approved_vsh8_query = vsh8_profile[0]["queries"][0]
        if (
            query != approved_vsh8_query
            or query.get("business_code") != "TC01"
            or query.get("record_type") != "balance"
            or query.get("predicate_or_record_type") != "balance"
            or query.get("balance_type") != "loan_payable"
            or query.get("as_of") != observed_day
            or query.get("ticker") != ""
            or query.get("operation") != "lookup"
            or query.get("fetch_all") is not False
        ):
            raise ValueError("vsh8_query_template_binding_invalid")
    elif typed_transaction:
        if (
            query.get("observed_as_of") not in (None, "")
            or query.get("as_of") != observed_day
            or query.get("record_type") != "transaction"
            or query.get("predicate_or_record_type") != _TRANSACTION_TYPES_BY_CODE[code]
            or query.get("transaction_type") != _TRANSACTION_TYPES_BY_CODE[code]
        ):
            raise ValueError("query_template_binding_invalid")
    elif qt07_pair_mode:
        from ai_chat.infrastructure.qt07_pair_chat_contract import query_matches_source_pair

        if (
            query != manifest.get("queries", [{}])[0]
            or not query_matches_source_pair(query, manifest, manifest_rule)
            or observed_day
            or query.get("ticker") is not None
            or query.get("source_document_ids") != list(qt07_details["doc_ids"])
        ):
            raise ValueError("qt07_query_template_binding_invalid")
    elif code in _DERIVED_TYPES_BY_CODE:
        if not _valid_derived_query_template(
            query, observed_day=observed_day, rule_id=_DERIVED_TYPES_BY_CODE[code],
        ):
            raise ValueError("query_template_binding_invalid")
        if code == _PT01_CODE and not _valid_pt01_common_control_template(
            manifest, query, manifest_raw=manifest_raw,
        ):
            raise ValueError("pt01_common_control_template_invalid")
    elif code in _PREDICATES_BY_CODE:
        expected_day = str(query.get("observed_as_of") or "")
        if expected_day:
            if observed_day != expected_day or query.get("as_of") not in (None, ""):
                raise ValueError("query_template_binding_invalid")
        elif code == "SH04":
            # SH04's pinned template uses ``as_of`` for its source-observed
            # chart date. Bind that exact day as the query selector without
            # projecting it into the Native claim's period/validity fields.
            if (
                not observed_day
                or query.get("as_of") != observed_day
                or query.get("observed_as_of") not in (None, "")
            ):
                raise ValueError("query_template_binding_invalid")
        elif code in {"QT03", "QT04"}:
            if observed_day or query.get("as_of") not in (None, ""):
                raise ValueError("query_template_binding_invalid")
        elif observed_day or query.get("as_of"):
            raise ValueError("query_template_binding_invalid")
        if query.get("predicate") != _PREDICATES_BY_CODE[code]:
            raise ValueError("query_template_binding_invalid")
    else:
        raise ValueError("query_template_binding_invalid")

    config = {
            "schema": "qt-direct-integrated-config/1",
            "revision": "b35",
            "run_id": f"g2-ui-{code.lower()}-read-only",
            "snapshot_at": str(snapshot.get("review_snapshot_at", "")),
            # Preserve the manifest's exact declaration in receipts/config;
            # only the import below uses the worker-owned relocated path.
            "entrypoint_pin": {"path": entry_declared_path, "sha256": entry_sha},
            "components": {
                name: {"path": item["path"], "sha256": item["expected_sha256"]}
                for name, item in component_config.items()
            },
            "queries": [query],
            "review_bundle": {
                **bundle_data,
                "_bundle_root": str(bundle_root),
            },
            "review_export_sha256": str(snapshot.get("review_export_sha256", "")).lower(),
            "review_evidence_snapshot_path": str(external_path),
            "review_evidence_snapshot_sha256": external_sha,
        }

    _set_worker_failure_phase("entrypoint_runtime")
    module = _load_entrypoint(entry_path)
    _set_worker_failure_phase("component_runtime")
    resolved_components = module._resolve_component_config(config, None)
    module._verify_components(resolved_components)
    bundle, bundle_root, bundle_digest = module._load_review_bundle(config["review_bundle"], config_base=None)
    if bundle is None or bundle_root is None or bundle_digest != config["review_export_sha256"]:
        raise ValueError("review_export_digest_mismatch")
    module._verify_external_evidence_snapshot(config, config_base=None, canonical=canonical)
    runtime_queries = module._b29_runtime_queries([query], canonical)
    if len(runtime_queries) != 1:
        raise ValueError("native_query_scope_invalid")
    native_query = runtime_queries[0]
    document_id = str(native_query.get("document_id", ""))
    canonical_document_ids = {
        str(item.get("id")) for item in canonical.get("documents", []) if isinstance(item, dict)
    }
    if qt07_pair_mode:
        if (
            document_id
            or native_query.get("source_document_ids") != list(qt07_details["doc_ids"])
            or canonical_document_ids != set(qt07_details["doc_ids"])
        ):
            raise ValueError("qt07_native_document_scope_invalid")
        scoped = canonical
    if typed_vsh8_balance:
        if not _is_exact_single_document_source_packet(canonical, canonical, document_id):
            raise ValueError("vsh8_single_document_scope_mismatch")
        # The ordinary review binds this exact one-document packet. Preserve
        # its document and context records after proving the selected scope.
        scoped = canonical
    elif document_id not in canonical_document_ids:
        raise ValueError("native_document_scope_invalid")
    else:
        scoped = module._scope_canonical(canonical, document_id)
    if code == "SH01" and source_table_operation in {"count", "list"}:
        if not _is_exact_single_document_source_packet(canonical, scoped, document_id):
            raise ValueError("sh01_single_document_scope_mismatch")
        # The pinned Source proof hashes this exact full one-document packet.
        # Keep it intact after proving every scoped record and observation binds.
        scoped = canonical
    if typed_tc03_balance:
        if not _is_exact_single_document_source_packet(canonical, scoped, document_id):
            raise ValueError("tc03_single_document_scope_mismatch")
        # The ordinary review is bound to this full one-document canonical.
        # Retain these exact proof bytes after checking scoped membership.
        scoped = canonical
    if typed_tc08_assertion:
        if not _is_exact_single_document_source_packet(canonical, scoped, document_id):
            raise ValueError("tc08_single_document_scope_mismatch")
        # The accepted TC08 answer and HTML citations bind the full original
        # Source document packet, including its context-only evidence rows.
        scoped = canonical
    if typed_tc07_assertion:
        if not _is_exact_single_document_source_packet(canonical, scoped, document_id):
            raise ValueError("tc07_single_document_scope_mismatch")
        tc07_native_scope_sha256 = module._record_json_hash(scoped)
        # Preserve all reviewed Source evidence after proving the selected
        # document scope; date-only notice context remains non-temporal.
        scoped = canonical
    hpa_tc06_native_scope_sha256 = None
    if typed_hpa_tc06_assertion:
        if not _is_exact_single_document_source_packet(canonical, scoped, document_id):
            raise ValueError("hpa_tc06_single_document_scope_mismatch")
        hpa_tc06_native_scope_sha256 = module._record_json_hash(scoped)
        scoped = canonical
    if typed_sh09_event:
        if not _is_exact_single_document_source_packet(canonical, scoped, document_id):
            raise ValueError("sh09_single_document_scope_mismatch")
        sh09_data_helper._validate_source(canonical, sh09_profile)
        scoped = canonical
    trace: dict[str, Any] = {}
    _set_worker_failure_phase("review_admission")
    if typed_balance or typed_tc03_balance or typed_tc07_assertion or typed_tc08_assertion or typed_medco_tc04_assertion or typed_sh09_event or typed_tc05_arranger or typed_ftel20_balance or typed_vsh8_balance or typed_transaction or typed_annual_total or typed_visual_equity or typed_policy_assertion or typed_hpa_tc06_assertion or cn06_asset_allowance or code == _PT01_CODE or qt07_pair_mode:
        if code == "TC01" and not typed_annual_total:
            module._validate_tc01_query(runtime_queries[0], index=0)
        elif typed_ftel20_balance:
            if runtime_queries != [ftel20_unit.query]:
                raise ValueError("ftel20_native_query_scope_invalid")
        elif typed_tc03_balance:
            if runtime_queries != [tc03_profile["manifest"]["approved_native_query"]]:
                raise ValueError("tc03_native_query_scope_invalid")
            module._validate_tc03_query(runtime_queries[0], index=0)
        elif typed_tc08_assertion:
            if runtime_queries != [tc08_profile["manifest"]["approved_native_query"]]:
                raise ValueError("tc08_native_query_scope_invalid")
            module._validate_tc05_08_query(runtime_queries[0], index=0)
        elif typed_tc07_assertion:
            if runtime_queries != [tc07_profile["manifest"]["approved_native_query"]]:
                raise ValueError("tc07_native_query_scope_invalid")
            module._validate_tc05_08_query(runtime_queries[0], index=0)
        elif typed_hpa_tc06_assertion:
            if runtime_queries != [hpa_tc06_profile[0]["native_projection"]["approved_query"]]:
                raise ValueError("hpa_tc06_native_query_scope_invalid")
            module._validate_tc05_08_query(runtime_queries[0], index=0)
        elif typed_medco_tc04_assertion:
            if runtime_queries != [medco_tc04_profile["manifest"]["approved_native_query"]]:
                raise ValueError("medco_tc04_native_query_scope_invalid")
            module._validate_tc04_09_query(runtime_queries[0], index=0)
        elif typed_sh09_event:
            if runtime_queries != [sh09_profile["manifest"]["native_projection"]["approved_query"]]:
                raise ValueError("sh09_native_query_scope_invalid")
            module._validate_sh09_query(runtime_queries[0], index=0)
        elif typed_tc05_arranger:
            if runtime_queries != [tc05_chat_profile[0]["queries"][0]]:
                raise ValueError("tc05_native_query_scope_invalid")
            module._validate_tc05_08_query(runtime_queries[0], index=0)
        elif code in {"CN01", "CN03"}:
            module._validate_cn_query(runtime_queries[0], index=0)
        elif typed_annual_total and code == "TC01":
            module._validate_tc01_query(runtime_queries[0], index=0)
        elif typed_annual_total and code == "CN05":
            module._validate_cn_query(runtime_queries[0], index=0)
        elif code == "TC10":
            module._validate_tc10_query(runtime_queries[0], index=0)
        elif typed_visual_equity:
            module._validate_sh04_query(runtime_queries[0], index=0)
        elif typed_policy_assertion:
            module._validate_ts05_assertion_query(runtime_queries[0], index=0)
        elif cn06_asset_allowance:
            module._validate_cn06_query(runtime_queries[0], index=0)
        elif qt07_pair_mode:
            module._validate_qt07_pair_query(runtime_queries[0], index=0)
        admission_queries = runtime_queries
        if typed_ftel20_balance:
            producer_queries = producer_config.get("queries") if isinstance(producer_config, dict) else None
            if (
                not isinstance(producer_queries, list)
                or not producer_queries
                or any(not isinstance(item, dict) for item in producer_queries)
            ):
                raise ValueError("ftel20_review_query_scope_invalid")
            expected_review_queries = []
            for entry in ftel20_packet.index.get("units", ()):
                if not isinstance(entry, dict):
                    continue
                entry_rule = entry.get("rule")
                if not isinstance(entry_rule, dict) or entry_rule.get("business_code") != code:
                    continue
                approved_unit = ftel20_helper.resolve_exact_caller(
                    ftel20_packet,
                    str(entry.get("caller_question") or ""),
                    requested_tickers=("FOX",),
                )
                expected_review_queries.append(approved_unit.query)
            json_query_key = lambda item: json.dumps(
                item, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
            )
            if (
                len(producer_queries) != len(expected_review_queries)
                or len(set(json_query_key(item) for item in producer_queries)) != len(producer_queries)
                or sorted(json_query_key(item) for item in producer_queries)
                != sorted(json_query_key(item) for item in expected_review_queries)
                or runtime_queries != [ftel20_unit.query]
                or len(runtime_queries) != 1
                or producer_queries.count(runtime_queries[0]) != 1
            ):
                raise ValueError("ftel20_review_query_scope_invalid")
            # The review export covers the complete source-selected CN01/CN03
            # release; Native execution remains the single caller-selected row.
            admission_queries = producer_queries
        if code == _PT01_CODE:
            if len(runtime_queries) != 1:
                raise ValueError("pt01_native_query_scope_invalid")
            pt01_query = runtime_queries[0]
            document_id = str(pt01_query.get("document_id") or "")
            document = next((
                item for item in canonical.get("documents", []) or ()
                if isinstance(item, dict) and str(item.get("id") or "") == document_id
            ), None)
            if document is None or not document_id:
                raise ValueError("pt01_native_document_scope_invalid")
            # The accepted release reviews every source PT01 row.  Include its
            # internal scope selector for admission, while Native execution
            # below still receives only the caller's one exact named pair.
            release_scope_query = {
                "name": "pt01_native_release_review_scope",
                "ticker": str(document.get("ticker") or ""),
                "document_id": document_id,
                "business_code": _PT01_CODE,
                "record_type": "derived_result",
                "text": "Validate actual PT01 source-document result membership.",
                "operation": "lookup",
                "fetch_all": False,
                "_b32_review_scope": True,
            }
            admission_queries = [release_scope_query, *runtime_queries]
        if qt07_pair_mode:
            qt07_source_chunks = module._read_input_chunks(qt07_source_payload)
            admission, binding = module._admit_typed_review_qt07(
                canonical=scoped,
                bundle=bundle,
                bundle_root=bundle_root,
                component_config=resolved_components,
                queries=admission_queries,
                source_chunks=qt07_source_chunks,
            )
        else:
            admission, binding, _typed_binding = module._admit_typed_review(
                canonical=scoped,
                bundle=bundle,
                bundle_root=bundle_root,
                component_config=resolved_components,
                queries=admission_queries,
            )
    else:
        admission, binding = module._admit_review(
            canonical=scoped,
            bundle=bundle,
            bundle_root=bundle_root,
            component_config=resolved_components,
            queries=runtime_queries,
        )
        module._validate_qt_native_subject_selectors(queries=runtime_queries, binding=binding)
    tc03_native_scope_sha256 = None
    if typed_tc03_balance:
        # Keep the full canonical input below; this digest matches the pinned
        # Native CLI's one-document scope projection.
        tc03_native_scope_sha256 = _tc03_native_canonical_scope_sha256(
            module, canonical, tc03_profile,
        )
    tc08_native_scope_sha256 = None
    if typed_tc08_assertion:
        # The accepted Native answer hashes its document-scoped projection,
        # while the worker retains and validates the complete Source packet.
        tc08_native_scope_sha256 = _tc08_native_canonical_scope_sha256(
            module, canonical, tc08_profile,
        )
    sh09_native_scope_sha256 = None
    if typed_sh09_event:
        sh09_document_id = str(sh09_profile["manifest"]["source_projection"]["source_document_id"])
        sh09_native_scope_sha256 = module._record_json_hash(module._scope_canonical(canonical, sh09_document_id))
    vsh8_native_scope_sha256 = None
    if typed_vsh8_balance:
        vsh8_document_id = str(vsh8_profile[0]["source_projection"]["source_document_id"])
        vsh8_native_scope_sha256 = module._record_json_hash(
            module._scope_canonical(canonical, vsh8_document_id)
        )
    _set_worker_failure_phase("native_execution")
    native_result = module._run_native_answers(
        canonical=canonical,
        binding=binding,
        queries=runtime_queries,
        component_config=resolved_components,
        access_policy_key=str(admission.get("access_policy_key", "")),
        trace=trace,
        canonical_scope_sha256=(
            hpa_tc06_native_scope_sha256 if typed_hpa_tc06_assertion
            else vsh8_native_scope_sha256 if typed_vsh8_balance
            else tc03_native_scope_sha256 if typed_tc03_balance
            else tc08_native_scope_sha256 if typed_tc08_assertion
            else sh09_native_scope_sha256 if typed_sh09_event
            else tc07_native_scope_sha256 if typed_tc07_assertion
            else module._record_json_hash(scoped)
        ),
        review_bundle=bundle,
        bundle_root=bundle_root,
    )
    answer_entries = native_result.get("answers") or {}
    if len(answer_entries) != 1:
        raise ValueError("native_answer_scope_invalid")
    if code == "TS04":
        from ai_chat.infrastructure.g2_ui_ts04_snapshot_adapter import adapt_native_answer

        query_name = next(iter(answer_entries))
        native_entry = answer_entries[query_name]
        if not _ts04_native_assertion_selection_matches(native_entry, ts04_target_rows):
            raise ValueError("ts04_native_target_selection_mismatch")
        storage_document = request.get("storage_document")
        if not isinstance(storage_document, dict):
            raise ValueError("ts04_storage_document_binding_missing")
        if not isinstance(native_result.get("binding"), dict):
            raise ValueError("ts04_native_binding_missing")
        adapted = adapt_native_answer(
            manifest_raw=manifest_raw,
            manifest_filename=str(manifest_source.get("filename") or ""),
            canonical_raw=canonical_raw,
            snapshot=snapshot,
            db_document=storage_document,
            native_output=native_result,
            request=ts04_request,
            query_name=query_name,
            admission_status="ADMITTED",
        )
        return {
            "status": "PASS",
            "business_code": code,
            "observed_as_of": None,
            "canonical_sha256": _sha(canonical_raw),
            "review_bundle_sha256": _sha(bundle_raw),
            "review_export_sha256": bundle_digest,
            "external_evidence_sha256": str(external["sha256"]).lower(),
            "entrypoint_sha256": str(entry["sha256"]).lower(),
            "component_hashes": {name: item["expected_sha256"] for name, item in component_config.items()},
            "admission": admission,
            "trace": trace,
            "native_repository": native_result.get("repository"),
            "native_database_used": native_result.get("database_used"),
            "native_query_text": native_query_text,
            "answer": adapted,
        }
    answer_entry = next(iter(answer_entries.values()))
    answer_data = answer_entry.get("answer") if isinstance(answer_entry, dict) else None
    if not isinstance(answer_data, dict):
        raise ValueError("native_answer_invalid")
    _set_worker_failure_phase("answer_binding")
    tc03_native_packet = None
    tc05_native_packet = None
    hpa_tc06_native_packet = None
    if typed_tc03_balance:
        try:
            # The accepted Native contract is defined at its JSON boundary.
            # Normalize only tuple/list transport representation before the
            # closed whole-packet and citation validation.
            tc03_native_packet = _tc03_json_transport_native_result(native_result)
            if not isinstance(tc03_native_packet, dict):
                raise ValueError("native_packet_not_object")
            answer_data = tc03_helper.validate_native_packet(
                canonical, tc03_native_packet, tc03_profile,
            )
        except Exception as exc:
            raise ValueError("tc03_native_answer_source_binding_invalid") from exc
        if (
            tc03_native_packet.get("status") != "PASS"
            or tc03_native_packet.get("canonical_record_ids")
            != [tc03_profile["manifest"]["source_projection"]["selected_child_balance_id"]]
        ):
            raise ValueError("tc03_native_answer_scope_invalid")
    tc08_native_packet = None
    if typed_tc08_assertion:
        try:
            tc08_native_packet = _tc03_json_transport_native_result(native_result)
            if not isinstance(tc08_native_packet, dict):
                raise ValueError("native_packet_not_object")
            answer_data = tc08_helper.validate_native_packet(
                canonical, tc08_native_packet, tc08_profile,
            )
        except Exception as exc:
            raise ValueError("tc08_native_answer_source_binding_invalid") from exc
        if (
            tc08_native_packet.get("status") != "PASS"
            or tc08_native_packet.get("canonical_record_ids")
            != [tc08_profile["manifest"]["source_projection"]["selected_assertion_id"]]
            or tc08_native_packet.get("observed_as_of") is not None
        ):
            raise ValueError("tc08_native_answer_scope_invalid")
    tc07_native_packet = None
    if typed_tc07_assertion:
        try:
            tc07_native_packet = _tc03_json_transport_native_result(native_result)
            if not isinstance(tc07_native_packet, dict):
                raise ValueError("native_packet_not_object")
            answer_data = tc07_helper.validate_native_packet(
                canonical, tc07_native_packet, tc07_profile,
            )
        except Exception as exc:
            raise ValueError("tc07_native_answer_source_binding_invalid") from exc
        if (
            tc07_native_packet.get("status") != "PASS"
            or tc07_native_packet.get("canonical_record_ids")
            != [str(value) for value in tc07_profile["manifest"]["source_projection"]["selected_assertion_ids"]]
            or tc07_native_packet.get("observed_as_of") is not None
            or tc07_native_packet.get("source_observed_as_of") is not None
            or tc07_native_packet.get("source_known_as_of") is not None
            or tc07_native_packet.get("source_publication_at") is not None
            or tc07_native_packet.get("valid_from") is not None
            or tc07_native_packet.get("valid_to") is not None
        ):
            raise ValueError("tc07_native_answer_scope_invalid")
    sh09_native_packet = None
    if typed_sh09_event:
        try:
            sh09_native_packet = _tc03_json_transport_native_result(native_result)
            if not isinstance(sh09_native_packet, dict):
                raise ValueError("native_packet_not_object")
            _sh09_expected_native = sh09_profile["artifacts"].get("native_answers")
            if sh09_native_packet != _sh09_expected_native:
                raise ValueError("native_packet_not_exactly_accepted")
            answer_data = sh09_data_helper._validate_native(canonical, sh09_native_packet, sh09_profile)
        except Exception as exc:
            raise ValueError("sh09_native_answer_source_binding_invalid") from exc
        if (
            sh09_native_packet.get("status") != "PASS"
            or sh09_native_packet.get("canonical_record_ids") != list(sh09_profile["root_lock"].get("selected_canonical_record_ids") or ())
            or sh09_native_packet.get("observed_as_of") is not None
            or sh09_native_packet.get("source_known_as_of") is not None
            or sh09_native_packet.get("source_publication_at") is not None
            or sh09_native_packet.get("valid_from") is not None
            or sh09_native_packet.get("valid_to") is not None
            or sh09_native_packet.get("source_authority_status") != "NOT_VERIFIED"
            or sh09_native_packet.get("factual_authority_verified") is not False
            or sh09_native_packet.get("human_direct_fact_approval") is not False
            or sh09_native_packet.get("coverage_status") != "partial"
            or sh09_native_packet.get("complete_source_coverage") is not False
        ):
            raise ValueError("sh09_native_answer_scope_invalid")
    medco_tc04_native_packet = None
    if typed_medco_tc04_assertion:
        try:
            medco_tc04_native_packet = _tc03_json_transport_native_result(native_result)
            if not isinstance(medco_tc04_native_packet, dict):
                raise ValueError("native_packet_not_object")
            answer_data = medco_tc04_helper.validate_native_packet(
                canonical, medco_tc04_native_packet, medco_tc04_profile,
            )
        except Exception as exc:
            raise ValueError("medco_tc04_native_answer_source_binding_invalid") from exc
        if (
            medco_tc04_native_packet.get("status") != "PASS"
            or medco_tc04_native_packet.get("canonical_record_ids")
            != [medco_tc04_profile["manifest"]["source_projection"]["selected_assertion_id"]]
            or medco_tc04_native_packet.get("observed_as_of") is not None
            or medco_tc04_native_packet.get("source_observed_as_of") != "2025-07-04"
            or medco_tc04_native_packet.get("source_known_as_of") is not None
            or medco_tc04_native_packet.get("source_publication_at") is not None
            or medco_tc04_native_packet.get("valid_from") is not None
            or medco_tc04_native_packet.get("valid_to") is not None
            or not isinstance(answer_data.get("claims"), list)
            or len(answer_data["claims"]) != 1
            or answer_data["claims"][0].get("amounts") != []
        ):
            raise ValueError("medco_tc04_native_answer_scope_invalid")
    elif typed_hpa_tc06_assertion:
        try:
            hpa_tc06_native_packet = _tc03_json_transport_native_result(native_result)
            if not isinstance(hpa_tc06_native_packet, dict):
                raise ValueError("native_packet_not_object")
            _hpa_validation = hpa_tc06_helper._data_helper().validate_candidate(
                {"text": str(request.get("original_caller_text") or ""), "ticker": None},
                canonical,
                hpa_tc06_native_packet,
                hpa_tc06_profile[3],
            )
            if _hpa_validation.get("status") != "DATA_HELPER_CANDIDATE_VALIDATED":
                raise ValueError("hpa_data_helper_candidate_not_validated")
            answer_data = _hpa_validation["answer_entry"]["answer"]
        except Exception as exc:
            raise ValueError("hpa_tc06_native_answer_source_binding_invalid") from exc
        if (
            hpa_tc06_native_packet.get("status") != "PASS"
            or hpa_tc06_native_packet.get("canonical_record_ids")
            != list(hpa_tc06_profile[0].get("selected_record_ids") or ())
            or hpa_tc06_native_packet.get("observed_as_of") is not None
            or hpa_tc06_native_packet.get("source_observed_as_of") is not None
            or hpa_tc06_native_packet.get("source_known_as_of") is not None
            or hpa_tc06_native_packet.get("source_publication_at") is not None
            or hpa_tc06_native_packet.get("valid_from") is not None
            or hpa_tc06_native_packet.get("valid_to") is not None
            or hpa_tc06_native_packet.get("source_authority_status") != "NOT_VERIFIED"
            or hpa_tc06_native_packet.get("factual_authority_verified") is not False
            or hpa_tc06_native_packet.get("human_direct_fact_approval") is not False
            or hpa_tc06_native_packet.get("coverage_status") != "partial"
            or hpa_tc06_native_packet.get("complete_source_coverage") is not False
        ):
            raise ValueError("hpa_tc06_native_answer_scope_invalid")
    elif typed_tc05_arranger:
        try:
            tc05_native_full_packet = _tc03_json_transport_native_result(native_result)
            if not isinstance(tc05_native_full_packet, dict) or tc05_native_full_packet.get("status") != "PASS":
                raise ValueError("tc05_native_packet_status_invalid")
            tc05_answers = tc05_native_full_packet.get("answers")
            approved_tc05_query = tc05_chat_profile[0]["queries"][0]
            if not isinstance(tc05_answers, dict) or set(tc05_answers) != {approved_tc05_query["name"]}:
                raise ValueError("tc05_native_answer_set_invalid")
            tc05_entry = tc05_answers[approved_tc05_query["name"]]
            tc05_bound_answer = tc05_entry.get("answer") if isinstance(tc05_entry, dict) else None
            if not isinstance(tc05_bound_answer, dict):
                raise ValueError("tc05_native_answer_invalid")
            # The helper compares the complete Native answer to the separately
            # pinned accepted packet, including all five claims and 25 scoped
            # evidence receipts. It does not authorize factual status.
            tc05_helper.build_answer_from_worker(
                native_answer=tc05_bound_answer,
                text=str(tc05_chat_profile[0]["caller_contract"]["approved_text"]),
                obligation_id="tc05-native-worker-validation",
            )
            answer_data = tc05_bound_answer
            tc05_native_packet = {
                "status": "PASS",
                "answer": answer_data,
                "canonical_record_ids": list(tc05_chat_profile[0].get("selected_record_ids") or ()),
            }
        except Exception as exc:
            raise ValueError("tc05_native_answer_source_binding_invalid") from exc
    elif typed_vsh8_balance:
        try:
            # The accepted Native boundary is JSON. Normalize only its
            # date/list/tuple transport representation before full-packet
            # verification; no facts or fields are discarded.
            vsh8_native_packet = _tc03_json_transport_native_result(native_result)
            if not isinstance(vsh8_native_packet, dict):
                raise ValueError("native_packet_not_object")
            vsh8_contract.validate_native_packet(vsh8_native_packet, profile=vsh8_profile)
        except Exception as exc:
            raise ValueError("vsh8_native_packet_binding_invalid") from exc
        if (
            vsh8_native_packet.get("status") != "PASS"
            or tuple(vsh8_native_packet.get("canonical_record_ids") or ())
            != tuple(vsh8_profile[0]["selected_record_ids"])
        ):
            raise ValueError("vsh8_native_answer_scope_invalid")
        vsh8_query = vsh8_profile[0]["queries"][0]
        vsh8_query_name = str(vsh8_query["name"])
        vsh8_answer_entry = vsh8_native_packet.get("answers", {}).get(vsh8_query_name)
        if not isinstance(vsh8_answer_entry, dict) or vsh8_answer_entry.get("query") != vsh8_query:
            raise ValueError("vsh8_native_query_binding_invalid")
        answer_data = vsh8_answer_entry.get("answer")
        if not isinstance(answer_data, dict):
            raise ValueError("vsh8_native_answer_invalid")
    elif typed_ftel20_balance:
        try:
            # Native can return tuple-backed arrays in-process. The trusted
            # answer pins are canonical JSON, so normalize only through the
            # same JSON transport boundary before strict digest/schema checks.
            answer_data = json.loads(json.dumps(answer_data, ensure_ascii=False, allow_nan=False))
            if not isinstance(answer_data, dict):
                raise ValueError("native_answer_not_object")
            ftel20_helper._verify_native_answer(
                ftel20_packet,
                ftel20_unit,
                answer_data,
                ftel20_unit.query,
            )
        except Exception as exc:
            raise ValueError("ftel20_native_answer_source_binding_invalid") from exc
        if (
            answer_data.get("state") != "full"
            or (answer_data.get("routing_metadata") or {}).get("source_authority_status") != "NOT_VERIFIED"
            or (answer_data.get("routing_metadata") or {}).get("factual_authority_verified") is not False
        ):
            raise ValueError("ftel20_native_authority_scope_invalid")
    elif typed_annual_total:
        answer_data = dict(answer_data)
        answer_data["claims"] = _bind_msn_annual_total_native_claims(
            answer_data, canonical, query, manifest, code=code,
            manifest_rule=manifest_rule,
        )
    elif typed_balance:
        answer_data = dict(answer_data)
        if cn04_unnamed_group_balance:
            from ai_chat.infrastructure.cn04_chat_adapter import bind_cn04_native_answer

            if cn04_projection is None:
                raise ValueError("cn04_projection_missing_before_answer_binding")
            # Native returns immutable tuples for its claim and receipt arrays,
            # while the pinned answer contract is defined over the exact JSON
            # transport shape. Normalize only through strict JSON serialization;
            # this changes container representation, never facts or fields.
            try:
                answer_data = json.loads(json.dumps(
                    answer_data,
                    ensure_ascii=False,
                    allow_nan=False,
                ))
            except (TypeError, ValueError) as exc:
                raise ValueError("cn04_native_answer_transport_invalid") from exc
            try:
                native_contract_raw = Path(__file__).with_name("cn04_native_output_contract003.json").read_bytes()
            except OSError as exc:
                raise ValueError("cn04_native_output_contract_unavailable") from exc
            if not bind_cn04_native_answer(cn04_projection, answer_data, native_contract_raw):
                raise ValueError("cn04_native_answer_binding_invalid")
        else:
            answer_data["claims"] = _bind_typed_balance_native_claims(
                answer_data,
                canonical,
                query,
                manifest,
            )
            # ChatSources reads source excerpts and friendly document context from
            # receipt metadata. Copy only values already bound to this canonical
            # evidence/document; preserve Native source_ref and all IDs verbatim.
            selected_evidence_ids = {
                str(evidence_id)
                for claim in answer_data["claims"]
                for evidence_id in (claim.get("evidence_ids") or [])
                if evidence_id
            }
            evidence_by_id = {
                str(item.get("id")): item
                for item in canonical.get("evidences", [])
                if isinstance(item, dict) and item.get("id")
            }
            document = next(
                item for item in canonical.get("documents", [])
                if isinstance(item, dict) and str(item.get("id") or "") == str(query.get("document_id") or "")
            )
            source_file = str(document.get("source_file") or "")
            safe_source_file = PureWindowsPath(source_file).name or Path(source_file).name
            for receipt in answer_data.get("evidence", []) or []:
                if not isinstance(receipt, dict) or str(receipt.get("evidence_id") or "") not in selected_evidence_ids:
                    continue
                canonical_evidence = evidence_by_id.get(str(receipt.get("evidence_id") or ""))
                if not isinstance(canonical_evidence, dict):
                    raise ValueError("typed_balance_display_evidence_missing")
                metadata = dict(receipt.get("metadata") or {})
                metadata["source_excerpt"] = str(canonical_evidence.get("excerpt_raw") or "")
                if safe_source_file:
                    metadata["source_file"] = safe_source_file
                metadata["ticker"] = str(manifest.get("ticker") or "")
                if document.get("period_end"):
                    metadata["period_end"] = str(document["period_end"])
                physical_start = canonical_evidence.get("physical_page_start")
                physical_end = canonical_evidence.get("physical_page_end")
                if physical_start is None:
                    physical_start = canonical_evidence.get("page_start")
                if physical_end is None:
                    physical_end = canonical_evidence.get("page_end")
                if physical_start is not None:
                    metadata["physical_page_start"] = physical_start
                if physical_end is not None:
                    metadata["physical_page_end"] = physical_end
                page_scheme = canonical_evidence.get("page_number_scheme") or document.get("page_number_scheme")
                if page_scheme:
                    metadata["page_number_scheme"] = str(page_scheme)
                receipt["metadata"] = metadata
    elif typed_transaction:
        answer_data = dict(answer_data)
        answer_data["claims"] = _bind_typed_transaction_native_claims(
            answer_data,
            canonical,
            query,
            manifest,
        )
    elif typed_policy_assertion:
        from ai_chat.infrastructure.ts05_policy_chat_pipeline import native_ts05_policy_assertion_binding

        answer_data = dict(answer_data)
        for collection_key in ("claims", "evidence"):
            collection = answer_data.get(collection_key)
            if isinstance(collection, tuple):
                answer_data[collection_key] = list(collection)
        documents = canonical.get("documents")
        if not isinstance(documents, list) or len(documents) != 1 or not isinstance(documents[0], dict):
            raise ValueError("ts05_native_document_scope_invalid")
        packet = native_ts05_policy_assertion_binding(
            answer_data, canonical, manifest,
            policy_rule=manifest_rule,
            document_id=str(query.get("document_id") or ""),
            source_version_id=str(documents[0].get("source_version_id") or ""),
        )
        answer_data = dict(answer_data)
        answer_data["claims"] = [packet["claim"]]
    elif cn06_asset_allowance:
        from ai_chat.infrastructure.cn06_asset_allowance_chat_contract import validate_worker_native_answer

        if cn06_packet is None:
            raise ValueError("cn06_chat_packet_missing")
        try:
            answer_data = json.loads(json.dumps(answer_data, ensure_ascii=False, allow_nan=False))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("cn06_native_answer_json_transport_invalid") from exc
        if not isinstance(answer_data, dict):
            raise ValueError("cn06_native_answer_json_transport_invalid")
        validate_worker_native_answer(cn06_packet, canonical, answer_data)
    elif code == "QT01":
        answer_data = dict(answer_data)
        answer_data["claims"] = _bind_qt01_native_claims(
            answer_data,
            canonical,
            query,
            manifest_rule["ticker"],
        )
    if source_role_filter:
        raw_claims = answer_data.get("claims") or []
        bound_claims = [
            item for item in raw_claims
            if isinstance(item, dict) and str(item.get("role") or "").strip() == source_role_filter
        ]
        bound_ids = {
            str(evidence_id)
            for item in bound_claims
            for evidence_id in (item.get("evidence_ids") or [])
            if evidence_id
        }
        bound_scopes = {
            str(item.get("source_observation_assertion_id") or item.get("claim_scope") or "")
            for item in bound_claims
        }
        answer_data = dict(answer_data)
        answer_data["claims"] = bound_claims
        bound_evidence = []
        for item in answer_data.get("evidence") or []:
            if not isinstance(item, dict):
                continue
            evidence_id = str(item.get("evidence_id") or "")
            metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
            scope = str(item.get("claim_scope") or metadata.get("relation_id") or "")
            if evidence_id in bound_ids and scope in bound_scopes:
                bound_evidence.append(item)
        answer_data["evidence"] = bound_evidence
        if bound_claims:
            names = [str(item.get("object_name") or item.get("subject") or "").strip() for item in bound_claims]
            names = [name for name in names if name]
            answer_data["text"] = (
                "Ban điều hành của VSH:\n"
                + "\n".join(f"- {name} — {source_role_filter}" for name in names)
                + "\nTheo nguồn tại ngày 31/12/2025; đây là ngày quan sát, không xác lập thời hạn hiệu lực."
            )
        else:
            answer_data["state"] = "partial"
            answer_data["text"] = "Không tìm thấy khẳng định đúng chức danh trong các bản ghi nguồn đã được duyệt tại ngày 31/12/2025."
            answer_data["degradation"] = "source_role_not_matched"
    if code == "QT01":
        answer_data = dict(answer_data)
        assertions_by_id = {
            str(item.get("id")): item
            for item in canonical.get("assertions", [])
            if isinstance(item, dict) and item.get("id")
        }
        bound_claims = []
        for claim in answer_data.get("claims", []):
            if not isinstance(claim, dict) or claim.get("predicate") != "HAS_BOARD_MEMBER":
                continue
            assertion = assertions_by_id.get(str(claim.get("source_observation_assertion_id") or ""))
            if not isinstance(assertion, dict):
                raise ValueError("qt01_native_membership_scope_mismatch")
            temporal = assertion.get("temporal") if isinstance(assertion.get("temporal"), dict) else {}
            field_evidence = assertion.get("field_evidence") if isinstance(assertion.get("field_evidence"), dict) else {}
            temporal_evidence = field_evidence.get("temporal")
            if isinstance(temporal_evidence, str):
                temporal_evidence = [temporal_evidence]
            if not isinstance(temporal_evidence, (list, tuple)):
                temporal_evidence = []
            temporal_evidence = [str(value) for value in temporal_evidence if value]
            assertion_evidence = {str(value) for value in assertion.get("evidence_ids", []) if value}
            observed_day = str(temporal.get("observed_as_of") or "")
            observed_precision = str(temporal.get("observed_as_of_precision") or "")
            has_point_observation = bool(
                observed_day
                and observed_precision == "day"
                and temporal.get("validity_status") == "point_observation"
                and temporal_evidence
                and set(temporal_evidence).issubset(assertion_evidence)
            )
            bound_claim = dict(claim)
            report_period = bound_claim.pop("period", None)
            bound_claim["period"] = None
            if report_period:
                bound_claim["source_report_period"] = report_period
            else:
                bound_claim.pop("source_report_period", None)
            if has_point_observation:
                bound_claim["source_observed_as_of"] = observed_day
                bound_claim["source_observed_as_of_precision"] = observed_precision
                bound_claim["source_observation_evidence_ids"] = temporal_evidence
            else:
                bound_claim.pop("source_observed_as_of", None)
                bound_claim.pop("source_observed_as_of_precision", None)
                bound_claim.pop("source_observation_evidence_ids", None)
            bound_claim["validity_status"] = str(temporal.get("validity_status") or "unknown")
            bound_claim["temporal_validity_known"] = False
            bound_claim["g2_ui_source_table_disclosure"] = True
            bound_claim["members"] = [str(bound_claim.get("object_name"))]
            bound_claims.append(bound_claim)
        answer_data["claims"] = bound_claims
        answer_data["state"] = "partial"
        answer_data["degradation"] = "g2_selected_source_table_only"
    return {
        "status": "PASS",
        "business_code": code,
        "observed_as_of": None if (typed_policy_assertion or qt07_pair_mode or typed_tc07_assertion or typed_tc08_assertion or typed_medco_tc04_assertion or typed_sh09_event or typed_hpa_tc06_assertion) else observed_day,
        "canonical_sha256": _sha(canonical_raw),
        "review_bundle_sha256": _sha(bundle_raw),
        "review_export_sha256": bundle_digest,
        "external_evidence_sha256": str(external["sha256"]).lower(),
        "entrypoint_sha256": str(entry["sha256"]).lower(),
        "component_hashes": {
            name: item["expected_sha256"] for name, item in component_config.items()
        },
        "admission": admission,
        "trace": trace,
        "native_repository": native_result.get("repository"),
        "native_database_used": native_result.get("database_used"),
        "native_query_text": native_query_text,
        "source_role_filter": source_role_filter or None,
        "ftel20_unit_key": ftel20_unit.entry.get("unit_key") if typed_ftel20_balance else None,
        "ftel20_native_answer_verified": bool(typed_ftel20_balance),
        "tc03_native_answer_verified": bool(typed_tc03_balance),
        "tc03_native_packet": tc03_native_packet,
        "tc08_native_answer_verified": bool(typed_tc08_assertion),
        "tc08_native_packet": tc08_native_packet,
        "tc07_native_answer_verified": bool(typed_tc07_assertion),
        "tc07_native_packet": tc07_native_packet,
        "medco_tc04_native_answer_verified": bool(typed_medco_tc04_assertion),
        "medco_tc04_native_packet": medco_tc04_native_packet,
        "hpa_tc06_native_answer_verified": bool(typed_hpa_tc06_assertion),
        "hpa_tc06_native_packet": hpa_tc06_native_packet if typed_hpa_tc06_assertion else None,
        "sh09_native_answer_verified": bool(typed_sh09_event),
        "sh09_native_packet": sh09_native_packet,
        "tc05_native_answer_verified": bool(typed_tc05_arranger),
        "tc05_native_packet": tc05_native_packet if typed_tc05_arranger else None,
        "vsh8_native_answer_verified": bool(typed_vsh8_balance),
        "vsh8_native_packet": vsh8_native_packet if typed_vsh8_balance else None,
        "answer": answer_data,
    }


def run(request: dict[str, Any]) -> dict[str, Any]:
    """Run one worker request with a disposable view of relocated pinned bytes."""
    _set_worker_failure_phase("snapshot_validation")
    with tempfile.TemporaryDirectory(prefix="g2-ui-pinned-runtime-") as temporary_root:
        return _run(request, scratch_root=Path(temporary_root))


def main() -> int:
    if len(sys.argv) != 2:
        print(json.dumps({"status": "ERROR", "code": "request_path_required"}))
        return 2
    _set_worker_failure_phase("request_input")
    try:
        request_raw = Path(sys.argv[1]).read_bytes()
        request = json.loads(request_raw.decode("utf-8"))
        result = run(request)
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
        return 0
    except PermissionError:
        print(json.dumps({
            "status": "ERROR",
            "code": "PermissionError",
            "diagnostic": {"phase": _WORKER_FAILURE_PHASE},
        }, ensure_ascii=False, separators=(",", ":")))
        return 1
    except Exception as exc:
        code = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        print(json.dumps({"status": "ERROR", "code": code}, ensure_ascii=False, separators=(",", ":")))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
