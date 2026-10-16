"""Isolated Chat contract for one Root-accepted CN02 source/native unit.

The module is candidate-only. It verifies pinned Source and Native artifacts,
rejects requests outside the exact MSN/State Treasury/non-current point query,
and projects only the accepted child component and its seven original cites.
It does not activate a manifest or write to product storage.
"""

from __future__ import annotations

from dataclasses import dataclass
from collections import Counter
from datetime import date, datetime
import copy
import hashlib
import json
from pathlib import Path
import re
import unicodedata
from typing import Any, Mapping, Sequence


class ContractError(ValueError):
    """Raised when the caller, source projection, or answer exceeds CN02 scope."""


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
_NULL_CLOCKS = ("known_at", "publication_at", "valid_from", "valid_to")
_FORBIDDEN_MARKERS = {
    "currentness": (
        "currently", "latest", "most recent", "to date", "as of today",
        "today", "right now", "hien tai", "hien nay", "moi nhat", "den nay", "cap nhat",
    ),
    "cash_or_settlement": (
        "cash flow", "cash received", "cash paid", "settlement", "settled", "refund",
        "repaid", "payment", "dong tien", "da thu", "da tra", "hoan tien", "thanh toan",
        "thu hoi", "cash", "paid", "recovered",
    ),
    "population": (
        "all", "every", "entire", "full population", "complete population", "tat ca", "toan bo", "liet ke",
    ),
    "comparison_or_period": (
        "compare", "compared with", "versus", "so voi", "comparison", "during the year", "trong ky",
        "cash flow", "period flow", "period movement",
    ),
    "knowledge_cutoff": (
        "known by", "known as of", "knowledge cutoff", "as known on", "da biet den ngay", "tinh den ngay",
    ),
}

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
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise ContractError(f"artifact_unreadable:{path.name}") from exc


def _verify_pin(pin: Mapping[str, Any], label: str) -> Path:
    raw_path, expected = pin.get("path"), pin.get("sha256")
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


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _fold(value: Any) -> str:
    raw = unicodedata.normalize("NFKD", _text(value).replace("Đ", "D").replace("đ", "d"))
    ascii_text = raw.encode("ascii", "ignore").decode("ascii").casefold()
    return " ".join(re.findall(r"[a-z0-9]+", ascii_text))


def _has_phrase(text: str, phrase: Any) -> bool:
    target = _fold(phrase)
    return bool(target and f" {target} " in f" {text} ")


_ALLOWED_QUESTION_FILLER = frozenset({
    "co", "duoc", "theo", "bao", "cao", "tai", "chinh", "trong", "cua", "nam",
    "la", "o", "ngay", "neu", "xin", "vui", "long", "giup", "toi", "hoi", "vay",
    "please", "could", "you", "tell", "me", "what", "how", "much", "is", "was",
    "are", "does", "do", "in", "the", "for", "of", "from", "at", "on", "as",
    "according", "to", "annual", "report", "financial", "statements", "consolidated",
})


def _sequence_count(tokens: Sequence[str], sequence: Sequence[str]) -> int:
    if not sequence or len(sequence) > len(tokens):
        return 0
    width = len(sequence)
    return sum(tuple(tokens[index:index + width]) == tuple(sequence) for index in range(len(tokens) - width + 1))


def _nonoverlapping_phrase_count(tokens: Sequence[str], phrases: Sequence[Sequence[str]]) -> int:
    ordered = sorted((tuple(phrase) for phrase in phrases if phrase), key=lambda phrase: -len(phrase))
    count = 0
    index = 0
    while index < len(tokens):
        match = next(
            (phrase for phrase in ordered if tuple(tokens[index:index + len(phrase)]) == phrase),
            None,
        )
        if match is None:
            index += 1
        else:
            count += 1
            index += len(match)
    return count


def _remove_token_sequences(tokens: list[str], sequences: Sequence[Sequence[str]]) -> list[str]:
    current = list(tokens)
    ordered = sorted({tuple(item) for item in sequences if item}, key=lambda item: (-len(item), item))
    for sequence in ordered:
        out: list[str] = []
        index = 0
        while index < len(current):
            if tuple(current[index:index + len(sequence)]) == sequence:
                index += len(sequence)
            else:
                out.append(current[index])
                index += 1
        current = out
    return current


def _scope_selector_sequences(contract: Mapping[str, Any], template_text: str, ticker: str | None) -> list[tuple[str, ...]]:
    """Build selector phrases only from the pinned source/query profile."""
    sequences: list[tuple[str, ...]] = []
    template_words = _fold(template_text).split()
    reporter_words = _fold(contract.get("reporting_entity_name")).split()
    if reporter_words:
        sequences.append(tuple(reporter_words))
        # A short reporter alias is accepted only when it appears in the
        # pinned Native question as a contiguous source-name span.
        aliases = [
            tuple(reporter_words[start:end])
            for start in range(len(reporter_words))
            for end in range(start + 2, len(reporter_words) + 1)
            if _sequence_count(template_words, reporter_words[start:end])
        ]
        if aliases:
            max_width = max(len(alias) for alias in aliases)
            sequences.extend(alias for alias in aliases if len(alias) == max_width)
    counterparty_words = tuple(_fold(contract.get("counterparty_name")).split())
    if counterparty_words:
        sequences.append(counterparty_words)
    ticker_words = _fold(ticker).split()
    if ticker_words:
        sequences.append(tuple(ticker_words))
    sequences.extend((
        ("khoan", "phai", "thu"), ("phai", "thu"),
        ("other", "receivable"), ("other", "receivables"), ("receivable",), ("receivables",),
        ("long", "term"), ("longterm",), ("dai", "han"), ("non", "current"), ("noncurrent",),
        ("balance",), ("so", "du"),
    ))
    expected_year = _text(contract.get("as_of"))[:4]
    if expected_year:
        sequences.append((expected_year,))
    for match in re.finditer(r"(?i)(?:thuyết\s+minh|note)\s+\d+(?:\s*\([a-z]\))?", template_text):
        note_words = tuple(_fold(match.group(0)).split())
        if note_words:
            sequences.append(note_words)
    return sequences


def _scope_residual_tokens(query_text: str, contract: Mapping[str, Any], template_text: str, ticker: str | None) -> list[str]:
    # Dates have already been validated against the single locked point. Remove
    # only their textual representation, leaving any other numbers visible.
    without_dates = re.sub(
        r"(?<!\d)(?:\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{4}-\d{2}-\d{2})(?!\d)",
        " ", query_text,
    )
    tokens = _fold(without_dates).split()
    return _remove_token_sequences(tokens, _scope_selector_sequences(contract, template_text, ticker))


