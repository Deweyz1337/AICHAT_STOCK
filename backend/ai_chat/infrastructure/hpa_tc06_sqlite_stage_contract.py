from __future__ import annotations

import base64
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any, Mapping

from django.db import connections

ROOT = Path("D:/VSCode/AICHAT_STOCK")
OVERLAY = ROOT / "output/r3_g2_ui_20261008/full_runtime_enable001/hpa_tc06_ipo_adviser_chat_product_overlay003"
PRODUCT_PATH = ROOT / "output/r3_g2_ui_20261008/full_runtime_enable001/hpa_tc06_ipo_adviser_chat_product_overlay002/data/candidate_hpa_tc06_ipo_adviser_chat_product_manifest002.json"
PRODUCT_SHA256 = "575f7e620cb5364746326ac2a36dfa8431fb80fd23fd756d128757e331a83ef9"
DATA_PATH = ROOT / "output/r3_g2_ui_20261008/full_runtime_enable001/hpa_tc06_ipo_adviser_chat_candidate001/data/candidate_hpa_tc06_ipo_adviser_chat_manifest001.json"
DATA_SHA256 = "8e04f94418f0f9dc7212b35597bb97eaf1063545af622ef4b3f23aaa9323769d"
AUTH_PATH = ROOT / "output/r3_g2_ui_20261008/full_runtime_enable001/root_hpa_tc06_one_sqlite_stage_contract_authorization001.json"
AUTH_SHA256 = "130f50fe1efc763d93e1223cefad4d1c2d0bf09313f9643eb9b774c3ef22b656"
ROOT_LOCK_SHA256 = "137e88d7900eeb91641e54b2437b1e9873540ffb4bb67148a2e913252fa0e638"
ACCEPTANCE_SHA256 = "ec2d7fbdfd4aee2259a5d56bdaa5421232168fd846e57d831b8c48a74060b6c3"
SNAPSHOT_SCHEMA = "g2-ui-chat-snapshot/v1"


class HpaTc06StageError(ValueError):
    pass


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _read(path: Path, expected: str, label: str) -> tuple[bytes, dict[str, Any]]:
    try:
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HpaTc06StageError(f"{label}_unavailable") from exc
    if _sha(raw) != expected or not isinstance(value, dict):
        raise HpaTc06StageError(f"{label}_pin_mismatch")
    return raw, value


def _load_auth() -> tuple[bytes, dict[str, Any]]:
    raw, auth = _read(AUTH_PATH, AUTH_SHA256, "stage_authorization")
    storage = {
        "tenant_key": "public", "corpus_id": "g2-bounded-chat-test-20261007",
        "storage_partition_ticker": "TC06", "report_type": "g2_test_snapshot_tc06_hpa_named_ipo_source_adviser",
        "period_end_value": "2026-10-08", "consolidated": True,
        "period_end_is_semantic": False, "consolidated_is_semantic": False,
        "ticker_is_source_or_entity_identifier": False,
        "version_id": "g2ui-tc06-50c101a6916f1811bf8f8570f", "version_id_max_length": 71,
    }
    state = auth.get("expected_state")
    if (
        auth.get("schema") != "g2-root-tc06-one-bounded-sqlite-stage-contract-authorization/v1"
        or auth.get("status") != "AUTHORIZED_SCOPED_PRODUCT_IMPLEMENTATION_AND_ONE_PENDING_ENVELOPE_AFTER_ROOT_EXACT_REVIEW"
        or auth.get("storage_partition") != storage
        or auth.get("source_ticker") is not None or auth.get("native_query_ticker") is not None
        or auth.get("source_document_partition_ticker") is not None
        or auth.get("source_reporting_scope") != "unknown"
        or auth.get("ordinary_review_snapshot_must_be_exact") is not True
        or auth.get("native_full_packet_semantic_sha256") != "1eec64f45750e4cdce83ffed908998e2ba52da4b7d9228a4ba24cdb24040f223"
        or auth.get("postgresql_write_authorized") is not False
        or auth.get("general_schema_or_migration_authorized") is not False
        or auth.get("source_native_artifact_change_authorized") is not False
        or not isinstance(state, dict)
        or state.get("lifecycle") != "staged" or state.get("mechanical_acceptance") != "pending"
        or state.get("retrieval_acceptance") != "pending" or state.get("answer_acceptance") != "pending"
        or state.get("is_active") is not False or state.get("published_at") is not None
        or state.get("source_authority_status") != "NOT_VERIFIED"
        or state.get("factual_authority_verified") is not False
        or state.get("human_direct_fact_approval") is not False
        or state.get("complete_source_coverage") is not False
        or auth.get("actual_stage_requires_fresh_root_global_inventory_gate") is not True
        or auth.get("current_chat_accepted") is not False or auth.get("whole_code_accepted") is not False
    ):
        raise HpaTc06StageError("stage_authorization_scope_invalid")
    return raw, auth


