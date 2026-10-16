"""Candidate-local TS05 Source binding and downstream handoff helpers.

This module consumes an already reviewed Source packet. It does not create a
manifest rule, Native claim, canonical identifier, or authority decision.
The Native-facing checks remain pending the accepted Native packet.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
import re
import unicodedata


SOURCE_CLOCK_FIELDS = (
    "known_at",
    "publication_at",
    "valid_from",
    "valid_to",
    "observed_as_of",
    "reporting_period_start",
    "reporting_period_end",
    "source_time_raw",
)

TS05_FIELD_EVIDENCE_PATHS = (
    "subject_id",
    "subject_kind",
    "subject_raw",
    "qualifiers.investment_role_raw",
    "object_id",
    "object_kind",
    "object_raw",
    "source_context.document_date_raw",
    "source_context.board_policy_approval_date_raw",
    "source_context.board_policy_approval_raw",
)


def _one_evidence_id(field_evidence: object, path: str) -> str | None:
    if not isinstance(field_evidence, Mapping):
        return None
    value = field_evidence.get(path)
    if not isinstance(value, (list, tuple)) or len(value) != 1:
        return None
    evidence_id = str(value[0] or "")
    return evidence_id or None


def _all_null_clock_fields(temporal: object) -> bool:
    return isinstance(temporal, Mapping) and all(
        key in temporal and temporal[key] is None for key in SOURCE_CLOCK_FIELDS
    )


def _fold_source_text(value: object) -> str:
    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"}).casefold()
    plain = "".join(
        char for char in unicodedata.normalize("NFD", translated)
        if unicodedata.category(char) != "Mn"
    )
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain).split())


def reviewed_ts05_source_binding(
    canonical: object,
    source_review: object,
    expected_lock: object,
) -> tuple[dict[str, Any] | None, tuple[str, ...]]:
    """Validate and expose the exact reviewed Source-local TS05 assertion.

    Expected names and the PDF hash are read from lock002; IDs are read only
    from the independent Source review and canonical packet. Date strings are
    kept as document/policy context and never copied into temporal clocks.
    """
    failures: list[str] = []
    if not isinstance(canonical, Mapping):
        return None, ("canonical_not_mapping",)
    if not isinstance(source_review, Mapping):
        return None, ("source_review_not_mapping",)
    if not isinstance(expected_lock, Mapping):
        return None, ("expected_lock_not_mapping",)

    source = expected_lock.get("source")
    expected = expected_lock.get("expected_assertion")
    review_checks = source_review.get("checks")
    if not isinstance(source, Mapping) or not isinstance(expected, Mapping):
        return None, ("expected_lock_shape_invalid",)
    if source_review.get("status") != "PASS_ONE_BOUNDED_SOURCE_CONVERSION_NATIVE_PENDING":
        failures.append("source_review_not_passed")
    if not isinstance(review_checks, Mapping) or not review_checks or not all(
        value is True for value in review_checks.values()
    ):
        failures.append("source_review_checks_not_all_passed")
    if source_review.get("native_cli_executed") is not False:
        failures.append("native_execution_state_not_pending")
    if source_review.get("database_written") is not False:
        failures.append("database_state_not_unchanged")
    if source_review.get("source_authority_status") != "NOT_VERIFIED":
        failures.append("source_authority_promoted")
    if source_review.get("factual_authority_verified") is not False:
        failures.append("factual_authority_promoted")
    if source_review.get("whole_code_or_package_accepted") is not False:
        failures.append("scope_promoted_to_package_acceptance")
    if source_review.get("coverage_complete") is not False:
        failures.append("source_coverage_promoted")

    documents = canonical.get("documents")
    assertions = canonical.get("assertions")
    entities = canonical.get("entities")
    evidence_rows = canonical.get("evidences")
    if not isinstance(documents, list) or len(documents) != 1 or not isinstance(documents[0], Mapping):
        failures.append("canonical_document_count_invalid")
    if not isinstance(assertions, list) or len(assertions) != 1 or not isinstance(assertions[0], Mapping):
        failures.append("canonical_assertion_count_invalid")
    if not isinstance(entities, list) or not isinstance(evidence_rows, list):
        failures.append("canonical_entity_or_evidence_rows_invalid")
    if failures:
        return None, tuple(dict.fromkeys(failures))

    document = documents[0]
    assertion = assertions[0]
    document_id = str(source_review.get("document_id") or "")
    assertion_id = str(source_review.get("selected_assertion_id") or "")
    subject_id = str(source_review.get("subject_id") or "")
    object_id = str(source_review.get("object_id") or "")
    if (
        not document_id
        or str(document.get("id") or "") != document_id
        or str(assertion.get("id") or "") != assertion_id
        or str(assertion.get("subject_id") or "") != subject_id
        or str(assertion.get("object_id") or "") != object_id
    ):
        failures.append("source_review_id_binding_invalid")

    expected_subject = expected.get("subject")
    expected_object = expected.get("object")
    expected_sha = str(source.get("pdf_sha256") or "").lower()
    if not isinstance(expected_subject, Mapping) or not isinstance(expected_object, Mapping):
        failures.append("expected_endpoint_shape_invalid")
        expected_subject = {}
        expected_object = {}
    subject_name = str(expected_subject.get("source_name") or "")
    object_name = str(expected_object.get("source_name") or "")
    if (
        assertion.get("record_type") != "assertion"
        or assertion.get("predicate") != "INVESTS_IN_PROJECT"
        or assertion.get("assertion_basis") != "source_disclosed"
        or assertion.get("direction_status") != "explicit"
        or assertion.get("subject_kind") != "organization"
        or assertion.get("object_kind") != "project"
        or not subject_id or subject_id == object_id
        or assertion.get("qualifiers") != {"investment_role_raw": "Investor"}
        or assertion.get("measures") != {}
    ):
        failures.append("source_assertion_contract_invalid")
    if (
        str(document.get("source_sha256") or "").lower() != expected_sha
        or not expected_sha
        or document.get("ticker") != str(source.get("ticker") or "")
    ):
        failures.append("source_document_lock_binding_invalid")
    if not _all_null_clock_fields(assertion.get("temporal")):
        failures.append("assertion_clock_missing_or_nonnull")
    if not _all_null_clock_fields(document.get("temporal")):
        failures.append("document_clock_missing_or_nonnull")

    entity_by_id = {
        str(row.get("id") or ""): row
        for row in entities if isinstance(row, Mapping) and row.get("id")
    }
    subject = entity_by_id.get(subject_id)
    target = entity_by_id.get(object_id)
    if (
        not isinstance(subject, Mapping)
        or not isinstance(target, Mapping)
        or subject.get("entity_kind") != "organization"
        or target.get("entity_kind") != "project"
        or subject.get("identity_status") != "source_scoped"
        or target.get("identity_status") != "source_scoped"
        or str(subject.get("display_name") or subject.get("name_raw") or "").strip() != subject_name
        or str(target.get("display_name") or target.get("name_raw") or "").strip() != object_name
        or document_id not in tuple(str(value) for value in subject.get("source_document_ids", ()) if value)
        or document_id not in tuple(str(value) for value in target.get("source_document_ids", ()) if value)
    ):
        failures.append("source_scoped_endpoint_binding_invalid")

    field_evidence = assertion.get("field_evidence")
    evidence_ids = tuple(str(value) for value in assertion.get("evidence_ids", ()) if value)
    reviewed_evidence_ids = tuple(
        str(value) for value in source_review.get("selected_evidence_ids", ()) if value
    )
    if (
        not isinstance(field_evidence, Mapping)
        or len(evidence_ids) != 5
        or len(set(evidence_ids)) != 5
        or set(evidence_ids) != set(reviewed_evidence_ids)
    ):
        failures.append("source_evidence_set_invalid")
        field_evidence = {}
    path_evidence = {
        path: _one_evidence_id(field_evidence, path)
        for path in TS05_FIELD_EVIDENCE_PATHS
    }
    if any(value is None for value in path_evidence.values()):
        failures.append("source_field_evidence_path_missing_or_ambiguous")
    investor_id = path_evidence.get("qualifiers.investment_role_raw")
    project_id = path_evidence.get("object_id")
    document_date_id = path_evidence.get("source_context.document_date_raw")
    approval_date_id = path_evidence.get("source_context.board_policy_approval_date_raw")
    approval_context_id = path_evidence.get("source_context.board_policy_approval_raw")
    if (
        investor_id is None or project_id is None
        or document_date_id is None or approval_date_id is None or approval_context_id is None
        or len({investor_id, project_id, document_date_id, approval_date_id, approval_context_id}) != 5
        or any(path_evidence.get(path) != investor_id for path in ("subject_id", "subject_kind", "subject_raw"))
        or any(path_evidence.get(path) != project_id for path in ("object_id", "object_kind", "object_raw"))
    ):
        failures.append("source_field_evidence_role_binding_invalid")

    evidence_by_id = {
        str(row.get("id") or ""): row
        for row in evidence_rows if isinstance(row, Mapping) and row.get("id")
    }
    for evidence_id in evidence_ids:
        row = evidence_by_id.get(evidence_id)
        if (
            not isinstance(row, Mapping)
            or row.get("record_type") != "evidence"
            or row.get("content_status") != "source_observed"
            or row.get("publication_status") != "report_only"
            or str(row.get("source_document_id") or "") != document_id
            or row.get("physical_page_start") != 1
            or row.get("physical_page_end") != 1
        ):
            failures.append("source_evidence_page_or_document_binding_invalid")
            break

    if not failures:
        excerpts = {
            path: _fold_source_text(evidence_by_id[evidence_id].get("excerpt_raw"))
            for path, evidence_id in path_evidence.items()
            if evidence_id is not None
        }
        expected_document_context = _fold_source_text(str(source.get("document_date_raw") or ""))
        expected_approval_day = _fold_source_text(str(source.get("board_policy_approval_date_raw") or ""))
        numeric_approval_day = re.sub(r"[^0-9]+", " ", expected_approval_day).strip()
        expected_role = _fold_source_text(subject_name)
        expected_project = _fold_source_text(object_name)
        if (
            expected_role not in excerpts.get("qualifiers.investment_role_raw", "")
            or "investor" not in excerpts.get("qualifiers.investment_role_raw", "")
        ):
            failures.append("source_investor_role_excerpt_mismatch")
        if expected_project not in excerpts.get("object_id", ""):
            failures.append("source_project_excerpt_mismatch")
        if (
            not expected_document_context
            or expected_document_context not in excerpts.get("source_context.document_date_raw", "")
        ):
            failures.append("source_document_date_excerpt_mismatch")
        approval_date_excerpt = excerpts.get("source_context.board_policy_approval_date_raw", "")
        if (
            numeric_approval_day not in approval_date_excerpt
            or "board of directors" not in approval_date_excerpt
            or "resolution" not in approval_date_excerpt
        ):
            failures.append("source_policy_approval_date_excerpt_mismatch")
        approval_excerpt = excerpts.get("source_context.board_policy_approval_raw", "")
        if (
            "approving the investment policy" not in approval_excerpt
            or expected_project not in approval_excerpt
            or "board of directors" not in approval_excerpt
        ):
            failures.append("source_policy_approval_excerpt_mismatch")

    if failures:
        return None, tuple(dict.fromkeys(failures))

    # These values are sourced from distinct first-page evidence leaves. The
    # lock supplies expected raw labels; neither is an as-of/publication clock.
    evidence_by_path = {
        path: evidence_by_id[str(evidence_id)]
        for path, evidence_id in path_evidence.items()
        if evidence_id is not None
    }
    return {
        "business_code": "TS05",
        "predicate": "INVESTS_IN_PROJECT",
        "document_id": document_id,
        "document_sha256": expected_sha,
        "assertion_id": assertion_id,
        "subject_id": subject_id,
        "subject_kind": "organization",
        "subject_name": subject_name,
        "object_id": object_id,
        "object_kind": "project",
        "object_name": object_name,
        "investment_role_raw": "Investor",
        "evidence_by_path": {
            path: {
                "evidence_id": str(evidence_id),
                "excerpt_raw": str(evidence_by_path[path].get("excerpt_raw") or ""),
            }
            for path, evidence_id in path_evidence.items()
            if evidence_id is not None
        },
        "document_date_context": str(source.get("document_date_raw") or ""),
        "board_policy_approval_date_context": str(source.get("board_policy_approval_date_raw") or ""),
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "coverage_status": "partial",
        "complete_source_coverage": False,
    }, ()


def remap_ts05_field_evidence(
    field_evidence: object,
    evidence_id_map: Mapping[str, str],
    *,
    required_paths: Sequence[str] = TS05_FIELD_EVIDENCE_PATHS,
) -> dict[str, list[str]]:
    """Remap every field-evidence leaf without losing path-to-cite binding.

    Unknown/unmapped citation IDs are rejected instead of silently dropped.
    This is a standalone helper until the reviewed Native packet determines
    the exact claim envelope consumed by the repository worker.
    """
    if not isinstance(field_evidence, Mapping):
        raise ValueError("ts05_field_evidence_invalid")
    output: dict[str, list[str]] = {}
    for path, raw_ids in field_evidence.items():
        if not isinstance(path, str) or not isinstance(raw_ids, (list, tuple)) or not raw_ids:
            raise ValueError("ts05_field_evidence_leaf_invalid")
        mapped: list[str] = []
        for raw_id in raw_ids:
            source_id = str(raw_id or "")
            target_id = str(evidence_id_map.get(source_id) or "")
            if not source_id or not target_id:
                raise ValueError("ts05_field_evidence_remap_incomplete")
            mapped.append(target_id)
        output[path] = mapped
    if any(path not in output or len(output[path]) != 1 for path in required_paths):
        raise ValueError("ts05_field_evidence_required_path_missing")
    return output


def preserve_ts05_review_metadata(claim: object) -> dict[str, Any]:
    """Copy the claim envelope without dropping review-only policy metadata.

    This deliberately does not validate Native acceptance. It provides a
    small pure helper for integration code to preserve unknown claim fields
    while the final Native envelope is pending review.
    """
    if not isinstance(claim, Mapping):
        raise ValueError("ts05_claim_envelope_invalid")
    copied = dict(claim)
    review_metadata = claim.get("review_metadata")
    if not isinstance(review_metadata, Mapping):
        raise ValueError("ts05_review_metadata_missing")
    copied["review_metadata"] = dict(review_metadata)
    return copied


def native_ts05_policy_assertion_binding(
    native_answer: object,
    canonical: object,
    manifest: object,
    *,
    policy_rule: object,
    document_id: str,
    source_version_id: str,
) -> dict[str, Any]:
    """Check a future Native answer against the code-reviewed C002 shape.

    This is an admission helper for a real worker result. It never constructs
    a positive claim or substitutes a fixture for Native output. Candidate
    tests may exercise only its refusal paths until the actual Native packet
    and output have been accepted.
    """
    from ai_chat.infrastructure.ts05_policy_chat_contract import (
        canonical_packet_supports_ts05,
        native_ts05_policy_claim_matches,
        ts05_runtime_policy_rule_details,
    )

    if not isinstance(native_answer, Mapping) or not isinstance(canonical, Mapping):
        raise ValueError("ts05_native_answer_or_canonical_invalid")
    if not isinstance(manifest, Mapping):
        raise ValueError("ts05_native_manifest_invalid")
    details = ts05_runtime_policy_rule_details(policy_rule)
    query_rows = manifest.get("queries")
    selected_ids = tuple(str(value) for value in manifest.get("selected_record_ids", ()) if value)
    claims = native_answer.get("claims")
    receipts = native_answer.get("evidence")
    documents = canonical.get("documents")
    assertions = canonical.get("assertions")
    if (
        details is None
        or not isinstance(query_rows, list) or len(query_rows) != 1
        or not isinstance(query_rows[0], Mapping)
        or not isinstance(selected_ids, tuple) or len(selected_ids) != 1
        or not isinstance(claims, list) or len(claims) != 1 or not isinstance(claims[0], Mapping)
        or not isinstance(receipts, list) or len(receipts) != 5
        or not isinstance(documents, list) or len(documents) != 1
        or not isinstance(assertions, list)
    ):
        raise ValueError("ts05_native_assertion_packet_shape_invalid")
    query = query_rows[0]
    assertion_id = selected_ids[0]
    matching_assertions = [
        item for item in assertions
        if isinstance(item, Mapping) and str(item.get("id") or "") == assertion_id
    ]
    if (
        str(documents[0].get("id") or "") != document_id
        or str(documents[0].get("source_version_id") or "") != source_version_id
        or len(matching_assertions) != 1
        or not canonical_packet_supports_ts05(
            canonical, query, policy_rule=policy_rule, selected_record_ids=selected_ids,
        )
    ):
        raise ValueError("ts05_native_source_packet_binding_invalid")
    assertion = matching_assertions[0]
    claim = claims[0]
    if not native_ts05_policy_claim_matches(
        claim, assertion, query, policy_rule=policy_rule,
        document_id=document_id, source_version_id=source_version_id,
    ):
        raise ValueError("ts05_native_claim_contract_invalid")
    expected_evidence_ids = tuple(str(value) for value in assertion.get("evidence_ids", ()) if value)
    receipt_ids: list[str] = []
    for receipt in receipts:
        if not isinstance(receipt, Mapping):
            raise ValueError("ts05_native_receipt_invalid")
        evidence_id = str(receipt.get("evidence_id") or "")
        receipt_scope = str(
            receipt.get("claim_scope")
            or ((receipt.get("metadata") or {}).get("relation_id") if isinstance(receipt.get("metadata"), Mapping) else "")
            or ""
        )
        if not evidence_id or receipt_scope != assertion_id:
            raise ValueError("ts05_native_receipt_scope_invalid")
        receipt_ids.append(evidence_id)
    if len(set(receipt_ids)) != 5 or set(receipt_ids) != set(expected_evidence_ids):
        raise ValueError("ts05_native_receipt_set_invalid")
    field_evidence = assertion.get("field_evidence")
    if not isinstance(field_evidence, Mapping):
        raise ValueError("ts05_native_field_evidence_missing")
    return {
        "assertion_id": assertion_id,
        "document_id": document_id,
        "source_version_id": source_version_id,
        "policy_rule_details": dict(details),
        "query": dict(query),
        "claim": preserve_ts05_review_metadata(claim),
        "raw_receipts": tuple(dict(item) for item in receipts),
        "field_evidence": {
            str(path): tuple(str(value) for value in values)
            for path, values in field_evidence.items()
            if isinstance(values, (list, tuple))
        },
    }
