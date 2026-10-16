"""Closed data contract for the Root-accepted BAF bank-branch point answer.

This is a data-only candidate. It validates the exact Source and Native
artifacts and one source-bound caller question; it does not register a route,
write a snapshot, or create an answer.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import unicodedata
from typing import Any, Mapping


class ContractError(ValueError):
    """Raised when a pinned artifact or caller request exceeds this unit."""


@dataclass(frozen=True)
class ClosedPacket:
    manifest_path: Path
    manifest: dict[str, Any]
    source_canonical: dict[str, Any]
    native_canonical: dict[str, Any]
    native_answers: dict[str, Any]
    source_document: dict[str, Any]
    reporting_group: dict[str, Any]
    legal_header_entity: dict[str, Any]
    branch_entity: dict[str, Any]
    selected_balance: dict[str, Any]
    parent_context_balance: dict[str, Any]
    answer: dict[str, Any]
    claim: dict[str, Any]
    citations: tuple[dict[str, Any], ...]


def _need(condition: Any, code: str) -> None:
    if not condition:
        raise ContractError(code)


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _semantic_sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _read_json(path: Path, code: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ContractError(code) from exc
    _need(isinstance(value, dict), f"{code}_root")
    return value


def _verify_pin(pin: Mapping[str, Any], label: str) -> Path:
    raw_path = pin.get("path")
    expected = pin.get("sha256")
    _need(isinstance(raw_path, str) and bool(raw_path), f"pin_path_missing:{label}")
    _need(isinstance(expected, str) and re.fullmatch(r"[0-9a-f]{64}", expected) is not None,
          f"pin_hash_invalid:{label}")
    path = Path(raw_path)
    try:
        actual = _sha256_bytes(path.read_bytes())
    except OSError as exc:
        raise ContractError(f"pin_unreadable:{label}") from exc
    _need(actual == expected, f"pin_hash_mismatch:{label}")
    return path


def _pin_sha256(manifest: Mapping[str, Any], key: str) -> str:
    artifacts = manifest.get("artifacts")
    _need(isinstance(artifacts, Mapping), "manifest_artifacts_missing")
    pin = artifacts.get(key)
    _need(isinstance(pin, Mapping), f"manifest_artifact_missing:{key}")
    digest = pin.get("sha256")
    _need(isinstance(digest, str), f"manifest_artifact_hash_missing:{key}")
    return digest


def _one_by_id(rows: Any, record_id: str, code: str) -> dict[str, Any]:
    _need(isinstance(rows, list), f"{code}_not_list")
    matches = [row for row in rows if isinstance(row, dict) and row.get("id") == record_id]
    _need(len(matches) == 1, code)
    return matches[0]


def _same_id_list(left: Any, right: Any) -> bool:
    return isinstance(left, list) and isinstance(right, list) and len(left) == len(right) and set(left) == set(right)


def _record_source_scope(record: Mapping[str, Any], document_id: str, version_id: str,
                        corpus_id: str) -> None:
    _need(record.get("content_status") == "source_observed", "balance_not_source_observed")
    _need(record.get("publication_status") == "report_only", "balance_publication_status_changed")
    _need(record.get("review_status") == "not_reviewed", "balance_review_status_changed")
    _need(record.get("corpus_id") == corpus_id, "balance_corpus_mismatch")
    _need(version_id in record.get("source_record_ids", []), "balance_source_version_unbound")
    _need(any(str(item).startswith("public-source-") for item in record.get("source_record_ids", [])),
          "balance_source_chunk_unbound")
    temporal = record.get("temporal")
    _need(isinstance(temporal, dict), "balance_temporal_missing")
    _need(temporal.get("observed_as_of") == record.get("as_of"), "balance_point_mismatch")
    _need(temporal.get("known_at") is None, "balance_known_clock_invented")
    _need(temporal.get("publication_at") is None, "balance_publication_clock_invented")
    _need(temporal.get("valid_from") is None and temporal.get("valid_to") is None,
          "balance_validity_clock_invented")
    _need(record.get("maturity_bucket") == "unknown", "balance_maturity_inferred")
    _need(record.get("direction_status") == "accounting_role_only", "balance_direction_overstated")


def _validate_source_and_native(
    manifest: Mapping[str, Any],
    source_canonical: Mapping[str, Any],
    native_canonical: Mapping[str, Any],
    native_answers: Mapping[str, Any],
) -> tuple[dict[str, Any], ...]:
    scope = manifest.get("source_scope")
    _need(isinstance(scope, Mapping), "source_scope_missing")
    _need(scope.get("source_ticker") is None and scope.get("native_query_ticker") == "",
          "source_or_native_ticker_not_empty")
    _need(scope.get("parent_is_nonanswer_context") is True
          and scope.get("selected_record_ids") == [scope.get("selected_balance_id")],
          "manifest_selected_scope_widened")

    semantic = manifest.get("semantic_digests")
    _need(isinstance(semantic, Mapping), "manifest_semantic_digests_missing")
    _need(_semantic_sha256(source_canonical) == semantic.get("source_canonical_semantic_sha256"),
          "source_canonical_semantic_digest_mismatch")
    _need(_semantic_sha256(native_canonical) == semantic.get("native_canonical_semantic_sha256"),
          "native_canonical_semantic_digest_mismatch")
    _need(_semantic_sha256(native_answers) == semantic.get("native_answers_semantic_sha256"),
          "native_answer_packet_semantic_digest_mismatch")
    _need(_canonical_bytes(source_canonical) == _canonical_bytes(native_canonical),
          "native_canonical_differs_from_source")

    source_document_id = scope.get("source_document_id")
    version_id = scope.get("source_version_id")
    selected_id = scope.get("selected_balance_id")
    parent_id = scope.get("parent_context_balance_id")
    group_id = scope.get("reporting_group_id")
    legal_id = scope.get("legal_header_entity_id")
    branch_id = scope.get("bank_branch_entity_id")
    _need(all(isinstance(v, str) and v for v in
              (source_document_id, version_id, selected_id, parent_id, group_id, legal_id, branch_id)),
          "source_scope_ids_missing")

    documents = source_canonical.get("documents")
    entities = source_canonical.get("entities")
    balances = source_canonical.get("balances")
    evidences = source_canonical.get("evidences")
    document = _one_by_id(documents, source_document_id, "source_document_missing_or_duplicate")
    group = _one_by_id(entities, group_id, "reporting_group_missing_or_duplicate")
    legal = _one_by_id(entities, legal_id, "legal_header_entity_missing_or_duplicate")
    branch = _one_by_id(entities, branch_id, "bank_branch_entity_missing_or_duplicate")
    selected = _one_by_id(balances, selected_id, "selected_balance_missing_or_duplicate")
    parent = _one_by_id(balances, parent_id, "parent_context_balance_missing_or_duplicate")

    _need(document.get("source_version_id") == version_id, "source_document_version_mismatch")
    _need(document.get("source_sha256") == scope.get("pdf_sha256"), "source_document_pdf_mismatch")
    _need(document.get("ticker") is None, "source_document_ticker_not_null")
    _need(document.get("reporting_scope") == "consolidated", "source_document_scope_mismatch")
    _need(document.get("period_end") == scope.get("point_date"), "source_document_period_context_mismatch")
    _need(document.get("company_name_raw") == legal.get("name_raw"), "legal_header_name_not_bound")
    _need(group.get("display_name") == scope.get("reporting_group_raw"), "source_group_label_mismatch")
    _need(legal.get("display_name") == scope.get("legal_reporter_raw"), "source_legal_reporter_label_mismatch")
    _need(branch.get("display_name") == scope.get("bank_branch_raw"), "source_bank_branch_label_mismatch")
    _need(group.get("id") != legal.get("id") and legal.get("id") != branch.get("id")
          and group.get("id") != branch.get("id"), "source_scoped_entities_merged")
    for entity, role in ((group, "reporting_group"), (legal, "organization"), (branch, "organization")):
        _need(entity.get("entity_kind") == role, f"source_entity_kind_mismatch:{role}")
        _need(entity.get("identity_status") == "source_scoped", f"source_entity_identity_not_scoped:{role}")
        _need(entity.get("source_document_ids") == [source_document_id], f"source_entity_document_scope_mismatch:{role}")

    _record_source_scope(selected, source_document_id, version_id, _text_value(document.get("corpus_id")))
    _need(selected.get("record_type") == "balance", "selected_record_type_mismatch")
    _need(selected.get("balance_type") == "bank_deposit", "selected_balance_type_mismatch")
    _need(selected.get("as_of") == scope.get("point_date"), "selected_point_date_mismatch")
    _need(selected.get("reporting_entity_id") == group_id, "reporting_group_not_balance_subject")
    _need(selected.get("counterparty_id") == branch_id, "branch_counterparty_not_bound")
    _need(selected.get("counterparty_scope") == "named_entity", "branch_not_named_source_scope")
    _need(selected.get("aggregation_role") == "component", "selected_balance_not_component")
    _need(selected.get("component_of_ids") == [parent_id], "selected_balance_parent_link_mismatch")
    _need(selected.get("query_join_eligibility") == "eligible_named_entity", "selected_balance_not_eligible_named_scope")
    _need(selected.get("qualifiers", {}).get("query_join_eligibility") == "eligible_named_entity",
          "selected_balance_qualifier_join_scope_mismatch")
    _need(selected.get("maturity_bucket") == "unknown", "selected_balance_maturity_known")
    amounts = selected.get("amounts")
    _need(isinstance(amounts, list) and len(amounts) == 1, "selected_balance_amount_cardinality")
    amount = amounts[0]
    _need(amount.get("measure_type") == "balance_amount", "selected_amount_measure_type_mismatch")
    _need(amount.get("currency") == "VND" and amount.get("unit") == "VND", "selected_amount_unit_mismatch")
    _need(amount.get("unit_multiplier") == "1", "selected_amount_multiplier_mismatch")
    _need(amount.get("period") == scope.get("point_date"), "selected_amount_period_mismatch")
    _need(amount.get("value_status") == "reported_amount", "selected_amount_status_mismatch")
    _need(amount.get("aggregation_role") == "component", "selected_amount_not_component")
    _need(amount.get("component_of_ids") == [parent_id], "selected_amount_parent_link_mismatch")
    _need(amount.get("raw_value") and amount.get("value"), "selected_amount_missing_value")

    _need(parent.get("id") != selected.get("id"), "parent_balance_reused_as_selected")
    _need(parent.get("counterparty_id") is None and parent.get("counterparty_scope") == "unnamed_group",
          "parent_balance_named_or_allocated")
    _need(parent.get("aggregation_role") == "total" and parent.get("component_of_ids") == [],
          "parent_balance_not_unnamed_total")
    _need(parent.get("query_join_eligibility") == "not_eligible_unnamed_group",
          "parent_balance_join_scope_widened")
    _need(parent.get("reporting_entity_id") == group_id and parent.get("as_of") == scope.get("point_date"),
          "parent_context_not_same_group_point")

    field_evidence = selected.get("field_evidence")
    _need(isinstance(field_evidence, dict), "selected_field_evidence_missing")
    required_field_paths = (
        "amounts[0].value", "amounts[0].raw_value", "amounts[0].currency",
        "amounts[0].unit", "amounts[0].unit_multiplier", "amounts[0].period",
        "amounts[0].component_of_ids", "amounts[0].measurement_basis",
        "counterparty_id", "reporting_entity_id", "as_of", "temporal.observed_as_of",
        "aggregation_role", "qualifiers.query_join_eligibility",
    )
    for field_path in required_field_paths:
        ids = field_evidence.get(field_path)
        _need(isinstance(ids, list) and ids, f"selected_field_evidence_missing:{field_path}")
        _need(set(ids).issubset(set(selected.get("evidence_ids", []))),
              f"selected_field_evidence_unlinked:{field_path}")

    source_evidence_ids = selected.get("evidence_ids")
    _need(isinstance(source_evidence_ids, list) and len(source_evidence_ids) == 15
          and len(set(source_evidence_ids)) == 15, "selected_source_evidence_cardinality")
    evidence_by_id = {row.get("id"): row for row in evidences if isinstance(row, dict)}
    _need(set(source_evidence_ids).issubset(evidence_by_id), "selected_source_evidence_missing")
    source_pages: set[tuple[int, int]] = set()
    printed_labels: set[str] = set()
    for evidence_id in source_evidence_ids:
        evidence = evidence_by_id[evidence_id]
        _need(evidence.get("source_document_id") == source_document_id, "source_evidence_document_mismatch")
        _need(evidence.get("source_chunk_id"), "source_evidence_chunk_missing")
        page_start, page_end = evidence.get("page_start"), evidence.get("page_end")
        _need(isinstance(page_start, int) and page_start > 0 and page_end == page_start,
              "source_evidence_physical_page_mismatch")
        source_pages.add((page_start, page_end))
        printed_label = evidence.get("printed_page_label")
        _need(isinstance(printed_label, str) and printed_label.strip(), "source_evidence_printed_page_missing")
        printed_labels.add(printed_label)
        _need(evidence.get("page_number_scheme") == document.get("page_number_scheme"),
              "source_evidence_page_scheme_mismatch")
        _need(isinstance(evidence.get("line_start"), int) and evidence.get("line_start") == evidence.get("line_end"),
              "source_evidence_line_locator_invalid")
        _need(isinstance(evidence.get("excerpt_raw"), str) and evidence["excerpt_raw"] != "",
              "source_evidence_excerpt_missing")
    _need(len(source_pages) == 1 and len(printed_labels) == 1,
          "selected_source_evidence_spans_multiple_page_labels")

    source_acceptance = _read_pinned_json(manifest, "source_acceptance")
    _need(source_acceptance.get("status") == "ACCEPTED_ONE_SOURCE_BRANCH_COMPONENT_AND_NONANSWER_PARENT_NATIVE_PENDING",
          "source_acceptance_status_invalid")
    _need(source_acceptance.get("actual_canonical", {}).get("sha256") == manifest["artifacts"]["source_canonical"]["sha256"],
          "source_acceptance_canonical_pin_mismatch")
    _need(source_acceptance.get("actual_receipt", {}).get("sha256") == _pin_sha256(manifest, "source_actual_receipt"),
          "source_acceptance_receipt_pin_mismatch")
    _need(source_acceptance.get("source_cli_gate", {}).get("sha256") == _pin_sha256(manifest, "source_cli_gate"),
          "source_acceptance_cli_gate_pin_mismatch")
    _need(source_acceptance.get("source_authority_status") == "NOT_VERIFIED", "source_authority_overstated")
    _need(source_acceptance.get("human_direct_fact_approval") is False, "source_human_fact_approval_invented")
    _need(source_acceptance.get("complete_source_coverage") is False, "source_population_completeness_invented")
    source_index = _read_pinned_json(manifest, "source_review_index")
    _need(source_index.get("status") == "BOUNDED_SOURCE_REVIEW_EXPORTED_NATIVE_PENDING",
          "source_review_index_status_invalid")
    _need(source_index.get("bundle_sha256") == _pin_sha256(manifest, "source_review_bundle"),
          "source_review_bundle_raw_hash_mismatch")
    _need(source_index.get("review_export_sha256"), "source_review_semantic_hash_missing")
    _need(source_index.get("review_evidence_snapshot_sha256") == _pin_sha256(manifest, "source_review_evidence_snapshot"),
          "source_review_snapshot_hash_mismatch")
    _need(source_index.get("canonical_sha256") == _pin_sha256(manifest, "source_canonical"),
          "source_review_canonical_hash_mismatch")
    _need(source_index.get("source_acceptance_sha256") == _pin_sha256(manifest, "source_acceptance"),
          "source_review_source_acceptance_hash_mismatch")
    _need(source_index.get("source_ticker") is None, "source_review_invented_ticker")
    _need(source_index.get("source_authority_status") == "NOT_VERIFIED"
          and source_index.get("complete_source_coverage") is False,
          "source_review_authority_or_coverage_changed")
    native_config = _read_pinned_json(manifest, "native_config")
    _need(native_config.get("input_path") == manifest["artifacts"]["source_input"]["path"],
          "native_config_source_input_mismatch")
    _need(native_config.get("review_bundle") == manifest["artifacts"]["source_review_bundle"]["path"],
          "native_config_review_bundle_mismatch")
    _need(native_config.get("review_export_sha256") == source_index.get("review_export_sha256"),
          "native_config_review_semantic_digest_mismatch")
    _need(native_config.get("review_evidence_snapshot_path") == manifest["artifacts"]["source_review_evidence_snapshot"]["path"]
          and native_config.get("review_evidence_snapshot_sha256") == source_index.get("review_evidence_snapshot_sha256"),
          "native_config_external_evidence_snapshot_mismatch")
    config_query_list = native_config.get("queries")
    _need(isinstance(config_query_list, list) and config_query_list == [manifest.get("query_template")],
          "native_config_query_set_mismatch")
    entrypoint_pin = native_config.get("entrypoint_pin")
    _need(isinstance(entrypoint_pin, dict)
          and entrypoint_pin.get("path") == manifest["artifacts"]["native_entrypoint"]["path"]
          and entrypoint_pin.get("sha256") == manifest["artifacts"]["native_entrypoint"]["sha256"],
          "native_config_entrypoint_pin_mismatch")
    source_receipt = _read_pinned_json(manifest, "source_actual_receipt")
    _need(source_receipt.get("validation_status") == "PASS", "source_conversion_validation_failed")
    _need(source_receipt.get("admission", {}).get("native_answer_called") is False,
          "source_stage_unexpectedly_called_native")
    _need(source_receipt.get("admission", {}).get("status") == "REFUSED"
          and source_receipt.get("admission", {}).get("code") == "review_required",
          "source_stage_review_gate_changed")

    native_acceptance = _read_pinned_json(manifest, "native_acceptance")
    _need(native_acceptance.get("status") == "ACCEPTED_ONE_GENUINE_NAMED_BANK_BRANCH_POINT_BALANCE",
          "native_acceptance_status_invalid")
    _need(native_acceptance.get("source_authority_status") == "NOT_VERIFIED"
          and native_acceptance.get("factual_authority_verified") is False
          and native_acceptance.get("human_direct_fact_approval") is False
          and native_acceptance.get("complete_source_coverage") is False
          and native_acceptance.get("database_used") is False
          and native_acceptance.get("current_chat_accepted") is False
          and native_acceptance.get("live_applied") is False,
          "native_acceptance_authority_or_coverage_changed")
    _need(native_acceptance.get("actual_receipt", {}).get("sha256") == _pin_sha256(manifest, "native_actual_receipt"),
          "native_acceptance_receipt_pin_mismatch")
    _need(native_acceptance.get("actual_answers", {}).get("sha256") == _pin_sha256(manifest, "native_answers"),
          "native_acceptance_answers_pin_mismatch")
    _need(native_acceptance.get("actual_canonical", {}).get("sha256") == _pin_sha256(manifest, "native_canonical"),
          "native_acceptance_canonical_pin_mismatch")
    _need(native_acceptance.get("source_acceptance", {}).get("sha256") == _pin_sha256(manifest, "source_acceptance"),
          "native_acceptance_source_acceptance_pin_mismatch")
    _need(native_acceptance.get("native_cli_gate", {}).get("sha256") == _pin_sha256(manifest, "native_cli_gate"),
          "native_acceptance_cli_gate_pin_mismatch")
    native_receipt = _read_pinned_json(manifest, "native_actual_receipt")
    _need(native_receipt.get("status") == "PASS" and native_receipt.get("validation_status") == "PASS",
          "native_receipt_not_pass")
    _need(native_receipt.get("execution_trace", {}).get("native_answer_called") is True,
          "native_receipt_answer_not_called")
    _need(native_receipt.get("database_used", False) is False, "native_database_usage_changed")

    query = manifest.get("query_template")
    _need(isinstance(query, dict), "query_template_missing")
    native_query = _read_pinned_json(manifest, "native_query")
    _need(query == native_query, "manifest_query_template_differs_from_native_query")
    _need(scope.get("source_ticker") is None and query.get("ticker") == "",
          "source_or_native_ticker_not_empty")
    query_name = query.get("name")
    answers = native_answers.get("answers")
    _need(isinstance(answers, dict) and set(answers) == {query_name}, "native_answer_query_set_mismatch")
    answer_bundle = answers[query_name]
    _need(isinstance(answer_bundle, dict), "native_answer_bundle_invalid")
    _need(answer_bundle.get("query") == query, "native_answer_query_binding_mismatch")
    answer = answer_bundle.get("answer")
    _need(isinstance(answer, dict), "native_answer_missing")
    _need(answer.get("state") == "full", "native_bounded_lookup_state_changed")
    _need(answer.get("capability_id") == "tc02-typed-deposit", "native_capability_mismatch")
    _need(answer.get("degradation") is None, "native_answer_degraded")
    claims = answer.get("claims")
    _need(isinstance(claims, list) and len(claims) == 1, "native_claim_cardinality")
    claim = claims[0]
    _need(claim.get("canonical_record_id") == selected_id, "native_claim_record_mismatch")
    _need(claim.get("record_type") == "balance" and claim.get("business_code") == "TC02"
          and claim.get("balance_type") == "bank_deposit", "native_claim_type_mismatch")
    _need(claim.get("subject_id") == group_id and claim.get("reporting_entity_id") == group_id,
          "native_claim_reporting_group_mismatch")
    _need(claim.get("subject_name") == group.get("display_name")
          and claim.get("reporting_entity_name") == group.get("display_name"),
          "native_claim_group_label_mismatch")
    _need(claim.get("object_id") == branch_id and claim.get("counterparty_id") == branch_id,
          "native_claim_bank_branch_mismatch")
    _need(claim.get("object_name") == branch.get("display_name")
          and claim.get("counterparty_name") == branch.get("display_name"),
          "native_claim_branch_label_mismatch")
    _need(claim.get("as_of") == selected.get("as_of")
          and claim.get("observed_as_of") == selected["temporal"].get("observed_as_of"),
          "native_claim_point_mismatch")
    _need(claim.get("temporal") == selected.get("temporal"), "native_claim_temporal_changed")
    _need(claim.get("source_known_as_of") is None and claim.get("source_publication_at") is None
          and claim.get("valid_from") is None and claim.get("valid_to") is None,
          "native_claim_clock_invented")
    _need(claim.get("coverage_status") == "partial" and claim.get("complete_source_coverage") is False,
          "native_claim_completeness_overstated")
    _need(claim.get("source_authority_status") == "NOT_VERIFIED"
          and claim.get("factual_authority_verified") is False, "native_claim_authority_overstated")
    _need(claim.get("maturity_bucket") == "unknown" and claim.get("direction_status") == "accounting_role_only",
          "native_claim_role_or_maturity_overstated")
    _need(claim.get("aggregation_role") == "component", "native_claim_aggregation_role_changed")
    _need(_same_id_list(claim.get("evidence_ids"), source_evidence_ids), "native_claim_source_evidence_changed")
    _need(_same_id_list(claim.get("source_lineage_evidence_ids"), source_evidence_ids),
          "native_claim_source_lineage_changed")
    native_amounts = claim.get("amounts")
    _need(isinstance(native_amounts, list) and len(native_amounts) == 1,
          "native_claim_amount_cardinality")
    native_amount = native_amounts[0]
    for key, value in amount.items():
        if key == "evidence_ids":
            continue  # Native lifts citations to the complete accepted record.
        _need(native_amount.get(key) == value, f"native_claim_amount_source_mismatch:{key}")
    _need(_same_id_list(native_amount.get("evidence_ids"), source_evidence_ids),
          "native_claim_amount_citation_set_mismatch")
    _need(_same_id_list(native_amount.get("source_lineage_evidence_ids"), amount.get("evidence_ids")),
          "native_claim_amount_lineage_mismatch")

    source_text = answer.get("text")
    _need(isinstance(source_text, str) and source_text, "native_answer_text_missing")
    _need(_semantic_sha256(answer) == semantic.get("native_answer_semantic_sha256"),
          "native_answer_content_not_closed")
    citations = answer.get("evidence")
    _need(isinstance(citations, list) and len(citations) == 15, "native_citation_cardinality")
    citation_ids = [citation.get("evidence_id") for citation in citations if isinstance(citation, dict)]
    _need(len(citation_ids) == 15 and len(set(citation_ids)) == 15, "native_citation_id_cardinality")
    _need(set(citation_ids) == set(source_evidence_ids), "native_citation_source_set_mismatch")
    citation_role_counts: dict[str, int] = {}
    for citation in citations:
        role = citation.get("metadata", {}).get("citation_role")
        citation_role_counts[role] = citation_role_counts.get(role, 0) + 1
    _need(citation_role_counts == {"primary_source_row": 1, "supporting_source_context": 14},
          "native_citation_roles_changed")
    for citation in citations:
        _need(citation.get("claim_scope") == selected_id, "native_citation_claim_scope_mismatch")
        _need(citation.get("source_type") == "reviewed_canonical_evidence", "native_citation_source_type_mismatch")
        metadata = citation.get("metadata")
        _need(isinstance(metadata, dict), "native_citation_metadata_missing")
        source_evidence = evidence_by_id[citation["evidence_id"]]
        _need(metadata.get("source_document_id") == source_document_id, "native_citation_document_mismatch")
        _need(metadata.get("source_version_id") == version_id, "native_citation_version_mismatch")
        _need(metadata.get("source_chunk_id") == source_evidence.get("source_chunk_id"),
              "native_citation_chunk_mismatch")
        _need(metadata.get("excerpt_raw") == source_evidence.get("excerpt_raw"),
              "native_citation_excerpt_mismatch")
        _need(metadata.get("line_start") == source_evidence.get("line_start")
              and metadata.get("line_end") == source_evidence.get("line_end"),
              "native_citation_line_mismatch")
        _need(metadata.get("physical_page_start") == source_evidence.get("page_start")
              and metadata.get("physical_page_end") == source_evidence.get("page_end"),
              "native_citation_physical_page_mismatch")
        _need(metadata.get("printed_page_label") == source_evidence.get("printed_page_label"),
              "native_citation_printed_page_mismatch")
        _need(metadata.get("page_number_scheme") == source_evidence.get("page_number_scheme"),
              "native_citation_page_scheme_mismatch")
        _need(isinstance(metadata.get("source_bbox_points"), list) and len(metadata["source_bbox_points"]) == 4,
              "native_citation_bbox_missing")
        _need(metadata.get("source_coordinate_space") == "embedded_pdf_text_page_blocks_0_based_with_span_locators",
              "native_citation_coordinate_space_mismatch")

    routing = answer.get("routing_metadata")
    _need(isinstance(routing, dict), "native_answer_routing_metadata_missing")
    _need(routing.get("canonical_record_ids") == [selected_id] and routing.get("query_result_ids") == [],
          "native_answer_routing_records_changed")
    _need(routing.get("coverage_status") == "partial" and routing.get("complete_source_coverage") is False,
          "native_answer_routing_completeness_overstated")
    _need(routing.get("source_authority_status") == "NOT_VERIFIED"
          and routing.get("factual_authority_verified") is False,
          "native_answer_routing_authority_overstated")
    _need(routing.get("source_known_as_of") is None and routing.get("source_publication_at") is None,
          "native_answer_routing_clock_invented")

    return tuple(citations)


def _read_pinned_json(manifest: Mapping[str, Any], key: str) -> dict[str, Any]:
    artifacts = manifest.get("artifacts")
    _need(isinstance(artifacts, Mapping), "manifest_artifacts_missing")
    pin = artifacts.get(key)
    _need(isinstance(pin, Mapping), f"manifest_artifact_missing:{key}")
    return _read_json(_verify_pin(pin, key), f"artifact_json_invalid:{key}")


def load_closed_packet(manifest_path: str | Path) -> ClosedPacket:
    manifest_path = Path(manifest_path)
    manifest = _read_json(manifest_path, "manifest_unreadable")
    _need(manifest.get("schema") == "tc02-bank-branch-chat-data-manifest/1", "manifest_schema_mismatch")
    _need(manifest.get("status") == "INACTIVE_PENDING_ROOT_REVIEW", "manifest_not_inactive")
    artifacts = manifest.get("artifacts")
    _need(isinstance(artifacts, dict), "manifest_artifacts_missing")
    resolved = {key: _verify_pin(pin, key) for key, pin in artifacts.items()}
    source_canonical = _read_json(resolved["source_canonical"], "source_canonical_invalid")
    native_canonical = _read_json(resolved["native_canonical"], "native_canonical_invalid")
    native_answers = _read_json(resolved["native_answers"], "native_answers_invalid")
    citations = _validate_source_and_native(manifest, source_canonical, native_canonical, native_answers)

    scope = manifest["source_scope"]
    source_document = _one_by_id(source_canonical.get("documents"), scope["source_document_id"], "source_document_missing")
    reporting_group = _one_by_id(source_canonical.get("entities"), scope["reporting_group_id"], "reporting_group_missing")
    legal = _one_by_id(source_canonical.get("entities"), scope["legal_header_entity_id"], "legal_header_entity_missing")
    branch = _one_by_id(source_canonical.get("entities"), scope["bank_branch_entity_id"], "bank_branch_entity_missing")
    selected = _one_by_id(source_canonical.get("balances"), scope["selected_balance_id"], "selected_balance_missing")
    parent = _one_by_id(source_canonical.get("balances"), scope["parent_context_balance_id"], "parent_context_balance_missing")
    query_name = manifest["query_template"]["name"]
    answer = native_answers["answers"][query_name]["answer"]
    return ClosedPacket(
        manifest_path=manifest_path,
        manifest=manifest,
        source_canonical=source_canonical,
        native_canonical=native_canonical,
        native_answers=native_answers,
        source_document=source_document,
        reporting_group=reporting_group,
        legal_header_entity=legal,
        branch_entity=branch,
        selected_balance=selected,
        parent_context_balance=parent,
        answer=answer,
        claim=answer["claims"][0],
        citations=citations,
    )


def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text.replace("Đ", "D").replace("đ", "d"))
    plain = normalized.encode("ascii", "ignore").decode("ascii").casefold()
    return " ".join(re.findall(r"[a-z0-9]+", plain))


_ALLOWED_REQUEST_KEYS = frozenset({
    "text", "query_text", "ticker", "requested_tickers", "business_code", "record_type",
    "predicate", "predicate_or_record_type", "direction", "balance_type", "counterparty_name",
    "document_id", "as_of", "period", "operation", "fetch_all", "source_observation_mode",
    "knowledge_as_of", "requested_scope", "company_name", "reporting_entity_name",
})
_STRUCTURED_BINDINGS = {
    "business_code": "business_code",
    "record_type": "record_type",
    "predicate": "predicate",
    "predicate_or_record_type": "predicate_or_record_type",
    "direction": "direction",
    "balance_type": "balance_type",
    "counterparty_name": "counterparty_name",
    "document_id": "document_id",
    "as_of": "as_of",
    "period": "as_of",
    "operation": "operation",
    "fetch_all": "fetch_all",
    "source_observation_mode": "source_observation_mode",
}


def validate_caller_request(packet: ClosedPacket, request: Mapping[str, Any]) -> dict[str, Any]:
    """Accept only the pinned single-question selector before any query rewriting."""
    _need(isinstance(request, Mapping), "caller_request_not_mapping")
    unknown = set(request) - _ALLOWED_REQUEST_KEYS
    _need(not unknown, "caller_unknown_request_fields")
    text = request.get("text")
    query_text = request.get("query_text")
    _need(isinstance(text, str) and text.strip(), "caller_text_missing")
    if query_text is not None:
        _need(isinstance(query_text, str) and _fold(query_text) == _fold(text), "caller_text_query_text_conflict")
    template = packet.manifest["query_template"]
    _need(_fold(text) == _fold(template["text"]), "caller_question_outside_exact_source_scope")
    _need(text.count("?") + text.count("？") <= 1, "caller_multiple_questions")
    _need(_fold(text).split().count("bao") >= 0, "caller_question_malformed")

    ticker = request.get("ticker")
    _need(ticker is None or ticker == "", "caller_ticker_not_source_tickerless")
    requested_tickers = request.get("requested_tickers")
    _need(requested_tickers is None or requested_tickers == [], "caller_requested_ticker_not_source_tickerless")
    _need(request.get("knowledge_as_of") in (None, ""), "caller_knowledge_cutoff_unsupported")
    _need(request.get("requested_scope") in (None, ""), "caller_expanded_scope_unsupported")

    for caller_key, template_key in _STRUCTURED_BINDINGS.items():
        if caller_key not in request:
            continue
        value = request[caller_key]
        expected = template.get(template_key)
        if caller_key == "period":
            expected = template.get("as_of")
        _need(value == expected, f"caller_selector_mismatch:{caller_key}")

    expected_company = packet.legal_header_entity.get("display_name")
    expected_group = packet.reporting_group.get("display_name")
    expected_bank = packet.branch_entity.get("display_name")
    if "company_name" in request:
        _need(_fold(str(request["company_name"])) == _fold(expected_company), "caller_reporter_mismatch")
    if "reporting_entity_name" in request:
        _need(_fold(str(request["reporting_entity_name"])) == _fold(expected_group), "caller_group_mismatch")
    if "counterparty_name" in request:
        _need(_fold(str(request["counterparty_name"])) == _fold(expected_bank), "caller_bank_branch_mismatch")

    # Exact normalized token sequence is the residual scope guard: the request
    # must name the legal report header, consolidated Group, branch, one date,
    # one bank-deposit balance measure, and one question. Any extra party,
    # measure, date, currentness, cash-flow, parent-total, or population clause
    # changes the sequence and is refused before query substitution.
    tokens = _fold(text).split()
    _need(sum(tokens[index:index + 2] == ["bao", "nhieu"] for index in range(len(tokens) - 1)) == 1,
          "caller_answer_intent_not_single")
    return {
        "accepted": True,
        "ticker": None,
        "query_template_name": template["name"],
        "source_document_id": packet.source_document["id"],
        "source_version_id": packet.source_document["source_version_id"],
        "source_ticker": None,
        "selected_record_id": packet.selected_balance["id"],
        "selected_record_count": 1,
        "parent_record_selected": False,
        "coverage_status": packet.claim["coverage_status"],
        "complete_source_coverage": packet.claim["complete_source_coverage"],
        "source_authority_status": packet.claim["source_authority_status"],
        "factual_authority_verified": packet.claim["factual_authority_verified"],
        "answer": packet.answer,
        "claim": packet.claim,
        "citations": list(packet.citations),
    }


def validate_caller_text(packet: ClosedPacket, text: str, *, ticker: str | None = None) -> dict[str, Any]:
    """Text-only convenience for focused tests and future route adapters."""
    return validate_caller_request(packet, {"text": text, "ticker": ticker})


def _text_value(value: Any) -> str:
    return value if isinstance(value, str) else ""
