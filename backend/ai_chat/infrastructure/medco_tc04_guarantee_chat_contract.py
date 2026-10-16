from __future__ import annotations

import copy
import hashlib
import json
import unicodedata
from pathlib import Path
from typing import Any, Mapping


class ContractRefusal(ValueError):
    """The request or answer packet exceeds the one accepted Medco unit."""


def _bytes(value: Any) -> bytes:
    try:
        return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ContractRefusal("packet is not finite JSON") from exc


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _hash(value: Any) -> str:
    return _sha(_bytes(value))


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ContractRefusal(message)


def _copy(value: Any) -> Any:
    try:
        return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError) as exc:
        raise ContractRefusal("value is not finite JSON") from exc


def _norm_text(value: Any) -> str:
    _require(isinstance(value, str), "caller text must be a string")
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _unknown_temporal(value: Any, label: str) -> None:
    _require(isinstance(value, Mapping), f"{label} temporal object is missing")
    for key in ("known_at", "observed_as_of", "publication_at", "reporting_period_start", "reporting_period_end", "source_time_raw", "valid_from", "valid_to"):
        _require(key in value and value.get(key) is None, f"{label}.{key} must remain present-null")
    for key in ("date_precision", "observed_as_of_precision", "valid_from_precision", "valid_to_precision", "validity_status"):
        _require(value.get(key) == "unknown", f"{label}.{key} must remain unknown")


def _event_point(value: Any, expected_date: str, label: str) -> None:
    _require(isinstance(value, Mapping), f"{label} temporal object is missing")
    _require(value.get("observed_as_of") == expected_date and value.get("observed_as_of_precision") == "day", f"{label} event point changed")
    _require(value.get("validity_status") == "point_observation", f"{label} point became an interval")
    _require(value.get("known_at") is None and value.get("publication_at") is None, f"{label} publication/known clock was promoted")
    _require(value.get("valid_from") is None and value.get("valid_to") is None, f"{label} continuous validity was invented")
    _require(value.get("valid_from_precision") == "unknown" and value.get("valid_to_precision") == "unknown", f"{label} validity precision changed")


def _read_pin(pin: Mapping[str, Any]) -> Any:
    path = Path(str(pin.get("path", "")))
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ContractRefusal(f"pinned artifact unavailable: {path.name}") from exc
    _require(_sha(raw) == str(pin.get("sha256", "")).lower(), f"pinned artifact hash mismatch: {path.name}")
    if pin.get("format") == "raw_bytes":
        return raw
    if pin.get("format") == "json":
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ContractRefusal(f"pinned JSON is invalid: {path.name}") from exc
    raise ContractRefusal(f"pinned artifact format invalid: {path.name}")


def _link(ref: Any, pin: Mapping[str, Any], label: str) -> None:
    _require(isinstance(ref, Mapping), f"formal {label} pin missing")
    _require(Path(str(ref.get("path", ""))).resolve() == Path(str(pin.get("path", ""))).resolve() and ref.get("sha256") == pin.get("sha256"), f"formal {label} pin differs")


