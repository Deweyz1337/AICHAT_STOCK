from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

SOURCE_PRIORITIES = {
    "ssi": 100,
    "manual": 200,
}


def json_default(value: Any) -> str:
    if isinstance(value, (date, datetime, Decimal)):
        return str(value)
    return str(value)


def stable_payload_hash(payload: Any) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=json_default)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()

    text = str(value).strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            pass

    try:
        return datetime.fromtimestamp(int(float(text)), tz=VN_TZ).date()
    except (TypeError, ValueError, OverflowError):
        return None


def parse_decimal(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    if isinstance(value, Decimal):
        return value
    text = str(value).strip().replace(",", "")
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


def parse_vnd_amount(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))

    text = str(value).strip()
    if not text:
        return None
    cleaned = re.sub(r"[^\d,.\-]", "", text)
    if not cleaned:
        return None
    # VND amounts in Vietnamese provider text normally use dots/commas as
    # thousands separators rather than decimal separators.
    if "," in cleaned and "." not in cleaned:
        before, after = cleaned.rsplit(",", 1)
        if len(after) == 3 and len(before) <= 3:
            cleaned = f"{before}.{after}"
        elif len(after) > 3 or len(before) > 3:
            cleaned = f"{before}.{after}"
        else:
            cleaned = before + after
    elif "." in cleaned and "," not in cleaned:
        before, after = cleaned.rsplit(".", 1)
        if len(after) == 3 and len(before) <= 3:
            cleaned = before + after
        elif len(after) == 3 and all(len(part) == 3 for part in before.split(".")[1:]):
            cleaned = cleaned.replace(".", "")
    else:
        cleaned = cleaned.replace(".", "").replace(",", "")
    try:
        return Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return None


def first_vnd_amount_from_text(*texts: str | None) -> Decimal | None:
    for text in texts:
        if not text:
            continue
        folded = ascii_fold(text).lower()
        match = re.search(
            r"gia(?:\s+phat\s+hanh)?\s*[:：]?\s*([0-9][0-9.,]*)\s*(?:dong|vnd|d/cp|/cp)",
            folded,
            flags=re.I,
        )
        if match:
            return parse_vnd_amount(match.group(1))
        match = re.search(r"([0-9][0-9.,]*)\s*(?:dong|vnd|d/cp|/cp)", folded, flags=re.I)
        if match:
            return parse_vnd_amount(match.group(1))
    return None


def ratio_from_pair_text(*texts: str | None) -> Decimal | None:
    for text in texts:
        if not text:
            continue
        match = re.search(r"(\d+(?:[.,]\d+)?)\s*:\s*(\d+(?:[.,]\d+)?)", text)
        if not match:
            continue
        base = _parse_ratio_number(match.group(1), counterpart=match.group(2))
        issued = _parse_ratio_number(match.group(2), counterpart=match.group(1))
        if base and issued is not None and base != 0:
            return issued / base
    return None


def percent_ratio_from_text(*texts: str | None) -> Decimal | None:
    for text in texts:
        if not text:
            continue
        match = re.search(r"(\d+(?:[,.]\d+)?)\s*%", text)
        if not match:
            continue
        value = parse_decimal(match.group(1).replace(",", "."))
        if value is not None:
            return value / Decimal("100")
    return None


def _parse_ratio_number(value: str, *, counterpart: str | None = None) -> Decimal | None:
    text = value.strip()
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".")
    elif "," in text:
        text = text.replace(",", ".")
    elif "." in text:
        parts = text.split(".")
        counterpart_text = counterpart or ""
        has_decimal_counterpart = "," in counterpart_text
        if len(parts) > 1 and all(len(part) == 3 for part in parts[1:]) and (len(parts[0]) > 2 or has_decimal_counterpart):
            text = "".join(parts)
    return parse_decimal(text)


def decimal_key(value: Decimal | None) -> str:
    if value is None:
        return ""
    normalized = value.normalize()
    return format(normalized, "f")


def canonical_event_key(
    *,
    symbol: str,
    action_type: str,
    exright_date: date | None,
    record_date: date | None,
    payment_or_issue_date: date | None,
    cash_amount_vnd: Decimal | None = None,
    stock_ratio: Decimal | None = None,
    rights_ratio: Decimal | None = None,
    rights_issue_price_vnd: Decimal | None = None,
    event_code: str | None = None,
    provider_event_id: str | None = None,
) -> str:
    if action_type == "cash_dividend":
        terms = decimal_key(cash_amount_vnd)
    elif action_type in {"stock_dividend", "bonus_issue"}:
        terms = decimal_key(stock_ratio)
    elif action_type == "rights_issue":
        terms = f"{decimal_key(rights_ratio)}@{decimal_key(rights_issue_price_vnd)}"
    else:
        terms = event_code or provider_event_id or ""

    parts = [
        symbol.upper(),
        action_type,
        exright_date.isoformat() if exright_date else "",
        record_date.isoformat() if record_date else "",
        payment_or_issue_date.isoformat() if payment_or_issue_date else "",
        terms,
    ]
    return "|".join(parts)


def ascii_fold(value: str) -> str:
    normalized = unicodedata.normalize("NFD", value)
    without_marks = "".join(char for char in normalized if unicodedata.category(char) != "Mn")
    return without_marks.replace("\u0111", "d").replace("\u0110", "D")
