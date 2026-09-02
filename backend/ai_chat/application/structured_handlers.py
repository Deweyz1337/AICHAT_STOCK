"""Handlers for bounded structured capabilities outside the financial core.

Each handler owns routing, execution and evidence construction for exactly one
capability.  Returning ``None`` means the handler does not claim the request;
an ``Answer`` is always terminal for that capability.
"""

from __future__ import annotations

from ai_chat.application.ports import MacroRepository, MarketSnapshotRepository
from ai_chat.application.presenter import format_claim_value
from ai_chat.domain.contracts import Answer, EvidenceReceipt
from ai_chat.domain.intent import (
    TemporalIntent,
    is_macro_impact_request,
    is_macro_request,
    is_market_snapshot_request,
    resolve_macro_metric_codes,
)


class MacroSeriesHandler:
    def __init__(self, repository: MacroRepository | None):
        self._repository = repository

    def try_execute(self, text: str, temporal: TemporalIntent, *, forced: bool = False) -> Answer | None:
        if not forced and not is_macro_request(text):
            return None
        if is_macro_impact_request(text):
            return Answer(
                state="insufficient",
                capability_id="macro_series",
                text=(
                    "Một snapshot vĩ mô đơn lẻ không đủ để kết luận tác động lên doanh nghiệp. "
                    "Cần thêm bằng chứng về dư nợ, cơ cấu tiền tệ, hợp đồng hoặc độ nhạy trong "
                    "tài liệu của chính doanh nghiệp."
                ),
                degradation="company_exposure_evidence_required",
            )
        if self._repository is None:
            return Answer(
                state="out_of_scope",
                capability_id="macro_series" if forced else "financial_fact",
                text=(
                    "Dữ liệu vĩ mô như GDP chưa thuộc capability R1 trong môi trường này. "
                    "Hiện tôi hỗ trợ số liệu doanh nghiệp, chỉ số, dòng tiền, so sánh, "
                    "OHLCV, sàng lọc và Factor IC theo nguồn CLAW."
                ),
                degradation="macro_out_of_scope",
            )

        metric_codes = resolve_macro_metric_codes(text)
        if not metric_codes:
            return Answer(
                state="insufficient",
                capability_id="macro_series",
                text=(
                    "R1 chỉ công bố fact vĩ mô theo chuỗi đã xác định; yêu cầu nhận "
                    "định/chính sách này chưa có chuỗi dữ liệu phù hợp."
                ),
                degradation="insufficient_data",
            )

        payload = self._repository.fetch_snapshot(
            temporal.requested_as_of,
            temporal.knowledge_as_of,
            metric_codes,
        )
        facts = payload.get("facts") or []
        if not facts:
            return Answer(
                state="insufficient",
                capability_id="macro_series",
                text="Chưa có chuỗi vĩ mô đã công bố, đủ kỳ và đơn vị cho yêu cầu này.",
                degradation="insufficient_data",
            )

        claims = tuple(
            {
                "metric": fact.get("metric"),
                "label": fact.get("label"),
                "value": str(fact.get("value")),
                "unit": fact.get("unit"),
                "period": fact.get("observation_period"),
                "release_date": fact.get("release_date"),
            }
            for fact in facts
        )
        evidence = tuple(
            EvidenceReceipt(
                f"macro:{fact.get('metric')}:{fact.get('observation_period')}",
                "structured_macro",
                str(fact.get("source_id") or payload.get("source")),
                f"{fact.get('label')} {fact.get('observation_period')}",
                {
                    key: fact.get(key)
                    for key in (
                        "unit",
                        "source_unit",
                        "release_date",
                        "vintage_date",
                        "revision_status",
                        "source_location",
                    )
                }
                | {
                    "observation_as_of": temporal.requested_as_of,
                    "knowledge_as_of": temporal.knowledge_as_of,
                },
            )
            for fact in facts
        )
        lines = ["Dữ liệu vĩ mô đã công bố:"]
        for fact in facts:
            suffix = f" (kỳ {fact.get('observation_period')})" if fact.get("observation_period") else ""
            lines.append(f"- {fact.get('label')}: {format_claim_value(fact.get('value'), fact.get('unit'))}{suffix}")
        return Answer("full", "\n".join(lines), "macro_series", claims, evidence)


class MarketSnapshotHandler:
    def __init__(self, repository: MarketSnapshotRepository | None):
        self._repository = repository

    def try_execute(
        self,
        text: str,
        temporal: TemporalIntent,
        *,
        has_ticker: bool,
        forced: bool = False,
    ) -> Answer | None:
        if not forced and (has_ticker or not is_market_snapshot_request(text)):
            return None
        if self._repository is None:
            return Answer(
                state="out_of_scope",
                capability_id="market_snapshot",
                text="Snapshot thị trường chưa được bật cho môi trường này.",
                degradation="capability_clarification",
            )

        payload = self._repository.fetch_daily_summary(temporal.requested_as_of)
        if not payload.get("ok"):
            return Answer(
                state="insufficient",
                capability_id="market_snapshot",
                text="Chưa có phiên thị trường đã hoàn tất phù hợp với thời điểm được yêu cầu.",
                degradation="insufficient_data",
            )

        vn_index = payload.get("vn_index") or {}
        breadth = payload.get("breadth") or {}
        liquidity = payload.get("liquidity") or {}
        claims = ({
            "trading_date": payload.get("trading_date"),
            "vn_index_close": vn_index.get("close"),
            "vn_index_change_pct": vn_index.get("change_pct"),
            "advances": breadth.get("advances"),
            "declines": breadth.get("declines"),
            "total_value": liquidity.get("total_value"),
            "foreign_net": payload.get("foreign_net"),
        },)
        evidence = (EvidenceReceipt(
            f"market-snapshot:{payload.get('trading_date')}",
            "structured_market",
            str(payload.get("source")),
            f"VN-Index and market breadth {payload.get('trading_date')}",
            {
                "requested_date": payload.get("requested_date"),
                "used_previous_trading_session": payload.get("used_previous_trading_session"),
            },
        ),)
        lines = [f"Snapshot thị trường phiên {payload.get('trading_date')}:"]
        if vn_index.get("close") is not None:
            change = vn_index.get("change_pct")
            change_text = f", thay đổi {format_claim_value(change, '%')}" if change is not None else ""
            lines.append(f"- VN-Index: {format_claim_value(vn_index.get('close'), None)}{change_text}")
        lines.append(
            f"- Độ rộng: tăng {breadth.get('advances', 0)}, giảm {breadth.get('declines', 0)}, "
            f"đứng giá {breadth.get('unchanged', 0)}"
        )
        if liquidity.get("total_value") is not None:
            lines.append(f"- Giá trị giao dịch: {format_claim_value(liquidity.get('total_value'), 'VND')}")
        if payload.get("foreign_net") is not None:
            lines.append(f"- Khối ngoại ròng: {format_claim_value(payload.get('foreign_net'), 'VND')}")
        return Answer("full", "\n".join(lines), "market_snapshot", claims, evidence)
