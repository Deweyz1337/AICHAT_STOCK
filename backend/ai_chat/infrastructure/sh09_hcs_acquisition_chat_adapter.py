from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, replace
import hashlib
import json
import unicodedata
from pathlib import Path
from typing import Any, Mapping

from ai_chat.domain.contracts import Answer

CONCEPT_ID = "g2_sh09_hcs_named_completed_acquisition"
MANIFEST_FILENAME = "candidate_sh09_hcs_acquisition_chat_product_manifest001.json"
PRODUCT_MANIFEST_SHA256 = "a77ace4a6010a366319914fe7504628f52850051abc03258c100111218f98139"
DATA_MANIFEST_SHA256 = "db2784b24401e7713e89d1cce9f1fe836a48cd0030d95387fdb413ced4194494"
DATA_HELPER_SHA256 = "5a2b5a298445da5a241498a59474b27dbf61470786446a80cdb2ab2bf85323bc"
STAGE_AUTHORIZATION_SHA256 = "cc22ea71b87091132c24170625173d7bd00054b825d045bb7505ccecb92a115a"
SOURCE_CANONICAL_SHA256 = "754a08dcedacb16ef7da136afa810379a3207ec2c40267d6ac60c47af1045ff2"
NATIVE_PACKET_SHA256 = "2def3a82080cdf103589a2719d547ab3ccbda18ad62cae8bb25cb59ec73e0d7f"
ROOT = Path("D:/VSCode/AICHAT_STOCK")
DATA_DIR = ROOT / "output/r3_g2_ui_20261007/full_runtime_enable001/sh09_hcs_acquisition_chat_candidate002"
PRODUCT_MANIFEST_PATH = Path(r"D:\VSCode\AICHAT_STOCK\output\r3_g2_ui_20261008\full_runtime_enable001\sh09_hcs_acquisition_chat_product_candidate009\data\candidate_sh09_hcs_acquisition_chat_product_manifest001.json")


class Sh09ChatError(ValueError):
    pass


def _norm(value: Any) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _data_helper():
    import importlib.util
    import sys
    path = DATA_DIR / "helper/sh09_hcs_acquisition_chat_contract001.py"
    raw = path.read_bytes()
    if _sha(raw) != DATA_HELPER_SHA256:
        raise Sh09ChatError("accepted_data_helper_changed")
    name = "_sh09_data_helper_for_product001"
    loaded = sys.modules.get(name)
    if loaded is not None:
        return loaded
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise Sh09ChatError("accepted_data_helper_unavailable")
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[name] = loaded
    spec.loader.exec_module(loaded)
    return loaded


def _read_pinned_json(path: Path, expected: str, label: str) -> dict[str, Any]:
    raw = path.read_bytes()
    if _sha(raw) != expected:
        raise Sh09ChatError(f"{label}_pin_mismatch")
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise Sh09ChatError(f"{label}_shape_invalid")
    return value


def load_product_manifest() -> dict[str, Any]:
    manifest = _read_pinned_json(PRODUCT_MANIFEST_PATH, PRODUCT_MANIFEST_SHA256, "product_manifest")
    if (
        manifest.get("schema") != "g2-temporary-chat-source-manifest/v1"
        or manifest.get("candidate_status") != "PRODUCT_CANDIDATE_PENDING_ROOT_REVIEW_INACTIVE"
        or manifest.get("current_chat_accepted") is not False
        or manifest.get("registry_approved") is not False
        or manifest.get("staging_authorized") is not False
        or manifest.get("ticker") != "SH09"
        or manifest.get("native_ticker") is not None
        or manifest.get("business_codes") != ["SH09"]
        or manifest.get("source_authority_status") != "NOT_VERIFIED"
        or manifest.get("factual_authority_verified") is not False
        or manifest.get("human_direct_fact_approval") is not False
        or manifest.get("complete_source_coverage") is not False
        or manifest.get("coverage_status") != "partial"
        or manifest.get("observed_as_of") is not None
        or manifest.get("source_known_as_of") is not None
        or manifest.get("publication_at") is not None
        or manifest.get("valid_from") is not None
        or manifest.get("valid_to") is not None
        or manifest.get("queries") != [manifest.get("approved_native_query")]
    ):
        raise Sh09ChatError("product_manifest_scope_invalid")
    return manifest


