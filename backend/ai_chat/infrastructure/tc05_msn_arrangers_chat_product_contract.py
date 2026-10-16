from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any, Mapping

from ai_chat.domain.contracts import Answer, CandidateRoute, ExecutionPlan, ExecutionStep, Obligation, TurnRequest
from ai_chat.application.routing import RouteDecision


ROOT = Path("D:/VSCode/AICHAT_STOCK")
OVERLAY = ROOT / "output/r3_g2_ui_20261007/full_runtime_enable001/tc05_msn_arrangers_chat_product_overlay001"
PRODUCT_MANIFEST_PATH = OVERLAY / "data/candidate_tc05_msn_arrangers_chat_product_manifest001.json"
PRODUCT_MANIFEST_SHA256 = "e931395e1005fd168d34fa2dade7549c80f3b994ec9440ba98f50d05f9158b69"
STAGE_AUTH_PATH = ROOT / "output/r3_g2_ui_20261007/full_runtime_enable001/root_tc05_five_sqlite_stage_contract_authorization001.json"
STAGE_AUTH_SHA256 = "0b19d031b9639bbbac9b80105f36ce14c1ba9647df3be324ab2c3bd39cfc92a2"
DATA_HELPER_PATH = ROOT / "output/r3_g2_ui_20261007/full_runtime_enable001/tc05_msn_arrangers_chat_candidate001/helper/tc05_msn_arrangers_chat_contract002.py"
DATA_HELPER_SHA256 = "3083e23b5db61f543db67c098ca476cee369c6fcd3db61af110a6fbc44a3a623"
DATA_MANIFEST_PATH = ROOT / "output/r3_g2_ui_20261007/full_runtime_enable001/tc05_msn_arrangers_chat_candidate001/data/candidate_tc05_msn_five_arrangers_chat_manifest002.json"
DATA_MANIFEST_SHA256 = "18fe6ddb23add3646edbb67c82369a8435166caf6237fff2a4405fdf4ac5937c"
CONCEPT_ID = "g2_tc05_msn_five_arrangers_source_disclosed_point"
MARKER = "g2_tc05_source_eligible_auto"
CORPUS_ID = "g2-bounded-chat-test-20261007"
UNIT_KEY = "tc05_msn_five_source_arrangers_for_specific_2023_syndicated_loan"

_PAYLOAD_KEYS = frozenset({"text", "query_text", "ticker", "known_as_of", "requested_tickers", "tickers", "capability_id", "locale", "service_plan", "idempotency_key", "conversation_id"})
# Cheap rejection prefix copied from the pinned caller wording. This only
# avoids loading historical contracts for obviously unrelated turns; callers
# that match it still pass through the manifest-derived recognizer below.
_CANDIDATE_PREFIX = ("theo", "thông", "cáo", "của", "masan", "group", "corporation")


class Tc05ProductRefusal(ValueError):
    pass