def _validate_single_request_residue(
    query_text: str, manifest: Mapping[str, Any], contract: Mapping[str, Any],
) -> None:
    """Require the caller text to reduce to one source-bound point question.

    The accepted query supplies the source selector vocabulary; a small
    language-neutral filler grammar permits ordinary question wording. Any
    unconsumed term, second answer phrase, new party, metric, or clause is
    rejected regardless of letter case.
    """
    template_text = _text(_query(manifest).get("text"))
    folded = _fold(query_text)
    tokens = folded.split()
    if _sequence_count(tokens, ("state", "treasury")) != 1:
        raise ContractError("caller_single_party_cardinality_invalid")
    if _sequence_count(tokens, ("bao", "nhieu")) + _sequence_count(tokens, ("how", "much")) != 1:
        raise ContractError("caller_single_answer_intent_invalid")
    measure_count = _nonoverlapping_phrase_count(tokens, (
        ("khoan", "phai", "thu"), ("phai", "thu"),
        ("other", "receivables"), ("other", "receivable"),
        ("receivables",), ("receivable",),
    ))
    if measure_count != 1:
        raise ContractError("caller_single_measure_cardinality_invalid")
    maturity_count = _nonoverlapping_phrase_count(tokens, (
        ("long", "term"), ("longterm",), ("dai", "han"),
        ("non", "current"), ("noncurrent",),
    ))
    if maturity_count != 1:
        raise ContractError("caller_single_maturity_cardinality_invalid")

    ticker = _text(manifest.get("ticker"))
    actual = _scope_residual_tokens(query_text, contract, template_text, ticker)
    template = _scope_residual_tokens(template_text, contract, template_text, ticker)
    allowed = Counter(template)
    for word in _ALLOWED_QUESTION_FILLER:
        allowed[word] = max(allowed[word], 1)
    # ``bao`` also starts the Vietnamese reporting phrase ``báo cáo``; the
    # answer-intent cardinality above still limits ``bao nhiêu`` to one.
    allowed["bao"] = max(allowed["bao"], 2)
    excess = Counter(actual) - allowed
    if excess:
        raise ContractError("caller_unconsumed_single_request_terms:" + ",".join(sorted(excess)))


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


def _string_list(value: Any, label: str) -> list[str]:
    _require(isinstance(value, list) and all(isinstance(item, str) and item for item in value), f"string_list_invalid:{label}")
    return list(value)


def _find_by_id(items: Any, object_id: str, label: str) -> Mapping[str, Any]:
    _require(isinstance(items, list), f"canonical_{label}_not_list")
    matches = [item for item in items if isinstance(item, Mapping) and item.get("id") == object_id]
    _require(len(matches) == 1, f"canonical_{label}_id_not_unique:{object_id}")
    return matches[0]


def _field_refs(record: Mapping[str, Any], field_path: str) -> list[str]:
    field_evidence = _mapping(record.get("field_evidence"))
    refs = field_evidence.get(field_path)
    _require(isinstance(refs, list) and refs, f"field_evidence_missing:{field_path}")
    _require(all(isinstance(item, str) and item for item in refs), f"field_evidence_invalid:{field_path}")
    return list(refs)


def _query(manifest: Mapping[str, Any]) -> Mapping[str, Any]:
    queries = manifest.get("queries")
    _require(isinstance(queries, list) and len(queries) == 1 and isinstance(queries[0], Mapping), "manifest_query_cardinality_invalid")
    return queries[0]


def _contract(manifest: Mapping[str, Any]) -> Mapping[str, Any]:
    value = _mapping(manifest.get("selected_balance_contract"))
    _require(value, "manifest_selected_balance_contract_missing")
    for key, expected in (
        ("business_code", "CN02"),
        ("record_type", "balance"),
        ("balance_type", "other_receivable"),
        ("maturity_bucket", "non_current"),
        ("counterparty_scope", "named_entity"),
        ("counterparty_identity_scope", "source_scoped_only"),
        ("reporting_scope", "consolidated"),
        ("as_of", "2025-12-31"),
        ("source_observed_as_of", "2025-12-31"),
        ("source_known_as_of", None),
        ("source_publication_at", None),
        ("valid_from", None),
        ("valid_to", None),
        ("coverage_status", "partial"),
        ("complete_source_coverage", False),
        ("source_authority_status", "NOT_VERIFIED"),
        ("factual_authority_verified", False),
    ):
        _require(key in value and value.get(key) == expected, f"manifest_contract_mismatch:{key}")
    for key in (
        "reporting_entity_id", "reporting_entity_name", "counterparty_id", "counterparty_name",
        "source_document_id", "source_version_id", "source_sha256", "amount_raw", "amount_value",
        "unit", "unit_multiplier", "parent_component_id", "primary_citation_evidence_id",
    ):
        _require(isinstance(value.get(key), str) and value.get(key), f"manifest_contract_field_missing:{key}")
    maturity_refs = value.get("maturity_evidence_ids")
    _require(isinstance(maturity_refs, list) and len(maturity_refs) == 2 and all(isinstance(item, str) and item for item in maturity_refs), "manifest_contract_field_missing:maturity_evidence_ids")
    _require(value.get("cited_evidence_ids") and len(value["cited_evidence_ids"]) == 7, "manifest_citations_invalid")
    return value


def validate_caller_query(
    manifest: Mapping[str, Any], query: Mapping[str, Any], canonical: Mapping[str, Any] | None = None,
) -> None:
    """Require the exact accepted MSN/State Treasury/long-term/point request."""
    expected = _query(manifest)
    contract = _contract(manifest)
    _require(isinstance(query, Mapping), "caller_query_not_object")
    _require(set(query) == set(expected), "caller_query_keyset_mismatch")
    _require(dict(query) == dict(expected), "caller_query_differs_from_manifest")
    for key in ("ticker", "document_id", "business_code", "record_type", "predicate", "direction", "subject_name", "counterparty_name", "balance_type", "as_of", "operation", "fetch_all", "unit", "role_requirements", "text"):
        _require(key in query, f"caller_query_field_missing:{key}")
        _require(query.get(key) == expected.get(key), f"caller_query_field_mismatch:{key}")
    _require(query.get("ticker") == manifest.get("ticker") == "MSN", "caller_msn_ticker_required")
    _require(query.get("business_code") == "CN02", "caller_business_code_mismatch")
    _require(query.get("record_type") == "balance" and query.get("balance_type") == "other_receivable", "caller_balance_type_mismatch")
    _require(query.get("operation") == "lookup" and query.get("fetch_all") is False, "caller_operation_or_population_mismatch")
    _require(query.get("as_of") == contract.get("as_of"), "caller_point_date_mismatch")
    _require(query.get("document_id") == contract.get("source_document_id"), "caller_document_mismatch")
    _require(query.get("counterparty_name") == contract.get("counterparty_name"), "caller_counterparty_mismatch")
    _require(query.get("subject_name") == contract.get("reporting_entity_name"), "caller_reporter_mismatch")

    raw_text = query.get("text")
    _require(isinstance(raw_text, str) and raw_text.strip(), "caller_query_text_missing")
    folded = _fold(raw_text)
    dates = _point_dates(raw_text)
    _require(bool(dates) and dates == [contract["as_of"]], "caller_text_point_date_mismatch")
    _require(_has_phrase(folded, "State Treasury"), "caller_text_counterparty_not_named")
    _require(_has_phrase(folded, "dài hạn"), "caller_text_noncurrent_scope_not_named")
    _require(_has_phrase(folded, "Masan Group"), "caller_text_reporter_not_named")
    for category, markers in _FORBIDDEN_MARKERS.items():
        _require(not any(_has_phrase(folded, marker) for marker in markers), f"caller_out_of_scope:{category}")
    _validate_single_request_residue(raw_text, manifest, contract)

    if canonical is not None:
        doc_id = _text(contract.get("source_document_id"))
        selected_ids = set(manifest.get("selected_record_ids") or [])
        allowed_entities = {contract.get("reporting_entity_id"), contract.get("counterparty_id")}
        for entity in canonical.get("entities", []) or []:
            if not isinstance(entity, Mapping) or entity.get("id") in allowed_entities:
                continue
            if doc_id in (entity.get("source_document_ids") or []):
                foreign_name = entity.get("name_raw") or entity.get("name")
                _require(not _has_phrase(folded, foreign_name), "caller_other_source_entity_named")
        _require(selected_ids == { _text(contract.get("record_id")) }, "caller_selected_record_contract_invalid")


