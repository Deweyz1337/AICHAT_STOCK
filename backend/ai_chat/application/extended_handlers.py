"""Bounded deterministic handlers for the R1.11 structured-data slice."""

from __future__ import annotations

from typing import Any

from ai_chat.application.business_semantics import interpret_business_request
from ai_chat.application.data_authority import CLAW_FINANCIAL_PERIOD_ONLY, FINANCIAL_AUTHORITY_DISCLOSURE_VI
from ai_chat.application.ports import (
    CorporateActionRepository,
    FactorRankingRepository,
    PerformanceRepository,
    ProfileRepository,
    ValuationRepository,
)
from ai_chat.application.presenter import format_claim_value
from ai_chat.domain.contracts import Answer, EvidenceReceipt
from ai_chat.domain.intent import (
    TemporalIntent,
    is_corporate_action_request,
    is_factor_ranking_request,
    is_performance_summary_request,
    is_profile_comparison_request,
    is_valuation_snapshot_request,
)


class PerformanceSummaryHandler:
    def __init__(self, repository: PerformanceRepository | None):
        self._repository = repository

    def try_execute(self, text: str, temporal: TemporalIntent, ticker: str | None, *, forced: bool = False) -> Answer | None:
        if not forced and not is_performance_summary_request(text):
            return None
        if not ticker:
            return _clarify("financial_performance_summary", "Cần mã cổ phiếu để tổng hợp kết quả kinh doanh.")
        if self._repository is None:
            return _disabled("financial_performance_summary")
        payload = self._repository.fetch_summary(ticker, temporal.requested_as_of)
        facts = payload.get("facts") or []
        if not facts:
            return _insufficient("financial_performance_summary", f"Chưa có dữ liệu tài chính có cấu trúc cho {ticker}.")
        claims = tuple(_financial_claim(fact) for fact in facts)
        evidence = tuple(
            EvidenceReceipt(
                f"performance:{ticker}:{fact.get('metric')}:{fact.get('year')}:{fact.get('period')}",
                "structured_financial",
                str(fact.get("source") or payload.get("source")),
                f"{ticker} {fact.get('metric')} {fact.get('period')} {fact.get('year')}",
                {"ticker": ticker, "unit": fact.get("unit"), **CLAW_FINANCIAL_PERIOD_ONLY.evidence_metadata()},
            )
            for fact in facts
        )
        lines = [f"Tổng hợp kết quả kinh doanh có cấu trúc của {ticker}:"]
        lines.extend(
            f"- {fact.get('label')}: {format_claim_value(fact.get('value'), fact.get('unit'))} ({fact.get('period')} {fact.get('year')})"
            for fact in facts
        )
        lines.append(FINANCIAL_AUTHORITY_DISCLOSURE_VI)
        missing = payload.get("missing_metrics") or []
        return Answer("conditional" if missing else "full", "\n".join(lines), "financial_performance_summary", claims, evidence, "partial" if missing else None)


class ValuationSnapshotHandler:
    def __init__(self, repository: ValuationRepository | None):
        self._repository = repository

    def try_execute(self, text: str, temporal: TemporalIntent, ticker: str | None, *, forced: bool = False) -> Answer | None:
        if not forced and not is_valuation_snapshot_request(text):
            return None
        if not ticker:
            return _clarify("valuation_snapshot", "Cần mã cổ phiếu để tra snapshot định giá.")
        if self._repository is None:
            return _disabled("valuation_snapshot")
        requested_fields = _requested_valuation_fields(text)
        interpretation = interpret_business_request(
            text,
            "market_cap" if "market_cap" in requested_fields else None,
        )
        business_note = interpretation.explanation_vi
        payload = self._repository.fetch_snapshot(ticker, temporal.requested_as_of)
        if not payload.get("ok"):
            message = f"Chưa có snapshot định giá cho {ticker} tại thời điểm yêu cầu."
            if business_note:
                message = f"{business_note}\n{message}"
            return Answer(
                "insufficient",
                message,
                "valuation_snapshot",
                degradation="insufficient_data",
                routing_metadata={
                    "business_interpretation": {
                        "concept_id": interpretation.concept_id,
                        "source_hint": interpretation.source_hint,
                        "source_role": interpretation.source_role,
                        "alternatives": list(interpretation.alternatives_vi),
                    }
                },
            )
        values = payload.get("values") or {}
        labels = (("market_cap", "Vốn hóa", "VND"), ("pe_ttm", "P/E TTM", "x"), ("pb", "P/B", "x"), ("sales_per_share", "Doanh thu/cổ phiếu", "VND"), ("book_value_per_share", "BVPS", "VND"), ("free_float_rate", "Free-float", "%"), ("foreign_pct", "Tỷ lệ sở hữu nước ngoài", "%"))
        selected_labels = tuple(item for item in labels if not requested_fields or item[0] in requested_fields)
        selected_values = {
            key: values[key]
            for key, _label, _unit in selected_labels
            if values.get(key) is not None
        }
        if requested_fields and not selected_values:
            return _insufficient("valuation_snapshot", f"Snapshot định giá của {ticker} không có chỉ tiêu được hỏi.")
        claim = {"ticker": ticker, "trading_date": payload.get("trading_date"), **selected_values}
        lines = []
        if business_note:
            lines.append(business_note)
        lines.append(f"Snapshot định giá {ticker} tại phiên {payload.get('trading_date')}:")
        lines.extend(f"- {label}: {format_claim_value(values[key], unit)}" for key, label, unit in selected_labels if values.get(key) is not None)
        evidence = (EvidenceReceipt(f"valuation:{ticker}:{payload.get('trading_date')}", "structured_valuation", str(payload.get("source")), f"{ticker} valuation {payload.get('trading_date')}", {"requested_date": temporal.requested_as_of}),)
        return Answer(
            "full",
            "\n".join(lines),
            "valuation_snapshot",
            (claim,),
            evidence,
            routing_metadata={
                "business_interpretation": {
                    "concept_id": interpretation.concept_id,
                    "source_hint": interpretation.source_hint,
                    "source_role": interpretation.source_role,
                    "alternatives": list(interpretation.alternatives_vi),
                }
            },
        )


