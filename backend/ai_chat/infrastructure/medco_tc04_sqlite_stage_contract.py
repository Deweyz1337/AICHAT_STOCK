"""Closed, pending-only SQLite envelope contract for Medco TC04."""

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

from ai_chat.infrastructure.medco_tc04_guarantee_chat_contract import load_profile, validate_native_packet

STAGE_AUTH_RELATIVE_PATH = Path("output", "r3_g2_ui_20261007", "full_runtime_enable001", "root_medco_one_sqlite_stage_contract_authorization002.json")
STAGE_AUTH_SHA256 = "ee8cc68bb422f894d02f2199b910ca389d0ca538660f01eb7e69347482901b09"
PRODUCT_MANIFEST_FILENAME = "candidate_medco_tc04_guarantee_chat_product_manifest002.json"
PRODUCT_MANIFEST_SHA256 = "5fac44c980e9add675cfbe6aa7ddc2cb85cfdcb98273005d66659ab314f6fce7"
DATA_MANIFEST_SHA256 = "1225b164db1fe372572c472dc2ce1951ae2582ebb60543fd3b333616fcf8b43b"
NATIVE_PACKET_SHA256 = "30b46800344cde21d23130711a4d1dd96af10eef3e17e777b03ea3ca84ab2849"
SOURCE_CANONICAL_SHA256 = "180ad1fecc448f9dfb990d3eaa1dd2866902e896021124005ffa1a582ba5a38b"
FORMAL_ACCEPTANCE_SHA256 = "daa3359e4ad2587b5c0f98947aa1837210e955aff3cd65a02d67fe4ff363a294"
SNAPSHOT_SCHEMA = "g2-ui-chat-snapshot/v1"


class MedcoTC04StageContractError(ValueError):
    pass


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _root() -> Path:
    return Path(settings.BASE_DIR).resolve().parent


def _read_json(path: Path, expected_sha: str, label: str) -> tuple[bytes, dict[str, Any]]:
    try:
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MedcoTC04StageContractError(f"{label}_unreadable") from exc
    if _sha(raw) != expected_sha or not isinstance(value, dict):
        raise MedcoTC04StageContractError(f"{label}_pin_mismatch")
    return raw, value


def _read_auth() -> tuple[dict[str, Any], str, Path]:
    root = _root()
    path = (root / STAGE_AUTH_RELATIVE_PATH).resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise MedcoTC04StageContractError("stage_auth_path_invalid") from exc
    raw, auth = _read_json(path, STAGE_AUTH_SHA256, "stage_auth")
    storage, state = auth.get("storage_partition"), auth.get("expected_state")
    if (
        auth.get("schema") != "g2-root-one-medco-guarantee-sqlite-stage-contract-authorization/v1"
        or auth.get("status") != "AUTHORIZED_SCOPED_PRODUCT_IMPLEMENTATION_AND_ONE_PENDING_ENVELOPE_AFTER_ROOT_EXACT_REVIEW"
        or auth.get("caller_ticker") is not None
        or auth.get("native_query_ticker") != ""
        or auth.get("source_document_partition_ticker") is not None
        or auth.get("source_document_partition_is_role_entity_alias") is not False
        or auth.get("source_known_as_of") is not None
        or auth.get("source_publication_at") is not None
        or auth.get("valid_from") is not None or auth.get("valid_to") is not None
        or auth.get("source_doc_leaf_clocks_all_unknown") is not True
        or auth.get("nonmonetary_assertion_no_synthetic_amounts") is not True
        or auth.get("postgresql_write_authorized") is not False
        or auth.get("general_schema_or_migration_authorized") is not False
        or auth.get("source_native_artifact_change_authorized") is not False
        or auth.get("live_importer_and_runtime_apply_require_root_exact_review") is not True
        or auth.get("actual_stage_requires_root_candidate_gate") is not True
        or auth.get("existing_77_envelopes_must_remain_unchanged") is not True
        or auth.get("expected_before_envelopes") != 77 or auth.get("expected_after_envelopes") != 78
        or auth.get("expected_before_physical_document_versions") != 26
        or auth.get("expected_after_physical_document_versions") != 27
        or not isinstance(storage, dict)
        or storage != {
            "tenant_key": "public", "corpus_id": "g2-bounded-chat-test-20261007",
            "storage_partition_ticker": "TC04", "report_type": "g2_test_snapshot_tc04_guarantee",
            "period_end_value": "2026-10-07", "consolidated": True,
            "period_end_is_semantic": False, "consolidated_is_semantic": False,
            "ticker_is_source_or_entity_identifier": False,
            "version_id": "g2ui-tc04-180ad1fecc448f9dfb990d3eaa1dd286", "version_id_max_length": 71,
        }
        or not isinstance(state, dict)
        or state.get("lifecycle") != "staged" or state.get("mechanical_acceptance") != "pending"
        or state.get("retrieval_acceptance") != "pending" or state.get("answer_acceptance") != "pending"
        or state.get("is_active") is not False or state.get("published_at") is not None
        or state.get("source_authority_status") != "NOT_VERIFIED"
        or state.get("factual_authority_verified") is not False
        or state.get("human_direct_fact_approval") is not False
        or state.get("complete_source_coverage") is not False
    ):
        raise MedcoTC04StageContractError("stage_auth_scope_invalid")
    return auth, _sha(raw), path


