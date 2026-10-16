"""Root-pinned, pending-only SQLite envelope contract for the TC08 Chat unit."""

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

from ai_chat.infrastructure.tc08_distribution_agency_chat_contract import load_profile, validate_native_packet

STAGE_AUTH_RELATIVE_PATH = Path(
    "output", "r3_g2_ui_20261007", "full_runtime_enable001",
    "root_tc08_one_sqlite_stage_contract_authorization001.json",
)
STAGE_AUTH_SHA256 = "da74821430122d23f9c65e219be9122b95c5174dc2fd83333876aa55bcb3fac8"
PRODUCT_MANIFEST_FILENAME = "candidate_tc08_distribution_agency_chat_product_manifest001.json"
PRODUCT_MANIFEST_SHA256 = "babb36b11de20d5d5363e5923995042b3c5962e1f46f7c29c28e97fc9aae954c"
DATA_MANIFEST_SHA256 = "d5a1244dfce22bd925fd9163d2997244e6afc3a3d549ed1599e38c815c00b3e3"
NATIVE_PACKET_SHA256 = "9304633409afe94da6c077d2af0829ff52cd18eb15dba98c460b379947524133"
SOURCE_CANONICAL_SHA256 = "105d22d7dee7dee4a296f2ac099e806fbc2e693843f8da1d229d23f8bcc45452"
FORMAL_ACCEPTANCE_SHA256 = "d21653a395b05e554a82ee460de4b9675c428567a972d85d1746cb286db82c5f"
SNAPSHOT_SCHEMA = "g2-ui-chat-snapshot/v1"


class TC08StageContractError(ValueError):
    pass


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _project_root() -> Path:
    return Path(settings.BASE_DIR).resolve().parent


def _read_json(path: Path, expected_sha: str, label: str) -> tuple[bytes, dict[str, Any]]:
    try:
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TC08StageContractError(f"{label}_unreadable") from exc
    if _sha(raw) != expected_sha or not isinstance(value, dict):
        raise TC08StageContractError(f"{label}_pin_mismatch")
    return raw, value


