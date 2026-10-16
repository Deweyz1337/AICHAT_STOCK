"""Root-pinned SQLite staging and readback for one tickerless TC03 unit.

TC03 is stored in a technical SQLite partition named ``TC03``. The Source
document, canonical record, claim, and Native query remain tickerless. The
Root authorization permits one pending/inactive envelope; it is not a human
fact approval.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import runpy
from datetime import date
from pathlib import Path, PureWindowsPath
from typing import Any, Mapping
from urllib.parse import urlparse

from django.conf import settings
from django.db import connections


STAGE_AUTH_RELATIVE_PATH = Path(
    "output", "r3_g2_ui_20261007", "full_runtime_enable001",
    "root_tc03_one_sqlite_stage_contract_authorization001.json",
)
STAGE_AUTH_SHA256 = "5785aacabed137c6bf5e60b1d084f8fa42221108b54c9b5b089e3585b48f5eb2"
SNAPSHOT_SCHEMA = "g2-ui-chat-snapshot/v1"
PROFILE_SCHEMA = "tc03-chat-approved-data/1"
PRODUCT_MANIFEST_SCHEMA = "g2-temporary-chat-source-manifest/v1"
PRODUCT_MANIFEST_FILENAME = "candidate_tc03_hgm_debt_holding_chat_manifest001.json"
PRODUCT_MANIFEST_SHA256 = "983ac6b2590b80ee4deed10f297ebe4acd9d1310b1152e4f91d7677285f86c2c"
PRODUCT_PROFILE_SHA256 = "ade6185df0bb15b11b2b12a6903be7681c16561fd1eb621e09dfada804f1cfce"
_PINNED_RUNTIME_ARCHIVE_RELATIVE = Path(
    "output", "r3_g2_acceptance_20261005", "current_chat_new_units_preparation001",
    "pinned_runtime_artifacts001",
)
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")


class TC03StageContractError(ValueError):
    """A TC03 product manifest or SQLite envelope is outside Root's scope."""


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _project_root() -> Path:
    return Path(settings.BASE_DIR).resolve().parent