def _requested_valuation_fields(text: str) -> frozenset[str]:
    folded = str(text or "").casefold()
    rules = (
        ("market_cap", ("vốn hóa", "vốn hoá", "von hoa", "market cap", "market capitalization", "市值")),
        ("pe_ttm", ("p/e", "pe ttm")),
        ("pb", ("p/b", "price to book")),
        ("sales_per_share", ("doanh thu/cổ phiếu", "doanh thu tren co phieu", "sales per share")),
        ("book_value_per_share", ("bvps", "book value per share")),
        ("free_float_rate", ("free-float", "free float")),
        ("foreign_pct", ("sở hữu nước ngoài", "so huu nuoc ngoai", "foreign ownership")),
    )
    return frozenset(key for key, aliases in rules if any(alias in folded for alias in aliases))


class ProfileComparisonHandler:
    def __init__(self, repository: ProfileRepository | None):
        self._repository = repository

    def try_execute(self, text: str, tickers: list[str], *, forced: bool = False) -> Answer | None:
        if not forced and not is_profile_comparison_request(text):
            return None
        if not tickers:
            return _clarify("company_profile_comparison", "Cần ít nhất một mã cổ phiếu để tra hồ sơ/ngành.")
        if self._repository is None:
            return _disabled("company_profile_comparison")
        rows = [row for ticker in tickers[:4] if (row := self._repository.fetch_profile(ticker))]
        if not rows:
            return _insufficient("company_profile_comparison", "Chưa có hồ sơ doanh nghiệp cho các mã được hỏi.")
        found = {str(row.get("symbol")) for row in rows}
        missing = [ticker for ticker in tickers[:4] if ticker not in found]
        lines = ["Hồ sơ doanh nghiệp/ngành hiện hành:"]
        for row in rows:
            company = (row.get("company_name_i18n") or {}).get("vi") or row.get("organ_name") or row.get("organ_short_name")
            industry = (row.get("industry_name_i18n") or {}).get("vi") or row.get("icb_name_path") or row.get("icb_name") or row.get("icb_short_name") or "chưa phân loại"
            lines.append(f"- {row.get('symbol')} — {company}: {industry}; loại hình {row.get('com_type') or row.get('organ_type_code') or 'N/A'}.")
        lines.append("Lưu ý: đây là master-data hiện hành, không phải hồ sơ point-in-time lịch sử.")
        if missing:
            lines.append("Thiếu hồ sơ: " + ", ".join(missing))
        evidence = tuple(EvidenceReceipt(f"profile:{row.get('symbol')}:{row.get('updated_at')}", "structured_company_profile", str(row.get("source")), f"{row.get('symbol')} company and industry profile", {"updated_at": row.get("updated_at"), "company_i18n_updated_at": row.get("company_i18n_updated_at"), "industry_i18n_updated_at": row.get("industry_i18n_updated_at"), "point_in_time": False}) for row in rows)
        return Answer("conditional" if missing else "full", "\n".join(lines), "company_profile_comparison", tuple(rows), evidence, "partial" if missing else None)


