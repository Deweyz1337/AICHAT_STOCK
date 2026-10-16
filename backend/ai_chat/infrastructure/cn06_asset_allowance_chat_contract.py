"""Isolated current-chat contract for one accepted CN06 asset allowance unit.

This module is candidate-only. It reads the frozen manifest and accepted C003
artifacts; it does not register, stage, or write data into the product.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import unicodedata
from typing import Any, Mapping
import copy


class ContractError(ValueError):
    """Raised when request, source, or rendered answer escapes the accepted unit."""


_COORDINATE_KEYS = (
    "physical_page_start",
    "physical_page_end",
    "printed_page_label",
    "page_number_scheme",
    "source_locator_raw",
    "source_chunk_id",
    "source_document_id",
    "line_start",
    "line_end",
    "excerpt_raw",
)

_UNKNOWN_CLOCKS = ("known_at", "publication_at", "valid_from", "valid_to")


@dataclass(frozen=True)
class CandidatePacket:
    manifest_path: Path
    manifest: dict[str, Any]
    source_canonical: dict[str, Any]
    native_canonical: dict[str, Any]
    source_acceptance: dict[str, Any]
    native_acceptance: dict[str, Any]
    native_output: dict[str, Any]
    projection: dict[str, Any]


def _require(condition: Any, reason: str) -> None:
    if not condition:
        raise ContractError(reason)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ContractError(f"json_unreadable:{path.name}") from exc
    _require(isinstance(value, dict), f"json_root_not_object:{path.name}")
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise ContractError(f"artifact_unreadable:{path.name}") from exc
    return digest.hexdigest()


def _verify_pin(pin: Mapping[str, Any], label: str) -> Path:
    raw_path = pin.get("path")
    expected = pin.get("sha256")
    _require(isinstance(raw_path, str) and raw_path, f"pin_path_missing:{label}")
    _require(isinstance(expected, str) and re.fullmatch(r"[0-9a-f]{64}", expected), f"pin_hash_invalid:{label}")
    path = Path(raw_path)
    _require(path.is_file(), f"pin_file_missing:{label}")
    _require(_sha256(path) == expected, f"pin_hash_mismatch:{label}")
    return path


def _pin_from(manifest: Mapping[str, Any], key: str) -> Path:
    artifacts = manifest.get("artifacts")
    _require(isinstance(artifacts, Mapping), "manifest_artifacts_missing")
    pin = artifacts.get(key)
    _require(isinstance(pin, Mapping), f"manifest_artifact_missing:{key}")
    return _verify_pin(pin, key)


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _fold(value: Any) -> str:
    raw = unicodedata.normalize("NFKD", _text(value).replace("Đ", "D").replace("đ", "d"))
    ascii_text = raw.encode("ascii", "ignore").decode("ascii").casefold()
    return " ".join(re.findall(r"[a-z0-9]+", ascii_text))


def _has_phrase(text: str, phrase: Any) -> bool:
    target = _fold(phrase)
    return bool(target and f" {target} " in f" {text} ")


def _point_dates(value: Any) -> list[str] | None:
    raw = _text(value)
    tokens = re.findall(r"(?<!\d)(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4})(?!\d)", raw)
    result: list[str] = []
    for token in tokens:
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", token):
                result.append(date.fromisoformat(token).isoformat())
            else:
                day, month, year = (int(part) for part in re.split(r"[/-]", token))
                result.append(date(year, month, day).isoformat())
        except (TypeError, ValueError):
            return None
    return result


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _as_string_list(value: Any, label: str) -> list[str]:
    _require(isinstance(value, list) and all(isinstance(item, str) for item in value), f"string_list_invalid:{label}")
    return list(value)


def _field_evidence_refs(record: Mapping[str, Any], field_path: str) -> list[str]:
    field_evidence = _mapping(record.get("field_evidence"))
    raw = field_evidence.get(field_path)
    _require(isinstance(raw, list) and raw, f"field_evidence_missing:{field_path}")
    _require(all(isinstance(item, str) and item for item in raw), f"field_evidence_invalid:{field_path}")
    return list(raw)


def _path_present(record: Mapping[str, Any], path: str) -> bool:
    if path.startswith("field_evidence."):
        return bool(_field_evidence_refs(record, path[len("field_evidence."):]))
    if path.startswith("amounts[]."):
        suffix = path[len("amounts[]."):]
        amounts = record.get("amounts")
        return isinstance(amounts, list) and bool(amounts) and all(
            isinstance(item, Mapping) and suffix in item and item.get(suffix) is not None
            for item in amounts
        )
    current: Any = record
    for part in path.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return False
        current = current[part]
    return current is not None


def _find_by_id(items: Any, object_id: str, label: str) -> Mapping[str, Any]:
    _require(isinstance(items, list), f"canonical_{label}_not_list")
    matches = [item for item in items if isinstance(item, Mapping) and item.get("id") == object_id]
    _require(len(matches) == 1, f"canonical_{label}_id_not_unique:{object_id}")
    return matches[0]


def _expected_query(manifest: Mapping[str, Any]) -> Mapping[str, Any]:
    queries = manifest.get("queries")
    _require(isinstance(queries, list) and len(queries) == 1 and isinstance(queries[0], Mapping), "manifest_query_cardinality_invalid")
    return queries[0]


def _expected_record(manifest: Mapping[str, Any]) -> Mapping[str, Any]:
    selected = manifest.get("selected_record_ids")
    _require(isinstance(selected, list) and len(selected) == 1 and isinstance(selected[0], str), "manifest_selected_record_invalid")
    contract = _mapping(manifest.get("selected_balance_contract"))
    _require(contract, "manifest_balance_contract_missing")
    _require(contract.get("record_type") == "balance", "manifest_record_type_invalid")
    _require(contract.get("business_code") == "CN06", "manifest_business_code_invalid")
    _require(contract.get("balance_type") == "impairment_allowance", "manifest_balance_type_invalid")
    _require(contract.get("asset_id") and contract.get("reporting_entity_id"), "manifest_entity_ids_missing")
    _require(contract.get("cited_evidence_ids") and contract.get("primary_citation_evidence_id"), "manifest_citation_contract_missing")
    return contract


def validate_caller_query(
    manifest: Mapping[str, Any], query: Mapping[str, Any], canonical: Mapping[str, Any] | None = None,
) -> None:
    """Reject caller requests outside the exact reporter/asset/point allowance query."""
    expected = _expected_query(manifest)
    contract = _expected_record(manifest)
    _require(set(query) == set(expected), "caller_query_keyset_mismatch")
    _require(dict(query) == dict(expected), "caller_query_differs_from_manifest")
    for key in (
        "name", "ticker", "document_id", "business_code", "record_type", "predicate", "direction",
        "subject_name", "object_name", "balance_type", "as_of", "operation", "fetch_all", "unit",
        "role_requirements",
    ):
        _require(key in query, f"caller_query_field_missing:{key}")
        _require(query.get(key) == expected.get(key), f"caller_query_field_mismatch:{key}")
    _require(query.get("business_code") == "CN06", "caller_business_code_mismatch")
    _require(query.get("record_type") == "balance" and query.get("balance_type") == "impairment_allowance", "caller_measure_mismatch")
    _require(query.get("operation") == "lookup" and query.get("fetch_all") is False, "caller_operation_or_population_mismatch")
    _require(query.get("as_of") == contract.get("as_of"), "caller_point_date_mismatch")
    _require(query.get("object_name") == contract.get("asset_name"), "caller_asset_mismatch")
    _require(query.get("subject_name") == expected.get("subject_name"), "caller_reporter_mismatch")
    for range_or_scope_key in (
        "period_from", "period_to", "period_start", "period_end", "requested_period_from",
        "requested_period_to", "requested_periods", "requested_scope", "current", "latest",
    ):
        value = query.get(range_or_scope_key)
        _require(value in (None, False, "", []), f"caller_nonpoint_or_broad_scope:{range_or_scope_key}")

    raw_text = query.get("text") or query.get("query_text")
    _require(isinstance(raw_text, str) and raw_text.strip(), "caller_query_text_missing")
    folded = _fold(raw_text)
    expected_day = _text(contract.get("as_of"))
    dates = _point_dates(raw_text)
    _require(bool(dates) and all(item == expected_day for item in dates), "caller_text_point_date_mismatch")
    _require(_has_phrase(folded, contract.get("asset_name")), "caller_text_asset_not_named")

    reporter_tokens = [token for token in _fold(expected.get("subject_name")).split() if token not in {
        "and", "the", "its", "corporation", "company", "limited", "ltd", "subsidiaries",
    }]
    reporter_anchor = " ".join(reporter_tokens[:2])
    ticker_named = bool(re.search(rf"(?<![a-z0-9]){re.escape(_text(expected.get('ticker')).casefold())}(?![a-z0-9])", folded))
    reporter_named = _has_phrase(folded, reporter_anchor)
    _require(ticker_named or reporter_named, "caller_text_reporter_not_named")

    current_markers = (
        "current", "currently", "latest", "most recent", "to date", "as of today", "today", "right now",
        "hien tai", "hien nay", "moi nhat", "den nay", "cap nhat",
    )
    list_markers = ("all", "every", "list", "entire", "tat ca", "toan bo", "liet ke", "cac loai")
    flow_markers = (
        "phat sinh", "chi phi", "trong ky", "period expense", "period flow", "cash flow", "dong tien",
        "reversal", "hoan nhap", "during the year", "during 2025", "transactions during", "da chi", "thu hoi",
        "cash", "paid", "recovered", "chi tien", "da nop",
    )
    cost_markers = (
        "nguyen gia", "inventory cost", "cost of inventory", "inventory valuation", "gia tri goc",
        "gia tri hang ton kho", "cost basis",
    )
    for group, markers, reason in (
        ("current", current_markers, "caller_currentness_request"),
        ("list", list_markers, "caller_population_request"),
        ("flow", flow_markers, "caller_flow_or_expense_request"),
        ("cost", cost_markers, "caller_inventory_cost_request"),
    ):
        del group
        _require(not any(_has_phrase(folded, marker) for marker in markers), reason)

    metric_markers = ("du phong giam gia", "impairment allowance", "inventory allowance")
    _require(any(_has_phrase(folded, marker) for marker in metric_markers), "caller_metric_not_allowance")

    if canonical is not None:
        doc_id = _text(expected.get("document_id"))
        reporter_id = _text(contract.get("reporting_entity_id"))
        target_id = _text(contract.get("asset_id"))
        _require(doc_id and reporter_id and target_id, "manifest_caller_scope_ids_missing")
        for entity in canonical.get("entities", []) or []:
            if not isinstance(entity, Mapping):
                continue
            if entity.get("id") in {reporter_id, target_id}:
                continue
            if entity.get("entity_kind") in {"organization", "reporting_group"} and doc_id in (entity.get("source_document_ids") or []):
                foreign_name = entity.get("name_raw") or entity.get("name")
                _require(not _has_phrase(folded, foreign_name), "caller_foreign_reporter_named")


def project_source_record(manifest: Mapping[str, Any], canonical: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and project the pinned canonical asset allowance and all its source leaves."""
    pinned_canonical = _read_json(_pin_from(manifest, "source_canonical"))
    _require(canonical == pinned_canonical, "source_canonical_differs_from_pinned_artifact")
    expected = _expected_query(manifest)
    contract = _expected_record(manifest)
    record_id = manifest["selected_record_ids"][0]
    balances = canonical.get("balances")
    _require(isinstance(balances, list) and len(balances) == 1, "canonical_balance_cardinality_invalid")
    record = _find_by_id(balances, record_id, "balance")
    _require(record.get("id") == record_id, "canonical_record_id_mismatch")
    _require(record.get("record_type") == contract.get("record_type"), "source_record_type_mismatch")
    _require(record.get("balance_type") == contract.get("balance_type"), "source_balance_type_mismatch")
    _require("CN06" in (record.get("related_predicate_codes") or []), "source_business_code_missing")
    _require(record.get("as_of") == contract.get("as_of") == expected.get("as_of"), "source_point_date_mismatch")
    _require(record.get("reporting_scope") == "consolidated" == expected.get("role_requirements", [{}])[0].get("reporting_scope", "consolidated"), "source_reporting_scope_mismatch")
    _require(record.get("direction_status") == "accounting_role_only", "source_direction_inference_present")
    _require(record.get("query_join_eligibility") == "not_applicable", "source_join_eligibility_mismatch")
    _require(record.get("counterparty_id") is None and record.get("instrument_id") is None, "source_has_counterparty_or_instrument")
    _require(record.get("maturity_bucket") == "unknown", "source_maturity_inferred")
    _require(record.get("column_label_raw") == "Allowance", "source_allowance_column_mismatch")
    _require(record.get("measurement_basis") == "Allowance", "source_measurement_basis_mismatch")
    _require(record.get("counterparty_scope") == "not_disclosed_in_excerpt", "source_counterparty_scope_mismatch")

    temporal = _mapping(record.get("temporal"))
    _require(temporal.get("observed_as_of") == contract.get("as_of"), "source_observed_point_mismatch")
    for key in _UNKNOWN_CLOCKS:
        _require(key in temporal and temporal.get(key) is None, f"source_clock_not_null:{key}")
    _require(temporal.get("validity_status") == "point_observation", "source_validity_not_point")

    amounts = record.get("amounts")
    _require(isinstance(amounts, list) and len(amounts) == 1 and isinstance(amounts[0], Mapping), "source_amount_cardinality_invalid")
    amount = amounts[0]
    for key, value in {
        "raw_value": contract.get("amount_raw"),
        "value": contract.get("amount_value"),
        "currency": contract.get("currency"),
        "unit": contract.get("unit"),
        "unit_multiplier": contract.get("unit_multiplier"),
        "period": contract.get("as_of"),
        "value_semantics": "source_unit",
        "sign_status": "negative",
    }.items():
        _require(amount.get(key) == value, f"source_amount_field_mismatch:{key}")
    try:
        normalized = Decimal(str(amount.get("value")))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ContractError("source_amount_value_invalid") from exc
    _require(normalized < 0, "source_amount_sign_not_negative")

    entities = canonical.get("entities")
    _require(isinstance(entities, list), "canonical_entities_not_list")
    target_id = _text(contract.get("asset_id"))
    reporter_id = _text(contract.get("reporting_entity_id"))
    target = _find_by_id(entities, target_id, "asset")
    reporter = _find_by_id(entities, reporter_id, "reporter")
    doc_id = _text(expected.get("document_id"))
    _require(target.get("entity_kind") == "asset" and target.get("name_raw") == contract.get("asset_name"), "source_asset_identity_mismatch")
    _require(reporter.get("entity_kind") == "reporting_group" and reporter.get("name_raw") == expected.get("subject_name"), "source_reporter_identity_mismatch")
    _require(doc_id in (target.get("source_document_ids") or []) and bool(target.get("source_scoped_key")), "source_asset_scope_missing")
    _require(doc_id in (reporter.get("source_document_ids") or []) and bool(reporter.get("source_scoped_key")), "source_reporter_scope_missing")
    _require(record.get("reporting_entity_id") == reporter_id, "source_record_reporter_id_mismatch")
    _require(record.get("qualifiers", {}).get("asset_or_contract_ref") == target_id, "source_qualifier_asset_id_mismatch")

    documents = canonical.get("documents")
    _require(isinstance(documents, list) and len(documents) == 1, "canonical_document_cardinality_invalid")
    document = _find_by_id(documents, doc_id, "document")
    _require(document.get("ticker") == expected.get("ticker"), "source_document_ticker_mismatch")
    _require(document.get("source_sha256") == manifest.get("artifacts", {}).get("source_original_pdf", {}).get("sha256"), "source_document_pdf_hash_mismatch")
    _require(document.get("source_version_id") == f"public-pdf-sha256-{document.get('source_sha256')}", "source_document_version_mismatch")
    _require(document.get("publication_status") == "report_only", "source_document_publication_status_mismatch")
    _require(document.get("period_end") == contract.get("as_of"), "source_document_period_mismatch")
    _require(document.get("reporting_entity_id") == reporter_id and document.get("reporting_scope") == "consolidated", "source_document_reporter_mismatch")
    source_temporal = _mapping(document.get("temporal"))
    for key in _UNKNOWN_CLOCKS:
        _require(key in source_temporal and source_temporal.get(key) is None, f"source_document_clock_not_null:{key}")
    source_meta = _mapping(document.get("source_metadata"))
    _require("known_as_of_raw" in source_meta and source_meta.get("known_as_of_raw") is None, "source_known_as_of_raw_not_null")
    _require("official_published_at_raw" in source_meta and source_meta.get("official_published_at_raw") is None, "source_official_published_raw_not_null")

    evidence_ids = _as_string_list(record.get("evidence_ids"), "record.evidence_ids")
    _require(len(evidence_ids) == 6 and len(set(evidence_ids)) == 6, "source_evidence_set_invalid")
    expected_ids = _as_string_list(contract.get("cited_evidence_ids"), "manifest.cited_evidence_ids")
    _require(set(evidence_ids) == set(expected_ids), "source_evidence_ids_mismatch")
    primary_id = _text(contract.get("primary_citation_evidence_id"))
    _require(primary_id == _field_evidence_refs(record, "qualifiers.asset_or_contract_ref")[0], "source_primary_asset_field_binding_mismatch")

    evidence_rows: dict[str, Mapping[str, Any]] = {}
    for evidence_id in evidence_ids:
        evidence_rows[evidence_id] = _find_by_id(canonical.get("evidences"), evidence_id, "evidence")
    source_chunk_ids: list[str] = []
    source_document_ids: list[str] = []
    for evidence_id, evidence in evidence_rows.items():
        _require(evidence.get("source_document_id") == doc_id, f"evidence_document_mismatch:{evidence_id}")
        chunk_id = evidence.get("source_chunk_id")
        if isinstance(chunk_id, str) and chunk_id not in source_chunk_ids:
            source_chunk_ids.append(chunk_id)
        evidence_doc_id = evidence.get("source_document_id")
        if isinstance(evidence_doc_id, str) and evidence_doc_id not in source_document_ids:
            source_document_ids.append(evidence_doc_id)
        _require(evidence.get("source_locator_raw") == evidence.get("source_chunk_id"), f"evidence_locator_mismatch:{evidence_id}")
        _require(evidence.get("physical_page_start") == evidence.get("physical_page_end"), f"evidence_physical_page_range_invalid:{evidence_id}")
        _require(evidence.get("page_number_scheme") == "pdf_physical_1_based", f"evidence_page_scheme_invalid:{evidence_id}")
    _require(source_chunk_ids and source_document_ids == [doc_id], "source_evidence_source_partition_invalid")
    source_record_ids = _as_string_list(record.get("source_record_ids"), "record.source_record_ids")
    _require(all(item in source_record_ids for item in (source_chunk_ids[0], document.get("source_version_id"))), "source_record_provenance_refs_missing")

    field_map = _mapping(record.get("field_evidence"))
    required_fields = expected.get("role_requirements", [{}])[0]
    _require(isinstance(required_fields, Mapping), "query_role_requirement_missing")
    for field_name in required_fields.get("required_record_fields", []) or []:
        _require(_path_present(record, _text(field_name)), f"source_required_record_field_missing:{field_name}")
    for field_path in required_fields.get("required_field_paths", []) or []:
        _require(_path_present(record, _text(field_path)), f"source_required_field_path_missing:{field_path}")
    qualifiers = _mapping(record.get("qualifiers"))
    for key in required_fields.get("required_qualifiers", []) or []:
        _require(key in qualifiers and qualifiers.get(key) is not None, f"source_required_qualifier_missing:{key}")

    for field_name, refs in field_map.items():
        _require(isinstance(refs, list) and refs, f"source_field_evidence_empty:{field_name}")
        _require(all(ref in evidence_rows for ref in refs), f"source_field_evidence_unresolved:{field_name}")

    row_evidence = evidence_rows[primary_id]
    _require(contract.get("asset_name") in _text(row_evidence.get("excerpt_raw")), "source_primary_row_does_not_name_asset")
    _require(contract.get("amount_raw") in _text(row_evidence.get("excerpt_raw")), "source_primary_row_does_not_bind_amount")
    amount_refs = _field_evidence_refs(record, "amounts[0].raw_value")
    _require(len(amount_refs) == 1 and contract.get("amount_raw") in _text(evidence_rows[amount_refs[0]].get("excerpt_raw")), "source_raw_amount_evidence_mismatch")
    value_refs = _field_evidence_refs(record, "amounts[0].value_decimal")
    _require(len(value_refs) == 1 and value_refs == amount_refs, "source_normalized_amount_evidence_mismatch")
    date_refs = _field_evidence_refs(record, "temporal.observed_as_of")
    date_evidence_text = " ".join(_text(evidence_rows[item].get("excerpt_raw")) for item in date_refs)
    _require(date_refs == _field_evidence_refs(record, "as_of") and "31/12/2025" in date_evidence_text, "source_date_field_evidence_mismatch")
    unit_refs = _field_evidence_refs(record, "amounts[0].unit")
    _require(any("VND Million" in _text(evidence_rows[item].get("excerpt_raw")) for item in unit_refs), "source_unit_evidence_mismatch")
    column_refs = _field_evidence_refs(record, "amounts[0].column_label_raw")
    column_text = " ".join(_text(evidence_rows[item].get("excerpt_raw")) for item in column_refs)
    _require("Allowance" in column_text and "Cost" in column_text, "source_allowance_column_evidence_mismatch")
    _require(record.get("reporting_scope") == contract.get("reporting_scope") == "consolidated", "source_reporting_scope_mismatch")

    projection = {
        "record_id": record_id,
        "business_code": "CN06",
        "record_type": record.get("record_type"),
        "balance_type": record.get("balance_type"),
        "direction_status": record.get("direction_status"),
        "reporting_entity_id": reporter_id,
        "reporting_entity_name": reporter.get("name_raw"),
        "reporting_scope": record.get("reporting_scope"),
        "asset_id": target_id,
        "asset_name": target.get("name_raw"),
        "asset_identity_scope": "source_scoped_only",
        "qualifiers": dict(qualifiers),
        "amount": {
            "raw_value": amount.get("raw_value"),
            "value": amount.get("value"),
            "currency": amount.get("currency"),
            "unit": amount.get("unit"),
            "unit_multiplier": amount.get("unit_multiplier"),
            "value_semantics": amount.get("value_semantics"),
            "sign_status": amount.get("sign_status"),
            "period": amount.get("period"),
            "period_raw": amount.get("period_raw"),
            "period_source": amount.get("period_source"),
            "measurement_basis": amount.get("measurement_basis"),
            "column_label_raw": amount.get("column_label_raw"),
            "column_path": amount.get("column_path"),
            "row_path": amount.get("row_path"),
            "numeric_normalization": amount.get("numeric_normalization"),
            "numeric_normalization_basis": amount.get("numeric_normalization_basis"),
            "evidence_ids": list(amount.get("evidence_ids") or []),
        },
        "as_of": record.get("as_of"),
        "observed_as_of": temporal.get("observed_as_of"),
        "known_at": temporal.get("known_at"),
        "publication_at": temporal.get("publication_at"),
        "valid_from": temporal.get("valid_from"),
        "valid_to": temporal.get("valid_to"),
        "document_id": doc_id,
        "document_sha256": document.get("source_sha256"),
        "source_version_id": document.get("source_version_id"),
        "source_chunk_ids": source_chunk_ids,
        "counterparty_id": record.get("counterparty_id"),
        "counterparty_scope": record.get("counterparty_scope"),
        "instrument_id": record.get("instrument_id"),
        "maturity_bucket": record.get("maturity_bucket"),
        "query_join_eligibility": record.get("query_join_eligibility"),
        "temporal": dict(temporal),
        "coverage_status": "partial",
        "complete_source_coverage": False,
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "evidence_ids": evidence_ids,
        "primary_citation_evidence_id": primary_id,
        "field_evidence": {key: list(value) for key, value in field_map.items()},
        "evidence_coordinates": {
            evidence_id: {key: evidence_rows[evidence_id].get(key) for key in _COORDINATE_KEYS}
            for evidence_id in evidence_ids
        },
    }
    return projection