def _read_auth() -> tuple[dict[str, Any], str, Path]:
    root = _project_root()
    path = (root / STAGE_AUTH_RELATIVE_PATH).resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise TC08StageContractError("stage_auth_path_invalid") from exc
    _raw, auth = _read_json(path, STAGE_AUTH_SHA256, "stage_auth")
    storage = auth.get("storage_partition")
    state = auth.get("expected_state")
    if (
        auth.get("schema") != "g2-root-one-nonmonetary-sqlite-stage-contract-authorization/v1"
        or auth.get("status") != "AUTHORIZED_SCOPED_IMPLEMENTATION_AND_ONE_PENDING_SQLITE_ENVELOPE_AFTER_ROOT_CANDIDATE_REVIEW"
        or auth.get("source_document_partition_ticker") != "HPG"
        or auth.get("source_document_partition_is_role_entity_alias") is not False
        or auth.get("caller_ticker") is not None
        or auth.get("native_query_ticker") != "HPG"
        or auth.get("source_reporting_scope") != "unknown"
        or auth.get("nonmonetary_assertion_no_synthetic_amounts") is not True
        or auth.get("all_source_clocks_null_unknown") is not True
        or auth.get("postgresql_write_authorized") is not False
        or auth.get("general_schema_or_migration_authorized") is not False
        or auth.get("source_native_artifact_change_authorized") is not False
        or auth.get("live_importer_and_runtime_apply_require_root_exact_review") is not True
        or auth.get("actual_stage_requires_root_candidate_gate") is not True
        or auth.get("existing_76_envelopes_must_remain_unchanged") is not True
        or auth.get("expected_before_envelopes") != 76
        or auth.get("expected_after_envelopes") != 77
        or auth.get("expected_before_physical_document_versions") != 25
        or auth.get("expected_after_physical_document_versions") != 26
        or not isinstance(storage, dict)
        or storage.get("tenant_key") != "public"
        or storage.get("corpus_id") != "g2-bounded-chat-test-20261007"
        or storage.get("storage_partition_ticker") != "TC08"
        or storage.get("report_type") != "g2_test_snapshot_tc08_distribution_agency"
        or storage.get("period_end_value") != "2026-10-07"
        or storage.get("period_end_is_semantic") is not False
        or storage.get("consolidated") is not True
        or storage.get("consolidated_is_semantic") is not False
        or storage.get("ticker_is_source_or_entity_identifier") is not False
        or storage.get("version_id") != "g2ui-tc08-105d22d7dee7dee4a296f2ac099e806fbc2e"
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
        raise TC08StageContractError("stage_auth_scope_invalid")
    return auth, _sha(path.read_bytes()), path


def _profile_artifact(profile: Mapping[str, Any], key: str, expected: str) -> tuple[bytes, Any]:
    pin = profile["manifest"]["artifact_pins"][key]
    raw = Path(str(pin["path"])).read_bytes()
    if _sha(raw) != expected or str(pin.get("sha256") or "").lower() != expected:
        raise TC08StageContractError(f"profile_artifact_pin_invalid:{key}")
    value = profile["artifacts"].get(key)
    if value is None:
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TC08StageContractError(f"profile_artifact_json_invalid:{key}") from exc
    return raw, value


def _validate_product_manifest(manifest: Mapping[str, Any], manifest_path: Path, rule: Mapping[str, Any], profile: Mapping[str, Any], auth: Mapping[str, Any]) -> None:
    base = profile["manifest"]
    storage = auth["storage_partition"]
    artifacts = manifest.get("artifacts")
    pins = base.get("artifact_pins")
    if (
        manifest.get("schema") != "g2-temporary-chat-source-manifest/v1"
        or manifest.get("candidate_status") != "DATA_ONLY_PENDING_ROOT_CURRENT_CHAT_REVIEW_INACTIVE"
        or manifest.get("current_chat_accepted") is not False
        or manifest.get("registry_approved") is not False
        or manifest.get("staging_authorized") is not False
        or manifest.get("unit_key") != rule.get("unit_key") == base.get("unit_key")
        or manifest.get("g2_tc08_distribution_agency_chat") is not True
        or manifest.get("ticker") != "TC08"
        or manifest.get("native_ticker") is not None
        or manifest.get("business_codes") != ["TC08"]
        or manifest.get("storage_partition") != storage
        or manifest.get("period_end") is not None
        or manifest.get("observed_as_of") is not None
        or manifest.get("source_known_as_of") is not None
        or manifest.get("publication_at") is not None
        or manifest.get("valid_from") is not None
        or manifest.get("valid_to") is not None
        or manifest.get("source_authority_status") != "NOT_VERIFIED"
        or manifest.get("factual_authority_verified") is not False
        or manifest.get("human_direct_fact_approval") is not False
        or manifest.get("complete_source_coverage") is not False
        or manifest.get("coverage_status") != "partial"
        or not isinstance(artifacts, dict)
        or not isinstance(pins, dict)
    ):
        raise TC08StageContractError("product_manifest_scope_invalid")
    expected_links = {
        "canonical": "source_canonical",
        "source_canonical": "source_canonical",
        "native_canonical": "native_canonical",
        "native_actual_answers": "native_answers",
        "native_formal_acceptance": "native_formal_acceptance",
        "formal_source_native_acceptance": "native_formal_acceptance",
        "source_html_original": "source_html_original",
        "native_entrypoint": "native_entrypoint",
        "native_config": "native_config",
        "producer_config": "native_config",
        "ordinary_review_index": "ordinary_review_index",
        "review_bundle": "ordinary_review_bundle",
        "ordinary_review_bundle": "ordinary_review_bundle",
        "review_evidence_snapshot": "ordinary_review_evidence_snapshot",
        "ordinary_review_evidence_snapshot": "ordinary_review_evidence_snapshot",
    }
    for product_key, profile_key in expected_links.items():
        product_pin = artifacts.get(product_key)
        profile_pin = pins.get(profile_key)
        if (
            not isinstance(product_pin, Mapping) or not isinstance(profile_pin, Mapping)
            or Path(str(product_pin.get("path") or "")).resolve() != Path(str(profile_pin.get("path") or "")).resolve()
            or str(product_pin.get("sha256") or "").lower() != str(profile_pin.get("sha256") or "").lower()
        ):
            raise TC08StageContractError(f"product_artifact_link_invalid:{product_key}")
    if set(artifacts) != set(expected_links):
        raise TC08StageContractError("product_artifact_set_invalid")
    if (
        Path(str(rule.get("manifest_path") or "")).resolve() != manifest_path.resolve()
        or manifest_path.name != PRODUCT_MANIFEST_FILENAME
        or str(rule.get("sha256") or "").lower() != PRODUCT_MANIFEST_SHA256
        or rule.get("staging_authorization_sha256") != STAGE_AUTH_SHA256
        or rule.get("canonical_sha256") != SOURCE_CANONICAL_SHA256
        or rule.get("native_answers_sha256") != NATIVE_PACKET_SHA256
        or rule.get("source_version_id") != auth.get("source_version_id")
        or rule.get("source_sha256") != auth.get("source_version_id", "").removeprefix("public-html-sha256-")
        or rule.get("storage_partition") != {key: value for key, value in storage.items() if key != "version_id_max_length"}
    ):
        raise TC08StageContractError("registry_product_binding_invalid")


def _database_alias_matches_authorization(alias: str, authorization: Mapping[str, Any]) -> bool:
    permitted = str(authorization.get("permitted_database_path") or "")
    if not permitted or str(getattr(settings, "AI_CHAT_G2_UI_TEST_DATABASE_ALIAS", "default")) != alias:
        return False
    try:
        db = connections[alias].settings_dict
        return db.get("ENGINE") == "django.db.backends.sqlite3" and Path(str(db.get("NAME") or "")).resolve() == Path(permitted).resolve()
    except (KeyError, OSError, RuntimeError, TypeError, ValueError):
        return False


def _expected_snapshot(*, manifest_path: Path, manifest_raw: bytes, manifest: dict[str, Any], rule: Mapping[str, Any], profile: dict[str, Any], auth: dict[str, Any], auth_sha: str, auth_path: Path) -> dict[str, Any]:
    artifacts = profile["artifacts"]
    pins = profile["manifest"]["artifact_pins"]
    canonical_raw, canonical = _profile_artifact(profile, "source_canonical", SOURCE_CANONICAL_SHA256)
    answer_raw, native_answers = _profile_artifact(profile, "native_answers", NATIVE_PACKET_SHA256)
    formal_raw, formal = _profile_artifact(profile, "native_formal_acceptance", FORMAL_ACCEPTANCE_SHA256)
    bundle_raw, bundle = _profile_artifact(profile, "ordinary_review_bundle", str(pins["ordinary_review_bundle"]["sha256"]).lower())
    snapshot_raw, _snapshot_obj = _profile_artifact(profile, "ordinary_review_evidence_snapshot", str(pins["ordinary_review_evidence_snapshot"]["sha256"]).lower())
    config_raw, config = _profile_artifact(profile, "native_config", str(pins["native_config"]["sha256"]).lower())
    source_doc = canonical["documents"][0]
    query = profile["manifest"]["approved_native_query"]
    if (
        not isinstance(native_answers, dict) or formal.get("status") != "ACCEPTED_ONE_GENUINE_SOURCE_LOCAL_DISTRIBUTION_AGENCY_ROLE"
        or query != manifest.get("approved_native_query") or manifest.get("queries") != [query]
        or source_doc.get("id") != profile["manifest"]["source_projection"]["source_document_id"]
        or source_doc.get("source_version_id") != auth.get("source_version_id")
        or source_doc.get("ticker") != "HPG"
        or query.get("ticker") != "HPG"
        or query.get("document_id") != source_doc.get("id")
        or query.get("as_of") not in (None, "") or query.get("observed_as_of") not in (None, "")
        or validate_native_packet(canonical, native_answers, profile).get("claims", [{}])[0].get("amounts") != []
    ):
        raise TC08StageContractError("source_native_packet_scope_invalid")
    components = config.get("components")
    entrypoint = config.get("entrypoint_pin")
    if not isinstance(components, dict) or len(components) != 13 or not isinstance(entrypoint, dict):
        raise TC08StageContractError("native_runtime_components_invalid")
    if manifest.get("components") != components or manifest.get("entrypoint") != entrypoint:
        raise TC08StageContractError("product_native_component_binding_invalid")
    html_pin = manifest["artifacts"]["source_html_original"]
    html_raw = Path(str(html_pin["path"])).read_bytes()
    if _sha(html_raw) != str(html_pin["sha256"]).lower():
        raise TC08StageContractError("original_html_pin_invalid")
    external_pin = pins["ordinary_review_evidence_snapshot"]
    bundle_pin = pins["ordinary_review_bundle"]
    return {
        "schema": SNAPSHOT_SCHEMA,
        "manifest_sha256": _sha(manifest_raw),
        "canonical_sha256": _sha(canonical_raw),
        "manifest": manifest,
        "storage_partition": dict(auth["storage_partition"]),
        "manifest_source": {"filename": manifest_path.name, "sha256": _sha(manifest_raw), "base64": base64.b64encode(manifest_raw).decode("ascii")},
        "tc08_profile_source": {"filename": Path(str(rule["chat_data_manifest_path"])).name, "path": str(rule["chat_data_manifest_path"]), "sha256": DATA_MANIFEST_SHA256, "base64": base64.b64encode(Path(str(rule["chat_data_manifest_path"])).read_bytes()).decode("ascii")},
        "unit_key": str(rule["unit_key"]),
        "canonical": {"sha256": _sha(canonical_raw), "base64": base64.b64encode(canonical_raw).decode("ascii")},
        "review_bundle": {
            "sha256": _sha(bundle_raw),
            "base64": base64.b64encode(bundle_raw).decode("ascii"),
        },
        "review_bundle_path": str(bundle_pin["path"]),
        "review_export_sha256": config.get("review_export_sha256"),
        "external_evidence": {"path": str(external_pin["path"]), "sha256": str(external_pin["sha256"]).lower()},
        "query_templates": [query],
        "review_snapshot_at": str(config.get("snapshot_at") or ""),
        "entrypoint": dict(entrypoint),
        "components": {str(name): dict(value) for name, value in components.items()},
        "formal_source_native_acceptance": {"sha256": _sha(formal_raw), "base64": base64.b64encode(formal_raw).decode("ascii")},
        "staging_authorization": {"path": str(auth_path), "sha256": auth_sha, "status": auth.get("status"), "human_direct_fact_approval": False},
        "source_ticker": None,
        "native_source_ticker": None,
        "source_document_partition_ticker": "HPG",
        "source_document_partition_is_role_entity_alias": False,
        "source_reporting_scope": "unknown",
        "synthetic_only": False,
        "factual_authority_verified": False,
        "source_authority_status": "NOT_VERIFIED",
        "complete_source_coverage": False,
        "lifecycle": "staged",
        "is_active": False,
        "source_only": True,
        "observed_as_of": None,
        "source_known_as_of": None,
        "publication_at": None,
        "valid_from": None,
        "valid_to": None,
    }


def expected_tc08_metadata(payload: Mapping[str, Any]) -> dict[str, Any]:
    manifest = payload["manifest"]
    rule = payload["manifest_rule"]
    doc = payload["document"]
    snapshot = payload["snapshot"]
    manifest_sha = _sha(payload["manifest_raw"])
    return {
        "source_document_id": str(doc["id"]),
        "source_version_id": str(doc["source_version_id"]),
        "source_document_ids": [str(doc["id"])],
        "source_version_ids": [str(doc["source_version_id"])],
        "approved_manifest_sha256": manifest_sha,
        "test_unit_key": str(rule["unit_key"]),
        "source_time_basis": "role_and_all_source_clocks_unknown",
        "source_ticker": None,
        "g2_native_source_ticker": None,
        "g2_ui_partition_ticker": "TC08",
        "native_query_ticker": "HPG",
        "source_document_partition_ticker": "HPG",
        "source_document_partition_is_role_entity_alias": False,
        "source_reporting_scope": "unknown",
        "official_publication_verified": False,
        "rights_verified": False,
        "full_html_stored": False,
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "complete_source_coverage": False,
        "human_direct_fact_approval": False,
        "staging_authorization_sha256": payload["staging_authorization_sha256"],
        "tc08_profile_manifest_sha256": payload["profile_sha256"],
        "source_known_as_of": None,
        "publication_at": None,
        "observed_as_of": None,
        "valid_from": None,
        "valid_to": None,
        "g2_ui_snapshots_by_manifest": {manifest_sha: snapshot},
        "g2_ui_snapshot": snapshot,
    }


def build_tc08_import_payload(manifest_path: str | Path, *, manifest_raw: bytes, manifest: dict[str, Any], rule: Mapping[str, Any]) -> dict[str, Any]:
    auth, auth_sha, auth_path = _read_auth()
    if (
        _sha(manifest_raw) != PRODUCT_MANIFEST_SHA256
        or manifest_path.name != PRODUCT_MANIFEST_FILENAME
        or Path(str(rule.get("manifest_path") or "")).resolve() != Path(manifest_path).resolve()
        or str(rule.get("sha256") or "").lower() != PRODUCT_MANIFEST_SHA256
        or json.loads(manifest_raw.decode("utf-8")) != manifest
    ):
        raise TC08StageContractError("product_manifest_pin_invalid")
    data_path = Path(str(rule.get("chat_data_manifest_path") or ""))
    profile = load_profile(data_path, expected_sha256=DATA_MANIFEST_SHA256)
    _validate_product_manifest(manifest, Path(manifest_path), rule, profile, auth)
    snapshot = _expected_snapshot(manifest_path=Path(manifest_path), manifest_raw=manifest_raw, manifest=manifest, rule=rule, profile=profile, auth=auth, auth_sha=auth_sha, auth_path=auth_path)
    canonical = profile["artifacts"]["source_canonical"]
    document = canonical["documents"][0]
    return {
        "tc08_stage": True,
        "manifest": manifest,
        "manifest_rule": dict(rule),
        "manifest_raw": manifest_raw,
        "canonical": canonical,
        "canonical_raw": Path(str(profile["manifest"]["artifact_pins"]["source_canonical"]["path"])).read_bytes(),
        "document": document,
        "profile": profile["manifest"],
        "profile_sha256": profile["manifest_sha256"],
        "profile_packet": profile,
        "native_answers": profile["artifacts"]["native_answers"],
        "snapshot": snapshot,
        "manifest_path": str(Path(manifest_path).resolve()),
        "manifest_sha256": _sha(manifest_raw),
        "storage_partition": dict(auth["storage_partition"]),
        "staging_authorization": auth,
        "staging_authorization_sha256": auth_sha,
        "corpus_id": auth["storage_partition"]["corpus_id"],
        "version_id": auth["storage_partition"]["version_id"],
        "storage_period_end": auth["storage_partition"]["period_end_value"],
    }


def verify_exact_tc08_staged_envelope(*, rule: Mapping[str, Any], profile: Mapping[str, Any], using: str) -> bool:
    try:
        from ai_knowledge.models import KnowledgeDocumentVersion

        auth, _auth_sha, _auth_path = _read_auth()
        if not _database_alias_matches_authorization(using, auth):
            return False
        manifest_path = Path(str(rule.get("manifest_path") or ""))
        manifest_raw = manifest_path.read_bytes()
        manifest = json.loads(manifest_raw.decode("utf-8"))
        payload = build_tc08_import_payload(manifest_path, manifest_raw=manifest_raw, manifest=manifest, rule=rule)
        if payload["profile_packet"].get("manifest_sha256") != profile.get("manifest_sha256"):
            return False
        storage = auth["storage_partition"]
        versions = list(KnowledgeDocumentVersion.objects.using(using).select_related("document").filter(
            document__tenant_key=storage["tenant_key"], document__corpus_id=storage["corpus_id"],
            document__ticker=storage["storage_partition_ticker"],
            document__period_end=date.fromisoformat(storage["period_end_value"]),
            document__report_type=storage["report_type"], document__consolidated=storage["consolidated"],
        ))
        if len(versions) != 1:
            return False
        version = versions[0]
        row = version.document
        metadata = expected_tc08_metadata(payload)
        source_doc = payload["document"]
        raw_sha = _sha(payload["canonical_raw"])
        source_uri = str(source_doc.get("source_uri") or "")
        expected_source_file = Path(urlparse(source_uri).path).name
        if not expected_source_file:
            return False
        return bool(
            row.tenant_key == storage["tenant_key"] and row.corpus_id == storage["corpus_id"]
            and row.ticker == storage["storage_partition_ticker"] and row.period_end == date.fromisoformat(storage["period_end_value"])
            and row.report_type == storage["report_type"] and row.consolidated is storage["consolidated"]
            and row.language == "vi" and version.version_id == storage["version_id"]
            and version.source_sha256 == source_doc["source_sha256"] and version.content_sha256 == raw_sha
            and version.source_uri == source_uri and version.source_file == expected_source_file and version.page_count == 0
            and version.parser_version == "tc08-sqlite-stage/1" and version.normalizer_version == "tc08-sqlite-stage/1"
            and version.chunker_version == "tc08-sqlite-stage/1"
            and version.lifecycle == KnowledgeDocumentVersion.Lifecycle.STAGED
            and version.mechanical_acceptance == version.retrieval_acceptance == version.answer_acceptance == "pending"
            and version.is_active is False and version.published_at is None and version.source_metadata == metadata
            and "human_approval_sha256" not in metadata and "human_approval_id" not in metadata
        )
    except (AttributeError, KeyError, OSError, TypeError, ValueError, TC08StageContractError):
        return False
