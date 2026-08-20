from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from . import DEFAULT_ADAPTER_VERSION
from .models import NormalizedCorporateAction, PriceHistoryRow, RawCorporateAction
from .utils import (
    SOURCE_PRIORITIES,
    ascii_fold,
    canonical_event_key,
    first_vnd_amount_from_text,
    parse_date,
    parse_decimal,
    parse_vnd_amount,
    percent_ratio_from_text,
    ratio_from_pair_text,
    stable_payload_hash,
)


def parse_ssi_history_window(
    symbol: str,
    payload: dict[str, Any],
    instrument_type: str = "equity",
    organ_code: str | None = None,
    com_group_code: str | None = None,
) -> list[PriceHistoryRow]:
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        return []

    times = data.get("t") or []
    if not isinstance(times, list):
        return []

    rows: list[PriceHistoryRow] = []
    for index, raw_ts in enumerate(times):
        trading_date = parse_date(raw_ts)
        if trading_date is None:
            continue

        close_price = _array_float(data, "c", index)
        if close_price is None:
            continue

        open_price = _array_float(data, "o", index)
        high_price = _array_float(data, "h", index)
        low_price = _array_float(data, "l", index)
        data_status = "success" if None not in (open_price, high_price, low_price) else "partial"

        rows.append(
            PriceHistoryRow(
                symbol=symbol.upper(),
                instrument_type=instrument_type,
                organ_code=organ_code,
                trading_date=trading_date,
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                volume=_array_float(data, "v", index),
                com_group_code=com_group_code,
                data_status=data_status,
            )
        )

    return sorted(rows, key=lambda row: row.trading_date)


def adapt_ssi_corporate_action(
    payload: dict[str, Any],
    *,
    adapter_version: str = DEFAULT_ADAPTER_VERSION,
) -> tuple[RawCorporateAction, NormalizedCorporateAction]:
    symbol = str(payload.get("symbol") or "").strip().upper()
    event_code = _clean_text(payload.get("eventListCode") or payload.get("eventCode"))
    event_name = _clean_text(payload.get("eventName"))
    event_title = _clean_text(payload.get("eventTitle"))
    description = _clean_text(payload.get("eventDescription"))
    action_type = classify_ssi_action(event_code, event_name, event_title, description)
    exright_date = parse_date(payload.get("exrightDate"))
    record_date = parse_date(payload.get("recordDate"))
    issue_date = parse_date(payload.get("issueDate"))
    public_date = parse_date(payload.get("publicDate"))
    payload_hash = stable_payload_hash(payload)

    raw = RawCorporateAction(
        source="ssi",
        provider_event_id=_provider_event_id(payload),
        provider_symbol=symbol or None,
        symbol=symbol,
        exchange=_clean_text(payload.get("exchange")),
        provider_event_code=event_code,
        event_list_code=event_code,
        event_name=event_name,
        event_title=event_title,
        public_date=public_date,
        issue_date=issue_date,
        exright_date=exright_date,
        record_date=record_date,
        value_text=_clean_text(payload.get("value")),
        ratio_text=_clean_text(payload.get("ratio")),
        raw_event_description=description,
        raw_payload=payload,
        payload_hash=payload_hash,
        adapter_version=adapter_version,
    )

    cash_amount_vnd = _cash_amount_for_action(action_type, payload, event_title, description)
    stock_ratio = _stock_ratio_for_action(action_type, payload, event_title, description)
    rights_ratio = _rights_ratio_for_action(action_type, payload, event_title, description)
    rights_issue_price_vnd = _rights_price_for_action(action_type, event_title, description)
    parse_status, parse_confidence = _parse_quality(
        action_type,
        cash_amount_vnd,
        stock_ratio,
        rights_ratio,
        rights_issue_price_vnd,
    )
    is_price_adjusting = action_type in {"cash_dividend", "stock_dividend", "bonus_issue", "rights_issue"}

    normalized = NormalizedCorporateAction(
        canonical_event_key=canonical_event_key(
            symbol=symbol,
            action_type=action_type,
            exright_date=exright_date,
            record_date=record_date,
            payment_or_issue_date=issue_date,
            cash_amount_vnd=cash_amount_vnd,
            stock_ratio=stock_ratio,
            rights_ratio=rights_ratio,
            rights_issue_price_vnd=rights_issue_price_vnd,
            event_code=event_code,
            provider_event_id=raw.provider_event_id,
        ),
        symbol=symbol,
        action_type=action_type,
        event_code=event_code,
        event_name=event_name,
        event_title=event_title,
        exright_date=exright_date,
        record_date=record_date,
        payment_or_issue_date=issue_date,
        public_date=public_date,
        cash_amount_vnd=cash_amount_vnd,
        stock_ratio=stock_ratio,
        rights_ratio=rights_ratio,
        rights_issue_price_vnd=rights_issue_price_vnd,
        is_price_adjusting=is_price_adjusting,
        source="ssi",
        source_priority=SOURCE_PRIORITIES["ssi"],
        parser_version=adapter_version,
        parse_confidence=parse_confidence,
        parse_status=parse_status,
        raw_payload_hash=payload_hash,
    )
    return raw, normalized


