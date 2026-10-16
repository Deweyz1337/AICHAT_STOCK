from __future__ import annotations

import copy
import hashlib
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping


class ContractRefusal(ValueError):
    """A caller or packet falls outside the externally pinned TC03 unit."""


def _canonical_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_hash(value: Any) -> str:
    return _sha256(_canonical_bytes(value))


def _json_copy(value: Any) -> Any:
    try:
        return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError) as exc:
        raise ContractRefusal("packet is not finite JSON data") from exc


def _normalized_caller_text(value: Any) -> str:
    if not isinstance(value, str):
        raise ContractRefusal("caller text must be a string")
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _read_json(path_text: str) -> tuple[Any, str]:
    path = Path(path_text)
    try:
        raw = path.read_bytes()
        payload = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ContractRefusal(f"pinned artifact cannot be read: {path}") from exc
    return payload, _sha256(raw)


def _read_pinned_artifact(pin: Mapping[str, Any]) -> tuple[Any, str]:
    path = Path(str(pin.get("path", "")))
    file_format = pin.get("format")
    if file_format == "raw_bytes":
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise ContractRefusal(f"pinned artifact cannot be read: {path}") from exc
        return None, _sha256(raw)
    if file_format == "json":
        return _read_json(str(path))
    raise ContractRefusal(f"pinned artifact format is unsupported: {path}")


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractRefusal(message)


