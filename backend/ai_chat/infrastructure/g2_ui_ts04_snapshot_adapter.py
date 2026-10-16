"""Exact TS04 source-context adapter for the inactive G2 Chat snapshot.

The caller must first select an exact reviewed manifest, verify its bytes and
run B35 admission/native lookup. This module then rechecks the resulting DTO
against the manifest and canonical source before shaping a bounded UI answer.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import re
import unicodedata
from typing import Any


MANIFEST_FILENAME = "approved_vsh_ts04_chat_manifest002.json"
MANIFEST_SHA256 = "8764b402554c582c70fe6c1734adca80924794337e5d23b353d87756125cb4bb"
CANONICAL_SHA256 = "dc93d416868a4cb8d0864926a23a3d31cffa57798ae0fd88d5f74a2e28cba559"
NATIVE_ACCEPTANCE_SHA256 = "d554c39aac8f6b871913c7cdbd2c5217d04c20dc4e2a7157c68654fb9b9e20e6"
NATIVE_ARCHIVE_SHA256 = "698c8ed7b172a304b1663c5e254d3c82f5e31586b16d898557af3ee46bc9bbf0"
SOURCE_VERSION_ID = "public-pdf-sha256-9727e5fb1fbec041a9f95f01db4fd176be435c0f6778dc5d8f965cc658d471a6"
SOURCE_CHUNK_ID = "vsh-ar2025-physical033-ts04-transcription-001"
SOURCE_DOCUMENT_ID = "r3-relations/1.3.0/r3-goi2-20261002-b35/source_document_55f3ce829a0e3f9fe375668d304b82b1"
NATIVE_SUBJECT_ID = "native-vsh-ts04-root-delegated-001"
CANONICAL_OPERATOR_ID = "r3-relations/1.3.0/r3-goi2-20261002-b35/entity_7afc67961f1405d7ebc55427736f2516"
REPORT_CONTEXT_YEAR = "2025"
STORAGE_PERIOD_KEY = "2025-12-31"


class Ts04Refusal(ValueError):
    """A fail-closed refusal with a stable, testable reason code."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _fold(value: Any) -> str:
    text = str(value or "").casefold().translate({0x0110: "d", 0x0111: "d"})
    return "".join(
        char for char in unicodedata.normalize("NFD", text)
        if unicodedata.category(char) != "Mn"
    )


def load_candidate_manifest(raw: bytes, *, filename: str) -> dict[str, Any]:
    if filename != MANIFEST_FILENAME or _sha(raw) != MANIFEST_SHA256:
        raise Ts04Refusal("ts04_manifest_pin_mismatch")
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Ts04Refusal("ts04_manifest_invalid") from exc
    if (
        manifest.get("candidate_status") != "READY_FOR_INACTIVE_G2_CHAT_STAGING"
        or manifest.get("ticker") != "VSH"
        or manifest.get("tenant_key") != "public"
        or manifest.get("business_codes") != ["TS04"]
        or manifest.get("report_type") != "g2_test_snapshot_ts04"
        or manifest.get("version_tag") != "2025-context"
        or manifest.get("reporting_scope") != "unknown"
        or manifest.get("period_end") is not None
        or manifest.get("source_time_basis") != "report_year_context_only"
        or manifest.get("report_context_year") != REPORT_CONTEXT_YEAR
        or manifest.get("human_direct_fact_approval") is not False
        or manifest.get("reviewer_id") != "root-delegated-public-g2"
    ):
        raise Ts04Refusal("ts04_manifest_scope_invalid")
    artifacts = manifest.get("artifacts") or {}
    if (
        (artifacts.get("canonical") or {}).get("sha256") != CANONICAL_SHA256
        or (artifacts.get("native_actual_archive") or {}).get("sha256") != NATIVE_ARCHIVE_SHA256
        or (artifacts.get("native_source_native_acceptance") or {}).get("sha256") != NATIVE_ACCEPTANCE_SHA256
        or len(manifest.get("components") or {}) != 13
        or (manifest.get("entrypoint") or {}).get("sha256") != "27740d416f91f6fd4cdf89cdcd515a4c47e2a59a7f3bc156e7ff8bda23747e9e"
    ):
        raise Ts04Refusal("ts04_artifact_pin_mismatch")
    return manifest