def project_source_record(manifest: Mapping[str, Any], canonical: Mapping[str, Any]) -> dict[str, Any]:
    """Validate the exact accepted canonical child, parent link, identities and seven leaves."""
    pinned = _read_json(_pin_from(manifest, "source_actual_canonical"))
    _require(canonical == pinned, "source_canonical_differs_from_pinned_artifact")
    query = _query(manifest)
    contract = _contract(manifest)
    record_ids = manifest.get("selected_record_ids")
    _require(isinstance(record_ids, list) and len(record_ids) == 1, "manifest_selected_record_invalid")
    record_id = _text(record_ids[0])
    _require(record_id and contract.get("record_id") == record_id, "manifest_record_contract_mismatch")

    balances = canonical.get("balances")
    _require(isinstance(balances, list), "canonical_balances_not_list")
    record = _find_by_id(balances, record_id, "balance")
    _require(record.get("record_type") == "balance" and record.get("balance_type") == "other_receivable", "source_record_type_mismatch")
    _require("CN02" in (record.get("related_predicate_codes") or []), "source_cn02_code_missing")
    _require(record.get("maturity_bucket") == "non_current", "source_maturity_not_noncurrent")
    _require(record.get("as_of") == contract.get("as_of") == query.get("as_of"), "source_point_date_mismatch")
    _require(record.get("reporting_scope") == "consolidated", "source_reporting_scope_mismatch")
    _require(record.get("direction_status") == "accounting_role_only", "source_direction_inferred")
    _require(record.get("counterparty_scope") == "named_entity", "source_counterparty_scope_mismatch")
    _require(record.get("counterparty_id") == contract.get("counterparty_id"), "source_counterparty_id_mismatch")
    _require(record.get("query_join_eligibility") == "eligible_named_entity", "source_join_eligibility_mismatch")
    _require(record.get("component_of_ids") == [contract.get("parent_component_id")], "source_parent_component_link_mismatch")
    _require(record.get("reporting_entity_id") == contract.get("reporting_entity_id"), "source_reporter_id_mismatch")

    parent_id = _text(contract.get("parent_component_id"))
    parent = _find_by_id(balances, parent_id, "parent_balance")
    _require(parent_id != record_id and parent_id not in record_ids, "source_parent_selected_as_answer")
    _require(parent.get("balance_type") == "other_receivable" and parent.get("counterparty_scope") == "unnamed_group", "source_parent_context_invalid")
    _require(parent.get("amounts", [{}])[0].get("raw_value") == _mapping(contract.get("parent_component_nonanswer")).get("raw_value"), "source_parent_link_amount_context_mismatch")

    amounts = record.get("amounts")
    _require(isinstance(amounts, list) and len(amounts) == 1 and isinstance(amounts[0], Mapping), "source_amount_cardinality_invalid")
    amount = amounts[0]
    for key in ("raw_value", "value", "currency", "unit", "unit_multiplier", "period", "period_raw", "period_source", "value_semantics", "sign_status", "aggregation_role", "component_of_ids", "row_path", "measurement_basis"):
        _require(key in contract.get("amount_projection", {}) and amount.get(key) == contract["amount_projection"].get(key), f"source_amount_projection_mismatch:{key}")
    _require(amount.get("raw_value") == contract.get("amount_raw") and amount.get("value") == contract.get("amount_value"), "source_amount_value_mismatch")
    _require(amount.get("unit") == contract.get("unit") and amount.get("unit_multiplier") == contract.get("unit_multiplier"), "source_amount_unit_mismatch")

    temporal = _mapping(record.get("temporal"))
    _require(temporal.get("observed_as_of") == contract.get("source_observed_as_of"), "source_observed_as_of_mismatch")
    for key in _NULL_CLOCKS:
        _require(key in temporal and temporal.get(key) is None, f"source_clock_not_null:{key}")
    _require(temporal.get("validity_status") == "point_observation", "source_validity_status_mismatch")

    documents = canonical.get("documents")
    _require(isinstance(documents, list) and len(documents) == 1, "canonical_document_cardinality_invalid")
    document = _find_by_id(documents, _text(contract.get("source_document_id")), "document")
    _require(document.get("source_sha256") == contract.get("source_sha256"), "source_pdf_hash_mismatch")
    _require(document.get("source_version_id") == contract.get("source_version_id"), "source_version_mismatch")
    _require(document.get("ticker") == manifest.get("ticker") == "MSN", "source_document_ticker_mismatch")
    _require(document.get("reporting_entity_id") == contract.get("reporting_entity_id") and document.get("reporting_scope") == "consolidated", "source_document_reporter_mismatch")
    _require(document.get("period_end") == contract.get("as_of"), "source_document_period_mismatch")
    doc_temporal = _mapping(document.get("temporal"))
    for key in _NULL_CLOCKS:
        _require(key in doc_temporal and doc_temporal.get(key) is None, f"source_document_clock_not_null:{key}")
    source_meta = _mapping(document.get("source_metadata"))
    _require("known_as_of_raw" in source_meta and source_meta.get("known_as_of_raw") is None, "source_known_as_of_raw_not_null")
    _require("official_published_at_raw" in source_meta and source_meta.get("official_published_at_raw") is None, "source_publication_raw_not_null")

    entities = canonical.get("entities")
    reporter = _find_by_id(entities, _text(contract.get("reporting_entity_id")), "reporter")
    counterparty = _find_by_id(entities, _text(contract.get("counterparty_id")), "counterparty")
    _require(reporter.get("entity_kind") == "reporting_group" and reporter.get("name_raw") == contract.get("reporting_entity_name"), "source_reporter_identity_mismatch")
    _require(counterparty.get("entity_kind") == "organization" and counterparty.get("name_raw") == contract.get("counterparty_name"), "source_counterparty_identity_mismatch")
    _require(bool(counterparty.get("source_scoped_key")), "source_counterparty_scope_key_missing")
    _require(counterparty.get("source_document_ids") == [contract.get("source_document_id")], "source_counterparty_document_scope_mismatch")
    _require(reporter.get("source_document_ids") == [contract.get("source_document_id")], "source_reporter_document_scope_mismatch")

    expected_ids = _string_list(contract.get("cited_evidence_ids"), "contract.cited_evidence_ids")
    evidence_ids = _string_list(record.get("evidence_ids"), "record.evidence_ids")
    _require(len(expected_ids) == 7 and len(set(expected_ids)) == 7, "source_expected_evidence_set_invalid")
    _require(len(evidence_ids) == 7 and set(evidence_ids) == set(expected_ids), "source_evidence_set_mismatch")
    field_map = _mapping(record.get("field_evidence"))
    _require(field_map == contract.get("field_evidence"), "source_field_evidence_projection_mismatch")
    evidence_rows: dict[str, Mapping[str, Any]] = {}
    for evidence_id in expected_ids:
        evidence = _find_by_id(canonical.get("evidences"), evidence_id, "evidence")
        _require(evidence.get("source_document_id") == contract.get("source_document_id"), f"evidence_document_mismatch:{evidence_id}")
        _require(evidence.get("physical_page_start") == evidence.get("physical_page_end"), f"evidence_page_range_invalid:{evidence_id}")
        _require(evidence.get("page_number_scheme") == "pdf_physical_1_based", f"evidence_page_scheme_invalid:{evidence_id}")
        _require(evidence.get("source_locator_raw") == evidence.get("source_chunk_id"), f"evidence_locator_mismatch:{evidence_id}")
        evidence_rows[evidence_id] = evidence
    for path, refs in field_map.items():
        _require(isinstance(refs, list) and refs and all(ref in evidence_rows for ref in refs), f"source_field_evidence_unresolved:{path}")

    expected_leaf_paths = (
        "as_of", "balance_type", "component_of_ids", "counterparty_id", "counterparty_scope",
        "maturity_bucket", "reporting_entity_id", "temporal.observed_as_of", "amounts[0].period",
        "amounts[0].raw_value", "amounts[0].value", "amounts[0].unit", "amounts[0].unit_multiplier",
        "amounts[0].currency", "qualifiers.counterparty_scope",
    )
    for path in expected_leaf_paths:
        _field_refs(record, path)
    _require(_field_refs(record, "counterparty_id") == [contract["primary_citation_evidence_id"]], "source_counterparty_leaf_not_bound_to_component_footnote")
    _require(_field_refs(record, "amounts[0].raw_value") == [contract["primary_citation_evidence_id"]], "source_amount_leaf_not_bound_to_component_footnote")
    _require(_field_refs(record, "amounts[0].value") == _field_refs(record, "amounts[0].raw_value"), "source_normalized_amount_leaf_mismatch")
    _require(_field_refs(record, "maturity_bucket") == contract["maturity_evidence_ids"], "source_maturity_leaf_binding_mismatch")
    _require(_field_refs(record, "as_of") == _field_refs(record, "temporal.observed_as_of"), "source_point_leaf_binding_mismatch")

    primary = _text(contract.get("primary_citation_evidence_id"))
    primary_row = evidence_rows[primary]
    _require(contract.get("counterparty_name") in _text(primary_row.get("excerpt_raw")), "source_primary_component_party_missing")
    _require(contract.get("amount_raw") in _text(primary_row.get("excerpt_raw")), "source_primary_component_amount_missing")
    _require("long-term receivables" in _text(primary_row.get("excerpt_raw")), "source_primary_component_maturity_missing")
    _require("netted off" in _text(primary_row.get("excerpt_raw")), "source_component_limitation_context_missing")
    _require("31/12/2025" in " ".join(_text(evidence_rows[item].get("excerpt_raw")) for item in _field_refs(record, "as_of")), "source_point_date_evidence_missing")
    _require("VND Million" in " ".join(_text(evidence_rows[item].get("excerpt_raw")) for item in _field_refs(record, "amounts[0].unit")), "source_unit_evidence_missing")

    projection = {
        "record_id": record_id,
        "business_code": "CN02",
        "record_type": record.get("record_type"),
        "balance_type": record.get("balance_type"),
        "maturity_bucket": record.get("maturity_bucket"),
        "direction": query.get("direction"),
        "direction_status": record.get("direction_status"),
        "reporting_entity_id": reporter.get("id"),
        "reporting_entity_name": reporter.get("name_raw"),
        "reporting_scope": record.get("reporting_scope"),
        "counterparty_id": counterparty.get("id"),
        "counterparty_name": counterparty.get("name_raw"),
        "counterparty_identity_scope": "source_scoped_only",
        "counterparty_scope": record.get("counterparty_scope"),
        "query_join_eligibility": record.get("query_join_eligibility"),
        "component_of_ids": list(record.get("component_of_ids") or []),
        "parent_component_id": parent_id,
        "parent_component_selection": "link_only_not_answered",
        "amount": dict(amount),
        "as_of": record.get("as_of"),
        "source_observed_as_of": temporal.get("observed_as_of"),
        "source_known_as_of": temporal.get("known_at"),
        "source_publication_at": temporal.get("publication_at"),
        "valid_from": temporal.get("valid_from"),
        "valid_to": temporal.get("valid_to"),
        "temporal": dict(temporal),
        "source_document_id": document.get("id"),
        "source_version_id": document.get("source_version_id"),
        "source_sha256": document.get("source_sha256"),
        "source_chunk_ids": list(claim_source_chunks(record, evidence_rows)),
        "coverage_status": "partial",
        "complete_source_coverage": False,
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "evidence_ids": evidence_ids,
        "primary_citation_evidence_id": primary,
        "field_evidence": {key: list(value) for key, value in field_map.items()},
        "evidence_coordinates": {key: {field: evidence_rows[key].get(field) for field in _COORDINATE_KEYS} for key in expected_ids},
    }
    return projection


