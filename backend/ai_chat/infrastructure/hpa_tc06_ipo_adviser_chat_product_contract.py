from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import unicodedata
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any, Mapping

from ai_chat.application.routing import RouteDecision
from ai_chat.domain.contracts import Answer, CandidateRoute, ExecutionPlan, ExecutionStep, Obligation, TurnRequest


ROOT = Path("D:/VSCode/AICHAT_STOCK")
OVERLAY = ROOT / "output/r3_g2_ui_20261008/full_runtime_enable001/hpa_tc06_ipo_adviser_chat_product_overlay003"
PRODUCT_MANIFEST_PATH = ROOT / "output/r3_g2_ui_20261008/full_runtime_enable001/hpa_tc06_ipo_adviser_chat_product_overlay002/data/candidate_hpa_tc06_ipo_adviser_chat_product_manifest002.json"
PRODUCT_MANIFEST_SHA256 = "575f7e620cb5364746326ac2a36dfa8431fb80fd23fd756d128757e331a83ef9"
DATA_HELPER_PATH = ROOT / "output/r3_g2_ui_20261008/full_runtime_enable001/hpa_tc06_ipo_adviser_chat_candidate001/helper/hpa_tc06_ipo_adviser_chat_contract001.py"
DATA_HELPER_SHA256 = "1b35108c5aabedb8173c4838bf1dacbd7a93b3a1d38fbf446eb9091c40c54b56"
SEMANTIC_HELPER_PATH = ROOT / "output/r3_g2_ui_20261008/full_runtime_enable001/hpa_tc06_ipo_adviser_chat_product_overlay003/helper/hpa_tc06_source_semantic_plan003.py"
SEMANTIC_HELPER_SHA256 = "321e29764104ebe6cef95bc8e0b82f70c56eb115f862f4af3fdc1f5f00db6fe3"
PAIRED_ADAPTER_PATH = ROOT / "output/r3_g2_ui_20261008/full_runtime_enable001/hpa_tc06_ipo_adviser_chat_product_overlay002/helper/hpa_tc06_paired_receipt_adapter_current_product001.py"
PAIRED_ADAPTER_SHA256 = "eb00d46159ab51e8b3a175674bcd7168a1c2ba24e453aacb71c66b98ad34ecdf"
STAGE_AUTH_PATH = ROOT / "output/r3_g2_ui_20261008/full_runtime_enable001/root_hpa_tc06_one_sqlite_stage_contract_authorization001.json"
STAGE_AUTH_SHA256 = "130f50fe1efc763d93e1223cefad4d1c2d0bf09313f9643eb9b774c3ef22b656"
DATA_MANIFEST_SHA256 = "8e04f94418f0f9dc7212b35597bb97eaf1063545af622ef4b3f23aaa9323769d"
ROOT_LOCK_SHA256 = "137e88d7900eeb91641e54b2437b1e9873540ffb4bb67148a2e913252fa0e638"
SEMANTIC_EXPECTED_SHA256 = "63d2f5e90e37f8fbc23eb1a194705c8e94a2217e4ad455c444e8575d9298cf2f"
CONCEPT_ID = "g2_tc06_hpa_named_ipo_source_adviser"
MARKER = "g2_hpa_tc06_source_eligible_auto"
CORPUS_ID = "g2-bounded-chat-test-20261007"
UNIT_KEY = "tc06_hpa_named_ipo_source_adviser"
_HTTP_KEYS = frozenset({"text", "query_text", "ticker", "tickers", "requested_tickers", "locale", "idempotency_key", "conversation_id"})
_SERVICE_KEYS = _HTTP_KEYS | {"service_plan", "capability_id", "known_as_of"}


class HpaTc06Refusal(ValueError):
    pass


