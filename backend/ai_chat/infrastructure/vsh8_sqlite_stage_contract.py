"""Strict inactive SQLite envelope contract for the approved VSH8 test unit."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any, Mapping

from django.conf import settings
from django.db import connections


ROOT = Path(r"D:\VSCode\AICHAT_STOCK")
BASE = ROOT / "output/r3_g2_ui_20261007/full_runtime_enable001"
MANIFEST_PATH = BASE / "vsh_tc01_selected8_chat_product_overlay001/data/vsh8_selected8_chat_manifest001.json"
MANIFEST_SHA256 = "42a36e75704088b1a984b31b078211d1bece129a03c8b54773d527207e0ca72f"
AUTH_PATH = BASE / "root_vsh_eight_sqlite_stage_contract_authorization001.json"
AUTH_SHA256 = "44c078aed8b59ea113a817d197b1ed6aef9e5660257db7bc3448ad5ec18084c1"
ALIAS_SETTING = "AI_CHAT_G2_UI_TEST_DATABASE_ALIAS"


class Vsh8StageContractError(ValueError):
    pass


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _read_json(path: Path, digest: str, label: str) -> tuple[bytes, dict[str, Any]]:
    raw = path.read_bytes()
    if _sha(raw) != digest:
        raise Vsh8StageContractError(f"{label}_hash_mismatch")
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise Vsh8StageContractError(f"{label}_shape_invalid")
    return raw, value


def _root_authorization() -> dict[str, Any]:
    _, auth = _read_json(AUTH_PATH, AUTH_SHA256, "vsh8_stage_authorization")
    expected = {
        "tenant_key": "public",
        "corpus_id": "g2-bounded-chat-test-20261007",
        "storage_partition_ticker": "TC01",
        "report_type": "g2_test_snapshot_tc01_vsh_selected_eight_bank_loan_balances",
        "period_end_value": "2025-12-31",
        "period_end_is_semantic": False,
        "consolidated": True,
        "consolidated_is_semantic": False,
        "ticker_is_source_or_entity_identifier": False,
        "version_id": "g2ui-tc01-e7ffa3d8549e59a174189e53d2b49",
        "version_id_max_length": 71,
    }
    if auth.get("storage_partition") != expected:
        raise Vsh8StageContractError("vsh8_stage_authorization_scope_invalid")
    state = auth.get("expected_state")
    if not isinstance(state, dict) or state != {
        "lifecycle": "staged",
        "mechanical_acceptance": "pending",
        "retrieval_acceptance": "pending",
        "answer_acceptance": "pending",
        "is_active": False,
        "published_at": None,
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "human_direct_fact_approval": False,
        "complete_source_coverage": False,
    }:
        raise Vsh8StageContractError("vsh8_stage_state_invalid")
    if auth.get("source_ticker") is not None or auth.get("native_query_ticker") != "":
        raise Vsh8StageContractError("vsh8_ticker_scope_invalid")
    if auth.get("source_reporting_scope") != "consolidated":
        raise Vsh8StageContractError("vsh8_source_scope_invalid")
    return auth


def _read_product_profile(rule: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any], bytes]:
    if (
        rule.get("g2_vsh8_selected8_balance_chat") is not True
        or str(rule.get("manifest_path")) != str(MANIFEST_PATH)
        or str(rule.get("sha256", "")).lower() != MANIFEST_SHA256
    ):
        raise Vsh8StageContractError("vsh8_registry_rule_invalid")
    raw, manifest = _read_json(MANIFEST_PATH, MANIFEST_SHA256, "vsh8_product_manifest")
    auth = _root_authorization()
    if manifest.get("staging_authorization") != {"path": str(AUTH_PATH), "sha256": AUTH_SHA256}:
        raise Vsh8StageContractError("vsh8_product_authorization_pin_invalid")
    if manifest.get("storage_partition") != auth.get("storage_partition"):
        raise Vsh8StageContractError("vsh8_product_storage_mismatch")
    if manifest.get("source_ticker") is not None or manifest.get("native_ticker") is not None:
        raise Vsh8StageContractError("vsh8_product_ticker_scope_invalid")
    if manifest.get("source_document_observed_as_of") != "2025-12-31":
        raise Vsh8StageContractError("vsh8_document_clock_invalid")
    if manifest.get("ordinary_review_snapshot_as_of") != auth.get("ordinary_review_snapshot_as_of"):
        raise Vsh8StageContractError("vsh8_review_clock_invalid")
    return manifest, auth, raw


def _read_pin(pin: Mapping[str, Any], label: str) -> tuple[bytes, Path]:
    if not isinstance(pin, Mapping):
        raise Vsh8StageContractError(f"{label}_pin_missing")
    path_text = str(pin.get("path") or "")
    digest = str(pin.get("sha256") or "").lower()
    if not path_text or len(digest) != 64:
        raise Vsh8StageContractError(f"{label}_pin_invalid")
    path = Path(path_text)
    raw = path.read_bytes()
    if _sha(raw) != digest:
        raise Vsh8StageContractError(f"{label}_sha256_mismatch")
    return raw, path


def _snapshot_payload(manifest_path: Path, manifest_raw: bytes, manifest: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], bytes]:
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, dict):
        raise Vsh8StageContractError("vsh8_artifacts_missing")
    pins = {}
    for name in ("canonical", "review_bundle", "producer_config", "review_evidence_snapshot", "source_input", "native_actual_answers", "native_formal_acceptance"):
        pins[name] = artifacts.get(name)
        if not isinstance(pins[name], dict):
            raise Vsh8StageContractError(f"vsh8_{name}_pin_missing")
    canonical_raw, canonical_path = _read_pin(pins["canonical"], "canonical")
    canonical = json.loads(canonical_raw.decode("utf-8"))
    docs = canonical.get("documents")
    if len(docs or []) != 1:
        raise Vsh8StageContractError("vsh8_document_scope_invalid")
    document = docs[0]
    if (
        document.get("id") != manifest["source_projection"]["source_document_id"]
        or document.get("source_version_id") != manifest["source_projection"]["source_version_id"]
        or document.get("ticker") is not None
        or document.get("reporting_scope") != "consolidated"
        or document.get("temporal", {}).get("observed_as_of") != "2025-12-31"
        or document.get("temporal", {}).get("known_at") is not None
        or document.get("temporal", {}).get("publication_at") is not None
    ):
        raise Vsh8StageContractError("vsh8_source_document_mismatch")
    bundle_raw, bundle_path = _read_pin(pins["review_bundle"], "review_bundle")
    bundle = json.loads(bundle_raw.decode("utf-8"))
    producer_raw, producer_path = _read_pin(pins["producer_config"], "producer_config")
    external_raw, external_path = _read_pin(pins["review_evidence_snapshot"], "review_evidence_snapshot")
    source_input_raw, source_input_path = _read_pin(pins["source_input"], "source_input")
    actual_native_raw, _ = _read_pin(pins["native_actual_answers"], "native_actual_answers")
    formal_native_raw, _ = _read_pin(pins["native_formal_acceptance"], "native_formal_acceptance")
    if _sha(actual_native_raw) != manifest["native_packet_contract"]["raw_native_answers_sha256"]:
        raise Vsh8StageContractError("vsh8_native_answer_pin_invalid")
    if _sha(formal_native_raw) != manifest["source_native_acceptance_sha256"]:
        raise Vsh8StageContractError("vsh8_native_acceptance_pin_invalid")
    # Review export resolution is already part of the accepted worker contract;
    # keep the same declared paths and digest in the snapshot.
    try:
        from ai_chat.infrastructure.g2_ui_review_config_selector import resolve_review_export_binding

        producer = json.loads(producer_raw.decode("utf-8"))
        review_binding = resolve_review_export_binding(producer, producer_config_path=producer_path, manifest=manifest, canonical=canonical)
    except Exception as exc:
        raise Vsh8StageContractError("vsh8_review_export_binding_invalid") from exc
    if Path(review_binding["review_bundle_path"]).resolve() != bundle_path.resolve():
        raise Vsh8StageContractError("vsh8_review_bundle_path_mismatch")
    entry = manifest.get("entrypoint")
    components = manifest.get("components")
    if not isinstance(entry, dict) or not isinstance(components, dict) or len(components) != 13:
        raise Vsh8StageContractError("vsh8_runtime_pins_invalid")
    _read_pin(entry, "entrypoint")
    component_config = {}
    for name, pin in components.items():
        _read_pin(pin, f"component_{name}")
        component_config[name] = {"path": pin["path"], "sha256": pin["sha256"]}
    queries = manifest.get("queries")
    if not isinstance(queries, list) or len(queries) != 1 or queries[0] != manifest["approved_native_query"]:
        raise Vsh8StageContractError("vsh8_query_template_invalid")
    snapshot = {
        "schema": "g2-ui-chat-snapshot/v1",
        "manifest_sha256": _sha(manifest_raw),
        "canonical_sha256": _sha(canonical_raw),
        "manifest": manifest,
        "storage_partition": manifest["storage_partition"],
        "manifest_source": {"filename": manifest_path.name, "sha256": _sha(manifest_raw), "base64": base64.b64encode(manifest_raw).decode("ascii")},
        "unit_key": manifest["unit_key"],
        "canonical": {"sha256": _sha(canonical_raw), "base64": base64.b64encode(canonical_raw).decode("ascii")},
        "source_input": {"sha256": _sha(source_input_raw), "base64": base64.b64encode(source_input_raw).decode("ascii")},
        "source_input_path": str(source_input_path),
        "review_bundle": {"sha256": _sha(bundle_raw), "base64": base64.b64encode(bundle_raw).decode("ascii")},
        "review_bundle_path": str(bundle_path),
        "review_export_sha256": review_binding["review_export_sha256"],
        "external_evidence": {"path": str(external_path), "sha256": _sha(external_raw)},
        "query_templates": queries,
        "review_snapshot_at": manifest["ordinary_review_snapshot_as_of"],
        "entrypoint": {"path": str(entry["path"]), "sha256": str(entry["sha256"]).lower()},
        "components": component_config,
        "synthetic_only": False,
        "factual_authority_verified": False,
        "source_authority_status": "NOT_VERIFIED",
        "lifecycle": "staged",
        "is_active": False,
        "source_only": True,
        "human_direct_fact_approval": False,
    }
    return snapshot, {"canonical": canonical, "document": document, "bundle": bundle}, canonical_raw


def build_vsh8_import_payload(manifest_path: Path, *, manifest_raw: bytes, manifest: dict[str, Any], rule: Mapping[str, Any]) -> dict[str, Any]:
    if manifest_path.resolve() != MANIFEST_PATH.resolve() or _sha(manifest_raw) != MANIFEST_SHA256:
        raise Vsh8StageContractError("vsh8_manifest_pin_invalid")
    if manifest != json.loads(manifest_raw.decode("utf-8")):
        raise Vsh8StageContractError("vsh8_manifest_bytes_mismatch")
    approved_manifest, auth, _ = _read_product_profile(rule)
    if manifest != approved_manifest:
        raise Vsh8StageContractError("vsh8_manifest_rule_mismatch")
    snapshot, source, canonical_raw = _snapshot_payload(manifest_path, manifest_raw, manifest)
    return {
        "vsh8_stage": True,
        "manifest": manifest,
        "manifest_rule": dict(rule),
        "manifest_raw": manifest_raw,
        "manifest_sha256": MANIFEST_SHA256,
        "authorization": auth,
        "storage_partition": auth["storage_partition"],
        "corpus_id": auth["storage_partition"]["corpus_id"],
        "canonical": source["canonical"],
        "canonical_raw": canonical_raw,
        "document": source["document"],
        "snapshot": snapshot,
    }


def expected_vsh8_metadata(payload: Mapping[str, Any]) -> dict[str, Any]:
    if payload.get("vsh8_stage") is not True:
        raise Vsh8StageContractError("vsh8_payload_missing")
    manifest = payload["manifest"]
    storage = payload["storage_partition"]
    snapshot = payload["snapshot"]
    document = payload["document"]
    return {
        "source_document_id": document["id"],
        "source_version_id": document["source_version_id"],
        "source_document_ids": [document["id"]],
        "source_version_ids": [document["source_version_id"]],
        "approved_manifest_sha256": payload["manifest_sha256"],
        "test_unit_key": manifest["unit_key"],
        "source_time_basis": "point_observation",
        "storage_period_end_is_semantic": False,
        "storage_consolidated_is_semantic": False,
        "g2_nonsemantic_storage_partition": True,
        "g2_vsh8_stage_marker": True,
        "g2_storage_partition_ticker": storage["storage_partition_ticker"],
        "g2_source_ticker": None,
        "g2_native_source_ticker": None,
        "g2_source_reporting_scope": "consolidated",
        "g2_selected_record_ids": list(manifest["selected_record_ids"]),
        "g2_ui_snapshot": snapshot,
        "g2_ui_snapshots_by_manifest": {payload["manifest_sha256"]: snapshot},
        "g2_source_authority_status": "NOT_VERIFIED",
        "g2_factual_authority_verified": False,
        "g2_human_direct_fact_approval": False,
        "g2_complete_source_coverage": False,
        "g2_coverage_status": "partial",
    }


def _authorized_database(alias: str, authorization: Mapping[str, Any]) -> bool:
    if alias != str(getattr(settings, ALIAS_SETTING, "default")):
        return False
    try:
        configured = connections[alias].settings_dict
        return (
            configured.get("ENGINE") == "django.db.backends.sqlite3"
            and Path(str(configured.get("NAME") or "")).resolve() == Path(str(authorization.get("permitted_database_path") or "")).resolve()
        )
    except Exception:
        return False


def verify_exact_vsh8_staged_envelope(*, rule: Mapping[str, Any], profile: tuple[dict[str, Any], dict[str, Any]], using: str) -> bool:
    """Read one exactly pinned pending envelope; never use a JSON-only fallback."""
    try:
        manifest, support = profile
        payload = build_vsh8_import_payload(
            MANIFEST_PATH,
            manifest_raw=MANIFEST_PATH.read_bytes(),
            manifest=manifest,
            rule=rule,
        )
        auth = support["authorization"]
        if not _authorized_database(using, auth):
            return False
        from ai_knowledge.models import KnowledgeDocument, KnowledgeDocumentVersion

        storage = payload["storage_partition"]
        rows = list(KnowledgeDocumentVersion.objects.using(using).select_related("document").filter(
            document__tenant_key=storage["tenant_key"],
            document__corpus_id=storage["corpus_id"],
            document__ticker=storage["storage_partition_ticker"],
            document__period_end=date.fromisoformat(storage["period_end_value"]),
            document__report_type=storage["report_type"],
            document__consolidated=storage["consolidated"],
            version_id=storage["version_id"],
            lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
            mechanical_acceptance="pending",
            retrieval_acceptance="pending",
            answer_acceptance="pending",
            is_active=False,
            published_at__isnull=True,
        ))
        if len(rows) != 1:
            return False
        version = rows[0]
        if version.source_metadata != expected_vsh8_metadata(payload):
            return False
        expected_state = auth["expected_state"]
        if (
            version.lifecycle != KnowledgeDocumentVersion.Lifecycle.STAGED
            or version.mechanical_acceptance != expected_state["mechanical_acceptance"]
            or version.retrieval_acceptance != expected_state["retrieval_acceptance"]
            or version.answer_acceptance != expected_state["answer_acceptance"]
            or version.is_active is not False
            or version.published_at is not None
            or version.source_sha256 != manifest["source_projection"]["source_sha256"]
            or version.version_id != storage["version_id"]
            or version.document.ticker != "TC01"
            or version.document.report_type != storage["report_type"]
            or version.document.consolidated is not True
        ):
            return False
        return True
    except Exception:
        return False