def _read_authorization() -> tuple[dict[str, Any], str, Path]:
    root = _project_root()
    path = (root / STAGE_AUTH_RELATIVE_PATH).resolve()
    try:
        path.relative_to(root)
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except (ValueError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TC03StageContractError("stage_authorization_unreadable") from exc
    digest = _sha(raw)
    if digest != STAGE_AUTH_SHA256 or not isinstance(value, dict):
        raise TC03StageContractError("stage_authorization_pin_mismatch")
    storage = value.get("storage_partition")
    state = value.get("expected_state")
    if (
        value.get("schema") != "g2-root-one-tickerless-sqlite-stage-contract-authorization/v1"
        or value.get("status") != "AUTHORIZED_SCOPED_IMPLEMENTATION_AND_ONE_PENDING_SQLITE_ENVELOPE_AFTER_ROOT_CANDIDATE_REVIEW"
        or value.get("source_ticker") is not None
        or value.get("native_query_ticker") != ""
        or value.get("source_reporting_scope") != "unknown"
        or value.get("postgresql_write_authorized") is not False
        or value.get("general_schema_or_migration_authorized") is not False
        or value.get("source_native_artifact_change_authorized") is not False
        or value.get("live_importer_and_runtime_apply_require_root_exact_review") is not True
        or value.get("actual_stage_requires_root_candidate_gate") is not True
        or value.get("existing_75_envelopes_must_remain_unchanged") is not True
        or value.get("expected_before_envelopes") != 75
        or value.get("expected_after_envelopes") != 76
        or not isinstance(storage, dict)
        or storage.get("tenant_key") != "public"
        or storage.get("corpus_id") != "g2-bounded-chat-test-20261007"
        or storage.get("storage_partition_ticker") != "TC03"
        or storage.get("report_type") != "g2_test_snapshot_tc03_debt_holding"
        or storage.get("period_end_value") != "2025-12-31"
        or storage.get("period_end_is_semantic") is not False
        or storage.get("consolidated") is not True
        or storage.get("consolidated_is_semantic") is not False
        or storage.get("ticker_is_source_or_entity_identifier") is not False
        or storage.get("version_id") != "g2ui-tc03-d80816f3f2636978e2293d425c5554813e200366"
        or len(str(storage.get("version_id") or "")) > 71
        or not isinstance(state, dict)
        or state.get("lifecycle") != "staged"
        or state.get("mechanical_acceptance") != "pending"
        or state.get("retrieval_acceptance") != "pending"
        or state.get("answer_acceptance") != "pending"
        or state.get("is_active") is not False
        or state.get("published_at") is not None
        or state.get("source_authority_status") != "NOT_VERIFIED"
        or state.get("factual_authority_verified") is not False
        or state.get("human_direct_fact_approval") is not False
        or state.get("complete_source_coverage") is not False
    ):
        raise TC03StageContractError("stage_authorization_scope_invalid")
    return value, digest, path


def _read_json_pin(pin: Mapping[str, Any], label: str) -> tuple[bytes, Any]:
    raw, path = _read_artifact_pin(pin, label)
    if pin.get("format") not in (None, "json"):
        raise TC03StageContractError(f"{label}_format_invalid")
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TC03StageContractError(f"{label}_json_invalid") from exc
    return raw, value


def _read_artifact_pin(pin: Mapping[str, Any], label: str) -> tuple[bytes, Path]:
    if not isinstance(pin, Mapping):
        raise TC03StageContractError(f"{label}_pin_missing")
    declared = str(pin.get("path") or "")
    expected = str(pin.get("sha256") or "").lower()
    if not declared or not _SHA256_RE.fullmatch(expected):
        raise TC03StageContractError(f"{label}_pin_invalid")
    path = Path(declared)
    try:
        raw = path.read_bytes()
    except OSError:
        raw = _read_archived_bytes(declared, expected, label)
    if _sha(raw) != expected:
        # A readable mismatch is never treated as a missing artifact.
        raise TC03StageContractError(f"{label}_sha256_mismatch")
    return raw, path


def _read_archived_bytes(declared_path: str, expected_sha: str, label: str) -> bytes:
    root = _project_root()
    archive_root = (root / _PINNED_RUNTIME_ARCHIVE_RELATIVE).resolve()
    try:
        archive_root.relative_to(root)
    except ValueError as exc:
        raise TC03StageContractError(f"{label}_archive_path_invalid") from exc
    basename = PureWindowsPath(declared_path).name
    if basename in {"", ".", ".."} or "/" in basename or "\\" in basename:
        raise TC03StageContractError(f"{label}_archive_name_invalid")
    digest_dir = (archive_root / expected_sha).resolve()
    try:
        digest_dir.relative_to(archive_root)
    except ValueError as exc:
        raise TC03StageContractError(f"{label}_archive_path_invalid") from exc
    archived = (digest_dir / basename).resolve()
    try:
        archived.relative_to(digest_dir)
    except ValueError as exc:
        raise TC03StageContractError(f"{label}_archive_path_invalid") from exc
    matches = list(digest_dir.glob(basename)) if digest_dir.is_dir() else []
    if len(matches) != 1 or matches[0].resolve() != archived or not archived.is_file():
        raise TC03StageContractError(f"{label}_archive_file_missing_or_ambiguous")
    try:
        raw = archived.read_bytes()
    except OSError as exc:
        raise TC03StageContractError(f"{label}_archive_file_unreadable") from exc
    if _sha(raw) != expected_sha:
        raise TC03StageContractError(f"{label}_archive_sha256_mismatch")
    return raw


def _database_alias_matches_authorization(alias: str, authorization: Mapping[str, Any]) -> bool:
    permitted = str(authorization.get("permitted_database_path") or "")
    if not permitted or str(getattr(settings, "AI_CHAT_G2_UI_TEST_DATABASE_ALIAS", "default")) != alias:
        return False
    try:
        configured = connections[alias].settings_dict
        return (
            configured.get("ENGINE") == "django.db.backends.sqlite3"
            and Path(str(configured.get("NAME") or "")).resolve() == Path(permitted).resolve()
        )
    except (KeyError, OSError, RuntimeError, TypeError, ValueError):
        return False


def _load_pinned_contract(rule: Mapping[str, Any]) -> dict[str, Any]:
    helper_path = Path(__file__).with_name("tc03_debt_holding_chat_contract.py")
    try:
        raw = helper_path.read_bytes()
    except OSError as exc:
        raise TC03StageContractError("tc03_profile_helper_unreadable") from exc
    expected = str(rule.get("chat_data_helper_sha256") or "").lower()
    if expected != "c5edce4bb25b0ce1cc6a0ef8be35aa9361a6c5a9908d877a7a00e7409afbf921" or _sha(raw) != expected:
        raise TC03StageContractError("tc03_profile_helper_pin_mismatch")
    try:
        return runpy.run_path(str(helper_path))
    except (OSError, SyntaxError, ImportError, ValueError) as exc:
        raise TC03StageContractError("tc03_profile_helper_load_failed") from exc


def _load_and_validate_profile(
    authorization: Mapping[str, Any], rule: Mapping[str, Any], product_manifest: Mapping[str, Any]
) -> tuple[dict[str, Any], dict[str, Any], dict[str, bytes], str, Path]:
    auth_pin = authorization.get("manifest")
    if not isinstance(auth_pin, Mapping):
        raise TC03StageContractError("tc03_profile_authorization_pin_missing")
    profile_path = Path(str(auth_pin.get("path") or "")).resolve()
    profile_raw, profile = _read_json_pin(auth_pin, "tc03_profile")
    profile_sha = _sha(profile_raw)
    if profile_sha != PRODUCT_PROFILE_SHA256 or not isinstance(profile, dict) or profile.get("schema") != PROFILE_SCHEMA:
        raise TC03StageContractError("tc03_profile_authorization_mismatch")
    if (
        rule.get("chat_data_manifest_path") != str(profile_path)
        or rule.get("chat_data_manifest_sha256") != profile_sha
        or profile.get("unit_id") != rule.get("unit_key")
        or profile.get("source_authority", {}).get("source_authority_status") != "NOT_VERIFIED"
        or profile.get("source_authority", {}).get("factual_authority_verified") is not False
        or profile.get("source_authority", {}).get("human_direct_fact_approval") is not False
        or profile.get("source_authority", {}).get("complete_source_coverage") is not False
        or profile.get("source_projection", {}).get("source_ticker") is not None
        or profile.get("source_projection", {}).get("reporting_scope") != "unknown"
    ):
        raise TC03StageContractError("tc03_profile_scope_binding_invalid")

    helper = _load_pinned_contract(rule)
    pins = profile.get("artifact_pins")
    if not isinstance(pins, dict):
        raise TC03StageContractError("tc03_profile_artifacts_missing")
    loaded: dict[str, Any] = {}
    artifact_raw: dict[str, bytes] = {}
    for name, pin in pins.items():
        raw, _path = _read_artifact_pin(pin, f"tc03_profile_artifact_{name}")
        artifact_raw[str(name)] = raw
        if pin.get("format") == "raw_bytes":
            loaded[str(name)] = None
        else:
            try:
                loaded[str(name)] = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise TC03StageContractError(f"tc03_profile_artifact_json_invalid:{name}") from exc
    try:
        helper["_validate_formal_links"](profile, loaded)
        canonical = loaded["native_canonical"]
        native_answers = loaded["native_answers"]
        helper["_validate_canonical_projection"](canonical, profile)
        helper["_validate_answer_projection"](canonical, native_answers, profile)
        if helper["_canonical_hash"](canonical) != profile["source_projection"]["canonical_semantic_sha256"]:
            raise TC03StageContractError("tc03_profile_canonical_semantic_sha_mismatch")
        expected_answer = profile["answer_contract"]["normalized_native_packet_sha256"]
        observed_answer = helper["_answer_digest"](
            native_answers,
            unit_id=profile["unit_id"],
            citation_count=profile["source_projection"]["citation_count"],
        )
        if observed_answer != expected_answer:
            raise TC03StageContractError("tc03_profile_native_packet_digest_mismatch")
    except TC03StageContractError:
        raise
    except (AttributeError, KeyError, TypeError, ValueError, OSError) as exc:
        raise TC03StageContractError("tc03_profile_native_validation_failed") from exc

    auth_source = authorization.get("source_canonical")
    auth_answers = authorization.get("native_answers")
    auth_acceptance = authorization.get("source_native_acceptance")
    if (
        not isinstance(auth_source, Mapping)
        or not isinstance(auth_answers, Mapping)
        or not isinstance(auth_acceptance, Mapping)
        or _sha(artifact_raw.get("source_canonical", b"")) != auth_source.get("sha256")
        or _sha(artifact_raw.get("native_canonical", b"")) != auth_source.get("sha256")
        or _sha(artifact_raw.get("native_answers", b"")) != auth_answers.get("sha256")
        or _sha(artifact_raw.get("formal_native_acceptance", b"")) != auth_acceptance.get("sha256")
    ):
        raise TC03StageContractError("tc03_profile_root_artifact_binding_invalid")

    projection = profile["source_projection"]
    source_docs = canonical.get("documents")
    if not isinstance(source_docs, list) or len(source_docs) != 1:
        raise TC03StageContractError("tc03_source_document_scope_invalid")
    document = source_docs[0]
    if (
        document.get("id") != projection.get("source_document_id")
        or document.get("source_version_id") != projection.get("source_version_id")
        or document.get("ticker") is not None
        or document.get("source_sha256") != str(projection.get("source_version_id") or "").removeprefix("public-pdf-sha256-")
        or projection.get("source_version_id") != authorization.get("source_version_id")
    ):
        raise TC03StageContractError("tc03_source_document_binding_invalid")

    _validate_product_manifest(rule, product_manifest, profile, authorization, profile_sha)
    return profile, loaded, artifact_raw, profile_sha, profile_path


def _validate_product_manifest(
    rule: Mapping[str, Any],
    manifest: Mapping[str, Any],
    profile: Mapping[str, Any],
    authorization: Mapping[str, Any],
    profile_sha: str,
) -> None:
    storage = authorization["storage_partition"]
    projection = profile["source_projection"]
    query = profile["approved_native_query"]
    rule_storage = rule.get("storage_partition")
    expected_rule_storage = {key: value for key, value in storage.items() if key != "version_id_max_length"}
    if (
        manifest.get("schema") != PRODUCT_MANIFEST_SCHEMA
        or rule.get("g2_tc03_debt_holding_chat") is not True
        or rule.get("filename") != PRODUCT_MANIFEST_FILENAME
        or rule.get("ticker") != "TC03"
        or rule.get("native_ticker") is not None
        or tuple(rule.get("business_codes") or ()) != ("TC03",)
        or rule.get("unit_key") != profile.get("unit_id")
        or rule.get("test_corpus_id") != storage.get("corpus_id")
        or rule.get("report_type") != storage.get("report_type")
        or rule.get("consolidated") is not True
        or rule.get("reporting_scope") != "unknown"
        or rule.get("source_reporting_scope") != "unknown"
        or rule.get("storage_period_end") != storage.get("period_end_value")
        or rule.get("storage_period_end_is_semantic") is not False
        or rule.get("storage_consolidated_is_semantic") is not False
        or rule_storage != expected_rule_storage
        or manifest.get("storage_partition") != expected_rule_storage
        or rule.get("source_sha256") != str(projection.get("source_version_id") or "").removeprefix("public-pdf-sha256-")
        or rule.get("canonical_sha256") != authorization.get("source_canonical", {}).get("sha256")
        or tuple(rule.get("selected_record_ids") or ()) != (projection.get("selected_child_balance_id"),)
        or manifest.get("candidate_status") != "DATA_ONLY_PENDING_ROOT_CURRENT_CHAT_REVIEW_INACTIVE"
        or manifest.get("current_chat_accepted") is not False
        or manifest.get("registry_approved") is not False
        or manifest.get("staging_authorized") is not False
        or manifest.get("test_corpus_id") != storage.get("corpus_id")
        or manifest.get("version_tag") != rule.get("version_tag")
        or manifest.get("unit_family_key") != rule.get("unit_family_key")
        or rule.get("new_chat_unit") is not True
        or rule.get("template_count") != 1
        or manifest.get("tenant_key") != storage.get("tenant_key")
        or manifest.get("ticker") != "TC03"
        or manifest.get("native_ticker") is not None
        or tuple(manifest.get("business_codes") or ()) != ("TC03",)
        or manifest.get("unit_key") != profile.get("unit_id")
        or manifest.get("report_type") != storage.get("report_type")
        or manifest.get("consolidated") is not True
        or manifest.get("consolidated_semantics") != "storage_consolidated_flag_not_source_scope"
        or manifest.get("reporting_scope") != "unknown"
        or manifest.get("source_reporting_scope") != "unknown"
        or manifest.get("period_end") is not None
        or manifest.get("period_end_storage_key") != storage.get("period_end_value")
        or manifest.get("period_end_storage_key_only") is not True
        or manifest.get("storage_period_end_is_semantic") is not False
        or manifest.get("storage_consolidated_is_semantic") is not False
        or manifest.get("source_time_basis") != "point_observation"
        or manifest.get("observed_as_of") != projection.get("as_of")
        or manifest.get("source_known_as_of") is not None
        or manifest.get("official_known_as_of") is not None
        or manifest.get("publication_at") is not None
        or manifest.get("valid_from") is not None
        or manifest.get("valid_to") is not None
        or manifest.get("human_direct_fact_approval") is not False
        or manifest.get("source_authority_status") != "NOT_VERIFIED"
        or manifest.get("factual_authority_verified") is not False
        or manifest.get("complete_source_coverage") is not False
        or manifest.get("selected_record_ids") != [projection.get("selected_child_balance_id")]
        or manifest.get("queries") != [query]
        or manifest.get("artifacts", {}).get("canonical", {}).get("sha256") != authorization.get("source_canonical", {}).get("sha256")
        or manifest.get("artifacts", {}).get("native_actual_answers", {}).get("sha256") != authorization.get("native_answers", {}).get("sha256")
        or manifest.get("artifacts", {}).get("formal_source_native_acceptance", {}).get("sha256") != authorization.get("source_native_acceptance", {}).get("sha256")
        or rule.get("chat_data_manifest_sha256") != profile_sha
        or rule.get("sha256") != PRODUCT_MANIFEST_SHA256
    ):
        raise TC03StageContractError("tc03_product_manifest_or_rule_invalid")
    if Path(str(rule.get("chat_data_manifest_path") or "")).resolve() != Path(str(authorization["manifest"]["path"])).resolve():
        raise TC03StageContractError("tc03_custom_profile_path_mismatch")


def _expected_snapshot(
    *,
    manifest_path: Path,
    manifest_raw: bytes,
    manifest: dict[str, Any],
    rule: Mapping[str, Any],
    profile: dict[str, Any],
    loaded: dict[str, Any],
    profile_artifact_raw: Mapping[str, bytes],
    profile_sha: str,
    profile_path: Path,
    authorization: Mapping[str, Any],
    authorization_sha: str,
    authorization_path: Path,
) -> dict[str, Any]:
    storage = authorization["storage_partition"]
    config = loaded["native_actual_config"]
    components = config.get("components")
    entrypoint = config.get("entrypoint_pin")
    product_components = manifest.get("components")
    product_entrypoint = manifest.get("entrypoint")
    query = profile["approved_native_query"]
    if (
        manifest_path.resolve() != Path(str(rule.get("manifest_path") or "")).resolve()
        or _sha(manifest_raw) != PRODUCT_MANIFEST_SHA256
        or _sha(manifest_raw) != str(rule.get("sha256") or "").lower()
        or manifest_path.name != PRODUCT_MANIFEST_FILENAME
        or not isinstance(components, dict)
        or len(components) != 13
        or not isinstance(product_components, dict)
        or len(product_components) != 13
        or not isinstance(entrypoint, dict)
        or not isinstance(product_entrypoint, dict)
        or product_entrypoint.get("path") != entrypoint.get("path")
        or product_entrypoint.get("sha256") != entrypoint.get("sha256")
        or manifest.get("queries") != [query]
        or manifest.get("artifacts", {}).get("review_bundle", {}).get("sha256") != _sha(profile_artifact_raw["ordinary_review_bundle"])
        or manifest.get("artifacts", {}).get("review_evidence_snapshot", {}).get("sha256") != _sha(profile_artifact_raw["review_evidence_snapshot"])
        or manifest.get("artifacts", {}).get("native_entrypoint", {}).get("sha256") != _sha(profile_artifact_raw["native_entrypoint"])
    ):
        raise TC03StageContractError("tc03_product_packet_binding_invalid")
    profile_key_map = {
        "source_profile": "source_profile",
        "source_acceptance": "source_acceptance",
        "review_export_index": "ordinary_review_index",
        "review_bundle": "ordinary_review_bundle",
        "review_evidence_snapshot": "review_evidence_snapshot",
        "producer_config": "native_actual_config",
        "native_entrypoint": "native_entrypoint",
        "canonical": "native_canonical",
        "native_actual_answers": "native_answers",
        "native_actual_receipt": "native_receipt",
        "native_actual_admission": "native_admission",
        "formal_source_native_acceptance": "formal_native_acceptance",
    }
    product_artifacts = manifest.get("artifacts")
    profile_pins = profile.get("artifact_pins")
    if not isinstance(product_artifacts, dict) or not isinstance(profile_pins, dict):
        raise TC03StageContractError("tc03_artifact_links_invalid")
    for product_key, profile_key in profile_key_map.items():
        product_pin = product_artifacts.get(product_key)
        profile_pin = profile_pins.get(profile_key)
        if (
            not isinstance(product_pin, Mapping)
            or not isinstance(profile_pin, Mapping)
            or Path(str(product_pin.get("path") or "")).resolve() != Path(str(profile_pin.get("path") or "")).resolve()
            or str(product_pin.get("sha256") or "").lower() != str(profile_pin.get("sha256") or "").lower()
        ):
            raise TC03StageContractError(f"tc03_artifact_pin_link_invalid:{product_key}")
    if set(product_artifacts) != set(profile_key_map) | {"source_original_pdf", "source_input"}:
        raise TC03StageContractError("tc03_product_artifact_set_invalid")
    for product_key in ("source_original_pdf", "source_input"):
        product_pin = product_artifacts.get(product_key)
        if not isinstance(product_pin, Mapping):
            raise TC03StageContractError(f"tc03_product_artifact_missing:{product_key}")
        _read_artifact_pin(product_pin, f"tc03_product_artifact_{product_key}")
    component_refs: dict[str, dict[str, str]] = {}
    for name, pin in components.items():
        product_pin = product_components.get(name)
        if not isinstance(pin, dict) or not isinstance(product_pin, dict):
            raise TC03StageContractError("tc03_component_pin_invalid")
        if (
            str(product_pin.get("path")) != str(pin.get("path"))
            or str(product_pin.get("sha256") or "").lower() != str(pin.get("sha256") or "").lower()
        ):
            raise TC03StageContractError("tc03_component_product_manifest_mismatch")
        _read_artifact_pin(pin, f"tc03_native_component_{name}")
        component_refs[str(name)] = {"path": str(pin["path"]), "sha256": str(pin["sha256"]).lower()}

    canonical_raw = profile_artifact_raw["native_canonical"]
    source_doc = loaded["native_canonical"]["documents"][0]
    review_bundle_pin = profile["artifact_pins"]["ordinary_review_bundle"]
    external_pin = profile["artifact_pins"]["review_evidence_snapshot"]
    native_config = loaded["native_actual_config"]
    return {
        "schema": SNAPSHOT_SCHEMA,
        "manifest_sha256": _sha(manifest_raw),
        "canonical_sha256": _sha(canonical_raw),
        "manifest": manifest,
        "storage_partition": dict(storage),
        "manifest_source": {
            "filename": manifest_path.name,
            "sha256": _sha(manifest_raw),
            "base64": base64.b64encode(manifest_raw).decode("ascii"),
        },
        "tc03_profile_source": {
            "filename": profile_path.name,
            "path": str(profile_path),
            "sha256": profile_sha,
            "base64": base64.b64encode(_read_json_pin(authorization["manifest"], "tc03_profile")[0]).decode("ascii"),
        },
        "unit_key": str(rule["unit_key"]),
        "canonical": {"sha256": _sha(canonical_raw), "base64": base64.b64encode(canonical_raw).decode("ascii")},
        "review_bundle": {
            "sha256": _sha(profile_artifact_raw["ordinary_review_bundle"]),
            "base64": base64.b64encode(profile_artifact_raw["ordinary_review_bundle"]).decode("ascii"),
        },
        "review_bundle_path": str(review_bundle_pin["path"]),
        "review_export_sha256": native_config.get("review_export_sha256"),
        "external_evidence": {"path": str(external_pin["path"]), "sha256": str(external_pin["sha256"]).lower()},
        "query_templates": [query],
        "review_snapshot_at": str(native_config.get("snapshot_at") or ""),
        "entrypoint": {"path": str(entrypoint["path"]), "sha256": str(entrypoint["sha256"]).lower()},
        "components": component_refs,
        "staging_authorization": {
            "path": str(authorization_path),
            "sha256": authorization_sha,
            "status": authorization.get("status"),
            "human_direct_fact_approval": False,
        },
        "source_ticker": None,
        "native_source_ticker": None,
        "source_reporting_scope": "unknown",
        "synthetic_only": False,
        "factual_authority_verified": False,
        "source_authority_status": "NOT_VERIFIED",
        "complete_source_coverage": False,
        "lifecycle": "staged",
        "is_active": False,
        "source_only": True,
        "observed_as_of": profile["source_projection"]["as_of"],
        "source_known_as_of": None,
        "publication_at": None,
        "valid_from": None,
        "valid_to": None,
    }


def build_tc03_import_payload(
    manifest_path: str | Path,
    *,
    manifest_raw: bytes,
    manifest: dict[str, Any],
    rule: Mapping[str, Any],
) -> dict[str, Any]:
    authorization, authorization_sha, authorization_path = _read_authorization()
    path = Path(manifest_path).resolve()
    try:
        raw_manifest_value = json.loads(manifest_raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TC03StageContractError("tc03_product_manifest_json_invalid") from exc
    if (
        _sha(manifest_raw) != PRODUCT_MANIFEST_SHA256
        or _sha(manifest_raw) != str(rule.get("sha256") or "").lower()
        or Path(manifest_path).name != rule.get("filename")
        or Path(manifest_path).name != PRODUCT_MANIFEST_FILENAME
        or Path(str(rule.get("manifest_path") or "")).resolve() != Path(manifest_path).resolve()
        or raw_manifest_value != manifest
    ):
        raise TC03StageContractError("tc03_product_manifest_registry_pin_invalid")
    profile, loaded, profile_raws, profile_sha, profile_path = _load_and_validate_profile(
        authorization, rule, manifest
    )
    snapshot = _expected_snapshot(
        manifest_path=path,
        manifest_raw=manifest_raw,
        manifest=manifest,
        rule=rule,
        profile=profile,
        loaded=loaded,
        profile_artifact_raw=profile_raws,
        profile_sha=profile_sha,
        profile_path=profile_path,
        authorization=authorization,
        authorization_sha=authorization_sha,
        authorization_path=authorization_path,
    )
    source_doc = loaded["native_canonical"]["documents"][0]
    if (
        source_doc.get("ticker") is not None
        or source_doc.get("id") != profile["source_projection"].get("source_document_id")
    ):
        raise TC03StageContractError("tc03_source_document_identity_invalid")
    return {
        "tc03_stage": True,
        "manifest": manifest,
        "manifest_rule": dict(rule),
        "manifest_raw": manifest_raw,
        "canonical": loaded["native_canonical"],
        "canonical_raw": profile_raws["native_canonical"],
        "source_canonical": loaded["source_canonical"],
        "source_canonical_raw": profile_raws["source_canonical"],
        "document": source_doc,
        "profile": profile,
        "profile_sha256": profile_sha,
        "profile_raw": _read_json_pin(authorization["manifest"], "tc03_profile")[0],
        "profile_packet": {"manifest": profile, "artifacts": loaded, "manifest_sha256": profile_sha},
        "native_answers": loaded["native_answers"],
        "native_answers_raw": profile_raws["native_answers"],
        "snapshot": snapshot,
        "manifest_path": str(path),
        "manifest_sha256": _sha(manifest_raw),
        "storage_partition": dict(authorization["storage_partition"]),
        "staging_authorization": authorization,
        "staging_authorization_sha256": authorization_sha,
        "corpus_id": authorization["storage_partition"]["corpus_id"],
        "version_id": authorization["storage_partition"]["version_id"],
        "storage_period_end": authorization["storage_partition"]["period_end_value"],
    }


def expected_tc03_metadata(payload: Mapping[str, Any]) -> dict[str, Any]:
    manifest = payload["manifest"]
    rule = payload["manifest_rule"]
    doc = payload["document"]
    manifest_sha = _sha(payload["manifest_raw"])
    snapshot = payload["snapshot"]
    return {
        "source_document_id": str(doc["id"]),
        "source_version_id": str(doc["source_version_id"]),
        "source_document_ids": [str(doc["id"])],
        "source_version_ids": [str(doc["source_version_id"])],
        "approved_manifest_sha256": manifest_sha,
        "test_unit_key": str(rule["unit_key"]),
        "source_time_basis": "point_observation",
        "storage_period_end_is_semantic": False,
        "storage_consolidated_is_semantic": False,
        "g2_nonsemantic_storage_partition": True,
        "g2_ui_partition_ticker": "TC03",
        "g2_native_source_ticker": None,
        "source_ticker": None,
        "source_reporting_scope": "unknown",
        "official_publication_verified": False,
        "rights_verified": False,
        "full_pdf_stored": False,
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "complete_source_coverage": False,
        "human_direct_fact_approval": False,
        "staging_authorization_sha256": payload["staging_authorization_sha256"],
        "tc03_profile_manifest_sha256": payload["profile_sha256"],
        "g2_ui_snapshots_by_manifest": {manifest_sha: snapshot},
        "g2_ui_snapshot": snapshot,
    }


def verify_exact_tc03_staged_envelope(*, rule: Mapping[str, Any], packet: Any, using: str) -> bool:
    """Return true only for the one exact Root-authorized pending SQLite envelope."""
    try:
        from ai_knowledge.models import KnowledgeDocumentVersion

        authorization, authorization_sha, authorization_path = _read_authorization()
        if not _database_alias_matches_authorization(using, authorization):
            return False
        manifest_path = Path(str(rule.get("manifest_path") or "")).resolve()
        manifest_raw = manifest_path.read_bytes()
        manifest = json.loads(manifest_raw.decode("utf-8"))
        payload = build_tc03_import_payload(
            manifest_path,
            manifest_raw=manifest_raw,
            manifest=manifest,
            rule=rule,
        )
        if (
            authorization_sha != payload["staging_authorization_sha256"]
            or authorization_path != Path(payload["snapshot"]["staging_authorization"]["path"])
            or not isinstance(packet, Mapping)
            or dict(packet) != payload["profile_packet"]
            or payload["manifest_path"] != str(manifest_path)
            or payload["manifest_sha256"] != _sha(manifest_raw)
        ):
            return False
        storage = authorization["storage_partition"]
        rows = list(
            KnowledgeDocumentVersion.objects.using(using).select_related("document").filter(
                document__tenant_key=storage["tenant_key"],
                document__corpus_id=storage["corpus_id"],
                document__ticker=storage["storage_partition_ticker"],
                document__period_end=date.fromisoformat(storage["period_end_value"]),
                document__report_type=storage["report_type"],
                document__consolidated=storage["consolidated"],
            )
        )
        if len(rows) != 1:
            return False
        version = rows[0]
        document = version.document
        expected_metadata = expected_tc03_metadata(payload)
        canonical_sha = _sha(payload["canonical_raw"])
        source_doc = payload["document"]
        source_file = Path(urlparse(str(source_doc.get("source_uri") or "")).path).name
        if not source_file:
            source_file = f"tc03-{storage['version_id']}-source-reference"
        return bool(
            document.tenant_key == storage["tenant_key"]
            and document.corpus_id == storage["corpus_id"]
            and document.ticker == storage["storage_partition_ticker"]
            and document.period_end == date.fromisoformat(storage["period_end_value"])
            and document.report_type == storage["report_type"]
            and document.consolidated is storage["consolidated"]
            and document.language == "vi"
            and version.version_id == storage["version_id"]
            and len(version.version_id) <= int(storage.get("version_id_max_length", 71))
            and version.source_sha256 == source_doc["source_sha256"]
            and version.content_sha256 == canonical_sha
            and version.source_uri == source_doc["source_uri"]
            and version.source_file == source_file
            and version.page_count == 0
            and version.parser_version == "tc03-sqlite-stage/1"
            and version.normalizer_version == "tc03-sqlite-stage/1"
            and version.chunker_version == "tc03-sqlite-stage/1"
            and version.lifecycle == KnowledgeDocumentVersion.Lifecycle.STAGED
            and version.mechanical_acceptance == "pending"
            and version.retrieval_acceptance == "pending"
            and version.answer_acceptance == "pending"
            and version.is_active is False
            and version.published_at is None
            and version.source_metadata == expected_metadata
            and "human_approval_sha256" not in version.source_metadata
            and "human_approval_id" not in version.source_metadata
        )
    except (AttributeError, KeyError, OSError, TypeError, ValueError, TC03StageContractError):
        return False