def _load_profile():
    from ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract import _data_helper

    profile = _data_helper().load_profile()
    if profile.get("manifest_sha256") != DATA_SHA256:
        raise HpaTc06StageError("accepted_hpa_data_profile_changed")
    return profile


def _read_artifact(pin: Mapping[str, Any], label: str) -> tuple[bytes, Any]:
    if not isinstance(pin, Mapping) or not isinstance(pin.get("path"), str) or len(str(pin.get("sha256") or "")) != 64:
        raise HpaTc06StageError(f"{label}_pin_invalid")
    try:
        raw = Path(str(pin["path"])).read_bytes()
    except OSError as exc:
        raise HpaTc06StageError(f"{label}_unavailable") from exc
    if _sha(raw) != str(pin["sha256"]).lower():
        raise HpaTc06StageError(f"{label}_pin_mismatch")
    value: Any = raw
    if pin.get("format") == "json":
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HpaTc06StageError(f"{label}_invalid_json") from exc
    return raw, value


def _load_product(manifest_raw: bytes, manifest: Mapping[str, Any], rule: Mapping[str, Any]):
    auth_raw, auth = _load_auth()
    data_raw, data_manifest = _read(DATA_PATH, DATA_SHA256, "data_manifest")
    product = json.loads(manifest_raw.decode("utf-8"))
    if (
        _sha(manifest_raw) != PRODUCT_SHA256 or product != dict(manifest)
        or rule.get("filename") != PRODUCT_PATH.name or rule.get("sha256") != PRODUCT_SHA256
        or Path(str(rule.get("manifest_path") or "")).resolve() != PRODUCT_PATH.resolve()
        or rule.get("g2_hpa_tc06_ipo_adviser_chat") is not True
        or rule.get("chat_data_manifest_sha256") != DATA_SHA256
        or product.get("schema") != "g2-current-chat-source-product-manifest/v1"
        or product.get("candidate_status") != "INACTIVE_PENDING_ROOT_PRODUCT_REVIEW"
        or product.get("g2_hpa_tc06_ipo_adviser_chat") is not True
        or product.get("unit_key") != rule.get("unit_key")
        or product.get("storage_partition") != auth.get("storage_partition")
        or product.get("source_ticker") is not None or product.get("native_ticker") is not None
        or product.get("native_query_ticker") != "" or product.get("source_reporting_scope") != "unknown"
        or product.get("source_authority_status") != "NOT_VERIFIED"
        or product.get("factual_authority_verified") is not False or product.get("human_direct_fact_approval") is not False
        or product.get("coverage_status") != "partial" or product.get("complete_source_coverage") is not False
        or product.get("product_accepted") is not False or product.get("database_write") is not False or product.get("live_apply") is not False
        or product.get("data_manifest") != {"path": str(DATA_PATH.resolve()), "sha256": DATA_SHA256}
        or product.get("artifact_pins", {}).get("root_stage_authorization", {}).get("sha256") != AUTH_SHA256
        or product.get("artifact_pins", {}).get("root_data_lock", {}).get("sha256") != ROOT_LOCK_SHA256
        or product.get("artifact_pins", {}).get("source_native_formal_acceptance", {}).get("sha256") != ACCEPTANCE_SHA256
        or data_manifest.get("source_projection", {}).get("source_ticker") is not None
        or data_manifest.get("source_reporting_scope") != "unknown"
    ):
        raise HpaTc06StageError("hpa_product_or_data_manifest_invalid")
    return auth_raw, auth, data_raw, data_manifest


