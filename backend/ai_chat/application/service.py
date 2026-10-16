from __future__ import annotations

from dataclasses import asdict, replace
import inspect

from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.business_semantics import resolve_business_concept
from ai_chat.application.catalog import get_capability
from ai_chat.application.failures import ApplicationFailure
from ai_chat.application.ports import SemanticPlanner, TurnRepository
from ai_chat.application.routing import (
    AutomaticRoutePlanner,
    CoverageResolver,
    EntityResolver,
    coerce_probe_result,
)
from ai_chat.application.verification import UnverifiedClaims, bind_verified_claims
from ai_chat.application.answer_validation import (
    apply_delivery_acceptance,
    reconcile_answer_obligations,
    validate_answer_obligations,
)
from ai_chat.application.answer_composition import compose_answer, guard_presentation
from ai_chat.application.answer_delivery import validate_postcompose_delivery
from ai_chat.application.intent_state import resolve_conversation_request, build_intent_context
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.domain.contracts import (
    Answer,
    AuthorizationContext,
    CandidateRoute,
    ExecutionPlan,
    ExecutionStep,
    Obligation,
    TurnRequest,
)


_USEFUL_ANSWER_STATES = {"full", "conditional", "partial"}

# These authority fields affect the presentation projection. A delivery
# acceptance record itself is operational metadata and does not require a new
# render; a change to one of the fields below does.
_PUBLICATION_DECISION_KEYS = (
    "final_state",
    "passed",
    "direct_obligation_ids",
    "partial_obligation_ids",
    "unresolved_obligation_ids",
    "reference_claim_indices",
    "residual_reasons",
)


def _tc05_source_scope_state(
    *, enabled: bool, text: str, payload: dict, prior_context: dict,
    auth_service_plan: str | None,
) -> tuple[bool, bool]:
    """Return (recognized, fully validated) for the optional TC05 contract.

    Keep ordinary turns and G2-disabled deployments out of the historical
    source contract. A recognized candidate still fails closed when its full
    original-turn proof is absent or invalid.
    """
    if not enabled:
        return False, False
    try:
        from ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract import (
            is_tc05_candidate_text, validate_original_turn,
        )

        candidate = is_tc05_candidate_text(text)
    except Exception:
        return False, False
    if not candidate:
        return False, False
    try:
        validated = validate_original_turn(
            text=text,
            payload=payload,
            prior_context=prior_context,
            auth_service_plan=auth_service_plan,
        ) is not None
    except Exception:
        validated = False
    return True, validated


def _freeze_publication_value(value):
    """Return a comparison-safe value for the bounded publication pass."""
    if isinstance(value, dict):
        return tuple(
            (str(key), _freeze_publication_value(item))
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        )
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_publication_value(item) for item in value)
    try:
        hash(value)
    except TypeError:
        return repr(value)
    return value


def _publication_decision(answer: Answer):
    """Capture only state/authority fields that affect presentation text."""
    authority = answer.routing_metadata.get("answer_authority")
    if not isinstance(authority, dict):
        authority = {}
    return (
        answer.state,
        answer.degradation,
        tuple(
            (key, _freeze_publication_value(authority.get(key)))
            for key in _PUBLICATION_DECISION_KEYS
        ),
    )


def _publication_projection_is_consistent(answer: Answer) -> bool:
    """Check the persisted projection against the final accepted answer.

    ``apply_delivery_acceptance`` owns state and residual reasons while the
    composer owns the presentation projection.  This final boundary check
    prevents a stale projection from being persisted if a custom composer or
    a future authority helper changes either side after the bounded render.
    """
    routing = answer.routing_metadata
    presentation = routing.get("presentation")
    if not isinstance(presentation, dict):
        return False
    if presentation.get("state") != answer.state:
        return False
    blocks = presentation.get("blocks")
    if not isinstance(blocks, (list, tuple)):
        return False
    expected_text = "\n\n".join(
        str(block.get("text") or "")
        for block in blocks
        if isinstance(block, dict) and block.get("text")
    )
    if answer.text != expected_text:
        return False
    authority = routing.get("answer_authority")
    if isinstance(authority, dict):
        if authority.get("final_state") != answer.state:
            return False
        if bool(authority.get("passed")) != (answer.state == "full"):
            return False
        for key in (
            "direct_obligation_ids", "partial_obligation_ids",
            "unresolved_obligation_ids", "reference_claim_indices",
            "residual_reasons",
        ):
            if presentation.get(key) != authority.get(key, []):
                return False
        acceptance = routing.get("delivery_acceptance")
        if isinstance(acceptance, dict):
            authority_delivery_reasons = tuple(
                str(value) for value in authority.get("delivery_missing_reasons") or () if value
            )
            acceptance_delivery_reasons = tuple(
                str(value) for value in acceptance.get("delivery_missing_reasons") or () if value
            )
            # A second bounded render may repair a delivery component. The
            # existing authority helper is intentionally monotonic, so a
            # repaired acceptance must not silently publish the old
            # ``delivery_missing_*`` limitation. Fail closed until a future
            # authority API can explicitly restore that source decision.
            if authority_delivery_reasons != acceptance_delivery_reasons:
                return False
    guard = presentation.get("guard")
    if not isinstance(guard, dict) or guard.get("status") != "passed":
        return False
    # Re-evaluate the independent guard against the object that will be
    # persisted.  This also catches a final routing/text mutation that merely
    # copied a previous ``guard`` marker.
    try:
        return bool(guard_presentation(answer, answer))
    except Exception:
        return False


def _probe_with_tenant(probe, obligation, tenant_key):
    parameters = inspect.signature(probe).parameters
    accepts_tenant = "tenant_key" in parameters or any(
        item.kind == inspect.Parameter.VAR_KEYWORD for item in parameters.values()
    )
    return probe(obligation, tenant_key=tenant_key) if accepts_tenant else probe(obligation)


def _coverage_probe(adapter):
    """Prefer the typed bounded-discovery probe while keeping bool adapters."""
    if adapter is None:
        return None
    for name in ("probe_coverage_result", "probe_coverage"):
        candidate = getattr(adapter, name, None)
        if callable(candidate):
            return candidate
    return None