def _profile_artifact(profile: Mapping[str, Any], key: str, expected_sha: str) -> tuple[bytes, Any]:
    pin = profile["manifest"]["artifact_pins"][key]
    raw = Path(str(pin["path"])).read_bytes()
    if _sha(raw) != expected_sha or str(pin.get("sha256") or "").lower() != expected_sha:
        raise MedcoTC04StageContractError(f"profile_artifact_pin_invalid:{key}")
    value = profile["artifacts"].get(key)
    if value is None:
        value = json.loads(raw.decode("utf-8"))
    return raw, value


def _validate_product_manifest(manifest: Mapping[str, Any], manifest_path: Path, rule: Mapping[str, Any], profile: Mapping[str, Any], auth: Mapping[str, Any]) -> None:
    data = profile["manifest"]
    storage = auth["storage_partition"]
    artifacts = manifest.get("artifacts")
    if (
        manifest.get("schema") != "g2-temporary-chat-source-manifest/v1"
        or manifest.get("candidate_status") != "CURRENT_CHAT_CANDIDATE_INACTIVE_PENDING_ROOT_REVIEW"
        or manifest.get("current_chat_accepted") is not False or manifest.get("registry_approved") is not False
        or manifest.get("staging_authorized") is not False
        or manifest.get("g2_medco_tc04_guarantee_chat") is not True
        or manifest.get("unit_key") != rule.get("unit_key") or manifest.get("unit_key") != data.get("unit_key")
        or manifest.get("ticker") != "TC04" or manifest.get("native_ticker") is not None
        or manifest.get("business_codes") != ["TC04"] or manifest.get("storage_partition") != storage
        or manifest.get("period_end") is not None or manifest.get("observed_as_of") is not None
        or manifest.get("source_known_as_of") is not None or manifest.get("publication_at") is not None
        or manifest.get("valid_from") is not None or manifest.get("valid_to") is not None
        or manifest.get("source_authority_status") != "NOT_VERIFIED"
        or manifest.get("factual_authority_verified") is not False
        or manifest.get("human_direct_fact_approval") is not False
        or manifest.get("complete_source_coverage") is not False
        or manifest.get("coverage_status") != "partial"
        or manifest.get("approved_native_query") != data.get("approved_native_query")
        or manifest.get("queries") != [data.get("approved_native_query")]
        or manifest.get("source_projection") != data.get("source_projection")
        or manifest.get("native_projection") != data.get("native_projection")
        or not isinstance(artifacts, dict)
    ):
        raise MedcoTC04StageContractError("product_manifest_scope_invalid")
    links = {
        "canonical": "source_canonical", "source_canonical": "source_canonical",
        "native_actual_answers": "native_answers", "native_formal_acceptance": "native_formal_acceptance",
        "formal_source_native_acceptance": "native_formal_acceptance", "native_entrypoint": "native_entrypoint",
        "native_config": "native_config", "producer_config": "native_config",
        "ordinary_review_index": "ordinary_review_index", "review_bundle": "ordinary_review_bundle",
        "ordinary_review_bundle": "ordinary_review_bundle", "review_evidence_snapshot": "review_evidence_snapshot",
        "ordinary_review_evidence_snapshot": "review_evidence_snapshot",
    }
    for key, pin_key in links.items():
        declared, expected = artifacts.get(key), data["artifact_pins"].get(pin_key)
        if not isinstance(declared, Mapping) or not isinstance(expected, Mapping) or Path(str(declared.get("path") or "")).resolve() != Path(str(expected.get("path") or "")).resolve() or str(declared.get("sha256") or "").lower() != str(expected.get("sha256") or "").lower():
            raise MedcoTC04StageContractError(f"product_artifact_link_invalid:{key}")
    if set(artifacts) != set(links):
        raise MedcoTC04StageContractError("product_artifact_set_invalid")
    if (
        manifest_path.name != PRODUCT_MANIFEST_FILENAME
        or Path(str(rule.get("manifest_path") or "")).resolve() != manifest_path.resolve()
        or str(rule.get("sha256") or "").lower() != PRODUCT_MANIFEST_SHA256
        or rule.get("staging_authorization_sha256") != STAGE_AUTH_SHA256
        or rule.get("canonical_sha256") != SOURCE_CANONICAL_SHA256
        or rule.get("native_answers_sha256") != NATIVE_PACKET_SHA256
        or rule.get("source_version_id") != auth.get("source_version_id")
        or rule.get("source_sha256") != auth.get("source_version_id", "").removeprefix("public-pdf-sha256-")
    ):
        raise MedcoTC04StageContractError("registry_manifest_binding_invalid")