def validate_storage_partition(
    *,
    manifest: dict[str, Any],
    canonical: dict[str, Any],
    snapshot: dict[str, Any],
    db_document: dict[str, Any],
) -> dict[str, Any]:
    """Validate DB-only required columns without treating them as source facts."""
    part = manifest.get("storage_partition")
    required = (part or {}).get("explicit_storage_metadata_required") or {}
    if (
        not isinstance(part, dict)
        or part.get("period_end_value") != STORAGE_PERIOD_KEY
        or part.get("period_end_semantics") != "storage_partition_only_not_source_period"
        or part.get("consolidated_value") is not False
        or part.get("consolidated_semantics") != "storage_partition_only_not_separate_scope"
        or required.get("period_end_storage_key_only") is not True
        or required.get("consolidated_storage_value_only") is not True
        or required.get("canonical_period_end") is not None
        or required.get("canonical_reporting_scope") != "unknown"
        or required.get("source_time_basis") != "report_year_context_only"
        or required.get("report_context_year") != REPORT_CONTEXT_YEAR
    ):
        raise Ts04Refusal("ts04_storage_partition_policy_invalid")

    envelopes = (db_document.get("source_metadata") or {}).get("g2_ui_snapshots_by_manifest")
    envelope = envelopes.get(MANIFEST_SHA256) if isinstance(envelopes, dict) else None
    if not isinstance(envelope, dict):
        raise Ts04Refusal("ts04_snapshot_envelope_missing")
    if (
        envelope.get("schema") != "g2-ui-chat-snapshot/v1"
        or envelope.get("manifest_sha256") != MANIFEST_SHA256
        or envelope.get("canonical_sha256") != CANONICAL_SHA256
        or envelope.get("manifest") != manifest
        or envelope.get("storage_partition") != part
    ):
        raise Ts04Refusal("ts04_snapshot_manifest_binding_invalid")

    expected_db = {
        "tenant_key": "public",
        "corpus_id": manifest.get("test_corpus_id"),
        "ticker": "VSH",
        "report_type": manifest.get("report_type"),
        "version_tag": manifest.get("version_tag"),
        "period_end": STORAGE_PERIOD_KEY,
        "consolidated": False,
        "lifecycle": "staged",
        "is_active": False,
        "mechanical_acceptance": "pending",
        "retrieval_acceptance": "pending",
        "answer_acceptance": "pending",
    }
    for key, expected in expected_db.items():
        value = db_document.get(key)
        if key == "period_end" and hasattr(value, "isoformat"):
            value = value.isoformat()
        if value != expected:
            raise Ts04Refusal("ts04_storage_partition_row_mismatch")

    binding = manifest.get("native_runtime_binding_expectation") or {}
    canonical_doc = _one(canonical.get("documents", []), "id", SOURCE_DOCUMENT_ID)
    temporal = canonical_doc.get("temporal") or {}
    if (
        canonical_doc.get("period_end") is not None
        or canonical_doc.get("reporting_scope") != "unknown"
        or canonical_doc.get("ticker") != "VSH"
        or canonical_doc.get("tenant_key") != "public"
        or canonical_doc.get("source_version_id") != SOURCE_VERSION_ID
        or temporal.get("reporting_period_end") is not None
        or temporal.get("observed_as_of") is not None
        or temporal.get("known_at") is not None
        or temporal.get("publication_at") is not None
        or temporal.get("valid_from") is not None
        or temporal.get("valid_to") is not None
        or binding.get("reporting_scope") != "unknown"
        or binding.get("source_known_as_of") is not None
        or binding.get("source_authority_status") != "NOT_VERIFIED"
        or binding.get("factual_authority_verified") is not False
    ):
        raise Ts04Refusal("ts04_canonical_temporal_scope_invalid")
    return canonical_doc