def _source_arbitration_claim(claim: dict) -> bool:
    """Identify claims emitted by the bounded source-comparison adapter."""

    return bool(
        claim.get("source_comparison_source") is True
        or str(claim.get("operation") or "").lower() == "source_arbitration"
    )


def _merge_source_fallback(
    answer: Answer,
    fallback: Answer,
) -> Answer | None:
    """Retain R1 and R2 source observations before the final validation pass.

    R2 may have useful additional source evidence while still lacking the
    independent-source count needed for a full answer.  The ordinary fallback
    merge intentionally replaces only completed obligations; source
    arbitration instead keeps every verified source claim, bounded by the
    adapter, and lets final validation classify duplicate/unknown/conflict.
    """

    source_claims = tuple(
        claim for claim in fallback.claims if _source_arbitration_claim(claim)
    )
    if not source_claims:
        return None
    claims = list(answer.claims)
    seen = {
        (
            str(claim.get("claim_id") or ""),
            tuple(str(value) for value in claim.get("evidence_ids") or ()),
        )
        for claim in claims
    }
    for claim in source_claims:
        signature = (
            str(claim.get("claim_id") or ""),
            tuple(str(value) for value in claim.get("evidence_ids") or ()),
        )
        if signature in seen:
            continue
        seen.add(signature)
        claims.append(claim)
    evidence = []
    seen_evidence = set()
    for receipt in (*answer.evidence, *fallback.evidence):
        if receipt.evidence_id in seen_evidence:
            continue
        seen_evidence.add(receipt.evidence_id)
        evidence.append(receipt)
    return replace(
        fallback,
        state=("full" if fallback.state == "full" else "partial"),
        claims=tuple(claims),
        evidence=tuple(evidence),
        routing_metadata={
            **answer.routing_metadata,
            **fallback.routing_metadata,
            "source_fallback_merged": True,
            "source_fallback_r1_claim_count": len(answer.claims),
            "source_fallback_r2_claim_count": len(source_claims),
        },
    )


def _route_observability(route, answer, fallback_candidate):
    """Separate planned attempts, data-qualified routes and actual contributors.

    ``selected_routes`` historically meant execution-plan steps, even when a
    route had zero coverage. Keep it as a compatibility alias, but expose the
    three meanings explicitly so an attempted R3 is not reported as an R3
    answer.
    """

    plan = route.execution_plan
    attempted = [step.route_id for step in (plan.steps if plan else ())]
    if fallback_candidate is not None:
        attempted.append(fallback_candidate.route_id)
    attempted = list(dict.fromkeys(attempted))

    candidates = list(plan.candidates if plan else ())
    if fallback_candidate is not None:
        candidates.extend(
            CandidateRoute(**item) for item in answer.routing_metadata.get("fallback_candidates", ())
        )
        if not answer.routing_metadata.get("fallback_candidates"):
            candidates.append(fallback_candidate)
    qualified = list(dict.fromkeys(
        candidate.route_id
        for candidate in candidates
        if candidate.coverage in {"exact", "partial"}
    ))

    component_states = answer.routing_metadata.get("component_states") or {}
    if isinstance(component_states, dict) and component_states:
        answering = [
            route_id
            for route_id in ("R1", "R2", "R3", "R4")
            if component_states.get(route_id) in _USEFUL_ANSWER_STATES
        ]
    elif answer.state in _USEFUL_ANSWER_STATES:
        descriptor = get_capability(answer.capability_id)
        answer_route = descriptor.release_train if descriptor is not None else None
        answering = [answer_route] if answer_route in {"R1", "R2", "R3", "R4"} else []
    else:
        answering = []

    return {
        "selected_routes": attempted,
        "attempted_routes": attempted,
        "coverage_qualified_routes": qualified,
        "answering_routes": answering,
        "route_candidates": [
            {
                "obligation_id": candidate.obligation_id,
                "route_id": candidate.route_id,
                "coverage": candidate.coverage,
                "reason_code": candidate.reason_code,
            }
            for candidate in candidates
        ],
    }