def _expected_snapshot(*, manifest_path: Path, manifest_raw: bytes, manifest: dict[str, Any], rule: Mapping[str, Any], profile: dict[str, Any], auth: dict[str, Any], auth_sha: str, auth_path: Path) -> dict[str, Any]:
    pins = profile["manifest"]["artifact_pins"]
    canonical_raw, canonical = _profile_artifact(profile, "source_canonical", SOURCE_CANONICAL_SHA256)
    answer_raw, native_answers = _profile_artifact(profile, "native_answers", NATIVE_PACKET_SHA256)
    formal_raw, formal = _profile_artifact(profile, "native_formal_acceptance", FORMAL_ACCEPTANCE_SHA256)
    bundle_raw, bundle = _profile_artifact(profile, "ordinary_review_bundle", str(pins["ordinary_review_bundle"]["sha256"]).lower())
    snapshot_raw, _snapshot = _profile_artifact(profile, "review_evidence_snapshot", str(pins["review_evidence_snapshot"]["sha256"]).lower())
    config_raw, config = _profile_artifact(profile, "native_config", str(pins["native_config"]["sha256"]).lower())
    doc = canonical["documents"][0]
    query = profile["manifest"]["approved_native_query"]
    answer = validate_native_packet(canonical, native_answers, profile)
    if (
        not isinstance(native_answers, dict) or formal.get("status") != "ACCEPTED_ONE_SOURCE_NATIVE_GUARANTEE_POINT"
        or query != manifest.get("approved_native_query") or manifest.get("queries") != [query]
        or doc.get("id") != profile["manifest"]["source_projection"]["source_document_id"]
        or doc.get("source_version_id") != auth.get("source_version_id") or doc.get("ticker") is not None
        or query.get("ticker") != "" or query.get("document_id") != doc.get("id")
        or query.get("as_of") not in (None, "") or query.get("observed_as_of") not in (None, "")
        or answer.get("claims", [{}])[0].get("amounts") != []
    ):
        raise MedcoTC04StageContractError("source_native_packet_scope_invalid")
    components = config.get("components")
    entrypoint = config.get("entrypoint_pin")
    if not isinstance(components, dict) or len(components) != 13 or not isinstance(entrypoint, dict):
        raise MedcoTC04StageContractError("native_runtime_components_invalid")
    if manifest.get("components") != components or manifest.get("entrypoint") != entrypoint:
        raise MedcoTC04StageContractError("product_native_component_binding_invalid")
    index_pin = pins["ordinary_review_index"]
    review_pin = pins["ordinary_review_bundle"]
    evidence_pin = pins["review_evidence_snapshot"]
    return {
        "schema": SNAPSHOT_SCHEMA,
        "manifest_sha256": _sha(manifest_raw),
        "canonical_sha256": _sha(canonical_raw),
        "manifest": manifest,
        "storage_partition": dict(auth["storage_partition"]),
        "manifest_source": {"filename": manifest_path.name, "sha256": _sha(manifest_raw), "base64": base64.b64encode(manifest_raw).decode("ascii")},
        "medco_tc04_profile_source": {"filename": Path(str(rule["chat_data_manifest_path"])).name, "path": str(rule["chat_data_manifest_path"]), "sha256": DATA_MANIFEST_SHA256, "base64": base64.b64encode(Path(str(rule["chat_data_manifest_path"])).read_bytes()).decode("ascii")},
        "unit_key": str(rule["unit_key"]),
        "canonical": {"sha256": _sha(canonical_raw), "base64": base64.b64encode(canonical_raw).decode("ascii")},
        # The worker consumes the review bundle as a byte-pinned payload and
        # independently checks it against the manifest path/hash. Keep the
        # exact bytes here rather than embedding the parsed bundle object.
        "review_bundle": {
            "sha256": _sha(bundle_raw),
            "base64": base64.b64encode(bundle_raw).decode("ascii"),
        },
        "review_bundle_path": str(review_pin["path"]),
        "review_export_sha256": config.get("review_export_sha256"),
        "external_evidence": {"path": str(evidence_pin["path"]), "sha256": str(evidence_pin["sha256"]).lower()},
        "query_templates": [query],
        "review_snapshot_at": str(config.get("snapshot_at") or ""),
        "entrypoint": dict(entrypoint),
        "components": {str(name): dict(value) for name, value in components.items()},
        "formal_source_native_acceptance": {"sha256": _sha(formal_raw), "base64": base64.b64encode(formal_raw).decode("ascii")},
        "staging_authorization": {"path": str(auth_path), "sha256": auth_sha, "status": auth.get("status"), "human_direct_fact_approval": False},
        "source_ticker": None, "native_source_ticker": None,
        "source_document_partition_ticker": None, "source_document_partition_is_role_entity_alias": False,
        "source_reporting_scope": "unknown", "synthetic_only": False,
        "human_direct_fact_approval": False,
        "coverage_status": "partial", "complete_source_coverage": False,
        "factual_authority_verified": False, "source_authority_status": "NOT_VERIFIED",
        "complete_source_coverage": False, "lifecycle": "staged", "is_active": False, "source_only": True,
        "source_observed_as_of": "2025-07-04", "source_known_as_of": None,
        "source_publication_at": None, "valid_from": None, "valid_to": None,
        "source_document_observed_as_of": None,
    }


