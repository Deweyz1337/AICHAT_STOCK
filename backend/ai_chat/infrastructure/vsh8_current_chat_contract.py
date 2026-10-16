"""Closed profile and caller contract for the selected VSH eight-balance Chat unit.

The accepted Source and Native packets remain in their already reviewed data
helper. This module only binds that profile to the distinct, Root-authorized
SQLite storage envelope and the one exact caller request.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any, Mapping

from ai_chat.domain.contracts import AnswerRequirements, Obligation


ROOT = Path(r"D:\VSCode\AICHAT_STOCK")
BASE = ROOT / "output/r3_g2_ui_20261007/full_runtime_enable001"
PRODUCT_MANIFEST = BASE / "vsh_tc01_selected8_chat_product_overlay001/data/vsh8_selected8_chat_manifest001.json"
PRODUCT_MANIFEST_SHA256 = "42a36e75704088b1a984b31b078211d1bece129a03c8b54773d527207e0ca72f"
STAGE_AUTH = BASE / "root_vsh_eight_sqlite_stage_contract_authorization001.json"
STAGE_AUTH_SHA256 = "44c078aed8b59ea113a817d197b1ed6aef9e5660257db7bc3448ad5ec18084c1"
DATA_HELPER = BASE / "vsh_tc01_selected8_chat_data_helper_candidate002/vsh_tc01_selected8_chat_contract002.py"
DATA_HELPER_SHA256 = "84734c00118a230ab0c33fc33ea2d17e68550aec0693c5704a7af70057b0c10c"
DATA_MANIFEST = BASE / "vsh_tc01_selected8_chat_data_helper_candidate002/candidate_vsh_tc01_selected8_chat_data_manifest002.json"
DATA_MANIFEST_SHA256 = "0912a8eb3b31b991f8358ca414f9b293f47dd31df3d8b267af70a72811881474"
CONCEPT_ID = "g2_tc01_vsh8_selected_eight_bank_loan_balances"
MANIFEST_FILENAME = "vsh8_selected8_chat_manifest001.json"


class Vsh8ContractRefusal(ValueError):
    """A request or runtime profile escaped the accepted VSH8 boundary."""


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise Vsh8ContractRefusal(message)


def _copy_json(value: Any) -> Any:
    """Copy a JSON value through the same strict transport boundary."""
    return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json_file(path: Path, expected_sha256: str, label: str) -> dict[str, Any]:
    raw = path.read_bytes()
    _require(_sha(raw) == expected_sha256, f"{label} hash mismatch")
    value = json.loads(raw.decode("utf-8"))
    _require(isinstance(value, dict), f"{label} is not a JSON object")
    return value


def _load_data_helper():
    raw = DATA_HELPER.read_bytes()
    _require(_sha(raw) == DATA_HELPER_SHA256, "VSH8 accepted data helper hash mismatch")
    module_name = "_vsh8_selected8_accepted_data_helper"
    module = sys.modules.get(module_name)
    if module is None:
        spec = importlib.util.spec_from_file_location(module_name, DATA_HELPER)
        _require(spec is not None and spec.loader is not None, "VSH8 data helper cannot be loaded")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
    return module


def load_registered_profile() -> tuple[dict[str, Any], dict[str, Any]]:
    """Load exact product manifest, Root authorization and accepted data profile."""
    manifest = _json_file(PRODUCT_MANIFEST, PRODUCT_MANIFEST_SHA256, "VSH8 product manifest")
    from ai_chat.infrastructure.g2_ui_manifest_registry import approved_chat_unit_rules_for_code

    registered = tuple(
        item for item in approved_chat_unit_rules_for_code(business_code="TC01")
        if isinstance(item, dict)
        and item.get("filename") == MANIFEST_FILENAME
        and item.get("g2_vsh8_selected8_balance_chat") is True
    )
    _require(len(registered) == 1, "VSH8 registry rule is missing or ambiguous")
    rule = registered[0]
    _require(
        rule.get("manifest_path") == str(PRODUCT_MANIFEST)
        and str(rule.get("sha256", "")).lower() == PRODUCT_MANIFEST_SHA256
        and rule.get("unit_key") == manifest.get("unit_key")
        and rule.get("storage_partition") == manifest.get("storage_partition")
        and tuple(rule.get("selected_record_ids") or ()) == tuple(manifest.get("selected_record_ids") or ())
        and rule.get("source_ticker") is None
        and rule.get("native_ticker") is None
        and rule.get("ticker") == "TC01"
        and tuple(rule.get("business_codes") or ()) == ("TC01",),
        "VSH8 registry rule differs from the approved product profile",
    )
    authorization = _json_file(STAGE_AUTH, STAGE_AUTH_SHA256, "VSH8 stage authorization")
    _require(
        authorization.get("status") == "AUTHORIZED_SCOPED_PRODUCT_IMPLEMENTATION_AND_ONE_PENDING_ENVELOPE_AFTER_ROOT_EXACT_REVIEW",
        "VSH8 stage authorization status changed",
    )
    _require(manifest.get("staging_authorization") == {"path": str(STAGE_AUTH), "sha256": STAGE_AUTH_SHA256}, "VSH8 stage authorization pin changed")
    storage = authorization.get("storage_partition")
    _require(isinstance(storage, Mapping), "VSH8 storage authorization is missing")
    _require(manifest.get("storage_partition") == dict(storage), "VSH8 product storage partition differs from Root authorization")
    _require(manifest.get("source_document_observed_as_of") == "2025-12-31", "VSH8 Source document observation clock changed")
    _require(manifest.get("ordinary_review_snapshot_as_of") == authorization.get("ordinary_review_snapshot_as_of"), "VSH8 ordinary review clock changed")
    _require(manifest.get("source_authority_status") == "NOT_VERIFIED", "VSH8 Source authority was promoted")
    _require(manifest.get("factual_authority_verified") is False and manifest.get("human_direct_fact_approval") is False, "VSH8 authority flags changed")
    _require(manifest.get("coverage_status") == "partial" and manifest.get("complete_source_coverage") is False, "VSH8 coverage was promoted")
    data_helper = _load_data_helper()
    data_profile = data_helper.load_profile(DATA_MANIFEST, expected_manifest_sha256=DATA_MANIFEST_SHA256)
    expected_canonical = data_profile["manifest"]["source_projection"]["canonical_raw_sha256"]
    _require(manifest.get("source_projection", {}).get("canonical_raw_sha256") == expected_canonical, "VSH8 Source canonical pin changed")
    _require(manifest.get("native_packet_contract", {}).get("raw_native_answers_sha256") == data_profile["manifest"]["native_packet_contract"]["raw_native_answers_sha256"], "VSH8 Native answer pin changed")
    _require(manifest.get("queries") == [data_profile["manifest"]["approved_native_query"]], "VSH8 Native query changed")
    _require(manifest.get("business_codes") == ["TC01"] and manifest.get("ticker") == "TC01", "VSH8 technical storage identity changed")
    _require(manifest.get("source_ticker") is None and manifest.get("native_ticker") is None, "VSH8 Source/Native ticker was assigned")
    _require(manifest.get("test_corpus_id") == "g2-bounded-chat-test-20261007", "VSH8 test corpus changed")
    _require(manifest.get("reporting_scope") == "consolidated" and manifest.get("source_reporting_scope") == "consolidated", "VSH8 source scope changed")
    return manifest, {
        "registry_rule": rule,
        "data_helper": data_helper,
        "data_profile": data_profile,
        "authorization": authorization,
    }


def _norm(value: Any) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


def matches_locked_text(text: Any) -> bool:
    try:
        manifest, _support = load_registered_profile()
        approved = manifest["caller_contract"]["approved_text"]
        return isinstance(text, str) and _norm(text) == _norm(approved)
    except Exception:
        return False


def validate_original_caller(raw_request: Mapping[str, Any]) -> dict[str, Any]:
    """Return the pinned Native query only after exact original payload validation."""
    _require(isinstance(raw_request, Mapping), "VSH8 original request is missing")
    manifest, support = load_registered_profile()
    request = dict(raw_request)
    # A server-added route marker is not a caller selector. The product service
    # passes only the original HTTP fields to this function.
    data_profile = support["data_profile"]
    try:
        query = support["data_helper"].validate_original_caller(data_profile, request)
    except Exception as exc:
        raise Vsh8ContractRefusal("VSH8 original caller is outside the locked request") from exc
    _require(_norm(query.get("query_text")) == _norm(manifest["caller_contract"]["approved_text"]), "VSH8 approved query text changed")
    return query


def is_original_request(text: Any, ticker: Any = None, *, payload: Mapping[str, Any] | None = None) -> bool:
    try:
        request: dict[str, Any] = {"text": text}
        if payload is not None:
            allowed_http_keys = {
                "text", "query_text", "ticker", "known_as_of", "requested_tickers",
                "tickers", "capability_id", "locale", "idempotency_key", "conversation_id",
            }
            _require(set(payload).issubset(allowed_http_keys), "VSH8 caller added an unsupported HTTP selector")
            if payload.get("text") not in (None, ""):
                _require(_norm(payload.get("text")) == _norm(text), "VSH8 caller text fields disagree")
            _require(payload.get("known_as_of") in (None, ""), "VSH8 caller cannot request a knowledge cutoff")
            _require(payload.get("capability_id") in (None, ""), "VSH8 caller cannot force a capability")
            if "query_text" in payload:
                request["query_text"] = payload["query_text"]
            if "ticker" in payload:
                request["ticker"] = payload["ticker"]
            if "requested_tickers" in payload:
                request["requested_tickers"] = payload["requested_tickers"]
            if "tickers" in payload:
                request["tickers"] = payload["tickers"]
        elif ticker is not None:
            request["ticker"] = ticker
        validate_original_caller(request)
        return True
    except Exception:
        return False


def exact_original_caller_packet(
    *,
    text: Any,
    explicit_payload_ticker: Any = None,
    known_as_of: Any = None,
    prior_context: Mapping[str, Any] | None = None,
    explicit_payload_capability_id: Any = None,
    explicit_payload_requested_tickers: Any = None,
    payload: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Recognize only the exact original VSH8 question before ticker inference.

    The returned profile is server-created only after every original selector
    and inherited conversation ticker has been checked. Callers must not use
    it as a general Source ticker alias.
    """
    try:
        request: dict[str, Any] = {"text": text}
        if payload is not None:
            allowed_http_keys = {
                "text", "query_text", "ticker", "known_as_of", "requested_tickers",
                "tickers", "capability_id", "locale", "idempotency_key", "conversation_id",
            }
            _require(set(payload).issubset(allowed_http_keys), "VSH8 caller added an unsupported HTTP selector")
            _require(payload.get("known_as_of") in (None, ""), "VSH8 caller cannot request a knowledge cutoff")
            _require(payload.get("capability_id") in (None, ""), "VSH8 caller cannot force a capability")
            if payload.get("text") not in (None, ""):
                _require(_norm(payload.get("text")) == _norm(text), "VSH8 caller text fields disagree")
            for key in ("query_text", "ticker", "requested_tickers", "tickers"):
                if key in payload:
                    request[key] = payload[key]
        elif explicit_payload_ticker is not None:
            request["ticker"] = explicit_payload_ticker
        _require(known_as_of in (None, ""), "VSH8 caller cannot request a knowledge cutoff")
        _require(explicit_payload_capability_id in (None, ""), "VSH8 caller cannot force a capability")
        if explicit_payload_requested_tickers not in (None, "", [], ()):
            request["requested_tickers"] = explicit_payload_requested_tickers
        context = dict(prior_context or {})
        intent_context = context.get("intent_context")
        inherited_ticker = context.get("ticker")
        if isinstance(intent_context, Mapping):
            inherited_ticker = inherited_ticker or intent_context.get("ticker")
        _require(inherited_ticker in (None, ""), "VSH8 caller has an inherited ticker selector")
        _require(not intent_context, "VSH8 caller has inherited intent selectors")
        _require(context.get("requested_tickers") in (None, "", (), []), "VSH8 caller has inherited ticker selectors")
        _require(context.get("resolved_query_text") in (None, ""), "VSH8 caller has inherited query text")
        _require(context.get("capability_id") in (None, ""), "VSH8 caller has inherited capability selection")
        validate_original_caller(request)
        return load_registered_profile()
    except Exception:
        return None