def _need(ok: bool, code: str) -> None:
    if not ok:
        raise Tc05ProductRefusal(code)


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _read_module(path: Path, name: str, expected_sha256: str):
    raw = path.read_bytes()
    _need(_sha(raw) == expected_sha256, f"{name}_hash_mismatch")
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    _need(spec is not None and spec.loader is not None, f"{name}_unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _product_manifest() -> tuple[dict[str, Any], dict[str, Any]]:
    raw = PRODUCT_MANIFEST_PATH.read_bytes()
    _need(_sha(raw) == PRODUCT_MANIFEST_SHA256, "product_manifest_pin_invalid")
    manifest = json.loads(raw.decode("utf-8"))
    from ai_chat.infrastructure.g2_ui_manifest_registry import approved_chat_unit_rule
    rule = approved_chat_unit_rule(filename=PRODUCT_MANIFEST_PATH.name, sha256=PRODUCT_MANIFEST_SHA256)
    _need(isinstance(rule, dict), "product_registry_rule_missing")
    storage = {
        "tenant_key": "public", "corpus_id": CORPUS_ID, "storage_partition_ticker": "TC05",
        "report_type": "g2_test_snapshot_tc05_msn_named_five_arrangers", "period_end_value": "2026-10-08",
        "period_end_is_semantic": False, "consolidated": True, "consolidated_is_semantic": False,
        "ticker_is_source_or_entity_identifier": False, "version_id": "g2ui-tc05-8b07921ab2343a6d97b94249d6b95", "version_id_max_length": 71,
    }
    _need(rule.get("g2_tc05_msn_arrangers_chat") is True and rule.get("sha256") == PRODUCT_MANIFEST_SHA256, "product_registry_rule_invalid")
    _need(rule.get("manifest_path") == str(PRODUCT_MANIFEST_PATH) and rule.get("storage_partition") == storage, "product_registry_storage_invalid")
    _need(manifest.get("g2_tc05_msn_arrangers_chat") is True and manifest.get("storage_partition") == storage, "product_manifest_storage_invalid")
    _need(manifest.get("source_reporting_scope") == "unknown" and manifest.get("source_ticker") == "MSN", "product_source_scope_invalid")
    _need(manifest.get("source_authority_status") == "NOT_VERIFIED" and manifest.get("factual_authority_verified") is False and manifest.get("human_direct_fact_approval") is False, "product_authority_promoted")
    _need(manifest.get("coverage_status") == "partial" and manifest.get("complete_source_coverage") is False, "product_coverage_promoted")
    auth_raw = STAGE_AUTH_PATH.read_bytes()
    _need(_sha(auth_raw) == STAGE_AUTH_SHA256, "stage_authorization_pin_invalid")
    auth = json.loads(auth_raw.decode("utf-8"))
    _need(auth.get("storage_partition") == storage and auth.get("status") == "AUTHORIZED_SCOPED_PRODUCT_IMPLEMENTATION_AND_ONE_PENDING_ENVELOPE_AFTER_ROOT_EXACT_REVIEW", "stage_authorization_scope_invalid")
    return manifest, rule


def _data_adapter():
    return _read_module(
        ROOT / "output/r3_g2_ui_20261007/full_runtime_enable001/tc05_msn_arrangers_chat_adapter_candidate001/tc05_msn_arrangers_chat_adapter001.py",
        "_tc05_product_data_adapter001", "5e4d1531e909a991a5d99abd5f11d72d00468b9500230684f4075e43bda59cb9",
    )


def _prep_contract():
    return _read_module(
        ROOT / "output/r3_g2_ui_20261007/full_runtime_enable001/tc05_msn_arrangers_chat_product_preparation001/tc05_msn_arrangers_chat_product_contract001.py",
        "_tc05_product_preparation_contract001", "0646589f9d8ca2fb419546e03525c7e5a75f5a73fc07d2470f4ece9424b575fe",
    )


def _strip_server_plan(payload: Mapping[str, Any], *, auth_service_plan: str | None) -> dict[str, Any]:
    _need(isinstance(payload, Mapping) and set(payload).issubset(_PAYLOAD_KEYS), "caller_payload_keys_unsupported")
    data = dict(payload)
    if "service_plan" in data:
        _need(auth_service_plan not in (None, "") and data.get("service_plan") == auth_service_plan, "server_service_plan_mismatch")
        data.pop("service_plan")
    return data


def _norm_text(value: Any) -> str:
    import unicodedata

    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


def is_tc05_candidate_text(value: Any) -> bool:
    """Recognize this exact source question family before HTTP drops selectors."""
    try:
        candidate_words = _norm_text(value).split()
        if tuple(candidate_words[:len(_CANDIDATE_PREFIX)]) != _CANDIDATE_PREFIX:
            return False
        approved = str(_product_manifest()[0]["caller_contract"]["approved_text"])
        approved_words = _norm_text(approved).split()
        # The first seven words are a narrow prefix from the approved question;
        # values beyond it are still routed to the scope guard, not a template.
        return len(approved_words) >= 7 and candidate_words[:7] == approved_words[:7]
    except Exception:
        return False


def validate_http_payload(payload: Mapping[str, Any]) -> bool | None:
    """Return None for unrelated text; otherwise accept only the pinned selectors."""
    if not isinstance(payload, Mapping) or not is_tc05_candidate_text(payload.get("text")):
        return None
    try:
        text = str(payload.get("text") or "")
        caller = _strip_server_plan(payload, auth_service_plan=None)
        # HTTP has no server-owned service_plan. Requiring the exact key set
        # here ensures unknown selectors fail before admission.
        approved = str(_product_manifest()[0]["caller_contract"]["approved_text"])
        _need(_norm_text(text) == _norm_text(approved), "caller_text_mismatch")
        _need(set(caller).issubset({"text", "ticker", "locale", "idempotency_key", "conversation_id"}), "caller_payload_keys_unsupported")
        _need(caller.get("ticker") in (None, "", "MSN"), "caller_ticker_unsupported")
        _need(caller.get("locale") in (None, "vi", "vi-VN"), "caller_locale_unsupported")
        _need(not caller.get("conversation_id") or isinstance(caller.get("conversation_id"), str), "caller_conversation_invalid")
        return True
    except Exception:
        return False


def _actual_requirements_match(obligation: Obligation, text: str) -> bool:
    req = obligation.requirements
    if req is None:
        return False
    try:
        from datetime import date

        return bool(
            _norm_text(obligation.query_text) == _norm_text(text)
            and obligation.kind == "structured_fact"
            and obligation.period is None
            and obligation.operation == "lookup"
            and obligation.fetch_all is False
            and not obligation.entities and not obligation.action_types and not obligation.relation_predicates
            and obligation.answer_role == "direct"
            and req.operation == "lookup"
            and req.requested_period == date(2023, 12, 31)
            and req.requested_periods == (date(2023, 12, 31),)
            and req.requested_period_from is None and req.requested_period_to is None
            and req.period_kind is None and req.requested_scope is None
            and req.knowledge_as_of is None and req.requested_unit is None
            and not req.metric_keys and not req.facets and not req.required_concepts
            and req.qualitative_concept is None and req.completeness_required is False
            and req.operand_order == "as_requested"
            and req.unresolved == ("financial_requirement_unresolved",)
            and len(req.output_requirements) == 1
            and req.output_requirements[0].component_kind == "result"
            and req.output_requirements[0].required is True
            and req.output_requirements[0].concept_id is None
            and _norm_text(req.output_requirements[0].originating_clause) == _norm_text(text)
        )
    except (AttributeError, TypeError, ValueError):
        return False


def _same_substantive_requirements(left: Obligation, right: Obligation) -> bool:
    """Compare compiler fields while allowing only normalized caller wording."""
    try:
        if left.requirements is None or right.requirements is None:
            return False
        left_data = asdict(left.requirements)
        right_data = asdict(right.requirements)
        left_outputs = left_data.get("output_requirements")
        right_outputs = right_data.get("output_requirements")
        if not isinstance(left_outputs, (list, tuple)) or not isinstance(right_outputs, (list, tuple)) or len(left_outputs) != len(right_outputs):
            return False
        for left_output, right_output in zip(left_outputs, right_outputs):
            if not isinstance(left_output, dict) or not isinstance(right_output, dict):
                return False
            if _norm_text(left_output.get("originating_clause")) != _norm_text(right_output.get("originating_clause")):
                return False
            left_output.pop("originating_clause", None)
            right_output.pop("originating_clause", None)
        return left_data == right_data
    except (AttributeError, TypeError, ValueError):
        return False


def _assert_prepared_server_requirement(prep: Any, candidate: Any) -> Obligation:
    """Run the legacy exact check only on the prep-created canonical execution view."""
    try:
        from ai_chat.application.request_normalization import normalize_obligations
        from ai_chat.application.routing import ObligationCompiler

        request = candidate.source_execution_request
        raw = ObligationCompiler().compile(request, tickers=())
        normalized = normalize_obligations(request, raw)
        _need(len(raw) == len(normalized) == 1, "prepared_server_obligation_count_invalid")
        canonical = normalized[0]
        prep._read_semantic_helper()._assert_actual_requirement(canonical, request.text)
        _need(_actual_requirements_match(canonical, request.text), "prepared_server_requirements_invalid")
        return canonical
    except Exception as exc:
        raise Tc05ProductRefusal("prepared_server_requirement_invalid") from exc


def validate_original_turn(
    *, text: str, payload: Mapping[str, Any], prior_context: Mapping[str, Any] | None,
    auth_service_plan: str | None, original_turn_request: TurnRequest | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]] | None:
    try:
        manifest, rule = _product_manifest()
        caller = _strip_server_plan(payload, auth_service_plan=auth_service_plan)
        _need(caller.get("text") == text, "caller_text_mismatch")
        caller_locale = caller.get("locale")
        _need(caller_locale in (None, "vi", "vi-VN"), "caller_locale_unsupported")
        _need(not prior_context, "prior_context_not_empty")
        proof_caller = dict(caller)
        proof_turn_request = original_turn_request
        if caller_locale == "vi-VN":
            # The existing Source/compiler contract is Vietnamese-neutral and
            # accepts `vi`; keep the original persisted/UI locale untouched,
            # while normalizing only this private semantic proof frame.
            proof_caller["locale"] = "vi"
            if proof_turn_request is not None:
                _need(proof_turn_request.locale == "vi-VN", "caller_locale_proof_mismatch")
                proof_turn_request = replace(proof_turn_request, locale="vi")
        prep = _prep_contract()
        candidate = prep.prepare_source_eligible_candidate(
            proof_caller, prior_context=prior_context or {}, original_turn_request=proof_turn_request,
        )
        adapter = _data_adapter()
        profile = adapter.load_verified_profile()
        _need(profile.get("manifest_sha256") == DATA_MANIFEST_SHA256, "accepted_data_manifest_mismatch")
        return manifest, rule, {"profile": profile, "candidate": candidate, "caller": caller}
    except Exception:
        return None


