from __future__ import annotations

import copy
import hashlib
import json
import unicodedata
from pathlib import Path
from typing import Any, Mapping


class ContractRefusal(ValueError):
    """The caller, Source packet, or Native packet is outside the one TC08 unit."""


def _canonical_bytes(value: Any) -> bytes:
    try:
        return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ContractRefusal("packet is not finite JSON data") from exc


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_hash(value: Any) -> str:
    return _sha256(_canonical_bytes(value))


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractRefusal(message)


def _json_copy(value: Any) -> Any:
    try:
        return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError) as exc:
        raise ContractRefusal("value is not finite JSON data") from exc


def _normalized_caller_text(value: Any) -> str:
    _require(isinstance(value, str), "caller text must be a string")
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _read_artifact(pin: Mapping[str, Any]) -> tuple[Any, str, str]:
    path_text = pin.get("path")
    expected = pin.get("sha256")
    file_format = pin.get("format")
    _require(isinstance(path_text, str) and path_text, "artifact path is malformed")
    _require(isinstance(expected, str) and len(expected) == 64, "artifact SHA-256 is malformed")
    path = Path(path_text)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ContractRefusal(f"pinned artifact is unavailable: {path.name}") from exc
    observed = _sha256(raw)
    _require(observed == expected.lower(), f"pinned artifact hash mismatch: {path.name}")
    if file_format == "raw_bytes":
        return raw, observed, "raw_bytes"
    if file_format == "json":
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ContractRefusal(f"pinned JSON artifact is invalid: {path.name}") from exc
        return payload, observed, _canonical_hash(payload)
    raise ContractRefusal(f"unsupported pinned artifact format: {path.name}")