def source_tickerless_context_profile(request: Any) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Validate the internal service marker and exact request before R2 use."""
    try:
        context = request.context if isinstance(getattr(request, "context", None), Mapping) else {}
        manifest, support = load_registered_profile()
        _require(context.get("g2_vsh8_source_tickerless") is True, "VSH8 server route marker is missing")
        _require(context.get("g2_vsh8_product_manifest_sha256") == PRODUCT_MANIFEST_SHA256, "VSH8 route marker is not tied to the approved profile")
        _require(context.get("g2_vsh8_original_payload_ticker") in (None, ""), "VSH8 original ticker changed after validation")
        _require(context.get("g2_vsh8_original_known_as_of") in (None, ""), "VSH8 original cutoff changed after validation")
        _require(context.get("intent_context") in (None, {}), "VSH8 request has inherited intent selectors")
        _require(context.get("resolved_query_text") in (None, ""), "VSH8 request has inherited query text")
        _require(getattr(request, "ticker", None) in (None, ""), "VSH8 Source ticker must remain empty")
        _require(getattr(request, "known_as_of", None) in (None, ""), "VSH8 request cannot add a knowledge cutoff")
        _require(getattr(request, "capability_id", None) in (None, ""), "VSH8 request cannot force a capability")
        requested = context.get("requested_tickers", ())
        _require(requested in (None, "", (), []), "VSH8 request has a ticker selector")
        validate_original_caller({"text": getattr(request, "text", "")})
        return manifest, support
    except Exception:
        return None


def validate_obligation(obligation: Obligation, *, text: str, ticker: Any = None) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Validate the exact one-step point obligation; return profile only on match."""
    try:
        manifest, support = load_registered_profile()
        query = validate_original_caller({"text": text, **({"ticker": ticker} if ticker is not None else {})})
        _require(isinstance(obligation, Obligation), "VSH8 obligation object is missing")
        _require(obligation.query_text is not None and _norm(obligation.query_text) == _norm(text), "VSH8 obligation text changed")
        _require(obligation.obligation_id == "vsh8-source-point-1", "VSH8 obligation identity changed")
        _require(obligation.operation == "lookup" and obligation.fetch_all is False and obligation.answer_role == "direct", "VSH8 obligation scope changed")
        _require(obligation.kind == "document_fact" and obligation.concept_id == CONCEPT_ID and not obligation.entities, "VSH8 obligation added a selector")
        _require(not obligation.relation_predicates and not obligation.action_types, "VSH8 obligation added a relation selector")
        expected = AnswerRequirements(
            required_concepts=(CONCEPT_ID,),
            operation="lookup",
            requested_period=date(2025, 12, 31),
            period_kind="point",
            requested_scope="consolidated",
            qualitative_concept=CONCEPT_ID,
            requested_unit="VND",
        )
        _require(obligation.requirements == expected, "VSH8 requirement fields exceed the approved point lookup")
        _require(obligation.period in (None, "2025-12-31"), "VSH8 obligation period changed")
        _require(ticker in (None, ""), "VSH8 Source ticker must remain absent")
        _require(query == manifest["queries"][0], "VSH8 Native query template differs")
        return manifest, support
    except Exception:
        return None