def _original_ticker_proof_request(request: TurnRequest, payload: Mapping[str, Any]) -> TurnRequest | None:
    """Rebuild the original caller frame without changing the execution request.

    The service may deliberately clear MSN from the operational ticker because
    it is only a printed-document filter for this approved contract. The
    persisted caller packet remains authoritative for proving that optional
    filter. This local copy is used only by the original-turn validator; the
    service/planner request continues to carry ticker=None.
    """
    if not isinstance(payload, Mapping):
        return None
    payload_ticker = payload.get("ticker")
    if payload_ticker not in (None, "", "MSN"):
        return None
    if getattr(request, "ticker", None) not in (None, ""):
        return None
    request_locale = getattr(request, "locale", None)
    if request_locale not in (None, "vi", "vi-VN"):
        return None
    # Preserve the caller's locale here. validate_original_turn performs the
    # one private Vietnamese normalization after checking this original frame.
    return replace(request, ticker=payload_ticker, context={})


def source_route_decision(*, request: TurnRequest, obligations: tuple[Obligation, ...], caller_packet: Mapping[str, Any], auth_service_plan: str | None, prior_context: Mapping[str, Any] | None) -> RouteDecision | None:
    original_turn_request = _original_ticker_proof_request(request, caller_packet)
    if original_turn_request is None:
        return None
    checked = validate_original_turn(
        text=request.text, payload=caller_packet, prior_context=prior_context,
        auth_service_plan=auth_service_plan, original_turn_request=original_turn_request,
    )
    if checked is None:
        return None
    try:
        manifest, rule, captured = checked
        _need(len(obligations) == 1, "actual_obligation_count_changed")
        obligation = obligations[0]
        prep = _prep_contract()
        canonical_obligation = _assert_prepared_server_requirement(prep, captured["candidate"])
        _need(_actual_requirements_match(obligation, request.text), "actual_requirements_changed")
        _need(_same_substantive_requirements(obligation, canonical_obligation), "actual_requirements_differ_from_prepared_contract")
        tagged = replace(obligation, concept_id=CONCEPT_ID, evidence_requirement="document")
        step = ExecutionStep("step-1", tagged.obligation_id, "R2", "document_explanation")
        candidate = CandidateRoute(tagged.obligation_id, "R2", "document_explanation", "partial", 0.9, "tc05_source_eligible_auto_document_route", CORPUS_ID)
        plan = ExecutionPlan(
            "request-execution/v3", "automatic", (tagged,), (step,), (candidate,),
            confidence=0.9, corpus_snapshot=CORPUS_ID,
        )
        _need(plan.mode == "automatic" and len(plan.steps) == 1 and plan.steps[0].route_id == "R2", "automatic_plan_invalid")
        return RouteDecision("R2", "document_explanation", "tc05_source_eligible_auto_document_route", "automatic", False, plan)
    except Exception:
        return None