class ChatApplicationService:
    def __init__(
        self,
        repository: TurnRepository,
        executor: DeterministicExecutor,
        *,
        document_allowed_plans: frozenset[str] | None = None,
        semantic_planner: SemanticPlanner | None = None,
        semantic_planner_mode: str = "shadow",
        semantic_planner_min_confidence: float = 0.75,
    ):
        self.repository = repository
        self.executor = executor
        self.document_allowed_plans = document_allowed_plans
        self.semantic_planner = semantic_planner
        self.semantic_planner_mode = semantic_planner_mode
        self.semantic_planner_min_confidence = semantic_planner_min_confidence
        financial = getattr(executor, "_financial", None)
        try:
            from django.conf import settings

            g2_test_enabled = bool(getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False))
        except Exception:
            g2_test_enabled = False
        self.g2_test_enabled = g2_test_enabled
        if g2_test_enabled:
            self.entity_resolver = EntityResolver(None, preserve_uncovered=True)
        else:
            universe = getattr(financial, "ticker_universe", None)
            configured_universe = universe if universe is not None else getattr(financial, "_ticker_overrides", {}).keys()
            self.entity_resolver = EntityResolver(configured_universe or None, preserve_uncovered=True)
        document = getattr(executor, "_document", None)
        relationship = getattr(executor, "_relationship", None)
        self.route_planner = AutomaticRoutePlanner(
            CoverageResolver(
                document_probe=_coverage_probe(document),
                corpus_snapshot=getattr(document, "corpus_id", None) if document is not None else None,
                structured_probe=_coverage_probe(financial),
                relationship_probe=(
                    _coverage_probe(relationship)
                ),
            )
        )

    def admit(self, auth: AuthorizationContext, request: TurnRequest):
        return self.repository.get_or_create(auth, request)

    def _document_fallback(
        self,
        request: TurnRequest,
        auth: AuthorizationContext,
        route,
        answer: Answer,
    ) -> tuple[Answer, CandidateRoute | None]:
        """Try R2 only after an automatic R1 attempt leaves the fact unresolved."""
        if request.capability_id or answer.state not in {"partial", "insufficient", "out_of_scope", "clarify"}:
            return answer, None
        initial_plan = route.execution_plan
        if initial_plan is None or not initial_plan.steps:
            return answer, None
        ticker = str(request.ticker or "").upper()
        document = getattr(self.executor, "_document", None)
        probe = _coverage_probe(document)
        if not ticker or document is None or not callable(probe):
            return answer, None
        concept_policy = resolve_business_concept(request.text)
        if concept_policy is not None and not concept_policy.document_answer_supported:
            return answer, None
        if (
            self.document_allowed_plans is not None
            and auth.service_plan not in self.document_allowed_plans
        ):
            return answer, None
        # A source fallback must not turn a comparison or a multi-part request
        # into a new scalar lookup. Keep identity, operands and constraints.
        validation = answer.routing_metadata.get("semantic_validation") or {}
        satisfied = {item["obligation_id"] for item in validation.get("obligations", ()) if item.get("passed")}
        r1_ids = {step.obligation_id for step in initial_plan.steps if step.route_id == "R1"}
        obligations = tuple(
            replace(item, kind="document_fact", evidence_requirement="document")
            for item in initial_plan.obligations
            if item.kind in {"structured_fact", "document_fact", "comparison"}
            and item.obligation_id in r1_ids and item.obligation_id not in satisfied
        )
        candidates = []
        for obligation in obligations:
            try:
                raw_probe = _probe_with_tenant(probe, obligation, auth.tenant_key)
            except Exception:
                raw_probe = {
                    "status": "error",
                    "reason_code": "coverage_probe_error",
                }
            probe_result = coerce_probe_result(
                raw_probe,
                exact_reason="document_fallback_covered",
            )
            candidates.append(CandidateRoute(
                obligation.obligation_id, "R2", "document_explanation",
                probe_result.status,
                0.0 if probe_result.status in {"none", "error"}
                else 0.9 if probe_result.status in {"exact", "partial"}
                else 0.5,
                probe_result.reason_code or f"r1_{answer.state}_document_fallback",
                probe_result.corpus_snapshot or getattr(document, "corpus_id", None),
            ))
        executable_candidates = tuple(
            item for item in candidates
            if item.coverage in {"exact", "partial", "unknown"}
        )
        # A failed typed probe is a source-planning error. Do not turn it into
        # an unguarded R2 execution merely because its status is not ``none``.
        if not executable_candidates:
            return answer, None
        candidate = executable_candidates[0]
        fallback_plan = ExecutionPlan(
            "request-execution/v3",
            "automatic",
            obligations,
            tuple(ExecutionStep(f"fallback-step-{index}", item.obligation_id, "R2", "document_explanation") for index, item in enumerate(obligations, 1)),
            tuple(candidates),
            confidence=candidate.authority_score,
            corpus_snapshot=getattr(document, "corpus_id", None),
        )
        fallback = self.executor.execute(request, auth, execution_plan=fallback_plan)
        fallback = validate_answer_obligations(request, bind_verified_claims(fallback), obligations=obligations)
        resolved = {
            item["obligation_id"]
            for item in (fallback.routing_metadata.get("semantic_validation") or {}).get("obligations", ())
            if item.get("passed")
        }
        source_obligation_ids = {
            item.obligation_id
            for item in obligations
            if (
                item.operation == "source_arbitration"
                or (
                    item.requirements is not None
                    and item.requirements.operation == "source_arbitration"
                )
            )
        }
        source_fallback_merged = bool(source_obligation_ids)
        if source_fallback_merged:
            merged = _merge_source_fallback(answer, fallback)
            if merged is None:
                source_fallback_merged = False
            else:
                fallback = merged
        if not source_fallback_merged and answer.claims and resolved:
            # Replace complete obligation groups; keep the already accepted
            # groups, including education, if another source cannot finish.
            def owners(claim):
                return set(claim.get("obligation_ids") or (claim.get("obligation_id"),))

            claims = tuple(claim for claim in answer.claims if not owners(claim) & resolved)
            claims += tuple(claim for claim in fallback.claims if owners(claim) and owners(claim) <= resolved)
            evidence_ids = {item for claim in claims for item in claim.get("evidence_ids", ())}
            receipts = {item.evidence_id: item for item in (*answer.evidence, *fallback.evidence) if item.evidence_id in evidence_ids}
            outcomes = [item for item in answer.routing_metadata.get("obligation_results", ()) if item["obligation_id"] not in resolved]
            outcomes += [item for item in fallback.routing_metadata.get("obligation_results", ()) if item["obligation_id"] in resolved]
            complete = bool(outcomes) and all(item["status"] in {"full", "conditional"} for item in outcomes)
            states = {}
            for item in outcomes:
                previous = states.get(item["route_id"])
                states[item["route_id"]] = item["status"] if previous in {None, item["status"]} else "partial"
            fallback = replace(answer, state="full" if complete else "partial", claims=claims,
                evidence=tuple(receipts.values()), degradation=None if complete else "obligations_incomplete",
                routing_metadata={**answer.routing_metadata, "obligation_results": outcomes, "component_states": states})
        elif not source_fallback_merged and (answer.claims or fallback.state == "out_of_scope"):
            fallback = answer
        fallback = replace(
            fallback,
            routing_metadata={
                **fallback.routing_metadata,
                "fallback_from": {
                    "capability_id": answer.capability_id,
                    "state": answer.state,
                    "degradation": answer.degradation,
                },
                "fallback_obligation_ids": [item.obligation_id for item in obligations],
                "fallback_resolved_obligation_ids": sorted(resolved),
                "fallback_candidates": [asdict(item) for item in candidates],
            },
        )
        return fallback, candidate

    def run(self, auth: AuthorizationContext, turn):
        if turn.status in {turn.Status.COMPLETED, turn.Status.FAILED, turn.Status.CANCELLED}:
            return turn
        if turn.status == turn.Status.CANCEL_REQUESTED:
            return self.repository.request_cancel(turn)
        turn, claimed = self.repository.mark_running(turn)
        if not claimed:
            if turn.status == turn.Status.CANCEL_REQUESTED:
                return self.repository.request_cancel(turn)
            return turn

        try:
            payload = turn.request_payload or {}
            payload_ticker = payload.get("ticker")
            context_reader = getattr(self.repository, "conversation_context", None)
            context = context_reader(turn) if callable(context_reader) else {}
            tc05_prior_context = dict(context) if isinstance(context, dict) else {}
            tc05_source_tickerless = False
            tc05_candidate_text = False
            # The persisted ChatTurn stores input_text in its dedicated column;
            # request_payload contains selectors and server metadata only. Build
            # a local proof packet from that authoritative column only when the
            # payload has no text key. An explicit mismatching text stays intact
            # so the exact TC05 validator refuses it.
            tc05_caller_payload = dict(payload) if isinstance(payload, dict) else {}
            if "text" not in tc05_caller_payload:
                tc05_caller_payload["text"] = turn.input_text
            tc05_candidate_text, tc05_source_tickerless = _tc05_source_scope_state(
                enabled=self.g2_test_enabled,
                text=turn.input_text,
                payload=tc05_caller_payload,
                prior_context=tc05_prior_context,
                auth_service_plan=auth.service_plan,
            )
            if tc05_candidate_text and not tc05_source_tickerless:
                return self.repository.fail(turn, "INVALID_REQUEST", "tc05_source_scope_unresolved")
            hpa_tc06_source_tickerless = False
            vsh8_source_tickerless = False
            tc08_source_tickerless = False
            medco_tc04_source_tickerless = False
            tc03_source_tickerless = False
            tc07_source_tickerless = False
            tc02_source_tickerless = False
            sh09_source_tickerless = False
            if self.g2_test_enabled:
                hpa_tc06_prior_context = dict(context) if isinstance(context, dict) else {}
                hpa_tc06_caller_payload = dict(payload) if isinstance(payload, dict) else {}
                if "text" not in hpa_tc06_caller_payload:
                    hpa_tc06_caller_payload["text"] = turn.input_text
                hpa_tc06_candidate_text = False
                hpa_tc06_source_tickerless = False
                try:
                    from ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract import (
                        is_hpa_candidate_text,
                        validate_original_turn,
                    )

                    hpa_tc06_candidate_text = is_hpa_candidate_text(turn.input_text)
                    if hpa_tc06_candidate_text:
                        hpa_tc06_proof_request = TurnRequest(
                            text=turn.input_text,
                            idempotency_key=turn.idempotency_key,
                            conversation_id=None,
                            capability_id=payload.get("capability_id"),
                            ticker=payload.get("ticker"),
                            known_as_of=payload.get("known_as_of"),
                            locale=payload.get("locale"),
                            context={},
                        )
                        hpa_tc06_source_tickerless = validate_original_turn(
                            text=turn.input_text,
                            payload=hpa_tc06_caller_payload,
                            prior_context=hpa_tc06_prior_context,
                            auth_service_plan=auth.service_plan,
                            auth_locale=auth.locale,
                            original_turn_request=hpa_tc06_proof_request,
                        ) is not None
                except Exception:
                    hpa_tc06_source_tickerless = False
                if hpa_tc06_candidate_text and not hpa_tc06_source_tickerless:
                    return self.repository.fail(turn, "INVALID_REQUEST", "hpa_tc06_source_scope_unresolved")
                vsh8_source_tickerless = False
                vsh8_caller_payload = payload
                if (
                    isinstance(payload, dict)
                    and "service_plan" in payload
                    and auth.service_plan not in (None, "")
                    and payload.get("service_plan") == auth.service_plan
                ):
                    vsh8_caller_payload = {
                        key: value for key, value in payload.items()
                        if key != "service_plan"
                    }
                try:
                    from ai_chat.infrastructure.vsh8_current_chat_contract import exact_original_caller_packet

                    vsh8_source_tickerless = exact_original_caller_packet(
                        text=turn.input_text,
                        explicit_payload_ticker=payload_ticker,
                        known_as_of=payload.get("known_as_of"),
                        prior_context=context,
                        explicit_payload_capability_id=payload.get("capability_id"),
                        explicit_payload_requested_tickers=payload.get("requested_tickers"),
                        payload=vsh8_caller_payload,
                    ) is not None
                except Exception:
                    vsh8_source_tickerless = False
                tc08_source_tickerless = False
                try:
                    from ai_chat.infrastructure.tc08_distribution_agency_chat_adapter import exact_original_caller_packet

                    tc08_source_tickerless = exact_original_caller_packet(
                        text=turn.input_text,
                        explicit_payload_ticker=payload_ticker,
                        known_as_of=payload.get("known_as_of"),
                        prior_context=context,
                        explicit_payload_capability_id=payload.get("capability_id"),
                        explicit_payload_requested_tickers=payload.get("requested_tickers"),
                        payload=payload,
                    ) is not None
                except Exception:
                    tc08_source_tickerless = False
                medco_tc04_source_tickerless = False
                try:
                    from ai_chat.infrastructure.medco_tc04_guarantee_chat_adapter import exact_original_caller_packet

                    medco_tc04_source_tickerless = exact_original_caller_packet(
                        text=turn.input_text,
                        explicit_payload_ticker=payload_ticker,
                        known_as_of=payload.get("known_as_of"),
                        prior_context=context,
                        explicit_payload_capability_id=payload.get("capability_id"),
                        explicit_payload_requested_tickers=payload.get("requested_tickers"),
                        payload=payload,
                    ) is not None
                except Exception:
                    medco_tc04_source_tickerless = False
                tc03_source_tickerless = False
                try:
                    from ai_chat.infrastructure.tc03_debt_holding_chat_adapter import exact_original_caller_packet

                    tc03_source_tickerless = exact_original_caller_packet(
                        text=turn.input_text,
                        explicit_payload_ticker=payload_ticker,
                        known_as_of=payload.get("known_as_of"),
                        prior_context=context,
                        explicit_payload_capability_id=payload.get("capability_id"),
                        explicit_payload_requested_tickers=payload.get("requested_tickers"),
                        payload=payload,
                    ) is not None
                except Exception:
                    tc03_source_tickerless = False
                tc07_source_tickerless = False
                tc07_caller_payload = payload
                tc07_service_plan_ok = True
                if isinstance(payload, dict) and "service_plan" in payload:
                    tc07_service_plan_ok = bool(auth.service_plan not in (None, "") and payload.get("service_plan") == auth.service_plan)
                    if tc07_service_plan_ok:
                        tc07_caller_payload = {key: value for key, value in payload.items() if key != "service_plan"}
                try:
                    from ai_chat.infrastructure.tc07_mml_underwriter_current_chat_contract import exact_original_caller_packet

                    tc07_source_tickerless = bool(tc07_service_plan_ok) and exact_original_caller_packet(
                        text=turn.input_text, explicit_payload_ticker=payload_ticker,
                        known_as_of=payload.get("known_as_of"), prior_context=context,
                        explicit_payload_capability_id=payload.get("capability_id"),
                        explicit_payload_requested_tickers=payload.get("requested_tickers"),
                        payload=tc07_caller_payload,
                    ) is not None
                except Exception:
                    tc07_source_tickerless = False
                tc02_source_tickerless = False
                try:
                    from ai_chat.infrastructure.tc02_bank_branch_chat_adapter import exact_original_caller_packet

                    tc02_source_tickerless = exact_original_caller_packet(
                        text=turn.input_text,
                        explicit_payload_ticker=payload_ticker,
                        known_as_of=payload.get("known_as_of"),
                        prior_context=context,
                        explicit_payload_capability_id=payload.get("capability_id"),
                        explicit_payload_requested_tickers=payload.get("requested_tickers"),
                    ) is not None
                except Exception:
                    tc02_source_tickerless = False
                sh09_source_tickerless = False
                try:
                    from ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter import exact_original_caller_packet

                    sh09_source_tickerless = exact_original_caller_packet(
                        text=turn.input_text,
                        explicit_payload_ticker=payload_ticker,
                        known_as_of=payload.get("known_as_of"),
                        prior_context=context,
                        explicit_payload_capability_id=payload.get("capability_id"),
                        explicit_payload_requested_tickers=payload.get("requested_tickers"),
                        payload=payload,
                    ) is not None
                except Exception:
                    sh09_source_tickerless = False
            source_tickerless_unit = bool(vsh8_source_tickerless or tc02_source_tickerless or tc03_source_tickerless or tc08_source_tickerless or medco_tc04_source_tickerless or tc05_source_tickerless or tc07_source_tickerless or sh09_source_tickerless or hpa_tc06_source_tickerless)
            if source_tickerless_unit:
                text_tickers = ()
                current_text_tickers = ()
            else:
                text_tickers = tuple(ticker for ticker in DeterministicExecutor._extract_tickers(turn.input_text)
                                     if self.entity_resolver.resolve_tickers("", ticker))
                current_text_tickers = self.entity_resolver.resolve_tickers(turn.input_text)
            if vsh8_source_tickerless:
                normalized_text_ticker = None
                context = {
                    **context,
                    "g2_vsh8_source_tickerless": True,
                    "g2_vsh8_product_manifest_sha256": "42a36e75704088b1a984b31b078211d1bece129a03c8b54773d527207e0ca72f",
                    "g2_vsh8_original_payload_ticker": payload_ticker,
                    "g2_vsh8_original_known_as_of": payload.get("known_as_of"),
                }
            elif tc03_source_tickerless:
                context = {
                    **context,
                    "g2_tc03_source_tickerless": True,
                    "g2_tc03_original_payload_ticker": payload_ticker,
                    "g2_tc03_original_known_as_of": payload.get("known_as_of"),
                }
                normalized_text_ticker = None
            elif tc05_source_tickerless:
                context = {
                    **context,
                    "g2_tc05_source_eligible_auto": True,
                    "g2_tc05_product_manifest_sha256": "e931395e1005fd168d34fa2dade7549c80f3b994ec9440ba98f50d05f9158b69",
                    "g2_tc05_original_payload": dict(tc05_caller_payload),
                    "g2_tc05_auth_service_plan": auth.service_plan,
                    "g2_tc05_prior_context": tc05_prior_context,
                    "g2_tc05_original_payload_ticker": payload_ticker,
                    "g2_tc05_original_known_as_of": payload.get("known_as_of"),
                }
                normalized_text_ticker = None
            elif hpa_tc06_source_tickerless:
                from ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract import PRODUCT_MANIFEST_SHA256

                context = {
                    **context,
                    "g2_hpa_tc06_source_eligible_auto": True,
                    "g2_hpa_tc06_manifest_sha256": PRODUCT_MANIFEST_SHA256,
                    "g2_hpa_tc06_original_payload": dict(hpa_tc06_caller_payload),
                    "g2_hpa_tc06_auth_service_plan": auth.service_plan,
                    "g2_hpa_tc06_auth_locale": auth.locale,
                    "g2_hpa_tc06_prior_context": hpa_tc06_prior_context,
                }
                normalized_text_ticker = None
            elif tc08_source_tickerless:
                context = {
                    **context,
                    "g2_tc08_source_tickerless": True,
                    "g2_tc08_original_payload_ticker": payload_ticker,
                    "g2_tc08_original_known_as_of": payload.get("known_as_of"),
                }
                normalized_text_ticker = None
            elif medco_tc04_source_tickerless:
                context = {
                    **context,
                    "g2_medco_tc04_source_tickerless": True,
                    "g2_medco_tc04_original_payload_ticker": payload_ticker,
                    "g2_medco_tc04_original_known_as_of": payload.get("known_as_of"),
                }
                normalized_text_ticker = None
            elif tc07_source_tickerless:
                # MML is retained only as the printed document filter in the
                # admitted Native query; it is never the underwriter entity.
                normalized_text_ticker = None
                text_tickers = ()
                current_text_tickers = ()
                legacy_text_tickers = ()
                context = {
                    **context,
                    "g2_tc07_source_underwriter": True,
                    "g2_tc07_product_manifest_sha256": "923f04ad76b282b86c308f2726a7befe093c762b34de8e9923ae94ee357abcfc",
                    "g2_tc07_original_payload_ticker": payload_ticker,
                    "g2_tc07_original_known_as_of": payload.get("known_as_of"),
                    "requested_tickers": (),
                }
            elif sh09_source_tickerless:
                normalized_text_ticker = None
                context = {
                    **context,
                    "g2_sh09_source_tickerless": True,
                    "g2_sh09_original_payload_ticker": payload_ticker,
                    "g2_sh09_original_known_as_of": payload.get("known_as_of"),
                }
            elif tc02_source_tickerless:
                # BAF occurs in the approved legal report heading and the
                # branch label is Source context. Neither is a ticker for
                # this exact request. The original payload and prior context
                # were checked before this server-only marker is written.
                text_tickers = ()
                current_text_tickers = ()
                legacy_text_tickers = ()
                normalized_text_ticker = None
                context = {
                    **context,
                    "g2_tc02_source_tickerless": True,
                    "g2_tc02_original_payload_ticker": payload_ticker,
                    "g2_tc02_original_known_as_of": payload.get("known_as_of"),
                }
            legacy_text_tickers = text_tickers
            document_probe_available = callable(_coverage_probe(getattr(self.executor, "_document", None)))
            if not source_tickerless_unit:
                if payload_ticker:
                    normalized_text_ticker = payload_ticker
                elif current_text_tickers:
                    normalized_text_ticker = current_text_tickers[0]
                elif context.get("intent_context", {}).get("ticker"):
                    normalized_text_ticker = context["intent_context"]["ticker"]
                elif text_tickers:
                    normalized_text_ticker = legacy_text_tickers[0] if document_probe_available else None
                else:
                    normalized_text_ticker = context.get("ticker")
            request = TurnRequest(
                text=turn.input_text,
                idempotency_key=turn.idempotency_key,
                conversation_id=str(turn.conversation_id),
                capability_id=payload.get("capability_id"),
                ticker=normalized_text_ticker,
                known_as_of=payload.get("known_as_of"),
                locale=payload.get("locale"),
                context=context,
            )
            if not source_tickerless_unit:
                request = resolve_conversation_request(
                    request, resolved_tickers=current_text_tickers + ((payload_ticker,) if payload_ticker else ()),
                )
            planning_request = replace(request, text=request.context.get("resolved_query_text") or request.text)
            resolved_tickers = () if source_tickerless_unit else self.entity_resolver.resolve_tickers(
                planning_request.text,
                request.ticker,
            )
            request = replace(request, context={**request.context, "requested_tickers": resolved_tickers})
            semantic_obligations = None
            semantic_metadata = None
            if self.semantic_planner is not None:
                semantic_metadata = {
                    "mode": self.semantic_planner_mode,
                    "called": False,
                    "status": "bypassed_explicit",
                    "provider": getattr(self.semantic_planner, "provider", "unknown"),
                    "model": getattr(self.semantic_planner, "model", "unknown"),
                }
                if not request.capability_id and not source_tickerless_unit:
                    semantic_metadata["called"] = True
                    try:
                        semantic_result = self.semantic_planner.plan(
                            request,
                            tickers=resolved_tickers,
                        )
                        semantic_metadata.update({
                            "confidence": semantic_result.confidence,
                            "obligation_kinds": [
                                obligation.kind
                                for obligation in semantic_result.obligations
                            ],
                            "usage": semantic_result.usage,
                            "diagnostics": getattr(semantic_result, "diagnostics", {}),
                        })
                        if self.semantic_planner_mode == "shadow":
                            semantic_metadata["status"] = "shadow"
                        elif semantic_result.clarification:
                            semantic_metadata["status"] = "clarification"
                            clarification = Answer(
                                "clarify", semantic_result.clarification, "financial_fact",
                                routing_metadata={"semantic_planner": semantic_metadata},
                            )
                            return self.repository.publish(turn, compose_answer(clarification, locale=request.locale or auth.locale))
                        elif semantic_result.confidence < self.semantic_planner_min_confidence:
                            semantic_metadata["status"] = "fallback_low_confidence"
                        else:
                            semantic_metadata["status"] = "selected"
                            semantic_obligations = semantic_result.obligations
                    except Exception as exc:
                        # Option B is an enrichment boundary. Provider outages,
                        # malformed JSON and schema violations fall back to the
                        # deterministic compiler instead of failing the turn.
                        semantic_metadata["status"] = "fallback_error"
                        semantic_metadata["error_type"] = str(exc)[:80] or type(exc).__name__
            planner = self.route_planner
            document_probe = _coverage_probe(getattr(self.executor, "_document", None))
            relationship_probe = _coverage_probe(getattr(self.executor, "_relationship", None))
            if callable(document_probe) or callable(relationship_probe):
                def probe(obligation):
                    if not callable(document_probe):
                        return None
                    return _probe_with_tenant(document_probe, obligation, auth.tenant_key)
                def graph_probe(obligation):
                    if not callable(relationship_probe):
                        return None
                    return _probe_with_tenant(relationship_probe, obligation, auth.tenant_key)
                planner = AutomaticRoutePlanner(CoverageResolver(
                    probe if callable(document_probe) else None,
                    getattr(getattr(self.executor, "_document", None), "corpus_id", None),
                    structured_probe=_coverage_probe(getattr(self.executor, "_financial", None)),
                    relationship_probe=graph_probe if callable(relationship_probe) else None,
                ))
            obligations = normalize_obligations(
                request,
                semantic_obligations or planner.compiler.compile(
                    planning_request, tickers=resolved_tickers or ((request.ticker,) if request.ticker else ()),
                ),
            )
            route = planner.plan(
                planning_request,
                has_ticker=bool(resolved_tickers or text_tickers or source_tickerless_unit),
                obligations_override=obligations,
            )
            sh09_profile = None
            if sh09_source_tickerless:
                try:
                    from ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter import (
                        Sh09ChatError,
                        source_correct_obligation,
                        source_correct_plan,
                        validate_normalized_obligation,
                    )

                    sh09_obligation = source_correct_obligation(request, tuple(obligations))
                    sh09_profile = validate_normalized_obligation(sh09_obligation, request=request)
                    if sh09_profile is None:
                        raise Sh09ChatError("normalized_obligation_not_source_bound")
                    obligations = (sh09_obligation,)
                    route = source_correct_plan(request, sh09_obligation, planner=planner)
                except Exception:
                    return self.repository.fail(turn, "INVALID_REQUEST", "g2_sh09_request_scope_unsupported")
            if tc05_source_tickerless:
                try:
                    from ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract import source_route_decision

                    tc05_route = source_route_decision(
                        request=replace(request, context={}), obligations=obligations,
                        caller_packet=tc05_caller_payload, auth_service_plan=auth.service_plan,
                        prior_context=tc05_prior_context,
                    )
                    if tc05_route is None:
                        raise ValueError("tc05_auto_route_requirements_invalid")
                    route = tc05_route
                except Exception:
                    return self.repository.fail(turn, "INVALID_REQUEST", "tc05_source_scope_unresolved")
            if hpa_tc06_source_tickerless:
                try:
                    from ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract import source_route_decision

                    hpa_route = source_route_decision(
                        request=replace(request, context={}), obligations=obligations,
                        caller_packet=hpa_tc06_caller_payload,
                        auth_service_plan=auth.service_plan, auth_locale=auth.locale,
                        prior_context=hpa_tc06_prior_context,
                    )
                    if hpa_route is None:
                        raise ValueError("hpa_tc06_auto_route_requirements_invalid")
                    route = hpa_route
                    if route.execution_plan is None or len(route.execution_plan.obligations) != 1:
                        raise ValueError("hpa_tc06_source_plan_missing")
                    # The generic compiler observation was checked against the
                    # sealed R1 witness above. From this point through intent,
                    # execution, composition, and delivery, carry only the
                    # validated source-scoped R2 obligation that actually ran.
                    obligations = tuple(route.execution_plan.obligations)
                except Exception:
                    return self.repository.fail(turn, "INVALID_REQUEST", "hpa_tc06_source_scope_unresolved")
            save_intent = getattr(self.repository, "save_intent_context", None)
            if callable(save_intent):
                save_intent(turn, build_intent_context(
                    request, obligations=obligations, source_turn_id=str(turn.id),
                ))
            document_requested = (
                route.route_id == "R2" and not route.requires_ticker
            )
            sh09_free_vi_vn_entitlement = bool(
                sh09_profile is not None
                and auth.service_plan == "free"
                and auth.locale in {"vi", "vi-VN"}
                and request.locale in {"vi", "vi-VN"}
                and auth.locale == request.locale
                and isinstance(payload, dict)
                and payload.get("service_plan") == auth.service_plan
                and payload.get("locale") == request.locale
            )
            hpa_tc06_free_vi_entitlement = bool(
                hpa_tc06_source_tickerless
                and auth.service_plan == "free"
                and auth.locale == "vi" and request.locale == "vi"
                and isinstance(payload, dict)
                and payload.get("service_plan") == auth.service_plan
                and payload.get("locale") == request.locale
            )
            if (
                self.document_allowed_plans is not None
                and document_requested
                and auth.service_plan not in self.document_allowed_plans
                and not sh09_free_vi_vn_entitlement
                and not hpa_tc06_free_vi_entitlement
            ):
                return self.repository.fail(
                    turn,
                    "ENTITLEMENT_REQUIRED",
                    "document_explanation_not_available_for_service_plan",
                )
            execute_parameters = inspect.signature(self.executor.execute).parameters
            if "execution_plan" in execute_parameters:
                answer = self.executor.execute(request, auth, execution_plan=route.execution_plan)
            else:
                answer = self.executor.execute(request, auth)
            # Bind before semantic filtering so removing a claim cannot hide
            # a broken source contract, or change a positional evidence map.
            try:
                answer = bind_verified_claims(answer)
            except UnverifiedClaims:
                return self.repository.fail(turn, "INTERNAL_ERROR", "unverified_claims")
            vsh8_profile = None
            tc05_profile = None
            if tc05_source_tickerless and answer.claims:
                try:
                    from ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract import validate_component_answer

                    if len(obligations) != 1 or not validate_component_answer(
                        answer, obligation_id=obligations[0].obligation_id, phase="step",
                    ):
                        return self.repository.fail(turn, "INTERNAL_ERROR", "tc05_step_projection_mismatch")
                except Exception:
                    return self.repository.fail(turn, "INTERNAL_ERROR", "tc05_step_projection_unavailable")
            if vsh8_source_tickerless and answer.claims:
                try:
                    from ai_chat.infrastructure.vsh8_current_chat_contract import (
                        load_registered_profile,
                        validate_delivered_answer,
                    )

                    vsh8_profile = load_registered_profile()
                    if not validate_delivered_answer(
                        answer, profile=vsh8_profile, expected_obligation_id="vsh8-source-point-1",
                    ):
                        return self.repository.fail(turn, "INTERNAL_ERROR", "vsh8_native_projection_mismatch")
                except Exception:
                    return self.repository.fail(turn, "INTERNAL_ERROR", "vsh8_native_projection_unavailable")
            from ai_chat.application.evidence_followup import is_evidence_followup
            provenance_only = is_evidence_followup(request.text) and not vsh8_source_tickerless and not sh09_source_tickerless and not hpa_tc06_source_tickerless
            fallback_candidate = None
            if not provenance_only and not vsh8_source_tickerless and not tc05_source_tickerless and not hpa_tc06_source_tickerless:
                answer = validate_answer_obligations(request, answer, obligations=obligations)
                if not sh09_source_tickerless:
                    answer, fallback_candidate = self._document_fallback(
                        request,
                        auth,
                        route,
                        answer,
                    )
            if fallback_candidate is not None:
                try:
                    answer = bind_verified_claims(answer)
                except UnverifiedClaims:
                    return self.repository.fail(turn, "INTERNAL_ERROR", "unverified_claims")
                answer = validate_answer_obligations(request, answer, obligations=obligations)
            if route.execution_plan is not None and not vsh8_source_tickerless and not tc05_source_tickerless and not hpa_tc06_source_tickerless:
                reason_codes = [candidate.reason_code for candidate in route.execution_plan.candidates]
                coverage = [candidate.coverage for candidate in route.execution_plan.candidates]
                plan_version = route.execution_plan.version
                confidence = route.execution_plan.confidence
                if fallback_candidate is not None:
                    fallback_candidates = answer.routing_metadata.get("fallback_candidates") or [asdict(fallback_candidate)]
                    reason_codes.extend(item["reason_code"] for item in fallback_candidates)
                    coverage.extend(item["coverage"] for item in fallback_candidates)
                    plan_version = "request-execution/v3"
                    confidence = min(confidence, fallback_candidate.authority_score)
                answer = replace(
                    answer,
                    routing_metadata={
                        **answer.routing_metadata,
                        "plan_version": plan_version,
                        **_route_observability(route, answer, fallback_candidate),
                        "reason_codes": reason_codes,
                        "coverage": coverage,
                        "confidence": confidence,
                    },
                )
            if semantic_metadata is not None and not vsh8_source_tickerless and not tc05_source_tickerless and not sh09_source_tickerless and not hpa_tc06_source_tickerless:
                answer = replace(
                    answer,
                    routing_metadata={
                        **answer.routing_metadata,
                        "semantic_planner": semantic_metadata,
                    },
                )
            if request.capability_id and answer.capability_id != request.capability_id:
                return self.repository.fail(
                    turn,
                    "INVALID_REQUEST",
                    "capability_mismatch",
                )
            try:
                answer = bind_verified_claims(answer)
            except UnverifiedClaims:
                return self.repository.fail(
                    turn,
                    "INTERNAL_ERROR",
                    "unverified_claims",
                )
            if not provenance_only and not vsh8_source_tickerless and not tc05_source_tickerless and not hpa_tc06_source_tickerless:
                answer = reconcile_answer_obligations(answer, obligations)
            publication_obligations = () if provenance_only else obligations
            answer = compose_answer(
                answer,
                publication_obligations,
                locale=request.locale or auth.locale,
            )
            if not provenance_only and tc05_source_tickerless:
                try:
                    from ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract import validate_final_delivery

                    acceptance = validate_final_delivery(
                        answer, obligation_id=obligations[0].obligation_id,
                        locale=request.locale or auth.locale,
                        original_text=request.text,
                    )
                    if acceptance.get("valid") is not True:
                        return self.repository.fail(turn, "INTERNAL_ERROR", "tc05_final_delivery_projection_mismatch")
                    answer = replace(answer, routing_metadata={**answer.routing_metadata, "delivery_acceptance": acceptance})
                except Exception:
                    return self.repository.fail(turn, "INTERNAL_ERROR", "tc05_final_delivery_projection_unavailable")
            elif not provenance_only and hpa_tc06_source_tickerless:
                try:
                    from ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract import validate_final_delivery

                    acceptance = validate_final_delivery(
                        answer, obligation_id=obligations[0].obligation_id,
                        locale=request.locale or auth.locale, original_text=turn.input_text,
                    )
                    if acceptance.get("valid") is not True:
                        return self.repository.fail(turn, "INTERNAL_ERROR", "hpa_tc06_final_delivery_projection_mismatch")
                    answer = replace(answer, routing_metadata={**answer.routing_metadata, "delivery_acceptance": acceptance})
                except Exception:
                    return self.repository.fail(turn, "INTERNAL_ERROR", "hpa_tc06_final_delivery_projection_unavailable")
            elif not provenance_only and not tc05_source_tickerless and not hpa_tc06_source_tickerless:
                # The composer is deliberately state-blind. Check its actual
                # text against the request-derived components before allowing
                # the existing authority helper to decide publication state.
                acceptance = validate_postcompose_delivery(answer, obligations)
                # Apply once after the initial render. If it changes the
                # authority/state, render that changed decision exactly once so
                # its limitation and presentation metadata describe what will
                # be persisted. This is bounded and deterministic: no
                # retrieval, model call, or retry loop.
                before_acceptance = _publication_decision(answer)
                accepted = apply_delivery_acceptance(answer, acceptance)
                if _publication_decision(accepted) != before_acceptance:
                    accepted = replace(
                        accepted,
                        routing_metadata={
                            **accepted.routing_metadata,
                            "delivery_recompose_attempted": True,
                        },
                    )
                    accepted = compose_answer(
                        accepted,
                        publication_obligations,
                        locale=request.locale or auth.locale,
                    )
                    acceptance = validate_postcompose_delivery(accepted, obligations)
                    # Keep the acceptance record tied to this final text.  A
                    # source/render gap remains partial even if the deterministic
                    # projection itself is otherwise well formed.
                    accepted = apply_delivery_acceptance(accepted, acceptance)
                answer = accepted
                if vsh8_source_tickerless:
                    if answer.claims:
                        try:
                            from ai_chat.infrastructure.vsh8_current_chat_contract import validate_delivered_answer

                            if not validate_delivered_answer(answer, profile=vsh8_profile, expected_obligation_id="vsh8-source-point-1"):
                                return self.repository.fail(turn, "INTERNAL_ERROR", "vsh8_final_projection_mismatch")
                        except Exception:
                            return self.repository.fail(turn, "INTERNAL_ERROR", "vsh8_final_projection_unavailable")
                elif sh09_source_tickerless:
                    try:
                        from ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter import validate_delivered_answer

                        if not validate_delivered_answer(answer, request=request, obligations=tuple(obligations), route=route):
                            return self.repository.fail(turn, "INTERNAL_ERROR", "g2_sh09_final_projection_mismatch")
                    except Exception:
                        return self.repository.fail(turn, "INTERNAL_ERROR", "g2_sh09_final_projection_unavailable")
                elif tc07_source_tickerless and answer.claims:
                    try:
                        from ai_chat.infrastructure.tc07_mml_underwriter_current_chat_contract import (
                            load_registered_profile,
                            validate_delivered_answer,
                        )

                        _tc07_manifest, _tc07_support = load_registered_profile()
                        _tc07_profile = (_tc07_support["rule"], _tc07_support["data_profile"])
                        if not validate_delivered_answer(
                            answer,
                            profile=_tc07_profile,
                            obligation_id="tc07-source-underwriter-1",
                            expected_execution_step_ids=("step-1",),
                            request=request,
                            obligations=obligations,
                            execution_plan=route.execution_plan,
                        ):
                            return self.repository.fail(turn, "INTERNAL_ERROR", "tc07_final_projection_mismatch")
                    except Exception:
                        return self.repository.fail(turn, "INTERNAL_ERROR", "tc07_final_projection_unavailable")
                elif not _publication_projection_is_consistent(answer):
                    return self.repository.fail(
                        turn,
                        "INTERNAL_ERROR",
                        "publication_guard_failed",
                    )
            return self.repository.publish(turn, answer)
        except ApplicationFailure as exc:
            return self.repository.fail(
                turn,
                exc.code,
                exc.detail,
                retryable=exc.retryable,
            )
        except Exception as exc:  # boundary converts infrastructure failures to typed terminal state
            return self.repository.fail(turn, "INTERNAL_ERROR", type(exc).__name__)