def claim_source_chunks(record: Mapping[str, Any], evidence_rows: Mapping[str, Mapping[str, Any]]) -> tuple[str, ...]:
    chunks: list[str] = []
    for evidence_id in record.get("evidence_ids", []) or []:
        chunk_id = _text(evidence_rows[evidence_id].get("source_chunk_id"))
        if chunk_id and chunk_id not in chunks:
            chunks.append(chunk_id)
    return tuple(chunks)


def _entry(output: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    entry = _mapping(_mapping(output.get("answers")).get(key))
    _require(entry, "native_answer_entry_missing")
    return entry


def _answer(output: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    answer = _entry(output, key).get("answer")
    _require(isinstance(answer, Mapping), "native_answer_missing")
    return answer


def _validate_claim(projection: Mapping[str, Any], claim: Mapping[str, Any]) -> None:
    expected = {
        "business_code": "CN02",
        "record_type": "balance",
        "balance_type": "other_receivable",
        "canonical_record_id": projection.get("record_id"),
        "maturity_bucket": "non_current",
        "object_id": projection.get("counterparty_id"),
        "object_name": projection.get("counterparty_name"),
        "reporting_entity_id": projection.get("reporting_entity_id"),
        "reporting_scope": "consolidated",
        "subject_id": projection.get("reporting_entity_id"),
        "subject_name": projection.get("reporting_entity_name"),
        "counterparty_id": projection.get("counterparty_id"),
        "counterparty_name": projection.get("counterparty_name"),
        "counterparty_scope": "named_entity",
        "direction": "forward",
        "direction_status": "accounting_role_only",
        "as_of": projection.get("as_of"),
        "as_of_precision": "day",
        "observed_as_of": projection.get("source_observed_as_of"),
        "source_observed_as_of": projection.get("source_observed_as_of"),
        "source_time_basis": "point_observation",
        "source_known_as_of": None,
        "source_publication_at": None,
        "valid_from": None,
        "valid_to": None,
        "coverage_status": "partial",
        "complete_source_coverage": False,
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "source_document_id": projection.get("source_document_id"),
        "source_version_id": projection.get("source_version_id"),
        "source_scope_mode": "cn02_public_named_noncurrent_point_balance",
        "component_of_ids": projection.get("component_of_ids"),
    }
    for field, value in expected.items():
        _require(field in claim and claim.get(field) == value, f"native_claim_projection_mismatch:{field}")
    _require(claim.get("temporal") == projection.get("temporal"), "native_claim_temporal_projection_mismatch")
    _require(claim.get("qualifiers") == {"aggregation_role": "component", "counterparty_scope": "named_entity", "maturity_bucket": "non_current"}, "native_claim_qualifiers_mismatch")
    _require(claim.get("participants") == [], "native_claim_added_participants")
    _require(claim.get("source_chunk_ids") == list(projection.get("source_chunk_ids") or ()), "native_claim_source_chunks_mismatch")
    _require(claim.get("scope_limitation") and "cash receipt" in claim["scope_limitation"] and "complete statement coverage" in claim["scope_limitation"], "native_claim_scope_limitation_missing")

    amounts = claim.get("amounts")
    _require(isinstance(amounts, list) and len(amounts) == 1 and isinstance(amounts[0], Mapping), "native_claim_amount_cardinality_invalid")
    expected_amount = projection.get("amount")
    for key in ("aggregation_role", "column_label_raw", "column_path", "component_of_ids", "currency", "evidence_ids", "measure_type", "measurement_basis", "numeric_normalization", "period", "period_raw", "period_source", "raw_status", "raw_value", "row_path", "scale_status", "sign_status", "unit", "unit_multiplier", "value", "value_semantics", "value_status"):
        _require(key in amounts[0] and amounts[0].get(key) == expected_amount.get(key), f"native_claim_amount_projection_mismatch:{key}")
    for key in ("evidence_ids", "source_lineage_evidence_ids"):
        refs = _string_list(claim.get(key), f"claim.{key}")
        _require(len(refs) == 7 and len(set(refs)) == 7 and set(refs) == set(projection["evidence_ids"]), f"native_claim_{key}_mismatch")
    amount_refs = _string_list(amounts[0].get("evidence_ids"), "claim.amount.evidence_ids")
    _require(set(amount_refs) == set(expected_amount.get("evidence_ids") or []) and len(amount_refs) == len(set(amount_refs)), "native_claim_amount_evidence_mismatch")


def _validate_citations(projection: Mapping[str, Any], answer: Mapping[str, Any]) -> None:
    receipts = answer.get("evidence")
    evidence_ids = list(projection.get("evidence_ids") or [])
    _require(isinstance(receipts, list) and len(receipts) == 7, "native_receipt_cardinality_invalid")
    actual_ids = [item.get("evidence_id") for item in receipts if isinstance(item, Mapping)]
    _require(actual_ids == evidence_ids, "native_receipt_id_order_mismatch")
    primary = _text(projection.get("primary_citation_evidence_id"))
    for citation in receipts:
        _require(isinstance(citation, Mapping), "native_receipt_not_object")
        evidence_id = _text(citation.get("evidence_id"))
        metadata = _mapping(citation.get("metadata"))
        coordinates = projection["evidence_coordinates"][evidence_id]
        for key in _COORDINATE_KEYS:
            _require(key in metadata and metadata.get(key) == coordinates.get(key), f"native_receipt_coordinate_mismatch:{evidence_id}:{key}")
        for key, value in (
            ("source_version_id", projection.get("source_version_id")),
            ("source_time_basis", "point_observation"),
            ("source_observed_as_of", projection.get("source_observed_as_of")),
            ("source_authority_status", "NOT_VERIFIED"),
            ("factual_authority_verified", False),
            ("coverage_status", "partial"),
            ("complete_source_coverage", False),
        ):
            _require(metadata.get(key) == value, f"native_receipt_metadata_mismatch:{evidence_id}:{key}")
        for key in ("source_known_as_of", "source_publication_at", "source_valid_from", "source_valid_to"):
            _require(key in metadata and metadata.get(key) is None, f"native_receipt_clock_mismatch:{evidence_id}:{key}")
        expected_role = "primary_source_row" if evidence_id == primary else "supporting_source_context"
        _require(metadata.get("citation_role") == expected_role, f"native_receipt_citation_role_mismatch:{evidence_id}")


def validate_native_output(
    manifest: Mapping[str, Any], source_canonical: Mapping[str, Any], native_output: Mapping[str, Any],
    native_canonical: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    pinned = _read_json(_pin_from(manifest, "native_actual_answers"))
    _require(native_output == pinned, "native_output_differs_from_pinned_actual_answers")
    _require(native_output.get("status") == "PASS" and native_output.get("database_used") is False, "native_output_status_or_database_invalid")
    _require(native_output.get("coverage_status") == "partial" and native_output.get("complete_source_coverage") is False, "native_output_coverage_mismatch")
    _require(native_output.get("source_authority_status") == "NOT_VERIFIED" and native_output.get("factual_authority_verified") is False, "native_output_authority_mismatch")
    _require(native_output.get("source_time_basis") == "point_observation", "native_output_time_basis_mismatch")
    for key in ("source_known_as_of", "source_publication_at"):
        _require(key in native_output and native_output.get(key) is None, f"native_output_clock_mismatch:{key}")
    contract = _contract(manifest)
    selected_ids = manifest.get("selected_record_ids")
    _require(native_output.get("canonical_record_ids") == selected_ids, "native_output_record_ids_mismatch")
    _require(native_output.get("query_result_ids") == [], "native_output_unreviewed_query_result_ids")
    _require(native_output.get("source_observed_as_of") == contract.get("as_of"), "native_output_observed_date_mismatch")
    _require(source_canonical == _read_json(_pin_from(manifest, "source_actual_canonical")), "source_canonical_differs_from_pinned_artifact")
    if native_canonical is not None:
        _require(native_canonical == source_canonical, "native_canonical_differs_from_source")

    projection = project_source_record(manifest, source_canonical)
    query = _query(manifest)
    answer_key = _text(manifest.get("native_actual_answer_key"))
    entry = _entry(native_output, answer_key)
    _require(entry.get("query") == query, "native_output_query_binding_mismatch")
    _require(entry.get("canonical_record_ids") == selected_ids and entry.get("query_result_ids") == [], "native_output_entry_record_binding_mismatch")
    answer = _answer(native_output, answer_key)
    _require(answer.get("state") == "partial", "native_answer_not_partial")
    _require(answer.get("text") == _text(answer.get("text")) and answer.get("text"), "native_answer_text_missing")
    routing = _mapping(answer.get("routing_metadata"))
    _require(routing.get("canonical_record_ids") == selected_ids, "native_answer_routing_record_mismatch")
    _require(routing.get("coverage_status") == "partial", "native_answer_routing_coverage_mismatch")
    _require(routing.get("source_authority_status") == "NOT_VERIFIED", "native_answer_routing_authority_mismatch")
    for key in ("source_known_as_of", "source_publication_at", "source_valid_from", "source_valid_to"):
        _require(key in routing and routing.get(key) is None, f"native_answer_routing_clock_mismatch:{key}")
    claims = answer.get("claims")
    _require(isinstance(claims, list) and len(claims) == 1 and isinstance(claims[0], Mapping), "native_answer_claim_cardinality_invalid")
    _validate_claim(projection, claims[0])
    _validate_citations(projection, answer)
    _require(_text(projection["amount"].get("raw_value")) in answer["text"], "native_answer_text_amount_missing")
    _require(_text(projection.get("as_of")) in answer["text"], "native_answer_text_point_missing")
    _require(_text(projection.get("counterparty_name")) in answer["text"], "native_answer_text_counterparty_missing")
    return projection


def _review_snapshot_normalize(value: Any, *, path: str = "$") -> tuple[Any, tuple[str, ...]]:
    if isinstance(value, Mapping):
        normalized: dict[str, Any] = {}
        snapshots: list[str] = []
        for key, child in value.items():
            if key == "review_snapshot_as_of":
                raw = _text(child)
                try:
                    parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                except ValueError as exc:
                    raise ContractError(f"review_snapshot_invalid:{path}.{key}") from exc
                _require(parsed.tzinfo is not None, f"review_snapshot_timezone_missing:{path}.{key}")
                normalized[key] = "<dynamic-reviewed-snapshot>"
                snapshots.append(raw)
            else:
                normalized[key], found = _review_snapshot_normalize(child, path=f"{path}.{key}")
                snapshots.extend(found)
        return normalized, tuple(snapshots)
    if isinstance(value, list):
        items = []
        snapshots: list[str] = []
        for index, child in enumerate(value):
            normalized, found = _review_snapshot_normalize(child, path=f"{path}[{index}]")
            items.append(normalized)
            snapshots.extend(found)
        return items, tuple(snapshots)
    if isinstance(value, tuple):
        normalized, snapshots = _review_snapshot_normalize(list(value), path=path)
        return tuple(normalized), snapshots
    return value, ()


def validate_worker_native_answer(
    packet: CandidatePacket, source_canonical: Mapping[str, Any], native_answer: Mapping[str, Any],
) -> tuple[dict[str, Any], str]:
    """Require the worker's pre-Chat answer to equal pinned Native, except for review time."""
    _require(source_canonical == packet.source_canonical, "worker_source_canonical_changed")
    projection = validate_native_output(packet.manifest, packet.source_canonical, packet.native_output, packet.native_canonical)
    expected = _answer(packet.native_output, _text(packet.manifest.get("native_actual_answer_key")))
    actual_normalized, actual_snapshots = _review_snapshot_normalize(native_answer)
    expected_normalized, expected_snapshots = _review_snapshot_normalize(expected)
    _require(actual_normalized == expected_normalized, "worker_native_answer_differs_from_pinned_projection")
    _require(actual_snapshots and len(actual_snapshots) == len(expected_snapshots), "worker_review_snapshot_fields_changed")
    _require(len(set(actual_snapshots)) == 1, "worker_review_snapshot_values_inconsistent")
    return projection, actual_snapshots[0]


def _chat_evidence_id(record_id: str, source_evidence_id: str) -> str:
    return "g2-balance-" + hashlib.sha256(f"{record_id}\0{source_evidence_id}".encode("utf-8")).hexdigest()


def bind_worker_answer_for_chat(
    packet: CandidatePacket, *, native_answer: Mapping[str, Any], manifest_filename: str, manifest_sha256: str,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    """Project the accepted Native answer into the existing Chat claim/citation DTO."""
    projection, review_snapshot = validate_worker_native_answer(packet, packet.source_canonical, native_answer)
    expected_answer = _answer(packet.native_output, _text(packet.manifest.get("native_actual_answer_key")))
    record_id = _text(projection.get("record_id"))
    source_ids = list(projection.get("evidence_ids") or [])
    active_ids = {source_id: _chat_evidence_id(record_id, source_id) for source_id in source_ids}
    claim = copy.deepcopy(dict(native_answer["claims"][0]))
    for field in ("evidence_ids", "source_lineage_evidence_ids"):
        raw = claim.get(field)
        _require(isinstance(raw, list) and len(raw) == 7 and set(raw) == set(source_ids), f"worker_claim_{field}_invalid")
        claim[field] = [active_ids[str(value)] for value in raw]
    amounts = claim.get("amounts")
    _require(isinstance(amounts, list) and len(amounts) == 1 and isinstance(amounts[0], dict), "worker_claim_amount_shape_invalid")
    raw_amount_ids = amounts[0].get("evidence_ids")
    expected_amount_ids = projection["amount"].get("evidence_ids") or []
    _require(isinstance(raw_amount_ids, list) and set(raw_amount_ids) == set(expected_amount_ids), "worker_amount_evidence_invalid")
    amounts[0]["evidence_ids"] = [active_ids[str(value)] for value in raw_amount_ids]
    active_field_evidence = {
        str(path): [active_ids[str(value)] for value in refs]
        for path, refs in projection.get("field_evidence", {}).items()
    }
    manifest_hash = str(manifest_sha256).lower()
    claim.update({
        "concept_id": "g2_cn02_state_treasury_receivable",
        "scope": "consolidated",
        "ticker": packet.manifest.get("ticker"),
        "g2_test_snapshot": True,
        "test_business_code": "CN02",
        "ui_partition_ticker": packet.manifest.get("ticker"),
        "native_source_ticker": packet.manifest.get("native_ticker"),
        "test_manifest_sha256": manifest_hash,
        "test_source_document_id": projection.get("source_document_id"),
        "test_source_version_id": projection.get("source_version_id"),
        "claim_scope": record_id,
        "g2_cn02_source_field_evidence": active_field_evidence,
        "g2_cn02_native_answer_text": str(expected_answer.get("text") or ""),
        "g2_cn02_state_treasury_binding": {
            "schema": "g2-cn02-state-treasury-chat-binding/1",
            "manifest_filename": str(manifest_filename),
            "manifest_sha256": manifest_hash,
            "canonical_sha256": packet.manifest["artifacts"]["source_actual_canonical"]["sha256"],
            "native_actual_answers_sha256": packet.manifest["artifacts"]["native_actual_answers"]["sha256"],
            "record_id": record_id,
            "review_snapshot_as_of": review_snapshot,
            "source_evidence_ids": source_ids,
            "field_evidence": {str(path): list(refs) for path, refs in projection["field_evidence"].items()},
            "source_projection": projection,
        },
    })
    expected_receipts = list(expected_answer.get("evidence") or [])
    _require(len(expected_receipts) == 7, "worker_native_citation_cardinality_invalid")
    _require([item.get("evidence_id") for item in native_answer.get("evidence", [])] == [item.get("evidence_id") for item in expected_receipts], "worker_native_citation_order_invalid")
    receipts: list[dict[str, Any]] = []
    for native_receipt in native_answer["evidence"]:
        source_id = _text(native_receipt.get("evidence_id"))
        metadata = copy.deepcopy(dict(native_receipt.get("metadata") or {}))
        coordinates = projection["evidence_coordinates"][source_id]
        metadata.update({
            "g2_test_snapshot": True,
            "test_business_code": "CN02",
            "ui_partition_ticker": packet.manifest.get("ticker"),
            "native_source_ticker": packet.manifest.get("native_ticker"),
            "test_manifest_sha256": manifest_hash,
            "canonical_record_id": record_id,
            "source_document_id": projection.get("source_document_id"),
            "source_version_id": projection.get("source_version_id"),
            "source_evidence_id": source_id,
            "source_chunk_id": coordinates["source_chunk_id"],
            "source_observed_as_of": projection.get("source_observed_as_of"),
            "source_time_basis": "point_observation",
            "source_known_as_of": None,
            "source_publication_at": None,
            "source_valid_from": None,
            "source_valid_to": None,
            "coverage_status": "partial",
            "complete_source_coverage": False,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "scope": "consolidated",
            "ticker": packet.manifest.get("ticker"),
            "review_snapshot_as_of": review_snapshot,
            "g2_source_scoped_evidence_id": active_ids[source_id],
        })
        receipts.append({
            "evidence_id": active_ids[source_id],
            "source_type": "reviewed_canonical_evidence",
            "source_ref": str(native_receipt.get("source_ref") or ""),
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


def load_candidate_packet(manifest_path: str | Path) -> CandidatePacket:
    """Load and verify only the exact accepted CN02 Source/Native packet."""
    manifest_file = Path(manifest_path)
    manifest = _read_json(manifest_file)
    _require(manifest.get("schema") == "g2-temporary-chat-source-manifest/v1", "manifest_schema_invalid")
    _require(manifest.get("candidate_status") == "DATA_ONLY_PENDING_ROOT_CURRENT_CHAT_REVIEW_INACTIVE", "manifest_candidate_status_invalid")
    _require(manifest.get("current_chat_accepted") is False and manifest.get("registry_approved") is False and manifest.get("staging_authorized") is False, "manifest_is_not_inactive")
    _require(manifest.get("business_codes") == ["CN02"] and manifest.get("ticker") == "MSN", "manifest_scope_invalid")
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
    _require(config.get("input_path") == _mapping(manifest["artifacts"].get("source_input")).get("path"), "native_config_input_path_mismatch")
    _require(config.get("review_bundle") == _mapping(manifest["artifacts"].get("review_bundle")).get("path"), "native_config_review_bundle_path_mismatch")
    _require(config.get("review_evidence_snapshot_path") == _mapping(manifest["artifacts"].get("review_evidence_snapshot")).get("path"), "native_config_review_snapshot_path_mismatch")
    profiles = config.get("reviewed_source_profiles") or []
    source_profile = _mapping(manifest["artifacts"].get("source_profile"))
    _require(len(profiles) == 1 and profiles[0].get("path") == source_profile.get("path") and profiles[0].get("sha256") == source_profile.get("sha256"), "native_config_source_profile_pin_mismatch")

    source_canonical = _read_json(_pin_from(manifest, "source_actual_canonical"))
    native_canonical = _read_json(_pin_from(manifest, "native_actual_canonical"))
    _require(source_canonical == native_canonical, "source_and_native_canonical_mismatch")
    source_acceptance = _read_json(_pin_from(manifest, "source_acceptance"))
    _require(str(source_acceptance.get("status", "")).startswith("ACCEPTED_ONE_SOURCE_COMPONENT_AND_NONANSWER_PARENT"), "source_acceptance_status_invalid")
    _require(source_acceptance.get("native_executed") is False and source_acceptance.get("current_chat_units_added") == 0, "source_acceptance_scope_promoted")
    native_acceptance = _read_json(_pin_from(manifest, "formal_source_native_acceptance"))
    _require(native_acceptance.get("status") == manifest.get("formal_acceptance_status") == "ACCEPTED_ONE_GENUINE_NONCURRENT_OTHER_RECEIVABLE_POINT_LOOKUP", "native_acceptance_status_invalid")
    _require(native_acceptance.get("accepted_unit_count") == 1 and native_acceptance.get("current_chat_accepted") is False, "native_acceptance_scope_invalid")
    _require(native_acceptance.get("database_used") is False and native_acceptance.get("live_applied") is False, "native_acceptance_write_scope_invalid")
    _require(native_acceptance.get("human_direct_fact_approval") is False, "native_acceptance_human_authority_promoted")
    _require(native_acceptance.get("source_authority_status") == "NOT_VERIFIED" and native_acceptance.get("factual_authority_verified") is False, "native_acceptance_authority_promoted")
    _require(native_acceptance.get("complete_source_coverage") is False, "native_acceptance_coverage_promoted")
    for acceptance_key, artifact_key in (
        ("actual_receipt", "native_actual_receipt"),
        ("actual_canonical", "native_actual_canonical"),
        ("independent_semantic_controls", "actual_independent_controls"),
        ("source_acceptance", "source_acceptance"),
        ("freeze", "native_freeze_manifest"),
        ("native_cli_gate", "native_cli_gate"),
    ):
        accepted_pin = _mapping(native_acceptance.get(acceptance_key))
        manifest_pin = _mapping(manifest["artifacts"].get(artifact_key))
        _require(accepted_pin.get("sha256") == manifest_pin.get("sha256"), f"formal_acceptance_artifact_binding_mismatch:{acceptance_key}")

    native_output = _read_json(_pin_from(manifest, "native_actual_answers"))
    projection = validate_native_output(manifest, source_canonical, native_output, native_canonical)
    query = _query(manifest)
    validate_caller_query(manifest, query, source_canonical)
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


def load_packet_for_rule(rule: Mapping[str, Any]) -> CandidatePacket:
    """Load the packet only when registry pins both manifest and chat contract."""
    manifest_path = _text(rule.get("manifest_path"))
    manifest_hash = _text(rule.get("sha256")).lower()
    _require(manifest_path and re.fullmatch(r"[0-9a-f]{64}", manifest_hash), "registry_manifest_pin_invalid")
    contract_hash = _text(rule.get("chat_contract_sha256")).lower()
    _require(re.fullmatch(r"[0-9a-f]{64}", contract_hash) is not None, "registry_chat_contract_pin_invalid")
    _require(_sha256(Path(__file__)) == contract_hash, "registry_chat_contract_hash_mismatch")
    path = Path(manifest_path)
    _require(path.is_file() and _sha256(path) == manifest_hash, "registry_manifest_hash_mismatch")
    _require(rule.get("business_codes") == ("CN02",) or rule.get("business_codes") == ["CN02"], "registry_business_code_mismatch")
    _require(rule.get("unit_key") == "cn02_msn_state_treasury_noncurrent_point_01", "registry_unit_key_mismatch")
    _require(rule.get("g2_cn02_state_treasury_chat") is True, "registry_chat_rule_missing")
    return load_candidate_packet(path)


def validate_original_request_scope(packet: CandidatePacket, *, query_text: str, ticker: str | None) -> None:
    """Validate the caller's original intent before any pinned-query substitution."""
    contract = _contract(packet.manifest)
    _require(ticker == packet.manifest.get("ticker") == "MSN", "caller_original_msn_ticker_required")
    _require(isinstance(query_text, str) and query_text.strip(), "caller_original_question_missing")
    folded = _fold(query_text)
    dates = _point_dates(query_text)
    _require(bool(dates) and dates == [contract["as_of"]], "caller_original_point_date_mismatch")
    _require(_has_phrase(folded, contract.get("counterparty_name")), "caller_original_party_mismatch")
    long_term_markers = ("dai han", "long term", "longterm", "non current", "noncurrent")
    _require(any(_has_phrase(folded, marker) for marker in long_term_markers), "caller_original_maturity_not_noncurrent")
    receivable_markers = ("khoan phai thu", "other receivable", "receivable")
    _require(any(_has_phrase(folded, marker) for marker in receivable_markers), "caller_original_measure_not_receivable")
    _require(_has_phrase(folded, "Masan Group") or _has_phrase(folded, "MSN"), "caller_original_reporter_not_named")
    for category, markers in _FORBIDDEN_MARKERS.items():
        _require(not any(_has_phrase(folded, marker) for marker in markers), f"caller_original_out_of_scope:{category}")
    _validate_single_request_residue(query_text, packet.manifest, contract)
    # A scoped ``non-current`` selector is allowed; a standalone currentness
    # request is not. Strip that exact maturity phrase before checking current.
    without_noncurrent = folded.replace("non current", " ").replace("noncurrent", " ")
    _require(not _has_phrase(without_noncurrent, "current"), "caller_original_currentness_request")
    explicit_tickers = set(re.findall(r"(?<![A-Za-z0-9])[A-Z][A-Z0-9]{1,5}(?![A-Za-z0-9])", query_text))
    unrelated_tickers = explicit_tickers - {"MSN", "BCTC", "VND", "CN02"}
    _require(not unrelated_tickers, "caller_original_competing_ticker")
    # The source packet provides only one counterparty for this unit. Any
    # other source-mentioned identity or title-case named party is outside it.
    for entity in packet.source_canonical.get("entities", []) or []:
        if not isinstance(entity, Mapping):
            continue
        if entity.get("id") in {contract.get("reporting_entity_id"), contract.get("counterparty_id")}:
            continue
        name = entity.get("name_raw") or entity.get("name")
        if name:
            _require(not _has_phrase(folded, name), "caller_original_competing_party")


def validate_exact_caller_question(packet: CandidatePacket, *, query_text: str, ticker: str | None) -> None:
    """Backward-compatible name for the original-request scope guard."""
    validate_original_request_scope(packet, query_text=query_text, ticker=ticker)


def validate_chat_claim_and_receipts(
    claim: Mapping[str, Any],
    receipts: Sequence[Any],
    *,
    rule: Mapping[str, Any],
    manifest_filename: str,
    expected_obligation_id: str | None = None,
) -> bool:
    """Close the final Chat DTO against the accepted Native packet.

    Only the normal execution namespace remap, one obligation marker, and the
    worker's verified marker may be added after ``bind_worker_answer_for_chat``.
    Source and Native facts, answer text, citation metadata, and field links
    remain exact projections of their pinned inputs.
    """
    try:
        packet = load_packet_for_rule(rule)
        projection = project_source_record(packet.manifest, packet.source_canonical)
        answer_key = _text(packet.manifest.get("native_actual_answer_key"))
        native_answer = _answer(packet.native_output, answer_key)
        expected_claim, expected_receipts, _ = bind_worker_answer_for_chat(
            packet,
            native_answer=native_answer,
            manifest_filename=manifest_filename,
            manifest_sha256=str(rule.get("sha256") or "").lower(),
        )
        binding = _mapping(claim.get("g2_cn02_state_treasury_binding"))
        snapshot = _text(binding.get("review_snapshot_as_of"))
        parsed_snapshot = datetime.fromisoformat(snapshot.replace("Z", "+00:00"))
        _require(parsed_snapshot.tzinfo is not None, "chat_review_snapshot_timezone_missing")
        _require(claim.get("g2_test_snapshot") is True, "chat_test_snapshot_missing")
        _require(claim.get("g2_cn02_native_answer_text") == native_answer.get("text"), "chat_native_answer_text_mismatch")

        expected_by_source = {
            _text(_mapping(item.get("metadata")).get("source_evidence_id")): item
            for item in expected_receipts
            if isinstance(item, Mapping)
        }
        source_order = list(projection.get("evidence_ids") or ())
        if set(expected_by_source) != set(source_order) or len(receipts) != len(source_order):
            return False
        actual_source_order = [
            _text(_mapping(getattr(item, "metadata", None)).get("source_evidence_id"))
            for item in receipts
        ]
        if actual_source_order != source_order:
            return False

        active_by_source: dict[str, str] = {}
        common_steps: tuple[str, ...] | None = None
        for receipt in receipts:
            metadata = _mapping(getattr(receipt, "metadata", None))
            source_id = _text(metadata.get("source_evidence_id"))
            if source_id in active_by_source or source_id not in expected_by_source:
                return False
            active_by_source[source_id] = str(getattr(receipt, "evidence_id", ""))
            source_scoped_id = _chat_evidence_id(str(projection.get("record_id")), source_id)

            steps_present = "g2_execution_step_ids" in metadata
            last_step_present = "g2_execution_step_id" in metadata
            if steps_present != last_step_present:
                return False
            steps = metadata.get("g2_execution_step_ids") if steps_present else ()
            if not isinstance(steps, (list, tuple)) or len(steps) > 2:
                return False
            if steps and (
                not all(isinstance(step, str) and step for step in steps)
                or metadata.get("g2_execution_step_id") != steps[-1]
            ):
                return False
            normalized_steps = tuple(steps)
            if common_steps is None:
                common_steps = normalized_steps
            elif common_steps != normalized_steps:
                return False
            expected_id = source_scoped_id
            for step in normalized_steps:
                expected_id = "execution:" + hashlib.sha256(f"{step}|{expected_id}".encode("utf-8")).hexdigest()[:40]
            expected_receipt = expected_by_source[source_id]
            if (
                getattr(receipt, "evidence_id", None) != expected_id
                or getattr(receipt, "source_type", None) != expected_receipt.get("source_type")
                or getattr(receipt, "claim_scope", None) != expected_receipt.get("claim_scope")
                or str(getattr(receipt, "source_ref", "") or "") != str(expected_receipt.get("source_ref") or "")
            ):
                return False
            expected_metadata = copy.deepcopy(dict(_mapping(expected_receipt.get("metadata"))))
            step_fields = {"g2_execution_step_ids", "g2_execution_step_id"}
            actual_without_steps = {key: copy.deepcopy(value) for key, value in metadata.items() if key not in step_fields}
            normalized_actual, actual_snapshots = _review_snapshot_normalize(actual_without_steps)
            normalized_expected, expected_snapshots = _review_snapshot_normalize(expected_metadata)
            expected_keys = set(expected_metadata) | (step_fields if normalized_steps else set())
            if (
                set(metadata) != expected_keys
                or normalized_actual != normalized_expected
                or len(actual_snapshots) != len(expected_snapshots)
                or not actual_snapshots
                or set(actual_snapshots) != {snapshot}
            ):
                return False

        if set(active_by_source) != set(source_order):
            return False
        expected_claim = copy.deepcopy(dict(expected_claim))
        active_by_source_scoped = {
            _chat_evidence_id(str(projection.get("record_id")), source_id): active_id
            for source_id, active_id in active_by_source.items()
        }
        for field in ("evidence_ids", "source_lineage_evidence_ids"):
            expected_claim[field] = [active_by_source_scoped[str(item)] for item in expected_claim[field]]
        expected_claim["amounts"][0]["evidence_ids"] = [
            active_by_source_scoped[str(item)] for item in expected_claim["amounts"][0]["evidence_ids"]
        ]
        expected_claim["g2_cn02_source_field_evidence"] = {
            path: [active_by_source_scoped[str(item)] for item in refs]
            for path, refs in expected_claim["g2_cn02_source_field_evidence"].items()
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
        normalized_actual, actual_snapshots = _review_snapshot_normalize(copy.deepcopy(dict(claim)))
        normalized_expected, expected_snapshots = _review_snapshot_normalize(expected_claim)
        return bool(
            set(claim) == set(expected_claim)
            and normalized_actual == normalized_expected
            and len(actual_snapshots) == len(expected_snapshots)
            and actual_snapshots
            and set(actual_snapshots) == {snapshot}
        )
    except (ContractError, KeyError, TypeError, ValueError):
        return False