def _need(ok: bool, code: str) -> None:
    if not ok:
        raise HpaTc06Refusal(code)


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _norm(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _load_module(path: Path, module_name: str, digest: str):
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise HpaTc06Refusal(f"{module_name}_unavailable") from exc
    _need(_sha(raw) == digest, f"{module_name}_pin_mismatch")
    if module_name in sys.modules:
        return sys.modules[module_name]
    spec = importlib.util.spec_from_file_location(module_name, path)
    _need(spec is not None and spec.loader is not None, f"{module_name}_loader_missing")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        sys.modules.pop(module_name, None)
        raise HpaTc06Refusal(f"{module_name}_load_failed") from exc
    return module


def _read_json(path: Path, digest: str, label: str) -> tuple[bytes, dict[str, Any]]:
    try:
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HpaTc06Refusal(f"{label}_unavailable") from exc
    _need(_sha(raw) == digest and isinstance(value, dict), f"{label}_pin_mismatch")
    return raw, value


def _product() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    raw, manifest = _read_json(PRODUCT_MANIFEST_PATH, PRODUCT_MANIFEST_SHA256, "product_manifest")
    auth_raw, auth = _read_json(STAGE_AUTH_PATH, STAGE_AUTH_SHA256, "stage_authorization")
    from ai_chat.infrastructure.g2_ui_manifest_registry import approved_chat_unit_rule

    rule = approved_chat_unit_rule(filename=PRODUCT_MANIFEST_PATH.name, sha256=PRODUCT_MANIFEST_SHA256)
    storage = auth.get("storage_partition")
    _need(isinstance(rule, dict), "registry_rule_missing")
    _need(isinstance(storage, dict) and rule.get("storage_partition") == storage == manifest.get("storage_partition"), "storage_partition_mismatch")
    _need(rule.get("g2_hpa_tc06_ipo_adviser_chat") is True and manifest.get("g2_hpa_tc06_ipo_adviser_chat") is True, "hpa_registry_rule_missing")
    _need(rule.get("manifest_path") == str(PRODUCT_MANIFEST_PATH) and rule.get("sha256") == PRODUCT_MANIFEST_SHA256, "registry_manifest_binding_invalid")
    _need(rule.get("unit_key") == UNIT_KEY == manifest.get("unit_key"), "unit_key_invalid")
    _need(tuple(rule.get("business_codes") or ()) == ("TC06",) and rule.get("test_corpus_id") == CORPUS_ID, "registry_business_scope_invalid")
    _need(manifest.get("source_ticker") is None and manifest.get("native_ticker") is None and manifest.get("native_query_ticker") == "", "source_or_native_ticker_promoted")
    _need(manifest.get("source_reporting_scope") == "unknown", "source_scope_promoted")
    _need(manifest.get("source_authority_status") == "NOT_VERIFIED" and manifest.get("factual_authority_verified") is False and manifest.get("human_direct_fact_approval") is False, "authority_promoted")
    _need(manifest.get("coverage_status") == "partial" and manifest.get("complete_source_coverage") is False, "coverage_promoted")
    _need(manifest.get("product_accepted") is False and manifest.get("database_write") is False and manifest.get("live_apply") is False, "candidate_boundary_changed")
    _need(manifest.get("artifact_pins", {}).get("root_stage_authorization", {}).get("sha256") == STAGE_AUTH_SHA256, "stage_auth_manifest_pin_invalid")
    _need(manifest.get("data_manifest") == {
        "path": str(ROOT / "output/r3_g2_ui_20261008/full_runtime_enable001/hpa_tc06_ipo_adviser_chat_candidate001/data/candidate_hpa_tc06_ipo_adviser_chat_manifest001.json"),
        "sha256": DATA_MANIFEST_SHA256,
    }, "data_manifest_pin_invalid")
    _need(manifest.get("artifact_pins", {}).get("root_data_lock", {}).get("sha256") == ROOT_LOCK_SHA256, "root_data_lock_pin_invalid")
    _need(manifest.get("artifact_pins", {}).get("semantic_expected_contract", {}).get("sha256") == SEMANTIC_EXPECTED_SHA256, "semantic_expected_pin_invalid")
    _need(_sha(auth_raw) == STAGE_AUTH_SHA256 and auth.get("source_ticker") is None and auth.get("native_query_ticker") is None, "stage_auth_scope_invalid")
    _need(auth.get("source_reporting_scope") == "unknown" and auth.get("ordinary_review_snapshot_must_be_exact") is True, "stage_auth_source_context_invalid")
    _need(auth.get("current_chat_accepted") is False and auth.get("whole_code_accepted") is False, "stage_auth_acceptance_overstated")
    return manifest, rule, auth


def _data_helper():
    return _load_module(DATA_HELPER_PATH, "hpa_tc06_ipo_adviser_chat_contract001", DATA_HELPER_SHA256)


def _semantic_helper():
    return _load_module(SEMANTIC_HELPER_PATH, "hpa_tc06_source_semantic_plan003", SEMANTIC_HELPER_SHA256)


def _paired_adapter():
    return _load_module(PAIRED_ADAPTER_PATH, "hpa_tc06_paired_receipt_adapter_current_product001", PAIRED_ADAPTER_SHA256)


def is_hpa_candidate_text(text: Any) -> bool:
    try:
        manifest, _rule, _auth = _product()
        approved = str(manifest["caller_contract"]["approved_text"])
        words = _norm(approved).split()
        candidate = _norm(text).split()
        return len(words) >= 7 and candidate[:7] == words[:7]
    except Exception:
        return False


def _validate_payload(payload: Mapping[str, Any], *, service_plan: str | None, allow_service_plan: bool) -> dict[str, Any]:
    _need(isinstance(payload, Mapping), "original_payload_invalid")
    allowed = _SERVICE_KEYS if allow_service_plan else _HTTP_KEYS
    _need(set(payload).issubset(allowed), "original_payload_has_unsupported_selector")
    data = dict(payload)
    if "service_plan" in data:
        _need(allow_service_plan and service_plan not in (None, "") and data.get("service_plan") == service_plan, "server_service_plan_mismatch")
        data.pop("service_plan")
    if allow_service_plan:
        # The service repository persists these two request fields on every
        # turn. They are accepted only in their empty form; neither may add a
        # selector to this source-bound lookup.
        _need(data.get("capability_id") in (None, ""), "capability_selector_unsupported")
        _need(data.get("known_as_of") in (None, ""), "known_as_of_selector_unsupported")
        data.pop("capability_id", None)
        data.pop("known_as_of", None)
    manifest, _rule, _auth = _product()
    approved = str(manifest["caller_contract"]["approved_text"])
    text = data.get("text")
    _need(isinstance(text, str) and _norm(text) == _norm(approved), "original_question_outside_source_contract")
    if "query_text" in data:
        _need(_norm(data.get("query_text")) == _norm(text), "shadow_query_changed_original_question")
    _need(data.get("ticker") in (None, "") or isinstance(data.get("ticker"), str) and not data.get("ticker", "").strip(), "source_ticker_must_remain_absent")
    for key in ("tickers", "requested_tickers"):
        _need(key not in data or data[key] is None or data[key] == "" or isinstance(data[key], (list, tuple)) and len(data[key]) == 0, "ticker_selector_unsupported")
    _need(data.get("locale") in (None, "vi", "vi-VN"), "caller_locale_unsupported")
    _need(data.get("conversation_id") in (None, ""), "prior_conversation_not_supported")
    return data


def validate_http_payload(payload: Mapping[str, Any]) -> bool | None:
    if not isinstance(payload, Mapping) or not is_hpa_candidate_text(payload.get("text")):
        return None
    try:
        _validate_payload(payload, service_plan=None, allow_service_plan=False)
        return True
    except Exception:
        return False


def _proof_request(request: TurnRequest, caller: Mapping[str, Any]) -> TurnRequest:
    _need(isinstance(request, TurnRequest), "turn_request_missing")
    _need(request.conversation_id is None, "followup_conversation_not_supported")
    _need(request.capability_id is None and request.known_as_of is None, "capability_or_cutoff_selector_unsupported")
    _need(request.ticker is None or isinstance(request.ticker, str) and not request.ticker.strip(), "turn_ticker_must_remain_absent")
    _need(request.locale in (None, "vi", "vi-VN"), "turn_locale_unsupported")
    _need(request.context in ({}, None), "turn_context_selector_unsupported")
    _need(isinstance(request.idempotency_key, str) and bool(request.idempotency_key.strip()), "idempotency_key_missing")
    locale = "vi" if request.locale == "vi-VN" else (request.locale or "vi")
    return replace(request, text=str(caller["text"]), ticker=None, locale=locale, capability_id=None, known_as_of=None, context={})


def validate_original_turn(
    *, text: str, payload: Mapping[str, Any], prior_context: Mapping[str, Any] | None,
    auth_service_plan: str | None, auth_locale: str | None = None,
    original_turn_request: TurnRequest | None = None,
):
    try:
        manifest, rule, _auth = _product()
        _need(auth_service_plan == "free", "hpa_tc06_free_plan_required")
        _need(auth_locale == "vi", "hpa_tc06_vietnamese_locale_required")
        caller = _validate_payload(payload, service_plan=auth_service_plan, allow_service_plan=True)
        _need(_norm(caller.get("text")) == _norm(text), "turn_text_differs_from_original_payload")
        _need("service_plan" in payload and auth_service_plan not in (None, ""), "durable_service_plan_missing")
        _need(not prior_context, "prior_context_not_empty")
        _need(isinstance(original_turn_request, TurnRequest), "original_turn_request_missing")
        proof = _proof_request(original_turn_request, caller)
        helper = _data_helper()
        profile = helper.load_profile()
        _need(profile.get("manifest_sha256") == DATA_MANIFEST_SHA256, "accepted_data_profile_pin_invalid")
        prepared = _semantic_helper().prepare_hpa_semantic_plan(proof)
        _need(prepared.get("status") == "HPA_SOURCE_GATED_SEMANTIC_PREPARATION_ONLY", "source_semantic_gate_failed")
        return manifest, rule, {"profile": profile, "caller": caller, "prepared": prepared, "proof_request": proof}
    except Exception:
        return None


def _bind_original_text(obligation: Obligation, original_text: str) -> Obligation:
    """Keep the exact caller spelling in every clause-bearing obligation field."""
    requirements = obligation.requirements
    if requirements is not None:
        requirements = replace(
            requirements,
            output_requirements=tuple(
                replace(item, originating_clause=original_text)
                for item in requirements.output_requirements
            ),
        )
    return replace(obligation, query_text=original_text, requirements=requirements)


def source_route_decision(
    *, request: TurnRequest, obligations: tuple[Obligation, ...], caller_packet: Mapping[str, Any],
    auth_service_plan: str | None, auth_locale: str | None,
    prior_context: Mapping[str, Any] | None,
) -> RouteDecision | None:
    try:
        original = replace(request, context={}, conversation_id=None, ticker=caller_packet.get("ticker"), capability_id=None, known_as_of=None)
        checked = validate_original_turn(
            text=request.text, payload=caller_packet, prior_context=prior_context,
            auth_service_plan=auth_service_plan, auth_locale=auth_locale,
            original_turn_request=original,
        )
        _need(checked is not None, "original_source_caller_refused")
        manifest, _rule, capture = checked
        prepared = capture["prepared"]
        original_observation = prepared.get("original_generic_observation")
        original_normalized = original_observation.get("normalized_obligations") if isinstance(original_observation, Mapping) else None
        _need(isinstance(original_normalized, list) and len(original_normalized) == 1 and len(obligations) == 1, "generic_compiler_observation_missing")
        actual = asdict(obligations[0])
        _need(_json(actual) == _json(original_normalized[0]), "original_compiler_normalizer_observation_changed")
        expected, _observation, _helper, _profile, _freeze = _semantic_helper()._load_expected_inputs()
        obligation = _bind_original_text(
            _semantic_helper()._obligation_from_contract(expected), request.text,
        )
        _need(obligation.concept_id == CONCEPT_ID and obligation.obligation_id == "hpa-tc06-source-adviser-1", "approved_source_obligation_changed")
        step = ExecutionStep("step-1", obligation.obligation_id, "R2", "document_explanation")
        candidate = CandidateRoute(obligation.obligation_id, "R2", "document_explanation", "partial", 0.9, "hpa_tc06_source_discovered_r2", CORPUS_ID)
        plan = ExecutionPlan("request-execution/v3", "automatic", (obligation,), (step,), (candidate,), confidence=0.9, corpus_snapshot=CORPUS_ID)
        _need(_automatic_execution_plan_shape_valid(plan, request), "approved_source_plan_invalid")
        return RouteDecision("R2", "document_explanation", "hpa_tc06_source_discovered_r2", "automatic", False, plan)
    except Exception:
        return None


def is_hpa_obligation(obligation: Any) -> bool:
    return isinstance(obligation, Obligation) and obligation.concept_id == CONCEPT_ID


def source_tickerless_context_profile(request: Any) -> dict[str, Any] | None:
    context = getattr(request, "context", None)
    if not isinstance(context, dict) or context.get(MARKER) is not True:
        return None
    payload = context.get("g2_hpa_tc06_original_payload")
    auth_plan = context.get("g2_hpa_tc06_auth_service_plan")
    auth_locale = context.get("g2_hpa_tc06_auth_locale")
    prior = context.get("g2_hpa_tc06_prior_context")
    if not isinstance(payload, Mapping) or context.get("g2_hpa_tc06_manifest_sha256") != PRODUCT_MANIFEST_SHA256:
        return None
    original = replace(request, context={}, conversation_id=None, ticker=payload.get("ticker"), capability_id=None, known_as_of=None)
    checked = validate_original_turn(
        text=str(getattr(request, "text", "")), payload=payload,
        prior_context=prior if isinstance(prior, Mapping) else {}, auth_service_plan=auth_plan,
        auth_locale=auth_locale,
        original_turn_request=original,
    )
    return checked[2]["profile"] if checked else None


def validate_normalized_obligation(obligation: Obligation, *, text: str, ticker: str | None = None) -> dict[str, Any] | None:
    try:
        if not is_hpa_obligation(obligation) or ticker not in (None, "") or _norm(obligation.query_text) != _norm(text):
            return None
        expected, _observation, _helper, _profile, _freeze = _semantic_helper()._load_expected_inputs()
        source = _bind_original_text(
            _semantic_helper()._obligation_from_contract(expected), obligation.query_text,
        )
        _need(_json(asdict(obligation)) == _json(asdict(source)), "normalized_hpa_obligation_changed")
        return _product()[1]
    except Exception:
        return None


def _automatic_execution_plan_shape_valid(plan: ExecutionPlan | None, request: TurnRequest) -> bool:
    try:
        if plan is None or plan.mode != "automatic" or len(plan.obligations) != 1 or len(plan.steps) != 1 or len(plan.candidates) != 1:
            return False
        obligation = plan.obligations[0]
        step, candidate = plan.steps[0], plan.candidates[0]
        return bool(
            is_hpa_obligation(obligation)
            and step.step_id == "step-1" and step.obligation_id == obligation.obligation_id and step.route_id == "R2"
            and step.capability_id == "document_explanation" and not step.depends_on
            and candidate.obligation_id == obligation.obligation_id and candidate.route_id == "R2"
            and candidate.reason_code == "hpa_tc06_source_discovered_r2" and plan.corpus_snapshot == CORPUS_ID
            and request.capability_id is None and request.known_as_of is None
            and request.ticker is None
            and validate_normalized_obligation(obligation, text=str(request.text), ticker=request.ticker) is not None
        )
    except Exception:
        return False


def validate_automatic_execution_plan(plan: ExecutionPlan | None, request: TurnRequest) -> bool:
    return bool(
        _automatic_execution_plan_shape_valid(plan, request)
        and source_tickerless_context_profile(request) is not None
    )


def _binding() -> dict[str, Any]:
    manifest, _rule, _auth = _product()
    return {
        "product_manifest_sha256": PRODUCT_MANIFEST_SHA256,
        "data_manifest_sha256": DATA_MANIFEST_SHA256,
        "root_lock_sha256": ROOT_LOCK_SHA256,
        "source_canonical_sha256": manifest["artifact_pins"]["source_canonical"]["sha256"],
        "native_packet_semantic_sha256": manifest["native_projection"]["full_native_packet_semantic_sha256"],
        "concept_id": CONCEPT_ID,
        "unit_key": UNIT_KEY,
    }


def _accepted_native_entry(profile: Mapping[str, Any]) -> dict[str, Any]:
    root_lock = profile.get("root_lock")
    artifacts = profile.get("artifacts")
    native_packet = artifacts.get("native_answers") if isinstance(artifacts, Mapping) else None
    query = root_lock.get("expected_native_normalized_query") if isinstance(root_lock, Mapping) else None
    answers = native_packet.get("answers") if isinstance(native_packet, Mapping) else None
    query_name = query.get("name") if isinstance(query, Mapping) else None
    _need(
        isinstance(answers, Mapping) and isinstance(query_name, str) and bool(query_name)
        and set(answers) == {query_name} and isinstance(answers.get(query_name), dict),
        "accepted_native_query_entry_invalid",
    )
    return answers[query_name]


def build_answer_from_worker(*, worker_output: Mapping[str, Any], text: str, obligation_id: str) -> Answer:
    _need(isinstance(worker_output, Mapping), "worker_output_missing")
    packet = worker_output.get("hpa_tc06_native_packet")
    _need(isinstance(packet, Mapping) and worker_output.get("hpa_tc06_native_answer_verified") is True, "verified_native_packet_missing")
    helper = _data_helper()
    profile = helper.load_profile()
    canonical = profile["artifacts"]["source_canonical"]
    helper.validate_candidate({"text": text, "ticker": None}, canonical, packet, profile)
    manifest, _rule, _auth = _product()
    approved_text = str(manifest["caller_contract"]["approved_text"])
    _need(_norm(text) == _norm(approved_text), "worker_answer_caller_changed")
    accepted_entry = _accepted_native_entry(profile)
    native_answer = accepted_entry["answer"]
    _need(_json(packet) == _json(profile["artifacts"]["native_answers"]), "worker_native_packet_changed")
    pair = _paired_adapter()
    answer = pair._answer_from_native(native_answer)
    binding = _binding()
    claims = tuple({
        **dict(claim),
        "concept_id": CONCEPT_ID,
        "obligation_id": obligation_id,
        "g2_test_snapshot": True,
        "test_business_code": "TC06",
        "g2_hpa_tc06_binding": binding,
    } for claim in answer.claims)
    routing = {
        **dict(answer.routing_metadata),
        "g2_hpa_tc06_product_manifest_sha256": PRODUCT_MANIFEST_SHA256,
        "g2_hpa_tc06_data_manifest_sha256": DATA_MANIFEST_SHA256,
        "g2_hpa_tc06_source_authority_status": "NOT_VERIFIED",
        "g2_hpa_tc06_coverage_status": "partial",
    }
    return replace(answer, claims=claims, routing_metadata=routing)


def _expected_initial(*, obligation_id: str, phase: str) -> Answer:
    _need(phase in {"raw", "source_step", "step", "final"}, "answer_phase_invalid")
    manifest, _rule, _auth = _product()
    profile = _data_helper().load_profile()
    native_packet = profile["artifacts"]["native_answers"]
    entry = _accepted_native_entry(profile)
    answer = _paired_adapter()._answer_from_native(entry["answer"])
    binding = _binding()
    claims = tuple({
        **dict(claim),
        "concept_id": CONCEPT_ID,
        "obligation_id": obligation_id,
        "g2_test_snapshot": True,
        "test_business_code": "TC06",
        "g2_hpa_tc06_binding": binding,
    } for claim in answer.claims)
    answer = replace(answer, claims=claims, routing_metadata={
        **dict(answer.routing_metadata),
        "g2_hpa_tc06_product_manifest_sha256": PRODUCT_MANIFEST_SHA256,
        "g2_hpa_tc06_data_manifest_sha256": DATA_MANIFEST_SHA256,
        "g2_hpa_tc06_source_authority_status": "NOT_VERIFIED",
        "g2_hpa_tc06_coverage_status": "partial",
    })
    if phase == "source_step":
        # R2 validates the component after its per-entity bind and before the
        # enclosing execution step applies the second bind.
        from ai_chat.application.planned_execution import _bind_component
        answer = _bind_component(answer, "step-1:None", obligation_id)
    if phase in {"step", "final"}:
        from ai_chat.application.planned_execution import _bind_component, _merge
        answer = _bind_component(answer, "step-1:None", obligation_id)
        answer = _merge([answer])
        answer = _bind_component(answer, "step-1", obligation_id)
    if phase == "final":
        answer = replace(answer, routing_metadata={
            **dict(answer.routing_metadata),
            "obligation_results": [{
                "step_id": "step-1", "obligation_id": obligation_id, "route_id": "R2", "status": "partial",
                "claim_count": 1, "evidence_ids": [receipt.evidence_id for receipt in answer.evidence],
                "reason": None, "source_status": "partial", "derived_claim_count": 0,
            }],
            "component_states": {"R2": "partial"}, "operation_failures": [], "execution_contract": "request-execution/v3",
        })
    return answer


def validate_component_answer(answer: Answer, *, obligation_id: str, phase: str) -> bool:
    try:
        expected = _expected_initial(obligation_id=obligation_id, phase=phase)
        helper = _data_helper()
        profile = helper.load_profile()
        native_entry = _accepted_native_entry(profile)
        pairs = _paired_adapter()._original_pairs(
            _paired_adapter()._load_trust_inputs()[0], native_entry,
        )
        helper_source_pairs = [{"claim_scope": row["source_claim_scope"], "evidence_id": row["source_evidence_id"]} for row in pairs]
        _paired_adapter()._pair_projection(_paired_adapter()._answer_json(answer), pairs)
        _paired_adapter()._validate_bound_answer(
            _paired_adapter()._answer_from_native(native_entry["answer"]),
            _paired_adapter()._answer_json(answer) if phase in {"step", "final"} else _paired_adapter()._answer_json(answer),
            pairs, step_id="step-1:None" if phase == "source_step" else "step-1", obligation_id=obligation_id,
        ) if phase in {"step", "final"} else None
        actual = asdict(answer)
        wanted = asdict(expected)
        if phase == "final":
            # The final composition adds the trusted display block after the
            # execution summary. Its exact expected value is checked by the
            # independent final-delivery validator below.
            for key in ("routing_metadata",):
                actual_value, wanted_value = dict(actual[key]), dict(wanted[key])
                actual_value.pop("presentation", None)
                wanted_value.pop("presentation", None)
                if actual_value != wanted_value:
                    return False
        return bool(
            actual["state"] == wanted["state"] and actual["text"] == wanted["text"]
            and actual["capability_id"] == wanted["capability_id"] and actual["degradation"] == wanted["degradation"]
            and actual["claims"] == wanted["claims"] and actual["evidence"] == wanted["evidence"]
            and (phase == "final" or actual["routing_metadata"] == wanted["routing_metadata"])
            and len(helper_source_pairs) == 5
        )
    except Exception:
        return False


def validate_composable_answer(answer: Answer, *, obligation_id: str) -> bool:
    """Close the pre-render HPA answer to the full pinned Native projection."""
    try:
        manifest, _rule, _auth = _product()
        helper = _data_helper()
        profile = helper.load_profile()
        native_packet = profile["artifacts"]["native_answers"]
        canonical = profile["artifacts"]["source_canonical"]
        helper.validate_candidate(
            {"text": manifest["caller_contract"]["approved_text"], "ticker": None},
            canonical, native_packet, profile,
        )
        expected = _expected_initial(obligation_id=obligation_id, phase="final")
        native_entry = _accepted_native_entry(profile)
        paired = _paired_adapter()
        pairs = paired._original_pairs(paired._load_trust_inputs()[0], native_entry)
        paired._pair_projection(paired._answer_json(answer), pairs)
        return asdict(answer) == asdict(expected)
    except Exception:
        return False


def _trusted_obligation(obligation_id: str, original_text: str, locale: str) -> Obligation:
    _need(locale in ("vi", "vi-VN"), "delivery_locale_unsupported")
    manifest, _rule, _auth = _product()
    approved = manifest["caller_contract"]["approved_text"]
    _need(_norm(original_text) == _norm(approved), "delivery_original_caller_invalid")
    expected, _observation, _helper, _profile, _freeze = _semantic_helper()._load_expected_inputs()
    obligation = _semantic_helper()._obligation_from_contract(expected)
    obligation = _bind_original_text(obligation, original_text)
    _need(obligation.obligation_id == obligation_id and obligation.concept_id == CONCEPT_ID, "delivery_obligation_binding_invalid")
    return obligation


def validate_final_delivery(answer: Answer, *, obligation_id: str, locale: str, original_text: str) -> dict[str, Any]:
    valid = False
    try:
        trusted = _expected_initial(obligation_id=obligation_id, phase="final")
        profile = _data_helper().load_profile()
        native_entry = _accepted_native_entry(profile)
        paired = _paired_adapter()
        pairs = paired._original_pairs(paired._load_trust_inputs()[0], native_entry)
        paired._pair_projection(paired._answer_json(trusted), pairs)
        obligation = _trusted_obligation(obligation_id, original_text, locale)
        from ai_chat.application.answer_composition import compose_answer
        rebuilt = compose_answer(trusted, (obligation,), locale=locale)
        # The service appends this validator's success receipt after composing
        # the answer. Verify that receipt exactly, then compare every remaining
        # DTO field with a fresh composition of the sealed Native projection.
        expected_receipt = {
            "valid": True,
            "policy_version": "hpa-tc06-source-closed-delivery/1",
            "accepted_claims": 1,
            "required_claims": 1,
            "missing_components": [],
            "delivery_missing_reasons": [],
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "human_direct_fact_approval": False,
            "coverage_status": "partial",
            "complete_source_coverage": False,
        }
        actual_routing = dict(answer.routing_metadata)
        actual_receipt = actual_routing.pop("delivery_acceptance", None)
        # The first call is made immediately before the service attaches the
        # receipt. A later verification may see that exact receipt already
        # attached; any other supplied value is rejected.
        if actual_receipt is not None and actual_receipt != expected_receipt:
            valid = False
        else:
            actual_without_receipt = replace(answer, routing_metadata=actual_routing)
            valid = asdict(rebuilt) == asdict(actual_without_receipt)
    except Exception:
        valid = False
    return {
        "valid": valid,
        "policy_version": "hpa-tc06-source-closed-delivery/1",
        "accepted_claims": 1 if valid else 0,
        "required_claims": 1,
        "missing_components": [] if valid else ["hpa_tc06_source_projection"],
        "delivery_missing_reasons": [] if valid else ["hpa_tc06_final_projection_invalid"],
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "human_direct_fact_approval": False,
        "coverage_status": "partial",
        "complete_source_coverage": False,
    }