def _validate_formal(manifest: Mapping[str, Any], artifacts: Mapping[str, Any]) -> None:
    root_lock = artifacts["root_data_expected_lock"]
    source_lock = artifacts["source_native_expected_lock"]
    source_acceptance = artifacts["source_formal_acceptance"]
    accepted = artifacts["native_formal_acceptance"]
    _require(root_lock.get("status") == "AUTHORIZED_CLOSED_DATA_HELPER_CANDIDATE_PREPARATION_ONLY", "Root data authorization changed")
    _require(source_lock.get("status") == "APPROVED_NATIVE_CANDIDATE_PREPARATION_ONLY_NO_CLI", "Source/Native expected lock changed")
    _require(source_acceptance.get("status") == "ACCEPTED_ONE_SOURCE_REPORTED_NAMED_GUARANTOR_OBLIGOR_BENEFICIARY_OBLIGATION", "Source acceptance changed")
    _require(source_acceptance.get("source_normalization_accepted") is True and source_acceptance.get("native_accepted") is False and source_acceptance.get("current_chat_accepted") is False and source_acceptance.get("database_written") is False, "Source-only acceptance boundary changed")
    _require(accepted.get("status") == "ACCEPTED_ONE_SOURCE_NATIVE_GUARANTEE_POINT" and accepted.get("bounded_native_accepted") is True, "formal Native acceptance changed")
    for key in ("current_chat_accepted", "database_written", "live_applied", "whole_code_accepted", "factual_authority_verified", "human_direct_fact_approval", "complete_source_coverage"):
        _require(accepted.get(key) is False, f"formal acceptance boundary changed: {key}")
    _require(accepted.get("native_claims") == 1 and accepted.get("native_own_source_citations") == 8, "formal claim/citation cardinality changed")
    _require(accepted.get("source_observed_as_of") == manifest.get("source_event_point_date") and accepted.get("source_known_as_of") is None and accepted.get("source_publication_at") is None, "formal Source clocks changed")
    _require(accepted.get("valid_from") is None and accepted.get("valid_to") is None and accepted.get("source_ticker") is None and accepted.get("source_authority_status") == "NOT_VERIFIED", "formal role/ticker/authority boundary changed")
    pins = manifest["artifact_pins"]
    refs = (
        (accepted.get("source_formal_acceptance"), pins["source_formal_acceptance"], "Source acceptance"),
        (accepted.get("native_expected_lock"), pins["native_expected_lock"], "Native expected lock"),
        (accepted.get("native_freeze"), pins["native_freeze"], "Native freeze"),
        (accepted.get("native_cli_gate"), pins["acceptance:native_cli_gate"], "Native CLI gate"),
        (accepted.get("native_receipt"), pins["native_receipt"], "Native receipt"),
        (accepted.get("same_source_canonical"), pins["native_canonical"], "Native canonical"),
        (accepted.get("native_answers"), pins["native_answers"], "Native answers"),
        (accepted.get("independent_actual_semantic_review"), pins["acceptance:independent_actual_semantic_review"], "semantic review"),
        (accepted.get("actual_cli_refusals_and_historical_regression"), pins["acceptance:actual_cli_refusals_and_historical_regression"], "CLI controls"),
        (accepted.get("dependency_environment_receipt"), pins["acceptance:dependency_environment_receipt"], "dependency receipt"),
        (source_acceptance.get("canonical"), pins["source_canonical"], "Source canonical"),
        (source_lock.get("source_formal_acceptance"), pins["source_formal_acceptance"], "Source-lock acceptance"),
        (source_lock.get("source_canonical"), pins["source_canonical"], "Source-lock canonical"),
        (source_lock.get("source_config"), pins["source_config"], "Source config"),
        (source_lock.get("source_cli_receipt"), pins["source_actual_receipt"], "Source receipt"),
        (source_lock.get("ordinary_review_index"), pins["ordinary_review_index"], "review index"),
        (source_lock.get("ordinary_review_bundle"), pins["ordinary_review_bundle"], "review bundle"),
        (source_lock.get("review_evidence_snapshot"), pins["review_evidence_snapshot"], "review evidence snapshot"),
    )
    for ref, pin, label in refs:
        _link(ref, pin, label)
    for key in ("freeze", "source_expected_contract", "source_proposal_independent_review", "source_cli_gate", "receipt", "canonical", "independent_semantic_review"):
        pin = pins.get(f"source_acceptance:{key}")
        if pin is not None:
            _link(source_acceptance.get(key), pin, f"Source acceptance {key}")
    gate = artifacts["acceptance:native_cli_gate"]
    receipt = artifacts["native_receipt"]
    _require(gate.get("status") == "PASS" and gate.get("native_cli_authorized") is True and gate.get("database_write_authorized") is False and gate.get("live_apply_authorized") is False, "Native CLI gate changed")
    _require(receipt.get("status") == "PASS" and receipt.get("validation_status") == "PASS" and receipt.get("admission", {}).get("status") == "ADMITTED", "actual Native receipt changed")
    _require(artifacts["native_expected_lock"].get("native_preparation_authorized") is True and artifacts["native_expected_lock"].get("native_cli_authorized") is False and artifacts["native_expected_lock"].get("database_write_authorized") is False and artifacts["native_expected_lock"].get("live_apply_authorized") is False, "Native expected-lock boundary changed")


