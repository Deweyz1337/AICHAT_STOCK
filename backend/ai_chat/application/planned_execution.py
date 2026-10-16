"""Execute the accepted request plan without reinterpreting its financial slots."""

from __future__ import annotations

import hashlib
import inspect
from dataclasses import replace
from datetime import date

from ai_chat.application.answer_validation import (
    _claim_matches_metric,
    _claim_subjects,
    _g2_cn02_state_treasury_binding_valid,
    _receipts_for_claim,
    calculation_gap_text,
    validate_answer_obligations,
    obligation_label,
)
from ai_chat.application.presenter import format_claim_value
from ai_chat.application.financial_arithmetic import (
    ArithmeticError, convert_value, decimal_value as _decimal,
    decimal_string as _number, evaluate_binary,
)
from ai_chat.application.operation_contract import SOURCE_COMPARISON_OPERATIONS
from ai_chat.application.verification import UnverifiedClaims, bind_verified_claims
from ai_chat.domain.contracts import Answer, AuthorizationContext, ExecutionPlan, Obligation, TurnRequest, is_probe_reason_code
from clawdata.financial_facts import METRICS


_USEFUL = {"full", "conditional", "partial"}
_FINANCIAL_CAPABILITIES = {"financial_fact", "financial_ratio", "cash_flow", "comparison"}
_NUMERIC_OPERATIONS = {"difference", "percentage_change", "ratio"}
_SOURCE_OPERATIONS = {
    "lookup", "coordinate", "multi_lookup", "comparison", "period_comparison",
    "list", "breakdown",
} | SOURCE_COMPARISON_OPERATIONS
_METRIC_SPECS = {metric.key: metric for metric in METRICS}
_ROUTING_STATUS_REASONS = frozenset({
    "requirements_unresolved", "unsupported_plan", "discovery_not_run",
    "no_evidence_found", "partial_evidence_found", "planning_error",
    "coverage_probe_error", "coverage_unavailable", "source_probe_negative",
})


def _requires_period_basis(metrics: tuple[str, ...]) -> bool:
    for key in metrics:
        spec = _METRIC_SPECS.get(key)
        if spec and (spec.statement_type in {"income_statement", "cash_flow"} or any(
            _METRIC_SPECS.get(operand) and _METRIC_SPECS[operand].statement_type in {"income_statement", "cash_flow"}
            for operand in spec.operand_keys
        )):
            return True
    return False


def _missing(capability: str | None, reason: str, text: str) -> Answer:
    return Answer("insufficient", text, capability or "financial_fact", degradation=reason)


def _claim_value(claim: dict):
    return _decimal(claim.get("value") if claim.get("value") is not None else claim.get("value_scaled"))


def _render_claims(claims: tuple[dict, ...]) -> str:
    lines = []
    for claim in claims:
        label = claim.get("label") or claim.get("subject") or claim.get("metric") or "Kết quả"
        value = claim.get("value") if claim.get("value") is not None else claim.get("value_scaled")
        details = " · ".join(str(claim[key]) for key in ("ticker", "scope", "period_end", "period", "year") if claim.get(key))
        lines.append(f"- {label}: {format_claim_value(value, claim.get('unit'))}" + (f" ({details})" if details else ""))
        if claim.get("formula"):
            lines.append(f"  Công thức: {claim['formula']}.")
        conversion = claim.get("unit_conversion")
        if isinstance(conversion, dict):
            lines.append(f"  Số trước quy đổi: {conversion['source_value']} {conversion['source_unit']}.")
    return "\n".join(lines)


