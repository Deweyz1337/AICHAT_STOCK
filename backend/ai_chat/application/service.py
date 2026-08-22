from __future__ import annotations

from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.failures import ApplicationFailure
from ai_chat.application.ports import TurnRepository
from ai_chat.application.routing import AutomaticRoutePlanner, CoverageResolver, EntityResolver
from ai_chat.application.verification import UnverifiedClaims, bind_verified_claims
from ai_chat.domain.contracts import AuthorizationContext, TurnRequest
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
        self.route_planner = AutomaticRoutePlanner(
            CoverageResolver(
                document_probe=(getattr(document, "probe_coverage", None) if document is not None else None),
                corpus_snapshot=getattr(document, "corpus_id", None) if document is not None else None,
            )
        )

    def admit(self, auth: AuthorizationContext, request: TurnRequest):
        return self.repository.get_or_create(auth, request)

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
            context = {}
            if not payload_ticker and not text_tickers:
                context_reader = getattr(self.repository, "conversation_context", None)
                context = context_reader(turn) if callable(context_reader) else {}
            resolved_tickers = self.entity_resolver.resolve_tickers(turn.input_text, payload_ticker or context.get("ticker"))
            # Preserve the legacy contract where a ticker explicitly present
            # in free text is extracted by the executor; inject only a
            # normalized lowercase symbol that the legacy parser would miss.
            legacy_text_tickers = DeterministicExecutor._extract_tickers(turn.input_text)
            document_probe_available = callable(getattr(getattr(self.executor, "_document", None), "probe_coverage", None))
            normalized_text_ticker = (
                resolved_tickers[0]
                if resolved_tickers and not legacy_text_tickers and not (payload_ticker or context.get("ticker"))
                else (
                    legacy_text_tickers[0]
                    if document_probe_available and legacy_text_tickers and not (payload_ticker or context.get("ticker"))
                    else (payload_ticker or context.get("ticker"))
                )
            )
            request = TurnRequest(
                text=turn.input_text,
                idempotency_key=turn.idempotency_key,
                conversation_id=str(turn.conversation_id),
                capability_id=payload.get("capability_id"),
                ticker=normalized_text_ticker,
                known_as_of=payload.get("known_as_of"),
                locale=payload.get("locale"),
            )
            planner = self.route_planner
            document_probe = getattr(getattr(self.executor, "_document", None), "probe_coverage", None)
            if callable(document_probe):
                def probe(obligation):
                    try:
                        return document_probe(obligation, tenant_key=auth.tenant_key)
                    except TypeError:
                        return document_probe(obligation)
                planner = AutomaticRoutePlanner(CoverageResolver(
                    probe,
                    getattr(getattr(self.executor, "_document", None), "corpus_id", None),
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
            if route.execution_plan is not None:
                answer = replace(
                    answer,
                    routing_metadata={
                        "plan_version": route.execution_plan.version,
                        "selected_routes": [step.route_id for step in route.execution_plan.steps],
                        "reason_codes": [candidate.reason_code for candidate in route.execution_plan.candidates],
                        "coverage": [candidate.coverage for candidate in route.execution_plan.candidates],
                        "confidence": route.execution_plan.confidence,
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