def is_tc05_obligation(obligation: Any) -> bool:
    return bool(isinstance(obligation, Obligation) and obligation.concept_id == CONCEPT_ID)


def source_tickerless_context_profile(request: Any) -> dict[str, Any] | None:
    context = getattr(request, "context", None)
    if not isinstance(context, dict) or context.get(MARKER) is not True:
        return None
    payload = context.get("g2_tc05_original_payload")
    auth_plan = context.get("g2_tc05_auth_service_plan")
    prior = context.get("g2_tc05_prior_context")
    if not isinstance(payload, Mapping):
        return None
    payload_ticker = payload.get("ticker")
    if context.get("g2_tc05_original_payload_ticker") != payload_ticker:
        return None
    original_turn_request = _original_ticker_proof_request(request, payload)
    if original_turn_request is None:
        return None
    checked = validate_original_turn(
        text=str(getattr(request, "text", "")), payload=payload,
        prior_context=prior if isinstance(prior, Mapping) else {}, auth_service_plan=auth_plan,
        original_turn_request=original_turn_request,
    )
    return checked[2]["profile"] if checked else None


def validate_normalized_obligation(obligation: Obligation, *, text: str, ticker: str | None = None) -> dict[str, Any] | None:
    if not is_tc05_obligation(obligation) or ticker not in (None, "", "MSN") or _norm_text(obligation.query_text) != _norm_text(text):
        return None
    prep = _prep_contract()
    try:
        proof = prep.prepare_source_eligible_candidate({"text": text, "ticker": None}, prior_context={})
        canonical_obligation = _assert_prepared_server_requirement(prep, proof)
        normalized_obligation = replace(obligation, concept_id=None)
        _need(_actual_requirements_match(normalized_obligation, text), "normalized_scope_invalid")
        _need(_same_substantive_requirements(normalized_obligation, canonical_obligation), "normalized_requirements_differ_from_prepared_contract")
        return _product_manifest()[1]
    except Exception:
        return None