def load_profile() -> tuple[dict[str, Any], dict[str, Any]]:
    from ai_chat.infrastructure.g2_ui_manifest_registry import approved_chat_unit_rule
    manifest = load_product_manifest()
    rule = approved_chat_unit_rule(filename=MANIFEST_FILENAME, sha256=PRODUCT_MANIFEST_SHA256)
    if not isinstance(rule, dict):
        raise Sh09ChatError("manifest_rule_missing")
    storage = manifest["storage_partition"]
    expected = {
        "g2_sh09_hcs_acquisition_chat": True,
        "ticker": "SH09",
        "native_ticker": None,
        "source_ticker": None,
        "business_codes": ("SH09",),
        "unit_key": manifest["unit_key"],
        "report_type": storage["report_type"],
        "test_corpus_id": storage["corpus_id"],
        "canonical_sha256": SOURCE_CANONICAL_SHA256,
        "source_sha256": "104ef94b5b2e0f0c7e7163e55f298a530035297d22bd206666bff4a65ac2b1ae",
        "source_version_id": "public-pdf-sha256-104ef94b5b2e0f0c7e7163e55f298a530035297d22bd206666bff4a65ac2b1ae",
        "native_answers_sha256": NATIVE_PACKET_SHA256,
        "chat_data_manifest_sha256": DATA_MANIFEST_SHA256,
        "chat_data_helper_sha256": DATA_HELPER_SHA256,
        "staging_authorization_sha256": STAGE_AUTHORIZATION_SHA256,
        "selected_record_ids": tuple(manifest["selected_record_ids"]),
        "consolidated": True,
        "reporting_scope": "unknown",
        "source_reporting_scope": "unknown",
        "storage_period_end_is_semantic": False,
        "storage_partition": dict(storage),
    }
    if rule.get("sha256") != PRODUCT_MANIFEST_SHA256 or rule.get("manifest_path") is None:
        raise Sh09ChatError("registry_manifest_pin_mismatch")
    if Path(rule["manifest_path"]).resolve() != PRODUCT_MANIFEST_PATH.resolve():
        raise Sh09ChatError("registry_manifest_path_mismatch")
    for key, expected_value in expected.items():
        if rule.get(key) != expected_value:
            raise Sh09ChatError(f"registry_{key}_mismatch")
    helper = _data_helper()
    profile = helper.load_profile(
        DATA_DIR / "data/candidate_sh09_hcs_acquisition_chat_manifest001.json",
        expected_sha256=DATA_MANIFEST_SHA256,
    )
    auth_path = ROOT / "output/r3_g2_ui_20261008/full_runtime_enable001/root_sh09_one_sqlite_stage_contract_authorization001.json"
    if _sha(auth_path.read_bytes()) != STAGE_AUTHORIZATION_SHA256:
        raise Sh09ChatError("stage_authorization_pin_mismatch")
    return rule, profile