def _expected_snapshot(*, product_raw: bytes, manifest: Mapping[str, Any], rule: Mapping[str, Any], profile: Mapping[str, Any], auth_raw: bytes, auth: Mapping[str, Any]) -> dict[str, Any]:
    pins = manifest.get("artifact_pins")
    if not isinstance(pins, Mapping):
        raise HpaTc06StageError("product_artifact_pins_missing")
    loaded: dict[str, tuple[bytes, Any]] = {}
    for key in ("source_canonical", "native_answers", "native_config", "ordinary_review_bundle", "ordinary_review_index", "review_evidence_snapshot", "source_native_acceptance"):
        loaded[key] = _read_artifact(pins.get(key), key)
    canonical_raw, canonical = loaded["source_canonical"]
    _native_raw, native = loaded["native_answers"]
    _config_raw, config = loaded["native_config"]
    bundle_raw, bundle = loaded["ordinary_review_bundle"]
    review_raw, review_index = loaded["ordinary_review_index"]
    evidence_raw, evidence = loaded["review_evidence_snapshot"]
    acceptance_raw, acceptance = loaded["source_native_acceptance"]
    if canonical != profile["artifacts"].get("source_canonical") or native != profile["artifacts"].get("native_answers"):
        raise HpaTc06StageError("profile_packet_artifact_mismatch")
    if not isinstance(config, dict) or not isinstance(bundle, dict) or not isinstance(review_index, dict) or not isinstance(evidence, list) or not isinstance(acceptance, dict):
        raise HpaTc06StageError("review_or_native_config_invalid")
    if _sha(acceptance_raw) != ACCEPTANCE_SHA256 or acceptance.get("source_authority_status") != "NOT_VERIFIED" or acceptance.get("factual_authority_verified") is not False or acceptance.get("human_direct_fact_approval") is not False:
        raise HpaTc06StageError("formal_acceptance_semantics_invalid")
    document = canonical.get("documents", [None])[0] if isinstance(canonical.get("documents"), list) else None
    if not isinstance(document, dict) or document.get("id") != manifest.get("source_projection", {}).get("source_document_id"):
        raise HpaTc06StageError("single_source_document_binding_invalid")
    entrypoint = manifest.get("artifact_pins", {}).get("native_entrypoint")
    components = manifest.get("component_pins")
    if not isinstance(entrypoint, Mapping) or not isinstance(components, Mapping) or len(components) != 13:
        raise HpaTc06StageError("runtime_components_invalid")
    component_refs = {str(name): dict(pin) for name, pin in components.items()}
    for name, pin in component_refs.items():
        _read_artifact(pin, f"runtime_component:{name}")
    _read_artifact(entrypoint, "native_entrypoint")
    bundle_pin = pins["ordinary_review_bundle"]
    evidence_pin = pins["review_evidence_snapshot"]
    expected_config_components = {str(name): {"path": str(pin["path"]), "sha256": str(pin["sha256"]).lower()} for name, pin in components.items()}
    if (
        bundle.get("snapshot_as_of") != manifest.get("ordinary_review_snapshot_as_of")
        or config.get("review_bundle") != bundle_pin.get("path")
        or config.get("review_export_sha256") != review_index.get("review_export_sha256")
        or review_index.get("status") != "BOUNDED_SOURCE_REVIEW_EXPORTED_NATIVE_PENDING"
        or review_index.get("bundle_sha256") != _sha(bundle_raw)
        or review_index.get("review_evidence_snapshot_sha256") != _sha(evidence_raw)
        or review_index.get("canonical_sha256") != _sha(canonical_raw)
        or config.get("snapshot_at") != manifest.get("source_export_snapshot_at")
        or config.get("review_evidence_snapshot_path") != evidence_pin.get("path")
        or config.get("review_evidence_snapshot_sha256") != evidence_pin.get("sha256")
        or config.get("entrypoint_pin") != {"path": entrypoint.get("path"), "sha256": entrypoint.get("sha256")}
        or config.get("components") != expected_config_components
    ):
        raise HpaTc06StageError("ordinary_review_or_config_binding_invalid")
    query = manifest.get("queries")
    if query != [profile["manifest"]["native_projection"]["approved_query"]]:
        raise HpaTc06StageError("native_query_template_invalid")
    return {
        "schema": SNAPSHOT_SCHEMA,
        "manifest_sha256": _sha(product_raw),
        "canonical_sha256": _sha(canonical_raw),
        "manifest": dict(manifest),
        "storage_partition": dict(auth["storage_partition"]),
        "manifest_source": {"filename": PRODUCT_PATH.name, "sha256": _sha(product_raw), "base64": base64.b64encode(product_raw).decode("ascii")},
        "unit_key": str(rule["unit_key"]),
        "canonical": {"sha256": _sha(canonical_raw), "base64": base64.b64encode(canonical_raw).decode("ascii")},
        "review_bundle": {"sha256": _sha(bundle_raw), "base64": base64.b64encode(bundle_raw).decode("ascii")},
        "review_bundle_path": str(bundle_pin["path"]),
        "review_export_sha256": config.get("review_export_sha256"),
        "external_evidence": {"path": str(evidence_pin["path"]), "sha256": str(evidence_pin["sha256"]).lower()},
        "query_templates": list(query),
        "review_snapshot_at": str(bundle["snapshot_as_of"]),
        "native_snapshot_at": str(config["snapshot_at"]),
        "entrypoint": dict(entrypoint),
        "components": component_refs,
        "formal_source_native_acceptance": {"path": str(pins["source_native_formal_acceptance"]["path"]), "sha256": _sha(acceptance_raw), "base64": base64.b64encode(acceptance_raw).decode("ascii")},
        "staging_authorization": {"path": str(AUTH_PATH), "sha256": _sha(auth_raw), "status": auth.get("status"), "human_direct_fact_approval": False},
        "source_ticker": None, "native_source_ticker": None, "source_document_partition_ticker": None,
        "source_document_partition_is_role_entity_alias": False, "source_reporting_scope": "unknown",
        "source_only": True, "synthetic_only": False,
        "factual_authority_verified": False, "source_authority_status": "NOT_VERIFIED",
        "complete_source_coverage": False, "coverage_status": "partial",
        "lifecycle": "staged", "is_active": False,
        "source_observed_as_of": None, "source_document_observed_as_of": None,
        "source_known_as_of": None, "source_publication_at": None,
        "valid_from": None, "valid_to": None,
        "source_document_temporal": document.get("temporal"),
        "storage_period_end_is_semantic": False, "storage_consolidated_is_semantic": False,
    }