def expected_medco_tc04_metadata(payload: Mapping[str, Any]) -> dict[str, Any]:
    profile = payload["profile"]
    manifest_sha = _sha(payload["manifest_raw"])
    snapshot = payload["snapshot"]
    return {
        "source_document_id": profile["source_projection"]["source_document_id"],
        "source_version_id": profile["source_projection"]["source_version_id"],
        "source_document_ids": [profile["source_projection"]["source_document_id"]],
        "source_version_ids": [profile["source_projection"]["source_version_id"]],
        "approved_manifest_sha256": manifest_sha,
        "test_unit_key": payload["manifest_rule"]["unit_key"],
        "source_time_basis": "point_observation",
        "source_ticker": None,
        "g2_native_source_ticker": None,
        "g2_ui_partition_ticker": "TC04",
        "native_query_ticker": "",
        "source_document_partition_ticker": None,
        "source_document_partition_is_role_entity_alias": False,
        "source_reporting_scope": "unknown",
        "official_publication_verified": False,
        "rights_verified": False,
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "complete_source_coverage": False,
        "human_direct_fact_approval": False,
        "staging_authorization_sha256": payload["staging_authorization_sha256"],
        "medco_tc04_profile_manifest_sha256": payload["profile_sha256"],
        "source_observed_as_of": "2025-07-04",
        "source_known_as_of": None,
        "source_publication_at": None,
        "observed_as_of": None,
        "publication_at": None,
        "valid_from": None,
        "valid_to": None,
        "coverage_status": "partial",
        "g2_ui_snapshots_by_manifest": {manifest_sha: snapshot},
        "g2_ui_snapshot": snapshot,
    }


