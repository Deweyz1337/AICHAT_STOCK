"""Pending-only SQLite envelope contract for the accepted TC05 chat unit."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any, Mapping

from django.conf import settings
from django.db import connections

ROOT = Path("D:/VSCode/AICHAT_STOCK")
OVERLAY = ROOT / "output/r3_g2_ui_20261007/full_runtime_enable001/tc05_msn_arrangers_chat_product_overlay001"
PRODUCT_PATH = OVERLAY / "data/candidate_tc05_msn_arrangers_chat_product_manifest001.json"
PRODUCT_SHA256 = "e931395e1005fd168d34fa2dade7549c80f3b994ec9440ba98f50d05f9158b69"
DATA_PATH = ROOT / "output/r3_g2_ui_20261007/full_runtime_enable001/tc05_msn_arrangers_chat_candidate001/data/candidate_tc05_msn_five_arrangers_chat_manifest002.json"
DATA_SHA256 = "18fe6ddb23add3646edbb67c82369a8435166caf6237fff2a4405fdf4ac5937c"
STAGE_AUTH_PATH = ROOT / "output/r3_g2_ui_20261007/full_runtime_enable001/root_tc05_five_sqlite_stage_contract_authorization001.json"
STAGE_AUTH_SHA256 = "0b19d031b9639bbbac9b80105f36ce14c1ba9647df3be324ab2c3bd39cfc92a2"
ACCEPTANCE_SHA256 = "577f02f0927dc492865d57fd93a372c2a2b60104c41bc01a6af765bb43704f58"
SNAPSHOT_SCHEMA = "g2-ui-chat-snapshot/v1"


class TC05StageContractError(ValueError):
    pass


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _read_json(path: Path, expected: str, label: str) -> tuple[bytes, dict[str, Any]]:
    try:
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TC05StageContractError(f"{label}_unreadable") from exc
    if _sha(raw) != expected or not isinstance(value, dict):
        raise TC05StageContractError(f"{label}_pin_mismatch")
    return raw, value


def _load_auth() -> tuple[bytes, dict[str, Any]]:
    raw, auth = _read_json(STAGE_AUTH_PATH, STAGE_AUTH_SHA256, "stage_authorization")
    storage = auth.get("storage_partition")
    expected_storage = {
        "tenant_key": "public", "corpus_id": "g2-bounded-chat-test-20261007",
        "storage_partition_ticker": "TC05", "report_type": "g2_test_snapshot_tc05_msn_named_five_arrangers",
        "period_end_value": "2026-10-08", "consolidated": True,
        "period_end_is_semantic": False, "consolidated_is_semantic": False,
        "ticker_is_source_or_entity_identifier": False,
        "version_id": "g2ui-tc05-8b07921ab2343a6d97b94249d6b95", "version_id_max_length": 71,
    }
    state = auth.get("expected_state")
    if (
        auth.get("status") != "AUTHORIZED_SCOPED_PRODUCT_IMPLEMENTATION_AND_ONE_PENDING_ENVELOPE_AFTER_ROOT_EXACT_REVIEW"
        or storage != expected_storage
        or auth.get("source_ticker") != "MSN"
        or auth.get("native_query_ticker") != "MSN"
        or auth.get("source_document_partition_ticker") != "MSN"
        or auth.get("source_document_partition_is_role_entity_alias") is not False
        or auth.get("source_reporting_scope") != "unknown"
        or auth.get("source_known_as_of") is not None
        or auth.get("source_publication_at") is not None
        or auth.get("valid_from") is not None or auth.get("valid_to") is not None
        or auth.get("postgresql_write_authorized") is not False
        or auth.get("general_schema_or_migration_authorized") is not False
        or auth.get("source_native_artifact_change_authorized") is not False
        or not isinstance(state, dict)
        or state.get("lifecycle") != "staged"
        or state.get("mechanical_acceptance") != "pending"
        or state.get("retrieval_acceptance") != "pending"
        or state.get("answer_acceptance") != "pending"
        or state.get("is_active") is not False or state.get("published_at") is not None
        or state.get("source_authority_status") != "NOT_VERIFIED"
        or state.get("factual_authority_verified") is not False
        or state.get("human_direct_fact_approval") is not False
        or state.get("complete_source_coverage") is not False
        or auth.get("existing_79_envelopes_must_remain_unchanged") is not True
        or auth.get("expected_before_envelopes") != 79 or auth.get("expected_after_envelopes") != 80
        or auth.get("expected_before_physical_document_versions") != 28
        or auth.get("expected_after_physical_document_versions") != 29
    ):
        raise TC05StageContractError("stage_authorization_scope_invalid")
    return raw, auth


def _load_profile():
    from ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract import _data_adapter

    profile = _data_adapter().load_verified_profile()
    if profile.get("manifest_sha256") != DATA_SHA256:
        raise TC05StageContractError("accepted_data_manifest_changed")
    return profile


def _read_artifact(pin: Mapping[str, Any], label: str) -> tuple[bytes, Any]:
    if not isinstance(pin, Mapping) or not isinstance(pin.get("path"), str) or len(str(pin.get("sha256") or "")) != 64:
        raise TC05StageContractError(f"{label}_pin_invalid")
    path = Path(str(pin["path"]))
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise TC05StageContractError(f"{label}_unavailable") from exc
    if _sha(raw) != str(pin["sha256"]).lower():
        raise TC05StageContractError(f"{label}_pin_mismatch")
    value: Any = raw
    if pin.get("format") == "json":
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TC05StageContractError(f"{label}_invalid_json") from exc
    return raw, value


def _validate_product(manifest: Mapping[str, Any], path: Path, rule: Mapping[str, Any], profile: Mapping[str, Any], auth: Mapping[str, Any]) -> None:
    storage = auth["storage_partition"]
    manifest_path = Path(str(rule.get("manifest_path") or ""))
    if (
        path.resolve() != PRODUCT_PATH.resolve() or path.name != PRODUCT_PATH.name
        or manifest_path.resolve() != path.resolve()
        or rule.get("filename") != path.name or rule.get("sha256") != PRODUCT_SHA256
        or rule.get("g2_tc05_msn_arrangers_chat") is not True
        or rule.get("chat_data_manifest_path") != str(DATA_PATH)
        or rule.get("chat_data_manifest_sha256") != DATA_SHA256
        or rule.get("unit_key") != manifest.get("unit_key")
        or manifest.get("schema") != "g2-current-chat-source-product-manifest/v1"
        or manifest.get("candidate_status") != "INACTIVE_PENDING_ROOT_PRODUCT_REVIEW"
        or manifest.get("g2_tc05_msn_arrangers_chat") is not True
        or manifest.get("current_chat_accepted") is not False
        or manifest.get("staging_authorized") is not False
        or manifest.get("storage_partition") != storage
        or manifest.get("source_ticker") != "MSN"
        or manifest.get("native_ticker") != "MSN"
        or manifest.get("source_reporting_scope") != "unknown"
        or manifest.get("source_authority_status") != "NOT_VERIFIED"
        or manifest.get("factual_authority_verified") is not False
        or manifest.get("human_direct_fact_approval") is not False
        or manifest.get("coverage_status") != "partial"
        or manifest.get("complete_source_coverage") is not False
        or manifest.get("ordinary_review_snapshot_as_of") != "2026-10-07T13:09:10.368386+00:00"
        or manifest.get("native_projection", {}).get("claim_count") != 5
        or manifest.get("native_projection", {}).get("citation_count") != 25
        or profile.get("manifest_sha256") != DATA_SHA256
    ):
        raise TC05StageContractError("product_manifest_or_rule_invalid")
    if manifest.get("artifact_pins", {}).get("source_canonical", {}).get("sha256") != auth.get("source_canonical", {}).get("sha256"):
        raise TC05StageContractError("source_canonical_stage_pin_mismatch")
    if manifest.get("artifact_pins", {}).get("native_answers", {}).get("sha256") != auth.get("native_answers", {}).get("sha256"):
        raise TC05StageContractError("native_answers_stage_pin_mismatch")
    acceptance_pin = manifest.get("artifact_pins", {}).get("source_native_acceptance", {})
    if acceptance_pin.get("sha256") != ACCEPTANCE_SHA256 or acceptance_pin.get("sha256") != auth.get("source_native_acceptance", {}).get("sha256"):
        raise TC05StageContractError("formal_acceptance_pin_mismatch")


def _expected_snapshot(*, product_path: Path, product_raw: bytes, manifest: dict[str, Any], rule: Mapping[str, Any], profile: Mapping[str, Any], auth_raw: bytes, auth: Mapping[str, Any]) -> dict[str, Any]:
    pins = manifest.get("artifact_pins")
    if not isinstance(pins, Mapping):
        raise TC05StageContractError("artifact_pins_missing")
    loaded: dict[str, tuple[bytes, Any]] = {}
    for key in ("source_canonical", "native_answers", "native_config", "ordinary_review_bundle", "ordinary_review_index", "review_evidence_snapshot", "source_native_acceptance"):
        raw, value = _read_artifact(pins.get(key), key)
        loaded[key] = (raw, value)
    canonical_raw, canonical = loaded["source_canonical"]
    _answers_raw, native_answers = loaded["native_answers"]
    _config_raw, native_config = loaded["native_config"]
    bundle_raw, bundle = loaded["ordinary_review_bundle"]
    _review_index_raw, review_index = loaded["ordinary_review_index"]
    evidence_raw, evidence = loaded["review_evidence_snapshot"]
    acceptance_raw, acceptance = loaded["source_native_acceptance"]
    if canonical != profile["artifacts"].get("source_canonical") or native_answers != profile["artifacts"].get("native_answers"):
        raise TC05StageContractError("verified_profile_artifacts_mismatch")
    if not isinstance(bundle, dict) or not isinstance(review_index, dict) or not isinstance(evidence, list) or not isinstance(acceptance, dict):
        raise TC05StageContractError("ordinary_review_or_acceptance_artifact_invalid")
    if _sha(acceptance_raw) != ACCEPTANCE_SHA256 or acceptance.get("source_authority_status") != "NOT_VERIFIED" or acceptance.get("human_direct_fact_approval") is not False:
        raise TC05StageContractError("formal_acceptance_semantics_invalid")
    canonical_doc = canonical.get("documents", [])
    source_doc = canonical_doc[0] if len(canonical_doc) == 1 else None
    if not isinstance(source_doc, dict) or source_doc.get("id") != manifest.get("source_projection", {}).get("source_document_id"):
        raise TC05StageContractError("single_source_document_binding_invalid")
    native_config = native_config if isinstance(native_config, dict) else {}
    entrypoint_pin = manifest.get("entrypoint")
    components = manifest.get("component_pins")
    if not isinstance(entrypoint_pin, Mapping) or not isinstance(components, Mapping) or len(components) != 13:
        raise TC05StageContractError("runtime_component_pins_invalid")
    component_refs: dict[str, dict[str, str]] = {}
    for name, pin in components.items():
        _read_artifact(pin, f"runtime_component:{name}")
        # Retain the complete declaration, including format, so the worker
        # can compare the manifest and transported pin mappings exactly.
        component_refs[str(name)] = dict(pin)
    _read_artifact(entrypoint_pin, "native_entrypoint")
    config_components = native_config.get("components") if isinstance(native_config, dict) else None
    expected_config_components = {
        str(name): {"path": str(pin["path"]), "sha256": str(pin["sha256"]).lower()}
        for name, pin in components.items()
    }
    bundle_pin = pins["ordinary_review_bundle"]
    evidence_pin = pins["review_evidence_snapshot"]
    if (
        not isinstance(native_config, dict)
        or bundle.get("snapshot_as_of") != manifest.get("ordinary_review_snapshot_as_of")
        or native_config.get("review_bundle") != bundle_pin.get("path")
        or native_config.get("review_export_sha256") != review_index.get("review_export_sha256")
        or review_index.get("status") != "BOUNDED_SOURCE_REVIEW_EXPORTED_NATIVE_PENDING"
        or review_index.get("bundle_sha256") != _sha(bundle_raw)
        or review_index.get("review_evidence_snapshot_sha256") != _sha(evidence_raw)
        or review_index.get("canonical_sha256") != _sha(canonical_raw)
        or native_config.get("snapshot_at") != "2026-10-07T00:00:00+00:00"
        or native_config.get("review_evidence_snapshot_path") != evidence_pin.get("path")
        or native_config.get("review_evidence_snapshot_sha256") != evidence_pin.get("sha256")
        or native_config.get("entrypoint_pin") != {"path": entrypoint_pin.get("path"), "sha256": entrypoint_pin.get("sha256")}
        or config_components != expected_config_components
    ):
        raise TC05StageContractError("ordinary_review_or_config_binding_invalid")
    query = manifest.get("approved_native_query")
    if not isinstance(query, dict) or query != profile["manifest"].get("approved_native_query"):
        raise TC05StageContractError("approved_query_template_changed")
    storage = dict(auth["storage_partition"])
    snapshot = {
        "schema": SNAPSHOT_SCHEMA,
        "manifest_sha256": _sha(product_raw),
        "canonical_sha256": _sha(canonical_raw),
        "manifest": manifest,
        "storage_partition": storage,
        "manifest_source": {"filename": product_path.name, "sha256": _sha(product_raw), "base64": base64.b64encode(product_raw).decode("ascii")},
        "unit_key": str(rule["unit_key"]),
        "canonical": {"sha256": _sha(canonical_raw), "base64": base64.b64encode(canonical_raw).decode("ascii")},
        "review_bundle": {"sha256": _sha(bundle_raw), "base64": base64.b64encode(bundle_raw).decode("ascii")},
        "review_bundle_path": str(bundle_pin["path"]),
        "review_export_sha256": native_config.get("review_export_sha256"),
        "external_evidence": {"path": str(evidence_pin["path"]), "sha256": str(evidence_pin["sha256"]).lower()},
        "query_templates": [query],
        "review_snapshot_at": str(bundle["snapshot_as_of"]),
        "native_snapshot_at": str(native_config["snapshot_at"]),
        "entrypoint": dict(entrypoint_pin),
        "components": component_refs,
        "formal_source_native_acceptance": {"path": str(pins["source_native_acceptance"]["path"]), "sha256": _sha(acceptance_raw), "base64": base64.b64encode(acceptance_raw).decode("ascii")},
        "staging_authorization": {"path": str(STAGE_AUTH_PATH), "sha256": _sha(auth_raw), "status": auth.get("status"), "human_direct_fact_approval": False},
        "source_ticker": "MSN", "native_source_ticker": "MSN", "source_document_partition_ticker": "MSN",
        "source_document_partition_is_role_entity_alias": False, "source_reporting_scope": "unknown",
        "synthetic_only": False, "source_only": True,
        "factual_authority_verified": False, "source_authority_status": "NOT_VERIFIED",
        "complete_source_coverage": False, "coverage_status": "partial",
        "lifecycle": "staged", "is_active": False,
        "source_observed_as_of": None, "source_document_observed_as_of": None,
        "source_known_as_of": None, "source_publication_at": None,
        "valid_from": None, "valid_to": None,
    }
    return snapshot


def build_tc05_import_payload(manifest_path: str | Path, *, manifest_raw: bytes, manifest: dict[str, Any], rule: Mapping[str, Any]) -> dict[str, Any]:
    auth_raw, auth = _load_auth()
    path = Path(manifest_path)
    if _sha(manifest_raw) != PRODUCT_SHA256 or json.loads(manifest_raw.decode("utf-8")) != manifest:
        raise TC05StageContractError("product_manifest_pin_invalid")
    profile = _load_profile()
    _validate_product(manifest, path, rule, profile, auth)
    snapshot = _expected_snapshot(product_path=path, product_raw=manifest_raw, manifest=manifest, rule=rule, profile=profile, auth_raw=auth_raw, auth=auth)
    canonical_raw = base64.b64decode(snapshot["canonical"]["base64"], validate=True)
    source_doc = profile["artifacts"]["source_canonical"]["documents"][0]
    return {
        "tc05_stage": True, "manifest": manifest, "manifest_rule": dict(rule), "manifest_raw": manifest_raw,
        "canonical": profile["artifacts"]["source_canonical"], "canonical_raw": canonical_raw,
        "native_answers": profile["artifacts"]["native_answers"],
        "document": source_doc, "profile_packet": profile, "profile_sha256": profile["manifest_sha256"],
        "snapshot": snapshot, "manifest_path": str(path.resolve()), "manifest_sha256": _sha(manifest_raw),
        "storage_partition": dict(auth["storage_partition"]), "staging_authorization": auth,
        "staging_authorization_sha256": _sha(auth_raw), "corpus_id": auth["storage_partition"]["corpus_id"],
        "version_id": auth["storage_partition"]["version_id"], "storage_period_end": auth["storage_partition"]["period_end_value"],
    }


def expected_tc05_metadata(payload: Mapping[str, Any]) -> dict[str, Any]:
    profile = payload["profile_packet"]
    manifest_sha = _sha(payload["manifest_raw"])
    snapshot = payload["snapshot"]
    doc = payload["document"]
    selected = payload["manifest"].get("selected_record_ids")
    if not isinstance(selected, list) or len(selected) != 5:
        raise TC05StageContractError("selected_source_assertion_set_invalid")
    return {
        "source_document_id": doc["id"], "source_version_id": doc["source_version_id"],
        "source_document_ids": [doc["id"]], "source_version_ids": [doc["source_version_id"]],
        "approved_manifest_sha256": manifest_sha, "test_unit_key": payload["manifest_rule"]["unit_key"],
        "source_time_basis": "source_disclosed_named_arranger_designation",
        "source_ticker": "MSN", "g2_native_source_ticker": "MSN", "g2_ui_partition_ticker": "TC05",
        "native_query_ticker": "MSN", "source_document_partition_ticker": "MSN",
        "source_document_partition_is_role_entity_alias": False, "source_reporting_scope": "unknown",
        "source_authority_status": "NOT_VERIFIED", "factual_authority_verified": False,
        "complete_source_coverage": False, "human_direct_fact_approval": False,
        "staging_authorization_sha256": payload["staging_authorization_sha256"],
        "tc05_profile_manifest_sha256": profile["manifest_sha256"],
        "source_observed_as_of": None, "source_document_observed_as_of": None,
        "source_known_as_of": None, "source_publication_at": None,
        "observed_as_of": None, "publication_at": None, "valid_from": None, "valid_to": None,
        "coverage_status": "partial", "selected_record_ids": list(selected),
        "g2_ui_snapshots_by_manifest": {manifest_sha: snapshot}, "g2_ui_snapshot": snapshot,
    }


def _database_alias_matches_authorization(alias: str, auth: Mapping[str, Any]) -> bool:
    try:
        if alias != "default":
            return False
        config = connections[alias].settings_dict
        expected = Path(str(auth["permitted_database_path"])).resolve()
        return config.get("ENGINE") == "django.db.backends.sqlite3" and Path(str(config.get("NAME") or "")).resolve() == expected
    except (KeyError, OSError, RuntimeError, TypeError, ValueError):
        return False


def verify_exact_tc05_staged_envelope(*, rule: Mapping[str, Any], profile: Mapping[str, Any], using: str) -> bool:
    try:
        from ai_knowledge.models import KnowledgeDocumentVersion
        auth_raw, auth = _load_auth()
        if not _database_alias_matches_authorization(using, auth):
            return False
        path = Path(str(rule.get("manifest_path") or ""))
        raw = path.read_bytes()
        if _sha(raw) != PRODUCT_SHA256:
            return False
        manifest = json.loads(raw.decode("utf-8"))
        payload = build_tc05_import_payload(path, manifest_raw=raw, manifest=manifest, rule=rule)
        if payload["profile_sha256"] != profile.get("manifest_sha256"):
            return False
        storage = auth["storage_partition"]
        rows = list(KnowledgeDocumentVersion.objects.using(using).select_related("document").filter(
            document__tenant_key=storage["tenant_key"], document__corpus_id=storage["corpus_id"],
            document__ticker=storage["storage_partition_ticker"],
            document__period_end=date.fromisoformat(storage["period_end_value"]),
            document__report_type=storage["report_type"], document__consolidated=storage["consolidated"],
        ))
        if len(rows) != 1:
            return False
        version = rows[0]
        document = version.document
        doc = payload["document"]
        metadata = expected_tc05_metadata(payload)
        source_file = Path(str(doc.get("source_uri") or "").replace("\\", "/").split("/")[-1]).name
        return bool(
            document.tenant_key == storage["tenant_key"] and document.corpus_id == storage["corpus_id"]
            and document.ticker == storage["storage_partition_ticker"]
            and document.period_end == date.fromisoformat(storage["period_end_value"])
            and document.report_type == storage["report_type"] and document.consolidated is storage["consolidated"]
            and version.version_id == storage["version_id"] and version.source_sha256 == doc["source_sha256"]
            and version.content_sha256 == _sha(payload["canonical_raw"]) and version.source_uri == doc["source_uri"]
            and version.source_file == source_file and version.page_count == 0
            and version.parser_version == "tc05-sqlite-stage/1" and version.source_metadata == metadata
            and version.lifecycle == KnowledgeDocumentVersion.Lifecycle.STAGED
            and version.mechanical_acceptance == version.retrieval_acceptance == version.answer_acceptance == "pending"
            and version.is_active is False and version.published_at is None
            and document.language == "vi"
        )
    except (AttributeError, KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
        return False
