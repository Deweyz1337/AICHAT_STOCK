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
            text_tickers = tuple(ticker for ticker in DeterministicExecutor._extract_tickers(turn.input_text)
                                 if self.entity_resolver.resolve_tickers("", ticker))
            context_reader = getattr(self.repository, "conversation_context", None)
            context = context_reader(turn) if callable(context_reader) else {}
            current_text_tickers = self.entity_resolver.resolve_tickers(turn.input_text)
            # Preserve the legacy contract where a ticker explicitly present
            # in free text is extracted by the executor; inject only a
            # normalized lowercase symbol that the legacy parser would miss.
            legacy_text_tickers = text_tickers
            document_probe_available = callable(_coverage_probe(getattr(self.executor, "_document", None)))
            if payload_ticker:
                normalized_text_ticker = payload_ticker
            elif current_text_tickers:
                normalized_text_ticker = current_text_tickers[0]
            elif context.get("intent_context", {}).get("ticker"):
                normalized_text_ticker = context["intent_context"]["ticker"]
            elif text_tickers:
                normalized_text_ticker = (
                    legacy_text_tickers[0] if document_probe_available else None
                )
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
            request = resolve_conversation_request(
                request, resolved_tickers=current_text_tickers + ((payload_ticker,) if payload_ticker else ()),
            )
            planning_request = replace(request, text=request.context.get("resolved_query_text") or request.text)
            resolved_tickers = self.entity_resolver.resolve_tickers(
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
                if not request.capability_id:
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
                has_ticker=bool(resolved_tickers or text_tickers),
                obligations_override=obligations,
            )
            save_intent = getattr(self.repository, "save_intent_context", None)
            if callable(save_intent):
                save_intent(turn, build_intent_context(
                    request, obligations=obligations, source_turn_id=str(turn.id),
                ))
            document_requested = (
                route.route_id == "R2" and not route.requires_ticker
            )
            if (
                self.document_allowed_plans is not None
                and document_requested
                and auth.service_plan not in self.document_allowed_plans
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
            from ai_chat.application.evidence_followup import is_evidence_followup
            provenance_only = is_evidence_followup(request.text)
            fallback_candidate = None
            if not provenance_only:
                answer = validate_answer_obligations(request, answer, obligations=obligations)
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
            if route.execution_plan is not None:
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
            if semantic_metadata is not None:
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
            if not provenance_only:
                answer = reconcile_answer_obligations(answer, obligations)
            publication_obligations = () if provenance_only else obligations
            answer = compose_answer(
                answer,
                publication_obligations,
                locale=request.locale or auth.locale,
            )
            if not provenance_only:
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
                if not _publication_projection_is_consistent(answer):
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