def _profile_integrity(profile: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    _require(isinstance(profile, Mapping), "profile is malformed")
    manifest = profile.get("manifest")
    artifacts = profile.get("artifacts")
    _require(isinstance(manifest, Mapping) and isinstance(artifacts, Mapping), "profile manifest or artifacts are missing")
    _require(_canonical_hash(manifest) == profile.get("manifest_object_semantic_sha256"), "loaded manifest object was changed")
    expected_object_hashes = profile.get("artifact_object_semantic_sha256")
    _require(isinstance(expected_object_hashes, Mapping), "loaded artifact integrity map is missing")
    _require(set(artifacts) == set(expected_object_hashes), "loaded artifact set changed")
    for name, value in artifacts.items():
        expected = expected_object_hashes[name]
        if isinstance(value, bytes):
            observed = _sha256(value)
        else:
            observed = _canonical_hash(value)
        _require(observed == expected, f"loaded artifact object changed: {name}")
    return dict(manifest), dict(artifacts)


def _clock_unknown(value: Mapping[str, Any], *, path: str) -> None:
    for key in (
        "known_at", "observed_as_of", "publication_at", "source_time_raw",
        "reporting_period_start", "reporting_period_end", "valid_from", "valid_to",
    ):
        _require(key in value and value.get(key) is None, f"{path}.{key} must remain present-null")
    for key in ("date_precision", "observed_as_of_precision", "valid_from_precision", "valid_to_precision", "validity_status"):
        _require(key in value and value.get(key) == "unknown", f"{path}.{key} must remain unknown")


def _validate_source_projection(canonical: Mapping[str, Any], profile: Mapping[str, Any]) -> dict[str, Any]:
    manifest, artifacts = _profile_integrity(profile)
    projection = manifest.get("source_projection")
    _require(isinstance(projection, Mapping), "Source projection is missing")
    pinned = artifacts.get("source_canonical")
    native_canonical = artifacts.get("native_canonical")
    _require(isinstance(pinned, Mapping) and isinstance(native_canonical, Mapping), "pinned Source/Native canonical is malformed")
    _require(dict(pinned) == dict(native_canonical), "Source and Native canonical objects differ")
    _require(dict(canonical) == dict(pinned), "caller supplied another canonical packet")
    _require(_canonical_hash(canonical) == projection.get("canonical_semantic_sha256"), "canonical semantic digest differs from the accepted Source packet")

    document_id = projection.get("source_document_id")
    document = projection.get("source_document_exact")
    _require(isinstance(document, Mapping) and document.get("id") == document_id, "selected document pin is malformed")
    docs = canonical.get("documents")
    _require(isinstance(docs, list) and len(docs) == 1 and docs[0] == document, "canonical document set differs from the one approved document")
    _require(document.get("source_version_id") == projection.get("source_version_id"), "Source version differs")
    _require(document.get("source_sha256") == projection.get("source_sha256"), "Source document hash differs")
    _require(document.get("ticker") == projection.get("document_partition_ticker"), "document partition ticker differs")
    _require(projection.get("ticker_semantics") == "documentary_partition_only_not_caller_ticker_or_source_entity_alias", "document ticker semantics are not closed")
    _require(document.get("temporal") == projection.get("source_document_clocks"), "document clock projection differs")
    _clock_unknown(document.get("temporal") or {}, path="document.temporal")
    source_meta = document.get("source_metadata")
    _require(isinstance(source_meta, Mapping) and source_meta.get("known_as_of_raw") is None and source_meta.get("official_published_at_raw") is None, "document raw clocks were promoted")

    entities = canonical.get("entities")
    _require(isinstance(entities, list), "canonical entities are malformed")
    entity_by_id = {row.get("id"): row for row in entities if isinstance(row, Mapping)}
    for field, expected_kind in (("reporting_issuer_entity_exact", "organization"), ("subject_entity_exact", "organization"), ("object_entity_exact", "financial_instrument")):
        expected_entity = projection.get(field)
        _require(isinstance(expected_entity, Mapping), f"{field} pin is missing")
        actual = entity_by_id.get(expected_entity.get("id"))
        _require(isinstance(actual, Mapping) and dict(actual) == dict(expected_entity), f"{field} differs from canonical")
        _require(actual.get("record_type") == "entity" and actual.get("entity_kind") == expected_kind, f"{field} has wrong entity kind")
        _require(actual.get("identity_status") == "source_scoped" and actual.get("existing_entity_ids") == [] and actual.get("aliases") == [] and actual.get("identifiers") == [], f"{field} was promoted to a global identity")
        _clock_unknown(actual.get("temporal") or {}, path=f"{field}.temporal")

    selected_id = projection.get("selected_assertion_id")
    expected_record = projection.get("selected_assertion_exact")
    assertions = canonical.get("assertions")
    _require(isinstance(expected_record, Mapping) and isinstance(assertions, list), "selected assertion is malformed")
    matches = [row for row in assertions if isinstance(row, Mapping) and row.get("id") == selected_id]
    _require(len(matches) == 1 and dict(matches[0]) == dict(expected_record), "selected Source assertion is not the exact approved row")
    record = matches[0]
    _require(record.get("record_type") == "assertion" and record.get("predicate") == "ACTS_AS_INSTRUMENT_AGENT", "selected record is not the approved agent assertion")
    _require(record.get("assertion_basis") == "source_disclosed" and record.get("direction_status") == "explicit", "assertion basis or direction changed")
    _require(record.get("subject_id") == projection["subject_entity_exact"]["id"] and record.get("object_id") == projection["object_entity_exact"]["id"], "assertion endpoint direction changed")
    _require(record.get("reporting_entity_id") == projection["reporting_issuer_entity_exact"]["id"], "assertion reporter changed")
    _require(record.get("qualifiers") == {"agent_type": "other", "agency_role_raw": "Distribution agency", "role_basis": "explicit_role"}, "assertion qualifiers changed")
    _require(record.get("measures") == [] and "amounts" not in record, "nonmonetary assertion acquired an amount or measure")
    _require(record.get("temporal") == projection.get("all_source_role_clocks"), "role temporal object changed")
    _clock_unknown(record.get("temporal") or {}, path="assertion.temporal")
    _require(record.get("evidence_ids") == projection.get("selected_evidence_ids"), "selected assertion leaf set/order changed")
    _require(record.get("field_evidence") == projection.get("field_evidence_exact"), "selected assertion field evidence changed")

    expected_evidence = projection.get("positive_source_evidence_exact")
    expected_ids = projection.get("selected_evidence_ids")
    actual_evidences = canonical.get("evidences")
    _require(isinstance(expected_evidence, list) and len(expected_evidence) == 5 and isinstance(expected_ids, list) and len(expected_ids) == 5, "exact five-leaf Source packet is missing")
    _require(isinstance(actual_evidences, list), "canonical evidence list is malformed")
    evidence_by_id = {row.get("id"): row for row in actual_evidences if isinstance(row, Mapping)}
    _require([row.get("id") for row in expected_evidence] == expected_ids, "pinned evidence order differs")
    html_bytes = artifacts.get("source_html_original")
    _require(isinstance(html_bytes, bytes), "original HTML byte artifact is missing")
    _require(_sha256(html_bytes) == document.get("source_sha256"), "original HTML bytes differ from the canonical document hash")
    for expected in expected_evidence:
        _require(isinstance(expected, Mapping), "Source leaf projection is malformed")
        evidence_id = expected.get("id")
        actual = evidence_by_id.get(evidence_id)
        _require(isinstance(actual, Mapping) and dict(actual) == dict(expected), f"Source evidence leaf changed: {evidence_id}")
        _require(actual.get("source_document_id") == document_id and actual.get("source_chunk_id"), f"Source evidence moved outside the selected document: {evidence_id}")
        _require(actual.get("page_number_scheme") == "none" and actual.get("locator_quality") == "exact_row", f"Source locator type changed: {evidence_id}")
        for key in ("page_start", "page_end", "physical_page_start", "physical_page_end", "printed_page_label", "line_start", "line_end", "bbox"):
            _require(actual.get(key) is None, f"unexpected page/line/bbox coordinate for {evidence_id}: {key}")
        normalized = actual.get("normalized_fields")
        _require(isinstance(normalized, Mapping), f"normalized HTML locator fields are missing: {evidence_id}")
        start = normalized.get("source_html_byte_start")
        end = normalized.get("source_html_byte_end")
        _require(normalized.get("source_coordinate_space") == "utf8_byte_offsets_0_based_start_inclusive_end_exclusive", f"wrong HTML coordinate space: {evidence_id}")
        _require(isinstance(start, int) and not isinstance(start, bool) and isinstance(end, int) and not isinstance(end, bool) and 0 <= start < end <= len(html_bytes), f"invalid UTF-8 byte range: {evidence_id}")
        _require(actual.get("source_locator_raw") == f"html-utf8-byte-range:{start}:{end}", f"raw Source locator disagrees with byte range: {evidence_id}")
        _require(normalized.get("source_html_sha256") == document.get("source_sha256"), f"HTML source hash differs: {evidence_id}")
        raw = html_bytes[start:end]
        _require(raw.decode("utf-8") == normalized.get("source_html_raw_fragment_utf8"), f"raw UTF-8 fragment differs: {evidence_id}")
        _require(_sha256(raw) == normalized.get("source_html_raw_fragment_sha256"), f"raw UTF-8 fragment hash differs: {evidence_id}")
        visible = normalized.get("source_parsed_visible_text")
        _require(isinstance(visible, str) and _sha256(visible.encode("utf-8")) == normalized.get("source_parsed_visible_text_sha256"), f"parsed visible text hash differs: {evidence_id}")
    return dict(record)


def load_profile(manifest_path: str | Path, *, expected_sha256: str) -> dict[str, Any]:
    path = Path(manifest_path)
    try:
        raw = path.read_bytes()
        manifest = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ContractRefusal("candidate data manifest cannot be read") from exc
    observed = _sha256(raw)
    _require(observed == expected_sha256.lower(), "candidate data manifest digest mismatch")
    _require(isinstance(manifest, dict) and manifest.get("schema") == "g2-temporary-chat-source-manifest/v1", "unsupported TC08 Chat data manifest")
    _require(manifest.get("candidate_status") == "DATA_ONLY_PENDING_ROOT_CURRENT_CHAT_REVIEW_INACTIVE", "manifest is not an inactive data-only candidate")
    for flag in ("current_chat_accepted", "registry_approved", "staging_authorized"):
        _require(manifest.get(flag) is False, f"candidate state unexpectedly enabled: {flag}")
    _require(manifest.get("ticker") == "TC08" and manifest.get("native_ticker") is None and manifest.get("business_codes") == ["TC08"], "technical Chat partition changed")
    _require(manifest.get("source_authority_status") == "NOT_VERIFIED" and manifest.get("factual_authority_verified") is False and manifest.get("human_direct_fact_approval") is False, "Source authority boundary changed")
    _require(manifest.get("coverage_status") == "partial" and manifest.get("complete_source_coverage") is False, "Source completeness boundary changed")
    _require(manifest.get("period_end") is None and manifest.get("observed_as_of") is None and manifest.get("source_known_as_of") is None and manifest.get("publication_at") is None and manifest.get("valid_from") is None and manifest.get("valid_to") is None, "manifest promoted a Source clock")

    pins = manifest.get("artifact_pins")
    _require(isinstance(pins, Mapping) and manifest.get("artifact_pin_count") == len(pins), "manifest artifact pin inventory is malformed")
    component_pins = manifest.get("component_pins")
    _require(isinstance(component_pins, Mapping) and component_pins, "manifest component inventory is missing")
    _require(all(pins.get(name) == value for name, value in component_pins.items()), "component inventory is not closed by artifact pins")
    artifacts: dict[str, Any] = {}
    object_hashes: dict[str, str] = {}
    for name, pin in pins.items():
        _require(isinstance(name, str) and isinstance(pin, Mapping), "artifact pin entry is malformed")
        payload, raw_sha, object_sha = _read_artifact(pin)
        artifacts[name] = payload
        object_hashes[name] = raw_sha if isinstance(payload, bytes) else object_sha

    profile = {
        "manifest": manifest,
        "manifest_sha256": observed,
        "manifest_object_semantic_sha256": _canonical_hash(manifest),
        "artifacts": artifacts,
        "artifact_object_semantic_sha256": object_hashes,
    }
    _profile_integrity(profile)
    _validate_source_projection(artifacts["source_canonical"], profile)
    native_acceptance = artifacts.get("native_formal_acceptance")
    _require(isinstance(native_acceptance, Mapping) and native_acceptance.get("status") == "ACCEPTED_ONE_GENUINE_SOURCE_LOCAL_DISTRIBUTION_AGENCY_ROLE", "formal Native acceptance is missing")
    _require(native_acceptance.get("accepted_unit_count") == 1 and native_acceptance.get("current_chat_accepted") is False and native_acceptance.get("database_used") is False and native_acceptance.get("live_applied") is False, "formal acceptance boundary changed")
    return profile


def validate_original_caller(request: Mapping[str, Any], profile: Mapping[str, Any]) -> dict[str, Any]:
    manifest, _ = _profile_integrity(profile)
    contract = manifest.get("caller_contract")
    _require(isinstance(contract, Mapping), "caller contract is missing")
    _require(isinstance(request, Mapping), "original caller request must be an object")
    allowed_keys = {"text", "ticker", "requested_tickers", "tickers"}
    _require(set(request).issubset(allowed_keys), "request contains unsupported structured selectors or scope fields")
    ticker = request.get("ticker")
    _require(ticker is None or isinstance(ticker, str), "caller ticker must be absent or blank")
    _require(ticker is None or ticker.strip() == "", "explicit caller ticker is not approved for this source-local role")
    for key in ("requested_tickers", "tickers"):
        value = request.get(key)
        _require(value is None or value == [] or value == (), f"requested ticker list is not approved: {key}")
    normalized = _normalized_caller_text(request.get("text"))
    approved = _normalized_caller_text(contract.get("approved_text"))
    _require(normalized == approved, "caller text is not the exact approved TC08 question")
    approved_query = manifest.get("approved_native_query")
    _require(isinstance(approved_query, Mapping), "approved Native query is missing")
    return {"validated_original_text": request["text"], "approved_native_query": _json_copy(approved_query), "caller_ticker": None}


def validate_native_packet(
    canonical: Mapping[str, Any], native_answers: Mapping[str, Any], profile: Mapping[str, Any],
) -> dict[str, Any]:
    manifest, artifacts = _profile_integrity(profile)
    record = _validate_source_projection(canonical, profile)
    expected_packet = artifacts.get("native_answers")
    _require(isinstance(expected_packet, Mapping), "pinned actual Native answer packet is malformed")
    _require(dict(native_answers) == dict(expected_packet), "Native packet differs from the accepted exact packet")
    projection = manifest.get("native_projection")
    _require(isinstance(projection, Mapping), "Native projection is missing")
    _require(_canonical_hash(native_answers) == projection.get("native_packet_semantic_sha256"), "Native packet semantic digest differs")
    _require(native_answers.get("status") == "PASS" and native_answers.get("database_used") is False, "Native packet status or database boundary changed")
    _require(native_answers.get("canonical_record_ids") == [record["id"]] and native_answers.get("query_result_ids") == [], "Native packet selected another record")
    _require(native_answers.get("source_known_as_of") is None and native_answers.get("source_observed_as_of") is None and native_answers.get("source_publication_at") is None, "Native packet promoted a source clock")
    _require(native_answers.get("valid_from") is None and native_answers.get("valid_to") is None and native_answers.get("validity_status") == "unknown", "Native packet promoted role validity")
    _require(native_answers.get("review_snapshot_as_of") == (native_answers.get("binding") or {}).get("snapshot_as_of"), "review timestamp is not separate and consistent")
    _require(native_answers.get("coverage_status") == "partial" and native_answers.get("complete_source_coverage") is False, "Native packet promoted complete coverage")
    _require(native_answers.get("factual_authority_verified") is False and native_answers.get("source_authority_status") == "NOT_VERIFIED" and native_answers.get("human_direct_fact_approval") is False, "Native packet promoted authority")

    binding = native_answers.get("binding")
    source_projection = manifest["source_projection"]
    _require(isinstance(binding, Mapping), "Native binding is missing")
    _require(binding.get("source_document_id") == source_projection["source_document_id"] and binding.get("source_version_id") == source_projection["source_version_id"], "Native binding moved outside the reviewed Source document/version")
    _require(binding.get("source_known_as_of") is None and binding.get("ticker") == source_projection["document_partition_ticker"], "Native binding Source clock or document partition changed")

    unit_id = manifest.get("unit_key")
    answer_map = native_answers.get("answers")
    _require(isinstance(answer_map, Mapping) and set(answer_map) == {unit_id}, "Native answer-unit set differs")
    row = answer_map[unit_id]
    _require(isinstance(row, Mapping) and row.get("canonical_record_ids") == [record["id"]] and row.get("query_result_ids") == [], "Native unit row selected another record")
    query = projection.get("approved_native_query")
    _require(isinstance(query, Mapping) and dict(row.get("query") or {}) == dict(query), "Native query differs from the pinned exact query")
    _require(query.get("ticker") == source_projection["document_partition_ticker"] and query.get("document_id") == source_projection["source_document_id"], "Native document partition changed")
    answer = row.get("answer")
    expected_answer = projection.get("answer_exact")
    _require(isinstance(answer, Mapping) and isinstance(expected_answer, Mapping) and dict(answer) == dict(expected_answer), "Native answer differs from the accepted exact output")
    _require(answer.get("state") == "full" and answer.get("degradation") is None and answer.get("text") == projection.get("answer_text_exact"), "Native answer state or wording changed")
    claims = answer.get("claims")
    _require(isinstance(claims, list) and len(claims) == 1, "answer must contain exactly the one accepted assertion")
    claim = claims[0]
    _require(dict(claim) == dict(projection.get("claim_exact") or {}), "claim DTO differs from the accepted exact assertion projection")
    _require(claim.get("canonical_record_id") == record["id"] and claim.get("record_type") == "assertion", "claim is not the selected Source assertion")
    _require(claim.get("predicate") == "ACTS_AS_INSTRUMENT_AGENT" and claim.get("direction") == "forward", "claim predicate or direction changed")
    _require(claim.get("subject_id") == record.get("subject_id") and claim.get("object_id") == record.get("object_id"), "claim endpoints changed")
    _require(claim.get("subject_name") == source_projection["subject_entity_exact"].get("name_raw") and claim.get("object_name") == source_projection["object_entity_exact"].get("name_raw"), "claim names changed")
    _require(claim.get("qualifiers") == {"agent_type": "other", "agency_role_raw": "Distribution agency", "role_basis": "explicit_role"}, "claim raw agency role or technical classification changed")
    _require(claim.get("amounts") == [] and not claim.get("measures"), "assertion claim acquired an amount or measure")
    _clock_unknown(claim.get("temporal") or {}, path="claim.temporal")
    for key in ("source_known_as_of", "source_observed_as_of", "source_publication_at", "valid_from", "valid_to"):
        _require(key in claim and claim.get(key) is None, f"claim Source clock must remain present-null: {key}")
    _require(claim.get("validity_status") == "unknown" and claim.get("coverage_status") == "partial" and claim.get("complete_source_coverage") is False, "claim validity or coverage changed")
    _require(claim.get("factual_authority_verified") is False and claim.get("source_authority_status") == "NOT_VERIFIED" and claim.get("human_direct_fact_approval") is False, "claim authority changed")

    citation_ids = source_projection.get("selected_evidence_ids")
    expected_citations = projection.get("citations_exact")
    citations = answer.get("evidence")
    _require(isinstance(citations, list) and isinstance(expected_citations, list) and len(citations) == len(expected_citations) == 5, "answer citation count differs")
    _require([item.get("evidence_id") for item in citations if isinstance(item, Mapping)] == citation_ids, "citation order or leaf IDs differ")
    _require(citations == expected_citations, "citation DTOs differ from the accepted exact five-leaf packet")
    evidence_by_id = {row.get("id"): row for row in source_projection["positive_source_evidence_exact"]}
    document = source_projection["source_document_exact"]
    for citation in citations:
        _require(isinstance(citation, Mapping), "citation is malformed")
        evidence_id = citation.get("evidence_id")
        source_leaf = evidence_by_id.get(evidence_id)
        meta = citation.get("metadata")
        _require(isinstance(source_leaf, Mapping) and isinstance(meta, Mapping), "citation cannot be joined to its Source leaf")
        _require(citation.get("source_type") == "reviewed_canonical_evidence" and citation.get("claim_scope") == record["id"], "citation scope/type changed")
        normalized = source_leaf.get("normalized_fields")
        _require(isinstance(normalized, Mapping), "Source locator fields are missing")
        _require(meta.get("source_document_id") == source_leaf.get("source_document_id") == document["id"], "citation source document changed")
        _require(meta.get("source_version_id") == document["source_version_id"], "citation source version changed")
        _require(meta.get("source_locator_raw") == source_leaf.get("source_locator_raw"), "citation raw locator changed")
        _require(meta.get("normalized_fields") == dict(normalized), "citation normalized Source fields changed")
        _require(meta.get("source_normalized_fields") == dict(normalized), "citation Source-normalized field copy changed")
        for key, value in normalized.items():
            _require(key in meta and meta.get(key) == value, f"citation dropped or changed Source locator field: {key}")
        for key in ("page_number_scheme", "page_start", "page_end", "physical_page_start", "physical_page_end", "printed_page_label", "line_start", "line_end", "bbox", "locator_quality", "excerpt_raw", "source_chunk_id"):
            _require(key in meta and meta.get(key) == source_leaf.get(key), f"citation locator coordinate changed: {key}")
        _require(meta.get("page_number_scheme") == "none" and meta.get("locator_quality") == "exact_row", "citation locator quality/space changed")
        for key in ("source_known_as_of", "source_observed_as_of", "source_publication_at", "valid_from", "valid_to"):
            _require(key in meta and meta.get(key) is None, f"citation promoted a Source clock: {key}")
        _require(meta.get("source_authority_status") == "NOT_VERIFIED" and meta.get("factual_authority_verified") is False, "citation authority changed")
    routing = answer.get("routing_metadata")
    _require(isinstance(routing, Mapping), "answer routing metadata is missing")
    for key in ("source_known_as_of", "source_observed_as_of", "source_publication_at", "valid_from", "valid_to"):
        _require(key in routing and routing.get(key) is None, f"routing metadata promoted a Source clock: {key}")
    _require(routing.get("validity_status") == "unknown" and routing.get("coverage_status") == "partial" and routing.get("complete_source_coverage") is False, "routing validity or coverage changed")
    _require(routing.get("factual_authority_verified") is False and routing.get("source_authority_status") == "NOT_VERIFIED", "routing authority changed")
    return _json_copy(answer)