def validate_native_packet(packet: Mapping[str, Any], *, profile: tuple[dict[str, Any], dict[str, Any]] | None = None) -> dict[str, Any]:
    """Compare the genuine worker's JSON packet to the complete accepted packet."""
    manifest, support = profile or load_registered_profile()
    try:
        checked = support["data_helper"].validate_candidate(
            support["data_profile"],
            {"text": manifest["caller_contract"]["approved_text"]},
            support["data_profile"]["source_canonical"],
            packet,
        )
    except Exception as exc:
        raise Vsh8ContractRefusal("VSH8 actual Native packet failed the full pinned projection") from exc
    _require(checked.get("claim_count") == 8 and checked.get("citation_receipt_count") == 40, "VSH8 accepted claim/citation counts changed")
    return _copy_json(packet)


_REFERENCE_LIST_KEYS = frozenset({
    "evidence_ids", "source_lineage_evidence_ids", "source_evidence_ids",
    "source_observation_evidence_ids", "industry_evidence_ids",
    "duplicate_evidence_ids", "conflicting_evidence_ids",
    "representation_scope_evidence_ids", "role_evidence_ids",
    "source_charter_date_evidence_ids", "source_charter_title_evidence_ids",
})
_REFERENCE_SCALAR_KEYS = frozenset({"evidence_id", "source_evidence_id", "industry_evidence_id"})