class CorporateActionHistoryHandler:
    def __init__(self, repository: CorporateActionRepository | None):
        self._repository = repository

    def try_execute(self, text: str, temporal: TemporalIntent, ticker: str | None, *, forced: bool = False) -> Answer | None:
        if not forced and not is_corporate_action_request(text):
            return None
        if not ticker:
            return _clarify("corporate_action_history", "Cần mã cổ phiếu để tra lịch sử sự kiện doanh nghiệp.")
        if self._repository is None:
            return _disabled("corporate_action_history")
        lowered = text.casefold()
        dividend_only = any(token in lowered for token in ("cổ tức", "co tuc", "dividend"))
        fetch_all = any(token in lowered for token in ("toàn bộ", "toan bo", "lịch sử", "lich su", "all history"))
        limit = 200 if fetch_all else 20
        try:
            payload = self._repository.fetch_history(
                ticker,
                temporal.requested_as_of,
                limit,
                action_types=("cash_dividend", "stock_dividend") if dividend_only else (),
                fetch_all=fetch_all,
            )
        except TypeError:
            payload = self._repository.fetch_history(ticker, temporal.requested_as_of, limit)
        rows = payload.get("rows") or []
        if dividend_only:
            rows = [row for row in rows if str(row.get("action_type") or "").casefold() in {"cash_dividend", "stock_dividend", "dividend", "cash dividend", "stock dividend"}]
        if not rows:
            return _insufficient("corporate_action_history", f"Chưa có sự kiện đã chuẩn hóa của {ticker} trước {temporal.requested_as_of}.")
        lines = [f"Lịch sử sự kiện doanh nghiệp của {ticker} (không gồm sự kiện tương lai):"]
        for row in rows:
            event_date = row.get("exright_date") or row.get("public_date") or row.get("record_date") or row.get("payment_or_issue_date")
            detail = row.get("event_title") or row.get("event_name") or row.get("action_type")
            lines.append(f"- {event_date}: {detail}")
        evidence = tuple(EvidenceReceipt(f"corporate-action:{row.get('action_id')}", "structured_corporate_action", str(row.get("source") or payload.get("source")), f"{ticker} {row.get('action_type')}", {"parse_status": row.get("parse_status"), "parser_version": row.get("parser_version"), "parse_confidence": row.get("parse_confidence"), "translation_id": row.get("translation_id"), "translation_status": row.get("translation_status"), "translation_confidence": row.get("translation_confidence"), "future_events_included": False}) for row in rows)
        complete = bool(fetch_all and payload.get("complete") and len(rows) <= 20)
        if fetch_all and not complete:
            lines.append("Phạm vi: dữ liệu hiện chỉ là phần đã có trong nguồn; chưa thể xác nhận toàn bộ lịch sử.")
        return Answer("full" if not fetch_all or complete else "partial", "\n".join(lines), "corporate_action_history", tuple(rows), evidence, None if not fetch_all or complete else "partial_history")


class FactorRankingHandler:
    def __init__(self, repository: FactorRankingRepository | None):
        self._repository = repository

    def try_execute(self, text: str, temporal: TemporalIntent, *, forced: bool = False) -> Answer | None:
        if not forced and not is_factor_ranking_request(text):
            return None
        if self._repository is None:
            return _disabled("factor_ranking")
        payload = self._repository.fetch_ranking(temporal.requested_as_of, 10)
        rows = payload.get("rows") or []
        if not rows:
            return _insufficient("factor_ranking", "Chưa có bảng xếp hạng factor đã publish trước thời điểm yêu cầu.")
        lines = [f"Top factor ranking tại {payload.get('trading_date')} (horizon {payload.get('eval_horizon')} phiên, universe {payload.get('universe_size')} mã):"]
        lines.extend(f"- #{row.get('rank')} {row.get('symbol')}: score {row.get('ic_score')}, quintile {row.get('quintile')}; factors {row.get('top_factors')}" for row in rows)
        lines.append("Xếp hạng này là tín hiệu định lượng đã publish, không phải dự báo lợi nhuận hay khuyến nghị mua bán.")
        evidence = (EvidenceReceipt(f"factor-ranking:{payload.get('trading_date')}", "structured_factor_ranking", str(payload.get("source")), f"factor stock rank {payload.get('trading_date')}", {"requested_date": temporal.requested_as_of, "eval_horizon": payload.get("eval_horizon"), "universe_size": payload.get("universe_size")}),)
        return Answer("full", "\n".join(lines), "factor_ranking", tuple(rows), evidence)


def _financial_claim(fact: dict[str, Any]) -> dict[str, Any]:
    return {key: fact.get(key) for key in ("metric", "label", "value", "unit", "period", "year")}


def _clarify(capability: str, message: str) -> Answer:
    return Answer("out_of_scope", message, capability, degradation="clarify")


def _disabled(capability: str) -> Answer:
    return Answer("out_of_scope", "Capability chưa được bật trong môi trường này.", capability, degradation="capability_clarification")


def _insufficient(capability: str, message: str) -> Answer:
    return Answer("insufficient", message, capability, degradation="insufficient_data")