def build_medco_tc04_import_payload(manifest_path: str | Path, *, manifest_raw: bytes, manifest: dict[str, Any], rule: Mapping[str, Any]) -> dict[str, Any]:
    auth, auth_sha, auth_path = _read_auth()
    path = Path(manifest_path)
    if _sha(manifest_raw) != PRODUCT_MANIFEST_SHA256 or path.name != PRODUCT_MANIFEST_FILENAME or Path(str(rule.get("manifest_path") or "")).resolve() != path.resolve() or str(rule.get("sha256") or "").lower() != PRODUCT_MANIFEST_SHA256 or json.loads(manifest_raw.decode("utf-8")) != manifest:
        raise MedcoTC04StageContractError("product_manifest_pin_invalid")
    profile = load_profile(str(rule.get("chat_data_manifest_path") or ""), expected_sha256=DATA_MANIFEST_SHA256)
    _validate_product_manifest(manifest, path, rule, profile, auth)
    snapshot = _expected_snapshot(manifest_path=path, manifest_raw=manifest_raw, manifest=manifest, rule=rule, profile=profile, auth=auth, auth_sha=auth_sha, auth_path=auth_path)
    canonical = profile["artifacts"]["source_canonical"]
    source_doc = canonical["documents"][0]
    canonical_raw = Path(str(profile["manifest"]["artifact_pins"]["source_canonical"]["path"])).read_bytes()
    return {
        "medco_tc04_stage": True, "manifest": manifest, "manifest_rule": dict(rule),
        "manifest_raw": manifest_raw, "canonical": canonical, "canonical_raw": canonical_raw,
        "document": source_doc, "profile": profile["manifest"], "profile_sha256": profile["manifest_sha256"],
        "profile_packet": profile, "native_answers": profile["artifacts"]["native_answers"],
        "snapshot": snapshot, "manifest_path": str(path.resolve()), "manifest_sha256": _sha(manifest_raw),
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


def verify_exact_medco_tc04_staged_envelope(*, rule: Mapping[str, Any], profile: Mapping[str, Any], using: str) -> bool:
    try:
        from ai_knowledge.models import KnowledgeDocumentVersion
        auth, _auth_sha, _auth_path = _read_auth()
        if not _database_alias_matches_authorization(using, auth):
            return False
        path = Path(str(rule.get("manifest_path") or ""))
        raw = path.read_bytes()
        manifest = json.loads(raw.decode("utf-8"))
        payload = build_medco_tc04_import_payload(path, manifest_raw=raw, manifest=manifest, rule=rule)
        if payload["profile_packet"].get("manifest_sha256") != profile.get("manifest_sha256"):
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
        metadata = expected_medco_tc04_metadata(payload)
        source_doc = payload["document"]
        source_file = Path(urlparse(str(source_doc.get("source_uri") or "")).path).name
        return bool(
            document.tenant_key == storage["tenant_key"] and document.corpus_id == storage["corpus_id"]
            and document.ticker == storage["storage_partition_ticker"]
            and document.period_end == date.fromisoformat(storage["period_end_value"])
            and document.report_type == storage["report_type"] and document.consolidated is storage["consolidated"]
            and document.language == "vi" and version.version_id == storage["version_id"]
            and version.source_sha256 == source_doc["source_sha256"]
            and version.content_sha256 == _sha(payload["canonical_raw"])
            and version.source_uri == source_doc["source_uri"] and version.source_file == source_file
            and version.page_count == 0
            and version.parser_version == "medco-tc04-sqlite-stage/1"
            and version.normalizer_version == "medco-tc04-sqlite-stage/1"
            and version.chunker_version == "medco-tc04-sqlite-stage/1"
            and version.lifecycle == KnowledgeDocumentVersion.Lifecycle.STAGED
            and version.mechanical_acceptance == version.retrieval_acceptance == version.answer_acceptance == "pending"
            and version.is_active is False and version.published_at is None and version.source_metadata == metadata
            and "human_approval_sha256" not in metadata and "human_approval_id" not in metadata
        )
    except (AttributeError, KeyError, OSError, TypeError, ValueError, MedcoTC04StageContractError):
        return False