def build_answer_from_worker(*, native_answer: Mapping[str, Any], text: str, obligation_id: str) -> Answer:
    manifest, _rule = _product_manifest()
    adapter = _data_adapter()
    projection = adapter.project_native_packet_for_chat({"text": text, "ticker": None})
    profile = adapter.load_verified_profile()
    unit_key = str(manifest.get("unit_key") or UNIT_KEY)
    native_answers = profile["artifacts"]["native_answers"]
    entry = native_answers.get("answers", {}).get(unit_key)
    _need(isinstance(entry, Mapping) and isinstance(entry.get("answer"), Mapping), "pinned_native_answer_missing")
    _need(_json(native_answer) == _json(entry["answer"]), "worker_answer_differs_from_accepted_native_packet")
    _need(len(projection.answer.claims) == 5 and len(projection.answer.evidence) == 25, "projected_native_packet_scope_invalid")
    binding = {
        "product_manifest_sha256": PRODUCT_MANIFEST_SHA256,
        "data_manifest_sha256": DATA_MANIFEST_SHA256,
        "source_canonical_sha256": manifest["source_projection"]["canonical_raw_sha256"],
        "native_packet_semantic_sha256": manifest["native_projection"]["native_packet_semantic_sha256"],
        "unit_key": unit_key,
    }
    # Composition uses these trusted test-snapshot markers to keep the
    # already-verified Native answer text as one closed projection.  They are
    # added only after the worker answer has matched the pinned packet above.
    claims = tuple({
        **dict(claim),
        "obligation_id": obligation_id,
        "g2_test_snapshot": True,
        "test_business_code": "TC05",
        "g2_tc05_binding": binding,
    } for claim in projection.answer.claims)
    return replace(projection.answer, claims=claims, routing_metadata={**projection.answer.routing_metadata, "g2_tc05_product_manifest_sha256": PRODUCT_MANIFEST_SHA256})