def _bind_component(answer: Answer, step_id: str, obligation_id: str) -> Answer:
    """Bind before merging, so positional provenance never crosses components."""
    if answer.state not in _USEFUL:
        return replace(answer, claims=(), evidence=())
    try:
        bound = bind_verified_claims(answer)
    except UnverifiedClaims:
        return _missing(answer.capability_id, "unverified_component_claims", "Phần kết quả chưa có liên kết bằng chứng hợp lệ.")
    remapping = {
        receipt.evidence_id: "execution:" + hashlib.sha256(f"{step_id}|{receipt.evidence_id}".encode()).hexdigest()[:40]
        for receipt in bound.evidence
    }
    reference_list_keys = frozenset({
        "evidence_ids",
        "source_lineage_evidence_ids",
        "source_evidence_ids",
        "source_observation_evidence_ids",
        "industry_evidence_ids",
        "duplicate_evidence_ids",
        "conflicting_evidence_ids",
        "representation_scope_evidence_ids",
        "role_evidence_ids",
        "source_charter_date_evidence_ids",
        "source_charter_title_evidence_ids",
    })
    reference_scalar_keys = frozenset({
        "evidence_id",
        "source_evidence_id",
        "industry_evidence_id",
    })

    def remap_id(value):
        if value is None:
            return value
        return remapping.get(str(value), value)

    def remap(value):
        if isinstance(value, dict):
            remapped = {}
            for key, items in value.items():
                if key in reference_list_keys and isinstance(items, (list, tuple, set)):
                    remapped[key] = [remap_id(item) for item in items]
                elif key in {"g2_ts05_source_field_evidence", "g2_cn06_source_field_evidence", "g2_cn02_source_field_evidence"} and isinstance(items, dict):
                    # TS05 stores one evidence-ID list per canonical field
                    # path. Remap those active links with the claim receipts;
                    # the receipt metadata below retains each original
                    # source-scoped ID for audit and hash-chain validation.
                    remapped[key] = {
                        field_path: (
                            [remap_id(item) for item in field_ids]
                            if isinstance(field_ids, (list, tuple, set))
                            else remap_id(field_ids)
                            if isinstance(field_ids, str)
                            else remap(field_ids)
                        )
                        for field_path, field_ids in items.items()
                    }
                elif key == "query_derived_result":
                    # Preserve the exact Native derived-result object. Active
                    # citation IDs are remapped on the claim and receipts.
                    remapped[key] = items
                elif key in reference_scalar_keys:
                    remapped[key] = remap_id(items)
                else:
                    remapped[key] = remap(items)
            return remapped
        if isinstance(value, (list, tuple)):
            return [remap(item) for item in value]
        return value

    claims = tuple({**remap(claim), "obligation_id": obligation_id} for claim in bound.claims)
    receipts = []
    for receipt in bound.evidence:
        original_metadata = dict(receipt.metadata or {})
        metadata = remap(original_metadata)
        if original_metadata.get("g2_test_snapshot") is True:
            # Preserve a checkable chain through the component namespace remap.
            # The validator recomputes both IDs; these markers are not accepted
            # on their own and cannot authorize an arbitrary execution: prefix.
            metadata["g2_source_scoped_evidence_id"] = original_metadata.get(
                "g2_source_scoped_evidence_id",
                receipt.evidence_id,
            )
            prior_steps = original_metadata.get("g2_execution_step_ids")
            if not isinstance(prior_steps, (list, tuple)):
                prior_step = original_metadata.get("g2_execution_step_id")
                prior_steps = (prior_step,) if isinstance(prior_step, str) and prior_step else ()
            metadata["g2_execution_step_ids"] = [*prior_steps, step_id]
            metadata["g2_execution_step_id"] = step_id
        # Keep the original receipt id as audit provenance while all active
        # claim/fact links use the execution-scoped id above.  This avoids
        # losing source identity when component results are merged.
        metadata["source_evidence_id"] = original_metadata.get(
            "source_evidence_id",
            receipt.evidence_id,
        )
        receipts.append(
            replace(
                receipt,
                evidence_id=remapping[receipt.evidence_id],
                metadata=metadata,
            )
        )
    return replace(
        bound,
        claims=claims,
        evidence=tuple(receipts),
        routing_metadata=remap(bound.routing_metadata),
    )


def _merge(answers: list[Answer], capability: str | None = None) -> Answer:
    if not answers:
        return _missing(capability, "obligation_unanswered", "Chưa có phần kết quả đáp ứng yêu cầu.")
    if len(answers) == 1 and (not capability or answers[0].capability_id == capability):
        return answers[0]
    useful = [answer for answer in answers if answer.state in _USEFUL and (answer.claims or answer.evidence)]
    complete = len(useful) == len(answers) and all(answer.state in {"full", "conditional"} for answer in answers)
    evidence = {receipt.evidence_id: receipt for answer in useful for receipt in answer.evidence}
    # Component validators may each add a summary. The aggregate validator
    # owns the overall summary; retain each component's specific evidence gaps.
    prefixes = (
        "Yêu cầu mới được đáp ứng một phần; chưa đủ bằng chứng để kết luận toàn bộ.\n",
        "Chỉ xác nhận được các phần có bằng chứng phù hợp; yêu cầu chưa được đáp ứng đầy đủ.\n",
    )
    texts = []
    for answer in answers:
        text = answer.text
        while prefix := next((p for p in prefixes if text.startswith(p)), None):
            text = text[len(prefix):].lstrip('\n')
        texts.append(text)
    return Answer(
        "full" if complete and all(answer.state == "full" for answer in answers) else "conditional" if complete else "partial" if useful else "insufficient",
        "\n\n".join(dict.fromkeys(texts)),
        capability or next((answer.capability_id for answer in answers if answer.capability_id != "stable_education"), answers[0].capability_id),
        tuple(claim for answer in useful for claim in answer.claims), tuple(evidence.values()),
        degradation=None if complete else "obligations_incomplete",
    )


