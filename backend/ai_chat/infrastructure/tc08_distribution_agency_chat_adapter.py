from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import hashlib
import json
import unicodedata
from pathlib import Path
from typing import Any, Mapping

from ai_chat.infrastructure.tc08_distribution_agency_chat_contract import (
    ContractRefusal,
    _canonical_bytes,
    load_profile,
    validate_native_packet,
    validate_original_caller,
)

CONCEPT_ID = "g2_tc08_distribution_agency_chat"
MANIFEST_FILENAME = "candidate_tc08_distribution_agency_chat_product_manifest001.json"
PRODUCT_MANIFEST_SHA256 = "babb36b11de20d5d5363e5923995042b3c5962e1f46f7c29c28e97fc9aae954c"
DATA_MANIFEST_SHA256 = "d5a1244dfce22bd925fd9163d2997244e6afc3a3d549ed1599e38c815c00b3e3"
DATA_HELPER_SHA256 = "9235defb59e7f9dba1e35d989113e0d108ac8b421d71d231ac608c187134c539"
STAGE_AUTHORIZATION_SHA256 = "da74821430122d23f9c65e219be9122b95c5174dc2fd83333876aa55bcb3fac8"


class TC08ChatError(ValueError):
    pass


def _normalized_text(value: Any) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


def _project_root() -> Path:
    from django.conf import settings
    return Path(settings.BASE_DIR).resolve().parent


def _read_pinned(path_value: str, expected_sha: str, label: str) -> bytes:
    path = Path(path_value)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise TC08ChatError(f"tc08_{label}_unavailable") from exc
    if hashlib.sha256(raw).hexdigest() != expected_sha:
        raise TC08ChatError(f"tc08_{label}_sha_mismatch")
    return raw


def _registry_rule() -> dict[str, Any]:
    from ai_chat.infrastructure.g2_ui_manifest_registry import approved_chat_unit_rule

    rule = approved_chat_unit_rule(filename=MANIFEST_FILENAME, sha256=PRODUCT_MANIFEST_SHA256)
    storage = rule.get("storage_partition") if isinstance(rule, dict) else None
    if (
        not isinstance(rule, dict)
        or rule.get("g2_tc08_distribution_agency_chat") is not True
        or rule.get("sha256") != PRODUCT_MANIFEST_SHA256
        or rule.get("ticker") != "TC08"
        or rule.get("native_ticker") is not None
        or tuple(rule.get("business_codes") or ()) != ("TC08",)
        or rule.get("unit_key") != "tc08_hpg_source_local_distribution_agency_one_offering"
        or rule.get("report_type") != "g2_test_snapshot_tc08_distribution_agency"
        or rule.get("test_corpus_id") != "g2-bounded-chat-test-20261007"
        or rule.get("consolidated") is not True
        or rule.get("reporting_scope") != "unknown"
        or rule.get("source_reporting_scope") != "unknown"
        or rule.get("storage_period_end_is_semantic") is not False
        or rule.get("storage_consolidated_is_semantic") is not False
        or not isinstance(storage, dict)
        or storage.get("tenant_key") != "public"
        or storage.get("corpus_id") != rule.get("test_corpus_id")
        or storage.get("storage_partition_ticker") != "TC08"
        or storage.get("report_type") != rule.get("report_type")
        or storage.get("period_end_value") != "2026-10-07"
        or storage.get("period_end_is_semantic") is not False
        or storage.get("consolidated") is not True
        or storage.get("consolidated_is_semantic") is not False
        or storage.get("ticker_is_source_or_entity_identifier") is not False
        or storage.get("version_id") != "g2ui-tc08-105d22d7dee7dee4a296f2ac099e806fbc2e"
        or rule.get("canonical_sha256") != "105d22d7dee7dee4a296f2ac099e806fbc2e693843f8da1d229d23f8bcc45452"
        or rule.get("native_answers_sha256") != "9304633409afe94da6c077d2af0829ff52cd18eb15dba98c460b379947524133"
        or rule.get("chat_data_manifest_sha256") != DATA_MANIFEST_SHA256
        or rule.get("chat_data_helper_sha256") != DATA_HELPER_SHA256
        or rule.get("staging_authorization_sha256") != STAGE_AUTHORIZATION_SHA256
        or not isinstance(rule.get("manifest_path"), str)
        or not isinstance(rule.get("chat_data_manifest_path"), str)
    ):
        raise TC08ChatError("tc08_manifest_rule_missing_or_invalid")
    return rule