def validate_automatic_execution_plan(plan: ExecutionPlan | None, request: TurnRequest) -> bool:
    try:
        if plan is None or plan.mode != "automatic" or len(plan.obligations) != 1 or len(plan.steps) != 1:
            return False
        obligation = plan.obligations[0]
        candidate = plan.candidates[0] if len(plan.candidates) == 1 else None
        if (
            not is_tc05_obligation(obligation)
            or plan.steps[0].route_id != "R2"
            or plan.steps[0].obligation_id != obligation.obligation_id
            or plan.steps[0].capability_id != "document_explanation"
            or plan.steps[0].depends_on
            or candidate is None or candidate.obligation_id != obligation.obligation_id
            or candidate.route_id != "R2" or candidate.reason_code != "tc05_source_eligible_auto_document_route"
            or plan.corpus_snapshot != CORPUS_ID
            or request.capability_id is not None
            or request.known_as_of not in (None, "")
            or request.ticker not in (None, "", "MSN")
            or not _actual_requirements_match(obligation, request.text)
            or source_tickerless_context_profile(request) is None
        ):
            return False
        return True
    except (AttributeError, TypeError, ValueError):
        return False


def _expected_component_answer(*, obligation_id: str, phase: str) -> tuple[Answer, Any, Any]:
    _need(phase in {"raw", "step", "final"}, "component_phase_invalid")
    adapter = _data_adapter()
    manifest, _rule = _product_manifest()
    projection = adapter.project_native_packet_for_chat({"text": manifest["caller_contract"]["approved_text"], "ticker": None})
    binding = {
        "product_manifest_sha256": PRODUCT_MANIFEST_SHA256,
        "data_manifest_sha256": DATA_MANIFEST_SHA256,
        "source_canonical_sha256": manifest["source_projection"]["canonical_raw_sha256"],
        "native_packet_semantic_sha256": manifest["native_projection"]["native_packet_semantic_sha256"],
        "unit_key": UNIT_KEY,
    }
    expected = replace(projection.answer, claims=tuple({
        **dict(c),
        "obligation_id": obligation_id,
        "g2_test_snapshot": True,
        "test_business_code": "TC05",
        "g2_tc05_binding": binding,
    } for c in projection.answer.claims), routing_metadata={**projection.answer.routing_metadata, "g2_tc05_product_manifest_sha256": PRODUCT_MANIFEST_SHA256})
    from ai_chat.application.planned_execution import _bind_component
    if phase in {"step", "final"}:
        expected = _bind_component(expected, "step-1:None", obligation_id)
        # The document dispatcher binds the tickerless component as
        # ``step-1:None``; execute_resolved_plan then binds that complete
        # step as ``step-1`` before the service's step-level validation.
        expected = _bind_component(expected, "step-1", obligation_id)
    if phase == "final":
        ids = [receipt.evidence_id for receipt in expected.evidence]
        expected = replace(expected, routing_metadata={
            **expected.routing_metadata,
            "obligation_results": [{"step_id": "step-1", "obligation_id": obligation_id, "route_id": "R2", "status": "partial", "claim_count": 5, "evidence_ids": ids, "reason": None, "source_status": "partial", "derived_claim_count": 0}],
            "component_states": {"R2": "partial"}, "operation_failures": [], "execution_contract": "request-execution/v3",
        })
    return expected, adapter, projection.source_receipt_pairs