def _scope_receipt_id(claim_scope: str, source_evidence_id: str) -> str:
    digest = hashlib.sha256(f"{claim_scope}|{source_evidence_id}".encode("utf-8")).hexdigest()[:40]
    return f"vsh8:{digest}"


def _remap_claim_references(value: Any, mapping: Mapping[str, str], *, key: str = "") -> Any:
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for child_key, child in value.items():
            if child_key == "query_derived_result":
                result[child_key] = child
            elif child_key in _REFERENCE_LIST_KEYS and isinstance(child, (list, tuple, set)):
                result[child_key] = [mapping.get(str(item), item) for item in child]
            elif child_key in _REFERENCE_SCALAR_KEYS:
                result[child_key] = mapping.get(str(child), child)
            elif child_key in {"g2_ts05_source_field_evidence", "g2_cn06_source_field_evidence", "g2_cn02_source_field_evidence"} and isinstance(child, Mapping):
                result[child_key] = {
                    field_path: [mapping.get(str(item), item) for item in ids]
                    if isinstance(ids, (list, tuple, set)) else mapping.get(str(ids), ids)
                    if isinstance(ids, str) else _remap_claim_references(ids, mapping)
                    for field_path, ids in child.items()
                }
            else:
                result[child_key] = _remap_claim_references(child, mapping, key=child_key)
        return result
    if isinstance(value, (list, tuple)):
        return [_remap_claim_references(item, mapping, key=key) for item in value]
    if isinstance(value, set):
        return [_remap_claim_references(item, mapping, key=key) for item in sorted(value, key=str)]
    return value


