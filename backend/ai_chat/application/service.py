from __future__ import annotations

from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.business_semantics import resolve_business_concept
from ai_chat.application.failures import ApplicationFailure
from ai_chat.application.ports import TurnRepository
from ai_chat.application.routing import AutomaticRoutePlanner, CoverageResolver, EntityResolver
from ai_chat.application.verification import UnverifiedClaims, bind_verified_claims
from ai_chat.application.answer_validation import validate_answer_obligations
from ai_chat.domain.contracts import (
    Answer,
    AuthorizationContext,
    CandidateRoute,
    ExecutionPlan,
    ExecutionStep,
    Obligation,
    TurnRequest,
)
from dataclasses import replace
import inspect


class ChatApplicationService:
    def __init__(
        self,
        repository: TurnRepository,
        executor: DeterministicExecutor,
        *,
        document_allowed_plans: frozenset[str] | None = None,
    ):
        self.repository = repository
        self.executor = executor
        self.document_allowed_plans = document_allowed_plans
        financial = getattr(executor, "_financial", None)
        universe = getattr(financial, "ticker_universe", None)
        configured_universe = universe if callable(universe) else getattr(financial, "_ticker_overrides", {}).keys()
        self.entity_resolver = EntityResolver(configured_universe or None)
        document = getattr(executor, "_document", None)
        relationship = getattr(executor, "_relationship", None)
        self.route_planner = AutomaticRoutePlanner(
            CoverageResolver(
                document_probe=(getattr(document, "probe_coverage", None) if document is not None else None),
                corpus_snapshot=getattr(document, "corpus_id", None) if document is not None else None,
                structured_probe=(getattr(financial, "probe_coverage", None) if financial is not None else None),
                relationship_probe=(
                    getattr(relationship, "probe_coverage", None)
                    if relationship is not None
                    else None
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
        if request.capability_id or answer.state not in {"insufficient", "out_of_scope", "clarify"}:
            return answer, None
        initial_plan = route.execution_plan
        if initial_plan is None or not initial_plan.steps or any(
            step.route_id != "R1" for step in initial_plan.steps
        ):
            return answer, None
        if answer.capability_id not in {"financial_fact", "financial_ratio", "cash_flow"}:
            return answer, None
        ticker = str(request.ticker or "").upper()
        document = getattr(self.executor, "_document", None)
        probe = getattr(document, "probe_coverage", None)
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
        concept_id = next(
            (
                obligation.concept_id
                for obligation in initial_plan.obligations
                if obligation.kind == "structured_fact" and obligation.concept_id
            ),
            concept_policy.concept_id if concept_policy is not None else None,
        )
        obligation = Obligation(
            "fallback-document-1",
            "document_fact",
            (ticker,),
            concept_id=concept_id,
            period=self.route_planner.compiler._period(request.text),
            operation="coordinate",
            evidence_requirement="document",
        )
        try:
            coverage = probe(obligation, tenant_key=auth.tenant_key)
        except TypeError:
            coverage = probe(obligation)
        if coverage is False:
            return answer, None
        coverage_state = "exact" if coverage is True else "unknown"
        candidate = CandidateRoute(
            obligation.obligation_id,
            "R2",
            "document_explanation",
            coverage_state,
            0.9 if coverage is True else 0.5,
            f"r1_{answer.state}_document_fallback",
            getattr(document, "corpus_id", None),
        )
        fallback_plan = ExecutionPlan(
            "coverage-first-v2",
            "automatic",
            (obligation,),
            (ExecutionStep("fallback-step-1", obligation.obligation_id, "R2", "document_explanation"),),
            (candidate,),
            confidence=candidate.authority_score,
            corpus_snapshot=getattr(document, "corpus_id", None),
        )
        fallback = self.executor.execute(request, auth, execution_plan=fallback_plan)
        if fallback.state == "out_of_scope":
            return answer, candidate
        if fallback.state == "insufficient":
            fallback = replace(
                fallback,
                text=(
                    f"{fallback.text}\n"
                    "R1 structured cũng không hoàn thành được yêu cầu với dữ liệu hiện có."
                ),
            )
        fallback = replace(
            fallback,
            routing_metadata={
                **fallback.routing_metadata,
                "fallback_from": {
                    "capability_id": answer.capability_id,
                    "state": answer.state,
                    "degradation": answer.degradation,
                },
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
            text_tickers = DeterministicExecutor._extract_tickers(turn.input_text)
            context_reader = getattr(self.repository, "conversation_context", None)
            context = context_reader(turn) if callable(context_reader) else {}
            current_text_tickers = self.entity_resolver.resolve_tickers(turn.input_text)
            # Preserve the legacy contract where a ticker explicitly present
            # in free text is extracted by the executor; inject only a
            # normalized lowercase symbol that the legacy parser would miss.
            legacy_text_tickers = DeterministicExecutor._extract_tickers(turn.input_text)
            document_probe_available = callable(getattr(getattr(self.executor, "_document", None), "probe_coverage", None))
            if payload_ticker:
                normalized_text_ticker = payload_ticker
            elif text_tickers:
                normalized_text_ticker = (
                    legacy_text_tickers[0] if document_probe_available else None
                )
            elif current_text_tickers:
                normalized_text_ticker = current_text_tickers[0]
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
            planner = self.route_planner
            document_probe = getattr(getattr(self.executor, "_document", None), "probe_coverage", None)
            relationship_probe = getattr(getattr(self.executor, "_relationship", None), "probe_coverage", None)
            if callable(document_probe) or callable(relationship_probe):
                def probe(obligation):
                    if not callable(document_probe):
                        return None
                    try:
                        return document_probe(obligation, tenant_key=auth.tenant_key)
                    except TypeError:
                        return document_probe(obligation)
                def graph_probe(obligation):
                    if not callable(relationship_probe):
                        return None
                    try:
                        return relationship_probe(obligation, tenant_key=auth.tenant_key)
                    except TypeError:
                        return relationship_probe(obligation)
                planner = AutomaticRoutePlanner(CoverageResolver(
                    probe if callable(document_probe) else None,
                    getattr(getattr(self.executor, "_document", None), "corpus_id", None),
                    structured_probe=getattr(getattr(self.executor, "_financial", None), "probe_coverage", None),
                    relationship_probe=graph_probe if callable(relationship_probe) else None,
                ))
            route = planner.plan(
                request,
                has_ticker=bool(request.ticker or text_tickers),
            )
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
            answer = validate_answer_obligations(request, answer)
            answer, fallback_candidate = self._document_fallback(
                request,
                auth,
                route,
                answer,
            )
            if fallback_candidate is not None:
                answer = validate_answer_obligations(request, answer)
            if route.execution_plan is not None:
                selected_routes = [step.route_id for step in route.execution_plan.steps]
                reason_codes = [candidate.reason_code for candidate in route.execution_plan.candidates]
                coverage = [candidate.coverage for candidate in route.execution_plan.candidates]
                plan_version = route.execution_plan.version
                confidence = route.execution_plan.confidence
                if fallback_candidate is not None:
                    selected_routes.append(fallback_candidate.route_id)
                    reason_codes.append(fallback_candidate.reason_code)
                    coverage.append(fallback_candidate.coverage)
                    plan_version = "coverage-first-v2"
                    confidence = min(confidence, fallback_candidate.authority_score)
                selected_routes = list(dict.fromkeys(selected_routes))
                answer = replace(
                    answer,
                    routing_metadata={
                        **answer.routing_metadata,
                        "plan_version": plan_version,
                        "selected_routes": selected_routes,
                        "reason_codes": reason_codes,
                        "coverage": coverage,
                        "confidence": confidence,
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
