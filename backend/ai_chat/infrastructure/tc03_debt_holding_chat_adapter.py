"""Closed Chat adapter for one reviewed, tickerless TC03 point disclosure."""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from ai_chat.infrastructure.tc03_debt_holding_chat_contract import (
    ContractRefusal,
    _canonical_bytes,
    load_profile,
    validate_native_packet,
    validate_original_caller,
)


CONCEPT_ID = "g2_tc03_named_debt_holding_point"
MANIFEST_FILENAME = "candidate_tc03_hgm_debt_holding_chat_manifest001.json"
DATA_MANIFEST_SHA256 = "ade6185df0bb15b11b2b12a6903be7681c16561fd1eb621e09dfada804f1cfce"
DATA_HELPER_SHA256 = "c5edce4bb25b0ce1cc6a0ef8be35aa9361a6c5a9908d877a7a00e7409afbf921"


class TC03ChatError(ValueError):
    """A request or packet is outside the one pinned TC03 disclosure."""


def _registry_rule() -> dict[str, Any]:
    from ai_chat.infrastructure.g2_ui_manifest_registry import approved_chat_unit_rule

    rule = approved_chat_unit_rule(filename=MANIFEST_FILENAME)
    storage = rule.get("storage_partition") if isinstance(rule, dict) else None
    if (
        not isinstance(rule, dict)
        or rule.get("g2_tc03_debt_holding_chat") is not True
        or rule.get("chat_data_manifest_sha256") != DATA_MANIFEST_SHA256
        or rule.get("chat_data_helper_sha256") != DATA_HELPER_SHA256
        or rule.get("native_ticker") is not None
        or rule.get("ticker") != "TC03"
        or rule.get("report_type") != "g2_test_snapshot_tc03_debt_holding"
        or rule.get("consolidated") is not True
        or rule.get("reporting_scope") != "unknown"
        or rule.get("source_reporting_scope") != "unknown"
        or rule.get("storage_period_end_is_semantic") is not False
        or rule.get("storage_consolidated_is_semantic") is not False
        or not isinstance(storage, dict)
        or storage.get("storage_partition_ticker") != rule.get("ticker")
        or storage.get("report_type") != rule.get("report_type")
        or storage.get("corpus_id") != rule.get("test_corpus_id")
        or storage.get("consolidated") is not True
        or storage.get("period_end_is_semantic") is not False
        or storage.get("consolidated_is_semantic") is not False
        or storage.get("ticker_is_source_or_entity_identifier") is not False
        or not isinstance(rule.get("staging_authorization_path"), str)
        or len(str(rule.get("staging_authorization_sha256") or "")) != 64
        or tuple(rule.get("business_codes") or ()) != ("TC03",)
    ):
        raise TC03ChatError("tc03_manifest_rule_missing_or_invalid")
    return rule


