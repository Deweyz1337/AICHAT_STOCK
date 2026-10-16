from __future__ import annotations

import re
import inspect
from dataclasses import replace
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from ai_chat.domain.contracts import Answer, AuthorizationContext, EvidenceReceipt, TurnRequest, ExecutionPlan, Obligation, is_probe_reason_code
from ai_chat.domain.intent import (
    financial_document_metadata_obligations,
    narrow_metric_obligations,
    resolve_temporal_intent,
)
from ai_chat.application.ports import (
    CorporateActionRepository, DocumentKnowledgeRepository, RelationshipKnowledgeRepository,
    FactorRankingRepository, FactorRepository,
    FinancialRepository, MacroRepository, MarketRepository,
    MarketSnapshotRepository, PerformanceRepository, ProfileRepository,
    ScreenerRepository, ValuationRepository,
)
from ai_chat.application.presenter import format_claim_value
from ai_chat.application.localization import localize_answer
from ai_chat.application.evidence_followup import answer_evidence_followup
from ai_chat.application.education import (
    EducationResolution,
    EducationResolver,
    default_education_resolver,
    has_education_explanation_request,
    looks_like_education_request,
)
from ai_chat.application.structured_handlers import MacroSeriesHandler, MarketSnapshotHandler
from ai_chat.application.extended_handlers import (
    CorporateActionHistoryHandler,
    FactorRankingHandler,
    PerformanceSummaryHandler,
    ProfileComparisonHandler,
    ValuationSnapshotHandler,
)
from ai_chat.application.data_authority import (
    CLAW_FINANCIAL_PERIOD_ONLY,
    FINANCIAL_AUTHORITY_DISCLOSURE_VI,
    LOCAL_R1_PUBLISHED_R2_PROJECTION,
    LOCAL_FINANCIAL_AUTHORITY_DISCLOSURE_VI,
)
from ai_chat.application.routing import (
    automatic_route_planner,
    EntityResolver,
    AutomaticRoutePlanner,
    CoverageResolver,
)


def _coverage_probe(adapter):
    """Prefer a typed bounded probe while accepting legacy bool adapters."""
    if adapter is None:
        return None
    for name in ("probe_coverage_result", "probe_coverage"):
        candidate = getattr(adapter, name, None)
        if callable(candidate):
            return candidate
    return None


# ``\b`` is ASCII-oriented around accented Vietnamese text and can expose
# fragments such as ``NG`` from ``DÒNG``.  Unicode ``\w`` boundaries keep only
# standalone ticker-like tokens while still accepting punctuation around them.
_TICKER_RE = re.compile(r"(?<!\w)([A-Z]{2,5})(?!\w)")

def is_document_explanation_request(text: str, *, has_ticker: bool) -> bool:
    """Return whether the deterministic router would enter the R2 document path."""
    request = TurnRequest(text=text, idempotency_key="routing-probe")
    decision = automatic_route_planner.plan(request, has_ticker=has_ticker)
    return decision.route_id == "R2" and not decision.requires_ticker