def _one(items: Any, key: str, value: str) -> dict[str, Any]:
    matches = [item for item in items if isinstance(item, dict) and item.get(key) == value]
    if len(matches) != 1:
        raise Ts04Refusal("ts04_source_identity_ambiguous")
    return matches[0]


def _exact_sequence(value: Any, expected: tuple[str, ...]) -> bool:
    """Accept Native DTO arrays before/after JSON encoding, never loose containers."""
    return isinstance(value, (list, tuple)) and tuple(value) == expected


def _query_targets(manifest: dict[str, Any], request: dict[str, Any]) -> list[dict[str, Any]]:
    text = str(request.get("text") or "")
    folded = _fold(text)
    if (
        request.get("tenant_key") != "public"
        or str(request.get("ticker") or "").upper() != "VSH"
        or request.get("business_code") != "TS04"
        or str(request.get("predicate") or "OPERATES").upper() != "OPERATES"
        or request.get("operation") not in {"lookup", "list"}
        or request.get("fetch_all") is True
        or request.get("reporting_scope") not in {None, "unknown"}
        or any(request.get(key) not in (None, "") for key in (
            "observed_as_of", "as_of", "known_as_of", "knowledge_cutoff", "period",
        ))
    ):
        raise Ts04Refusal("ts04_request_scope_unsupported")
    entity_codes = {str(value).upper() for value in request.get("entities", []) if value}
    if entity_codes and entity_codes != {"VSH"}:
        raise Ts04Refusal("ts04_multi_issuer_or_wrong_ticker")
    ticker_tokens = set(re.findall(r"\b[A-Z]{3,4}\b", text))
    if ticker_tokens - {"VSH", "BCTC", "CTCP", "JSC", "PDF"}:
        raise Ts04Refusal("ts04_multi_issuer_or_wrong_ticker")

    if re.search(r"(?<!\d)(?:20\d{2}-\d{1,2}-\d{1,2}|\d{1,2}[./-]\d{1,2}[./-]20\d{2})(?!\d)", text):
        raise Ts04Refusal("ts04_exact_date_unsupported")
    if any(term in folded for term in (
        "hien tai", "hien nay", "bay gio", "moi nhat", "current", "currently", "today", "latest", "now",
    )):
        raise Ts04Refusal("ts04_current_status_unsupported")
    years = set(re.findall(r"(?<!\d)20\d{2}(?!\d)", text))
    if years != {REPORT_CONTEXT_YEAR}:
        raise Ts04Refusal("ts04_report_year_context_required")
    if not any(term in folded for term in ("bao cao", "annual report", "report context", "report year")):
        raise Ts04Refusal("ts04_report_year_context_required")
    if any(term in folded for term in (
        "hien tai", "hien nay", "bay gio", "moi nhat", "current", "currently", "today", "latest", "now",
        "bao nhieu", "so luong", "count", "total", "tong cong", "day du", "tat ca", "complete", "all plants",
        "so huu", "ownership", "own the", "control", "acquisition", "mua lai", "kiem soat",
        "consolidated", "hop nhat", "bao cao rieng", "separate report",
        "cong suat", "capacity", "design output", "san luong", "output",
    )):
        raise Ts04Refusal("ts04_intent_unsupported")
    issuer_position = folded.find("vsh")
    operation_positions = [p for p in (folded.find("van hanh"), folded.find("operat")) if p >= 0]
    if issuer_position < 0 or not operation_positions or min(operation_positions) < issuer_position:
        raise Ts04Refusal("ts04_inverse_or_unbound_direction")

    rows = manifest.get("source_rows") or []
    matched = [row for row in rows if _fold(row.get("plant_name")) in folded]
    if len(matched) > 1:
        raise Ts04Refusal("ts04_ambiguous_target")
    if matched:
        name_position = folded.find(_fold(matched[0].get("plant_name")))
        if name_position <= min(operation_positions):
            raise Ts04Refusal("ts04_inverse_or_unbound_direction")
        return matched
    if not any(term in folded for term in (
        "nhung nha may", "nha may thuy dien nao", "which plants", "which hydropower plants",
    )):
        raise Ts04Refusal("ts04_target_not_selected")
    return list(rows)