def _answer_for_packet(native_packet: Mapping[str, Any], profile: tuple[dict[str, Any], dict[str, Any]]) -> dict[str, Any]:
    manifest, support = profile
    packet = validate_native_packet(native_packet, profile=profile)
    query_name = str(support["data_profile"]["root_lock"]["approved_query"]["name"])
    entry = packet.get("answers", {}).get(query_name)
    _require(isinstance(entry, Mapping), "VSH8 Native query result is missing")
    answer = entry.get("answer")
    _require(isinstance(answer, Mapping), "VSH8 Native answer is missing")
    _require(entry.get("query") == manifest["queries"][0], "VSH8 Native query differs from the approved template")
    return dict(answer)


def build_answer_from_native_packet(
    *,
    native_packet: Mapping[str, Any],
    profile: tuple[dict[str, Any], dict[str, Any]],
    obligation_id: str,
):
    """Create a claim-per-row projection from the real, fully pinned Native answer."""
    from ai_chat.domain.contracts import Answer, EvidenceReceipt

    manifest, support = profile
    _require(obligation_id == "vsh8-source-point-1", "VSH8 execution obligation changed")
    native_answer = _answer_for_packet(native_packet, profile)
    native_claims = native_answer.get("claims")
    native_receipts = native_answer.get("evidence")
    selected = tuple(manifest["selected_record_ids"])
    _require(isinstance(native_claims, list) and len(native_claims) == 8, "VSH8 Native claim set changed")
    _require(isinstance(native_receipts, list) and len(native_receipts) == 40, "VSH8 Native receipt set changed")
    receipt_by_pair: dict[tuple[str, str], Mapping[str, Any]] = {}
    for item in native_receipts:
        _require(isinstance(item, Mapping), "VSH8 Native receipt row is invalid")
        pair = (str(item.get("claim_scope") or ""), str(item.get("evidence_id") or ""))
        _require(pair[0] in selected and pair[1] and pair not in receipt_by_pair, "VSH8 Native receipt scope is invalid")
        receipt_by_pair[pair] = item
    _require(len(receipt_by_pair) == 40, "VSH8 scoped Native receipt count changed")

    claims: list[dict[str, Any]] = []
    receipts: list[EvidenceReceipt] = []
    seen_pairs: set[tuple[str, str]] = set()
    source_projection = manifest["source_projection"]
    binding_base = {
        "manifest_filename": MANIFEST_FILENAME,
        "manifest_sha256": PRODUCT_MANIFEST_SHA256,
        "data_manifest_sha256": DATA_MANIFEST_SHA256,
        "native_packet_semantic_sha256": manifest["native_packet_contract"]["semantic_sha256"],
        "source_canonical_sha256": source_projection["canonical_raw_sha256"],
        "source_document_id": source_projection["source_document_id"],
        "source_version_id": source_projection["source_version_id"],
    }
    for native_claim in native_claims:
        _require(isinstance(native_claim, Mapping), "VSH8 Native claim row is invalid")
        claim = _copy_json(native_claim)
        scope = str(claim.get("canonical_record_id") or "")
        _require(scope in selected, "VSH8 Native claim escaped the selected rows")
        raw_ids = [str(value) for value in (claim.get("evidence_ids") or ())]
        expected_ids = [
            str(item.get("evidence_id") or "")
            for item in native_receipts
            if str(item.get("claim_scope") or "") == scope
        ]
        _require(len(expected_ids) == 5 and raw_ids == expected_ids and len(set(raw_ids)) == 5, "VSH8 claim's own receipt scope changed")
        remap: dict[str, str] = {}
        for source_id in raw_ids:
            pair = (scope, source_id)
            _require(pair in receipt_by_pair and pair not in seen_pairs, "VSH8 own receipt was missing or reused across claim scopes")
            seen_pairs.add(pair)
            remap[source_id] = _scope_receipt_id(scope, source_id)
        claim = _remap_claim_references(claim, remap)
        claim.update({
            "g2_test_snapshot": True,
            "test_business_code": "TC01",
            "test_unit_key": manifest["unit_key"],
            "test_manifest_sha256": PRODUCT_MANIFEST_SHA256,
            "test_source_document_id": source_projection["source_document_id"],
            "test_source_version_id": source_projection["source_version_id"],
            "concept_id": CONCEPT_ID,
            "g2_vsh8_native_answer_text": str(native_answer.get("text") or ""),
            "g2_vsh8_binding": {**binding_base, "selected_balance_id": scope},
        })
        claims.append(claim)
        for source_id in raw_ids:
            item = receipt_by_pair[(scope, source_id)]
            metadata = _copy_json(item.get("metadata") or {})
            metadata.update({
                "g2_test_snapshot": True,
                "g2_source_scoped_evidence_id": remap[source_id],
                "source_evidence_id": source_id,
                "g2_vsh8_source_evidence_id": source_id,
                "g2_vsh8_claim_scope": scope,
            })
            receipts.append(EvidenceReceipt(
                evidence_id=remap[source_id],
                source_type=str(item.get("source_type") or ""),
                source_ref=str(item.get("source_ref") or ""),
                claim_scope=scope,
                metadata=metadata,
            ))
    _require(len(seen_pairs) == 40 and len(receipts) == 40, "VSH8 claim/receipt projection is incomplete")
    routing = _copy_json(native_answer.get("routing_metadata") or {})
    routing.update({
        "g2_test_snapshot": True,
        "test_business_code": "TC01",
        "test_unit_key": manifest["unit_key"],
        "test_manifest_sha256": PRODUCT_MANIFEST_SHA256,
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "human_direct_fact_approval": False,
        "coverage_status": "partial",
        "complete_source_coverage": False,
    })
    return Answer(
        state=str(native_answer.get("state") or "partial"),
        text=str(native_answer.get("text") or ""),
        capability_id=str(native_answer.get("capability_id") or "financial_fact"),
        claims=tuple(claims),
        evidence=tuple(receipts),
        degradation=native_answer.get("degradation"),
        routing_metadata=routing,
    )