def validate_component_answer(answer: Answer, *, obligation_id: str, phase: str) -> bool:
    try:
        expected, adapter, source_receipt_pairs = _expected_component_answer(obligation_id=obligation_id, phase=phase)
        adapter.assert_scope_partition(answer, source_receipt_pairs)
        return (
            answer.state == expected.state and answer.text == expected.text
            and answer.capability_id == expected.capability_id and answer.degradation == expected.degradation
            and _json(answer.claims) == _json(expected.claims)
            and _json([asdict(item) for item in answer.evidence]) == _json([asdict(item) for item in expected.evidence])
            and all(answer.routing_metadata.get(k) == v for k, v in expected.routing_metadata.items())
            and (phase != "final" or set(answer.routing_metadata) <= set(expected.routing_metadata) | {"presentation"})
            and (phase != "final" or answer.routing_metadata.get("execution_contract") == "request-execution/v3")
        )
    except Exception:
        return False


def _trusted_delivery_obligation(obligation_id: str, *, original_text: str | None = None, locale: str = "vi") -> Obligation:
    manifest, _rule = _product_manifest()
    approved_text = str(manifest["caller_contract"]["approved_text"])
    text = approved_text if original_text is None else original_text
    _need(isinstance(text, str) and _norm_text(text) == _norm_text(approved_text), "trusted_delivery_caller_text_invalid")
    _need(locale in ("vi", "vi-VN"), "trusted_delivery_locale_unsupported")
    proof_locale = "vi" if locale == "vi-VN" else locale
    request = TurnRequest(text, "tc05-delivery-rebuild", locale=proof_locale)
    from ai_chat.application.request_normalization import normalize_obligations
    from ai_chat.application.routing import ObligationCompiler

    prep = _prep_contract()
    proof = prep.prepare_source_eligible_candidate(
        {"text": text, "ticker": None, "locale": proof_locale}, prior_context={}, original_turn_request=request,
    )
    canonical_obligation = _assert_prepared_server_requirement(prep, proof)
    normalized = normalize_obligations(request, ObligationCompiler().compile(request, tickers=()))
    _need(len(normalized) == 1, "trusted_delivery_obligation_count_invalid")
    source_obligation = normalized[0]
    _need(source_obligation.obligation_id == obligation_id, "trusted_delivery_obligation_id_invalid")
    _need(_actual_requirements_match(source_obligation, text), "trusted_delivery_requirements_invalid")
    _need(_same_substantive_requirements(source_obligation, canonical_obligation), "trusted_delivery_requirements_differ_from_prepared_contract")
    obligation = replace(source_obligation, concept_id=CONCEPT_ID, evidence_requirement="document")
    return obligation


def validate_final_delivery(
    answer: Answer, *, obligation_id: str, locale: str = "vi", original_text: str | None = None,
) -> dict[str, Any]:
    valid = False
    try:
        _need(locale in ("vi", "vi-VN"), "delivery_locale_unsupported")
        component_valid = validate_component_answer(answer, obligation_id=obligation_id, phase="final")
        expected, _adapter, _pairs = _expected_component_answer(obligation_id=obligation_id, phase="final")
        obligation = _trusted_delivery_obligation(obligation_id, original_text=original_text, locale=locale)
        from ai_chat.application.answer_composition import compose_answer

        rebuilt = compose_answer(expected, (obligation,), locale=locale)
        expected_presentation = rebuilt.routing_metadata.get("presentation")
        actual_presentation = answer.routing_metadata.get("presentation")
        valid = bool(
            component_valid
            and rebuilt.state == expected.state
            and rebuilt.text == expected.text
            and isinstance(expected_presentation, dict)
            and isinstance(actual_presentation, dict)
            and _json(actual_presentation) == _json(expected_presentation)
        )
    except Exception:
        valid = False
    return {
        "valid": valid,
        "policy_version": "tc05-source-closed-delivery/2",
        "accepted_claims": 5 if valid else 0,
        "required_claims": 5,
        "missing_components": [] if valid else ["tc05_source_projection"],
        "delivery_missing_reasons": [] if valid else ["tc05_source_projection_invalid"],
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "human_direct_fact_approval": False,
        "coverage_status": "partial",
        "complete_source_coverage": False,
    }