class DeterministicExecutor:
    """R1 executor for governed structured facts; no LLM and no agent loop."""

    def __init__(
        self,
        financial_repository: FinancialRepository,
        market_repository: MarketRepository | None = None,
        market_snapshot_repository: MarketSnapshotRepository | None = None,
        macro_repository: MacroRepository | None = None,
        factor_repository: FactorRepository | None = None,
        screener_repository: ScreenerRepository | None = None,
        performance_repository: PerformanceRepository | None = None,
        valuation_repository: ValuationRepository | None = None,
        profile_repository: ProfileRepository | None = None,
        corporate_action_repository: CorporateActionRepository | None = None,
        factor_ranking_repository: FactorRankingRepository | None = None,
        document_repository: DocumentKnowledgeRepository | None = None,
        relationship_repository: RelationshipKnowledgeRepository | None = None,
        education_resolver: EducationResolver | None = None,
    ):
        self._financial = financial_repository
        self._market = market_repository
        self._macro_handler = MacroSeriesHandler(macro_repository)
        self._market_snapshot_handler = MarketSnapshotHandler(market_snapshot_repository)
        self._factor = factor_repository
        self._screener = screener_repository
        self._performance_handler = PerformanceSummaryHandler(performance_repository)
        self._valuation_handler = ValuationSnapshotHandler(valuation_repository)
        self._profile_handler = ProfileComparisonHandler(profile_repository)
        self._corporate_action_handler = CorporateActionHistoryHandler(corporate_action_repository)
        self._factor_ranking_handler = FactorRankingHandler(factor_ranking_repository)
        self._document = document_repository
        self._relationship = relationship_repository
        self._education = education_resolver or default_education_resolver()
        try:
            from django.conf import settings

            g2_test_enabled = bool(getattr(settings, "AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED", False))
        except Exception:
            g2_test_enabled = False
        self._g2_test_enabled = g2_test_enabled
        if g2_test_enabled:
            # The staged snapshot's ticker universe is injected lazily by the
            # factory; do not query an ORM property while an async view builds
            # the service object.
            self._entities = EntityResolver(None, preserve_uncovered=True)
        else:
            universe = getattr(financial_repository, "ticker_universe", None)
            configured_universe = universe if universe is not None else getattr(financial_repository, "_ticker_overrides", {}).keys()
            self._entities = EntityResolver(configured_universe or None)
        document_probe = _coverage_probe(document_repository)
        self._route_planner = AutomaticRoutePlanner(
            CoverageResolver(
                document_probe,
                getattr(document_repository, "corpus_id", None),
                structured_probe=_coverage_probe(financial_repository),
                relationship_probe=_coverage_probe(relationship_repository),
            )
        )

    def _source_tickerless_context(
        self, module_name: str, function_name: str, request: TurnRequest, *, marker: str,
    ):
        """Load optional historical source contracts only for the G2 trial."""
        if (
            not self._g2_test_enabled
            or request is None
            or request.context.get(marker) is not True
        ):
            return None
        try:
            from importlib import import_module

            function = getattr(import_module(module_name), function_name)
            return function(request)
        except Exception:
            return None

    def execute(self, request: TurnRequest, auth: AuthorizationContext, *, execution_plan: ExecutionPlan | None = None) -> Answer:
        locale = request.locale or auth.locale
        if request.context.get("intent_unresolved_entity"):
            return localize_answer(Answer("clarify", "Chưa xác định được mã doanh nghiệp mới. Bạn vui lòng ghi rõ tên doanh nghiệp hoặc mã cổ phiếu.", "financial_fact", degradation="clarify"), locale)
        evidence_followup = answer_evidence_followup(request.text, request.context)
        if evidence_followup is not None:
            return localize_answer(evidence_followup, locale)
        from ai_chat.application.planned_execution import execute_resolved_plan
        answer = execute_resolved_plan(self, request, auth, execution_plan)
        if answer is None:
            answer = self._execute_canonical(request, auth, execution_plan=execution_plan)
        education = self._education.resolve(request.text, locale)
        if (
            answer.capability_id not in {"stable_education", "document_explanation"}
            and answer.state in {"full", "conditional", "partial"}
            and education.topic_ids
            and has_education_explanation_request(request.text)
            and not any(claim.get("output_type") == "education" for claim in answer.claims)
        ):
            answer = self._compose_education(answer, education)
        return localize_answer(answer, locale)

    def _execute_canonical(self, request: TurnRequest, auth: AuthorizationContext, *, execution_plan: ExecutionPlan | None = None, financial_fallback: bool = True, education_fallback: bool = True) -> Answer | None:
        text = str(request.context.get("resolved_query_text") or request.text).strip()
        lowered = text.casefold()
        if request.capability_id == "screener":
            lowered = f"{lowered} screener"
        elif request.capability_id == "market_technical":
            lowered = f"{lowered} technical"
        temporal = resolve_temporal_intent(text, request.known_as_of)
        education_locale = request.locale or auth.locale
        education_resolution = self._education.resolve(text, education_locale)
        # Keep the mature structured parser's uppercase compatibility (it has
        # test/fake universes such as CAP/LPB), while adding safe lowercase
        # resolution from the bounded/injected company universe.
        tickers = list(dict.fromkeys(
            ([str(request.ticker).upper()] if request.ticker else [])
            + self._extract_tickers(text)
            + list(self._entities.normalizer.tickers(text))
        ))
        tickers = [item for item in tickers if item]
        tc02_source_tickerless = self._source_tickerless_context(
            "ai_chat.infrastructure.tc02_bank_branch_chat_adapter", "source_tickerless_context_packet", request,
            marker="g2_tc02_source_tickerless",
        ) is not None
        tc03_source_tickerless = self._source_tickerless_context(
            "ai_chat.infrastructure.tc03_debt_holding_chat_adapter", "source_tickerless_context_profile", request,
            marker="g2_tc03_source_tickerless",
        ) is not None
        tc07_source_tickerless = self._source_tickerless_context(
            "ai_chat.infrastructure.tc07_mml_underwriter_current_chat_contract", "source_tickerless_context_profile", request,
            marker="g2_tc07_source_underwriter",
        ) is not None
        medco_tc04_source_tickerless = self._source_tickerless_context(
            "ai_chat.infrastructure.medco_tc04_guarantee_chat_adapter", "source_tickerless_context_profile", request,
            marker="g2_medco_tc04_source_tickerless",
        ) is not None
        vsh8_source_tickerless = self._source_tickerless_context(
            "ai_chat.infrastructure.vsh8_current_chat_contract", "source_tickerless_context_profile", request,
            marker="g2_vsh8_source_tickerless",
        ) is not None
        tc05_source_tickerless = self._source_tickerless_context(
            "ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract", "source_tickerless_context_profile", request,
            marker="g2_tc05_source_eligible_auto",
        ) is not None
        hpa_tc06_source_tickerless = self._source_tickerless_context(
            "ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract", "source_tickerless_context_profile", request,
            marker="g2_hpa_tc06_source_eligible_auto",
        ) is not None
        sh09_source_tickerless = self._source_tickerless_context(
            "ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter", "source_tickerless_context_profile", request,
            marker="g2_sh09_source_tickerless",
        ) is not None
        if tc02_source_tickerless or tc03_source_tickerless or medco_tc04_source_tickerless or vsh8_source_tickerless or tc05_source_tickerless or sh09_source_tickerless or hpa_tc06_source_tickerless:
            # The exact, server-marked source query has no issuer ticker.
            # Do not reinterpret report text, legal names, or printed issue
            # codes as a global ticker.
            tickers = []
        if request.ticker is None and looks_like_education_request(text) and education_resolution.topic_ids:
            education_tokens = self._education.registry.ticker_tokens(education_resolution.topic_ids)
            tickers = [item for item in tickers if item not in education_tokens]
        ticker = tickers[0] if tickers else None
        route = self._route_planner.plan(request, has_ticker=bool(ticker)) if execution_plan is None else None
        effective_plan = execution_plan or route.execution_plan
        if execution_plan is not None:
            selected = tuple(execution_plan.steps)
            route_id = "R2" if any(step.route_id == "R2" for step in selected) else (selected[0].route_id if selected else "R1")
            requires_ticker = any(step.route_id == "R2" for step in selected) and not ticker and not (tc02_source_tickerless or tc03_source_tickerless or tc07_source_tickerless or medco_tc04_source_tickerless or vsh8_source_tickerless or tc05_source_tickerless or sh09_source_tickerless or hpa_tc06_source_tickerless)
        elif effective_plan is not None:
            selected = tuple(effective_plan.steps)
            route_id = "R2" if any(step.route_id == "R2" for step in selected) else (selected[0].route_id if selected else "R1")
            requires_ticker = any(step.route_id == "R2" for step in selected) and not ticker and not (tc02_source_tickerless or tc03_source_tickerless or tc07_source_tickerless or medco_tc04_source_tickerless or vsh8_source_tickerless or tc05_source_tickerless or sh09_source_tickerless or hpa_tc06_source_tickerless)
        else:
            route_id, requires_ticker = route.route_id, route.requires_ticker
        selected_pairs = {
            (step.obligation_id, step.route_id) for step in (effective_plan.steps if effective_plan else ())
        }
        selected_routes = {step.route_id for step in (effective_plan.steps if effective_plan else ())}
        blocked_document_candidates = tuple(
            candidate for candidate in (effective_plan.candidates if effective_plan else ())
            if candidate.route_id == "R2"
            and candidate.coverage in {"none", "error"}
            and (candidate.obligation_id, candidate.route_id) in selected_pairs
        )
        if blocked_document_candidates and "R3" not in selected_routes:
            candidate = blocked_document_candidates[0]
            reason = str(candidate.reason_code or "")
            if candidate.coverage == "error" and not is_probe_reason_code(reason):
                reason = "coverage_probe_error"
            if not reason:
                reason = "no_eligible_coverage"
            text = (
                "Không thể kiểm tra phạm vi tài liệu do lỗi lập kế hoạch nguồn."
                if reason in {"planning_error", "coverage_probe_error"}
                else "Chưa có bằng chứng tài liệu phù hợp cho yêu cầu này."
            )
            return Answer(
                state="insufficient",
                capability_id="document_explanation",
                text=text,
                degradation=reason,
            )
        if effective_plan is not None and any(step.route_id == "R4" for step in effective_plan.steps):
            return Answer(
                state="out_of_scope",
                capability_id=request.capability_id or "unknown",
                text="Capability nghiên cứu/quan hệ chưa được bật trong runtime này.",
                degradation="capability_clarification",
            )
        if effective_plan is not None and any(step.route_id == "R3" for step in effective_plan.steps):
            relationship_obligation = next(
                (
                    obligation
                    for obligation in effective_plan.obligations
                    if obligation.kind == "relationship"
                ),
                None,
            )
            if ticker is None:
                return Answer(
                    state="clarify",
                    capability_id="relationship_graph",
                    text="Cần mã cổ phiếu cụ thể để truy vấn quan hệ doanh nghiệp.",
                    degradation="clarify",
                )
            if self._relationship is None or relationship_obligation is None:
                relationship_answer = Answer(
                    state="insufficient",
                    capability_id="relationship_graph",
                    text="R3 chưa có graph read-model được bật trong runtime này.",
                    degradation="graph_runtime_disabled",
                )
            else:
                relationship_answer = self._relationship.answer(
                    text,
                    ticker=ticker,
                    auth=auth,
                    obligation=relationship_obligation,
                ) or Answer(
                    state="insufficient",
                    capability_id="relationship_graph",
                    text="Chưa có bằng chứng quan hệ đủ điều kiện trong graph release đang active.",
                    degradation="no_active_graph_evidence",
                )
            if "R2" in selected_routes:
                return self._compose_relationship_document(
                    relationship_answer,
                    self._execute_document(text, ticker, auth),
                )
            return relationship_answer
        if route_id == "R2" and not requires_ticker:
            document_answer = self._execute_document(text, ticker, auth, request=request)
            # The compiler may produce an education obligation alongside the
            # document fact (for example: "ROE là gì và ROE của OCB...").
            # Preserve both obligations and compose them once at the boundary.
            if education_resolution.topic_ids and has_education_explanation_request(text):
                document_answer = self._compose_education(document_answer, education_resolution)
            return document_answer
        if route_id == "R2" and requires_ticker:
            return Answer(
                state="out_of_scope",
                capability_id="document_explanation",
                text="Cần mã cổ phiếu cụ thể để xác định phạm vi tài liệu/BCTC cần tra cứu.",
                degradation="clarify",
            )
        if request.capability_id == "comparison":
            metrics, _unknown = self._financial.resolve_metric_keys(text)
            metrics = narrow_metric_obligations(text, metrics)
            if len(tickers) < 2 or not metrics:
                return Answer(
                    state="out_of_scope",
                    capability_id="comparison",
                    text="Cần ít nhất hai mã cổ phiếu và một chỉ tiêu cụ thể để so sánh.",
                    degradation="clarify",
                )
            return self._execute_comparison(tickers[:4], metrics, temporal.requested_as_of)
        explicit_answer = self._try_explicit_capability(
            request.capability_id,
            text=text,
            ticker=ticker,
            tickers=tickers,
            temporal=temporal,
            auth=auth,
            locale=education_locale,
        )
        if explicit_answer is not None:
            return explicit_answer
        # A pure definition request is fully handled by the curated education
        # registry.  Resolve it before probing market/valuation repositories:
        # those repositories are irrelevant to the answer and a missing
        # optional structured schema can poison PostgreSQL's surrounding test
        # transaction even when the adapter catches the original DB error.
        # Combined definition + company-fact questions retain their ticker and
        # continue through the structured/document handlers below.
        if (
            education_fallback
            and looks_like_education_request(text)
            and education_resolution.topic_ids
            and not ticker
        ):
            return self._education.answer(text, education_locale)
        macro_answer = self._macro_handler.try_execute(text, temporal)
        if macro_answer is not None:
            return macro_answer
        market_snapshot_answer = self._market_snapshot_handler.try_execute(
            text,
            temporal,
            has_ticker=bool(tickers),
        )
        if market_snapshot_answer is not None:
            return market_snapshot_answer
        extended_attempts = (
            lambda: self._performance_handler.try_execute(text, temporal, ticker),
            lambda: self._valuation_handler.try_execute(text, temporal, ticker),
            lambda: self._profile_handler.try_execute(text, tickers),
            lambda: self._corporate_action_handler.try_execute(text, temporal, ticker),
            lambda: self._factor_ranking_handler.try_execute(text, temporal),
        )
        for attempt in extended_attempts:
            answer = attempt()
            if answer is not None:
                return answer
        if education_fallback and looks_like_education_request(text) and (
            not education_resolution.topic_ids or not ticker
        ):
            return self._education.answer(text, education_locale)
        if self._factor is not None and (
            request.capability_id == "factor_ic"
            or "factor ic" in lowered
            or "factor-ic" in lowered
        ):
            payload = self._factor.fetch_summary()
            # A material Factor IC answer needs both numeric IC and IC-IR.  Do
            # not promote a published table row with null metrics to ``full``.
            rows = [
                row for row in (payload.get("rows") or [])
                if row.get("ic_mean") is not None and row.get("ic_ir") is not None
            ]
            if not rows:
                return Answer(
                    state="insufficient",
                    capability_id="factor_ic",
                    text="Chưa có dữ liệu Factor IC đã được publish.",
                    degradation="insufficient_data",
                )
            top = rows[:5]
            lines = ["Factor IC đã publish (tối đa 5 dòng đầu):"]
            for row in top:
                lines.append(f"- {row.get('factor')}: IC {row.get('ic_mean')}, IC-IR {row.get('ic_ir')}, horizon {row.get('horizon')}")
            return Answer(
                state="full",
                capability_id="factor_ic",
                text="\n".join(lines),
                claims=tuple({"factor": row.get("factor"), "ic_mean": row.get("ic_mean"), "ic_ir": row.get("ic_ir"), "horizon": row.get("horizon")} for row in top),
                evidence=(EvidenceReceipt("factor-ic:summary", "structured_factor_ic", "tradingweb_ref.factor_ic_summary", "factor_ic_summary"),),
            )

        if self._screener is not None and any(token in lowered for token in ("screener", "screen stocks", "stock screen", "lọc cổ phiếu", "lọc mã", "sàng lọc", "筛选股票", "篩選股票", "股票筛选", "股票篩選")):
            filters = self._parse_screener_filters(text)
            if not filters:
                return Answer(
                    state="out_of_scope",
                    capability_id="screener",
                    text="Hãy cung cấp ít nhất một tiêu chí allowlist, ví dụ: 'lọc cổ phiếu ROE > 15 và P/E < 12'.",
                    degradation="clarify",
                )
            payload = self._screener.screen({**filters, "limit": 10})
            rows = payload.get("results") or []
            criteria = ", ".join(f"{key}={value}" for key, value in filters.items())
            if not rows:
                return Answer(
                    state="insufficient",
                    capability_id="screener",
                    text=f"Không có mã nào thỏa bộ lọc deterministic ({criteria}) trong universe hiện tại.",
                    degradation="empty_result",
                )
            claims = tuple({key: row.get(key) for key in ("ticker", "pe_ratio", "pb_ratio", "roe", "roa", "market_cap") if key in row} for row in rows[:10])
            return Answer(
                state="full",
                capability_id="screener",
                text=f"Kết quả bộ lọc deterministic ({criteria}); universe và thời điểm dữ liệu theo CLAW: " + ", ".join(str(row.get("ticker")) for row in rows[:10]),
                claims=claims,
                evidence=(EvidenceReceipt("screener:claw:latest", "structured_screener", "claw_chat_screen", criteria),),
            )

        if self._market is not None and ticker and any(token in lowered for token in ("ohlcv", "nến", "giá cổ phiếu", "kỹ thuật", "technical", "stock price", "candlestick", "股价", "股價", "技术", "技術", "k线", "k線")):
            candles = self._market.fetch_candles(ticker, limit=60)
            if not candles:
                return Answer(
                    state="insufficient",
                    capability_id="market_technical",
                    text=f"Chưa có dữ liệu OHLCV đã kiểm chứng cho {ticker}.",
                    degradation="insufficient_data",
                )
            latest = candles[0]
            previous = candles[1] if len(candles) > 1 else None
            close = self._decimal_string(latest.get("close"))
            prev_close = self._decimal_string(previous.get("close")) if previous else None
            change_decimal = ((Decimal(close) - Decimal(prev_close)) / Decimal(prev_close) * Decimal("100")) if close is not None and prev_close not in {None, "0"} else None
            change = self._decimal_string(change_decimal.quantize(Decimal("0.01"))) if change_decimal is not None else None
            trading_date = latest.get("date") or latest.get("trading_date")
            text_answer = f"{ticker}: giá đóng cửa gần nhất {close} ({trading_date})."
            if change is not None:
                text_answer += f" Thay đổi so với phiên trước: {change}%."
            return Answer(
                state="full",
                capability_id="market_technical",
                text=text_answer,
                claims=({"ticker": ticker, "close": close, "trading_date": trading_date, "change_pct": change},),
                evidence=(EvidenceReceipt(f"ohlcv:{ticker}:{trading_date}", "structured_ohlcv", "market_daily.price_history", f"{ticker} OHLCV"),),
            )
        if not financial_fallback:
            return None
        metrics, _unknown = self._financial.resolve_metric_keys(text)
        metrics = narrow_metric_obligations(text, metrics)
        explicit_financial = (
            request.capability_id
            if request.capability_id in {"financial_fact", "financial_ratio", "cash_flow"}
            else None
        )
        document_obligations = financial_document_metadata_obligations(text)
        if tickers and metrics and document_obligations:
            labels = {
                "consolidation_scope": "hợp nhất/riêng lẻ",
                "audit_status": "kiểm toán/soát xét",
                "publication_date": "ngày công bố",
                "revision_history": "lịch sử điều chỉnh",
            }
            requested = ", ".join(labels[item] for item in document_obligations)
            return Answer(
                state="insufficient",
                capability_id="comparison" if len(tickers) >= 2 else self._financial_capability(metrics),
                text=(
                    f"Structured dataset hiện chưa có metadata để xác nhận {requested}. "
                    "Tôi không suy đoán các thuộc tính này từ giá trị số; phần xác minh theo tài liệu "
                    "BCTC sẽ được phục vụ bởi document/RAG sau khi corpus được audit."
                ),
                degradation="document_metadata_unavailable",
            )
        if request.capability_id == "comparison" and (len(tickers) < 2 or not metrics):
            return Answer(
                state="out_of_scope",
                capability_id="comparison",
                text="Cần ít nhất hai mã cổ phiếu và một chỉ tiêu cụ thể để so sánh.",
                degradation="clarify",
            )
        if request.capability_id == "comparison":
            return self._execute_comparison(tickers[:4], metrics, temporal.requested_as_of)
        if len(tickers) >= 2 and metrics:
            return self._execute_comparison(tickers[:4], metrics, temporal.requested_as_of)
        if explicit_financial and not ticker:
            return Answer(
                state="out_of_scope",
                capability_id=explicit_financial,
                text="Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.",
                degradation="missing_entity",
            )
        if explicit_financial and not metrics:
            return Answer(
                state="out_of_scope",
                capability_id=explicit_financial,
                text=(
                    f"Đã nhận diện mã {ticker}, nhưng chưa ánh xạ được chỉ tiêu trong câu hỏi "
                    "vào danh mục dữ liệu structured hiện có."
                ),
                degradation="unknown_metric",
            )
        if not ticker:
            return Answer(
                state="out_of_scope",
                capability_id="financial_fact",
                text="Chưa xác định được mã cổ phiếu. Hãy cung cấp mã niêm yết, ví dụ FPT hoặc HPG.",
                degradation="missing_entity",
            )
        if not metrics:
            return Answer(
                state="out_of_scope",
                capability_id="financial_fact",
                text=(
                    f"Đã nhận diện mã {ticker}, nhưng chưa ánh xạ được chỉ tiêu trong câu hỏi "
                    "vào danh mục dữ liệu structured hiện có."
                ),
                degradation="unknown_metric",
            )

        as_of = temporal.requested_as_of
        fetch_with_context = getattr(self._financial, "fetch_facts_with_context", None)
        if callable(fetch_with_context):
            payload = fetch_with_context(
                ticker,
                metrics,
                as_of,
                query_text=str(request.context.get("resolved_query_text") or request.text),
                knowledge_as_of=request.known_as_of,
            )
        else:
            payload = self._financial.fetch_facts(ticker, metrics, as_of)
        return self._answer_from_financial_payload(ticker, metrics, payload, explicit_financial)

    def _answer_from_financial_payload(
        self, ticker: str, metrics: list[str], payload: dict[str, Any], explicit_financial: str | None = None,
    ) -> Answer:
        """Render the repository result without interpreting the request again."""
        facts = payload.get("facts") or []
        evidence: list[EvidenceReceipt] = []
        claims: list[dict[str, Any]] = []
        for fact in facts:
            fact_period_fallback = bool(
                fact.get(
                    "period_fallback_applied",
                    payload.get("period_resolution", {}).get("fallback_applied"),
                )
            )
            raw_cell_identity = fact.get("cell_id") or "canonical"
            if isinstance(raw_cell_identity, (list, tuple)):
                cell_identity = "derived-" + "-".join(str(item)[:8] for item in raw_cell_identity)
            else:
                cell_identity = str(raw_cell_identity)[:24]
            evidence_id = f"structured:{ticker}:{fact['metric']}:{fact['year']}:{fact['period']}:{cell_identity}"
            scope = fact.get("scope")
            if scope is None and isinstance(fact.get("consolidated"), bool):
                scope = "consolidated" if fact["consolidated"] else "separate"
            if scope:
                evidence_id += f":{scope}"
            is_local_projection = fact.get("source_authority") in {
                "published_r2_typed_cell_projection",
                "calculated_from_published_r2_typed_cells",
            }
            authority = (
                LOCAL_R1_PUBLISHED_R2_PROJECTION
                if is_local_projection
                else CLAW_FINANCIAL_PERIOD_ONLY
            )
            evidence.append(EvidenceReceipt(
                evidence_id=evidence_id,
                source_type="structured_financial",
                source_ref=str(fact.get("source") or "equity_core"),
                claim_scope=f"{ticker} {fact['metric']} {fact['period']} {fact['year']}",
                metadata={
                    "ticker": ticker,
                    "period": fact.get("period"),
                    "year": fact.get("year"),
                    "unit": fact.get("unit"),
                    "field_code": fact.get("field_code"),
                    "metric": fact.get("metric"),
                    "statement_type": fact.get("statement_type"),
                    "source_authority": fact.get("source_authority"),
                    "claim_type": fact.get("claim_type", "direct"),
                    "formula": fact.get("formula"),
                    "operands": fact.get("operands"),
                    "document_version_id": fact.get("document_version_id"),
                    "chunk_id": fact.get("chunk_id"),
                    "cell_id": fact.get("cell_id"),
                    "source_locator": fact.get("source_locator"),
                    "page_start": fact.get("page_start"),
                    "page_end": fact.get("page_end"),
                    "consolidated": fact.get("consolidated"),
                    "report_type": fact.get("report_type"),
                    "projection_version": fact.get("projection_version"),
                    "scope": scope,
                    "period_end": fact.get("period_end"),
                    "period_kind": fact.get("period_kind"),
                    "official_published_at": fact.get("official_published_at"),
                    "operand_sources": fact.get("operand_sources"),
                    "period_fallback_applied": fact_period_fallback,
                    **authority.evidence_metadata(),
                },
            ))
            claims.append({
                "ticker": ticker,
                "metric": fact["metric"],
                "label": fact["label"],
                "value": self._decimal_string(fact["value"]),
                "unit": fact.get("unit"),
                "period": fact.get("period"),
                "year": fact.get("year"),
                "claim_type": fact.get("claim_type", "direct"),
                "formula": fact.get("formula"),
                "operands": fact.get("operands"),
                "scope": scope,
                "period_end": fact.get("period_end"),
                "period_kind": fact.get("period_kind"),
                "period_fallback_applied": fact_period_fallback,
                "evidence_ids": [evidence_id],
            })

        if not facts:
            return Answer(
                state="insufficient",
                capability_id=explicit_financial or self._financial_capability(metrics),
                text=f"Chưa có dữ liệu structured đã được kiểm chứng cho {ticker} và các chỉ tiêu được hỏi.",
                degradation=payload.get("degradation") or "insufficient_data",
            )

        lines = [f"Dữ liệu structured gần nhất của {ticker}:"]
        for claim in claims:
            derived = " (tính từ số liệu đã kiểm chứng)" if claim.get("claim_type") == "derived" else ""
            lines.append(f"- {claim['label']}: {format_claim_value(claim['value'], claim.get('unit'))} ({claim['period']} {claim['year']}){derived}")
            if claim.get("formula"):
                lines.append(f"  Công thức: {claim['formula']}.")
        if payload.get("period_resolution", {}).get("fallback_applied"):
            lines.append("Lưu ý: một hoặc nhiều chỉ tiêu được lấy từ kỳ gần nhất không vượt quá kỳ yêu cầu; không coi đây là dữ liệu của kỳ chưa công bố.")
        local_projection = any(
            fact.get("source_authority") in {
                "published_r2_typed_cell_projection",
                "calculated_from_published_r2_typed_cells",
            }
            for fact in facts
        )
        lines.append(
            LOCAL_FINANCIAL_AUTHORITY_DISCLOSURE_VI
            if local_projection
            else FINANCIAL_AUTHORITY_DISCLOSURE_VI
        )
        detected_capability = self._financial_capability(metrics)
        if explicit_financial and explicit_financial != detected_capability:
            return Answer(
                state="out_of_scope",
                capability_id=explicit_financial,
                text="Chỉ tiêu trong câu hỏi không phù hợp với capability đã chọn.",
                degradation="capability_mismatch",
            )
        capability_id = explicit_financial or detected_capability
        structured_answer = Answer(
            # Missing requested metrics are an incomplete result. Reserve
            # ``conditional`` for a source that explicitly proves a condition.
            state="full" if not payload.get("missing_metrics") else "partial",
            capability_id=capability_id,
            text="\n".join(lines),
            claims=tuple(claims),
            evidence=tuple(evidence),
            degradation="partial" if payload.get("missing_metrics") else None,
        )
        return structured_answer

    def _try_explicit_capability(
        self,
        capability_id: str | None,
        *,
        text: str,
        ticker: str | None,
        tickers: list[str],
        temporal,
        auth: AuthorizationContext,
        locale: str,
    ) -> Answer | None:
        """Dispatch an explicitly selected capability without reclassifying it.

        The handler still validates and compiles the parameters contained in
        the text/context.  Returning ``None`` delegates financial-core
        capabilities to the bounded financial compiler below.
        """
        if capability_id is None:
            return None
        if capability_id == "document_explanation":
            return self._execute_document(text, ticker, auth)
        if capability_id == "stable_education":
            if not looks_like_education_request(text) or tickers:
                return self._education.capability_mismatch_answer(locale)
            return self._education.answer(text, locale)
        if capability_id == "macro_series":
            return self._macro_handler.try_execute(text, temporal, forced=True)
        if capability_id == "market_snapshot":
            return self._market_snapshot_handler.try_execute(
                text,
                temporal,
                has_ticker=bool(tickers),
                forced=True,
            )
        if capability_id == "factor_ic":
            return self._execute_factor_ic()
        if capability_id == "screener":
            return self._execute_screener(text)
        if capability_id == "market_technical":
            return self._execute_market_technical(text, ticker)
        if capability_id == "financial_performance_summary":
            return self._performance_handler.try_execute(text, temporal, ticker, forced=True)
        if capability_id == "valuation_snapshot":
            return self._valuation_handler.try_execute(text, temporal, ticker, forced=True)
        if capability_id == "company_profile_comparison":
            return self._profile_handler.try_execute(text, tickers, forced=True)
        if capability_id == "corporate_action_history":
            return self._corporate_action_handler.try_execute(text, temporal, ticker, forced=True)
        if capability_id == "factor_ranking":
            return self._factor_ranking_handler.try_execute(text, temporal, forced=True)
        return None

    def _compose_education(self, structured: Answer, resolution: EducationResolution) -> Answer:
        structured = localize_answer(structured, resolution.locale)
        education = self._education.to_answer(resolution)
        claims = list(structured.claims)
        seen_claims = {repr(claim) for claim in claims}
        for claim in education.claims:
            key = repr(claim)
            if key not in seen_claims:
                seen_claims.add(key)
                claims.append(claim)
        evidence = list(structured.evidence)
        seen_evidence = {receipt.evidence_id for receipt in evidence}
        for receipt in education.evidence:
            if receipt.evidence_id not in seen_evidence:
                seen_evidence.add(receipt.evidence_id)
                evidence.append(receipt)
        return Answer(
            state=structured.state,
            capability_id=structured.capability_id,
            text=f"{resolution.text}\n\n{structured.text}",
            claims=tuple(claims),
            evidence=tuple(evidence),
            degradation=structured.degradation,
        )

    def _execute_factor_ic(self) -> Answer:
        if self._factor is None:
            return Answer(
                state="out_of_scope",
                capability_id="factor_ic",
                text="Capability Factor IC chưa được bật trong môi trường này.",
                degradation="capability_clarification",
            )
        payload = self._factor.fetch_summary()
        rows = [
            row for row in (payload.get("rows") or [])
            if row.get("ic_mean") is not None and row.get("ic_ir") is not None
        ]
        if not rows:
            return Answer(
                state="insufficient",
                capability_id="factor_ic",
                text="Chưa có dữ liệu Factor IC đã được publish.",
                degradation="insufficient_data",
            )
        top = rows[:5]
        lines = ["Factor IC đã publish (tối đa 5 dòng đầu):"]
        for row in top:
            lines.append(
                f"- {row.get('factor')}: IC {row.get('ic_mean')}, IC-IR {row.get('ic_ir')}, horizon {row.get('horizon')}"
            )
        return Answer(
            state="full",
            capability_id="factor_ic",
            text="\n".join(lines),
            claims=tuple(
                {
                    "factor": row.get("factor"),
                    "ic_mean": row.get("ic_mean"),
                    "ic_ir": row.get("ic_ir"),
                    "horizon": row.get("horizon"),
                }
                for row in top
            ),
            evidence=(
                EvidenceReceipt(
                    "factor-ic:summary",
                    "structured_factor_ic",
                    "tradingweb_ref.factor_ic_summary",
                    "factor_ic_summary",
                ),
            ),
        )

    def _execute_screener(self, text: str) -> Answer:
        if self._screener is None:
            return Answer(
                state="out_of_scope",
                capability_id="screener",
                text="Capability screener chưa được bật trong môi trường này.",
                degradation="capability_clarification",
            )
        filters = self._parse_screener_filters(text)
        if not filters:
            return Answer(
                state="out_of_scope",
                capability_id="screener",
                text="Hãy cung cấp ít nhất một tiêu chí allowlist, ví dụ: 'lọc cổ phiếu ROE > 15 và P/E < 12'.",
                degradation="clarify",
            )
        payload = self._screener.screen({**filters, "limit": 10})
        rows = payload.get("results") or []
        criteria = ", ".join(f"{key}={value}" for key, value in filters.items())
        if not rows:
            return Answer(
                state="insufficient",
                capability_id="screener",
                text=f"Không có mã nào thỏa bộ lọc deterministic ({criteria}) trong universe hiện tại.",
                degradation="empty_result",
            )
        claims = tuple(
            {
                key: row.get(key)
                for key in ("ticker", "pe_ratio", "pb_ratio", "roe", "roa", "market_cap")
                if key in row
            }
            for row in rows[:10]
        )
        return Answer(
            state="full",
            capability_id="screener",
            text=(
                f"Kết quả bộ lọc deterministic ({criteria}); universe và thời điểm dữ liệu theo CLAW: "
                + ", ".join(str(row.get("ticker")) for row in rows[:10])
            ),
            claims=claims,
            evidence=(EvidenceReceipt("screener:claw:latest", "structured_screener", "claw_chat_screen", criteria),),
        )

    def _execute_market_technical(self, text: str, ticker: str | None) -> Answer:
        if not ticker:
            return Answer(
                state="out_of_scope",
                capability_id="market_technical",
                text="Cần mã cổ phiếu để tra dữ liệu kỹ thuật OHLCV.",
                degradation="clarify",
            )
        if self._market is None:
            return Answer(
                state="out_of_scope",
                capability_id="market_technical",
                text="Capability dữ liệu kỹ thuật chưa được bật trong môi trường này.",
                degradation="capability_clarification",
            )
        candles = self._market.fetch_candles(ticker, limit=60)
        if not candles:
            return Answer(
                state="insufficient",
                capability_id="market_technical",
                text=f"Chưa có dữ liệu OHLCV đã kiểm chứng cho {ticker}.",
                degradation="insufficient_data",
            )
        latest = candles[0]
        previous = candles[1] if len(candles) > 1 else None
        close = self._decimal_string(latest.get("close"))
        prev_close = self._decimal_string(previous.get("close")) if previous else None
        change_decimal = (
            ((Decimal(close) - Decimal(prev_close)) / Decimal(prev_close) * Decimal("100"))
            if close is not None and prev_close not in {None, "0"}
            else None
        )
        change = self._decimal_string(change_decimal.quantize(Decimal("0.01"))) if change_decimal is not None else None
        trading_date = latest.get("date") or latest.get("trading_date")
        text_answer = f"{ticker}: giá đóng cửa gần nhất {close} ({trading_date})."
        if change is not None:
            text_answer += f" Thay đổi so với phiên trước: {change}%."
        return Answer(
            state="full",
            capability_id="market_technical",
            text=text_answer,
            claims=({"ticker": ticker, "close": close, "trading_date": trading_date, "change_pct": change},),
            evidence=(EvidenceReceipt(f"ohlcv:{ticker}:{trading_date}", "structured_ohlcv", "market_daily.price_history", f"{ticker} OHLCV"),),
        )

    def _execute_document(
        self,
        text: str,
        ticker: str | None,
        auth: AuthorizationContext,
        obligation: Obligation | None = None,
        request: TurnRequest | None = None,
    ) -> Answer:
        if not ticker:
            tickerless_packet = None
            if self._g2_test_enabled and request is not None:
                scoped_contracts = (
                    ("ai_chat.infrastructure.tc02_bank_branch_chat_adapter", "source_tickerless_context_packet", "g2_tc02_source_tickerless"),
                    ("ai_chat.infrastructure.tc03_debt_holding_chat_adapter", "source_tickerless_context_profile", "g2_tc03_source_tickerless"),
                    ("ai_chat.infrastructure.tc07_mml_underwriter_current_chat_contract", "source_tickerless_context_profile", "g2_tc07_source_underwriter"),
                    ("ai_chat.infrastructure.tc08_distribution_agency_chat_adapter", "source_tickerless_context_profile", "g2_tc08_source_tickerless"),
                    ("ai_chat.infrastructure.medco_tc04_guarantee_chat_adapter", "source_tickerless_context_profile", "g2_medco_tc04_source_tickerless"),
                    ("ai_chat.infrastructure.vsh8_current_chat_contract", "source_tickerless_context_profile", "g2_vsh8_source_tickerless"),
                    ("ai_chat.infrastructure.tc05_msn_arrangers_chat_product_contract", "source_tickerless_context_profile", "g2_tc05_source_eligible_auto"),
                    ("ai_chat.infrastructure.sh09_hcs_acquisition_chat_adapter", "source_tickerless_context_profile", "g2_sh09_source_tickerless"),
                    ("ai_chat.infrastructure.hpa_tc06_ipo_adviser_chat_product_contract", "source_tickerless_context_profile", "g2_hpa_tc06_source_eligible_auto"),
                )
                for module_name, function_name, marker in scoped_contracts:
                    tickerless_packet = self._source_tickerless_context(
                        module_name, function_name, request, marker=marker,
                    )
                    if tickerless_packet is not None:
                        break
            if tickerless_packet is None:
                return Answer(
                    state="out_of_scope",
                    capability_id="document_explanation",
                    text="Cần mã cổ phiếu để tra cứu tài liệu tài chính.",
                    degradation="clarify",
                )
        if self._document is None:
            return Answer(
                state="out_of_scope",
                capability_id="document_explanation",
                text="Capability tài liệu tài chính chưa được bật.",
                degradation="capability_clarification",
            )
        parameters = inspect.signature(self._document.answer).parameters
        supports_obligation = "obligation" in parameters or any(
            parameter.kind == inspect.Parameter.VAR_KEYWORD for parameter in parameters.values()
        )
        if obligation is not None and not supports_obligation and obligation.requirements is not None:
            requirements = obligation.requirements
            if requirements.knowledge_as_of or requirements.requested_scope or len(requirements.requested_periods) > 1:
                return Answer(
                    "insufficient", "Nguồn tài liệu chưa hỗ trợ đầy đủ điều kiện truy xuất của yêu cầu này.",
                    "document_explanation", degradation="retrieval_contract_unsupported",
                )
        parameters = {"ticker": ticker or "", "auth": auth}
        if supports_obligation:
            parameters["obligation"] = obligation
        answer = self._document.answer(text, **parameters)
        if answer is not None:
            return answer
        return Answer(
            state="insufficient",
            capability_id="document_explanation",
            text="Chưa tìm thấy bằng chứng phù hợp trong tài liệu đã lập chỉ mục.",
            degradation="insufficient_data",
        )

    @staticmethod
    def _compose_relationship_document(graph: Answer, document: Answer) -> Answer:
        useful_states = {"full", "conditional", "partial"}
        graph_useful = graph.state in useful_states and bool(graph.evidence)
        document_useful = document.state in useful_states and bool(document.evidence)
        if not graph_useful and not document_useful:
            return Answer(
                state="insufficient",
                capability_id="relationship_graph",
                text=f"R3: {graph.text}\n\nR2: {document.text}",
                degradation="relationship_document_fusion_insufficient",
                routing_metadata={
                    "operation": "relationship_document_fusion",
                    "component_states": {"R3": graph.state, "R2": document.state},
                },
            )
        evidence: dict[str, EvidenceReceipt] = {}
        for receipt in (*graph.evidence, *document.evidence):
            evidence.setdefault(receipt.evidence_id, receipt)
        claims: list[dict[str, Any]] = []
        seen_claims: set[str] = set()
        for claim in (*graph.claims, *document.claims):
            key = repr(claim)
            if key not in seen_claims:
                seen_claims.add(key)
                claims.append(claim)
        complete = graph_useful and document_useful and graph.state in {"full", "conditional"} and document.state in {"full", "conditional"}
        sections = []
        if graph_useful:
            sections.append(f"Quan hệ R3:\n{graph.text}")
        if document_useful:
            sections.append(f"Bằng chứng thuyết minh R2:\n{document.text}")
        if not graph_useful:
            sections.append(f"Giới hạn R3: {graph.text}")
        if not document_useful:
            sections.append(f"Giới hạn R2: {document.text}")
        return Answer(
            state="full" if complete else "partial",
            capability_id="relationship_graph",
            text="\n\n".join(sections),
            claims=tuple(claims),
            evidence=tuple(evidence.values()),
            degradation=None if complete else "relationship_document_fusion_partial",
            routing_metadata={
                "operation": "relationship_document_fusion",
                "complete": complete,
                "component_states": {"R3": graph.state, "R2": document.state},
            },
        )

    @staticmethod
    def _extract_ticker(text: str) -> str | None:
        matches = DeterministicExecutor._extract_tickers(text)
        return matches[0] if matches else None

    @staticmethod
    def _extract_tickers(text: str) -> list[str]:
        # Preserve user casing. Uppercasing the whole Vietnamese sentence turns
        # ordinary words (KINH, DOANH, MUA...) into ticker-shaped tokens. UI
        # flows that know a lowercase ticker should pass ``TurnRequest.ticker``;
        # free text accepts explicit uppercase exchange symbols only.
        entity_text = re.sub(r"\b(?:quý|quy|quarter|q)\s*(?:IV|III|II|I|[1-4])\b", " ", text, flags=re.IGNORECASE)
        matches = _TICKER_RE.findall(entity_text)
        stopwords = {
            "ROE", "ROA", "EPS", "PBR", "PE", "PB", "NIM", "CIR", "NPL", "OHLCV", "RSI", "MACD", "SMA", "EMA",
            "VN", "Q", "FY", "BCTC", "LNST", "LNTT", "CFO", "CFI", "CFF",
            "SO", "SANH", "CUA", "VA", "VOI", "GIA", "LOC", "CO", "PHIEU", "QUY", "NAM",
            "DONG", "TIEN", "KINH", "DOANH", "BA", "SAO", "MUA", "TANG", "CHUA", "CHAC", "DANG", "HON", "TAI", "KHI",
        }
        return list(dict.fromkeys(item for item in matches if item not in stopwords))[:4]

    @staticmethod
    def _financial_capability(metrics: list[str]) -> str:
        if any(item.endswith("cash_flow") or item.startswith("change_") for item in metrics):
            return "cash_flow"
        ratio_metrics = {"pe", "pb", "roe", "roa", "gross_margin", "net_margin", "nim", "cost_to_income", "npl_ratio", "coverage_ratio"}
        if metrics and all(item in ratio_metrics for item in metrics):
            return "financial_ratio"
        return "financial_fact"

    @staticmethod
    def _parse_screener_filters(text: str) -> dict[str, str]:
        folded = text.upper().replace(" ", "").replace(",", ".")
        for phrase, operator in (
            ("KHÔNGQUÁ", "<="), ("KHONGQUA", "<="),
            ("THẤPHƠN", "<"), ("THAPHON", "<"),
            ("CAOHƠN", ">"), ("CAOHON", ">"),
        ):
            folded = folded.replace(phrase, operator)
        filters: dict[str, str] = {}
        patterns = {
            "roe": ("roe_min", "roe_max"),
            "roa": ("roa_min", "roa_max"),
            "p/e": ("pe_ratio_min", "pe_ratio_max"),
            "pe": ("pe_ratio_min", "pe_ratio_max"),
            "p/b": ("pb_ratio_min", "pb_ratio_max"),
            "pb": ("pb_ratio_min", "pb_ratio_max"),
        }
        for label, (minimum, maximum) in patterns.items():
            escaped = re.escape(label.upper().replace(" ", ""))
            for operator, value in re.findall(rf"{escaped}(>=|<=|>|<)(-?\d+(?:\.\d+)?)", folded):
                filters[minimum if operator in {">", ">="} else maximum] = value
        return filters

    def _execute_comparison(self, tickers: list[str], metrics: list[str], as_of: str) -> Answer:
        rows: list[dict[str, Any]] = []
        evidence: list[EvidenceReceipt] = []
        missing: list[str] = []
        for ticker in tickers:
            payload = self._financial.fetch_facts(ticker, metrics, as_of)
            facts = payload.get("facts") or []
            if not facts:
                missing.append(ticker)
                continue
            for fact in facts:
                rows.append({"ticker": ticker, "metric": fact.get("metric"), "label": fact.get("label"), "value": self._decimal_string(fact.get("value")), "unit": fact.get("unit"), "period": fact.get("period"), "year": fact.get("year")})
                evidence.append(EvidenceReceipt(
                    f"structured:{ticker}:{fact.get('metric')}:{fact.get('year')}:{fact.get('period')}",
                    "structured_financial",
                    str(fact.get("source") or "equity_core"),
                    f"{ticker} {fact.get('metric')} {fact.get('period')} {fact.get('year')}",
                    CLAW_FINANCIAL_PERIOD_ONLY.evidence_metadata(),
                ))
        if not rows:
            return Answer(state="insufficient", capability_id="comparison", text="Không có dữ liệu structured để so sánh các mã được yêu cầu.", degradation="insufficient_data")
        lines = ["So sánh deterministic theo đúng kỳ thực tế của từng dữ liệu:"]
        for row in rows:
            lines.append(f"- {row['ticker']} — {row['label']}: {format_claim_value(row['value'], row.get('unit'))} ({row['period']} {row['year']})")
        if missing:
            lines.append("Thiếu dữ liệu cho: " + ", ".join(missing))
        lines.append(FINANCIAL_AUTHORITY_DISCLOSURE_VI)
        return Answer(
            # A missing comparison member leaves a partial set, not a
            # conditional conclusion.
            state="partial" if missing else "full",
            capability_id="comparison",
            text="\n".join(lines),
            claims=tuple(rows),
            evidence=tuple(evidence),
            degradation="partial" if missing else None,
        )

    @staticmethod
    def _decimal_string(value: Any) -> str | None:
        if value is None or isinstance(value, bool):
            return None
        try:
            number = Decimal(str(value))
        except (InvalidOperation, ValueError):
            return None
        if not number.is_finite():
            return None
        normalized = format(number, "f")
        if "." in normalized:
            normalized = normalized.rstrip("0").rstrip(".")
        return normalized or "0"
