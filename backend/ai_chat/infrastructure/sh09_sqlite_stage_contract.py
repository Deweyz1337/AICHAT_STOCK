"""Closed inactive SQLite envelope for the reviewed SH09 event packet."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlparse

from django.conf import settings
from django.db import connections

from ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter import (
    DATA_HELPER_SHA256,
    DATA_MANIFEST_SHA256,
    MANIFEST_FILENAME,
    NATIVE_PACKET_SHA256,
    PRODUCT_MANIFEST_SHA256,
    SOURCE_CANONICAL_SHA256,
    STAGE_AUTHORIZATION_SHA256,
    Sh09ChatError,
    _data_helper,
    load_product_manifest,
    load_profile,
    validate_original_request,
)

AUTH_PATH = Path("D:/VSCode/AICHAT_STOCK/output/r3_g2_ui_20261008/full_runtime_enable001/root_sh09_one_sqlite_stage_contract_authorization001.json")
DATA_DIR = Path("D:/VSCode/AICHAT_STOCK/output/r3_g2_ui_20261007/full_runtime_enable001/sh09_hcs_acquisition_chat_candidate002")
SOURCE_CANONICAL_PATH = Path("D:/VSCode/AICHAT_STOCK/output/r3_g2_acceptance_20261005/sh09_hcs_acquisition_source_candidate001/native_candidate002/root_native_actual001/canonical.json")
NATIVE_PACKET_PATH = Path("D:/VSCode/AICHAT_STOCK/output/r3_g2_acceptance_20261005/sh09_hcs_acquisition_source_candidate001/native_candidate002/root_native_actual001/native_answers.json")
FORMAL_ACCEPTANCE_PATH = Path("D:/VSCode/AICHAT_STOCK/output/r3_g2_acceptance_20261005/sh09_hcs_acquisition_source_candidate001/root_sh09_one_completed_acquisition_bounded_source_native_acceptance002.json")
FORMAL_ACCEPTANCE_SHA256 = "8c5860aa0fdf7b18f854c8c3b646afb3bfdd924028b93ee2f527e7c36b18536e"
SNAPSHOT_SCHEMA = "g2-ui-chat-snapshot/v1"

_AUTHORIZATION_KEYS = frozenset({
    "schema", "status", "created_at_utc", "basis", "storage_partition",
    "caller_ticker_allowed", "source_ticker", "native_query_ticker",
    "source_document_partition_ticker", "source_version_id", "source_reporting_scope",
    "selected_record_ids", "source_document_observed_as_of",
    "source_own_evidence_leaf_clocks_all_unknown", "source_known_as_of",
    "source_publication_at", "valid_from", "valid_to", "source_event_effective_day",
    "source_event_day_is_not_publication_or_current_validity",
    "ordinary_review_snapshot_as_of", "ordinary_review_snapshot_must_be_exact",
    "native_full_packet_semantic_sha256", "expected_state", "permitted_database_path",
    "postgresql_write_authorized", "general_schema_or_migration_authorized",
    "source_native_artifact_change_authorized", "source_identity_boundary",
    "runtime_requirement", "data_expected_lock", "data_candidate_manifest",
    "source_canonical", "native_answers", "source_native_acceptance", "data_helper_review",
    "paired_adapter_review", "semantic_delivery_helper_review", "source_correct_expected_contract",
    "live_importer_and_runtime_apply_require_root_exact_review",
    "actual_stage_requires_root_candidate_gate", "genuine_worker_full_packet_required_before_stage",
    "full_factory_service_required_before_apply", "all_existing_envelopes_all_fields_must_remain_unchanged",
    "all_existing_document_versions_all_columns_must_remain_unchanged",
    "inventory_reference_only", "exact_stage_delta",
    "actual_stage_requires_fresh_root_global_inventory_gate", "inventory_not_a_runtime_source_selector",
    "one_new_chat_question_only", "one_source_record_unit_only", "no_final_query_denominator_claim",
    "current_chat_accepted", "whole_code_accepted", "whole_package_accepted", "source_rights_context",
    "live_profile_constraints", "post_tc05_tc07_exact_rebase_required_before_any_live_apply",
    "parallel_product_candidates_must_not_overwrite_each_other",
})
_STORAGE_KEYS = frozenset({
    "tenant_key", "corpus_id", "storage_partition_ticker", "report_type", "period_end_value",
    "consolidated", "period_end_is_semantic", "consolidated_is_semantic",
    "ticker_is_source_or_entity_identifier", "version_id", "version_id_max_length",
})
_STATE_KEYS = frozenset({
    "lifecycle", "mechanical_acceptance", "retrieval_acceptance", "answer_acceptance",
    "is_active", "published_at", "source_authority_status", "factual_authority_verified",
    "human_direct_fact_approval", "complete_source_coverage",
})
_INVENTORY_KEYS = frozenset({"envelopes", "physical_document_versions", "requires_fresh_root_read_before_actual_stage"})
_ROOT_PIN_KEYS = frozenset({"path", "sha256"})


class Sh09StageContractError(ValueError):
    pass


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json_sha(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return _sha(raw)


def _root() -> Path:
    return Path(settings.BASE_DIR).resolve().parent


def _read_json_pin(path: Path, expected: str, label: str) -> tuple[bytes, dict[str, Any]]:
    try:
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Sh09StageContractError(f"{label}_unreadable") from exc
    if _sha(raw) != expected or not isinstance(value, dict):
        raise Sh09StageContractError(f"{label}_pin_mismatch")
    return raw, value


def _read_authorization() -> tuple[dict[str, Any], str, Path]:
    raw, auth = _read_json_pin(AUTH_PATH, STAGE_AUTHORIZATION_SHA256, "stage_authorization")
    storage = auth.get("storage_partition")
    expected_state = auth.get("expected_state")
    if (
        set(auth) != _AUTHORIZATION_KEYS
        or not isinstance(storage, dict) or set(storage) != _STORAGE_KEYS
        or not isinstance(expected_state, dict) or set(expected_state) != _STATE_KEYS
        or not isinstance(auth.get("inventory_reference_only"), dict)
        or set(auth["inventory_reference_only"]) != _INVENTORY_KEYS
        or any(
            not isinstance(auth.get(key), dict) or set(auth[key]) != _ROOT_PIN_KEYS
            for key in (
                "data_expected_lock", "data_candidate_manifest", "source_canonical", "native_answers",
                "source_native_acceptance", "data_helper_review", "paired_adapter_review",
                "semantic_delivery_helper_review", "source_correct_expected_contract",
            )
        )
        or auth.get("schema") != "g2-root-sh09-one-bounded-sqlite-stage-contract-authorization/v1"
        or auth.get("status") != "AUTHORIZED_SCOPED_PRODUCT_IMPLEMENTATION_AND_ONE_PENDING_ENVELOPE_AFTER_ROOT_EXACT_REVIEW"
        or auth.get("caller_ticker_allowed") != [None, ""]
        or auth.get("source_ticker") is not None
        or auth.get("native_query_ticker") is not None
        or auth.get("source_document_partition_ticker") is not None
        or auth.get("source_document_observed_as_of") is not None
        or auth.get("source_own_evidence_leaf_clocks_all_unknown") is not True
        or auth.get("source_known_as_of") is not None or auth.get("source_publication_at") is not None
        or auth.get("valid_from") is not None or auth.get("valid_to") is not None
        or auth.get("source_event_day_is_not_publication_or_current_validity") is not True
        or auth.get("postgresql_write_authorized") is not False
        or auth.get("general_schema_or_migration_authorized") is not False
        or auth.get("source_native_artifact_change_authorized") is not False
        or auth.get("live_importer_and_runtime_apply_require_root_exact_review") is not True
        or auth.get("actual_stage_requires_root_candidate_gate") is not True
        or auth.get("genuine_worker_full_packet_required_before_stage") is not True
        or auth.get("full_factory_service_required_before_apply") is not True
        or auth.get("all_existing_envelopes_all_fields_must_remain_unchanged") is not True
        or auth.get("all_existing_document_versions_all_columns_must_remain_unchanged") is not True
        or auth.get("actual_stage_requires_fresh_root_global_inventory_gate") is not True
        or auth.get("one_new_chat_question_only") is not True
        or auth.get("one_source_record_unit_only") is not True
        or auth.get("inventory_reference_only") != {
            "envelopes": 79,
            "physical_document_versions": 28,
            "requires_fresh_root_read_before_actual_stage": True,
        }
        or auth.get("exact_stage_delta") != {"new_envelopes": 1, "new_document_versions": 1}
        or not isinstance(storage, dict)
        or storage != {
            "tenant_key": "public", "corpus_id": "g2-bounded-chat-test-20261007",
            "storage_partition_ticker": "SH09", "report_type": "g2_test_snapshot_sh09_hcs_named_completed_acquisition",
            "period_end_value": "2026-10-08", "consolidated": True,
            "period_end_is_semantic": False, "consolidated_is_semantic": False,
            "ticker_is_source_or_entity_identifier": False,
            "version_id": "g2ui-sh09-754a08dcedacb16ef7da136afa81", "version_id_max_length": 71,
        }
        or not isinstance(expected_state, dict)
        or expected_state.get("lifecycle") != "staged"
        or expected_state.get("mechanical_acceptance") != "pending"
        or expected_state.get("retrieval_acceptance") != "pending"
        or expected_state.get("answer_acceptance") != "pending"
        or expected_state.get("is_active") is not False
        or expected_state.get("published_at") is not None
        or expected_state.get("source_authority_status") != "NOT_VERIFIED"
        or expected_state.get("factual_authority_verified") is not False
        or expected_state.get("human_direct_fact_approval") is not False
        or expected_state.get("complete_source_coverage") is not False
    ):
        raise Sh09StageContractError("stage_authorization_scope_invalid")
    return auth, _sha(raw), AUTH_PATH


def _artifact_bytes(profile: Mapping[str, Any], key: str, expected_sha: str) -> tuple[bytes, Any]:
    pin = profile["manifest"]["artifact_pins"][key]
    path = Path(str(pin["path"]))
    raw = path.read_bytes()
    if _sha(raw) != expected_sha or str(pin.get("sha256") or "").lower() != expected_sha:
        raise Sh09StageContractError(f"profile_artifact_pin_invalid:{key}")
    value = profile.get("artifacts", {}).get(key)
    if value is None:
        value = json.loads(raw.decode("utf-8"))
    return raw, value


def _verified_native_packet(profile: Mapping[str, Any]) -> tuple[bytes, dict[str, Any]]:
    raw, profile_value = _artifact_bytes(profile, "native_answers", NATIVE_PACKET_SHA256)
    try:
        byte_value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Sh09StageContractError("native_answers_invalid_json") from exc
    if not isinstance(byte_value, dict) or byte_value != profile_value:
        raise Sh09StageContractError("native_answers_profile_bytes_mismatch")
    return raw, byte_value


def _validate_actual_model_storage_targets() -> None:
    """Confirm storage uses installed model fields; authority remains version JSON metadata."""
    from ai_knowledge.models import KnowledgeDocument, KnowledgeDocumentVersion

    document_fields = {field.name for field in KnowledgeDocument._meta.fields}
    version_fields = {field.name for field in KnowledgeDocumentVersion._meta.fields}
    document_write_fields = {
        "tenant_key", "corpus_id", "ticker", "period_end", "report_type", "consolidated", "language",
    }
    version_write_fields = {
        "document", "version_id", "source_sha256", "content_sha256", "source_uri", "source_file",
        "source_metadata", "page_count", "parser_version", "normalizer_version", "chunker_version",
        "lifecycle", "mechanical_acceptance", "retrieval_acceptance", "answer_acceptance", "is_active",
        "published_at",
    }
    authority_keys = {
        "source_authority_status", "factual_authority_verified", "human_direct_fact_approval",
        "complete_source_coverage", "coverage_status", "source_event_effective_day",
    }
    if (
        not document_write_fields.issubset(document_fields)
        or not version_write_fields.issubset(version_fields)
        or "source_metadata" not in version_fields
        or authority_keys.intersection(document_fields)
        or authority_keys.intersection(version_fields)
    ):
        raise Sh09StageContractError("installed_model_storage_schema_invalid")


def _validate_product_manifest(manifest: Mapping[str, Any], manifest_path: Path, rule: Mapping[str, Any], profile: Mapping[str, Any], auth: Mapping[str, Any]) -> None:
    data = profile["manifest"]
    root_lock = profile["root_lock"]
    approved_query = root_lock.get("expected_native_normalized_query")
    source = manifest.get("source_projection")
    native = manifest.get("native_projection")
    artifacts = manifest.get("artifacts")
    storage = auth["storage_partition"]
    if (
        manifest_path.name != MANIFEST_FILENAME
        or manifest.get("candidate_status") != "PRODUCT_CANDIDATE_PENDING_ROOT_REVIEW_INACTIVE"
        or manifest.get("current_chat_accepted") is not False
        or manifest.get("registry_approved") is not False or manifest.get("staging_authorized") is not False
        or manifest.get("ticker") != "SH09" or manifest.get("native_ticker") is not None
        or manifest.get("business_codes") != ["SH09"]
        or manifest.get("unit_key") != rule.get("unit_key")
        or rule.get("unit_key") != "sh09_hcs_one_completed_acquisition_event"
        or manifest.get("storage_partition") != storage
        or manifest.get("period_end") is not None or manifest.get("observed_as_of") is not None
        or manifest.get("source_known_as_of") is not None or manifest.get("publication_at") is not None
        or manifest.get("valid_from") is not None or manifest.get("valid_to") is not None
        or manifest.get("source_authority_status") != "NOT_VERIFIED"
        or manifest.get("factual_authority_verified") is not False
        or manifest.get("human_direct_fact_approval") is not False
        or manifest.get("complete_source_coverage") is not False
        or manifest.get("coverage_status") != "partial"
        or not isinstance(approved_query, Mapping)
        or manifest.get("queries") != [approved_query]
        or manifest.get("approved_native_query") != approved_query
        or data.get("native_projection", {}).get("approved_query") != approved_query
        or manifest.get("source_projection") != data.get("source_projection")
        or manifest.get("native_projection") != data.get("native_projection")
        or not isinstance(source, Mapping) or source.get("source_ticker") is not None
        or source.get("source_document_temporal", {}).get("observed_as_of") is not None
        or source.get("source_document_temporal", {}).get("publication_at") is not None
        or source.get("source_document_temporal", {}).get("known_at") is not None
        or not isinstance(native, Mapping) or native.get("claim_count") != 1 or native.get("citation_count") != 6
        or not isinstance(artifacts, Mapping)
    ):
        raise Sh09StageContractError("product_manifest_scope_invalid")
    links = {
        "canonical": "source_canonical", "source_canonical": "source_canonical", "native_canonical": "source_canonical",
        "native_actual_answers": "native_answers", "formal_source_native_acceptance": "source_native_acceptance",
        "native_entrypoint": "native_entrypoint", "native_config": "native_config", "producer_config": "native_config",
        "ordinary_review_index": "ordinary_review_index", "review_bundle": "ordinary_review_bundle",
        "ordinary_review_bundle": "ordinary_review_bundle", "review_evidence_snapshot": "review_evidence_snapshot",
        "ordinary_review_evidence_snapshot": "review_evidence_snapshot", "source_pdf_original": "source_pdf_original",
    }
    for key, profile_key in links.items():
        declared, pinned = artifacts.get(key), data.get("artifact_pins", {}).get(profile_key)
        if (
            not isinstance(declared, Mapping) or not isinstance(pinned, Mapping)
            or Path(str(declared.get("path") or "")).resolve() != Path(str(pinned.get("path") or "")).resolve()
            or str(declared.get("sha256") or "").lower() != str(pinned.get("sha256") or "").lower()
        ):
            raise Sh09StageContractError(f"product_artifact_link_invalid:{key}")
    if set(artifacts) != set(links):
        raise Sh09StageContractError("product_artifact_set_invalid")
    if (
        Path(str(rule.get("manifest_path") or "")).resolve() != manifest_path.resolve()
        or str(rule.get("sha256") or "").lower() != PRODUCT_MANIFEST_SHA256
        or rule.get("staging_authorization_sha256") != STAGE_AUTHORIZATION_SHA256
        or rule.get("canonical_sha256") != SOURCE_CANONICAL_SHA256
        or rule.get("native_answers_sha256") != NATIVE_PACKET_SHA256
        or rule.get("source_version_id") != source.get("source_version_id")
        or rule.get("source_sha256") != source.get("source_sha256")
        or tuple(rule.get("selected_record_ids") or ()) != tuple(manifest.get("selected_record_ids") or ())
    ):
        raise Sh09StageContractError("registry_manifest_binding_invalid")


def _expected_snapshot(*, manifest_path: Path, manifest_raw: bytes, manifest: dict[str, Any], rule: Mapping[str, Any], profile: dict[str, Any], auth: dict[str, Any], auth_sha: str, auth_path: Path) -> tuple[dict[str, Any], dict[str, Any], str]:
    pins = profile["manifest"]["artifact_pins"]
    canonical_raw, canonical = _artifact_bytes(profile, "source_canonical", SOURCE_CANONICAL_SHA256)
    native_raw, native_answers = _verified_native_packet(profile)
    formal_raw, formal = _artifact_bytes(profile, "source_native_acceptance", FORMAL_ACCEPTANCE_SHA256)
    bundle_raw, _bundle = _artifact_bytes(profile, "ordinary_review_bundle", str(pins["ordinary_review_bundle"]["sha256"]).lower())
    _review_raw, _review = _artifact_bytes(profile, "review_evidence_snapshot", str(pins["review_evidence_snapshot"]["sha256"]).lower())
    _config_raw, config = _artifact_bytes(profile, "native_config", str(pins["native_config"]["sha256"]).lower())
    source_doc = canonical["documents"][0]
    query = profile["root_lock"].get("expected_native_normalized_query")
    helper = _data_helper()
    try:
        checked = helper.validate_candidate({"text": query["text"]}, canonical, native_answers, profile)
    except Exception as exc:
        raise Sh09StageContractError("source_native_packet_refused") from exc
    answer_claims = checked.get("answer", {}).get("claims", ())
    event_day = answer_claims[0].get("effective_time") if len(answer_claims) == 1 and isinstance(answer_claims[0], dict) else None
    try:
        event_day_valid = isinstance(event_day, str) and date.fromisoformat(event_day).isoformat() == event_day
    except ValueError:
        event_day_valid = False
    entrypoint = config.get("entrypoint_pin")
    components = config.get("components")
    if (
        not isinstance(formal, dict)
        or formal.get("status") != "ACCEPTED_ONE_BOUNDED_SOURCE_DISCLOSED_COMPLETED_ACQUISITION_EVENT_ONE_QUERY"
        or formal.get("schema") != "root-sh09-one-completed-acquisition-source-native-acceptance/v1"
        or formal.get("actual_native_answers") != {"path": str(NATIVE_PACKET_PATH), "sha256": NATIVE_PACKET_SHA256}
        or formal.get("whole_source_canonical_preserved") != {"path": str(SOURCE_CANONICAL_PATH), "sha256": SOURCE_CANONICAL_SHA256}
        or formal.get("source_authority_status") != "NOT_VERIFIED"
        or formal.get("factual_authority_verified") is not False
        or formal.get("human_direct_fact_approval") is not False
        or formal.get("complete_source_coverage") is not False
        or formal.get("coverage_status") != "partial"
        or not isinstance(query, Mapping)
        or query != profile["manifest"].get("native_projection", {}).get("approved_query")
        or query != manifest.get("approved_native_query") or manifest.get("queries") != [query]
        or source_doc.get("id") != profile["manifest"]["source_projection"]["source_document_id"]
        or source_doc.get("source_version_id") != auth.get("source_version_id")
        or source_doc.get("ticker") is not None
        or query.get("ticker") != "" or query.get("document_id") != source_doc.get("id")
        or query.get("record_type") != "event" or query.get("event_type") != "equity_acquisition"
        or query.get("as_of") not in (None, "") or query.get("observed_as_of") not in (None, "")
        or query.get("source_observation_mode") != "source_disclosed_named_completed_acquisition_event"
        or _sha(native_raw) != NATIVE_PACKET_SHA256
        or _json_sha(native_answers) != auth.get("native_full_packet_semantic_sha256")
        or not event_day_valid or event_day != auth.get("source_event_effective_day")
        or formal.get("event_effective_time") != event_day
        or checked.get("answer", {}).get("claims", [{}])[0].get("amounts") != []
        or len(checked.get("answer", {}).get("claims", ())) != 1
        or len(checked.get("answer", {}).get("evidence", ())) != 6
        or not isinstance(components, dict) or len(components) != 13 or not isinstance(entrypoint, dict)
        or manifest.get("components") != components or manifest.get("entrypoint") != entrypoint
        or checked.get("answer", {}).get("review_snapshot_as_of") != profile["manifest"].get("ordinary_review_snapshot_as_of")
    ):
        raise Sh09StageContractError("source_native_packet_scope_invalid")
    bundle_pin = pins["ordinary_review_bundle"]
    evidence_pin = pins["review_evidence_snapshot"]
    snapshot = {
        "schema": SNAPSHOT_SCHEMA,
        "manifest_sha256": _sha(manifest_raw),
        "canonical_sha256": _sha(canonical_raw),
        "manifest": manifest,
        "storage_partition": dict(auth["storage_partition"]),
        "manifest_source": {"filename": manifest_path.name, "sha256": _sha(manifest_raw), "base64": base64.b64encode(manifest_raw).decode("ascii")},
        "sh09_profile_source": {"filename": Path(str(rule["chat_data_manifest_path"])).name, "path": str(rule["chat_data_manifest_path"]), "sha256": DATA_MANIFEST_SHA256, "base64": base64.b64encode(Path(str(rule["chat_data_manifest_path"])).read_bytes()).decode("ascii")},
        "unit_key": str(rule["unit_key"]),
        "canonical": {"sha256": _sha(canonical_raw), "base64": base64.b64encode(canonical_raw).decode("ascii")},
        "review_bundle": {"sha256": _sha(bundle_raw), "base64": base64.b64encode(bundle_raw).decode("ascii")},
        "review_bundle_path": str(bundle_pin["path"]),
        "review_export_sha256": config.get("review_export_sha256"),
        "external_evidence": {"path": str(evidence_pin["path"]), "sha256": str(evidence_pin["sha256"]).lower()},
        "query_templates": [query],
        "review_snapshot_at": str(profile["manifest"].get("ordinary_review_snapshot_as_of") or ""),
        "source_export_snapshot_at": str(config.get("snapshot_at") or ""),
        "entrypoint": dict(entrypoint),
        "components": {str(name): dict(value) for name, value in components.items()},
        "formal_source_native_acceptance": {"sha256": _sha(formal_raw), "base64": base64.b64encode(formal_raw).decode("ascii")},
        "staging_authorization": {"path": str(auth_path), "sha256": auth_sha, "status": auth.get("status"), "human_direct_fact_approval": False},
        "source_ticker": None, "native_source_ticker": None, "source_document_partition_ticker": None,
        "source_document_partition_is_role_entity_alias": False, "source_reporting_scope": "unknown",
        "synthetic_only": False, "factual_authority_verified": False, "source_authority_status": "NOT_VERIFIED",
        "complete_source_coverage": False, "coverage_status": "partial", "human_direct_fact_approval": False,
        "lifecycle": "staged", "is_active": False, "source_only": True,
        "observed_as_of": None, "source_observed_as_of": None, "source_known_as_of": None,
        "source_publication_at": None, "valid_from": None, "valid_to": None,
        "source_document_observed_as_of": None, "source_event_effective_day": event_day,
        "source_event_day_is_not_publication_or_current_validity": True,
    }
    return snapshot, native_answers, event_day


def expected_sh09_metadata(payload: Mapping[str, Any]) -> dict[str, Any]:
    manifest_sha = _sha(payload["manifest_raw"])
    manifest = payload["manifest"]
    profile = payload["profile"]
    snapshot = payload["snapshot"]
    document = payload["document"]
    return {
        "source_document_id": document["id"], "source_version_id": document["source_version_id"],
        "source_document_ids": [document["id"]], "source_version_ids": [document["source_version_id"]],
        "approved_manifest_sha256": manifest_sha, "test_unit_key": payload["manifest_rule"]["unit_key"],
        "source_time_basis": "event_effective_day_only",
        "source_ticker": None, "g2_native_source_ticker": None, "g2_ui_partition_ticker": "SH09",
        "native_query_ticker": "", "source_document_partition_ticker": None,
        "source_document_partition_is_role_entity_alias": False, "source_reporting_scope": "unknown",
        "official_publication_verified": False, "rights_verified": False,
        "source_authority_status": "NOT_VERIFIED", "factual_authority_verified": False,
        "complete_source_coverage": False, "human_direct_fact_approval": False,
        "coverage_status": "partial", "staging_authorization_sha256": payload["staging_authorization_sha256"],
        "sh09_profile_manifest_sha256": payload["profile_sha256"],
        "source_event_effective_day": payload["source_event_effective_day"],
        "source_event_day_is_not_publication_or_current_validity": True,
        "source_document_observed_as_of": None, "source_known_as_of": None, "source_publication_at": None,
        "observed_as_of": None, "publication_at": None, "valid_from": None, "valid_to": None,
        "g2_ui_snapshots_by_manifest": {manifest_sha: snapshot}, "g2_ui_snapshot": snapshot,
    }


def build_sh09_import_payload(
    manifest_path: str | Path, *, manifest_raw: bytes, manifest: dict[str, Any],
    rule: Mapping[str, Any], validate_model_schema: bool = True,
) -> dict[str, Any]:
    if validate_model_schema:
        _validate_actual_model_storage_targets()
    auth, auth_sha, auth_path = _read_authorization()
    path = Path(manifest_path)
    if (
        _sha(manifest_raw) != PRODUCT_MANIFEST_SHA256 or path.name != MANIFEST_FILENAME
        or Path(str(rule.get("manifest_path") or "")).resolve() != path.resolve()
        or str(rule.get("sha256") or "").lower() != PRODUCT_MANIFEST_SHA256
        or json.loads(manifest_raw.decode("utf-8")) != manifest
    ):
        raise Sh09StageContractError("product_manifest_pin_invalid")
    current_rule, profile = load_profile()
    if dict(rule) != dict(current_rule):
        raise Sh09StageContractError("registry_rule_changed")
    _validate_product_manifest(manifest, path, rule, profile, auth)
    snapshot, native_answers, event_day = _expected_snapshot(manifest_path=path, manifest_raw=manifest_raw, manifest=manifest, rule=rule, profile=profile, auth=auth, auth_sha=auth_sha, auth_path=auth_path)
    canonical_raw = SOURCE_CANONICAL_PATH.read_bytes()
    canonical = json.loads(canonical_raw.decode("utf-8"))
    return {
        "sh09_stage": True, "manifest": manifest, "manifest_rule": dict(rule),
        "manifest_raw": manifest_raw, "canonical": canonical, "canonical_raw": canonical_raw,
        "document": canonical["documents"][0], "profile": profile["manifest"],
        "profile_sha256": profile["manifest_sha256"], "profile_packet": profile,
        "native_answers": native_answers, "snapshot": snapshot,
        "source_event_effective_day": event_day,
        "manifest_path": str(path.resolve()), "manifest_sha256": _sha(manifest_raw),
        "storage_partition": dict(auth["storage_partition"]), "staging_authorization": auth,
        "staging_authorization_sha256": auth_sha, "corpus_id": auth["storage_partition"]["corpus_id"],
        "version_id": auth["storage_partition"]["version_id"], "storage_period_end": auth["storage_partition"]["period_end_value"],
    }


def _database_alias_matches_authorization(alias: str, auth: Mapping[str, Any]) -> bool:
    try:
        if alias != "default":
            return False
        permitted = Path(str(auth["permitted_database_path"])).resolve()
        config = connections[alias].settings_dict
        return config.get("ENGINE") == "django.db.backends.sqlite3" and Path(str(config.get("NAME") or "")).resolve() == permitted
    except (KeyError, OSError, RuntimeError, TypeError, ValueError):
        return False


def verify_exact_sh09_staged_envelope(*, rule: Mapping[str, Any], profile: Mapping[str, Any], using: str) -> bool:
    try:
        from ai_knowledge.models import KnowledgeDocumentVersion
        auth, _, _ = _read_authorization()
        if not _database_alias_matches_authorization(using, auth):
            return False
        manifest_path = Path(str(rule.get("manifest_path") or ""))
        manifest_raw = manifest_path.read_bytes()
        manifest = json.loads(manifest_raw.decode("utf-8"))
        payload = build_sh09_import_payload(manifest_path, manifest_raw=manifest_raw, manifest=manifest, rule=rule)
        if payload["profile_packet"].get("manifest_sha256") != profile.get("manifest_sha256"):
            return False
        storage = auth["storage_partition"]
        rows = list(KnowledgeDocumentVersion.objects.using(using).select_related("document").filter(
            document__tenant_key=storage["tenant_key"], document__corpus_id=storage["corpus_id"],
            document__ticker=storage["storage_partition_ticker"], document__period_end=date.fromisoformat(storage["period_end_value"]),
            document__report_type=storage["report_type"], document__consolidated=storage["consolidated"],
        ))
        if len(rows) != 1:
            return False
        version, doc = rows[0], rows[0].document
        source_doc = payload["document"]
        source_uri = str(source_doc.get("source_uri") or "")
        source_file = Path(urlparse(source_uri).path).name
        metadata = expected_sh09_metadata(payload)
        return bool(
            source_file and doc.tenant_key == storage["tenant_key"] and doc.corpus_id == storage["corpus_id"]
            and doc.ticker == storage["storage_partition_ticker"] and doc.period_end == date.fromisoformat(storage["period_end_value"])
            and doc.report_type == storage["report_type"] and doc.consolidated is storage["consolidated"] and doc.language == "vi"
            and version.version_id == storage["version_id"] and version.source_sha256 == source_doc["source_sha256"]
            and version.content_sha256 == _sha(payload["canonical_raw"]) and version.source_uri == source_uri
            and version.source_file == source_file and version.page_count == 0
            and version.parser_version == "sh09-sqlite-stage/1" and version.normalizer_version == "sh09-sqlite-stage/1"
            and version.chunker_version == "sh09-sqlite-stage/1"
            and version.lifecycle == KnowledgeDocumentVersion.Lifecycle.STAGED
            and version.mechanical_acceptance == "pending" and version.retrieval_acceptance == "pending"
            and version.answer_acceptance == "pending" and version.is_active is False and version.published_at is None
            and version.source_metadata == metadata
            and "human_approval_sha256" not in metadata and "human_approval_id" not in metadata
        )
    except (AttributeError, KeyError, OSError, TypeError, ValueError, Sh09StageContractError, Sh09ChatError):
        return False