def validate_delivered_answer(
    answer: Any,
    *,
    profile: tuple[dict[str, Any], dict[str, Any]] | None = None,
    expected_obligation_id: str = "vsh8-source-point-1",
    execution_phase: str = "final",
) -> bool:
    """Close all eight claims and forty scoped receipts to the accepted packet."""
    try:
        manifest, support = profile or load_registered_profile()
        if execution_phase not in {"step", "final"}:
            return False
        data_profile = support["data_profile"]
        packet = data_profile["native_packet"]
        expected = build_answer_from_native_packet(
            native_packet=packet,
            profile=(manifest, support),
            obligation_id=expected_obligation_id,
        )
        if (
            getattr(answer, "state", None) != expected.state
            or getattr(answer, "text", None) != expected.text
            or getattr(answer, "capability_id", None) != expected.capability_id
            or getattr(answer, "degradation", None) != expected.degradation
        ):
            return False
        actual_claims = tuple(getattr(answer, "claims", ()) or ())
        actual_receipts = tuple(getattr(answer, "evidence", ()) or ())
        if len(actual_claims) != 8 or len(actual_receipts) != 40:
            return False
        steps_seen: set[tuple[str, ...]] = set()
        raw_ids_by_pair: dict[tuple[str, str], str] = {}
        for receipt in actual_receipts:
            metadata = dict(getattr(receipt, "metadata", {}) or {})
            scope = str(getattr(receipt, "claim_scope", "") or "")
            source_id = str(metadata.get("g2_vsh8_source_evidence_id") or "")
            scoped_id = _scope_receipt_id(scope, source_id)
            if (
                scope not in manifest["selected_record_ids"]
                or not source_id
                or metadata.get("g2_test_snapshot") is not True
                or metadata.get("g2_source_scoped_evidence_id") != scoped_id
                or metadata.get("source_evidence_id") != source_id
                or (scope, source_id) in raw_ids_by_pair
            ):
                return False
            steps = metadata.get("g2_execution_step_ids")
            if (
                not isinstance(steps, (list, tuple))
                or tuple(steps) not in {
                    ("step-1:None",),
                    ("step-1:None", "step-1"),
                }
                or not isinstance(steps[0], str)
                or not steps[0]
                or metadata.get("g2_execution_step_id") != steps[-1]
            ):
                return False
            steps_seen.add(tuple(steps))
            expected_active = scoped_id
            for step in steps:
                expected_active = "execution:" + hashlib.sha256(
                    f"{step}|{expected_active}".encode("utf-8")
                ).hexdigest()[:40]
            if getattr(receipt, "evidence_id", None) != expected_active:
                return False
            raw_ids_by_pair[(scope, source_id)] = expected_active
        if len(steps_seen) != 1 or len(raw_ids_by_pair) != 40:
            return False
        expected_claims: list[dict[str, Any]] = []
        for expected_claim in expected.claims:
            scope = str(expected_claim.get("canonical_record_id") or "")
            source_ids = [
                str(item["evidence_id"])
                for item in packet["answers"][support["data_profile"]["root_lock"]["approved_query"]["name"]]["answer"]["evidence"]
                if str(item.get("claim_scope") or "") == scope
            ]
            claim = _copy_json(expected_claim)
            active_ids = {
                _scope_receipt_id(scope, source_id): raw_ids_by_pair[(scope, source_id)]
                for source_id in source_ids
            }
            claim = _remap_claim_references(claim, active_ids)
            claim["verification_status"] = "verified"
            claim["obligation_id"] = expected_obligation_id
            expected_claims.append(claim)
        for expected_claim, actual_claim in zip(expected_claims, actual_claims, strict=True):
            if _json_file_semantic(dict(actual_claim)) != _json_file_semantic(expected_claim):
                return False
        native_answer = packet["answers"][support["data_profile"]["root_lock"]["approved_query"]["name"]]["answer"]
        expected_routing = _copy_json(native_answer.get("routing_metadata") or {})
        expected_routing.update({
            "g2_test_snapshot": True,
            "test_business_code": "TC01",
            "test_unit_key": manifest["unit_key"],
            "test_manifest_sha256": PRODUCT_MANIFEST_SHA256,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "human_direct_fact_approval": False,
            "coverage_status": "partial",
            "complete_source_coverage": False,
        })
        if execution_phase == "final":
            expected_routing.update({
                "component_states": {"R2": expected.state},
                "execution_contract": "request-execution/v3",
                "operation_failures": [],
                "obligation_results": [{
                    "step_id": "step-1",
                    "obligation_id": expected_obligation_id,
                    "route_id": "R2",
                    "status": expected.state,
                    "claim_count": 8,
                    "evidence_ids": [str(getattr(item, "evidence_id", "")) for item in actual_receipts],
                    "reason": None,
                    "source_status": expected.state,
                    "derived_claim_count": 0,
                }],
            })
        expected_routing = _remap_claim_references(expected_routing, {})
        actual_routing = dict(getattr(answer, "routing_metadata", {}) or {})
        # Composition and the delivery boundary append only their own checked
        # display/receipt. These are validated by the presentation/delivery
        # guards, not treated as Native claim facts here.
        actual_routing.pop("presentation", None)
        actual_routing.pop("delivery_acceptance", None)
        if _json_file_semantic(actual_routing) != _json_file_semantic(expected_routing):
            return False
        native_receipts = native_answer.get("evidence") or []
        expected_by_pair = {
            (str(item.get("claim_scope") or ""), str(item.get("evidence_id") or "")): item
            for item in native_receipts
        }
        for receipt in actual_receipts:
            metadata = dict(receipt.metadata or {})
            scope = str(receipt.claim_scope or "")
            source_id = str(metadata.get("g2_vsh8_source_evidence_id") or "")
            native = expected_by_pair[(scope, source_id)]
            expected_metadata = _copy_json(native.get("metadata") or {})
            scoped_id = _scope_receipt_id(scope, source_id)
            steps = list(next(iter(steps_seen)))
            expected_metadata.update({
                "g2_test_snapshot": True,
                "g2_source_scoped_evidence_id": scoped_id,
                "source_evidence_id": source_id,
                "g2_vsh8_source_evidence_id": source_id,
                "g2_vsh8_claim_scope": scope,
                "g2_execution_step_ids": steps,
                "g2_execution_step_id": steps[-1],
            })
            expected_receipt = {
                "evidence_id": raw_ids_by_pair[(scope, source_id)],
                "source_type": native.get("source_type"),
                "source_ref": native.get("source_ref"),
                "claim_scope": scope,
                "metadata": expected_metadata,
            }
            actual_data = {
                "evidence_id": receipt.evidence_id,
                "source_type": receipt.source_type,
                "source_ref": receipt.source_ref,
                "claim_scope": receipt.claim_scope,
                "metadata": dict(receipt.metadata or {}),
            }
            if _json_file_semantic(actual_data) != _json_file_semantic(expected_receipt):
                return False
        return True
    except Exception:
        return False


def _json_file_semantic(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