def _binding_matches(binding: dict[str, Any], manifest: dict[str, Any]) -> bool:
    expected = manifest.get("native_runtime_binding_expectation") or {}
    checks = {
        "native_subject_id": "native_subject_id",
        "canonical_source_subject_id": "canonical_source_subject_id",
        "source_document_id": "source_document_id",
        "source_version_id": "source_version_id",
        "ticker": "ticker",
        "tenant_key": "tenant_key",
        "reporting_scope": "reporting_scope",
        "source_known_as_of": "source_known_as_of",
    }
    return all(binding.get(actual) == expected.get(wanted) for actual, wanted in checks.items())


def adapt_native_answer(
    *,
    manifest_raw: bytes,
    manifest_filename: str,
    canonical_raw: bytes,
    snapshot: dict[str, Any],
    db_document: dict[str, Any],
    native_output: dict[str, Any],
    request: dict[str, Any],
    query_name: str,
    admission_status: str,
) -> dict[str, Any]:
    """Validate accepted B35 DTOs and return a source-bounded UI answer."""
    manifest = load_candidate_manifest(manifest_raw, filename=manifest_filename)
    if _sha(canonical_raw) != CANONICAL_SHA256:
        raise Ts04Refusal("ts04_canonical_pin_mismatch")
    try:
        canonical = json.loads(canonical_raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Ts04Refusal("ts04_canonical_invalid") from exc
    canonical_doc = validate_storage_partition(
        manifest=manifest, canonical=canonical, snapshot=snapshot, db_document=db_document,
    )
    rows = _query_targets(manifest, request)
    if native_output.get("status") != "PASS" or native_output.get("database_used") is not False:
        raise Ts04Refusal("ts04_native_run_not_admitted")
    if native_output.get("repository") != "isolated_in_memory_reviewed_release":
        raise Ts04Refusal("ts04_native_repository_invalid")
    if not _binding_matches(native_output.get("binding") or {}, manifest):
        raise Ts04Refusal("ts04_native_binding_mismatch")

    result = (native_output.get("answers") or {}).get(query_name)
    if not isinstance(result, dict) or admission_status != "ADMITTED":
        raise Ts04Refusal("ts04_query_not_admitted")
    query = result.get("query") or {}
    obligation = result.get("obligation") or {}
    if (
        query.get("ticker") != "VSH"
        or query.get("predicate") != "OPERATES"
        or query.get("direction") != "forward"
        or query.get("fetch_all") is not False
        or query.get("document_id") != SOURCE_DOCUMENT_ID
        or query.get("subject_entity_ids") != [CANONICAL_OPERATOR_ID]
        or obligation.get("kind") != "relationship"
        or not _exact_sequence(obligation.get("entities"), ("VSH",))
        or not _exact_sequence(obligation.get("relation_predicates"), ("OPERATES",))
        or obligation.get("fetch_all") is not False
        or obligation.get("period") is not None
    ):
        raise Ts04Refusal("ts04_native_query_binding_invalid")
    native_answer = result.get("answer") or {}
    routing = native_answer.get("routing_metadata") or {}
    if (
        native_answer.get("state") != "partial"
        or routing.get("source_time_basis") != "report_year_context_only"
        or routing.get("source_report_context_year") != REPORT_CONTEXT_YEAR
        or routing.get("complete") is not False
        or routing.get("complete_source_coverage") is not False
        or routing.get("reporting_scope") not in (None, "unknown")
        or any(routing.get(key) is not None for key in (
            "period", "observed_as_of", "source_known_as_of", "publication_at",
            "valid_from", "valid_to", "reporting_period_end", "reporting_period_start",
        ))
        or routing.get("source_authority_status") != "NOT_VERIFIED"
        or routing.get("factual_authority_verified") is not False
    ):
        raise Ts04Refusal("ts04_native_temporal_or_authority_invalid")

    wanted_assertions = {str(row.get("assertion_id")) for row in rows}
    source_rows = manifest.get("source_rows") or []
    all_source_assertions = {str(row.get("assertion_id")) for row in source_rows if row.get("assertion_id")}
    native_ids = result.get("canonical_assertion_ids") or []
    claims = native_answer.get("claims") or []
    citations = native_answer.get("evidence") or []
    native_assertions = {str(value) for value in native_ids if value}
    if (
        len(native_ids) != len(native_assertions)
        or native_assertions not in (wanted_assertions, all_source_assertions)
    ):
        raise Ts04Refusal("ts04_native_assertion_selection_invalid")
    native_rows = [row for row in source_rows if str(row.get("assertion_id")) in native_assertions]
    if len(claims) != len(native_rows):
        raise Ts04Refusal("ts04_native_claim_count_invalid")

    evidence_by_id: dict[str, list[dict[str, Any]]] = {}
    for item in canonical.get("evidences", []):
        if isinstance(item, dict) and item.get("id"):
            evidence_by_id.setdefault(str(item["id"]), []).append(item)
    claims_by_assertion: dict[str, dict[str, Any]] = {}
    receipts_by_assertion: dict[str, list[dict[str, Any]]] = {}
    for receipt in citations:
        if not isinstance(receipt, dict):
            raise Ts04Refusal("ts04_native_receipt_invalid")
        metadata = receipt.get("metadata") if isinstance(receipt.get("metadata"), dict) else {}
        assertion_id = str(receipt.get("claim_scope") or "")
        if (
            not assertion_id
            or metadata.get("relation_id") != assertion_id
            or assertion_id not in native_assertions
        ):
            raise Ts04Refusal("ts04_native_receipt_scope_invalid")
        receipts_by_assertion.setdefault(assertion_id, []).append(receipt)

    for claim in claims:
        if not isinstance(claim, dict):
            raise Ts04Refusal("ts04_native_claim_invalid")
        source_evidence_ids = tuple(str(value) for value in claim.get("evidence_ids", []) if value)
        row_matches = [row for row in native_rows if row.get("object_id") == claim.get("object_id")]
        if len(row_matches) != 1:
            raise Ts04Refusal("ts04_claim_assertion_binding_invalid")
        row = row_matches[0]
        assertion_id = str(row.get("assertion_id") or "")
        if not assertion_id or not source_evidence_ids:
            raise Ts04Refusal("ts04_claim_assertion_binding_invalid")
        for evidence_id in set(source_evidence_ids):
            scoped = [
                item for item in citations
                if str(item.get("evidence_id") or "") == evidence_id
                and str(item.get("claim_scope") or "") == assertion_id
            ]
            if len(scoped) != 1:
                raise Ts04Refusal("ts04_claim_assertion_binding_invalid")
        if assertion_id in claims_by_assertion:
            raise Ts04Refusal("ts04_duplicate_native_assertion")
        claim["source_observation_assertion_id"] = assertion_id
        assertion = _one(canonical.get("assertions", []), "id", assertion_id)
        obj = _one(canonical.get("entities", []), "id", str(row.get("object_id")))
        operator = _one(canonical.get("entities", []), "id", CANONICAL_OPERATOR_ID)
        object_name = obj.get("display_name") or obj.get("name")
        operator_name = operator.get("display_name") or operator.get("name")
        expected_ids = {str(item.get("evidence_id")) for item in row.get("required_evidence_ids", [])}
        assertion_ids = {str(value) for value in assertion.get("evidence_ids", []) if value}
        claim_ids = set(source_evidence_ids)
        if (
            assertion.get("record_type") != "assertion"
            or assertion.get("predicate") != "OPERATES"
            or assertion.get("subject_id") != CANONICAL_OPERATOR_ID
            or assertion.get("object_id") != row.get("object_id")
            or SOURCE_VERSION_ID not in set(assertion.get("source_record_ids", []))
            or not expected_ids.issubset(assertion_ids)
            or claim_ids != expected_ids
            or claim.get("predicate") != "OPERATES"
            or claim.get("object_id") != row.get("object_id")
            or claim.get("object_name") != object_name
            or claim.get("subject") != operator_name
            or claim.get("canonical_source_subject_id") != CANONICAL_OPERATOR_ID
            or claim.get("relation_subject_id") != NATIVE_SUBJECT_ID
            or claim.get("ticker") != "VSH"
            or claim.get("source_report_context_year") != REPORT_CONTEXT_YEAR
            or claim.get("source_time_basis") != "report_year_context_only"
            or claim.get("reporting_scope") != "unknown"
            or claim.get("reporting_scopes") not in (None, ["unknown"])
            or claim.get("complete") is not False
            or any(claim.get(key) is not None for key in (
                "period", "observed_as_of", "source_known_as_of", "publication_at",
                "valid_from", "valid_to",
            ))
            or claim.get("validity_status") != "unknown"
            or claim.get("temporal_validity_known") is not False
            or claim.get("role") != (assertion.get("qualifiers") or {}).get("operation_role_raw")
            or (assertion.get("qualifiers") or {}).get("operation_role_raw") != "currently operates"
            or claim.get("ownership_metrics") not in (None, [])
            or claim.get("ownership_path") is not None
        ):
            raise Ts04Refusal("ts04_native_claim_source_mismatch")

        expected_lines = {int(value) for value in row.get("required_evidence_lines", [])}
        scoped_receipts = receipts_by_assertion.get(assertion_id, [])
        scoped_receipt_ids = [str(item.get("evidence_id") or "") for item in scoped_receipts]
        if set(scoped_receipt_ids) != expected_ids or len(scoped_receipt_ids) != len(set(scoped_receipt_ids)):
            raise Ts04Refusal("ts04_receipt_set_invalid")
        observed_lines: set[int] = set()
        for receipt in scoped_receipts:
            evidence_id = str(receipt.get("evidence_id") or "")
            if evidence_id not in expected_ids or len(evidence_by_id.get(evidence_id, [])) != 1:
                raise Ts04Refusal("ts04_receipt_evidence_not_canonical")
            canonical_evidence = evidence_by_id[evidence_id][0]
            meta = receipt.get("metadata") or {}
            if (
                receipt.get("source_type") != "graph_relation"
                or receipt.get("source_ref") != SOURCE_VERSION_ID
                or meta.get("evidence_id") != evidence_id
                or meta.get("source_document_id") != SOURCE_DOCUMENT_ID
                or meta.get("document_version_id") != SOURCE_VERSION_ID
                or meta.get("source_chunk_id") != SOURCE_CHUNK_ID
                or meta.get("relation_subject_id") != NATIVE_SUBJECT_ID
                or meta.get("ticker") != "VSH"
                or meta.get("reporting_scope") != "unknown"
                or meta.get("period_end") is not None
                or meta.get("known_as_of") is not None
                or meta.get("page_start") != 33
                or meta.get("page_end") != 33
                or meta.get("line_start") != canonical_evidence.get("line_start")
                or meta.get("line_end") != canonical_evidence.get("line_end")
                or meta.get("excerpt_raw") != canonical_evidence.get("excerpt_raw")
                or canonical_evidence.get("source_document_id") != SOURCE_DOCUMENT_ID
                or canonical_evidence.get("source_chunk_id") != SOURCE_CHUNK_ID
                or canonical_evidence.get("source_version_id", SOURCE_VERSION_ID) not in (None, SOURCE_VERSION_ID)
            ):
                raise Ts04Refusal("ts04_receipt_source_binding_invalid")
            observed_lines.add(int(meta["line_start"]))
        if observed_lines != expected_lines:
            raise Ts04Refusal("ts04_receipt_line_coverage_invalid")
        claims_by_assertion[assertion_id] = claim

    if set(claims_by_assertion) != native_assertions:
        raise Ts04Refusal("ts04_native_assertion_coverage_invalid")

    selected_claims: list[dict[str, Any]] = []
    selected_receipts: list[dict[str, Any]] = []
    selected_names: list[str] = []
    for row in rows:
        assertion_id = str(row["assertion_id"])
        raw_claim = claims_by_assertion[assertion_id]
        claim = deepcopy(raw_claim)
        raw_role = str(claim.get("role") or claim.get("operation_role_raw") or "")
        claim["source_role_raw"] = raw_role
        # The raw, validated Source wording remains available separately.
        # This display role describes only what the bounded report-context
        # assertion supports; it does not turn the report year into a current
        # or point-in-time role.
        claim["role"] = "đơn vị vận hành"
        claim["operation_role_raw"] = raw_role
        claim["period"] = None
        claim["observed_as_of"] = None
        claim["source_known_as_of"] = None
        claim["publication_at"] = None
        claim["valid_from"] = None
        claim["valid_to"] = None
        claim["reporting_scope"] = "unknown"
        claim["complete"] = False
        claim["source_authority_status"] = "NOT_VERIFIED"
        claim["factual_authority_verified"] = False
        # These presentation fields are attached only after the exact
        # assertion, selected object, and its complete scoped receipt set have
        # been verified above.
        claim["g2_ui_source_table_disclosure"] = True
        claim["members"] = [str(claim["object_name"])]
        selected_claims.append(claim)
        selected_names.append(str(claim["object_name"]))
        for raw_receipt in receipts_by_assertion[assertion_id]:
            receipt = deepcopy(raw_receipt)
            metadata = receipt.setdefault("metadata", {})
            line = int(metadata["line_start"])
            metadata["source_excerpt"] = metadata["excerpt_raw"]
            metadata["document_title"] = str(canonical_doc.get("source_file") or "").replace("\\", "/").rsplit("/", 1)[-1]
            metadata["source_url"] = canonical_doc.get("source_uri")
            metadata["physical_page"] = 33
            metadata["ticker"] = "VSH"
            metadata["citation_role"] = (
                "plant_row" if line in set(row.get("transcription_lines", []))
                else "report_year_heading" if line == 3
                else "operator_statement" if line == 4
                else "supporting_context"
            )
            selected_receipts.append(receipt)

    if len(rows) == 1:
        plant = selected_names[0]
        operator_name = str(selected_claims[0].get("subject") or "đơn vị được nêu trong nguồn")
        text = (
            f"Trong báo cáo thường niên VSH năm 2025, {operator_name} được nêu là đơn vị vận hành tại dòng có tên {plant}. "
            "Đây là ngữ cảnh của báo cáo; nguồn không xác định ngày quan sát chính xác hoặc tình trạng hiện nay."
        )
    else:
        operator_name = str(selected_claims[0].get("subject") or "đơn vị được nêu trong nguồn")
        text = (
            f"Trong báo cáo thường niên VSH năm 2025, {operator_name} được nêu trong mục tình trạng vận hành với các tên: "
            + "; ".join(selected_names)
            + ". Đây là các dòng trong bảng đã xét, không xác nhận danh mục tài sản đầy đủ, quyền sở hữu hay tình trạng hiện nay."
        )
    return {
        "state": "partial",
        "capability_id": "relationship_graph",
        "text": text,
        "claims": selected_claims,
        "evidence": selected_receipts,
        "degradation": "g2_ts04_report_context_only",
        "routing_metadata": {
            "g2_test_snapshot": True,
            "test_corpus_id": manifest["test_corpus_id"],
            "business_code": "TS04",
            "ticker": "VSH",
        "source_time_basis": "report_year_context_only",
            "source_report_context_year": REPORT_CONTEXT_YEAR,
            "reporting_scope": "unknown",
            "period": None,
            "observed_as_of": None,
            "source_known_as_of": None,
            "publication_at": None,
            "valid_from": None,
            "valid_to": None,
            "complete_source_coverage": False,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "storage_period_end_is_semantic": False,
            "storage_consolidated_is_semantic": False,
        },
    }