def _same_rule(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    fields = (
        "filename", "manifest_path", "sha256", "ticker", "native_ticker", "business_codes",
        "unit_key", "unit_family_key", "report_type", "version_tag", "test_corpus_id",
        "new_chat_unit", "g2_tc08_distribution_agency_chat", "consolidated", "reporting_scope",
        "source_reporting_scope", "storage_period_end", "storage_period_end_is_semantic",
        "storage_consolidated_is_semantic", "storage_partition", "staging_authorization_path",
        "staging_authorization_sha256", "chat_data_manifest_path", "chat_data_manifest_sha256",
        "chat_data_helper_sha256", "canonical_sha256", "source_sha256", "source_version_id",
        "native_answers_sha256", "selected_record_ids", "source_ticker",
    )
    return all(left.get(key) == right.get(key) for key in fields)


@lru_cache(maxsize=1)
def _load_registered_profile() -> tuple[dict[str, Any], dict[str, Any]]:
    rule = _registry_rule()
    helper_path = Path(__file__).with_name("tc08_distribution_agency_chat_contract.py")
    if hashlib.sha256(helper_path.read_bytes()).hexdigest() != DATA_HELPER_SHA256:
        raise TC08ChatError("tc08_data_helper_hash_mismatch")
    data_path = Path(str(rule["chat_data_manifest_path"]))
    profile = load_profile(data_path, expected_sha256=DATA_MANIFEST_SHA256)
    manifest = profile["manifest"]
    source = manifest["source_projection"]
    query = manifest["approved_native_query"]
    if (
        rule.get("source_sha256") != source.get("source_sha256")
        or rule.get("source_version_id") != source.get("source_version_id")
        or tuple(rule.get("selected_record_ids") or ()) != (source.get("selected_assertion_id"),)
        or query.get("business_code") != "TC08"
        or query.get("record_type") != "assertion"
        or query.get("predicate") != "ACTS_AS_INSTRUMENT_AGENT"
        or query.get("direction") != "forward"
        or query.get("ticker") != "HPG"
        or query.get("document_id") != source.get("source_document_id")
        or source.get("document_partition_ticker") != "HPG"
        or source.get("ticker_semantics") != "documentary_partition_only_not_caller_ticker_or_source_entity_alias"
    ):
        raise TC08ChatError("tc08_registry_profile_binding_invalid")
    auth_path = Path(str(rule.get("staging_authorization_path") or ""))
    _read_pinned(str(auth_path), STAGE_AUTHORIZATION_SHA256, "stage_authorization")
    return rule, profile


def exact_original_caller_packet(
    *, text: str, explicit_payload_ticker: str | None, known_as_of: Any,
    prior_context: Mapping[str, Any] | None, explicit_payload_capability_id: str | None = None,
    explicit_payload_requested_tickers: Any = None, payload: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    if (
        explicit_payload_ticker not in (None, "") or known_as_of not in (None, "")
        or explicit_payload_capability_id not in (None, "")
        or explicit_payload_requested_tickers not in (None, (), [])
    ):
        return None
    context = prior_context if isinstance(prior_context, Mapping) else {}
    if any(context.get(key) not in (None, "", (), []) for key in (
        "ticker", "requested_tickers", "intent_context", "resolved_query_text",
        "intent_unresolved_entity", "capability_id", "known_as_of", "query_text",
    )):
        return None
    rule, profile = _load_registered_profile()
    data = dict(payload or {})
    allowed_transport = {
        "text", "query_text", "ticker", "known_as_of", "requested_tickers", "tickers",
        "capability_id", "locale", "service_plan", "idempotency_key", "conversation_id",
    }
    if set(data) - allowed_transport:
        return None
    if data.get("query_text") not in (None, "", text):
        return None
    for key in ("text", "query_text", "ticker", "known_as_of", "requested_tickers", "tickers", "capability_id", "locale", "service_plan", "idempotency_key", "conversation_id"):
        data.pop(key, None)
    request = {"text": text}
    if explicit_payload_ticker not in (None, ""):
        request["ticker"] = explicit_payload_ticker
    if data:
        request.update(data)
    try:
        validate_original_caller(request, profile)
    except (ContractRefusal, KeyError, TypeError, ValueError):
        return None
    return rule, profile


def source_tickerless_context_profile(request: Any) -> tuple[dict[str, Any], dict[str, Any]] | None:
    context = getattr(request, "context", None)
    if not isinstance(context, dict) or context.get("g2_tc08_source_tickerless") is not True:
        return None
    if (
        getattr(request, "capability_id", None) not in (None, "")
        or getattr(request, "known_as_of", None) not in (None, "")
        or getattr(request, "ticker", None) not in (None, "")
        or context.get("g2_tc08_original_payload_ticker") not in (None, "")
        or context.get("g2_tc08_original_known_as_of") not in (None, "")
        or context.get("requested_tickers") not in (None, (), [])
        or context.get("ticker") not in (None, "")
        or context.get("intent_context")
        or context.get("resolved_query_text")
    ):
        return None
    return exact_original_caller_packet(
        text=str(getattr(request, "text", "")),
        explicit_payload_ticker=context.get("g2_tc08_original_payload_ticker"),
        known_as_of=context.get("g2_tc08_original_known_as_of"),
        prior_context={},
    )


def validate_normalized_obligation(obligation: Any, *, text: str, ticker: str | None = None):
    pair = exact_original_caller_packet(
        text=text, explicit_payload_ticker=ticker, known_as_of=None, prior_context={},
    )
    if pair is None:
        return None
    rule, profile = pair
    from ai_chat.domain.contracts import AnswerRequirements
    requirements = getattr(obligation, "requirements", None)
    concept = CONCEPT_ID
    if (
        requirements is None
        or getattr(obligation, "kind", None) != "document_fact"
        or getattr(obligation, "concept_id", None) != concept
        or getattr(obligation, "operation", None) != "lookup"
        or getattr(obligation, "fetch_all", True) is not False
        or getattr(obligation, "answer_role", None) != "direct"
        or tuple(getattr(obligation, "entities", ()) or ())
        or tuple(getattr(obligation, "relation_predicates", ()) or ())
        or str(getattr(obligation, "query_text", "")) != text
        or tuple(getattr(requirements, "required_concepts", ()) or ()) != (concept,)
        or getattr(requirements, "qualitative_concept", None) != concept
        or getattr(requirements, "operation", None) != "lookup"
        or getattr(requirements, "period_kind", None) is not None
        or getattr(requirements, "requested_period", None) is not None
        or tuple(getattr(requirements, "requested_periods", ()) or ())
        or getattr(requirements, "requested_period_from", None) is not None
        or getattr(requirements, "requested_period_to", None) is not None
        or getattr(requirements, "requested_scope", None) is not None
        or getattr(requirements, "completeness_required", False)
        or getattr(requirements, "knowledge_as_of", None) not in (None, "")
        or getattr(requirements, "requested_unit", None) is not None
        or tuple(getattr(requirements, "metric_keys", ()) or ())
        or tuple(getattr(requirements, "facets", ()) or ())
        or tuple(getattr(requirements, "unresolved", ()) or ())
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
        raise TC08ChatError("tc08_registered_profile_changed")
    canonical = profile["artifacts"]["source_canonical"]
    answer = validate_native_packet(canonical, native_packet, profile)
    projection = profile["manifest"]["source_projection"]
    unit_key = profile["manifest"]["unit_key"]
    claim = deepcopy(answer["claims"][0])
    claim.update({
        "g2_test_snapshot": True,
        "test_business_code": "TC08",
        "test_unit_key": unit_key,
        "test_manifest_sha256": PRODUCT_MANIFEST_SHA256,
        "test_source_document_id": projection["source_document_id"],
        "test_source_version_id": projection["source_version_id"],
        "concept_id": CONCEPT_ID,
        "g2_tc08_native_answer_text": answer["text"],
        "g2_tc08_binding": {
            "manifest_filename": MANIFEST_FILENAME,
            "manifest_sha256": PRODUCT_MANIFEST_SHA256,
            "chat_data_manifest_sha256": profile["manifest_sha256"],
            "native_packet_sha256": profile["manifest"]["native_projection"]["native_packet_file_sha256"],
            "source_document_id": projection["source_document_id"],
            "source_version_id": projection["source_version_id"],
            "selected_assertion_id": projection["selected_assertion_id"],
        },
    })
    receipts = []
    for item in answer["evidence"]:
        source_id = str(item["evidence_id"])
        metadata = dict(item.get("metadata") or {})
        metadata.update({"g2_test_snapshot": True, "g2_source_scoped_evidence_id": source_id, "source_evidence_id": source_id})
        receipts.append(EvidenceReceipt(
            evidence_id=source_id,
            source_type=str(item.get("source_type") or ""),
            source_ref=str(item.get("source_ref") or ""),
            claim_scope=str(item.get("claim_scope") or ""),
            metadata=metadata,
        ))
    return Answer(
        state="partial",
        text=str(answer["text"]),
        capability_id=str(answer.get("capability_id") or "tc08-source-distribution-agency"),
        claims=(claim,), evidence=tuple(receipts), degradation=answer.get("degradation"),
        routing_metadata={
            **dict(answer.get("routing_metadata") or {}),
            "g2_test_snapshot": True, "test_business_code": "TC08", "test_unit_key": unit_key,
            "test_manifest_sha256": PRODUCT_MANIFEST_SHA256, "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False, "coverage_status": "partial",
            "complete_source_coverage": False, "native_database_used": False,
        },
    )


def validate_chat_claim_and_receipts(claim: Mapping[str, Any], receipts: tuple[Any, ...], *, rule: Mapping[str, Any], profile: Mapping[str, Any], expected_obligation_id: str | None = None) -> bool:
    try:
        current_rule, current_profile = _load_registered_profile()
        if not _same_rule(rule, current_rule) or current_profile["manifest_sha256"] != profile["manifest_sha256"]:
            return False
        manifest = profile["manifest"]
        native_packet = profile["artifacts"]["native_answers"]
        native_answer = validate_native_packet(profile["artifacts"]["source_canonical"], native_packet, profile)
        source_ids = [str(item["evidence_id"]) for item in native_answer["evidence"]]
        if len(source_ids) != 5 or len(set(source_ids)) != 5:
            return False
        by_source: dict[str, Any] = {}
        for receipt in receipts:
            get = receipt.get if isinstance(receipt, Mapping) else lambda key, default=None: getattr(receipt, key, default)
            metadata = get("metadata", {})
            source_id = str((metadata or {}).get("source_evidence_id") or get("evidence_id", "") or "")
            if not source_id or source_id in by_source:
                return False
            by_source[source_id] = receipt
        if set(by_source) != set(source_ids):
            return False
        step_sets: set[tuple[str, ...]] = set()
        remapped: dict[str, str] = {}
        for source_id in source_ids:
            actual = by_source[source_id]
            get = actual.get if isinstance(actual, Mapping) else lambda key, default=None: getattr(actual, key, default)
            metadata = dict(get("metadata", {}) or {})
            steps = metadata.get("g2_execution_step_ids")
            if (
                metadata.get("g2_test_snapshot") is not True
                or metadata.get("g2_source_scoped_evidence_id") != source_id
                or metadata.get("source_evidence_id") != source_id
                or not isinstance(steps, (list, tuple)) or not steps
                or not all(isinstance(value, str) and value for value in steps)
                or metadata.get("g2_execution_step_id") != steps[-1]
            ):
                return False
            step_sets.add(tuple(steps))
            target = source_id
            for step in steps:
                target = "execution:" + hashlib.sha256(f"{step}|{target}".encode("utf-8")).hexdigest()[:40]
            if get("evidence_id") != target:
                return False
            remapped[source_id] = target
        if len(step_sets) != 1:
            return False
        projection = manifest["source_projection"]
        expected_claim = deepcopy(native_answer["claims"][0])
        expected_claim.update({
            "g2_test_snapshot": True, "test_business_code": "TC08", "test_unit_key": manifest["unit_key"],
            "test_manifest_sha256": PRODUCT_MANIFEST_SHA256,
            "test_source_document_id": projection["source_document_id"], "test_source_version_id": projection["source_version_id"],
            "concept_id": CONCEPT_ID, "g2_tc08_native_answer_text": native_answer["text"],
            "g2_tc08_binding": {
                "manifest_filename": MANIFEST_FILENAME, "manifest_sha256": PRODUCT_MANIFEST_SHA256,
                "chat_data_manifest_sha256": profile["manifest_sha256"],
                "native_packet_sha256": manifest["native_projection"]["native_packet_file_sha256"],
                "source_document_id": projection["source_document_id"], "source_version_id": projection["source_version_id"],
                "selected_assertion_id": projection["selected_assertion_id"],
            },
            "verification_status": "verified",
        })
        if expected_obligation_id is not None:
            expected_claim["obligation_id"] = expected_obligation_id
        expected_claim["evidence_ids"] = [remapped[item] for item in source_ids]
        if _canonical_bytes(dict(claim)) != _canonical_bytes(expected_claim):
            return False
        expected_text = str(native_answer["text"])
        for source_id in source_ids:
            actual = by_source[source_id]
            get = actual.get if isinstance(actual, Mapping) else lambda key, default=None: getattr(actual, key, default)
            native = next(item for item in native_answer["evidence"] if item["evidence_id"] == source_id)
            steps = next(iter(step_sets))
            expected_metadata = dict(native.get("metadata") or {})
            expected_metadata.update({
                "g2_test_snapshot": True, "g2_source_scoped_evidence_id": source_id,
                "source_evidence_id": source_id, "g2_execution_step_ids": list(steps),
                "g2_execution_step_id": steps[-1],
            })
            if _canonical_bytes({
                "evidence_id": get("evidence_id"), "source_type": get("source_type"),
                "source_ref": get("source_ref"), "claim_scope": get("claim_scope"),
                "metadata": dict(get("metadata", {}) or {}),
            }) != _canonical_bytes({
                "evidence_id": remapped[source_id], "source_type": native.get("source_type"),
                "source_ref": native.get("source_ref"), "claim_scope": native.get("claim_scope"),
                "metadata": expected_metadata,
            }):
                return False
        return expected_text == native_answer["text"] and claim.get("qualifiers") == {"agent_type": "other", "agency_role_raw": "Distribution agency", "role_basis": "explicit_role"}
    except (AttributeError, ContractRefusal, KeyError, TypeError, ValueError):
        return False