def _validate_sources(request: TurnRequest, answer: Answer, obligation: Obligation) -> Answer:
    requirements = obligation.requirements
    if requirements is None or not requirements.applicable:
        return answer
    if obligation.concept_id == "g2_tc06_hpa_named_ipo_source_adviser":
        # This one assertion is closed by the approved HPA Source/Native
        # packet. Keep it out of generic numeric validation, which has no
        # scalar fields to validate for this answer.
        try:
            from ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract import validate_component_answer

            if validate_component_answer(answer, obligation_id=obligation.obligation_id, phase="source_step"):
                return answer
        except Exception:
            pass
        return _missing(
            answer.capability_id or request.capability_id,
            "hpa_tc06_source_projection_invalid",
            "Kết quả không khớp bộ bằng chứng HPA đã ghim.",
        )
    if obligation.concept_id == "g2_tc05_msn_five_arrangers_source_disclosed_point":
        # The TC05 repository verifies the staged envelope and genuine Native
        # answer before projection. Keep this exact Source unit outside the
        # generic unresolved-financial validator.
        try:
            from ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract import validate_component_answer

            if validate_component_answer(answer, obligation_id=obligation.obligation_id, phase="raw"):
                return answer
        except Exception:
            pass
        return _missing(
            answer.capability_id or request.capability_id,
            "tc05_source_projection_invalid",
            "Kết quả không khớp bộ bằng chứng TC05 đã ghim.",
        )
    if obligation.concept_id == "g2_tc01_vsh8_selected_eight_bank_loan_balances":
        # VSH8 is an exact, source-bound eight-row point projection. Preserve
        # ordinary refusal answers, and close any delivered rows/citations to
        # the complete accepted packet before they leave the R2 step.
        if not answer.claims:
            return answer
        try:
            from ai_chat.infrastructure.vsh8_current_chat_contract import (
                load_registered_profile,
                validate_delivered_answer,
            )

            profile = load_registered_profile()
            if validate_delivered_answer(
                answer, profile=profile, expected_obligation_id=obligation.obligation_id,
                execution_phase="step",
            ):
                return answer
        except Exception:
            pass
        return _missing(
            answer.capability_id or request.capability_id,
            "vsh8_source_projection_invalid",
            "Kết quả VSH8 không khớp đầy đủ các dòng và dẫn chứng nguồn đã ghim.",
        )
    if obligation.concept_id == "g2_tc07_mml_named_best_efforts_underwriter":
        # TC07 is one source-disclosed role assertion. Its exact Native/Source
        # packet is closed by the TC07 contract; it is not a financial metric.
        return answer
    if obligation.concept_id == "g2_tc08_distribution_agency_chat":
        # This nonmonetary assertion has a closed Native Source projection.
        # The TC08 semantic and final-authority validators below validate the
        # exact claim and all five own HTML leaves; generic scalar/source
        # checks would impose unrelated numeric requirements.
        return answer
    if obligation.concept_id == "g2_medco_tc04_guarantee_chat":
        # The accepted Medco unit is one nonmonetary guarantee assertion.
        # Its closed validator binds the exact Native claim and eight Source
        # leaves; generic scalar checks would require facts this query does not ask for.
        return answer
    if obligation.concept_id == "g2_sh09_hcs_named_completed_acquisition":
        # This exact nonmonetary SH09 event route is closed against the
        # accepted whole Native event and its six paired Source receipts.
        # It has no numeric result to pass through generic scalar checks.
        try:
            from ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter import validate_chat_claim_and_receipts

            if len(answer.claims) == 1 and validate_chat_claim_and_receipts(
                answer.claims[0], answer.evidence,
                expected_obligation_id=obligation.obligation_id,
                expected_execution_step_ids=("step-1:None",),
            ):
                return answer
        except Exception:
            pass
        return _missing(
            answer.capability_id or request.capability_id,
            "sh09_source_projection_invalid",
            "Kết quả SH09 không khớp đầy đủ sự kiện và các dẫn chứng nguồn đã ghim.",
        )
    if obligation.concept_id == "g2_medco_tc04_guarantee_chat":
        # The accepted Medco unit is one nonmonetary guarantee assertion.
        # Its closed validator binds the exact Native claim and eight Source
        # leaves; generic scalar checks would require facts this query does not ask for.
        return answer
    # Arithmetic is evaluated after collecting its operands. Display-unit
    # conversion happens after the underlying values have passed this check.
    source_requirement = replace(
        requirements,
        operation="lookup",
        requested_unit=(
            requirements.requested_unit
            if obligation.concept_id == "g2_tc03_named_debt_holding_point"
            else None
        ),
        # Preserve a dated source observation for a latest request as
        # reference evidence. Final authority still sees the original
        # ``latest_period_unverified`` on ``obligation`` and cannot mark it
        # as a direct current answer.
        unresolved=(
            ()
            if obligation.answer_role == "support"
            and set(requirements.unresolved) == {"latest_period_unverified"}
            else requirements.unresolved
        ),
    )
    validated = validate_answer_obligations(
        request,
        answer,
        obligations=(replace(obligation, requirements=source_requirement),),
        source_component_validation=True,
    )
    claims = []
    for original in validated.claims:
        claim = dict(original)
        if not claim.get("metric"):
            matches = [metric for metric in requirements.metric_keys if _claim_matches_metric(claim, _claim_subjects(claim), metric)]
            if len(matches) == 1:
                claim["metric"] = matches[0]
        if not claim.get("ticker"):
            linked_ids = set(claim.get("evidence_ids") or ())
            tickers = {str(receipt.metadata["ticker"]).upper() for receipt in validated.evidence if receipt.evidence_id in linked_ids and receipt.metadata.get("ticker")}
            if len(tickers) == 1:
                claim["ticker"] = next(iter(tickers))
        claims.append(claim)
    return replace(validated, claims=tuple(claims))


