"""Versioned, model-independent request contract for source preparation."""

from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .research_contracts import (
    ResearchContractError,
    ResearchRequest,
    _date,
    _string_tuple,
    _text,
    _wire_date,
    _wire_object,
    _wire_string_array,
    _wire_version,
)


PREPARATION_REQUEST_SCHEMA_VERSION = "research-preparation-request/v2"
PREPARATION_OBJECTIVE_LABELS = {
    "dividends_paid": "Cổ tức đã trả",
    "repayments_of_borrowings": "Tiền trả nợ vay",
    "margin_lending": "Dư nợ cho vay ký quỹ",
    "net_revenue": "Doanh thu thuần",
    "total_assets": "Tổng tài sản",
}
PREPARATION_OBJECTIVE_ORDER = (
    "dividends_paid", "repayments_of_borrowings", "margin_lending", "net_revenue", "total_assets",
)
PREPARATION_REQUEST_KEYS = frozenset({
    "schema_version", "request_id", "idempotency_key", "objective_ids",
    "entity_ids", "as_of", "period_start", "period_end", "locale", "timezone",
})


def _canonical_hash_payload(data):
    import hashlib
    import json

    canonical = dict(data)
    canonical.pop("request_id", None)
    canonical.pop("idempotency_key", None)
    canonical["objective_ids"] = sorted(canonical["objective_ids"])
    canonical["entity_ids"] = sorted(canonical["entity_ids"])
    payload = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ResearchPreparationRequest:
    request_id: str
    idempotency_key: str
    objective_ids: tuple[str, ...]
    entity_ids: tuple[str, ...]
    as_of: date
    period_start: date
    period_end: date
    locale: str = "vi"
    timezone: str = "Asia/Ho_Chi_Minh"

    def __post_init__(self):
        _text(self.request_id, "request_id", max_length=128, identifier=True, code="invalid_request")
        _text(self.idempotency_key, "idempotency_key", max_length=128, identifier=True, code="invalid_request")
        objectives = _string_tuple(self.objective_ids, "objective_ids", max_item_length=64,
                                   nonempty=True, unique=True, code="invalid_request")
        if not 1 <= len(objectives) <= 3 or any(item not in PREPARATION_OBJECTIVE_LABELS for item in objectives):
            raise ResearchContractError("unsupported_scope", "Select one to three server-approved objectives")
        entities = _string_tuple(self.entity_ids, "entity_ids", max_item_length=128,
                                 nonempty=True, unique=True, code="invalid_request")
        if not 1 <= len(entities) <= 2:
            raise ResearchContractError("unsupported_scope", "Select one or two entities")
        _date(self.as_of, "as_of", "invalid_request")
        _date(self.period_start, "period_start", "invalid_request")
        _date(self.period_end, "period_end", "invalid_request")
        if (self.period_start != date(self.period_end.year, 1, 1)
                or self.period_end != date(self.period_end.year, 12, 31)
                or self.period_end > self.as_of):
            raise ResearchContractError("unsupported_scope", "Only completed annual periods are enabled")
        if type(self.locale) is not str or self.locale != "vi":
            raise ResearchContractError("unsupported_scope", "Only Vietnamese source preparation is enabled")
        timezone_name = _text(self.timezone, "timezone", identifier=True, code="invalid_request")
        try:
            ZoneInfo(timezone_name)
        except (ZoneInfoNotFoundError, ValueError, TypeError) as exc:
            raise ResearchContractError("invalid_request", "timezone must be a valid IANA time zone") from exc
        objective_order = {objective_id: index for index, objective_id in enumerate(PREPARATION_OBJECTIVE_ORDER)}
        object.__setattr__(self, "objective_ids", tuple(sorted(objectives, key=objective_order.__getitem__)))
        object.__setattr__(self, "entity_ids", tuple(sorted(entities)))

    @property
    def question(self):
        labels = [PREPARATION_OBJECTIVE_LABELS[item] for item in self.objective_ids]
        return "Chuẩn bị nguồn cho: " + ", ".join(labels) + "."

    def to_dict(self):
        return {
            "schema_version": PREPARATION_REQUEST_SCHEMA_VERSION,
            "request_id": self.request_id,
            "idempotency_key": self.idempotency_key,
            "objective_ids": list(self.objective_ids),
            "entity_ids": list(self.entity_ids),
            "as_of": self.as_of.isoformat(),
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "locale": self.locale,
            "timezone": self.timezone,
        }

    def to_research_request(self):
        """Adapt to the unchanged v1 evidence/source ports for this request only."""
        return ResearchRequest(
            request_id=self.request_id,
            idempotency_key=self.idempotency_key,
            question=self.question,
            entity_ids=self.entity_ids,
            as_of=self.as_of,
            period_start=self.period_start,
            period_end=self.period_end,
            answer_kind="factual_memo",
            horizon_months=None,
            locale=self.locale,
            timezone=self.timezone,
        )

    @classmethod
    def from_dict(cls, value):
        data = _wire_object(value, PREPARATION_REQUEST_KEYS, "research preparation request")
        _wire_version(data, PREPARATION_REQUEST_SCHEMA_VERSION)
        objectives = _wire_string_array(data["objective_ids"], "objective_ids")
        entities = _wire_string_array(data["entity_ids"], "entity_ids")
        try:
            return cls(
                request_id=data["request_id"],
                idempotency_key=data["idempotency_key"],
                objective_ids=objectives,
                entity_ids=entities,
                as_of=_wire_date(data["as_of"], "as_of"),
                period_start=_wire_date(data["period_start"], "period_start"),
                period_end=_wire_date(data["period_end"], "period_end"),
                locale=data["locale"],
                timezone=data["timezone"],
            )
        except ResearchContractError:
            raise
        except (TypeError, KeyError, ValueError, OverflowError) as exc:
            raise ResearchContractError("invalid_request", "research preparation request contains an invalid field") from exc


def canonical_preparation_request_hash(request):
    if type(request) is not ResearchPreparationRequest:
        raise ResearchContractError("invalid_request", "request must be ResearchPreparationRequest")
    return _canonical_hash_payload(request.to_dict())
