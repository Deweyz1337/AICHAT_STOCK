"""Pinned SQLite staging and readback contract for the tickerless TC02 unit.

The storage ticker is a technical SQLite partition only. The Source and Native
packet stay tickerless, and the Root staging authorization is not a human fact
approval.
"""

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

from ai_chat.infrastructure.tc02_bank_branch_chat_contract import (
    ContractError,
    load_closed_packet,
)


STAGE_AUTH_RELATIVE_PATH = Path(
    "output", "r3_g2_ui_20261007", "full_runtime_enable001",
    "root_tc02_one_sqlite_stage_contract_authorization001.json",
)
STAGE_AUTH_SHA256 = "157c315401508c84d8d70ca7e82388aead654a8e7cf0764e28745ce43b0f49f8"
SNAPSHOT_SCHEMA = "g2-ui-chat-snapshot/v1"


class TC02StageContractError(ValueError):
    """A staging artifact or SQLite envelope is outside the Root-approved scope."""


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _project_root() -> Path:
    root = Path(settings.BASE_DIR).resolve().parent
    return root


def _read_json_pin(pin: Mapping[str, Any], label: str) -> tuple[bytes, dict[str, Any]]:
    path = Path(str(pin.get("path") or ""))
    expected = str(pin.get("sha256") or "").lower()
    if not str(path) or len(expected) != 64:
        raise TC02StageContractError(f"{label}_pin_invalid")
    try:
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TC02StageContractError(f"{label}_unreadable") from exc
    if _sha(raw) != expected or not isinstance(value, dict):
        raise TC02StageContractError(f"{label}_pin_mismatch")
    return raw, value