def _execute_financial(executor, request: TurnRequest, obligation: Obligation, capability: str | None) -> Answer:
    required = obligation.requirements
    entities = obligation.entities
    if not entities:
        return Answer("out_of_scope", "Cần xác định doanh nghiệp cho phần số liệu này.", capability or "financial_fact", degradation="missing_entity")
    periods = required.requested_periods or ((required.requested_period,) if required.requested_period else ())
    if not periods:
        periods = (date.fromisoformat(required.knowledge_as_of or request.known_as_of) if (required.knowledge_as_of or request.known_as_of) else date.today(),)
    if len(entities) > 4 or len(periods) > 8:
        return _missing(capability, "operand_limit_exceeded", "Yêu cầu vượt quá số doanh nghiệp hoặc kỳ được hỗ trợ trong một phép tính.")
    fetch = executor._financial.fetch_facts
    parameters = inspect.signature(fetch).parameters
    kwargs = {}
    variadic = any(parameter.kind == inspect.Parameter.VAR_KEYWORD for parameter in parameters.values())
    period_basis = required.period_kind if _requires_period_basis(required.metric_keys) else None
    for key, value in (("knowledge_as_of", required.knowledge_as_of), ("scope", required.requested_scope), ("period_kind", period_basis)):
        if value is None:
            continue
        if key not in parameters and not variadic:
            condition = {"knowledge_as_of": "mốc nguồn", "scope": "phạm vi báo cáo", "period_kind": "kỳ riêng hoặc lũy kế"}[key]
            return _missing(capability, f"unsupported_{key}_constraint", f"Nguồn structured chưa hỗ trợ điều kiện {condition} của yêu cầu.")
        kwargs[key] = value
    answers = []
    for ticker in entities:
        for period in periods:
            payload = fetch(ticker, list(required.metric_keys), str(period), **kwargs)
            explicit = request.capability_id if request.capability_id in _FINANCIAL_CAPABILITIES - {"comparison"} else None
            answer = executor._answer_from_financial_payload(ticker, list(required.metric_keys), payload, explicit)
            scoped = replace(obligation, entities=(ticker,), requirements=replace(required, requested_period=period if required.requested_period or required.requested_periods else None, requested_periods=(), requested_period_from=None, requested_period_to=None))
            answer = _bind_component(answer, f"{obligation.obligation_id}:{ticker}:{period}", obligation.obligation_id)
            answers.append(_validate_sources(request, answer, scoped))
    return _merge(answers, "comparison" if len(entities) > 1 or len(periods) > 1 else None)