def _same_rule(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    fields = (
        "filename", "manifest_path", "sha256", "ticker", "native_ticker",
        "business_codes", "unit_key", "g2_tc03_debt_holding_chat", "report_type",
        "consolidated", "reporting_scope", "source_reporting_scope",
        "storage_period_end", "storage_period_end_is_semantic",
        "storage_consolidated_is_semantic", "storage_partition",
        "staging_authorization_path", "staging_authorization_sha256",
        "chat_data_manifest_path", "chat_data_manifest_sha256", "chat_data_helper_sha256",
        "canonical_sha256", "source_sha256", "selected_record_ids",
    )
    return all(left.get(key) == right.get(key) for key in fields)


@lru_cache(maxsize=1)
def _load_registered_profile() -> tuple[dict[str, Any], dict[str, Any]]:
    rule = _registry_rule()
    helper_path = Path(__file__).with_name("tc03_debt_holding_chat_contract.py")
    try:
        helper_sha = hashlib.sha256(helper_path.read_bytes()).hexdigest()
    except OSError as exc:
        raise TC03ChatError("tc03_data_helper_unavailable") from exc
    if helper_sha != DATA_HELPER_SHA256:
        raise TC03ChatError("tc03_data_helper_hash_mismatch")
    path = Path(str(rule.get("chat_data_manifest_path") or ""))
    if not path.is_file() or str(rule.get("chat_data_manifest_sha256") or "").lower() != DATA_MANIFEST_SHA256:
        raise TC03ChatError("tc03_data_manifest_pin_missing")
    try:
        profile = load_profile(path, expected_sha256=DATA_MANIFEST_SHA256)
    except (ContractRefusal, OSError, ValueError, TypeError) as exc:
        raise TC03ChatError("tc03_data_profile_refused") from exc
    manifest = profile["manifest"]
    projection = manifest["source_projection"]
    query = manifest["approved_native_query"]
    if (
        manifest.get("unit_id") != rule.get("unit_key")
        or query.get("business_code") != "TC03"
        or query.get("record_type") != "balance"
        or query.get("balance_type") != "debt_instrument_holding"
        or query.get("ticker") != ""
        or projection.get("source_ticker") is not None
        or tuple(rule.get("selected_record_ids") or ()) != (projection.get("selected_child_balance_id"),)
        or rule.get("canonical_sha256") != manifest["artifact_pins"]["native_canonical"]["sha256"]
        or projection.get("source_version_id") != "public-pdf-sha256-" + str(rule.get("source_sha256") or "")
    ):
        raise TC03ChatError("tc03_registry_profile_binding_invalid")
    return rule, profile


def _caller_request(
    *, text: str, ticker: str | None, structured: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    request: dict[str, Any] = {"text": text}
    if ticker not in (None, ""):
        request["ticker"] = ticker
    if structured:
        request.update(structured)
    return request


def exact_original_caller_packet(
    *, text: str, explicit_payload_ticker: str | None, known_as_of: Any,
    prior_context: Mapping[str, Any] | None, explicit_payload_capability_id: str | None = None,
    explicit_payload_requested_tickers: Any = None, payload: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Validate the caller before identifier or ticker extraction can rewrite it."""
    if (
        explicit_payload_ticker not in (None, "")
        or known_as_of not in (None, "")
        or explicit_payload_capability_id not in (None, "")
        or explicit_payload_requested_tickers not in (None, (), [])
    ):
        return None
    context = prior_context if isinstance(prior_context, Mapping) else {}
    if (
        context.get("ticker") not in (None, "")
        or context.get("intent_context")
        or context.get("requested_tickers") not in (None, (), [])
        or context.get("resolved_query_text")
        or context.get("intent_unresolved_entity")
        or context.get("capability_id")
    ):
        return None
    rule, profile = _load_registered_profile()
    structured = dict(payload or {})
    # The repository adds service_plan after the HTTP request is admitted; it
    # is entitlement metadata, not a caller selector for this source-bound
    # question. Remove only that server-owned transport field before checking
    # the caller's closed structured-query contract.
    for key in (
        "text", "query_text", "ticker", "known_as_of", "requested_tickers",
        "capability_id", "locale", "service_plan",
    ):
        structured.pop(key, None)
    request = _caller_request(text=text, ticker=explicit_payload_ticker, structured=structured)
    try:
        validate_original_caller(request, profile)
    except (ContractRefusal, KeyError, TypeError, ValueError):
        return None
    return rule, profile


def source_tickerless_context_profile(request: Any) -> tuple[dict[str, Any], dict[str, Any]] | None:
    context = getattr(request, "context", None)
    if not isinstance(context, dict) or context.get("g2_tc03_source_tickerless") is not True:
        return None
    if (
        getattr(request, "capability_id", None) not in (None, "")
        or getattr(request, "known_as_of", None) not in (None, "")
        or getattr(request, "ticker", None) not in (None, "")
        or context.get("g2_tc03_original_payload_ticker") not in (None, "")
        or context.get("g2_tc03_original_known_as_of") not in (None, "")
        or context.get("requested_tickers") not in (None, (), [])
        or context.get("ticker") not in (None, "")
        or context.get("intent_context")
        or context.get("resolved_query_text")
    ):
        return None
    return exact_original_caller_packet(
        text=str(getattr(request, "text", "")),
        explicit_payload_ticker=context.get("g2_tc03_original_payload_ticker"),
        known_as_of=context.get("g2_tc03_original_known_as_of"),
        prior_context={},
    )


def source_tickerless_query_profile(text: str, ticker: str | None) -> tuple[dict[str, Any], dict[str, Any]] | None:
    if ticker not in (None, ""):
        return None
    return exact_original_caller_packet(
        text=text, explicit_payload_ticker=ticker, known_as_of=None, prior_context={},
    )


def validate_normalized_obligation(obligation: Any, *, text: str, ticker: str | None = None):
    pair = source_tickerless_query_profile(text, ticker)
    if pair is None:
        return None
    rule, profile = pair
    requirements = getattr(obligation, "requirements", None)
    query = profile["manifest"]["approved_native_query"]
    try:
        from datetime import date

        expected_day = date.fromisoformat(str(query["as_of"]))
    except (KeyError, TypeError, ValueError):
        return None
    if (
        requirements is None
        or getattr(obligation, "kind", None) != "document_fact"
        or getattr(obligation, "concept_id", None) != CONCEPT_ID
        or getattr(obligation, "operation", None) != "lookup"
        or getattr(obligation, "fetch_all", True) is not False
        or getattr(obligation, "answer_role", None) != "direct"
        or tuple(getattr(obligation, "entities", ()) or ())
        or tuple(getattr(obligation, "relation_predicates", ()) or ())
        or str(getattr(obligation, "query_text", "")) != text
        or tuple(getattr(requirements, "required_concepts", ()) or ()) != (CONCEPT_ID,)
        or getattr(requirements, "qualitative_concept", None) != CONCEPT_ID
        or getattr(requirements, "operation", None) != "lookup"
        or getattr(requirements, "period_kind", None) != "point"
        or str(getattr(requirements, "requested_period", ""))[:10] != expected_day.isoformat()
        or tuple(getattr(requirements, "requested_periods", ()) or ())
        or getattr(requirements, "requested_period_from", None) is not None
        or getattr(requirements, "requested_period_to", None) is not None
        or getattr(requirements, "requested_scope", None) is not None
        or getattr(requirements, "completeness_required", False)
        or getattr(requirements, "knowledge_as_of", None) not in (None, "")
        or getattr(requirements, "requested_unit", None) != "VND"
        or getattr(requirements, "metric_keys", ())
        or getattr(requirements, "facets", ())
        or getattr(requirements, "unresolved", ())
    ):
        return None
    return rule, profile


def validate_obligation(request: Any, obligation: Any):
    if source_tickerless_context_profile(request) is None:
        return None
    return validate_normalized_obligation(
        obligation, text=str(getattr(request, "text", "")), ticker=getattr(request, "ticker", None),
    )


def build_answer_from_worker(*, rule: Mapping[str, Any], profile: Mapping[str, Any], native_packet: Mapping[str, Any], obligation_id: str):
    from ai_chat.domain.contracts import Answer, EvidenceReceipt

    current_rule, current_profile = _load_registered_profile()
    if not _same_rule(rule, current_rule) or current_profile["manifest_sha256"] != profile["manifest_sha256"]:
        raise TC03ChatError("tc03_registered_profile_changed")
    canonical = profile["artifacts"]["native_canonical"]
    answer = validate_native_packet(canonical, native_packet, profile)
    expected = profile["manifest"]["source_projection"]
    unit_id = profile["manifest"]["unit_id"]
    if not isinstance(native_packet, Mapping) or native_packet.get("status") != "PASS":
        raise TC03ChatError("tc03_native_packet_status_invalid")
    claim = deepcopy(answer["claims"][0])
    claim.update({
        "g2_test_snapshot": True,
        "test_business_code": "TC03",
        "test_unit_key": unit_id,
        "test_manifest_sha256": str(rule["sha256"]).lower(),
        "test_source_document_id": expected["source_document_id"],
        "test_source_version_id": expected["source_version_id"],
        "concept_id": CONCEPT_ID,
        "g2_tc03_native_answer_text": answer["text"],
        "g2_tc03_binding": {
            "manifest_filename": MANIFEST_FILENAME,
            "manifest_sha256": str(rule["sha256"]).lower(),
            "chat_data_manifest_sha256": profile["manifest_sha256"],
            "native_packet_sha256": profile["manifest"]["answer_contract"]["normalized_native_packet_sha256"],
            "source_document_id": expected["source_document_id"],
            "source_version_id": expected["source_version_id"],
            "selected_child_balance_id": expected["selected_child_balance_id"],
        },
    })
    receipts = []
    for item in answer["evidence"]:
        evidence_id = str(item["evidence_id"])
        metadata = dict(item.get("metadata") or {})
        metadata.update({
            "g2_test_snapshot": True,
            "g2_source_scoped_evidence_id": evidence_id,
            "source_evidence_id": evidence_id,
        })
        receipts.append(EvidenceReceipt(
            evidence_id=evidence_id,
            source_type=str(item.get("source_type") or ""),
            source_ref=str(item.get("source_ref") or ""),
            claim_scope=str(item.get("claim_scope") or ""),
            metadata=metadata,
        ))
    return Answer(
        state="partial",
        text=str(answer["text"]),
        capability_id=str(answer.get("capability_id") or "tc03-typed-debt-instrument"),
        claims=(claim,),
        evidence=tuple(receipts),
        degradation=answer.get("degradation"),
        routing_metadata={
            **dict(answer.get("routing_metadata") or {}),
            "g2_test_snapshot": True,
            "test_business_code": "TC03",
            "test_unit_key": unit_id,
            "test_manifest_sha256": str(rule["sha256"]).lower(),
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "coverage_status": "partial",
            "complete_source_coverage": False,
            "native_database_used": False,
        },
    )


def validate_chat_claim_and_receipts(claim: Mapping[str, Any], receipts: tuple[Any, ...], *, rule: Mapping[str, Any], profile: Mapping[str, Any], expected_obligation_id: str | None = None) -> bool:
    """Validate a delivered claim and citations against the whole pinned answer projection."""
    try:
        current_rule, current_profile = _load_registered_profile()
        if not _same_rule(rule, current_rule) or current_profile["manifest_sha256"] != profile["manifest_sha256"]:
            return False
        packet = profile["artifacts"]["native_answers"]
        native_answer = validate_native_packet(profile["artifacts"]["native_canonical"], packet, profile)
        source_ids = [str(item["evidence_id"]) for item in native_answer["evidence"]]
        by_source: dict[str, Any] = {}
        for receipt in receipts:
            evidence_id = getattr(receipt, "evidence_id", None) if not isinstance(receipt, Mapping) else receipt.get("evidence_id")
            metadata = getattr(receipt, "metadata", {}) if not isinstance(receipt, Mapping) else receipt.get("metadata", {})
            source_id = str((metadata or {}).get("source_evidence_id") or evidence_id or "")
            if not source_id or source_id in by_source:
                return False
            by_source[source_id] = receipt
        if len(source_ids) != 11 or set(by_source) != set(source_ids):
            return False
        step_sets: set[tuple[str, ...]] = set()
        remapped: dict[str, str] = {}
        expected_receipts: list[tuple[str, Any]] = []
        for source_id in source_ids:
            actual = by_source[source_id]
            metadata = dict(getattr(actual, "metadata", {}) or {})
            steps = metadata.get("g2_execution_step_ids")
            if (
                metadata.get("g2_test_snapshot") is not True
                or metadata.get("g2_source_scoped_evidence_id") != source_id
                or metadata.get("source_evidence_id") != source_id
                or not isinstance(steps, (list, tuple))
                or not 1 <= len(steps) <= 2
                or not all(isinstance(value, str) and value for value in steps)
                or metadata.get("g2_execution_step_id") != steps[-1]
            ):
                return False
            step_sets.add(tuple(steps))
            target = source_id
            for step in steps:
                target = "execution:" + hashlib.sha256(f"{step}|{target}".encode("utf-8")).hexdigest()[:40]
            if getattr(actual, "evidence_id", None) != target:
                return False
            remapped[source_id] = target
            expected_receipts.append((source_id, actual))
        if len(step_sets) != 1:
            return False
        native_claim = deepcopy(native_answer["claims"][0])
        native_claim.update({
            "g2_test_snapshot": True,
            "test_business_code": "TC03",
            "test_unit_key": profile["manifest"]["unit_id"],
            "test_manifest_sha256": str(rule["sha256"]).lower(),
            "test_source_document_id": profile["manifest"]["source_projection"]["source_document_id"],
            "test_source_version_id": profile["manifest"]["source_projection"]["source_version_id"],
            "concept_id": CONCEPT_ID,
            "g2_tc03_native_answer_text": native_answer["text"],
            "g2_tc03_binding": {
                "manifest_filename": MANIFEST_FILENAME,
                "manifest_sha256": str(rule["sha256"]).lower(),
                "chat_data_manifest_sha256": profile["manifest_sha256"],
                "native_packet_sha256": profile["manifest"]["answer_contract"]["normalized_native_packet_sha256"],
                "source_document_id": profile["manifest"]["source_projection"]["source_document_id"],
                "source_version_id": profile["manifest"]["source_projection"]["source_version_id"],
                "selected_child_balance_id": profile["manifest"]["source_projection"]["selected_child_balance_id"],
            },
            "verification_status": "verified",
        })
        if expected_obligation_id is not None:
            native_claim["obligation_id"] = expected_obligation_id
        native_claim["evidence_ids"] = [remapped[item] for item in source_ids]
        amounts = native_claim.get("amounts")
        if not isinstance(amounts, list) or len(amounts) != 1:
            return False
        amounts[0] = dict(amounts[0])
        raw_amount_ids = list(native_answer["claims"][0]["amounts"][0].get("evidence_ids") or ())
        amounts[0]["evidence_ids"] = [remapped[str(item)] for item in raw_amount_ids]
        for key in ("source_lineage_evidence_ids",):
            if isinstance(amounts[0].get(key), list):
                amounts[0][key] = [remapped.get(str(item), item) for item in amounts[0][key]]
            if isinstance(native_claim.get(key), list):
                native_claim[key] = [remapped.get(str(item), item) for item in native_claim[key]]
        if _canonical_bytes(dict(claim)) != _canonical_bytes(native_claim):
            return False
        for source_id, actual in expected_receipts:
            native = next(item for item in native_answer["evidence"] if item["evidence_id"] == source_id)
            steps = next(iter(step_sets))
            expected_metadata = dict(native.get("metadata") or {})
            expected_metadata.update({
                "g2_test_snapshot": True,
                "g2_source_scoped_evidence_id": source_id,
                "source_evidence_id": source_id,
                "g2_execution_step_ids": list(steps),
                "g2_execution_step_id": steps[-1],
            })
            expected_receipt = {
                "evidence_id": remapped[source_id], "source_type": native.get("source_type"),
                "source_ref": native.get("source_ref"), "claim_scope": native.get("claim_scope"),
                "metadata": expected_metadata,
            }
            actual_receipt = {
                "evidence_id": getattr(actual, "evidence_id", None),
                "source_type": getattr(actual, "source_type", None),
                "source_ref": getattr(actual, "source_ref", None),
                "claim_scope": getattr(actual, "claim_scope", None),
                "metadata": dict(getattr(actual, "metadata", {}) or {}),
            }
            if _canonical_bytes(expected_receipt) != _canonical_bytes(actual_receipt):
                return False
        return True
    except (AttributeError, ContractRefusal, KeyError, TypeError, ValueError):
        return False