def _validate_source(canonical: Mapping[str, Any], manifest: Mapping[str, Any], artifacts: Mapping[str, Any]) -> dict[str, Any]:
    p = manifest["source_projection"]
    _require(dict(canonical) == dict(artifacts["source_canonical"]), "caller supplied another Source canonical")
    _require(dict(canonical) == dict(artifacts["native_canonical"]), "Source and Native canonical packets differ")
    _require(_hash(canonical) == p["canonical_semantic_sha256"], "canonical semantic digest changed")
    _require(p["canonical_raw_sha256"] == manifest["artifact_pins"]["source_canonical"]["sha256"], "canonical file pin changed")
    root_lock = artifacts["root_data_expected_lock"]
    native_lock = artifacts["native_expected_lock"]
    _require(root_lock["source_canonical"]["sha256"] == p["canonical_raw_sha256"] and native_lock["source_canonical"]["sha256"] == p["canonical_raw_sha256"], "accepted lock/canonical pin mismatch")
    _require(native_lock["source_canonical"]["path"] == manifest["artifact_pins"]["source_canonical"]["path"], "Source canonical path changed")

    docs, assertions = canonical.get("documents"), canonical.get("assertions")
    entities, evidences, observations = canonical.get("entities"), canonical.get("evidences"), canonical.get("observations")
    _require(isinstance(docs, list) and len(docs) == 1 and isinstance(assertions, list) and len(assertions) == 1, "canonical document/assertion scope changed")
    _require(isinstance(entities, list) and len(entities) == 5 and isinstance(evidences, list) and len(evidences) == 14 and isinstance(observations, list) and len(observations) == 14, "full accepted source population changed")
    doc = docs[0]
    _require(dict(doc) == dict(p["source_document_exact"]) and doc.get("id") == p["source_document_id"], "source document projection changed")
    _require(doc.get("source_version_id") == p["source_version_id"] and doc.get("source_sha256") == p["source_sha256"] and doc.get("ticker") is None, "document version/hash/ticker changed")
    _unknown_temporal(doc.get("temporal"), "source document")
    _require(doc.get("source_metadata", {}).get("known_as_of_raw") is None and doc.get("source_metadata", {}).get("official_published_at_raw") is None, "document raw clocks were promoted")
    pdf = artifacts.get("original_source_pdf")
    _require(isinstance(pdf, bytes) and _sha(pdf) == doc.get("source_sha256"), "original PDF bytes differ from accepted Source")

    entity_map = {x.get("id"): x for x in entities if isinstance(x, Mapping)}
    roles = ("reporting_entity_exact", "subject_entity_exact", "obligor_entity_exact", "beneficiary_entity_exact", "object_entity_exact")
    role_rows = []
    for key in roles:
        expected = p.get(key)
        _require(isinstance(expected, Mapping), f"{key} projection missing")
        actual = entity_map.get(expected.get("id"))
        _require(isinstance(actual, Mapping) and dict(actual) == dict(expected), f"{key} changed")
        _require(actual.get("identity_status") == "source_scoped" and actual.get("existing_entity_ids") == [] and actual.get("aliases") == [] and actual.get("identifiers") == [], f"{key} was globally merged")
        _unknown_temporal(actual.get("temporal"), key)
        role_rows.append(actual)
    _require(len({x.get("id") for x in role_rows}) == 5, "reporter, guarantor, obligor, beneficiary, and contract must remain distinct")

    record = assertions[0]
    _require(dict(record) == dict(p["selected_assertion_exact"]), "selected guarantee assertion changed")
    _require(record.get("id") == p["selected_assertion_id"] and record.get("record_type") == "assertion" and record.get("predicate") == "GUARANTEES_OBLIGATION", "selected predicate/record changed")
    _require(record.get("assertion_basis") == "source_disclosed" and record.get("direction_status") == "explicit", "assertion basis/direction changed")
    _require(record.get("subject_id") == p["subject_entity_exact"]["id"] and record.get("object_id") == p["object_entity_exact"]["id"] and record.get("reporting_entity_id") == p["reporting_entity_exact"]["id"], "assertion actor binding changed")
    _require(record.get("qualifiers") == p["qualifiers_exact"] and record.get("measures") == {} and "amounts" not in record, "guarantee role or nonmonetary boundary changed")
    _event_point(record.get("temporal"), p["event_point_date"], "Source assertion")
    _require(record.get("temporal") == p["assertion_temporal_exact"] and record.get("evidence_ids") == p["selected_evidence_ids"] and record.get("field_evidence") == p["field_evidence_exact"], "assertion time/evidence binding changed")

    evidence_by_id = {x.get("id"): x for x in evidences if isinstance(x, Mapping)}
    expected_evidence = p["selected_source_evidence_exact"]
    _require(len(expected_evidence) == 8 and len(p["selected_evidence_ids"]) == 8, "eight own source leaves are required")
    _require([x.get("id") for x in expected_evidence] == p["selected_evidence_ids"], "Source evidence order changed")
    word_payload = artifacts["embedded_word_payload"]
    page_text = artifacts["pdfplumber_page_text"]
    _require(isinstance(word_payload, Mapping) and isinstance(page_text, Mapping) and word_payload.get("source_pdf_sha256") == doc.get("source_sha256"), "embedded-word extraction artifacts changed")
    for leaf in expected_evidence:
        eid = leaf.get("id")
        actual = evidence_by_id.get(eid)
        _require(isinstance(actual, Mapping) and dict(actual) == dict(leaf), f"Source evidence changed: {eid}")
        _require(actual.get("source_document_id") == doc["id"] and actual.get("source_chunk_id"), f"evidence source document changed: {eid}")
        _unknown_temporal(actual.get("temporal"), f"evidence {eid}")
        loc = json.loads(actual["source_locator_raw"])
        _require(loc.get("source_pdf_sha256") == doc["source_sha256"], f"locator PDF changed: {eid}")
        _require(loc.get("source_word_payload_sha256") == manifest["artifact_pins"]["embedded_word_payload"]["sha256"], f"embedded word payload pin changed: {eid}")
        _require(loc.get("page_text_artifact_sha256") == manifest["artifact_pins"]["pdfplumber_page_text"]["sha256"], f"page text pin changed: {eid}")
        page_num = loc.get("physical_page")
        _require(isinstance(page_num, int) and not isinstance(page_num, bool), f"physical page malformed: {eid}")
        page = next((x for x in word_payload["pages"] if x.get("physical_page") == page_num), None)
        _require(isinstance(page, Mapping) and page.get("word_payload_sha256") == loc.get("full_page_word_payload_sha256"), f"full page word hash changed: {eid}")
        indexes = loc.get("word_indexes_zero_based")
        _require(isinstance(indexes, list) and indexes and all(isinstance(i, int) and not isinstance(i, bool) for i in indexes), f"word interval malformed: {eid}")
        _require(indexes == list(range(indexes[0], indexes[-1] + 1)), f"word interval is not contiguous: {eid}")
        words = {w.get("word_index_zero_based"): w for w in page.get("words", []) if isinstance(w, Mapping)}
        _require(all(i in words for i in indexes), f"selected words missing: {eid}")
        _require(" ".join(words[i].get("text", "") for i in indexes) == actual.get("excerpt_raw"), f"selected words do not produce exact source excerpt: {eid}")
    return dict(record)