def _execute_step(executor, request: TurnRequest, auth: AuthorizationContext, plan: ExecutionPlan, step, obligation: Obligation) -> Answer:
    capability = step.capability_id or request.capability_id
    text = obligation.query_text or request.context.get("resolved_query_text") or request.text
    ticker = obligation.entities[0] if obligation.entities else request.ticker
    single = replace(plan, obligations=(obligation,), steps=(step,), candidates=tuple(candidate for candidate in plan.candidates if candidate.obligation_id == obligation.obligation_id))
    required = obligation.requirements
    canonical_calculation = bool(required and required.metric_keys and required.operation in _NUMERIC_OPERATIONS)
    if step.route_id == "R1" and request.capability_id is None and obligation.kind != "education" and not canonical_calculation:
        # Routing's financial capability is deliberately broad. Preserve the
        # existing governed screener/market/profile/valuation dispatcher before
        # a financial-metric lookup claims a request containing those metrics.
        # This path never permits the legacy financial parser/fetch fallback.
        dispatched = executor._execute_canonical(
            replace(request, text=text, ticker=ticker, context={**request.context, "resolved_query_text": text}),
            auth, execution_plan=single, financial_fallback=False, education_fallback=False,
        )
        if dispatched is not None:
            required = obligation.requirements
            if required and (required.requested_scope or required.knowledge_as_of) and dispatched.state in _USEFUL:
                return _validate_sources(request, _bind_component(dispatched, f"{step.step_id}:governed", obligation.obligation_id), obligation)
            return dispatched
    if step.route_id == "R4":
        return Answer("out_of_scope", "Năng lực nghiên cứu này chưa được bật.", capability or "unknown", degradation="capability_clarification")
    candidate = next((candidate for candidate in plan.candidates
                      if candidate.obligation_id == step.obligation_id
                      and candidate.route_id == step.route_id), None)
    coverage = candidate.coverage if candidate is not None else None
    if coverage in {"none", "error"}:
        periods = required.requested_periods or ((required.requested_period,) if required.requested_period else ()) if required else ()
        if required and required.period_kind == "quarter" and required.knowledge_as_of and len(periods) == 1:
            period = periods[0]
            start = period.replace(month=((period.month - 1) // 3) * 3 + 1, day=1)
            if start > date.fromisoformat(required.knowledge_as_of):
                quarter = (period.month - 1) // 3 + 1
                return _missing(capability, "requested_quarter_not_started", f"Tại ngày {required.knowledge_as_of}, quý {quarter}/{period.year} chưa bắt đầu (bắt đầu ngày {start}). Chưa thể có số liệu thực tế cho kỳ này trong BCTC đã công bố đến mốc bạn yêu cầu.")
        reason = str(candidate.reason_code or "") if candidate is not None else ""
        if required and required.unresolved and not reason:
            reason = next(
                (value for value in required.unresolved if value),
                "requirements_unresolved",
            )
        if not reason:
            reason = "no_eligible_coverage"
        # A typed source probe already distinguished an empty result from a
        # planner/adapter error. Retain that reason rather than executing a
        # failed route or collapsing it into a generic source gap.
        if reason not in _ROUTING_STATUS_REASONS and not is_probe_reason_code(reason) and coverage == "error":
            reason = "coverage_probe_error"
        return _missing(
            capability,
            reason,
            "Chưa tìm được bằng chứng phù hợp cho " + obligation_label(obligation) + ".",
        )
    if obligation.kind == "education":
        return executor._education.answer(text, request.locale or auth.locale,
            topic_ids=(obligation.concept_id,) if obligation.concept_id else None)
    if step.route_id == "R2":
        entities = obligation.entities or ((ticker,) if ticker else (None,))
        if len(entities) > 4:
            return _missing(capability, "operand_limit_exceeded", "Yêu cầu vượt quá số doanh nghiệp được hỗ trợ trong một lượt truy xuất tài liệu.")
        answers = []
        for entity in entities:
            part = replace(obligation, entities=(entity,) if entity else ())
            tc02_tickerless_point = bool(
                not entity
                and obligation.concept_id == "g2_tc02_bank_branch_deposit_point"
                and isinstance(request.context, dict)
                and request.context.get("g2_tc02_source_tickerless") is True
            )
            tc03_tickerless_point = bool(
                not entity
                and obligation.concept_id == "g2_tc03_named_debt_holding_point"
                and isinstance(request.context, dict)
                and request.context.get("g2_tc03_source_tickerless") is True
            )
            tc07_source_document = bool(
                not entity
                and obligation.concept_id == "g2_tc07_mml_named_best_efforts_underwriter"
                and isinstance(request.context, dict)
                and request.context.get("g2_tc07_source_underwriter") is True
            )
            tc08_tickerless_point = bool(
                not entity
                and obligation.concept_id == "g2_tc08_distribution_agency_chat"
                and isinstance(request.context, dict)
                and request.context.get("g2_tc08_source_tickerless") is True
            )
            medco_tc04_tickerless_point = bool(
                not entity
                and obligation.concept_id == "g2_medco_tc04_guarantee_chat"
                and isinstance(request.context, dict)
                and request.context.get("g2_medco_tc04_source_tickerless") is True
            )
            vsh8_tickerless_point = bool(
                not entity
                and obligation.concept_id == "g2_tc01_vsh8_selected_eight_bank_loan_balances"
                and isinstance(request.context, dict)
                and request.context.get("g2_vsh8_source_tickerless") is True
            )
            tc05_tickerless_point = bool(
                not entity
                and obligation.concept_id == "g2_tc05_msn_five_arrangers_source_disclosed_point"
                and isinstance(request.context, dict)
                and request.context.get("g2_tc05_source_eligible_auto") is True
            )
            sh09_tickerless_point = bool(
                not entity
                and obligation.concept_id == "g2_sh09_hcs_named_completed_acquisition"
                and isinstance(request.context, dict)
                and request.context.get("g2_sh09_source_tickerless") is True
            )
            hpa_tc06_tickerless_point = bool(
                not entity
                and obligation.concept_id == "g2_tc06_hpa_named_ipo_source_adviser"
                and isinstance(request.context, dict)
                and request.context.get("g2_hpa_tc06_source_eligible_auto") is True
            )
            if tc02_tickerless_point or tc03_tickerless_point or tc07_source_document or tc08_tickerless_point or medco_tc04_tickerless_point or vsh8_tickerless_point or tc05_tickerless_point or sh09_tickerless_point or hpa_tc06_tickerless_point:
                answer = executor._execute_document(
                    text, entity, auth, obligation=part, request=request,
                )
            else:
                answer = executor._execute_document(text, entity, auth, obligation=part)
            answer = _bind_component(answer, f"{step.step_id}:{entity}", obligation.obligation_id)
            answers.append(_validate_sources(request, answer, part))
        return _merge(answers)
    if step.route_id == "R3":
        if not ticker:
            return Answer("clarify", "Cần mã cổ phiếu để truy vấn quan hệ doanh nghiệp.", capability or "relationship_graph", degradation="missing_entity")
        if executor._relationship is None:
            return _missing("relationship_graph", "graph_runtime_disabled", "Nguồn quan hệ doanh nghiệp chưa được bật.")
        return executor._relationship.answer(text, ticker=ticker, auth=auth, obligation=obligation) or _missing("relationship_graph", "no_active_graph_evidence", "Chưa có bằng chứng quan hệ phù hợp.")
    if obligation.requirements is not None and obligation.requirements.metric_keys and capability in _FINANCIAL_CAPABILITIES | {None}:
        return _execute_financial(executor, request, obligation, capability)
    # Other governed capabilities retain their mature handlers. Isolating the
    # one step prevents the legacy executor from choosing another step's R2.
    return executor._execute_canonical(replace(request, text=text, ticker=ticker), auth, execution_plan=single)


def _claim_date(claim: dict) -> str:
    exact = claim.get("period_end") or claim.get("date")
    if exact:
        return str(exact)[:10]
    year, period = claim.get("year"), str(claim.get("period") or "")
    try:
        return date.fromisoformat(period).isoformat()
    except ValueError:
        pass
    if year and period in {"FY", "Y", "annual"}:
        return f"{year}-12-31"
    if year and period in {"Q1", "Q2", "Q3", "Q4"}:
        return f"{year}-{ {'Q1': '03-31', 'Q2': '06-30', 'Q3': '09-30', 'Q4': '12-31'}[period]}"
    return ""


def _calculate(answer: Answer, obligations: tuple[Obligation, ...]) -> tuple[Answer, list[str]]:
    claims = list(answer.claims)
    failures: list[str] = []
    groups: dict[tuple[str, str], list[Obligation]] = {}
    for obligation in obligations:
        req = obligation.requirements
        if req is None or not req.metric_keys:
            continue
        if req.operation in _NUMERIC_OPERATIONS:
            for metric in req.metric_keys:
                groups.setdefault((req.operation, metric), []).append(obligation)
        elif req.operation not in _SOURCE_OPERATIONS:
            if not any(claim.get("operation") == req.operation and claim.get("claim_type") in {"derived", "calculated"} for claim in claims if claim.get("obligation_id") == obligation.obligation_id):
                failures.append(f"unsupported_operation:{obligation.obligation_id}:{req.operation}")
    for (operation, metric), owners in groups.items():
        owner_ids = {owner.obligation_id for owner in owners}
        operand_orders = {owner.requirements.operand_order for owner in owners}
        if len(operand_orders) != 1:
            failures.append(f"conflicting_operand_order:{operation}:{metric}")
            continue
        operand_order = next(iter(operand_orders))
        if any(claim.get("operation") == operation and len(claim.get("operands") or ()) >= 2 and (claim.get("obligation_id") in owner_ids or set(claim.get("obligation_ids") or ()) & owner_ids) for claim in claims):
            continue
        operands = [claim for claim in claims if claim.get("obligation_id") in owner_ids and claim.get("metric") == metric and claim.get("operation") not in _NUMERIC_OPERATIONS and _claim_value(claim) is not None]
        if len(operands) != 2:
            failures.append(f"calculation_requires_two_operands:{operation}:{metric}")
            continue
        dates = [_claim_date(claim) for claim in operands]
        coordinates = {(claim.get("ticker"), claim.get("scope"), when) for claim, when in zip(operands, dates)}
        if len(coordinates) != 2:
            failures.append(f"duplicate_operand_coordinates:{operation}:{metric}")
            continue
        if operand_order == "latest_first" and all(dates) and len(set(dates)) == 2:
            # Temporal growth is latest minus earlier only when the accepted
            # requirements specify that order. Explicit subtraction/ratios
            # retain their source operand order.
            operands = sorted(operands, key=_claim_date, reverse=True)
        # Comparing different entities/scopes requires the same observation
        # period. A two-axis comparison is not an implicit subtraction.
        if (len({claim.get("ticker") for claim in operands}) > 1 or len({claim.get("scope") for claim in operands}) > 1) and (not all(dates) or len(set(dates)) != 1):
            failures.append(f"incompatible_operand_periods:{operation}:{metric}")
            continue
        try:
            result = evaluate_binary(operation, operands)
        except ArithmeticError as exc:
            failures.append(f"{exc.reason}:{operation}:{metric}")
            continue
        claim = {
            "metric": metric, "label": {"difference": "Chênh lệch", "percentage_change": "Thay đổi phần trăm", "ratio": "Tỷ lệ"}[operation] + f" {metric}",
            "claim_type": "derived", "operation": operation, "operand_order": operand_order, "value": _number(result.value),
            "unit": result.unit,
            "formula": result.formula, "operands": [dict(item) for item in operands],
            "evidence_ids": list(dict.fromkeys(evidence_id for item in operands for evidence_id in item["evidence_ids"])),
            "obligation_ids": [owner.obligation_id for owner in owners],
            "verification_status": "verified", "source_periods": [_claim_date(item) for item in operands],
            "source_scopes": [item.get("scope") for item in operands],
        }
        for key in ("ticker", "period", "year", "period_end", "scope"):
            if operands[0].get(key) is not None and operands[0].get(key) == operands[1].get(key):
                claim[key] = operands[0][key]
        claims.append(claim)
    if len(claims) != len(answer.claims):
        answer = replace(answer, claims=tuple(claims), text=answer.text + "\n\n" + _render_claims(tuple(claims[len(answer.claims):])))
    return answer, failures


def _convert_units(answer: Answer, obligations: tuple[Obligation, ...]) -> tuple[Answer, list[str]]:
    desired = {item.obligation_id: item.requirements.requested_unit for item in obligations if item.requirements and item.requirements.requested_unit}
    if not desired:
        return answer, []
    converted = []
    failures = []
    changed = False
    for index, original in enumerate(answer.claims):
        ids = original.get("obligation_ids") or [original.get("obligation_id")]
        targets = {desired[item] for item in ids if item in desired}
        if not targets or original.get("operation") in {"percentage_change", "ratio"}:
            converted.append(original)
            continue
        if len(targets) != 1:
            failures.append("conflicting_requested_units")
            converted.append(original)
            continue
        target = next(iter(targets))
        cn02_owners = [
            item for item in obligations
            if item.obligation_id in ids
            and item.requirements is not None
            and item.requirements.qualitative_concept == "g2_cn02_state_treasury_receivable"
        ]
        amounts = original.get("amounts")
        if (
            len(cn02_owners) == 1
            and isinstance(amounts, (list, tuple))
            and len(amounts) == 1
            and isinstance(amounts[0], dict)
            and amounts[0].get("unit") == target
            and _g2_cn02_state_treasury_binding_valid(
                original,
                _receipts_for_claim(answer, original, index),
                cn02_owners[0],
            )
        ):
            # This closed packet already carries the exact requested unit on
            # its single nested amount. Do not synthesize a top-level scalar
            # or rewrite the accepted Native claim merely to express a no-op.
            converted.append(original)
            continue
        tc03_owners = [
            item for item in obligations
            if item.obligation_id in ids
            and item.concept_id == "g2_tc03_named_debt_holding_point"
            and item.requirements is not None
        ]
        if (len(tc03_owners) == 1 and isinstance(amounts, (list, tuple)) and len(amounts) == 1
                and isinstance(amounts[0], dict)):
            try:
                from ai_chat.infrastructure.tc03_debt_holding_chat_adapter import (
                    _load_registered_profile as _load_tc03_profile,
                    validate_chat_claim_and_receipts as _validate_tc03_claim,
                    validate_normalized_obligation as _validate_tc03_obligation,
                )

                _tc03_rule, _tc03_profile = _load_tc03_profile()
                _tc03_owner = tc03_owners[0]
                if (
                    amounts[0].get("unit") == target
                    and _validate_tc03_obligation(_tc03_owner, text=str(_tc03_owner.query_text), ticker="") is not None
                    and _validate_tc03_claim(
                        original,
                        tuple(_receipts_for_claim(answer, original, index)),
                        rule=_tc03_rule,
                        profile=_tc03_profile,
                        expected_obligation_id=_tc03_owner.obligation_id,
                    )
                ):
                    # The pinned TC03 packet already reports its one nested
                    # amount in the exact requested currency. Preserve the
                    # source claim after verifying its full closed packet.
                    converted.append(original)
                    continue
            except (ImportError, OSError, TypeError, ValueError):
                pass
        value = _claim_value(original)
        try:
            result = convert_value(value, original.get("unit"), target)
        except ArithmeticError:
            failures.append(f"unsupported_unit_conversion:{original.get('obligation_id') or 'derived'}")
            converted.append(original)
            continue
        claim = {**original, "value": _number(result.value), "unit": target, "unit_conversion": {
            "source_value": _number(value), "source_unit": original.get("unit"),
            "factor": _number(result.factor), "target_unit": target, "source_claim": dict(original),
            "evidence_ids": list(original.get("evidence_ids") or ()),
        }}
        if original.get("operation") in _NUMERIC_OPERATIONS:
            claim["formula"] = evaluate_binary(original["operation"], original["operands"], target_unit=target).formula
        converted.append(claim)
        changed = True
    return (replace(answer, claims=tuple(converted), text=_render_claims(tuple(converted))) if changed else answer), failures


def execute_resolved_plan(executor, request: TurnRequest, auth: AuthorizationContext, plan: ExecutionPlan | None) -> Answer | None:
    """Execute every selected step and retain an outcome for each obligation."""
    if plan is None or not plan.steps:
        return None
    tc05_source_point = any(
        item.concept_id == "g2_tc05_msn_five_arrangers_source_disclosed_point"
        for item in plan.obligations
    )
    hpa_tc06_source_point = any(
        item.concept_id == "g2_tc06_hpa_named_ipo_source_adviser"
        for item in plan.obligations
    )
    if tc05_source_point:
        try:
            from ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract import validate_automatic_execution_plan

            if not validate_automatic_execution_plan(plan, request):
                return _missing(request.capability_id, "tc05_automatic_plan_invalid", "Kế hoạch truy xuất TC05 không khớp phạm vi nguồn đã ghim.")
        except Exception:
            return _missing(request.capability_id, "tc05_automatic_plan_unavailable", "Không thể xác minh kế hoạch truy xuất TC05.")
    if hpa_tc06_source_point:
        try:
            from ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract import validate_automatic_execution_plan

            if not validate_automatic_execution_plan(plan, request):
                return _missing(request.capability_id, "hpa_tc06_automatic_plan_invalid", "Kế hoạch truy xuất HPA không khớp phạm vi nguồn đã ghim.")
        except Exception:
            return _missing(request.capability_id, "hpa_tc06_automatic_plan_unavailable", "Không thể xác minh kế hoạch truy xuất HPA.")
    by_id = {item.obligation_id: item for item in plan.obligations}
    outcomes = []
    components = []
    completed_steps: dict[str, str] = {}
    for step in plan.steps:
        obligation = by_id.get(step.obligation_id)
        if obligation is None:
            answer = _missing(step.capability_id, "unknown_obligation", "Kế hoạch thiếu yêu cầu tương ứng với bước thực hiện.")
        elif any(completed_steps.get(dependency) not in {"full", "conditional"} for dependency in step.depends_on):
            answer = _missing(step.capability_id, "dependency_incomplete", "Chưa đủ kết quả đầu vào cho phần yêu cầu này.")
        else:
            answer = _execute_step(executor, request, auth, plan, step, obligation)
        answer = _bind_component(answer, step.step_id, step.obligation_id)
        completed_steps[step.step_id] = answer.state
        components.append(answer)
        outcomes.append({"step_id": step.step_id, "obligation_id": step.obligation_id, "route_id": step.route_id,
                         "status": answer.state, "claim_count": len(answer.claims), "evidence_ids": [receipt.evidence_id for receipt in answer.evidence],
                         "reason": answer.degradation})
    answer = _merge(components, request.capability_id)
    vsh8_source_point = (
        len(plan.obligations) == 1
        and plan.obligations[0].concept_id == "g2_tc01_vsh8_selected_eight_bank_loan_balances"
        and isinstance(request.context, dict)
        and request.context.get("g2_vsh8_source_tickerless") is True
    )
    if vsh8_source_point or tc05_source_point or hpa_tc06_source_point:
        # This exact reviewed query requests eight source-reported point rows;
        # the normalizer’s generic balance requirements must not turn those
        # rows into an unstated calculation or unit-conversion request.
        calculation_failures = []
        conversion_failures = []
    else:
        answer, calculation_failures = _calculate(answer, plan.obligations)
        answer, conversion_failures = _convert_units(answer, plan.obligations)
    failures = calculation_failures + conversion_failures
    if failures and answer.state in _USEFUL:
        answer = replace(answer, state="partial", degradation="operation_incomplete", text=answer.text + "\n\nChưa hoàn thành được phép tính hoặc quy đổi với các toán hạng đã kiểm chứng.")
    if failures:
        gap = calculation_gap_text(answer.claims, plan.obligations, failures)
        if gap:
            answer = replace(answer, text=answer.text + "\n\n" + gap)
    for outcome in outcomes:
        owner = by_id.get(outcome["obligation_id"])
        required = owner.requirements if owner is not None else None
        outcome["source_status"] = outcome["status"]
        outcome["derived_claim_count"] = sum(
            1 for claim in answer.claims
            if outcome["obligation_id"] in claim.get("obligation_ids", ())
            and claim.get("operation") in _NUMERIC_OPERATIONS
        )
        relevant_failures = [failure for failure in failures if required is not None and (
            (failure.startswith("unsupported_operation:") and f":{outcome['obligation_id']}:" in failure)
            or (any(failure.endswith(f":{required.operation}:{metric}") for metric in required.metric_keys))
            or (failure.startswith("unsupported_unit_conversion:") and (failure.endswith(f":{outcome['obligation_id']}") or failure.endswith(":derived")))
            or (failure == "conflicting_requested_units" and required.requested_unit)
        )]
        if relevant_failures and outcome["status"] in _USEFUL:
            outcome.update(status="partial", reason="operation_incomplete", operation_failures=relevant_failures)
    states = {}
    for outcome in outcomes:
        route = outcome["route_id"]
        previous = states.get(route)
        states[route] = outcome["status"] if previous is None or previous == outcome["status"] else "partial" if previous in _USEFUL or outcome["status"] in _USEFUL else "insufficient"
    return replace(answer, routing_metadata={**answer.routing_metadata, "obligation_results": outcomes, "component_states": states,
                                            "operation_failures": failures, "execution_contract": "request-execution/v3"})
