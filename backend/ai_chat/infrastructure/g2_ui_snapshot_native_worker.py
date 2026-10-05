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
from pathlib import Path, PurePosixPath
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_chat.infrastructure.g2_ui_manifest_registry import approved_manifest_rule


_PREDICATES_BY_CODE = {
    "QT01": "HAS_BOARD_MEMBER",
    "QT02": "HAS_EXECUTIVE",
    "QT05": "HAS_CHIEF_ACCOUNTANT",
}


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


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


def run(request: dict[str, Any]) -> dict[str, Any]:
    snapshot = request.get("snapshot")
    if not isinstance(snapshot, dict) or snapshot.get("schema") != "g2-ui-chat-snapshot/v1":
        raise ValueError("snapshot_schema_invalid")
    manifest_source = snapshot.get("manifest_source")
    if not isinstance(manifest_source, dict):
        raise ValueError("trusted_manifest_pin_missing")
    manifest_raw = _decode_pinned(manifest_source, label="manifest")
    manifest_sha = _sha(manifest_raw)
    manifest_rule = approved_manifest_rule(
        filename=str(manifest_source.get("filename") or ""),
        sha256=manifest_sha,
    )
    if manifest_rule is None:
        raise ValueError("trusted_manifest_pin_refused")
    try:
        trusted_manifest = json.loads(manifest_raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("trusted_manifest_json_invalid") from exc
    manifest = snapshot.get("manifest")
    if manifest != trusted_manifest:
        raise ValueError("embedded_manifest_mismatch")
    if not isinstance(manifest, dict) or manifest.get("schema") != "g2-temporary-chat-source-manifest/v1":
        raise ValueError("manifest_schema_invalid")
    if (
        manifest.get("test_corpus_id") != "g2-bounded-chat-test-20261005"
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

    canonical_raw = _decode_pinned(snapshot["canonical"], label="canonical")
    expected_artifacts = manifest.get("artifacts") or {}
    if _sha(canonical_raw) != str((expected_artifacts.get("canonical") or {}).get("sha256", "")).lower():
        raise ValueError("trusted_canonical_pin_mismatch")
    canonical = json.loads(canonical_raw.decode("utf-8"))
    bundle_raw = _decode_pinned(snapshot["review_bundle"], label="review_bundle")
    if _sha(bundle_raw) != str((expected_artifacts.get("review_bundle") or {}).get("sha256", "")).lower():
        raise ValueError("trusted_review_bundle_pin_mismatch")
    bundle_data = json.loads(bundle_raw.decode("utf-8"))
    if not isinstance(bundle_data, dict) or not isinstance(bundle_data.get("files"), dict):
        raise ValueError("review_bundle_shape_invalid")
    producer_pin = expected_artifacts.get("producer_config") or {}
    producer_path = Path(str(producer_pin.get("path", "")))
    if not producer_path.is_file() or _sha(producer_path.read_bytes()) != str(producer_pin.get("sha256", "")).lower():
        raise ValueError("trusted_producer_config_pin_mismatch")
    try:
        producer_config = json.loads(producer_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("trusted_producer_config_invalid") from exc
    if str(producer_config.get("review_export_sha256", "")).lower() != str(snapshot.get("review_export_sha256", "")).lower():
        raise ValueError("trusted_review_export_digest_mismatch")
    external = snapshot.get("external_evidence")
    if not isinstance(external, dict):
        raise ValueError("external_evidence_pin_invalid")
    if str(external.get("sha256", "")).lower() != str(
        (expected_artifacts.get("review_evidence_snapshot") or {}).get("sha256", "")
    ).lower():
        raise ValueError("trusted_external_evidence_pin_mismatch")
    external_path = Path(str(external.get("path", "")))
    if str(external_path) != str((expected_artifacts.get("review_evidence_snapshot") or {}).get("path", "")):
        raise ValueError("trusted_external_evidence_path_mismatch")
    if not external_path.is_file() or _sha(external_path.read_bytes()) != str(external.get("sha256", "")).lower():
        raise ValueError("external_evidence_pin_mismatch")
    approval_pin = expected_artifacts.get("human_approval") or {}
    approval_path = Path(str(approval_pin.get("path", "")))
    if not approval_path.is_file() or _sha(approval_path.read_bytes()) != str(approval_pin.get("sha256", "")).lower():
        raise ValueError("trusted_human_approval_pin_mismatch")
    try:
        approval_raw = approval_path.read_bytes()
        approval = json.loads(approval_raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("trusted_human_approval_invalid") from exc
    expected_approval_id = str(approval.get("approval_id") or approval.get("id") or _sha(approval_raw))
    if (
        snapshot.get("human_approval_sha256") != str(approval_pin.get("sha256", "")).lower()
        or snapshot.get("human_approval_id") != expected_approval_id
    ):
        raise ValueError("trusted_human_approval_metadata_mismatch")
    bundle_path = Path(str(snapshot.get("review_bundle_path", "")))
    if str(bundle_path) != str((expected_artifacts.get("review_bundle") or {}).get("path", "")):
        raise ValueError("trusted_review_bundle_path_mismatch")
    if not bundle_path.is_file() or _sha(bundle_path.read_bytes()) != str(snapshot["review_bundle"]["sha256"]).lower():
        raise ValueError("review_bundle_source_pin_mismatch")

    entry = manifest.get("entrypoint") or {}
    if snapshot.get("entrypoint") != entry:
        raise ValueError("trusted_entrypoint_declaration_mismatch")
    entry_path = Path(str(entry.get("path", "")))
    if not entry_path.is_file() or _sha(entry_path.read_bytes()) != str(entry.get("sha256", "")).lower():
        raise ValueError("current_entrypoint_pin_mismatch")
    components = manifest.get("components")
    # The entrypoint is pinned independently above; the manifest contains the
    # thirteen imported runtime components.
    if not isinstance(components, dict) or len(components) != 13:
        raise ValueError("current_component_manifest_invalid")
    component_config: dict[str, dict[str, str]] = {}
    if snapshot.get("components") != components:
        raise ValueError("trusted_component_declaration_mismatch")
    for name, pin in components.items():
        if not isinstance(pin, dict):
            raise ValueError("current_component_manifest_invalid")
        path = Path(str(pin.get("path", "")))
        expected = str(pin.get("sha256", "")).lower()
        if not path.is_file() or _sha(path.read_bytes()) != expected:
            raise ValueError(f"current_component_pin_mismatch:{name}")
        component_config[str(name)] = {"path": str(path), "expected_sha256": expected}

    code = str(request.get("business_code", ""))
    if code not in _PREDICATES_BY_CODE or code not in manifest_rule["business_codes"]:
        raise ValueError("business_code_unsupported")
    raw_observed_day = request.get("observed_as_of")
    observed_day = str(raw_observed_day) if raw_observed_day not in (None, "") else ""
    if code in {"QT02", "QT05"} and observed_day != "2025-12-31":
        return {"status": "NO_MATCH", "reason": "source_observation_date_unavailable"}
    if code == "QT01" and observed_day:
        return {"status": "NO_MATCH", "reason": "qt01_point_date_filter_unsupported"}
    templates = snapshot.get("query_templates")
    if not isinstance(templates, list) or templates != manifest.get("queries"):
        raise ValueError("query_templates_invalid")
    matches = [item for item in templates if isinstance(item, dict) and item.get("business_code") == code]
    if len(matches) != 1:
        raise ValueError("query_template_scope_invalid")
    query = dict(matches[0])
    source_role_filter = str(request.get("source_role_filter", ""))
    if source_role_filter:
        allowed_roles = {"General Director", "Deputy General Director"} if code == "QT02" else set()
        if source_role_filter not in allowed_roles:
            raise ValueError("source_role_filter_invalid")
        # Keep the native query on the approved source selector. The caller's
        # Vietnamese role wording is applied only as an exact raw-role filter
        # after the admitted native claims are returned.
        native_query_text = str(query.get("text", ""))
    elif code == "QT01":
        native_query_text = str(query.get("text", ""))
    else:
        native_query_text = str(request.get("query_text", ""))
    query["text"] = native_query_text
    query["query_text"] = native_query_text
    if (
        not query["text"]
        or query.get("observed_as_of") != (observed_day or None)
        or query.get("ticker") != manifest_rule["ticker"]
        or query.get("document_id") != canonical.get("documents", [{}])[0].get("id")
        or query.get("predicate") != _PREDICATES_BY_CODE[code]
        or query.get("operation") != "lookup"
        or query.get("fetch_all") is not False
    ):
        raise ValueError("query_template_binding_invalid")

    config = {
            "schema": "qt-direct-integrated-config/1",
            "revision": "b35",
            "run_id": f"g2-ui-{code.lower()}-read-only",
            "snapshot_at": str(snapshot.get("review_snapshot_at", "")),
            "entrypoint_pin": {"path": str(entry_path), "sha256": str(entry["sha256"]).lower()},
            "components": {
                name: {"path": item["path"], "sha256": item["expected_sha256"]}
                for name, item in component_config.items()
            },
            "queries": [query],
            "review_bundle": {
                **bundle_data,
                "_bundle_root": str(bundle_path.parent),
            },
            "review_export_sha256": str(snapshot.get("review_export_sha256", "")).lower(),
            "review_evidence_snapshot_path": str(external_path),
            "review_evidence_snapshot_sha256": str(external["sha256"]).lower(),
        }

    module = _load_entrypoint(entry_path)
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
    if document_id not in canonical_document_ids:
        raise ValueError("native_document_scope_invalid")
    scoped = module._scope_canonical(canonical, document_id)
    trace: dict[str, Any] = {}
    admission, binding = module._admit_review(
        canonical=scoped,
        bundle=bundle,
        bundle_root=bundle_root,
        component_config=resolved_components,
        queries=runtime_queries,
    )
    module._validate_qt_native_subject_selectors(queries=runtime_queries, binding=binding)
    native_result = module._run_native_answers(
        canonical=canonical,
        binding=binding,
        queries=runtime_queries,
        component_config=resolved_components,
        access_policy_key=str(admission.get("access_policy_key", "")),
        trace=trace,
        canonical_scope_sha256=module._record_json_hash(scoped),
        review_bundle=bundle,
        bundle_root=bundle_root,
    )
    answer_entries = native_result.get("answers") or {}
    if len(answer_entries) != 1:
        raise ValueError("native_answer_scope_invalid")
    answer_entry = next(iter(answer_entries.values()))
    answer_data = answer_entry.get("answer") if isinstance(answer_entry, dict) else None
    if not isinstance(answer_data, dict):
        raise ValueError("native_answer_invalid")
    if code == "QT01":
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
        "observed_as_of": observed_day,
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
        "answer": answer_data,
    }


def main() -> int:
    if len(sys.argv) != 2:
        print(json.dumps({"status": "ERROR", "code": "request_path_required"}))
        return 2
    try:
        request_raw = Path(sys.argv[1]).read_bytes()
        request = json.loads(request_raw.decode("utf-8"))
        result = run(request)
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
        return 0
    except Exception as exc:
        code = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        print(json.dumps({"status": "ERROR", "code": code}, ensure_ascii=False, separators=(",", ":")))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