def build_hpa_tc06_import_payload(manifest_path: str | Path, *, manifest_raw: bytes, manifest: dict[str, Any], rule: Mapping[str, Any]) -> dict[str, Any]:
    auth_raw, auth = _load_auth()
    path = Path(manifest_path)
    _load_product(manifest_raw, manifest, rule)
    if path.resolve() != PRODUCT_PATH.resolve():
        raise HpaTc06StageError("product_manifest_path_invalid")
    profile = _load_profile()
    snapshot = _expected_snapshot(product_raw=manifest_raw, manifest=manifest, rule=rule, profile=profile, auth_raw=auth_raw, auth=auth)
    canonical_raw = base64.b64decode(snapshot["canonical"]["base64"], validate=True)
    document = profile["artifacts"]["source_canonical"]["documents"][0]
    return {
        "hpa_tc06_stage": True, "manifest": dict(manifest), "manifest_rule": dict(rule), "manifest_raw": manifest_raw,
        "canonical": profile["artifacts"]["source_canonical"], "canonical_raw": canonical_raw,
        "native_answers": profile["artifacts"]["native_answers"], "document": document,
        "profile_packet": profile, "profile_sha256": profile["manifest_sha256"], "snapshot": snapshot,
        "manifest_path": str(path.resolve()), "manifest_sha256": _sha(manifest_raw),
        "storage_partition": dict(auth["storage_partition"]), "staging_authorization": auth,
        "staging_authorization_sha256": _sha(auth_raw), "corpus_id": auth["storage_partition"]["corpus_id"],
        "version_id": auth["storage_partition"]["version_id"], "storage_period_end": auth["storage_partition"]["period_end_value"],
    }