def _actual_entry(native_output: Mapping[str, Any], query_name: str) -> Mapping[str, Any]:
    answers = _mapping(native_output.get("answers"))
    entry = _mapping(answers.get(query_name))
    _require(entry, "native_answer_entry_missing")
    return entry


def _actual_answer(native_output: Mapping[str, Any], query_name: str) -> Mapping[str, Any]:
    entry = _actual_entry(native_output, query_name)
    answer = entry.get("answer")
    _require(isinstance(answer, Mapping), "native_answer_missing")
    return answer


def _validate_claim_projection(projection: Mapping[str, Any], claim: Mapping[str, Any]) -> None:
    expected_fields = {
        "business_code": "CN06",
        "record_type": projection.get("record_type"),
        "balance_type": projection.get("balance_type"),
        "canonical_record_id": projection.get("record_id"),
        "column_label_raw": "Allowance",
        "measurement_basis": "Allowance",
        "object_id": projection.get("asset_id"),
        "object_kind": "asset",
        "object_name": projection.get("asset_name"),
        "reporting_entity_id": projection.get("reporting_entity_id"),
        "reporting_entity_name": projection.get("reporting_entity_name"),
        "reporting_scope": projection.get("reporting_scope"),
        "reporting_entity_kind": "reporting_group",
        "subject_id": projection.get("reporting_entity_id"),
        "subject_kind": "reporting_group",
        "subject_name": projection.get("reporting_entity_name"),
        "direction": "forward",
        "direction_status": "accounting_role_only",
        "as_of": projection.get("as_of"),
        "as_of_precision": "day",
        "observed_as_of": projection.get("observed_as_of"),
        "source_observed_as_of": projection.get("observed_as_of"),
        "source_time_basis": "point_observation",
        "source_known_as_of": None,
        "source_publication_at": None,
        "valid_from": None,
        "valid_to": None,
        "counterparty_id": None,
        "counterparty_name": "",
        "instrument_id": "",
        "coverage_status": "partial",
        "complete_source_coverage": False,
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "source_document_id": projection.get("document_id"),
        "source_version_id": projection.get("source_version_id"),
        "source_scope_mode": "cn06_public_asset_point_allowance",
    }
    for field, expected in expected_fields.items():
        _require(field in claim and claim.get(field) == expected, f"native_claim_projection_mismatch:{field}")
    if "counterparty_scope" in claim:
        _require(claim.get("counterparty_scope") == "not_disclosed_in_excerpt", "native_claim_counterparty_scope_mismatch")
    _require(claim.get("temporal") == projection.get("temporal"), "native_claim_temporal_projection_mismatch")
    if "maturity_bucket" in claim:
        _require(claim.get("maturity_bucket") == "unknown", "native_claim_maturity_inferred")
    _require(claim.get("qualifiers") == projection.get("qualifiers"), "native_claim_qualifier_projection_mismatch")
    _require(claim.get("participants") == [], "native_claim_added_participants")
    _require(claim.get("source_chunk_ids") == projection.get("source_chunk_ids"), "native_claim_source_chunks_mismatch")

    claims_amounts = claim.get("amounts")
    _require(isinstance(claims_amounts, list) and len(claims_amounts) == 1, "native_claim_amount_cardinality_invalid")
    amount = claims_amounts[0]
    for field, expected in projection.get("amount", {}).items():
        _require(field in amount and amount.get(field) == expected, f"native_claim_amount_projection_mismatch:{field}")
    claim_ids = claim.get("evidence_ids")
    lineage_ids = claim.get("source_lineage_evidence_ids")
    expected_ids = projection.get("evidence_ids") or []
    _require(isinstance(claim_ids, list) and len(claim_ids) == len(expected_ids) and len(set(claim_ids)) == len(expected_ids) and set(claim_ids) == set(expected_ids), "native_claim_evidence_ids_mismatch")
    _require(isinstance(lineage_ids, list) and len(lineage_ids) == len(expected_ids) and len(set(lineage_ids)) == len(expected_ids) and set(lineage_ids) == set(expected_ids), "native_claim_lineage_evidence_ids_mismatch")
    amount_ids = amount.get("evidence_ids")
    expected_amount_ids = projection.get("amount", {}).get("evidence_ids") or []
    _require(isinstance(amount_ids, list) and len(amount_ids) == len(expected_amount_ids) and len(set(amount_ids)) == len(expected_amount_ids) and set(amount_ids) == set(expected_amount_ids), "native_claim_amount_evidence_ids_mismatch")