def load_profile(manifest_path: str | Path, *, expected_sha256: str) -> dict[str, Any]:
    path = Path(manifest_path)
    try:
        raw = path.read_bytes()
        manifest = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ContractRefusal("candidate manifest cannot be loaded") from exc
    observed = _sha(raw)
    _require(observed == expected_sha256.lower(), "candidate manifest digest mismatch")
    _require(isinstance(manifest, dict) and manifest.get("schema") == "g2-temporary-chat-source-manifest/v1", "unsupported Medco data manifest")
    _require(manifest.get("candidate_status") == "DATA_HELPER_ONLY_PENDING_ROOT_CURRENT_CHAT_REVIEW_INACTIVE", "candidate status is not inactive")
    for key in ("current_chat_accepted", "registry_approved", "staging_authorized"):
        _require(manifest.get(key) is False, f"candidate lifecycle unexpectedly enabled: {key}")
    _require(manifest.get("business_codes") == ["TC04"] and manifest.get("source_ticker") is None, "technical/source ticker scope changed")
    _require(manifest.get("source_authority_status") == "NOT_VERIFIED" and manifest.get("factual_authority_verified") is False and manifest.get("human_direct_fact_approval") is False, "manifest authority boundary changed")
    _require(manifest.get("coverage_status") == "partial" and manifest.get("complete_source_coverage") is False, "manifest coverage boundary changed")
    for key in ("source_known_as_of", "source_publication_at", "source_document_observed_as_of", "valid_from", "valid_to"):
        _require(key in manifest and manifest.get(key) is None, f"manifest promoted unknown Source clock: {key}")
    _require(isinstance(manifest.get("source_event_point_date"), str) and manifest.get("source_event_point_date") == (manifest.get("source_projection") or {}).get("event_point_date"), "Source event point differs from the selected Source record")
    pins = manifest.get("artifact_pins")
    components = manifest.get("component_pins")
    _require(isinstance(pins, Mapping) and manifest.get("artifact_pin_count") == len(pins), "artifact pin map malformed")
    _require(isinstance(components, Mapping) and components and all(pins.get(k) == v for k, v in components.items()), "component pin closure changed")
    artifacts = {name: _read_pin(pin) for name, pin in pins.items() if isinstance(pin, Mapping)}
    _require(len(artifacts) == len(pins), "an artifact pin is malformed")
    _validate_formal(manifest, artifacts)
    _validate_source(artifacts["source_canonical"], manifest, artifacts)
    validate_native_packet(artifacts["source_canonical"], artifacts["native_answers"], {"manifest": manifest, "artifacts": artifacts})
    return {"manifest": manifest, "artifacts": artifacts, "manifest_sha256": observed}