def expected_hpa_tc06_metadata(payload: Mapping[str, Any]) -> dict[str, Any]:
    profile = payload["profile_packet"]
    manifest = payload["manifest"]
    snapshot = payload["snapshot"]
    document = payload["document"]
    selected = manifest.get("selected_record_ids")
    if not isinstance(selected, list) or len(selected) != 1:
        raise HpaTc06StageError("selected_source_record_scope_invalid")
    product_sha = _sha(payload["manifest_raw"])
    return {
        "source_document_id": document["id"], "source_version_id": document["source_version_id"],
        "source_document_ids": [document["id"]], "source_version_ids": [document["source_version_id"]],
        "approved_manifest_sha256": product_sha, "test_unit_key": payload["manifest_rule"]["unit_key"],
        "source_time_basis": "source_disclosed_named_advisory_designation",
        "source_ticker": None, "g2_native_source_ticker": None, "g2_ui_partition_ticker": "TC06",
        "native_query_ticker": "", "source_document_partition_ticker": None,
        "source_document_partition_is_role_entity_alias": False, "source_reporting_scope": "unknown",
        "source_authority_status": "NOT_VERIFIED", "factual_authority_verified": False,
        "complete_source_coverage": False, "human_direct_fact_approval": False,
        "staging_authorization_sha256": payload["staging_authorization_sha256"],
        "hpa_tc06_profile_manifest_sha256": profile["manifest_sha256"],
        "source_observed_as_of": None, "source_document_observed_as_of": None,
        "source_known_as_of": None, "source_publication_at": None,
        "observed_as_of": None, "publication_at": None, "valid_from": None, "valid_to": None,
        "source_document_temporal": document.get("temporal"),
        "source_reporting_scope_semantic": "unknown",
        "storage_period_end_is_semantic": False, "storage_consolidated_is_semantic": False,
        "coverage_status": "partial", "selected_record_ids": list(selected),
        "g2_ui_snapshots_by_manifest": {product_sha: snapshot}, "g2_ui_snapshot": snapshot,
    }


def _db_alias_authorized(alias: str, auth: Mapping[str, Any]) -> bool:
    try:
        if alias != "default":
            return False
        config = connections[alias].settings_dict
        expected = Path(str(auth["permitted_database_path"])).resolve()
        return config.get("ENGINE") == "django.db.backends.sqlite3" and Path(str(config.get("NAME") or "")).resolve() == expected
    except (KeyError, OSError, RuntimeError, TypeError, ValueError):
        return False


def verify_exact_hpa_tc06_staged_envelope(*, rule: Mapping[str, Any], profile: Mapping[str, Any], using: str) -> bool:
    try:
        from ai_knowledge.models import KnowledgeDocumentVersion

        _auth_raw, auth = _load_auth()
        if not _db_alias_authorized(using, auth):
            return False
        raw = PRODUCT_PATH.read_bytes()
        if _sha(raw) != PRODUCT_SHA256:
            return False
        manifest = json.loads(raw.decode("utf-8"))
        payload = build_hpa_tc06_import_payload(PRODUCT_PATH, manifest_raw=raw, manifest=manifest, rule=rule)
        if payload["profile_sha256"] != profile.get("manifest_sha256"):
            return False
        storage = auth["storage_partition"]
        rows = list(KnowledgeDocumentVersion.objects.using(using).select_related("document").filter(
            document__tenant_key=storage["tenant_key"], document__corpus_id=storage["corpus_id"],
            document__ticker=storage["storage_partition_ticker"],
            document__period_end=date.fromisoformat(storage["period_end_value"]),
            document__report_type=storage["report_type"], document__consolidated=storage["consolidated"],
            version_id=storage["version_id"], lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
            mechanical_acceptance="pending", retrieval_acceptance="pending", answer_acceptance="pending",
            is_active=False, published_at__isnull=True,
        ))
        if len(rows) != 1:
            return False
        version = rows[0]
        document = version.document
        source_doc = payload["document"]
        source_file = Path(str(source_doc.get("source_uri") or "").replace("\\", "/").split("/")[-1]).name
        expected_metadata = expected_hpa_tc06_metadata(payload)
        snapshot = (version.source_metadata.get("g2_ui_snapshots_by_manifest") or {}).get(PRODUCT_SHA256)
        return bool(
            snapshot == payload["snapshot"] and version.source_metadata == expected_metadata
            and document.tenant_key == storage["tenant_key"] and document.corpus_id == storage["corpus_id"]
            and document.ticker == storage["storage_partition_ticker"] and document.report_type == storage["report_type"]
            and document.period_end == date.fromisoformat(storage["period_end_value"]) and document.consolidated is True
            and version.version_id == storage["version_id"] and version.source_sha256 == source_doc["source_sha256"]
            and version.content_sha256 == _sha(payload["canonical_raw"]) and version.source_uri == source_doc["source_uri"]
            and version.source_file == source_file and version.page_count == 0
            and version.parser_version == "hpa-tc06-sqlite-stage/1"
            and version.normalizer_version == version.chunker_version == "hpa-tc06-sqlite-stage/1"
            and version.lifecycle == KnowledgeDocumentVersion.Lifecycle.STAGED
            and version.mechanical_acceptance == version.retrieval_acceptance == version.answer_acceptance == "pending"
            and version.is_active is False and version.published_at is None
        )
    except (AttributeError, KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
        return False