def _validate_citation_receipts(projection: Mapping[str, Any], answer: Mapping[str, Any]) -> None:
    receipts = answer.get("evidence")
    evidence_ids = projection.get("evidence_ids") or []
    primary = _text(projection.get("primary_citation_evidence_id"))
    expected_order = [primary] + [item for item in evidence_ids if item != primary]
    _require(isinstance(receipts, list) and len(receipts) == len(expected_order) == 6, "native_receipt_cardinality_invalid")
    _require([item.get("evidence_id") for item in receipts if isinstance(item, Mapping)] == expected_order, "native_receipt_ids_or_order_mismatch")
    expected_doc = _text(projection.get("document_id"))
    for index, citation in enumerate(receipts):
        _require(isinstance(citation, Mapping), "native_receipt_not_object")
        evidence_id = _text(citation.get("evidence_id"))
        metadata = _mapping(citation.get("metadata"))
        _require(evidence_id in projection.get("evidence_coordinates", {}), "native_receipt_unknown_evidence_id")
        expected_coordinates = projection["evidence_coordinates"][evidence_id]
        for key in _COORDINATE_KEYS:
            _require(key in metadata and metadata.get(key) == expected_coordinates.get(key), f"native_receipt_coordinate_mismatch:{evidence_id}:{key}")
        _require("synthetic_admission_known_as_of" not in metadata, f"native_receipt_synthetic_clock_present:{evidence_id}")
        _require(metadata.get("source_version_id") == projection.get("source_version_id"), f"native_receipt_source_version_mismatch:{evidence_id}")
        _require(metadata.get("source_time_basis") == "point_observation", f"native_receipt_time_basis_mismatch:{evidence_id}")
        _require(metadata.get("source_observed_as_of") == projection.get("observed_as_of"), f"native_receipt_observed_date_mismatch:{evidence_id}")
        for field in ("source_known_as_of", "source_publication_at", "source_valid_from", "source_valid_to"):
            _require(field in metadata and metadata.get(field) is None, f"native_receipt_clock_mismatch:{evidence_id}:{field}")
        _require(metadata.get("source_authority_status") == "NOT_VERIFIED" and metadata.get("factual_authority_verified") is False, f"native_receipt_authority_mismatch:{evidence_id}")
        _require(metadata.get("coverage_status") == "partial" and metadata.get("complete_source_coverage") is False, f"native_receipt_coverage_mismatch:{evidence_id}")
        expected_role = "primary_source_row" if index == 0 else "supporting_source_context"
        _require(metadata.get("citation_role") == expected_role, f"native_receipt_role_mismatch:{evidence_id}")
        _require(citation.get("source_ref") == f"{expected_doc}:{expected_coordinates.get('source_chunk_id')}:{expected_coordinates.get('line_start')}", f"native_receipt_source_ref_mismatch:{evidence_id}")


