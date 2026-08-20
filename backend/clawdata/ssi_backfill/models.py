from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class PriceHistoryRow:
    symbol: str
    instrument_type: str
    trading_date: date
    open_price: float | None
    high_price: float | None
    low_price: float | None
    close_price: float | None
    volume: float | None
    organ_code: str | None = None
    com_group_code: str | None = None
    source: str = "ssi_charts_history"
    data_status: str = "success"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RawCorporateAction:
    source: str
    symbol: str
    raw_payload: dict[str, Any]
    payload_hash: str
    adapter_version: str
    provider_event_id: str | None = None
    provider_symbol: str | None = None
    exchange: str | None = None
    provider_event_code: str | None = None
    event_list_code: str | None = None
    event_name: str | None = None
    event_title: str | None = None
    public_date: date | None = None
    issue_date: date | None = None
    exright_date: date | None = None
    record_date: date | None = None
    value_text: str | None = None
    ratio_text: str | None = None
    raw_event_description: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class NormalizedCorporateAction:
    canonical_event_key: str
    symbol: str
    action_type: str
    source: str
    parser_version: str
    event_code: str | None = None
    event_name: str | None = None
    event_title: str | None = None
    exright_date: date | None = None
    record_date: date | None = None
    payment_or_issue_date: date | None = None
    public_date: date | None = None
    cash_amount_vnd: Decimal | None = None
    stock_ratio: Decimal | None = None
    rights_ratio: Decimal | None = None
    rights_issue_price_vnd: Decimal | None = None
    share_quantity: Decimal | None = None
    is_price_adjusting: bool = False
    is_timeline_event: bool = True
    source_priority: int = 0
    parse_confidence: Decimal | None = None
    parse_status: str = "parsed"
    raw_payload_hash: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AdjustmentComputation:
    prev_adjusted_close_vnd: Decimal
    future_cumulative_factor: Decimal
    prev_adjusted_reference_vnd: Decimal
    prev_unadjusted_close_vnd: Decimal
    cash_amount_vnd: Decimal
    stock_ratio: Decimal
    rights_ratio: Decimal
    rights_issue_price_vnd: Decimal | None
    single_event_factor: Decimal
    cumulative_factor_after_event: Decimal

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