def classify_ssi_action(
    event_code: str | None,
    event_name: str | None,
    event_title: str | None,
    description: str | None = None,
) -> str:
    code = (event_code or "").upper()
    text = " ".join(part for part in [event_name, event_title, description] if part).lower()
    normalized = _strip_vietnamese(text)

    if code == "DIV":
        return "cash_dividend"
    if code == "ISS":
        if "tra co tuc" in normalized or "co tuc bang co phieu" in normalized:
            return "stock_dividend"
        if (
            "co phieu thuong" in normalized
            or "tra co phieu thuong" in normalized
            or "phat hanh co thuong" in normalized
            or "tang von tu nguon von chu so huu" in normalized
            or "tang von dieu le tu nguon von chu so huu" in normalized
        ):
            return "bonus_issue"
        if "quyen mua" in normalized or re.search(r"\bgia(?:\s+phat\s+hanh)?\b", normalized) or "phat hanh cho co dong hien huu" in normalized:
            return "rights_issue"
        return "stock_dividend"
    if code == "TS":
        if "huy" in normalized:
            return "treasury_cancelled"
        if "hoan tat" in normalized or "ket qua" in normalized:
            return "treasury_buy_completed"
        return "treasury_buy_registered"
    if code == "AIS":
        if "huy niem yet" in normalized or "delist" in normalized:
            return "delisting"
        return "additional_listing"
    if code == "AGME":
        return "agm"
    if code == "EGME":
        return "egm"
    if code == "BOME":
        return "board_resolution"
    if code in {"KQQY", "KQCT"}:
        return "financial_report"
    if code.startswith("DD"):
        return "insider_transaction"
    if "esop" in normalized:
        return "esop_policy"
    return "other"


def _array_float(data: dict[str, Any], key: str, index: int) -> float | None:
    values = data.get(key) or []
    if not isinstance(values, list) or index >= len(values):
        return None
    value = parse_decimal(values[index])
    return float(value) if value is not None else None


def _clean_text(value: Any) -> str | None:
    if value in (None, ""):
        return None
    return str(value).strip() or None


def _provider_event_id(payload: dict[str, Any]) -> str | None:
    for key in ("eventId", "id", "eventID"):
        value = payload.get(key)
        if value not in (None, ""):
            return str(value)
    return None


def _cash_amount_for_action(
    action_type: str,
    payload: dict[str, Any],
    event_title: str | None,
    description: str | None,
) -> Decimal | None:
    if action_type != "cash_dividend":
        return None
    text_amount = _first_plain_cash_amount(event_title, description)
    payload_amount = parse_vnd_amount(payload.get("value"))
    if payload_amount is not None and payload_amount > Decimal("100000") and text_amount is not None:
        return text_amount
    return payload_amount or text_amount


def _stock_ratio_for_action(
    action_type: str,
    payload: dict[str, Any],
    event_title: str | None,
    description: str | None,
) -> Decimal | None:
    if action_type not in {"stock_dividend", "bonus_issue"}:
        return None
    return parse_decimal(payload.get("ratio")) or ratio_from_pair_text(event_title, description) or percent_ratio_from_text(event_title, description)


def _rights_ratio_for_action(
    action_type: str,
    payload: dict[str, Any],
    event_title: str | None,
    description: str | None,
) -> Decimal | None:
    if action_type != "rights_issue":
        return None
    return ratio_from_pair_text(event_title, description) or parse_decimal(payload.get("ratio"))


def _rights_price_for_action(action_type: str, event_title: str | None, description: str | None) -> Decimal | None:
    if action_type != "rights_issue":
        return None
    return first_vnd_amount_from_text(event_title, description)


def _first_plain_cash_amount(*texts: str | None) -> Decimal | None:
    for text in texts:
        if not text:
            continue
        folded = ascii_fold(text).lower()
        match = re.search(
            r"(?:tien|bang tien|duoc nhan|nhan)?\s*([0-9][0-9.,]*)\s*(?:dong|vnd)\s*(?:/|moi|tren|cho|mot|1|\b)",
            folded,
            flags=re.I,
        )
        if match:
            return parse_vnd_amount(match.group(1))
    return None


def _parse_quality(
    action_type: str,
    cash_amount_vnd: Decimal | None,
    stock_ratio: Decimal | None,
    rights_ratio: Decimal | None,
    rights_issue_price_vnd: Decimal | None,
) -> tuple[str, Decimal]:
    if action_type == "cash_dividend" and cash_amount_vnd is None:
        return "needs_review", Decimal("0.4")
    if action_type in {"stock_dividend", "bonus_issue"} and stock_ratio is None:
        return "needs_review", Decimal("0.4")
    if action_type == "rights_issue" and (rights_ratio is None or rights_issue_price_vnd is None):
        return "needs_review", Decimal("0.35")
    if action_type in {"cash_dividend", "stock_dividend", "bonus_issue", "rights_issue"}:
        return "parsed", Decimal("0.95")
    return "parsed", Decimal("0.8")


def _strip_vietnamese(value: str) -> str:
    return ascii_fold(value)