def validate_native_output(
    manifest: Mapping[str, Any], source_canonical: Mapping[str, Any], native_output: Mapping[str, Any],
    native_canonical: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate the accepted actual Native answer against the exact Source projection."""
    pinned_native_output = _read_json(_pin_from(manifest, "native_actual_answers"))
    _require(native_output == pinned_native_output, "native_output_differs_from_pinned_actual_answers")
    _require(native_output.get("status") == "PASS", "native_output_not_pass")
    _require(native_output.get("database_used") is False, "native_output_used_database")
    _require(native_output.get("coverage_status") == "partial" and native_output.get("complete_source_coverage") is False, "native_output_coverage_mismatch")
    _require(native_output.get("source_authority_status") == "NOT_VERIFIED" and native_output.get("factual_authority_verified") is False, "native_output_authority_mismatch")
    _require(native_output.get("source_time_basis") == "point_observation", "native_output_time_basis_mismatch")
    for field in ("source_known_as_of", "source_publication_at", "valid_from", "valid_to"):
        _require(field in native_output and native_output.get(field) is None, f"native_output_clock_mismatch:{field}")

    query = _expected_query(manifest)
    contract = _expected_record(manifest)
    _require(native_output.get("canonical_record_ids") == manifest.get("selected_record_ids"), "native_output_record_ids_mismatch")
    _require(native_output.get("query_result_ids") == [], "native_output_has_unreviewed_query_results")
    _require(native_output.get("source_observed_as_of") == contract.get("as_of"), "native_output_observed_date_mismatch")
    if native_canonical is not None:
        _require(native_canonical == source_canonical, "native_canonical_differs_from_source_canonical")

    projection = project_source_record(manifest, source_canonical)
    answer_entry = _actual_entry(native_output, _text(query.get("name")))
    _require(answer_entry.get("query") == query, "native_answer_query_binding_mismatch")
    _require(answer_entry.get("canonical_record_ids") == manifest.get("selected_record_ids"), "native_answer_record_ids_mismatch")
    _require(answer_entry.get("query_result_ids") == [], "native_answer_query_result_ids_not_empty")
    answer = _actual_answer(native_output, _text(query.get("name")))
    routing = _mapping(answer.get("routing_metadata"))
    _require(routing.get("canonical_record_ids") == manifest.get("selected_record_ids"), "native_routing_record_ids_mismatch")
    _require(routing.get("query_result_ids") == [], "native_routing_query_result_ids_not_empty")
    _require(routing.get("coverage_status") == "partial" and routing.get("complete_source_coverage") is False, "native_routing_coverage_mismatch")
    _require(routing.get("source_authority_status") == "NOT_VERIFIED" and routing.get("factual_authority_verified") is False, "native_routing_authority_mismatch")
    _require(routing.get("source_time_basis") == "point_observation" and routing.get("source_observed_as_of") == contract.get("as_of"), "native_routing_time_basis_mismatch")
    for field in ("source_known_as_of", "source_publication_at", "valid_from", "valid_to"):
        _require(field in routing and routing.get(field) is None, f"native_routing_clock_mismatch:{field}")
    _require(answer.get("state") == "partial", "native_answer_state_not_partial")
    claims = answer.get("claims")
    _require(isinstance(claims, list) and len(claims) == 1 and isinstance(claims[0], Mapping), "native_answer_claim_cardinality_invalid")
    _validate_claim_projection(projection, claims[0])
    _validate_citation_receipts(projection, answer)
    _require(isinstance(answer.get("text"), str) and _text(claims[0].get("amounts", [{}])[0].get("raw_value")) in answer["text"], "native_answer_text_amount_missing")
    _require(_text(claims[0].get("as_of")) in answer["text"], "native_answer_text_point_missing")
    _require(_text(claims[0].get("object_name")) in answer["text"], "native_answer_text_asset_missing")
    return projection


def load_candidate_packet(manifest_path: str | Path) -> CandidatePacket:
    """Load and verify only the exact accepted C003 packet bound by this candidate manifest."""
    manifest_file = Path(manifest_path)
    manifest = _read_json(manifest_file)
    _require(manifest.get("schema") == "g2-temporary-chat-source-manifest/v1", "manifest_schema_invalid")
    _require(manifest.get("candidate_status") == "DATA_ONLY_PENDING_ROOT_CURRENT_CHAT_REVIEW_INACTIVE", "manifest_candidate_status_invalid")
    _require(manifest.get("current_chat_accepted") is False and manifest.get("registry_approved") is False and manifest.get("staging_authorized") is False, "manifest_is_not_inactive")
    artifacts = _mapping(manifest.get("artifacts"))
    _require(
        artifacts.get("human_approval") == artifacts.get("formal_source_native_acceptance"),
        "legacy_human_approval_alias_not_bound_to_formal_acceptance",
    )
    _require(
        manifest.get("human_approval_semantics")
        == "legacy_transport_field_for_root_delegated_source_native_acceptance_not_direct_human_fact_approval",
        "legacy_human_approval_semantics_invalid",
    )
    _require(manifest.get("human_direct_fact_approval") is False, "direct_human_fact_approval_promoted")
    _require(manifest.get("review_kind") == "root_formal_source_native_acceptance", "formal_review_kind_changed")
    _require(manifest.get("source_authority_status") == "NOT_VERIFIED", "source_authority_promoted")
    _require(manifest.get("factual_authority_verified") is False, "factual_authority_promoted")
    for clock in ("source_known_as_of", "official_known_as_of", "publication_at", "valid_from", "valid_to"):
        _require(clock in manifest and manifest.get(clock) is None, f"manifest_clock_not_null:{clock}")

    for name, pin in _mapping(manifest.get("artifacts")).items():
        _require(isinstance(pin, Mapping), f"manifest_artifact_pin_invalid:{name}")
        _verify_pin(pin, str(name))
    for name, pin in _mapping(manifest.get("components")).items():
        _require(isinstance(pin, Mapping), f"manifest_component_pin_invalid:{name}")
        _verify_pin(pin, f"component:{name}")

    config = _read_json(_pin_from(manifest, "producer_config"))
    _require(config.get("queries") == manifest.get("queries"), "manifest_query_config_mismatch")
    _require(config.get("components") == manifest.get("components"), "manifest_components_config_mismatch")
    _require(config.get("entrypoint_pin") == manifest.get("entrypoint"), "manifest_entrypoint_pin_mismatch")
    _require(config.get("reviewed_source_profiles"), "native_config_source_profile_missing")
    source_input_pin = _mapping(manifest["artifacts"].get("source_input"))
    source_profile_pin = _mapping(manifest["artifacts"].get("source_profile"))
    review_bundle_pin = _mapping(manifest["artifacts"].get("review_bundle"))
    review_snapshot_pin = _mapping(manifest["artifacts"].get("review_evidence_snapshot"))
    _require(config.get("input_path") == source_input_pin.get("path"), "native_config_source_input_path_mismatch")
    _require(config.get("review_bundle") == review_bundle_pin.get("path"), "native_config_review_bundle_path_mismatch")
    _require(config.get("review_evidence_snapshot_path") == review_snapshot_pin.get("path"), "native_config_review_snapshot_path_mismatch")
    _require(config.get("review_evidence_snapshot_sha256") == review_snapshot_pin.get("sha256"), "native_config_review_snapshot_hash_mismatch")
    profiles = config.get("reviewed_source_profiles") or []
    _require(len(profiles) == 1 and profiles[0].get("path") == source_profile_pin.get("path") and profiles[0].get("sha256") == source_profile_pin.get("sha256"), "native_config_source_profile_pin_mismatch")

    source_canonical = _read_json(_pin_from(manifest, "source_canonical"))
    native_canonical = _read_json(_pin_from(manifest, "native_actual_canonical"))
    _require(source_canonical == native_canonical, "source_and_native_canonical_mismatch")
    source_acceptance = _read_json(_pin_from(manifest, "source_acceptance"))
    _require(str(source_acceptance.get("status", "")).startswith("ACCEPTED_ONE_BOUNDED_SIGNED_ALLOWANCE"), "source_acceptance_status_invalid")
    _require(source_acceptance.get("native_accepted") is False and source_acceptance.get("chat_accepted") is False, "source_acceptance_scope_promoted")
    native_acceptance = _read_json(_pin_from(manifest, "formal_source_native_acceptance"))
    _require(native_acceptance.get("status") == "ACCEPTED_ONE_GENUINE_RAW_MATERIALS_ALLOWANCE_POINT_LOOKUP", "native_acceptance_status_invalid")
    _require(native_acceptance.get("accepted_unit_count") == 1 and native_acceptance.get("current_chat_accepted") is False, "native_acceptance_scope_invalid")
    _require(native_acceptance.get("database_used") is False and native_acceptance.get("live_applied") is False, "native_acceptance_write_scope_invalid")
    _require(native_acceptance.get("source_authority_status") == "NOT_VERIFIED" and native_acceptance.get("factual_authority_verified") is False, "native_acceptance_authority_promoted")
    _require(native_acceptance.get("complete_source_coverage") is False, "native_acceptance_coverage_promoted")
    for acceptance_key, artifact_key in (
        ("actual_receipt", "native_actual_receipt"),
        ("actual_canonical", "native_actual_canonical"),
        ("independent_controls", "actual_independent_controls"),
        ("source_acceptance", "source_acceptance"),
        ("freeze", "native_freeze_manifest"),
        ("gate", "native_cli_gate"),
    ):
        accepted_pin = _mapping(native_acceptance.get(acceptance_key))
        manifest_pin = _mapping(manifest["artifacts"].get(artifact_key))
        _require(accepted_pin.get("sha256") == manifest_pin.get("sha256"), f"formal_acceptance_artifact_binding_mismatch:{acceptance_key}")

    source_projection = _mapping(source_acceptance.get("source_projection"))
    selected_contract = _expected_record(manifest)
    _require(source_projection.get("record_id") == manifest["selected_record_ids"][0], "source_acceptance_record_binding_mismatch")
    _require(source_projection.get("asset_id") == selected_contract.get("asset_id"), "source_acceptance_asset_binding_mismatch")
    _require(source_projection.get("source_value") == selected_contract.get("amount_value"), "source_acceptance_amount_binding_mismatch")
    _require(source_projection.get("observed_as_of") == selected_contract.get("as_of"), "source_acceptance_point_binding_mismatch")

    native_output = _read_json(_pin_from(manifest, "native_actual_answers"))
    projection = validate_native_output(manifest, source_canonical, native_output, native_canonical)
    return CandidatePacket(
        manifest_path=manifest_file.resolve(),
        manifest=manifest,
        source_canonical=source_canonical,
        native_canonical=native_canonical,
        source_acceptance=source_acceptance,
        native_acceptance=native_acceptance,
        native_output=native_output,
        projection=projection,
    )


@lru_cache(maxsize=4)
def _cached_packet(path_text: str) -> CandidatePacket:
    return load_candidate_packet(path_text)


def load_packet_for_rule(rule: Mapping[str, Any]) -> CandidatePacket:
    """Load the exact data-only packet named by the candidate registry rule."""
    path_text = _text(rule.get("manifest_path"))
    expected_manifest_sha = _text(rule.get("sha256")).lower()
    _require(path_text and re.fullmatch(r"[0-9a-f]{64}", expected_manifest_sha), "chat_manifest_rule_pin_invalid")
    path = Path(path_text)
    _require(path.is_file() and _sha256(path) == expected_manifest_sha, "chat_manifest_rule_hash_mismatch")
    packet = _cached_packet(str(path))
    _require(packet.manifest.get("ticker") == rule.get("ticker"), "chat_manifest_partition_mismatch")
    _require(tuple(packet.manifest.get("business_codes") or ()) == tuple(rule.get("business_codes") or ()), "chat_manifest_business_code_mismatch")
    _require(packet.manifest.get("candidate_status") == "DATA_ONLY_PENDING_ROOT_CURRENT_CHAT_REVIEW_INACTIVE", "chat_manifest_status_promoted")
    return packet


def validate_exact_caller_question(
    packet: CandidatePacket,
    *,
    text: str,
    entities: tuple[str, ...] = (),
    operation: str = "lookup",
    fetch_all: bool = False,
    knowledge_as_of: str | None = None,
    period_from: Any = None,
    period_to: Any = None,
    requested_scope: str | None = "consolidated",
    qualitative_concept: str | None = "g2_cn06_asset_allowance",
) -> None:
    """Validate caller intent before any Native template substitution."""
    query = _expected_query(packet.manifest)
    _require(text == query.get("text"), "caller_text_not_exact_accepted_question")
    _require(tuple(str(value).upper() for value in entities if value) == ("MSN",), "caller_entity_scope_mismatch")
    _require(operation == "lookup" and fetch_all is False, "caller_operation_or_population_mismatch")
    _require(knowledge_as_of in (None, ""), "caller_knowledge_cutoff_unsupported")
    _require(period_from in (None, "") and period_to in (None, ""), "caller_period_range_unsupported")
    _require(requested_scope == "consolidated", "caller_reporting_scope_mismatch")
    _require(qualitative_concept == "g2_cn06_asset_allowance", "caller_concept_mismatch")
    caller = dict(query)
    caller["text"] = text
    validate_caller_query(packet.manifest, caller, packet.source_canonical)


def _review_snapshot_values(value: Any, *, path: str = "$") -> tuple[Any, tuple[str, ...]]:
    """Replace only the review timestamp values, retaining exact object shape."""
    if isinstance(value, Mapping):
        normalized: dict[str, Any] = {}
        snapshots: list[str] = []
        for key, item in value.items():
            if key == "review_snapshot_as_of":
                raw = _text(item)
                try:
                    parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                except ValueError as exc:
                    raise ContractError(f"review_snapshot_invalid:{path}") from exc
                _require(parsed.tzinfo is not None, f"review_snapshot_timezone_missing:{path}")
                snapshots.append(raw)
                normalized[key] = "<current-reviewed-snapshot>"
            else:
                child, found = _review_snapshot_values(item, path=f"{path}.{key}")
                normalized[key] = child
                snapshots.extend(found)
        return normalized, tuple(snapshots)
    if isinstance(value, list):
        normalized_list = []
        snapshots: list[str] = []
        for index, item in enumerate(value):
            child, found = _review_snapshot_values(item, path=f"{path}[{index}]")
            normalized_list.append(child)
            snapshots.extend(found)
        return normalized_list, tuple(snapshots)
    if isinstance(value, tuple):
        child, snapshots = _review_snapshot_values(list(value), path=path)
        return tuple(child), snapshots
    return value, ()


def validate_worker_native_answer(
    packet: CandidatePacket,
    source_canonical: Mapping[str, Any],
    native_answer: Mapping[str, Any],
) -> tuple[dict[str, Any], str]:
    """Require a worker answer to equal the pinned Native projection.

    The only dynamic value accepted is the review snapshot timestamp at the
    same pinned fields. Source facts, claims, text, citations and coordinates
    remain exact.
    """
    _require(source_canonical == packet.source_canonical, "worker_source_canonical_changed")
    pinned_projection = validate_native_output(
        packet.manifest, packet.source_canonical, packet.native_output,
        packet.native_canonical,
    )
    query_name = _text(_expected_query(packet.manifest).get("name"))
    expected_answer = _actual_answer(packet.native_output, query_name)
    actual_normalized, actual_snapshots = _review_snapshot_values(native_answer)
    expected_normalized, expected_snapshots = _review_snapshot_values(expected_answer)
    _require(actual_normalized == expected_normalized, "worker_native_answer_differs_from_pinned_projection")
    _require(actual_snapshots and len(actual_snapshots) == len(expected_snapshots), "worker_review_snapshot_fields_changed")
    _require(len(set(actual_snapshots)) == 1, "worker_review_snapshot_values_inconsistent")
    return pinned_projection, actual_snapshots[0]


def _chat_evidence_id(record_id: str, source_evidence_id: str) -> str:
    return "g2-balance-" + hashlib.sha256(f"{record_id}\0{source_evidence_id}".encode("utf-8")).hexdigest()


def bind_worker_answer_for_chat(
    packet: CandidatePacket,
    *,
    native_answer: Mapping[str, Any],
    manifest_filename: str,
    manifest_sha256: str,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    """Build the one CN06 Chat claim and six source-scoped receipts."""
    projection, review_snapshot = validate_worker_native_answer(
        packet, packet.source_canonical, native_answer,
    )
    expected_answer = _actual_answer(
        packet.native_output, _text(_expected_query(packet.manifest).get("name")),
    )
    expected_claim = expected_answer["claims"][0]
    record_id = _text(projection.get("record_id"))
    source_evidence_ids = _as_string_list(projection.get("evidence_ids"), "projection.evidence_ids")
    active_ids = {source_id: _chat_evidence_id(record_id, source_id) for source_id in source_evidence_ids}
    claim = copy.deepcopy(dict(native_answer["claims"][0]))
    for field in ("evidence_ids",):
        values = claim.get(field)
        _require(isinstance(values, list) and set(values) == set(source_evidence_ids), f"worker_claim_{field}_invalid")
        claim[field] = [active_ids[str(value)] for value in values]
    amounts = claim.get("amounts")
    _require(isinstance(amounts, list) and len(amounts) == 1 and isinstance(amounts[0], dict), "worker_claim_amount_shape_invalid")
    amount_evidence = amounts[0].get("evidence_ids")
    _require(isinstance(amount_evidence, list) and set(amount_evidence) == set(projection["amount"]["evidence_ids"]), "worker_claim_amount_evidence_invalid")
    amounts[0]["evidence_ids"] = [active_ids[str(value)] for value in amount_evidence]
    field_evidence = projection.get("field_evidence")
    _require(isinstance(field_evidence, Mapping) and field_evidence, "source_field_evidence_missing")
    active_field_evidence = {
        str(path): [active_ids[str(value)] for value in values]
        for path, values in field_evidence.items()
    }
    query = _expected_query(packet.manifest)
    claim.update({
        "concept_id": "g2_cn06_asset_allowance",
        "scope": projection.get("reporting_scope"),
        "ticker": packet.manifest.get("ticker"),
        "g2_test_snapshot": True,
        "test_business_code": "CN06",
        "ui_partition_ticker": packet.manifest.get("ticker"),
        "native_source_ticker": packet.manifest.get("native_ticker"),
        "test_manifest_sha256": str(manifest_sha256).lower(),
        "test_source_document_id": projection.get("document_id"),
        "test_source_version_id": projection.get("source_version_id"),
        "claim_scope": record_id,
        "g2_cn06_source_field_evidence": active_field_evidence,
        "g2_cn06_native_answer_text": str(expected_answer.get("text") or ""),
        "g2_cn06_asset_allowance_binding": {
            "schema": "g2-cn06-asset-allowance-chat-binding/1",
            "manifest_filename": str(manifest_filename),
            "manifest_sha256": str(manifest_sha256).lower(),
            "canonical_sha256": packet.manifest["artifacts"]["source_canonical"]["sha256"],
            "native_actual_answers_sha256": packet.manifest["artifacts"]["native_actual_answers"]["sha256"],
            "record_id": record_id,
            "review_snapshot_as_of": review_snapshot,
            "source_evidence_ids": source_evidence_ids,
            "field_evidence": {str(path): list(values) for path, values in field_evidence.items()},
            "source_projection": projection,
        },
    })
    expected_order = [projection["primary_citation_evidence_id"]] + [
        value for value in source_evidence_ids if value != projection["primary_citation_evidence_id"]
    ]
    raw_receipts = native_answer.get("evidence")
    _require(isinstance(raw_receipts, list) and [item.get("evidence_id") for item in raw_receipts] == expected_order, "worker_receipt_order_invalid")
    receipts: list[dict[str, Any]] = []
    for raw_receipt in raw_receipts:
        source_id = _text(raw_receipt.get("evidence_id"))
        metadata = copy.deepcopy(dict(raw_receipt.get("metadata") or {}))
        metadata.update({
            "g2_test_snapshot": True,
            "test_business_code": "CN06",
            "ui_partition_ticker": packet.manifest.get("ticker"),
            "native_source_ticker": packet.manifest.get("native_ticker"),
            "test_manifest_sha256": str(manifest_sha256).lower(),
            "canonical_record_id": record_id,
            "source_document_id": projection.get("document_id"),
            "source_version_id": projection.get("source_version_id"),
            "source_evidence_id": source_id,
            "source_chunk_id": projection["evidence_coordinates"][source_id]["source_chunk_id"],
            "source_observed_as_of": projection.get("observed_as_of"),
            "source_time_basis": "point_observation",
            "source_known_as_of": None,
            "source_publication_at": None,
            "source_valid_from": None,
            "source_valid_to": None,
            "coverage_status": "partial",
            "complete_source_coverage": False,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "scope": projection.get("reporting_scope"),
            "ticker": packet.manifest.get("ticker"),
            "review_snapshot_as_of": review_snapshot,
            "g2_source_scoped_evidence_id": active_ids[source_id],
        })
        receipts.append({
            "evidence_id": active_ids[source_id],
            "source_type": "reviewed_canonical_evidence",
            "source_ref": str(raw_receipt.get("source_ref") or ""),
            "claim_scope": record_id,
            "metadata": metadata,
        })
    answer = {
        "claim": claim,
        "receipts": receipts,
        "source_projection": projection,
        "native_answer_text": str(expected_answer.get("text") or ""),
    }
    return claim, receipts, answer


def validate_chat_claim_and_receipts(
    claim: Mapping[str, Any],
    receipts: tuple[Any, ...],
    *,
    rule: Mapping[str, Any],
    manifest_filename: str,
    expected_answer_text: str | None = None,
    expected_obligation_id: str | None = None,
) -> bool:
    """Recompute the complete accepted Chat DTO after execution ID remaps.

    The accepted Native answer supplies the closed claim and metadata shapes.
    Chat may add only its declared binding annotations, a verified obligation
    marker, the runtime review timestamp, and the execution namespace chain.
    """
    try:
        packet = load_packet_for_rule(rule)
        projection = project_source_record(packet.manifest, packet.source_canonical)
        query_name = _text(_expected_query(packet.manifest).get("name"))
        native_answer = _actual_answer(packet.native_output, query_name)
        expected_claim, expected_receipts, _ = bind_worker_answer_for_chat(
            packet,
            native_answer=native_answer,
            manifest_filename=manifest_filename,
            manifest_sha256=str(rule.get("sha256") or "").lower(),
        )
        binding = _mapping(claim.get("g2_cn06_asset_allowance_binding"))
        snapshot = _text(binding.get("review_snapshot_as_of"))
        try:
            parsed_snapshot = datetime.fromisoformat(snapshot.replace("Z", "+00:00"))
        except ValueError:
            return False
        if parsed_snapshot.tzinfo is None:
            return False
        if (
            claim.get("g2_test_snapshot") is not True
            or claim.get("g2_cn06_native_answer_text") != native_answer.get("text")
            or claim.get("verification_status") not in (None, "verified")
            or (expected_answer_text is not None and expected_answer_text != native_answer.get("text"))
        ):
            return False

        active_by_source: dict[str, str] = {}
        common_steps: tuple[str, ...] | None = None
        expected_receipts_by_source = {
            _text(_mapping(item.get("metadata")).get("source_evidence_id")): item
            for item in expected_receipts
            if isinstance(item, Mapping)
        }
        if set(expected_receipts_by_source) != set(projection.get("evidence_ids") or ()):
            return False
        if [
            _text(_mapping(getattr(receipt, "metadata", None)).get("source_evidence_id"))
            for receipt in receipts
        ] != [
            _text(_mapping(item.get("metadata")).get("source_evidence_id"))
            for item in expected_receipts
        ]:
            return False
        for receipt in receipts:
            metadata = receipt.metadata if isinstance(getattr(receipt, "metadata", None), Mapping) else {}
            source_id = _text(metadata.get("source_evidence_id"))
            if source_id in active_by_source or source_id not in expected_receipts_by_source:
                return False
            active_by_source[source_id] = str(receipt.evidence_id)
            expected_source_scoped_id = _chat_evidence_id(str(projection["record_id"]), source_id)
            prior_steps = metadata.get("g2_execution_step_ids")
            one_step_present = "g2_execution_step_id" in metadata
            steps_present = "g2_execution_step_ids" in metadata
            if steps_present != one_step_present:
                return False
            if not steps_present:
                prior_steps = ()
            if not isinstance(prior_steps, (list, tuple)) or len(prior_steps) > 2:
                return False
            if prior_steps and (
                not all(isinstance(step_id, str) and step_id for step_id in prior_steps)
                or metadata.get("g2_execution_step_id") != prior_steps[-1]
            ):
                return False
            if not prior_steps and one_step_present:
                return False
            normalized_steps = tuple(prior_steps)
            if common_steps is None:
                common_steps = normalized_steps
            elif common_steps != normalized_steps:
                return False
            # This checks only namespace consistency across citations. It does
            # not make a step ID a source-authority or execution-plan grant.
            expected_id = expected_source_scoped_id
            for step_id in prior_steps:
                expected_id = "execution:" + hashlib.sha256(f"{step_id}|{expected_id}".encode("utf-8")).hexdigest()[:40]
            expected_receipt = expected_receipts_by_source[source_id]
            if (
                receipt.evidence_id != expected_id
                or receipt.source_type != expected_receipt.get("source_type")
                or receipt.claim_scope != expected_receipt.get("claim_scope")
                or str(receipt.source_ref or "") != str(expected_receipt.get("source_ref") or "")
            ):
                return False
            expected_metadata = _mapping(expected_receipt.get("metadata"))
            step_metadata = {"g2_execution_step_ids", "g2_execution_step_id"}
            actual_without_steps = {key: copy.deepcopy(value) for key, value in metadata.items() if key not in step_metadata}
            expected_without_steps = copy.deepcopy(dict(expected_metadata))
            actual_normalized, actual_snapshots = _review_snapshot_values(actual_without_steps)
            expected_normalized, expected_snapshots = _review_snapshot_values(expected_without_steps)
            expected_metadata_keys = set(expected_metadata)
            expected_keys = expected_metadata_keys | (step_metadata if prior_steps else set())
            if (
                set(metadata) != expected_keys
                or actual_normalized != expected_normalized
                or len(actual_snapshots) != len(expected_snapshots)
                or not actual_snapshots
                or set(actual_snapshots) != {snapshot}
            ):
                return False
        source_ids = set(projection.get("evidence_ids") or ())
        if set(active_by_source) != source_ids or len(receipts) != 6:
            return False

        expected_claim = copy.deepcopy(dict(expected_claim))
        expected_active = {
            _chat_evidence_id(str(projection["record_id"]), source_id): active_id
            for source_id, active_id in active_by_source.items()
        }
        expected_claim["evidence_ids"] = [expected_active[str(value)] for value in expected_claim["evidence_ids"]]
        expected_claim["amounts"][0]["evidence_ids"] = [
            expected_active[str(value)] for value in expected_claim["amounts"][0]["evidence_ids"]
        ]
        expected_claim["g2_cn06_source_field_evidence"] = {
            str(path): [expected_active[str(active_id)] for active_id in values]
            for path, values in expected_claim["g2_cn06_source_field_evidence"].items()
        }
        if expected_obligation_id is not None:
            expected_claim["obligation_id"] = expected_obligation_id
        elif "obligation_id" in claim:
            obligation_id = claim.get("obligation_id")
            if not isinstance(obligation_id, str) or not obligation_id:
                return False
            expected_claim["obligation_id"] = obligation_id
        if "verification_status" in claim:
            if claim.get("verification_status") not in (None, "verified"):
                return False
            expected_claim["verification_status"] = claim.get("verification_status")
        actual_normalized, actual_snapshots = _review_snapshot_values(copy.deepcopy(dict(claim)))
        expected_normalized, expected_snapshots = _review_snapshot_values(expected_claim)
        if (
            set(claim) != set(expected_claim)
            or actual_normalized != expected_normalized
            or len(actual_snapshots) != len(expected_snapshots)
            or not actual_snapshots
            or set(actual_snapshots) != {snapshot}
        ):
            return False
        return True
    except (ContractError, KeyError, TypeError, ValueError):
        return False