def load_stage_authorization() -> tuple[dict[str, Any], str, Path]:
    root = _project_root()
    path = (root / STAGE_AUTH_RELATIVE_PATH).resolve()
    try:
        path.relative_to(root)
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except (ValueError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TC02StageContractError("stage_authorization_unreadable") from exc
    digest = _sha(raw)
    if digest != STAGE_AUTH_SHA256 or not isinstance(value, dict):
        raise TC02StageContractError("stage_authorization_pin_mismatch")
    if (
        value.get("schema") != "g2-root-one-tickerless-sqlite-stage-contract-authorization/v1"
        or value.get("status") != "AUTHORIZED_SCOPED_IMPLEMENTATION_AND_ONE_PENDING_SQLITE_ENVELOPE_AFTER_ROOT_CANDIDATE_REVIEW"
        or value.get("source_ticker") is not None
        or value.get("native_query_ticker") != ""
        or value.get("postgresql_write_authorized") is not False
        or value.get("general_schema_or_migration_authorized") is not False
        or value.get("source_native_artifact_change_authorized") is not False
        or value.get("live_importer_and_runtime_apply_require_root_exact_review") is not True
        or value.get("actual_stage_requires_root_candidate_gate") is not True
        or value.get("existing_74_envelopes_must_remain_unchanged") is not True
    ):
        raise TC02StageContractError("stage_authorization_scope_invalid")
    storage = value.get("storage_partition")
    expected_state = value.get("expected_state")
    if (
        not isinstance(storage, dict)
        or storage.get("tenant_key") != "public"
        or storage.get("corpus_id") != "g2-bounded-chat-test-20261007"
        or storage.get("storage_partition_ticker") != "TC02"
        or storage.get("report_type") != "g2_test_snapshot_tc02_bank_branch"
        or storage.get("period_end_value") != "2025-12-31"
        or storage.get("period_end_is_semantic") is not False
        or storage.get("consolidated") is not True
        or storage.get("consolidated_is_semantic") is not False
        or storage.get("ticker_is_source_or_entity_identifier") is not False
        or not isinstance(storage.get("version_id"), str)
        or len(storage["version_id"]) > 71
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
        raise TC02StageContractError("stage_authorization_partition_or_state_invalid")
    return value, digest, path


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


def _read_manifest_pin(manifest: Mapping[str, Any], key: str) -> tuple[bytes, Any]:
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, Mapping) or not isinstance(artifacts.get(key), Mapping):
        raise TC02StageContractError(f"manifest_artifact_missing:{key}")
    return _read_json_or_bytes_pin(artifacts[key], f"manifest_artifact_{key}")


def _review_bundle_digest(bundle: Mapping[str, Any]) -> str:
    """Match the pinned B35 serializer (compact sorted UTF-8 JSON plus LF)."""
    raw = (json.dumps(bundle, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    return _sha(raw)


def _expected_snapshot(
    *,
    manifest_path: Path,
    manifest_raw: bytes,
    manifest: dict[str, Any],
    rule: Mapping[str, Any],
    packet: Any,
    authorization: Mapping[str, Any],
    authorization_sha256: str,
    authorization_path: Path,
) -> dict[str, Any]:
    canonical_raw, source_canonical = _read_manifest_pin(manifest, "source_canonical")
    if not isinstance(source_canonical, dict):
        raise TC02StageContractError("source_canonical_invalid")
    if source_canonical != packet.source_canonical:
        raise TC02StageContractError("source_canonical_packet_mismatch")
    source_scope = manifest.get("source_scope")
    storage = authorization.get("storage_partition")
    if not isinstance(source_scope, dict) or not isinstance(storage, dict):
        raise TC02StageContractError("source_scope_or_storage_missing")
    if (
        manifest_path.resolve() != Path(str(authorization["manifest"]["path"])).resolve()
        or _sha(manifest_raw) != authorization["manifest"].get("sha256")
        or manifest != packet.manifest
        or manifest.get("status") != "INACTIVE_PENDING_ROOT_REVIEW"
        or manifest.get("source_scope", {}).get("source_ticker") is not None
        or manifest.get("source_scope", {}).get("native_query_ticker") != ""
        or source_scope.get("source_document_id") != packet.source_document.get("id")
        or source_scope.get("source_version_id") != packet.source_document.get("source_version_id")
        or source_scope.get("pdf_sha256") != packet.source_document.get("source_sha256")
        or source_scope.get("selected_record_ids") != [packet.selected_balance.get("id")]
        or source_scope.get("selected_record_ids") != authorization.get("selected_record_ids")
        or authorization.get("source_version_id") != packet.source_document.get("source_version_id")
        or authorization.get("source_canonical", {}).get("sha256") != _sha(canonical_raw)
        or packet.source_document.get("ticker") is not None
        or packet.manifest_path.resolve() != manifest_path.resolve()
    ):
        raise TC02StageContractError("source_packet_authorization_binding_invalid")

    native_answers_raw, native_answers = _read_manifest_pin(manifest, "native_answers")
    if not isinstance(native_answers, dict):
        raise TC02StageContractError("native_answers_invalid")
    if _sha(native_answers_raw) != authorization.get("native_answers", {}).get("sha256") or native_answers != packet.native_answers:
        raise TC02StageContractError("native_answers_authorization_binding_invalid")
    native_config_raw, native_config = _read_manifest_pin(manifest, "native_config")
    if not isinstance(native_config, dict):
        raise TC02StageContractError("native_config_invalid")
    native_entrypoint_raw, _native_entrypoint = _read_manifest_pin(manifest, "native_entrypoint")
    bundle_raw, bundle = _read_manifest_pin(manifest, "source_review_bundle")
    if not isinstance(bundle, dict):
        raise TC02StageContractError("review_bundle_invalid")
    external_raw, external = _read_manifest_pin(manifest, "source_review_evidence_snapshot")
    if not isinstance(external, list):
        raise TC02StageContractError("external_evidence_snapshot_invalid")
    _review_index_raw, review_index = _read_manifest_pin(manifest, "source_review_index")
    if not isinstance(review_index, dict):
        raise TC02StageContractError("source_review_index_invalid")
    if _sha(native_answers_raw) != authorization.get("native_answers", {}).get("sha256"):
        raise TC02StageContractError("native_answers_pin_changed")
    components = native_config.get("components")
    entrypoint = native_config.get("entrypoint_pin")
    review_bundle_pin = manifest.get("artifacts", {}).get("source_review_bundle")
    evidence_pin = manifest.get("artifacts", {}).get("source_review_evidence_snapshot")
    if (
        not isinstance(components, dict)
        or len(components) != 13
        or not isinstance(entrypoint, dict)
        or entrypoint.get("path") != manifest.get("artifacts", {}).get("native_entrypoint", {}).get("path")
        or entrypoint.get("sha256") != manifest.get("artifacts", {}).get("native_entrypoint", {}).get("sha256")
        or native_config.get("review_bundle") != review_bundle_pin.get("path")
        or native_config.get("review_export_sha256") != review_index.get("review_export_sha256")
        or review_index.get("status") != "BOUNDED_SOURCE_REVIEW_EXPORTED_NATIVE_PENDING"
        or review_index.get("bundle_sha256") != _sha(bundle_raw)
        or review_index.get("review_evidence_snapshot_sha256") != _sha(external_raw)
        or review_index.get("canonical_sha256") != _sha(canonical_raw)
        or review_index.get("source_acceptance_sha256") != manifest.get("artifacts", {}).get("source_acceptance", {}).get("sha256")
        or native_config.get("review_evidence_snapshot_path") != evidence_pin.get("path")
        or native_config.get("review_evidence_snapshot_sha256") != evidence_pin.get("sha256")
        or _review_bundle_digest(bundle) != native_config.get("review_export_sha256")
        or _sha(native_answers_raw) != authorization.get("native_answers", {}).get("sha256")
        or _sha(native_entrypoint_raw) != manifest.get("artifacts", {}).get("native_entrypoint", {}).get("sha256")
        or _sha(external_raw) != evidence_pin.get("sha256")
        or str(rule.get("filename")) != manifest_path.name
        or str(rule.get("manifest_path")) != str(manifest_path)
        or str(rule.get("sha256") or "").lower() != _sha(manifest_raw)
        or rule.get("status") != manifest.get("status")
        or rule.get("ticker") != ""
        or rule.get("native_ticker") is not None
        or tuple(rule.get("business_codes") or ()) != ("TC02",)
        or rule.get("g2_tc02_bank_branch_chat") is not True
        or rule.get("test_corpus_id") != storage.get("corpus_id")
        or rule.get("report_type") != storage.get("report_type")
        or rule.get("consolidated") is not True
        or rule.get("storage_period_end") != storage.get("period_end_value")
        or storage.get("storage_partition_ticker") != "TC02"
        or storage.get("period_end_is_semantic") is not False
        or storage.get("consolidated_is_semantic") is not False
    ):
        raise TC02StageContractError("native_review_storage_contract_invalid")
    component_refs = {}
    for name, pin in components.items():
        if not isinstance(pin, dict):
            raise TC02StageContractError("native_component_pin_invalid")
        raw, _value = _read_json_or_bytes_pin(pin, str(name))
        if _sha(raw) != str(pin.get("sha256") or "").lower():
            raise TC02StageContractError(f"native_component_pin_mismatch:{name}")
        component_refs[str(name)] = {"path": str(pin["path"]), "sha256": str(pin["sha256"]).lower()}

    query_template = manifest.get("query_template")
    if not isinstance(query_template, dict):
        raise TC02StageContractError("query_template_missing")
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
        "unit_key": str(rule.get("unit_key") or ""),
        "canonical": {"sha256": _sha(canonical_raw), "base64": base64.b64encode(canonical_raw).decode("ascii")},
        "review_bundle": {"sha256": _sha(bundle_raw), "base64": base64.b64encode(bundle_raw).decode("ascii")},
        "review_bundle_path": str(review_bundle_pin["path"]),
        "review_export_sha256": native_config.get("review_export_sha256"),
        "external_evidence": {"path": str(evidence_pin["path"]), "sha256": str(evidence_pin["sha256"]).lower()},
        "query_templates": [query_template],
        "review_snapshot_at": str(native_config.get("snapshot_at") or ""),
        "entrypoint": {"path": str(entrypoint["path"]), "sha256": str(entrypoint["sha256"]).lower()},
        "components": component_refs,
        "staging_authorization": {
            "path": str(authorization_path),
            "sha256": authorization_sha256,
            "status": authorization.get("status"),
            "human_direct_fact_approval": False,
        },
        "source_ticker": None,
        "native_source_ticker": None,
        "synthetic_only": False,
        "factual_authority_verified": False,
        "source_authority_status": "NOT_VERIFIED",
        "complete_source_coverage": False,
        "lifecycle": "staged",
        "is_active": False,
        "source_only": True,
    }


def _read_json_or_bytes_pin(pin: Mapping[str, Any], label: str) -> tuple[bytes, Any]:
    path = Path(str(pin.get("path") or ""))
    expected = str(pin.get("sha256") or "").lower()
    if not str(path) or len(expected) != 64:
        raise TC02StageContractError(f"{label}_pin_invalid")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise TC02StageContractError(f"{label}_pin_unreadable") from exc
    if _sha(raw) != expected:
        raise TC02StageContractError(f"{label}_pin_sha_mismatch")
    try:
        return raw, json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return raw, None


def build_tc02_import_payload(
    manifest_path: str | Path,
    *,
    manifest_raw: bytes,
    manifest: dict[str, Any],
    rule: Mapping[str, Any],
) -> dict[str, Any]:
    authorization, authorization_sha, authorization_path = load_stage_authorization()
    manifest_path = Path(manifest_path).resolve()
    packet = load_closed_packet(manifest_path)
    if (
        packet.manifest != manifest
        or authorization.get("manifest", {}).get("path") != str(manifest_path)
        or authorization.get("manifest", {}).get("sha256") != _sha(manifest_raw)
        or authorization.get("source_native_acceptance", {}).get("sha256") != manifest.get("artifacts", {}).get("native_acceptance", {}).get("sha256")
        or authorization.get("source_native_acceptance", {}).get("path") != manifest.get("artifacts", {}).get("native_acceptance", {}).get("path")
    ):
        raise TC02StageContractError("authorized_manifest_or_acceptance_mismatch")
    snapshot = _expected_snapshot(
        manifest_path=manifest_path,
        manifest_raw=manifest_raw,
        manifest=manifest,
        rule=rule,
        packet=packet,
        authorization=authorization,
        authorization_sha256=authorization_sha,
        authorization_path=authorization_path,
    )
    canonical_pin = manifest["artifacts"]["source_canonical"]
    canonical_raw, canonical = _read_json_pin(canonical_pin, "source_canonical")
    return {
        "tc02_stage": True,
        "manifest": manifest,
        "manifest_rule": dict(rule),
        "manifest_raw": manifest_raw,
        "canonical": canonical,
        "canonical_raw": canonical_raw,
        "document": packet.source_document,
        "snapshot": snapshot,
        "storage_partition": dict(authorization["storage_partition"]),
        "staging_authorization": authorization,
        "staging_authorization_sha256": authorization_sha,
        "corpus_id": authorization["storage_partition"]["corpus_id"],
        "version_id": authorization["storage_partition"]["version_id"],
        "storage_period_end": authorization["storage_partition"]["period_end_value"],
    }


def expected_tc02_metadata(payload: Mapping[str, Any]) -> dict[str, Any]:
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
        "g2_ui_partition_ticker": "TC02",
        "g2_native_source_ticker": None,
        "source_ticker": None,
        "official_publication_verified": False,
        "rights_verified": False,
        "full_pdf_stored": False,
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "complete_source_coverage": False,
        "human_direct_fact_approval": False,
        "staging_authorization_sha256": payload["staging_authorization_sha256"],
        "g2_ui_snapshots_by_manifest": {manifest_sha: snapshot},
        "g2_ui_snapshot": snapshot,
    }


def verify_exact_tc02_staged_envelope(*, rule: Mapping[str, Any], packet: Any, using: str) -> bool:
    """Read exactly one inactive pending SQLite envelope and compare every field."""
    try:
        from ai_knowledge.models import KnowledgeDocumentVersion

        authorization, authorization_sha, authorization_path = load_stage_authorization()
        if not _database_alias_matches_authorization(using, authorization):
            return False
        manifest_path = Path(str(rule.get("manifest_path") or "")).resolve()
        manifest_raw = manifest_path.read_bytes()
        manifest = json.loads(manifest_raw.decode("utf-8"))
        payload = build_tc02_import_payload(
            manifest_path,
            manifest_raw=manifest_raw,
            manifest=manifest,
            rule=rule,
        )
        storage = authorization["storage_partition"]
        if (
            authorization_sha != payload["staging_authorization_sha256"]
            or authorization_path != Path(payload["snapshot"]["staging_authorization"]["path"])
            or manifest_path != packet.manifest_path.resolve()
        ):
            return False
        rows = list(KnowledgeDocumentVersion.objects.using(using).select_related("document").filter(
            document__tenant_key=storage["tenant_key"],
            document__corpus_id=storage["corpus_id"],
            document__ticker=storage["storage_partition_ticker"],
            document__period_end=date.fromisoformat(storage["period_end_value"]),
            document__report_type=storage["report_type"],
            document__consolidated=storage["consolidated"],
        ))
        if len(rows) != 1:
            return False
        version = rows[0]
        document = version.document
        expected_metadata = expected_tc02_metadata(payload)
        canonical_sha = _sha(payload["canonical_raw"])
        expected_source = packet.source_document
        expected_source_file = Path(urlparse(str(expected_source.get("source_uri") or "")).path).name
        if not expected_source_file:
            expected_source_file = f"tc02-{storage['version_id']}-source-reference"
        return bool(
            document.tenant_key == storage["tenant_key"]
            and document.corpus_id == storage["corpus_id"]
            and document.ticker == storage["storage_partition_ticker"]
            and document.period_end == date.fromisoformat(storage["period_end_value"])
            and document.report_type == storage["report_type"]
            and document.consolidated is storage["consolidated"]
            and document.language == "vi"
            and version.version_id == storage["version_id"]
            and len(version.version_id) <= 71
            and version.source_sha256 == expected_source["source_sha256"]
            and version.content_sha256 == canonical_sha
            and version.source_uri == expected_source["source_uri"]
            and version.source_file == expected_source_file
            and version.page_count == 0
            and version.parser_version == "tc02-sqlite-stage/1"
            and version.normalizer_version == "tc02-sqlite-stage/1"
            and version.chunker_version == "tc02-sqlite-stage/1"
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
    except (AttributeError, KeyError, OSError, TypeError, ValueError, TC02StageContractError, ContractError):
        return False
