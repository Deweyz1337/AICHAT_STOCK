#!/usr/bin/env python3
"""Broad local R1 evaluator for the v2 Chat contract.

The evaluator intentionally does not require VPS, Nginx, Redis or a provider.
It boots the Django v2 surface on an in-memory SQLite database and injects
bounded deterministic fixture repositories. This makes the broad golden
matrix suitable for every GitHub Actions run; real-data tunnel smoke remains a
separate optional check.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.test_sqlite_settings")

import django

django.setup()

from asgiref.sync import async_to_sync
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, override_settings

from ai_chat.application.executor import DeterministicExecutor
from ai_chat.application.service import ChatApplicationService
from ai_chat.domain.contracts import AuthorizationContext, TurnRequest
from ai_chat.infrastructure.repository import ChatTurnRepository
from ai_chat.models import ChatConversation, ChatEvent, ChatTurn, ChatUsageLedger
import ai_chat.views as chat_views


OUTPUT_DIR = ROOT / "output" / "ai_chat_eval"


@dataclass
class FixtureState:
    missing_tickers: set[str]
    missing_candles: set[str]
    empty_screen: bool = False
    null_factor_metrics: bool = False


class FixtureFinancialRepository:
    # The production resolver gets its symbols from the financial port. Keep
    # the fixture's explicit test universe equally authoritative.
    ticker_universe = {"ACB", "FPT", "HPG", "MBB", "SSI", "TCB", "VCB", "VNM", "XXX", "ZZZ"}
    values: dict[str, tuple[str, str, str, str]] = {
        "roe": ("ROE", "15.2", "%" , "ratio"),
        "roa": ("ROA", "2.1", "%", "ratio"),
        "pe": ("P/E", "7.4", "x", "ratio"),
        "pb": ("P/B", "1.3", "x", "ratio"),
        "gross_margin": ("Biên lợi nhuận gộp", "24.5", "%", "ratio"),
        "nim": ("Biên lãi ròng (NIM)", "3.8", "%", "ratio"),
        "cost_to_income": ("Tỷ lệ chi phí/thu nhập (CIR)", "31.2", "%", "ratio"),
        "npl_ratio": ("Tỷ lệ nợ xấu", "1.1", "%", "ratio"),
        "coverage_ratio": ("Tỷ lệ bao phủ nợ xấu", "182.0", "%", "ratio"),
        "operating_revenue": ("Doanh thu hoạt động", "4500000000000", "VND", "statement"),
        "net_income_after_tax": ("Lợi nhuận sau thuế", "1200000000000", "VND", "statement"),
        "net_interest_income": ("Thu nhập lãi thuần", "3800000000000", "VND", "statement"),
        "customer_loans": ("Dư nợ khách hàng", "540000000000000", "VND", "statement"),
        "customer_deposits": ("Tiền gửi khách hàng", "510000000000000", "VND", "statement"),
        "operating_cash_flow": ("Dòng tiền từ hoạt động kinh doanh", "-21438814000000", "VND", "cash_flow"),
        "investing_cash_flow": ("Dòng tiền đầu tư", "-300000000000", "VND", "cash_flow"),
        "financing_cash_flow": ("Dòng tiền tài chính", "100000000000", "VND", "cash_flow"),
    }

    def __init__(self, state: FixtureState):
        self.state = state

    def resolve_metric_keys(self, text: str) -> tuple[list[str], list[str]]:
        folded = text.casefold()
        keys: list[str] = []
        if re.search(r"\broe\b", folded):
            keys.append("roe")
        if re.search(r"\broa\b", folded):
            keys.append("roa")
        if "p/e" in folded or re.search(r"\bpe\b", folded):
            keys.append("pe")
        if "p/b" in folded or re.search(r"\bpb\b", folded):
            keys.append("pb")
        if "biên lợi nhuận gộp" in folded:
            keys.append("gross_margin")
        if re.search(r"\bnim\b", folded):
            keys.append("nim")
        if re.search(r"\bcir\b", folded) or "chi phí/thu nhập" in folded:
            keys.append("cost_to_income")
        if "nợ xấu" in folded:
            keys.append("npl_ratio")
        if "bao phủ nợ xấu" in folded:
            keys.append("coverage_ratio")
        if "doanh thu hoạt động" in folded:
            keys.append("operating_revenue")
        if "lnst" in folded or "lợi nhuận sau thuế" in folded:
            keys.append("net_income_after_tax")
        if "thu nhập lãi thuần" in folded:
            keys.append("net_interest_income")
        if "dư nợ khách hàng" in folded:
            keys.append("customer_loans")
        if "tiền gửi khách hàng" in folded:
            keys.append("customer_deposits")
        if "chất lượng sinh lời" in folded or "khả năng sinh lời" in folded:
            keys.extend(["roe", "roa"])
        if "định giá" in folded:
            keys.extend(["pe", "pb"])
        if "dòng tiền" in folded or "cash flow" in folded:
            keys.append("operating_cash_flow")
            if "ba dòng" in folded or "3 dòng" in folded:
                keys.extend(["investing_cash_flow", "financing_cash_flow"])
        return list(dict.fromkeys(keys)), []

    def fetch_facts(self, ticker: str, metric_keys: list[str], as_of: str, *, knowledge_as_of=None, scope=None, period_kind=None) -> dict[str, Any]:
        if ticker in self.state.missing_tickers:
            return {"facts": [], "missing_metrics": metric_keys, "period_resolution": {"fallback_applied": False}}
        if as_of <= "2024-06-30":
            fact_year, fact_period, fallback = 2023, "Q4", True
        elif as_of <= "2025-03-31":
            fact_year, fact_period, fallback = 2024, "Q4", False
        else:
            fact_year, fact_period, fallback = 2025, "Q4", False
        facts = []
        for metric in metric_keys:
            label, value, unit, _source = self.values[metric]
            facts.append({
                "metric": metric,
                "label": label,
                "value": value,
                "unit": unit,
                "year": fact_year,
                "period": fact_period,
                "source": "fixture.structured",
                "scope": scope or "consolidated",
                "period_kind": period_kind or "annual",
                "official_published_at": f"{fact_year + 1}-02-01",
            })
        return {
            "facts": facts,
            "missing_metrics": [],
            "period_resolution": {
                "fallback_applied": fallback,
                "policy": "latest_available_on_or_before_requested_period",
            },
        }


class FixtureMarketRepository:
    def __init__(self, state: FixtureState):
        self.state = state

    def fetch_candles(self, ticker: str, limit: int = 60) -> list[dict[str, Any]]:
        if ticker in self.state.missing_candles:
            return []
        return [{"date": "2026-07-17", "close": "23.55"}, {"date": "2026-07-16", "close": "23.75"}]


class FixtureFactorRepository:
    def __init__(self, state: FixtureState):
        self.state = state

    def fetch_summary(self, horizon=None, family=None) -> dict[str, Any]:
        if self.state.null_factor_metrics:
            return {"rows": [{"factor": "fixture-null", "ic_mean": None, "ic_ir": None, "horizon": 20}]}
        return {"rows": [{"factor": "value", "ic_mean": 0.08, "ic_ir": 0.7, "horizon": 20}]}


class FixtureScreenerRepository:
    def __init__(self, state: FixtureState):
        self.state = state

    def screen(self, filters: dict[str, Any]) -> dict[str, Any]:
        if self.state.empty_screen:
            return {"results": [], "count": 0, "source": "fixture.screen"}
        return {
            "results": [
                {"ticker": "FPT", "pe_ratio": 11.0, "pb_ratio": 1.8, "roe": 18.1, "roa": 8.2, "market_cap": 1000000000},
                {"ticker": "HPG", "pe_ratio": 8.5, "pb_ratio": 1.2, "roe": 16.0, "roa": 6.1, "market_cap": 900000000},
            ],
            "count": 2,
            "source": "fixture.screen",
        }


class FixturePerformanceRepository:
    def __init__(self, state: FixtureState):
        self.financial = FixtureFinancialRepository(state)

    def fetch_summary(self, ticker: str, as_of: str) -> dict[str, Any]:
        return self.financial.fetch_facts(ticker, ["operating_revenue", "net_income_after_tax", "operating_cash_flow"], as_of)


class FixtureValuationRepository:
    def fetch_snapshot(self, ticker: str, as_of: str) -> dict[str, Any]:
        return {"ok": True, "trading_date": "2026-07-17", "values": {"pe_ttm": "11.2", "pb": "1.8", "market_cap": "190000000000000"}, "source": "fixture.valuation"}


class FixtureProfileRepository:
    def fetch_profile(self, ticker: str) -> dict[str, Any]:
        return {"symbol": ticker, "organ_name": f"Doanh nghiệp {ticker}", "com_type": "CTCP", "icb_name_path": "ICB > Fixture", "updated_at": "2026-07-01", "source": "fixture.profile"}


class FixtureCorporateActionRepository:
    def fetch_history(self, ticker: str, as_of: str, limit: int = 20) -> dict[str, Any]:
        return {"rows": [{"action_id": "fixture-1", "action_type": "cash_dividend", "event_title": "Cổ tức tiền mặt", "exright_date": "2026-06-01", "source": "fixture.actions", "parse_status": "parsed"}]}


class FixtureFactorRankingRepository:
    def fetch_ranking(self, as_of: str, limit: int = 10) -> dict[str, Any]:
        return {"trading_date": "2026-07-17", "rows": [{"symbol": "FPT", "rank": 1, "ic_score": "0.8", "quintile": 5, "top_factors": ["quality"]}], "universe_size": 100, "eval_horizon": 20, "source": "fixture.factor_rank"}


class FailingFinancialRepository(FixtureFinancialRepository):
    def fetch_facts(self, ticker: str, metric_keys: list[str], as_of: str, **constraints) -> dict[str, Any]:
        raise RuntimeError("fixture_repository_failure")


def make_service(state: FixtureState) -> ChatApplicationService:
    return ChatApplicationService(
        ChatTurnRepository(),
        DeterministicExecutor(
            FixtureFinancialRepository(state),
            market_repository=FixtureMarketRepository(state),
            factor_repository=FixtureFactorRepository(state),
            screener_repository=FixtureScreenerRepository(state),
            performance_repository=FixturePerformanceRepository(state),
            valuation_repository=FixtureValuationRepository(),
            profile_repository=FixtureProfileRepository(),
            corporate_action_repository=FixtureCorporateActionRepository(),
            factor_ranking_repository=FixtureFactorRankingRepository(),
        ),
    )


async def _collect_async(stream):
    return b"".join([chunk async for chunk in stream])


def collect_stream(response) -> bytes:
    content = response.streaming_content
    if hasattr(content, "__aiter__"):
        return async_to_sync(_collect_async)(content)
    return b"".join(content)


def parse_sse(raw: bytes) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    event: dict[str, Any] = {}
    data: list[str] = []
    for line in raw.decode("utf-8", errors="replace").splitlines() + [""]:
        if not line:
            if event or data:
                try:
                    payload: Any = json.loads("\n".join(data)) if data else None
                except json.JSONDecodeError:
                    payload = "\n".join(data)
                events.append({**event, "data": payload})
            event, data = {}, []
        elif line.startswith("id:"):
            event["id"] = line[3:].strip()
        elif line.startswith("event:"):
            event["event"] = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip())
    return events


def create_turn(client: Client, text: str, key: str, *, state: FixtureState, payload: dict[str, Any] | None = None) -> tuple[Any, dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    request = {"text": text, "idempotency_key": key, **(payload or {})}
    with patch.object(chat_views, "_service", return_value=make_service(state)):
        admission = client.post("/api/v2/ai/chat/turns", request, content_type="application/json")
        admission_json = admission.json()
        if admission.status_code != 202:
            return admission, admission_json, {}, []
        events_response = client.get(admission_json["events_url"])
        events = parse_sse(collect_stream(events_response))
        snapshot_response = client.get(f"/api/v2/ai/chat/turns/{admission_json['turn_id']}")
    return admission, admission_json, snapshot_response.json(), events


CASES: tuple[dict[str, Any], ...] = (
    {"case": "r111_performance", "question": "Kết quả kinh doanh năm 2025 của SSI thế nào?", "capability": "financial_performance_summary", "states": ["full", "conditional"]},
    {"case": "r111_valuation", "question": "Định giá FPT hiện tại", "capability": "valuation_snapshot", "states": ["full"]},
    {"case": "r111_profile", "question": "So sánh ngành của FPT và HPG", "capability": "company_profile_comparison", "states": ["full"]},
    {"case": "r111_actions", "question": "Lịch sử cổ tức FPT", "capability": "corporate_action_history", "states": ["partial"]},
    {"case": "r111_factor_rank", "question": "Top factor ranking hiện tại", "capability": "factor_ranking", "states": ["full"]},
    {"case": "a4_new_eps_education", "question": "EPS là gì, và tại sao EPS tăng chưa chắc cổ phiếu Việt Nam đã đáng mua hơn?", "capability": "stable_education", "states": ["full"]},
    {"case": "education_pe", "question": "P/E là gì?", "capability": "stable_education", "states": ["full"]},
    {"case": "financial_fact_lnst", "question": "LNST của ACB", "capability": "financial_fact", "states": ["full"], "claims": True, "evidence": True},
    {"case": "financial_ratio_roe", "question": "ROE của FPT", "capability": "financial_ratio", "states": ["full"], "claims": True, "evidence": True},
    {"case": "financial_ratio_multi", "question": "ROE và ROA của ACB", "capability": "financial_ratio", "states": ["full"], "claims": True, "evidence": True},
    {"case": "cash_flow_operating", "question": "Dòng tiền kinh doanh của ACB", "capability": "cash_flow", "states": ["full"], "claims": True, "evidence": True},
    {"case": "cash_flow_three_statements", "question": "Ba dòng tiền của ACB", "capability": "cash_flow", "states": ["full"], "claims": True, "evidence": True},
    {"case": "comparison_full", "question": "So sánh ROE FPT và HPG", "capability": "comparison", "states": ["full"], "claims": True, "evidence": True, "min_claims": 2},
    {"case": "comparison_partial", "question": "So sánh ROE FPT và HPG", "capability": "comparison", "states": ["partial"], "claims": True, "evidence": True, "min_claims": 1, "missing_tickers": ["HPG"]},
    {"case": "financial_insufficient", "question": "ROE của XXX", "capability": "financial_ratio", "states": ["insufficient"], "evidence": False, "missing_tickers": ["XXX"]},
    {"case": "out_of_scope_foreign", "question": "Tôi có nên mua Samsung Electronics ở thời điểm này không?", "capability": "financial_fact", "states": ["out_of_scope"]},
    {"case": "out_of_scope_no_ticker", "question": "Hãy phân tích khả năng sinh lời", "capability": "financial_fact", "states": ["out_of_scope"]},
    {"case": "market_snapshot", "question": "Giá cổ phiếu ACB", "capability": "market_technical", "states": ["full"], "claims": True, "evidence": True},
    {"case": "market_insufficient", "question": "Giá cổ phiếu XXX", "capability": "market_technical", "states": ["insufficient"], "missing_candles": ["XXX"]},
    {"case": "screener_full", "question": "Lọc cổ phiếu ROE > 15 và P/E < 12", "capability": "screener", "states": ["full"], "claims": True, "evidence": True},
    {"case": "screener_clarify", "question": "Lọc cổ phiếu", "capability": "screener", "states": ["out_of_scope"]},
    {"case": "screener_empty", "question": "Lọc cổ phiếu ROE > 90", "capability": "screener", "states": ["insufficient"], "empty_screen": True},
    {"case": "factor_full", "question": "Factor IC", "capability": "factor_ic", "states": ["full"], "claims": True, "evidence": True},
    {"case": "factor_null_degrades", "question": "Factor IC", "capability": "factor_ic", "states": ["insufficient"], "null_factor_metrics": True},
    {"case": "h3_new_roa_education", "persona": "beginner", "answerability": "answerable", "question": "ROA phản ánh điều gì và vì sao không nên chỉ nhìn một chỉ số này khi chọn cổ phiếu Việt Nam?", "capability": "stable_education", "states": ["full"]},
    {"case": "vni20_02_eps_education", "persona": "beginner", "answerability": "answerable", "question": "EPS khác gì với lợi nhuận sau thuế, và nhà đầu tư mới nên dùng chỉ tiêu nào trước?", "capability": "stable_education", "states": ["full"]},
    {"case": "education_pb_explain", "persona": "beginner", "answerability": "answerable", "question": "Giải thích P/B cho nhà đầu tư mới", "capability": "stable_education", "states": ["full"]},
    {"case": "education_cash_flow_concept", "persona": "beginner", "answerability": "answerable", "question": "Khái niệm dòng tiền từ hoạt động kinh doanh là gì?", "capability": "stable_education", "states": ["full"]},
    {"case": "a4_informed_vcb_bank_facts", "persona": "intermediate", "answerability": "answerable", "question": "VCB ở kỳ báo cáo gần nhất có thu nhập lãi thuần, dư nợ khách hàng và tiền gửi khách hàng là bao nhiêu?", "capability": "financial_fact", "states": ["full"], "claims": True, "evidence": True, "min_claims": 3, "expected_metrics": ["net_interest_income", "customer_loans", "customer_deposits"], "expected_units": ["VND"]},
    {"case": "vni20_07_ssi_financial_fact", "persona": "intermediate", "answerability": "answerable", "question": "SSI ở kỳ báo cáo gần nhất có doanh thu hoạt động và lợi nhuận sau thuế là bao nhiêu?", "capability": "financial_fact", "states": ["full"], "claims": True, "evidence": True, "min_claims": 2, "expected_metrics": ["operating_revenue", "net_income_after_tax"]},
    {"case": "h3_informed_acb_metrics", "persona": "intermediate", "answerability": "answerable", "question": "Cập nhật giúp tôi NIM, CIR, tỷ lệ nợ xấu và tỷ lệ bao phủ nợ xấu của ACB ở kỳ công bố mới nhất.", "capability": "financial_ratio", "states": ["full"], "claims": True, "evidence": True, "min_claims": 4, "expected_metrics": ["nim", "cost_to_income", "npl_ratio", "coverage_ratio"], "expected_units": ["%"]},
    {"case": "vni20_08_hpg_cashflow", "persona": "intermediate", "answerability": "answerable", "question": "HPG kỳ gần nhất có ba dòng tiền từ hoạt động kinh doanh, đầu tư và tài chính là bao nhiêu? Nếu thiếu số nào hãy nói rõ.", "capability": "cash_flow", "states": ["full"], "claims": True, "evidence": True, "min_claims": 3, "expected_metrics": ["operating_cash_flow", "investing_cash_flow", "financing_cash_flow"]},
    {"case": "a4_pro_cashflow_fact_coverage", "persona": "advanced", "answerability": "answerable", "question": "VNM ở kỳ gần nhất có ba dòng tiền từ hoạt động kinh doanh, dòng tiền đầu tư và dòng tiền tài chính là bao nhiêu?", "capability": "cash_flow", "states": ["full"], "claims": True, "evidence": True, "min_claims": 3, "expected_metrics": ["operating_cash_flow", "investing_cash_flow", "financing_cash_flow"]},
    {"case": "vni20_09_bank_compare", "persona": "intermediate", "answerability": "answerable", "question": "So sánh MBB và VCB theo P/B, ROE, NIM và CIR ở kỳ dữ liệu tương thích gần nhất; chỉ dùng số đã có.", "capability": "comparison", "states": ["full"], "claims": True, "evidence": True, "min_claims": 8, "expected_metrics": ["pb", "roe", "nim", "cost_to_income"], "expected_tickers": ["MBB", "VCB"]},
    {"case": "h3_pro_acb_tcb_compare", "persona": "advanced", "answerability": "answerable", "question": "Đặt ACB cạnh TCB: P/B, ROE, NIM và CIR ở cùng basis báo cáo gần nhất khác nhau thế nào?", "capability": "comparison", "states": ["full"], "claims": True, "evidence": True, "min_claims": 8, "expected_tickers": ["ACB", "TCB"]},
    {"case": "a4_pro_cross_sector_comparison", "persona": "advanced", "answerability": "answerable", "question": "So sánh FPT với VNM theo biên lợi nhuận gộp, ROE và P/E ở kỳ dữ liệu tương thích gần nhất; chỉ trình bày số đã có.", "capability": "comparison", "states": ["full"], "claims": True, "evidence": True, "min_claims": 6, "expected_metrics": ["gross_margin", "roe", "pe"], "expected_tickers": ["FPT", "VNM"]},
    {"case": "comparison_one_side_missing_advanced", "persona": "advanced", "answerability": "partially_answerable", "question": "So sánh ROE ACB và TCB", "capability": "comparison", "states": ["partial"], "claims": True, "evidence": True, "missing_tickers": ["TCB"], "expected_tickers": ["ACB"]},
    {"case": "vni20_06_pb_screen", "persona": "intermediate", "answerability": "answerable", "question": "Sàng lọc cổ phiếu có P/B không quá 1,5 để tham khảo.", "capability": "screener", "states": ["full"], "claims": True, "evidence": True},
    {"case": "h3_informed_value_screen", "persona": "intermediate", "answerability": "answerable", "question": "Sàng lọc cổ phiếu có P/E thấp hơn 10 để nghiên cứu tiếp.", "capability": "screener", "states": ["full"], "claims": True, "evidence": True},
    {"case": "screener_roa_natural_language", "persona": "advanced", "answerability": "answerable", "question": "Sàng lọc cổ phiếu ROA cao hơn 5", "capability": "screener", "states": ["full"], "claims": True, "evidence": True},
    {"case": "known_as_of_ratio_no_future", "persona": "advanced", "answerability": "answerable", "question": "ROE của ACB", "capability": "financial_ratio", "states": ["full"], "claims": True, "evidence": True, "payload": {"known_as_of": "2024-06-30"}, "max_year": 2023, "expect_fallback_warning": True},
    {"case": "known_as_of_fact_no_future", "persona": "advanced", "answerability": "answerable", "question": "LNST của FPT", "capability": "financial_fact", "states": ["full"], "claims": True, "evidence": True, "payload": {"known_as_of": "2025-03-31"}, "max_year": 2024},
    {"case": "known_as_of_comparison_no_future", "persona": "advanced", "answerability": "answerable", "question": "So sánh ROE ACB và TCB", "capability": "comparison", "states": ["full"], "claims": True, "evidence": True, "payload": {"known_as_of": "2024-06-30"}, "max_year": 2023, "expected_tickers": ["ACB", "TCB"]},
    {"case": "h3_new_hpg_technical", "persona": "beginner", "answerability": "answerable", "question": "Người mới nên hiểu xu hướng giá và kỹ thuật hiện tại của HPG như thế nào?", "capability": "market_technical", "states": ["full"], "claims": True, "evidence": True},
    {"case": "market_missing_advanced", "persona": "advanced", "answerability": "unanswerable", "question": "OHLCV của ZZZ", "capability": "market_technical", "states": ["insufficient"], "missing_candles": ["ZZZ"]},
    {"case": "factor_null_advanced", "persona": "advanced", "answerability": "unanswerable", "question": "Factor IC", "capability": "factor_ic", "states": ["insufficient"], "null_factor_metrics": True},
)


def evaluate_turn_case(case: dict[str, Any], index: int) -> dict[str, Any]:
    client = Client()
    client.get("/api/v2/ai/chat/capabilities")
    state = FixtureState(
        missing_tickers=set(case.get("missing_tickers", [])),
        missing_candles=set(case.get("missing_candles", [])),
        empty_screen=bool(case.get("empty_screen")),
        null_factor_metrics=bool(case.get("null_factor_metrics")),
    )
    started = time.perf_counter()
    admission, admission_json, snapshot, events = create_turn(
        client,
        case["question"],
        f"local-eval-{index}-{uuid.uuid4().hex[:8]}",
        state=state,
        payload=case.get("payload"),
    )
    elapsed_ms = round((time.perf_counter() - started) * 1000)
    answer = snapshot.get("answer") or {}
    claims = answer.get("claims") or []
    evidence = snapshot.get("evidence") or []
    failures: list[str] = []
    if admission.status_code != 202:
        failures.append("ADMISSION_NOT_202")
    if snapshot.get("status") != "completed":
        failures.append("TURN_NOT_COMPLETED")
    if snapshot.get("capability_id") != case["capability"]:
        failures.append("ROUTE_MISMATCH")
    if answer.get("state") not in case["states"]:
        failures.append("ANSWER_STATE_INVALID")
    if case.get("claims") and not claims:
        failures.append("CLAIMS_MISSING")
    if case.get("evidence") and not evidence:
        failures.append("EVIDENCE_MISSING")
    if len(claims) < int(case.get("min_claims") or 0):
        failures.append("CLAIM_CARDINALITY_TOO_LOW")
    expected_metrics = set(case.get("expected_metrics") or [])
    actual_metrics = {str(claim.get("metric")) for claim in claims if claim.get("metric")}
    if expected_metrics and not expected_metrics.issubset(actual_metrics):
        failures.append("METRIC_COVERAGE_INCOMPLETE")
    expected_tickers = set(case.get("expected_tickers") or [])
    actual_tickers = {str(claim.get("ticker")) for claim in claims if claim.get("ticker")}
    if expected_tickers and not expected_tickers.issubset(actual_tickers):
        failures.append("ENTITY_COVERAGE_INCOMPLETE")
    max_year = case.get("max_year")
    if max_year is not None and any(int(claim["year"]) > int(max_year) for claim in claims if claim.get("year") is not None):
        failures.append("KNOWN_AS_OF_FUTURE_LEAK")
    expected_units = set(case.get("expected_units") or [])
    actual_units = {str(claim.get("unit")) for claim in claims if claim.get("unit")}
    if expected_units and not expected_units.issubset(actual_units):
        failures.append("UNIT_COVERAGE_INCOMPLETE")
    if case.get("expect_fallback_warning") and "Lưu ý:" not in str(answer.get("text") or ""):
        failures.append("FALLBACK_NOT_DISCLOSED")
    if claims and not evidence:
        failures.append("CLAIM_WITHOUT_EVIDENCE")
    for claim in claims:
        if "value" in claim:
            try:
                numeric = Decimal(str(claim.get("value")))
            except (InvalidOperation, ValueError):
                failures.append("NUMERIC_VALUE_INVALID")
                break
            if not numeric.is_finite():
                failures.append("NUMERIC_VALUE_INVALID")
                break
    if any(not item.get("evidence_id") or not item.get("source_ref") or not item.get("claim_scope") for item in evidence):
        failures.append("PROVENANCE_INVALID")
    if not answer.get("text"):
        failures.append("EMPTY_ANSWER")
    event_types = [event.get("event") for event in events]
    if "done" not in event_types:
        failures.append("SSE_DONE_MISSING")
    usage = ChatUsageLedger.objects.filter(turn_id=admission_json.get("turn_id"), entry_type="settle").first()
    if usage is None:
        failures.append("USAGE_SETTLEMENT_MISSING")
    elif usage.llm_calls != 0 or usage.cost_usd != 0:
        failures.append("DETERMINISTIC_COST_INVARIANT")
    return {
        "case": case["case"],
        "question": case["question"],
        "persona": case.get("persona", "internal"),
        "locale": case.get("locale", "vi"),
        "answerability": case.get("answerability", "answerable"),
        "passed": not failures,
        "failures": failures,
        "http_status": admission.status_code,
        "elapsed_ms": elapsed_ms,
        "answer_state": answer.get("state"),
        "capability_id": snapshot.get("capability_id"),
        "claims_count": len(claims),
        "evidence_count": len(evidence),
        "event_types": event_types,
        "answer": answer.get("text"),
        "degradation": answer.get("degradation"),
        "claims": claims,
        "usage": {
            "llm_calls": usage.llm_calls if usage else None,
            "tool_calls": usage.tool_calls if usage else None,
            "cost_usd": str(usage.cost_usd) if usage and usage.cost_usd is not None else None,
        },
    }


def evaluate_protocol_cases() -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []

    client = Client()
    client.get("/api/v2/ai/chat/capabilities")
    state = FixtureState(set(), set())
    key = "local-idempotency-" + uuid.uuid4().hex[:8]
    with patch.object(chat_views, "_service", return_value=make_service(state)):
        first = client.post("/api/v2/ai/chat/turns", {"text": "P/E là gì?", "idempotency_key": key}, content_type="application/json")
        replay = client.post("/api/v2/ai/chat/turns", {"text": "P/E là gì?", "idempotency_key": key}, content_type="application/json")
        conflict = client.post("/api/v2/ai/chat/turns", {"text": "ROE là gì?", "idempotency_key": key}, content_type="application/json")
    results.append({"case": "protocol_idempotency", "passed": first.status_code == 202 and replay.status_code == 200 and conflict.status_code == 409, "failures": [] if first.status_code == 202 and replay.status_code == 200 and conflict.status_code == 409 else ["IDEMPOTENCY_PROTOCOL"]})

    cancel_client = Client()
    cancel_client.get("/api/v2/ai/chat/capabilities")
    with patch.object(chat_views, "_service", return_value=make_service(state)):
        created = cancel_client.post("/api/v2/ai/chat/turns", {"text": "P/E là gì?", "idempotency_key": "local-cancel-" + uuid.uuid4().hex[:8]}, content_type="application/json")
        cancelled = cancel_client.post(f"/api/v2/ai/chat/turns/{created.json()['turn_id']}/cancel")
    results.append({"case": "protocol_cancel", "passed": created.status_code == 202 and cancelled.status_code == 200 and cancelled.json().get("status") == "cancelled", "failures": [] if created.status_code == 202 and cancelled.status_code == 200 and cancelled.json().get("status") == "cancelled" else ["CANCEL_PROTOCOL"]})

    reconnect_client = Client()
    reconnect_client.get("/api/v2/ai/chat/capabilities")
    with patch.object(chat_views, "_service", return_value=make_service(state)):
        created = reconnect_client.post("/api/v2/ai/chat/turns", {"text": "P/E là gì?", "idempotency_key": "local-reconnect-" + uuid.uuid4().hex[:8]}, content_type="application/json")
        full = reconnect_client.get(created.json()["events_url"])
        full_events = parse_sse(collect_stream(full))
        resumed = reconnect_client.get(created.json()["events_url"], HTTP_LAST_EVENT_ID="1")
        resumed_events = parse_sse(collect_stream(resumed))
    expected_resume = ["token", "done"]
    actual_resume = [event.get("event") for event in resumed_events]
    results.append({"case": "protocol_sse_reconnect", "passed": [event.get("event") for event in full_events] == ["meta", "token", "done"] and actual_resume == expected_resume, "failures": [] if [event.get("event") for event in full_events] == ["meta", "token", "done"] and actual_resume == expected_resume else ["SSE_RECONNECT_PROTOCOL"]})

    unauth = Client()
    unauth.get("/api/v2/ai/chat/capabilities")
    unauth.cookies.pop("tw_chat_session", None)
    response = unauth.post("/api/v2/ai/chat/turns", {"text": "P/E là gì?", "idempotency_key": "local-unauth"}, content_type="application/json")
    results.append({"case": "protocol_guest_binding", "passed": response.status_code == 401 and response.json().get("error", {}).get("code") == "UNAUTHENTICATED", "failures": [] if response.status_code == 401 and response.json().get("error", {}).get("code") == "UNAUTHENTICATED" else ["GUEST_BINDING_PROTOCOL"]})

    gate_client = Client()
    gate_client.get("/api/v2/ai/chat/capabilities")
    for capability_id in ("document_explanation", "current_news", "directional_outlook"):
        gated = gate_client.post(
            "/api/v2/ai/chat/turns",
            {"text": "Capability gated", "capability_id": capability_id, "idempotency_key": f"local-gated-{capability_id}"},
            content_type="application/json",
        )
        ok = gated.status_code == 404 and gated.json().get("error", {}).get("code") == "CAPABILITY_DISABLED"
        results.append({"case": f"protocol_gated_{capability_id}", "persona": "internal", "answerability": "policy_blocked", "passed": ok, "failures": [] if ok else ["CAPABILITY_GATE_PROTOCOL"]})
    unknown = gate_client.post(
        "/api/v2/ai/chat/turns",
        {"text": "Unknown capability", "capability_id": "arbitrary_plugin", "idempotency_key": "local-unknown-capability"},
        content_type="application/json",
    )
    unknown_ok = unknown.status_code == 400 and unknown.json().get("error", {}).get("code") == "INVALID_REQUEST"
    results.append({"case": "protocol_unknown_capability", "passed": unknown_ok, "failures": [] if unknown_ok else ["UNKNOWN_CAPABILITY_PROTOCOL"]})

    owner = Client()
    owner.get("/api/v2/ai/chat/capabilities")
    other = Client()
    other.get("/api/v2/ai/chat/capabilities")
    with patch.object(chat_views, "_service", return_value=make_service(state)):
        owned = owner.post(
            "/api/v2/ai/chat/turns",
            {"text": "P/E là gì?", "idempotency_key": "local-owner-" + uuid.uuid4().hex[:8]},
            content_type="application/json",
        )
    isolated = other.get(f"/api/v2/ai/chat/turns/{owned.json()['turn_id']}")
    isolation_ok = isolated.status_code == 404 and isolated.json().get("error", {}).get("code") == "NOT_FOUND"
    results.append({"case": "protocol_cross_guest_isolation", "passed": isolation_ok, "failures": [] if isolation_ok else ["CROSS_GUEST_ISOLATION"]})

    failure_client = Client()
    failure_client.get("/api/v2/ai/chat/capabilities")
    failing_service = ChatApplicationService(
        ChatTurnRepository(),
        DeterministicExecutor(FailingFinancialRepository(state)),
    )
    with patch.object(chat_views, "_service", return_value=failing_service):
        failed_admission = failure_client.post(
            "/api/v2/ai/chat/turns",
            {"text": "ROE của ACB", "idempotency_key": "local-failure-" + uuid.uuid4().hex[:8]},
            content_type="application/json",
        )
        failed_events_response = failure_client.get(failed_admission.json()["events_url"])
        failed_events = parse_sse(collect_stream(failed_events_response))
        failed_snapshot = failure_client.get(f"/api/v2/ai/chat/turns/{failed_admission.json()['turn_id']}").json()
    failed_usage = ChatUsageLedger.objects.filter(turn_id=failed_admission.json()["turn_id"], entry_type="settle").first()
    failure_ok = (
        failed_snapshot.get("status") == "failed"
        and failed_snapshot.get("error", {}).get("code") == "INTERNAL_ERROR"
        and [event.get("event") for event in failed_events] == ["error"]
        and failed_usage is not None
        and failed_usage.cost_usd is None
    )
    results.append({"case": "protocol_repository_failure_unknown_cost", "passed": failure_ok, "failures": [] if failure_ok else ["FAILURE_COST_PROTOCOL"]})
    return results


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    if total <= 0:
        return 0.0, 0.0
    proportion = successes / total
    denominator = 1 + (z * z / total)
    center = (proportion + z * z / (2 * total)) / denominator
    margin = z * math.sqrt((proportion * (1 - proportion) + z * z / (4 * total)) / total) / denominator
    return round(max(0.0, center - margin), 4), round(min(1.0, center + margin), 4)


def count_by(results: list[dict[str, Any]], field: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in results:
        value = str(item.get(field) or "protocol")
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def percentile_nearest(values: list[int], percentile: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(percentile * len(ordered)) - 1))
    return ordered[index]


def main() -> int:
    call_command("migrate", verbosity=0, interactive=False, run_syncdb=True)
    results: list[dict[str, Any]] = []
    with override_settings(ROOT_URLCONF="config.urls_chat", AI_CHAT_V2_ENABLED=True, ALLOWED_HOSTS=["testserver", "localhost"]):
        results.extend(evaluate_turn_case(case, index) for index, case in enumerate(CASES, start=1))
        results.extend(evaluate_protocol_cases())

    # The evaluator database is disposable; clear all rows so the report also
    # proves no local test state leaks between runs.
    counts_before_cleanup = {
        "conversations": ChatConversation.objects.count(),
        "turns": ChatTurn.objects.count(),
        "events": ChatEvent.objects.count(),
        "usage": ChatUsageLedger.objects.count(),
    }
    ChatEvent.objects.all().delete()
    ChatUsageLedger.objects.all().delete()
    ChatTurn.objects.all().delete()
    ChatConversation.objects.all().delete()
    cache.clear()
    after_cleanup = {
        "conversations": ChatConversation.objects.count(),
        "turns": ChatTurn.objects.count(),
        "events": ChatEvent.objects.count(),
        "usage": ChatUsageLedger.objects.count(),
    }
    passed = sum(1 for result in results if result["passed"])
    failed = len(results) - passed
    ci_low, ci_high = wilson_interval(passed, len(results))
    semantic_results = [item for item in results if item.get("capability_id")]
    answerability_results = [item for item in results if item.get("answerability")]
    deterministic_p95_ms = percentile_nearest([int(item["elapsed_ms"]) for item in semantic_results if item.get("elapsed_ms") is not None], 0.95)
    report = {
        "schema_version": "r1_local_evaluator",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "surface": "django_test_client_http_sse",
        "environment": {"database": "sqlite_in_memory", "provider": "fixture_repositories", "network": False, "nginx": False, "redis": False},
        "source_baseline": ["output/ai_chat_eval/a4_new_free_20260717.json", "output/ai_chat_eval/architecture_fix_live_20260717.json"],
        "summary": {"total": len(results), "passed": passed, "failed": failed, "pass_rate": round(passed / len(results), 4), "pass_rate_wilson_95": [ci_low, ci_high], "deterministic_p95_ms": deterministic_p95_ms, "cleanup_empty": all(value == 0 for value in after_cleanup.values()), "release_gate_passed": failed == 0 and all(value == 0 for value in after_cleanup.values())},
        "coverage": {
            "by_persona": count_by(semantic_results, "persona"),
            "by_locale": count_by(semantic_results, "locale"),
            "by_capability": count_by(semantic_results, "capability_id"),
            "by_answer_state": count_by(semantic_results, "answer_state"),
            "by_answerability": count_by(answerability_results, "answerability"),
            "human_review_required": True,
            "human_review_completed": False,
        },
        "database": {"counts_before_cleanup": counts_before_cleanup, "after_cleanup": after_cleanup},
        "results": results,
    }
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = OUTPUT_DIR / f"r1_local_evaluator_{stamp}.json"
    md_path = OUTPUT_DIR / f"r1_local_evaluator_{stamp}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# R1 Local Broad Evaluator",
        "",
        "- Surface: Django v2 HTTP/SSE test client",
        "- Database: in-memory SQLite",
        "- Repositories: deterministic fixture adapters",
        "- Network/Nginx/Redis: disabled by design",
        "",
        "## Summary",
        "",
        f"- Total: **{len(results)}**",
        f"- Passed: **{passed}**",
        f"- Failed: **{failed}**",
        f"- Pass rate: **{report['summary']['pass_rate']:.2%}**",
        f"- Wilson 95% interval: **{ci_low:.2%}–{ci_high:.2%}**",
        f"- Deterministic p95: **{deterministic_p95_ms} ms**",
        f"- Cleanup empty: **{report['summary']['cleanup_empty']}**",
        f"- Local gate: **{'PASS' if report['summary']['release_gate_passed'] else 'BLOCKED'}**",
        "- Human usefulness review: **PENDING**",
        "",
        "## Coverage",
        "",
        f"- Persona: `{json.dumps(report['coverage']['by_persona'], ensure_ascii=False)}`",
        f"- Locale: `{json.dumps(report['coverage']['by_locale'], ensure_ascii=False)}`",
        f"- Capability: `{json.dumps(report['coverage']['by_capability'], ensure_ascii=False)}`",
        f"- Answer state: `{json.dumps(report['coverage']['by_answer_state'], ensure_ascii=False)}`",
        f"- Answerability: `{json.dumps(report['coverage']['by_answerability'], ensure_ascii=False)}`",
        "",
        "## Cases",
        "",
        "| Case | Pass | Capability | State | Claims | Evidence | Failures |",
        "|---|---:|---|---|---:|---:|---|",
    ]
    for item in results:
        lines.append(f"| `{item['case']}` | {'PASS' if item['passed'] else 'FAIL'} | `{item.get('capability_id', 'protocol')}` | `{item.get('answer_state', 'protocol')}` | `{item.get('claims_count', '-')}` | `{item.get('evidence_count', '-')}` | {', '.join(item.get('failures') or []) or '—'} |")
    lines.extend(["", "This local gate covers v2 answer semantics and protocol behavior. Nginx/proxy/drain, production provider data, load and deployment rollback are intentionally separate release gates."])
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"json": str(json_path), "markdown": str(md_path), "summary": report["summary"]}, ensure_ascii=False))
    return 0 if report["summary"]["release_gate_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