def validate_original_caller(request: Mapping[str, Any], profile: Mapping[str, Any]) -> dict[str, Any]:
    _require(isinstance(request, Mapping), "original caller request must be an object")
    manifest = profile.get("manifest")
    _require(isinstance(manifest, Mapping), "loaded manifest missing")
    contract = manifest.get("caller_contract")
    _require(isinstance(contract, Mapping), "caller contract missing")
    allowed = set(contract.get("allowed_request_keys") or [])
    _require(bool(allowed) and set(request).issubset(allowed), "caller supplied unsupported selectors or scope fields")
    texts = [request[k] for k in ("text", "query_text") if k in request]
    _require(bool(texts), "original caller text is required")
    target = _norm_text(contract.get("approved_text"))
    for text in texts:
        _require(_norm_text(text) == target, "caller question differs from the exact approved question")
    ticker = request.get("ticker")
    _require(ticker is None or isinstance(ticker, str), "caller ticker must be absent, null, or blank")
    _require(ticker is None or ticker.strip() == "", "caller ticker is not allowed for this tickerless source")
    for key in ("requested_tickers", "tickers"):
        value = request.get(key)
        _require(value is None or value == [] or value == (), f"ticker alias is not allowed: {key}")
    query = manifest.get("approved_native_query")
    _require(isinstance(query, Mapping) and query.get("text") == contract.get("approved_text") and query.get("query_text") == contract.get("approved_text") and query.get("ticker") == "", "pinned Native query changed")
    return {"status": "PASS", "unit_key": manifest["unit_key"], "validated_original_text": texts[0], "native_query": _copy(query), "caller_ticker": None}