def validate_original_request(raw: Mapping[str, Any], *, prior_context: Mapping[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    rule, profile = load_profile()
    if not isinstance(raw, Mapping):
        raise Sh09ChatError("caller_payload_invalid")
    allowed = {"text", "query_text", "ticker", "tickers", "requested_tickers", "locale", "idempotency_key", "conversation_id", "service_plan"}
    if set(raw) - allowed:
        raise Sh09ChatError("caller_added_selector")
    approved = profile["manifest"]["caller_contract"]["approved_text"]
    if _norm(raw.get("text")) != _norm(approved):
        raise Sh09ChatError("caller_question_mismatch")
    if raw.get("query_text") not in (None, "") and _norm(raw.get("query_text")) != _norm(raw.get("text")):
        raise Sh09ChatError("caller_shadow_query_mismatch")
    if raw.get("ticker") not in (None, ""):
        raise Sh09ChatError("caller_ticker_not_allowed")
    if any(raw.get(key) not in (None, "", (), []) for key in ("tickers", "requested_tickers")):
        raise Sh09ChatError("caller_requested_tickers_not_allowed")
    for key in ("capability_id", "known_as_of", "as_of", "period", "requested_period", "requested_scope", "current", "latest"):
        if key in raw and raw.get(key) not in (None, "", False):
            raise Sh09ChatError(f"caller_selector_not_allowed:{key}")
    context = prior_context if isinstance(prior_context, Mapping) else {}
    if any(context.get(key) not in (None, "", (), []) for key in ("ticker", "requested_tickers", "intent_context", "resolved_query_text", "intent_unresolved_entity", "capability_id", "known_as_of", "query_text")):
        raise Sh09ChatError("prior_context_has_scope")
    helper = _data_helper()
    try:
        helper.validate_original_caller(
            {key: raw[key] for key in raw if key in {"text", "query_text", "ticker", "tickers", "requested_tickers"}},
            profile,
        )
    except Exception as exc:
        raise Sh09ChatError("source_native_original_caller_refused") from exc
    return rule, profile


def exact_original_caller_packet(
    *, text: str, explicit_payload_ticker: str | None, known_as_of: Any,
    prior_context: Mapping[str, Any] | None, explicit_payload_capability_id: str | None = None,
    explicit_payload_requested_tickers: Any = None, payload: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Validate the raw caller packet before the service normalizes selectors."""
    if (
        explicit_payload_ticker not in (None, "")
        or known_as_of not in (None, "")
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
    data = dict(payload or {})
    allowed = {
        "text", "query_text", "ticker", "known_as_of", "requested_tickers", "tickers",
        "capability_id", "locale", "service_plan", "idempotency_key", "conversation_id",
    }
    if set(data) - allowed or (data.get("query_text") not in (None, "") and _norm(data.get("query_text")) != _norm(text)):
        return None
    if data.get("ticker") not in (None, "") or data.get("known_as_of") not in (None, "") or data.get("capability_id") not in (None, ""):
        return None
    if any(data.get(key) not in (None, [], ()) for key in ("requested_tickers", "tickers")):
        return None
    caller = {key: data[key] for key in data if key in {"text", "query_text", "ticker", "tickers", "requested_tickers"}}
    caller.setdefault("text", text)
    try:
        return validate_original_request(caller, prior_context=context)
    except (KeyError, TypeError, ValueError, Sh09ChatError):
        return None


def source_tickerless_context_profile(request: Any) -> tuple[dict[str, Any], dict[str, Any]] | None:
    context = getattr(request, "context", None)
    if not isinstance(context, dict) or context.get("g2_sh09_source_tickerless") is not True:
        return None
    if (
        getattr(request, "ticker", None) not in (None, "")
        or getattr(request, "capability_id", None) not in (None, "")
        or getattr(request, "known_as_of", None) not in (None, "")
        or context.get("g2_sh09_original_payload_ticker") not in (None, "")
        or context.get("g2_sh09_original_known_as_of") not in (None, "")
        or context.get("requested_tickers") not in (None, (), [])
        or context.get("ticker") not in (None, "")
        or context.get("intent_context") or context.get("resolved_query_text")
    ):
        return None
    try:
        return validate_original_request({"text": str(getattr(request, "text", ""))}, prior_context={})
    except Sh09ChatError:
        return None


def source_correct_obligation(request: Any, original: tuple[Any, ...]):
    from ai_chat.domain.contracts import AnswerRequirements, Obligation, OutputRequirement
    if source_tickerless_context_profile(request) is None or len(original) != 1:
        raise Sh09ChatError("source_correct_request_not_bound")
    original_item = original[0]
    req = getattr(original_item, "requirements", None)
    if req is None or tuple(req.unresolved) != ("financial_requirement_unresolved",):
        raise Sh09ChatError("generic_compiler_observation_changed")
    if original_item.kind not in {"structured_fact", "document_fact"} or original_item.entities or original_item.fetch_all is not False:
        raise Sh09ChatError("generic_compiler_shape_changed")
    manifest = load_product_manifest()
    raw = manifest["source_correct_obligation"]
    req_raw = raw["requirements"]
    caller_text = str(getattr(request, "text", ""))
    if not caller_text or _norm(caller_text) != _norm(manifest["approved_original_query"]["text"]):
        raise Sh09ChatError("source_correct_request_not_bound")
    outputs = tuple(
        OutputRequirement(**{**item, "originating_clause": caller_text})
        for item in req_raw["output_requirements"]
    )
    requirements = AnswerRequirements(
        metric_keys=tuple(req_raw["metric_keys"]), facets=tuple(),
        required_concepts=tuple(req_raw["required_concepts"]), operation=req_raw["operation"],
        operand_order=req_raw["operand_order"], requested_period=None, requested_period_from=None,
        requested_period_to=None, requested_periods=tuple(), period_kind=req_raw["period_kind"],
        requested_scope=req_raw["requested_scope"], qualitative_concept=req_raw["qualitative_concept"],
        completeness_required=req_raw["completeness_required"], knowledge_as_of=req_raw["knowledge_as_of"],
        requested_unit=req_raw["requested_unit"], unresolved=tuple(req_raw["unresolved"]),
        output_requirements=outputs,
    )
    target = Obligation(
        obligation_id=raw["obligation_id"], kind=raw["kind"], entities=tuple(raw["entities"]),
        concept_id=raw["concept_id"], period=raw["period"], operation=raw["operation"],
        evidence_requirement=raw["evidence_requirement"], action_types=tuple(raw["action_types"]),
        fetch_all=raw["fetch_all"], query_text=caller_text,
        relation_predicates=tuple(raw["relation_predicates"]), requirements=requirements,
        answer_role=raw["answer_role"],
    )
    require_normalized_obligation(target, request=request)
    return target


def require_normalized_obligation(obligation: Any, *, request: Any) -> None:
    manifest = load_product_manifest()
    spec = manifest["source_correct_obligation"]
    req = getattr(obligation, "requirements", None)
    req_raw = spec["requirements"]
    checks = (
        getattr(obligation, "obligation_id", None) == spec["obligation_id"],
        getattr(obligation, "kind", None) == spec["kind"],
        tuple(getattr(obligation, "entities", ()) or ()) == tuple(spec["entities"]),
        getattr(obligation, "concept_id", None) == CONCEPT_ID,
        getattr(obligation, "period", None) is None,
        getattr(obligation, "operation", None) == spec["operation"],
        getattr(obligation, "evidence_requirement", None) == spec["evidence_requirement"],
        tuple(getattr(obligation, "action_types", ()) or ()) == tuple(spec["action_types"]),
        getattr(obligation, "fetch_all", True) is False,
        isinstance(getattr(obligation, "query_text", None), str)
        and getattr(obligation, "query_text", None) == str(getattr(request, "text", "")),
        tuple(getattr(obligation, "relation_predicates", ()) or ()) == tuple(spec["relation_predicates"]),
        getattr(obligation, "answer_role", None) == spec["answer_role"],
        req is not None,
    )
    if not all(checks) or source_tickerless_context_profile(request) is None:
        raise Sh09ChatError("normalized_obligation_not_source_bound")
    values = {
        "metric_keys": tuple(req_raw["metric_keys"]),
        "required_concepts": tuple(req_raw["required_concepts"]),
        "operation": req_raw["operation"], "operand_order": req_raw["operand_order"],
        "requested_period": None, "requested_period_from": None, "requested_period_to": None,
        "requested_periods": (), "period_kind": req_raw["period_kind"],
        "requested_scope": req_raw["requested_scope"], "qualitative_concept": CONCEPT_ID,
        "completeness_required": False, "knowledge_as_of": None, "requested_unit": None,
        "unresolved": tuple(req_raw["unresolved"]),
    }
    for name, expected in values.items():
        actual = getattr(req, name, None)
        if name in {"requested_periods", "metric_keys", "required_concepts", "unresolved"}:
            actual = tuple(actual or ())
        if actual != expected:
            raise Sh09ChatError(f"normalized_requirement_mismatch:{name}")
    expected_outputs = tuple(req_raw["output_requirements"])
    actual_outputs = tuple(req.output_requirements)
    if len(actual_outputs) != len(expected_outputs):
        raise Sh09ChatError("normalized_output_requirement_count_mismatch")
    for actual, expected in zip(actual_outputs, expected_outputs):
        actual_dict = actual.__dict__ if hasattr(actual, "__dict__") else {
            field: getattr(actual, field) for field in (
                "requirement_id", "goal_id", "component_kind", "originating_clause", "required", "concept_id",
            )
        }
        expected_dict = {
            **expected,
            "component_kind": expected.get("component_kind"),
            "originating_clause": str(getattr(request, "text", "")),
        }
        if actual_dict != expected_dict:
            raise Sh09ChatError("normalized_output_requirement_mismatch")


def source_correct_plan(request: Any, obligation: Any, *, planner: Any = None):
    from dataclasses import replace
    from ai_chat.application.routing import AutomaticRoutePlanner, CoverageResolver
    actual_planner = planner or AutomaticRoutePlanner(CoverageResolver())
    decision = actual_planner.plan(request, has_ticker=False, obligations_override=(obligation,))
    plan = decision.execution_plan
    if plan is None or decision.route_id != "R2" or len(plan.steps) != 1:
        raise Sh09ChatError("automatic_source_plan_not_bounded")
    if plan.steps[0].capability_id not in (None, "document_explanation"):
        raise Sh09ChatError("automatic_source_capability_mismatch")
    step = replace(plan.steps[0], step_id="step-1", obligation_id=obligation.obligation_id, route_id="R2", capability_id=None)
    plan = replace(plan, mode="automatic", obligations=(obligation,), steps=(step,), clarification=None)
    return replace(decision, route_id="R2", capability_id=None, mode="automatic", requires_ticker=False, execution_plan=plan)


def validate_normalized_obligation(obligation: Any, *, request: Any | None = None):
    if request is not None and source_tickerless_context_profile(request) is None:
        return None
    manifest = load_product_manifest()
    req = getattr(obligation, "requirements", None)
    expected_outputs = tuple(manifest["source_correct_obligation"]["requirements"]["output_requirements"])
    if (
        getattr(obligation, "kind", None) != "document_fact"
        or getattr(obligation, "concept_id", None) != CONCEPT_ID
        or getattr(obligation, "operation", None) != "lookup"
        or _norm(getattr(obligation, "query_text", "")) != _norm(manifest["approved_original_query"]["text"])
        or (request is not None and getattr(obligation, "query_text", None) != str(getattr(request, "text", "")))
        or tuple(getattr(obligation, "entities", ()) or ())
        or getattr(obligation, "period", None) is not None
        or getattr(obligation, "fetch_all", True) is not False
        or req is None or tuple(req.required_concepts) != (CONCEPT_ID,)
        or req.qualitative_concept != CONCEPT_ID or req.operation != "lookup"
        or req.requested_period is not None or tuple(req.requested_periods) or req.requested_period_from is not None or req.requested_period_to is not None
        or req.period_kind is not None or req.requested_scope is not None or req.completeness_required
        or req.knowledge_as_of not in (None, "") or req.requested_unit is not None
        or tuple(req.metric_keys) or tuple(req.facets) or tuple(req.unresolved)
        or len(req.output_requirements) != len(expected_outputs)
        or [getattr(item, "requirement_id", None) for item in req.output_requirements] != [item["requirement_id"] for item in expected_outputs]
    ):
        return None
    caller_clause = str(getattr(request, "text", "")) if request is not None else str(getattr(obligation, "query_text", ""))
    if not caller_clause or _norm(caller_clause) != _norm(manifest["approved_original_query"]["text"]):
        return None
    for actual, expected in zip(req.output_requirements, expected_outputs):
        actual_dict = actual.__dict__ if hasattr(actual, "__dict__") else {
            field: getattr(actual, field) for field in (
                "requirement_id", "goal_id", "component_kind", "originating_clause", "required", "concept_id",
            )
        }
        expected_dict = {**expected, "component_kind": expected.get("component_kind"), "originating_clause": caller_clause}
        if actual_dict != expected_dict:
            return None
    return load_profile()


def build_answer_from_worker(*, native_packet: Mapping[str, Any], obligation_id: str, raw_request: Mapping[str, Any]) -> Answer:
    from ai_chat.infrastructure.sh09_paired_receipt_chat_adapter import project_native_packet_for_chat
    manifest = load_product_manifest()
    profile_rule, profile = load_profile()
    accepted_packet = profile.get("artifacts", {}).get("native_answers")
    if not isinstance(native_packet, Mapping) or _json(dict(native_packet)) != _json(accepted_packet):
        raise Sh09ChatError("worker_native_packet_not_exactly_accepted")
    projection = project_native_packet_for_chat(raw_request)
    answer = projection.answer
    claim = deepcopy(dict(answer.claims[0]))
    claim.update({
        "g2_test_snapshot": True,
        "test_business_code": "SH09",
        "test_unit_key": manifest["unit_key"],
        "test_manifest_sha256": PRODUCT_MANIFEST_SHA256,
        "test_source_document_id": manifest["source_projection"]["source_document_id"],
        "test_source_version_id": manifest["source_projection"]["source_version_id"],
        "concept_id": CONCEPT_ID,
        "g2_sh09_native_answer_text": answer.text,
        "text": answer.text,
        "g2_sh09_binding": {
            "manifest_filename": MANIFEST_FILENAME,
            "manifest_sha256": PRODUCT_MANIFEST_SHA256,
            "data_manifest_sha256": DATA_MANIFEST_SHA256,
            "native_packet_sha256": NATIVE_PACKET_SHA256,
            "source_document_id": manifest["source_projection"]["source_document_id"],
            "source_version_id": manifest["source_projection"]["source_version_id"],
            "selected_event_id": manifest["source_projection"]["event_ids"][0],
            "source_event_day": manifest["source_projection"]["event_effective_time"],
        },
    })
    return Answer(
        state=answer.state, text=answer.text, capability_id=answer.capability_id,
        claims=(claim,), evidence=tuple(answer.evidence), degradation=answer.degradation,
        routing_metadata={
            **dict(answer.routing_metadata), "g2_test_snapshot": True,
            "test_business_code": "SH09", "test_unit_key": manifest["unit_key"],
            "test_manifest_sha256": PRODUCT_MANIFEST_SHA256,
            "source_authority_status": "NOT_VERIFIED", "factual_authority_verified": False,
            "human_direct_fact_approval": False, "coverage_status": "partial",
            "complete_source_coverage": False, "native_database_used": False,
        },
    )


def validate_chat_claim_and_receipts(
    claim: Mapping[str, Any], receipts: tuple[Any, ...], *, expected_obligation_id: str | None = None,
    expected_execution_step_ids: tuple[str, ...] = (),
) -> bool:
    try:
        if expected_obligation_id is None or not expected_execution_step_ids:
            return False
        manifest = load_product_manifest()
        query_text = manifest["approved_original_query"]["text"]
        projection = __import__("ai_chat.infrastructure.sh09_paired_receipt_chat_adapter", fromlist=["project_native_packet_for_chat"]).project_native_packet_for_chat({"text": query_text})
        expected = build_answer_from_worker(
            native_packet=load_profile()[1]["artifacts"]["native_answers"],
            obligation_id=expected_obligation_id,
            raw_request={"text": query_text},
        )
        from ai_chat.application.planned_execution import _bind_component
        for step_id in expected_execution_step_ids:
            expected = _bind_component(expected, step_id, expected_obligation_id)
        from ai_chat.infrastructure.sh09_paired_receipt_chat_adapter import assert_scope_partition
        assert_scope_partition(expected, projection.source_receipt_pairs, projection.context_only_source_evidence_ids)
        if _json(dict(claim)) != _json(dict(expected.claims[0])):
            return False
        if _json([asdict(row) for row in receipts]) != _json([asdict(row) for row in expected.evidence]):
            return False
        return True
    except Exception:
        return False


def validate_delivered_answer(answer: Answer, *, request: Any, obligations: tuple[Any, ...], route: Any) -> bool:
    try:
        if source_tickerless_context_profile(request) is None or len(obligations) != 1 or len(answer.claims) != 1:
            return False
        obligation = obligations[0]
        profile = validate_normalized_obligation(obligation, request=request)
        if profile is None:
            return False
        plan = getattr(route, "execution_plan", None)
        if (
            getattr(route, "route_id", None) != "R2"
            or getattr(route, "mode", None) != "automatic"
            or getattr(route, "capability_id", None) is not None
            or getattr(route, "requires_ticker", True) is not False
            or plan is None or plan.mode != "automatic" or len(plan.steps) != 1
            or plan.steps[0].step_id != "step-1" or plan.steps[0].route_id != "R2"
            or plan.steps[0].capability_id is not None or plan.steps[0].obligation_id != obligation.obligation_id
            or tuple(plan.obligations) != tuple(obligations)
        ):
            return False
        projection = __import__("ai_chat.infrastructure.sh09_paired_receipt_chat_adapter", fromlist=["project_native_packet_for_chat"]).project_native_packet_for_chat({"text": request.text})
        if not validate_chat_claim_and_receipts(
            answer.claims[0], answer.evidence, expected_obligation_id=obligation.obligation_id,
            expected_execution_step_ids=("step-1:None", "step-1"),
        ):
            return False
        native_packet = profile[1]["artifacts"]["native_answers"]
        expected = build_answer_from_worker(
            native_packet=native_packet,
            obligation_id=obligation.obligation_id,
            raw_request={"text": request.text},
        )
        from ai_chat.application.planned_execution import _bind_component
        from ai_chat.application.answer_validation import (
            apply_delivery_acceptance, reconcile_answer_obligations, validate_answer_obligations,
        )
        from ai_chat.application.answer_composition import compose_answer
        from ai_chat.application.answer_delivery import validate_postcompose_delivery
        from ai_chat.application.service import _publication_decision, _route_observability
        from ai_chat.application.verification import bind_verified_claims

        expected_component = _bind_component(expected, "step-1:None", obligation.obligation_id)
        if not validate_chat_claim_and_receipts(
            expected_component.claims[0], expected_component.evidence,
            expected_obligation_id=obligation.obligation_id,
            expected_execution_step_ids=("step-1:None",),
        ):
            return False
        expected = _bind_component(expected_component, "step-1", obligation.obligation_id)
        # The final obligation result is reported in the active namespace of
        # the delivered answer (after both execution binds), not the earlier
        # step-component namespace. Source IDs remain sealed in each receipt's
        # audit metadata and are independently checked above.
        step_evidence = [row.evidence_id for row in expected.evidence]
        outcome = {
            "step_id": "step-1", "obligation_id": obligation.obligation_id, "route_id": "R2",
            "status": expected_component.state, "claim_count": len(expected_component.claims),
            "evidence_ids": step_evidence, "reason": expected_component.degradation,
            "source_status": expected_component.state,
            "derived_claim_count": sum(
                1 for item in expected.claims
                if obligation.obligation_id in item.get("obligation_ids", ())
                and item.get("operation") in {"difference", "percentage_change", "ratio"}
            ),
        }
        expected = replace(expected, routing_metadata={
            **expected.routing_metadata,
            "obligation_results": [outcome], "component_states": {"R2": expected_component.state},
            "operation_failures": [], "execution_contract": "request-execution/v3",
        })
        expected = bind_verified_claims(expected)
        expected = validate_answer_obligations(request, expected, obligations=tuple(obligations))
        reasons = [candidate.reason_code for candidate in plan.candidates]
        coverage = [candidate.coverage for candidate in plan.candidates]
        expected = replace(expected, routing_metadata={
            **expected.routing_metadata,
            "plan_version": plan.version,
            **_route_observability(route, expected, None),
            "reason_codes": reasons, "coverage": coverage, "confidence": plan.confidence,
        })
        expected = bind_verified_claims(expected)
        expected = reconcile_answer_obligations(expected, tuple(obligations))
        locale = request.locale or "vi"
        expected = compose_answer(expected, tuple(obligations), locale=locale)
        acceptance = validate_postcompose_delivery(expected, tuple(obligations))
        before_acceptance = _publication_decision(expected)
        accepted = apply_delivery_acceptance(expected, acceptance)
        if _publication_decision(accepted) != before_acceptance:
            accepted = replace(accepted, routing_metadata={**accepted.routing_metadata, "delivery_recompose_attempted": True})
            accepted = compose_answer(accepted, tuple(obligations), locale=locale)
            acceptance = validate_postcompose_delivery(accepted, tuple(obligations))
            accepted = apply_delivery_acceptance(accepted, acceptance)
        expected = accepted
        from ai_chat.infrastructure.sh09_paired_receipt_chat_adapter import assert_scope_partition
        assert_scope_partition(expected, projection.source_receipt_pairs, projection.context_only_source_evidence_ids)
        routing = answer.routing_metadata
        return bool(
            _json(asdict(expected)) == _json(asdict(answer))
            and
            routing.get("source_authority_status") == "NOT_VERIFIED"
            and routing.get("factual_authority_verified") is False
            and routing.get("human_direct_fact_approval") is False
            and routing.get("coverage_status") == "partial"
            and routing.get("complete_source_coverage") is False
        )
    except Exception:
        return False