def _parse_timestamp(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ContractRefusal("review snapshot timestamp is missing")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ContractRefusal("review snapshot timestamp is invalid") from exc
    return value


def _normalize_native_packet_timestamps(packet: Mapping[str, Any], *, unit_id: str, citation_count: int) -> dict[str, Any]:
    """Normalize only the known volatile review-snapshot fields; keep all other packet fields closed."""
    normalized = _json_copy(packet)
    _require(isinstance(normalized, dict), "Native packet must be an object")
    _require(set(normalized) == {
        "answers", "binding", "canonical_record_ids", "canonical_scope_sha256", "complete_source_coverage",
        "coverage_status", "database_used", "factual_authority_verified", "query_result_ids", "repository", "status",
    }, "Native packet contains missing or unexpected top-level fields")
    timestamps: list[str] = []
    binding = normalized.get("binding")
    _require(isinstance(binding, dict), "Native packet binding is missing")
    for key in ("mapping_reviewed_at", "snapshot_as_of"):
        timestamps.append(_parse_timestamp(binding.get(key)))
        binding[key] = "<consistent-review-snapshot>"
    answers = normalized.get("answers")
    _require(isinstance(answers, dict) and set(answers) == {unit_id}, "Native packet answer set differs from the one approved unit")
    row = answers[unit_id]
    _require(isinstance(row, dict) and set(row) == {"answer", "canonical_record_ids", "obligation", "query", "query_result_ids"}, "Native answer wrapper has an unexpected shape")
    answer = row["answer"]
    _require(isinstance(answer, dict), "Native answer must be an object")
    routing = answer.get("routing_metadata")
    _require(isinstance(routing, dict), "Native answer routing metadata is missing")
    timestamps.append(_parse_timestamp(routing.get("review_snapshot_as_of")))
    routing["review_snapshot_as_of"] = "<consistent-review-snapshot>"
    claims = answer.get("claims")
    _require(isinstance(claims, list) and len(claims) == 1, "Native answer must contain exactly one selected claim")
    timestamps.append(_parse_timestamp(claims[0].get("review_snapshot_as_of")))
    claims[0]["review_snapshot_as_of"] = "<consistent-review-snapshot>"
    evidence = answer.get("evidence")
    _require(isinstance(evidence, list) and len(evidence) == citation_count, "Native answer citation count differs from the pinned source projection")
    for item in evidence:
        _require(isinstance(item, dict) and isinstance(item.get("metadata"), dict), "Native citation metadata is malformed")
        metadata = item["metadata"]
        timestamps.append(_parse_timestamp(metadata.get("review_snapshot_as_of")))
        metadata["review_snapshot_as_of"] = "<consistent-review-snapshot>"
    _require(len(set(timestamps)) == 1, "review snapshot timestamps must remain mutually consistent")
    return normalized


def _answer_digest(packet: Mapping[str, Any], *, unit_id: str, citation_count: int) -> str:
    normalized = _normalize_native_packet_timestamps(packet, unit_id=unit_id, citation_count=citation_count)
    return _canonical_hash(normalized)


def _validate_canonical_projection(canonical: Mapping[str, Any], manifest: Mapping[str, Any]) -> None:
    projection = manifest["source_projection"]
    _require(_canonical_hash(canonical) == projection["canonical_semantic_sha256"], "canonical packet digest differs from the accepted Source canonical")
    _require(isinstance(canonical.get("documents"), list), "canonical documents are malformed")
    docs = {row.get("id"): row for row in canonical["documents"] if isinstance(row, Mapping)}
    entities = {row.get("id"): row for row in canonical.get("entities", []) if isinstance(row, Mapping)}
    balances = {row.get("id"): row for row in canonical.get("balances", []) if isinstance(row, Mapping)}
    assertions = {row.get("id"): row for row in canonical.get("assertions", []) if isinstance(row, Mapping)}
    document = docs.get(projection["source_document_id"])
    reporter = entities.get(projection["reporter"]["id"])
    instrument = entities.get(projection["instrument"]["id"])
    child = balances.get(projection["selected_child_balance_id"])
    parent = balances.get(projection["parent_context_balance_id"])
    assertion = assertions.get(projection["unreleased_assertion_id"])
    _require(isinstance(document, Mapping) and isinstance(reporter, Mapping) and isinstance(instrument, Mapping), "accepted Source document or source-local identities are absent")
    _require(isinstance(child, Mapping) and isinstance(parent, Mapping) and isinstance(assertion, Mapping), "accepted Source child, parent context, or unreleased relation is absent")
    _require(document.get("source_version_id") == projection["source_version_id"], "Source document version changed")
    _require(document.get("ticker") is None, "Source document ticker must remain null")
    _require(document.get("reporting_entity_id") == reporter["id"], "Source reporter binding changed")
    _require(reporter.get("name_raw") == projection["reporter"]["name_raw"], "Source reporter name changed")
    _require(reporter.get("identity_status") == "source_scoped" and reporter.get("existing_entity_ids") == [], "reporter was promoted beyond its source-local identity")
    _require(instrument.get("name_raw") == projection["instrument"]["name_raw"], "Source instrument name changed")
    _require(instrument.get("identity_status") == "source_scoped" and instrument.get("existing_entity_ids") == [], "instrument was promoted beyond its source-local identity")
    _require(child.get("record_type") == "balance" and child.get("balance_type") == "debt_instrument_holding", "selected Source record is no longer the accepted balance type")
    _require(child.get("reporting_entity_id") == reporter["id"] and child.get("instrument_id") == instrument["id"], "selected balance actors changed")
    _require(child.get("as_of") == projection["as_of"] and child.get("reporting_scope") == "unknown", "selected balance date or scope changed")
    _require(child.get("component_of_ids") == [parent["id"]], "selected component no longer points to the nonanswer parent context")
    _require(parent.get("record_type") == "balance" and parent.get("id") not in {child["id"], assertion["id"]}, "parent context identity is malformed")
    _require(assertion.get("record_type") == "assertion", "unreleased relation is malformed")
    amount = child.get("amounts")
    _require(isinstance(amount, list) and len(amount) == 1, "selected component must contain its single reviewed amount")
    _require(amount[0].get("raw_value") == projection["amount"]["raw_value"], "selected Source amount changed")
    _require(amount[0].get("value") == projection["amount"]["value"], "selected Source amount normalization changed")
    _require(amount[0].get("unit") == projection["amount"]["unit"] and amount[0].get("measurement_basis") == projection["amount"]["measurement_basis"], "selected Source amount unit or basis changed")
    _require(amount[0].get("aggregation_role") == "component" and amount[0].get("component_of_ids") == [parent["id"]], "selected amount was promoted from component scope")
    _require(child.get("evidence_ids") == projection["selected_source_evidence_ids"], "selected Source evidence membership changed")


def _validate_citations(canonical: Mapping[str, Any], answer: Mapping[str, Any], manifest: Mapping[str, Any]) -> None:
    projection = manifest["source_projection"]
    expected = {item["evidence_id"]: item for item in projection["citations"]}
    evidence_by_id = {row.get("id"): row for row in canonical.get("evidences", []) if isinstance(row, Mapping)}
    answer_cites = answer.get("evidence")
    _require(isinstance(answer_cites, list) and len(answer_cites) == len(expected), "answer citations do not match the approved leaf count")
    _require({item.get("evidence_id") for item in answer_cites if isinstance(item, Mapping)} == set(expected), "answer cites a different source-leaf set")
    for citation in answer_cites:
        _require(isinstance(citation, Mapping), "answer citation is malformed")
        evidence_id = citation.get("evidence_id")
        leaf = evidence_by_id.get(evidence_id)
        contract = expected.get(evidence_id)
        metadata = citation.get("metadata")
        _require(isinstance(leaf, Mapping) and isinstance(contract, Mapping) and isinstance(metadata, Mapping), "answer citation cannot be resolved to its pinned Source leaf")
        _require(citation.get("source_type") == "reviewed_canonical_evidence", "answer citation source type changed")
        _require(citation.get("claim_scope") == projection["selected_child_balance_id"], "citation scope is not the selected child")
        for field in ("excerpt_raw", "source_locator_raw", "source_chunk_id", "physical_page_start", "physical_page_end", "printed_page_label", "page_number_scheme", "source_document_id", "source_version_id", "source_observed_as_of", "source_known_as_of", "source_publication_at", "valid_from", "valid_to", "source_time_basis", "line_start", "line_end"):
            _require(metadata.get(field) == contract.get(field), f"citation {evidence_id} differs from pinned field {field}")
        _require(metadata.get("manual_visual_transcription") is True, "manual visual transcription provenance was lost")
        _require(metadata.get("physical_page_start") == 19 and metadata.get("physical_page_end") == 19 and metadata.get("printed_page_label") == "18", "citation page labels changed")
        _require(metadata.get("line_start") is None and metadata.get("line_end") is None, "a line locator was invented for the scan transcription")
        _require(not any("bbox" in str(key).casefold() for key in metadata), "a bounding box was invented for the scan transcription")
        _require(leaf.get("excerpt_raw") == metadata.get("excerpt_raw") and leaf.get("source_locator_raw") == metadata.get("source_locator_raw"), "citation text or locator differs from its Source leaf")
        _require(leaf.get("source_document_id") == projection["source_document_id"], "citation moved outside the accepted source document")


def _validate_answer_projection(canonical: Mapping[str, Any], packet: Mapping[str, Any], manifest: Mapping[str, Any]) -> dict[str, Any]:
    contract = manifest["packet_contract"]
    unit_id = manifest["unit_id"]
    _require(set(packet) == set(contract["outer_keys"]), "Native packet contains missing or extra top-level fields")
    for key, value in contract["outer_values"].items():
        _require(packet.get(key) == value, f"Native packet field {key} differs from the accepted unit")
    _require(packet.get("canonical_record_ids") == [manifest["source_projection"]["selected_child_balance_id"]], "Native packet selects another canonical record")
    answer_rows = packet.get("answers")
    _require(isinstance(answer_rows, Mapping) and set(answer_rows) == {unit_id}, "Native packet answer set differs from the accepted unit")
    answer_row = answer_rows[unit_id]
    _require(isinstance(answer_row, Mapping) and set(answer_row) == {"answer", "canonical_record_ids", "obligation", "query", "query_result_ids"}, "Native answer wrapper differs from the accepted unit")
    answer = answer_row["answer"]
    _require(isinstance(answer, Mapping), "Native answer is malformed")
    _require(answer.get("state") == "full" and answer.get("degradation") is None, "selected point obligation was degraded")
    _require(answer.get("text") == manifest["answer_contract"]["exact_text"], "answer text differs from the accepted bounded disclosure")
    claims = answer.get("claims")
    _require(isinstance(claims, list) and len(claims) == 1, "answer must contain only the released child balance")
    claim = claims[0]
    projection = manifest["source_projection"]
    _require(claim.get("canonical_record_id") == projection["selected_child_balance_id"], "claim is not the accepted child balance")
    _require(claim.get("record_type") == "balance" and claim.get("balance_type") == "debt_instrument_holding", "claim type changed")
    _require(claim.get("source_document_id") == projection["source_document_id"] and claim.get("source_version_id") == projection["source_version_id"], "claim source binding changed")
    _require(claim.get("subject_id") == projection["reporter"]["id"] and claim.get("reporting_entity_name") == projection["reporter"]["name_raw"], "claim reporter changed")
    _require(claim.get("instrument_id") == projection["instrument"]["id"] and claim.get("object_name") == projection["instrument"]["name_raw"], "claim instrument changed")
    _require(claim.get("object_code_raw_as_printed") == projection["printed_bond_code"], "printed bond code changed")
    _require(claim.get("parent_category_raw") == projection["parent_category_raw"], "parent category changed")
    _require(claim.get("as_of") == projection["as_of"] and claim.get("source_observed_as_of") == projection["as_of"], "point date changed")
    _require(claim.get("ticker") is None, "claim must not infer a ticker")
    _require(claim.get("source_known_as_of") is None and claim.get("source_publication_at") is None, "unknown Source clocks were promoted")
    _require(claim.get("valid_from") is None and claim.get("valid_to") is None, "point observation was promoted to continuous validity")
    _require(claim.get("reporting_scope") == "unknown", "unknown reporting scope was promoted")
    _require(claim.get("source_authority_status") == "NOT_VERIFIED" and claim.get("factual_authority_verified") is False, "source authority was promoted")
    _require(claim.get("coverage_status") == "partial" and claim.get("complete_source_coverage") is False, "partial Source coverage was promoted")
    _require(claim.get("component_of_ids") == [projection["parent_context_balance_id"]], "child component hierarchy changed")
    _require(claim.get("canonical_record_id") != projection["parent_context_balance_id"] and claim.get("canonical_record_id") != projection["unreleased_assertion_id"], "parent or unreleased assertion became the answer")
    amounts = claim.get("amounts")
    _require(isinstance(amounts, list) and len(amounts) == 1, "answer amount count changed")
    amount = amounts[0]
    expected_amount = projection["amount"]
    for field in ("raw_value", "value", "unit", "measurement_basis", "period", "aggregation_role", "component_of_ids"):
        _require(amount.get(field) == expected_amount.get(field), f"answer amount field {field} changed")
    _require(expected_amount["unit"] == "VND", "approved amount unit is not VND")
    _validate_citations(canonical, answer, manifest)
    return dict(answer)


def load_profile(manifest_path: str | Path, *, expected_sha256: str) -> dict[str, Any]:
    path = Path(manifest_path)
    try:
        raw = path.read_bytes()
        observed = _sha256(raw)
        manifest = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ContractRefusal("candidate data manifest cannot be loaded") from exc
    _require(observed == expected_sha256.lower(), "candidate data manifest digest mismatch")
    _require(isinstance(manifest, dict) and manifest.get("schema") == "tc03-chat-approved-data/1", "unsupported TC03 data manifest")
    artifacts = manifest.get("artifact_pins")
    _require(isinstance(artifacts, Mapping) and artifacts, "candidate data manifest has no artifact pins")
    loaded: dict[str, dict[str, Any]] = {}
    for name, pin in artifacts.items():
        _require(isinstance(pin, Mapping) and isinstance(pin.get("path"), str) and isinstance(pin.get("sha256"), str), f"artifact pin {name} is malformed")
        payload, actual = _read_pinned_artifact(pin)
        _require(actual == pin["sha256"].lower(), f"pinned artifact hash mismatch: {name}")
        loaded[name] = payload
    _validate_formal_links(manifest, loaded)
    profile = {"manifest": manifest, "artifacts": loaded, "manifest_sha256": observed}
    canonical = loaded["native_canonical"]
    native_answers = loaded["native_answers"]
    _validate_canonical_projection(canonical, manifest)
    _validate_answer_projection(canonical, native_answers, manifest)
    _require(_canonical_hash(canonical) == manifest["source_projection"]["canonical_semantic_sha256"], "accepted canonical semantic hash mismatch")
    _require(_answer_digest(native_answers, unit_id=manifest["unit_id"], citation_count=manifest["source_projection"]["citation_count"]) == manifest["answer_contract"]["normalized_native_packet_sha256"], "accepted Native packet digest mismatch")
    return profile


def _validate_formal_links(manifest: Mapping[str, Any], loaded: Mapping[str, Mapping[str, Any]]) -> None:
    formal = loaded["formal_native_acceptance"]
    _require(formal.get("status") == "ACCEPTED_ONE_GENUINE_SOURCE_LOCAL_ORIGINAL_COST_HOLDING_POINT", "formal Native acceptance is not the accepted one-point unit")
    for flag in ("database_used", "live_applied", "factual_authority_verified", "human_direct_fact_approval", "complete_source_coverage", "whole_code_accepted", "whole_group_accepted", "whole_package_accepted"):
        _require(formal.get(flag) is False, f"formal acceptance status field {flag} changed")
    _require(formal.get("source_authority_status") == "NOT_VERIFIED" and formal.get("accepted_unit_count") == 1, "formal acceptance authority or count changed")
    refs = {
        "source_acceptance": "source_acceptance", "ordinary_source_review": "ordinary_review_index",
        "native_cli_gate": "native_cli_gate", "actual_receipt": "native_receipt",
        "actual_canonical": "native_canonical", "actual_answers": "native_answers",
    }
    for formal_key, artifact_key in refs.items():
        ref = formal.get(formal_key)
        pin = manifest["artifact_pins"][artifact_key]
        _require(isinstance(ref, Mapping) and Path(ref.get("path", "")).resolve() == Path(pin["path"]).resolve() and ref.get("sha256") == pin["sha256"], f"formal acceptance link {formal_key} differs from the manifest pin")
    _require(formal.get("freeze", {}).get("sha256") == manifest["artifact_pins"]["native_freeze"]["sha256"], "formal accepted freeze differs from the manifest")
    source_acceptance = loaded["source_acceptance"]
    _require(source_acceptance.get("status") == "ACCEPTED_ONE_BOUNDED_SOURCE_NORMALIZATION", "Source normalization acceptance is not the reviewed bounded unit")
    source_canonical_ref = source_acceptance.get("actual_canonical", {})
    source_canonical_pin = manifest["artifact_pins"]["source_canonical"]
    native_canonical_pin = manifest["artifact_pins"]["native_canonical"]
    _require(isinstance(source_canonical_ref, Mapping) and Path(source_canonical_ref.get("path", "")).resolve() == Path(source_canonical_pin["path"]).resolve() and source_canonical_ref.get("sha256") == source_canonical_pin["sha256"], "Source acceptance does not pin the declared canonical artifact")
    _require(source_canonical_pin["sha256"] == native_canonical_pin["sha256"] == manifest["source_projection"]["canonical_raw_sha256"], "Source and Native canonical bytes differ")
    gate = loaded["native_cli_gate"]
    _require(gate.get("status") == "PASS" and gate.get("actual_cli_authorized") is True and gate.get("database_write_authorized") is False and gate.get("live_apply_authorized") is False, "Native CLI gate semantics changed")
    expected_query = manifest["approved_native_query"]
    for key in ("native_config", "native_actual_config"):
        config = loaded[key]
        _require(config.get("queries") == [expected_query], f"{key} query differs from the approved original caller contract")
        _require(config.get("entrypoint_pin", {}).get("sha256") == manifest["artifact_pins"]["native_entrypoint"]["sha256"], f"{key} entrypoint pin differs from the accepted code")
    receipt = loaded["native_receipt"]
    _require(receipt.get("configuration", {}).get("queries") == [expected_query], "actual Native receipt query differs from the approved original caller contract")
    _require(receipt.get("status") == "PASS" and receipt.get("validation_status") == "PASS" and receipt.get("admission", {}).get("status") == "ADMITTED", "actual Native receipt is not admitted")
    _require(receipt.get("canonical_sha256") == manifest["source_projection"]["canonical_semantic_sha256"], "actual Native receipt canonical digest changed")
    _require(receipt.get("execution_trace", {}).get("native_answer_called") is True, "accepted actual Native answer was not called")


def validate_original_caller(request: Mapping[str, Any], profile: Mapping[str, Any]) -> dict[str, Any]:
    _require(isinstance(request, Mapping), "caller request must be an object")
    manifest = profile["manifest"]
    caller = manifest["caller_contract"]
    approved_query = manifest["approved_native_query"]
    allowed = set(caller["allowed_request_keys"])
    _require(set(request).issubset(allowed), "caller supplied an unsupported query field")
    observed_texts = [request[key] for key in ("text", "query_text") if key in request]
    _require(observed_texts, "caller text is required")
    expected_text = caller["exact_original_text"]
    normalized_expected = _normalized_caller_text(expected_text)
    for text in observed_texts:
        _require(_normalized_caller_text(text) == normalized_expected, "caller wording differs from the exact approved source-bounded question")
    if "ticker" in request:
        ticker = request["ticker"]
        _require(ticker is None or isinstance(ticker, str), "ticker must be absent or blank for this source")
        _require(not _normalized_caller_text(ticker) if isinstance(ticker, str) else True, "a nonempty ticker cannot be added to this tickerless Source")
    for key, value in request.items():
        if key in {"text", "query_text", "ticker"}:
            continue
        _require(key in approved_query and value == approved_query[key], f"caller selector {key} differs from the accepted query")
    _require(approved_query.get("ticker") == "", "pinned Native query unexpectedly assigns a ticker")
    return {
        "status": "PASS",
        "unit_id": manifest["unit_id"],
        "validated_original_text": expected_text,
        "native_query": copy.deepcopy(dict(approved_query)),
    }


def validate_native_packet(canonical: Mapping[str, Any], native_answers: Mapping[str, Any], profile: Mapping[str, Any]) -> dict[str, Any]:
    manifest = profile["manifest"]
    _validate_canonical_projection(canonical, manifest)
    observed_digest = _answer_digest(native_answers, unit_id=manifest["unit_id"], citation_count=manifest["source_projection"]["citation_count"])
    _require(observed_digest == manifest["answer_contract"]["normalized_native_packet_sha256"], "Native packet differs from the closed accepted answer projection")
    return _validate_answer_projection(canonical, native_answers, manifest)