def validate_native_packet(canonical: Mapping[str, Any], native_answers: Mapping[str, Any], profile: Mapping[str, Any]) -> dict[str, Any]:
    manifest, artifacts = profile.get("manifest"), profile.get("artifacts")
    _require(isinstance(manifest, Mapping) and isinstance(artifacts, Mapping), "candidate profile malformed")
    record = _validate_source(canonical, manifest, artifacts)
    expected = artifacts.get("native_answers")
    _require(isinstance(expected, Mapping) and dict(native_answers) == dict(expected), "Native packet differs from the exact accepted packet")
    p = manifest.get("native_projection")
    _require(isinstance(p, Mapping) and _hash(native_answers) == p.get("native_packet_semantic_sha256"), "Native packet semantic digest changed")
    _require(native_answers.get("status") == "PASS" and native_answers.get("database_used") is False, "Native packet status/database boundary changed")
    _require(native_answers.get("canonical_record_ids") == [record["id"]] and native_answers.get("query_result_ids") == [], "Native selected record changed")
    event_date = manifest["source_projection"]["event_point_date"]
    _require(native_answers.get("source_observed_as_of") == event_date and native_answers.get("source_known_as_of") is None and native_answers.get("source_publication_at") is None, "Native event point or unknown clocks changed")
    _require(native_answers.get("valid_from") is None and native_answers.get("valid_to") is None and native_answers.get("validity_status") == "point_observation", "Native point validity was promoted")
    _require(native_answers.get("coverage_status") == "partial" and native_answers.get("complete_source_coverage") is False, "Native source completeness changed")
    _require(native_answers.get("source_authority_status") == "NOT_VERIFIED" and native_answers.get("factual_authority_verified") is False and native_answers.get("human_direct_fact_approval") is False, "Native authority changed")
    _require(native_answers.get("reporting_period_start") is None and native_answers.get("reporting_period_end") is None, "Native reporting period was invented")

    unit = manifest.get("unit_key")
    rows = native_answers.get("answers")
    _require(isinstance(rows, Mapping) and set(rows) == {unit}, "Native answer unit set changed")
    row = rows[unit]
    _require(isinstance(row, Mapping) and dict(row) == dict(p["expected_native_answer_entry_exact"]), "Native answer entry differs from Root's exact expected entry")
    query = manifest.get("approved_native_query")
    _require(dict(row.get("query") or {}) == dict(query or {}) == dict(p["approved_query_exact"]), "Native query changed")
    answer = row.get("answer")
    _require(isinstance(answer, Mapping) and dict(answer) == dict(p["answer_exact"]), "Native answer DTO differs from Root's exact expected answer")
    claims = answer.get("claims")
    _require(isinstance(claims, list) and len(claims) == 1, "answer must contain one guarantee assertion")
    claim = claims[0]
    _require(dict(claim) == dict(p["claim_exact"]), "claim DTO differs from the accepted projection")
    _require(claim.get("canonical_record_id") == record["id"] and claim.get("record_type") == "assertion" and claim.get("predicate") == "GUARANTEES_OBLIGATION", "claim selected another record")
    _require(claim.get("subject_id") == record.get("subject_id") and claim.get("object_id") == record.get("object_id") and claim.get("source_document_id") == manifest["source_projection"]["source_document_id"], "claim endpoints/document changed")
    _require(claim.get("source_version_id") == manifest["source_projection"]["source_version_id"], "claim Source version changed")
    _require(claim.get("amounts") == [] and claim.get("qualifiers") == record.get("qualifiers"), "claim acquired money or changed guarantee role")
    _event_point(claim.get("temporal"), event_date, "Native claim")
    _require(claim.get("source_known_as_of") is None and claim.get("source_publication_at") is None and claim.get("valid_from") is None and claim.get("valid_to") is None, "claim Source clocks/validity changed")
    _require(claim.get("source_authority_status") == "NOT_VERIFIED" and claim.get("factual_authority_verified") is False and claim.get("human_direct_fact_approval") is False, "claim authority changed")
    _require(claim.get("coverage_status") == "partial" and claim.get("complete_source_coverage") is False, "claim coverage changed")

    cites, expected_cites = answer.get("evidence"), p.get("citation_list_exact")
    ids = p.get("citation_ids_exact")
    _require(isinstance(cites, list) and isinstance(expected_cites, list) and len(cites) == len(expected_cites) == 8, "answer must contain exactly eight citations")
    _require([x.get("evidence_id") for x in cites if isinstance(x, Mapping)] == ids and cites == expected_cites, "citation order/content differs from exact accepted leaves")
    leaf_map = {x.get("id"): x for x in manifest["source_projection"]["selected_source_evidence_exact"]}
    for cite in cites:
        _require(isinstance(cite, Mapping), "citation malformed")
        leaf = leaf_map.get(cite.get("evidence_id"))
        meta = cite.get("metadata")
        _require(isinstance(leaf, Mapping) and isinstance(meta, Mapping), "citation does not resolve to own Source evidence")
        _require(cite.get("source_type") == "reviewed_canonical_evidence" and cite.get("claim_scope") == record["id"], "citation type/claim scope changed")
        _require(meta.get("source_document_id") == manifest["source_projection"]["source_document_id"] and meta.get("source_version_id") == manifest["source_projection"]["source_version_id"], "citation document/version changed")
        _require(meta.get("source_locator_raw") == leaf.get("source_locator_raw") and meta.get("excerpt_raw") == leaf.get("excerpt_raw"), "citation locator/excerpt changed")
        _unknown_temporal(leaf.get("temporal"), f"Source citation {cite['evidence_id']}")
        _require(meta.get("source_evidence_temporal") == leaf.get("temporal"), "citation leaf clock projection changed")
        _require(meta.get("source_observed_as_of") == event_date and meta.get("source_time_basis") == "point_observation", "citation did not preserve the claim-only event point")
        for key in ("source_known_as_of", "source_publication_at", "valid_from", "valid_to"):
            _require(key in meta and meta.get(key) is None, f"citation promoted Source clock: {key}")
        _require(meta.get("source_authority_status") == "NOT_VERIFIED" and meta.get("factual_authority_verified") is False, "citation authority changed")

    routing = answer.get("routing_metadata")
    _require(isinstance(routing, Mapping) and routing.get("source_observed_as_of") == event_date and routing.get("validity_status") == "point_observation", "answer routing event point changed")
    for key in ("source_known_as_of", "source_publication_at", "valid_from", "valid_to"):
        _require(key in routing and routing.get(key) is None, f"answer routing promoted Source clock: {key}")
    _require(routing.get("coverage_status") == "partial" and routing.get("complete_source_coverage") is False, "answer routing coverage changed")
    _require(routing.get("source_authority_status") == "NOT_VERIFIED" and routing.get("factual_authority_verified") is False and routing.get("human_direct_fact_approval") is False, "answer routing authority changed")
    return _copy(answer)
