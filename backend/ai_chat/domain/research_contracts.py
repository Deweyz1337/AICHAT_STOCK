"""Pure, versioned contracts for bounded asynchronous research jobs.

These objects describe requests, budgets, plans and execution snapshots. They
do not authorize source access, accept evidence, publish artifacts or persist
job state.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


POLICY_VERSION = "r4-internal-hard-caps/v1"
REQUEST_SCHEMA_VERSION = "research-request/v1"
BUDGET_SCHEMA_VERSION = "research-budget/v1"
PLAN_SCHEMA_VERSION = "research-plan/v1"
RUN_SCHEMA_VERSION = "research-run/v1"
CHECKPOINT_SCHEMA_VERSION = "research-checkpoint/v1"

_REQUEST_KEYS = frozenset({
    "schema_version", "request_id", "idempotency_key", "question",
    "entity_ids", "as_of", "period_start", "period_end", "answer_kind",
    "horizon_months", "locale", "timezone",
})
_BUDGET_KEYS = frozenset({
    "schema_version", "policy_version", "max_steps", "max_tool_calls",
    "max_search_calls", "max_llm_calls", "max_input_tokens",
    "max_output_tokens", "deadline", "finalization_llm_calls",
    "finalization_input_tokens", "finalization_output_tokens",
})
_USAGE_KEYS = frozenset({
    "tool_calls", "search_calls", "llm_calls", "input_tokens", "output_tokens",
})
_STEP_KEYS = frozenset({"step_id", "kind", "obligation_ids", "depends_on", "allocation"})
_GAP_KEYS = frozenset({"obligation_id", "reason_code"})
_PLAN_KEYS = frozenset({
    "schema_version", "plan_id", "version", "request_hash", "policy_version",
    "budget", "root_obligation_ids", "steps", "unmet_obligations",
})
_RUN_KEYS = frozenset({
    "schema_version", "run_id", "request_hash", "plan_version", "state",
    "cancellation_epoch", "cancel_requested", "answer_state",
})
_CHECKPOINT_KEYS = frozenset({
    "schema_version", "run_id", "request_hash", "plan_version",
    "cancellation_epoch", "completed_step_ids", "usage",
})

_REQUEST_ANSWER_KINDS = frozenset({"factual_memo", "directional_outlook"})
_LOCALES = frozenset({"vi", "en", "zh-CN", "zh-TW"})
_STEP_KINDS = frozenset({"retrieve", "synthesize", "verify", "finalize"})
_GAP_REASONS = frozenset({
    "unavailable_source", "unsupported_scope", "source_forbidden",
    "dependency_error", "insufficient_evidence",
})
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_RFC3339_DATETIME_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}"
    r"(?:\.\d{1,6})?(?:[Zz]|[+-]\d{2}:\d{2})$"
)


class ResearchContractError(ValueError):
    """Validation or policy failure with a stable machine-readable code."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


def _fail(code: str, message: str) -> None:
    raise ResearchContractError(code, message)


def _require(condition: bool, code: str, message: str) -> None:
    if not condition:
        _fail(code, message)


def _exact_str(value: object, field_name: str, code: str = "invalid_field") -> str:
    _require(type(value) is str, code, f"{field_name} must be a string")
    return value  # type: ignore[return-value]


def _text(value: object, field_name: str, *, max_length: int | None = None,
          identifier: bool = False, code: str = "invalid_field") -> str:
    result = _exact_str(value, field_name, code)
    _require(bool(result.strip()), code, f"{field_name} must not be blank")
    if identifier:
        _require(result == result.strip(), code, f"{field_name} must not have surrounding whitespace")
    if max_length is not None:
        _require(len(result) <= max_length, code, f"{field_name} exceeds {max_length} characters")
    return result


def _integer(value: object, field_name: str, *, minimum: int | None = None,
             maximum: int | None = None, code: str = "invalid_field") -> int:
    _require(type(value) is int, code, f"{field_name} must be an integer")
    number = value  # type: ignore[assignment]
    if minimum is not None:
        _require(number >= minimum, code, f"{field_name} must be at least {minimum}")
    if maximum is not None:
        _require(number <= maximum, code, f"{field_name} must be at most {maximum}")
    return number


def _bool(value: object, field_name: str, code: str = "invalid_field") -> bool:
    _require(type(value) is bool, code, f"{field_name} must be a boolean")
    return value  # type: ignore[return-value]


def _date(value: object, field_name: str, code: str = "invalid_field") -> date:
    _require(type(value) is date, code, f"{field_name} must be a date")
    return value  # type: ignore[return-value]


def _aware_datetime(value: object, field_name: str, code: str = "invalid_field") -> datetime:
    _require(type(value) is datetime, code, f"{field_name} must be a datetime")
    try:
        offset = value.utcoffset()  # type: ignore[union-attr]
    except (TypeError, ValueError, OverflowError):
        _fail(code, f"{field_name} must have a valid UTC offset")
    _require(offset is not None, code, f"{field_name} must be timezone-aware")
    try:
        value.astimezone(timezone.utc)  # type: ignore[union-attr]
    except (TypeError, ValueError, OverflowError):
        _fail(code, f"{field_name} must have a UTC-representable instant")
    return value  # type: ignore[return-value]


def _enum(value: object, enum_type: type[Enum], field_name: str,
          code: str = "invalid_field") -> Enum:
    _require(type(value) is enum_type, code, f"{field_name} must be a {enum_type.__name__} member")
    return value  # type: ignore[return-value]


def _tuple(value: object, field_name: str, code: str = "invalid_field") -> tuple[Any, ...]:
    _require(type(value) is tuple, code, f"{field_name} must be a tuple")
    return value  # type: ignore[return-value]


def _string_tuple(value: object, field_name: str, *, max_item_length: int = 128,
                  nonempty: bool = False, unique: bool = False,
                  identifiers: bool = True, code: str = "invalid_field") -> tuple[str, ...]:
    items = _tuple(value, field_name, code)
    validated = tuple(
        _text(item, f"{field_name} item", max_length=max_item_length,
              identifier=identifiers, code=code)
        for item in items
    )
    if nonempty:
        _require(bool(validated), code, f"{field_name} must not be empty")
    if unique:
        _require(len(set(validated)) == len(validated), code, f"{field_name} values must be unique")
    return validated


def _hash(value: object, field_name: str, code: str = "invalid_field") -> str:
    result = _exact_str(value, field_name, code)
    _require(_HASH_RE.fullmatch(result) is not None, code, f"{field_name} must be 64 lowercase hexadecimal characters")
    return result


def _wire_object(value: object, expected_keys: frozenset[str], field_name: str) -> dict[str, Any]:
    _require(type(value) is dict, "invalid_shape", f"{field_name} must be a JSON object")
    actual = frozenset(value.keys())  # type: ignore[union-attr]
    _require(actual == expected_keys, "invalid_shape", f"{field_name} has missing or unknown fields")
    return value  # type: ignore[return-value]


def _wire_version(data: dict[str, Any], expected: str) -> None:
    version = data.get("schema_version")
    _require(type(version) is str, "invalid_shape", "schema_version is required and must be a string")
    _require(version == expected, "unsupported_version", f"unsupported schema version: {version!r}")


def _wire_array(value: object, field_name: str) -> list[Any]:
    _require(type(value) is list, "invalid_field", f"{field_name} must be a JSON array")
    return value  # type: ignore[return-value]


def _wire_date(value: object, field_name: str) -> date:
    raw = _exact_str(value, field_name)
    try:
        parsed = date.fromisoformat(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ResearchContractError("invalid_field", f"{field_name} must be YYYY-MM-DD") from exc
    _require(parsed.isoformat() == raw, "invalid_field", f"{field_name} must be canonical YYYY-MM-DD")
    return parsed


def _wire_datetime(value: object, field_name: str) -> datetime:
    raw = _exact_str(value, field_name)
    _require(_RFC3339_DATETIME_RE.fullmatch(raw) is not None, "invalid_field",
             f"{field_name} must use RFC3339 date-time syntax with an offset")
    parse_value = raw[:-1] + "+00:00" if raw[-1] in {"Z", "z"} else raw
    try:
        parsed = datetime.fromisoformat(parse_value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ResearchContractError("invalid_field", f"{field_name} must be an ISO datetime with an offset") from exc
    return _aware_datetime(parsed, field_name)


def _wire_string_array(value: object, field_name: str) -> tuple[str, ...]:
    array = _wire_array(value, field_name)
    return tuple(_exact_str(item, f"{field_name} item") for item in array)


def _utc_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _hash_total(value: object, field_name: str, code: str = "invalid_field") -> int:
    return _integer(value, field_name, minimum=0, code=code)


@dataclass(frozen=True)
class ResearchRequest:
    request_id: str
    idempotency_key: str
    question: str
    entity_ids: tuple[str, ...]
    as_of: date
    period_start: date
    period_end: date
    answer_kind: str = "factual_memo"
    horizon_months: int | None = None
    locale: str = "vi"
    timezone: str = "Asia/Ho_Chi_Minh"

    def __post_init__(self) -> None:
        _text(self.request_id, "request_id", max_length=128, identifier=True, code="invalid_request")
        _text(self.idempotency_key, "idempotency_key", max_length=128, identifier=True, code="invalid_request")
        _text(self.question, "question", max_length=4000, code="invalid_request")
        entities = _string_tuple(self.entity_ids, "entity_ids", max_item_length=128,
                                 nonempty=True, unique=True, code="invalid_request")
        _require(1 <= len(entities) <= 4, "invalid_request", "entity_ids must contain 1 to 4 entities")
        _date(self.as_of, "as_of", "invalid_request")
        _date(self.period_start, "period_start", "invalid_request")
        _date(self.period_end, "period_end", "invalid_request")
        _require(self.period_start <= self.period_end <= self.as_of,
                 "invalid_request", "period must satisfy period_start <= period_end <= as_of")
        _exact_str(self.answer_kind, "answer_kind", "invalid_request")
        _require(self.answer_kind in _REQUEST_ANSWER_KINDS,
                 "invalid_request", "answer_kind is unsupported")
        if self.horizon_months is not None:
            _integer(self.horizon_months, "horizon_months", code="invalid_request")
        if self.answer_kind == "factual_memo":
            _require(self.horizon_months is None, "invalid_request", "factual_memo must not have a horizon")
        else:
            _require(len(entities) == 1, "invalid_request", "directional_outlook requires exactly one entity")
            _require(self.horizon_months is not None and 1 <= self.horizon_months <= 24,
                     "invalid_request", "directional_outlook horizon must be 1 to 24 months")
        _exact_str(self.locale, "locale", "invalid_request")
        _require(self.locale in _LOCALES, "invalid_request", "locale is unsupported")
        timezone_name = _text(self.timezone, "timezone", identifier=True, code="invalid_request")
        try:
            ZoneInfo(timezone_name)
        except (ZoneInfoNotFoundError, ValueError, TypeError) as exc:
            raise ResearchContractError("invalid_request", "timezone must be a valid IANA time zone") from exc

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": REQUEST_SCHEMA_VERSION,
            "request_id": self.request_id,
            "idempotency_key": self.idempotency_key,
            "question": self.question,
            "entity_ids": list(self.entity_ids),
            "as_of": self.as_of.isoformat(),
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "answer_kind": self.answer_kind,
            "horizon_months": self.horizon_months,
            "locale": self.locale,
            "timezone": self.timezone,
        }

    @classmethod
    def from_dict(cls, value: object) -> ResearchRequest:
        data = _wire_object(value, _REQUEST_KEYS, "research request")
        _wire_version(data, REQUEST_SCHEMA_VERSION)
        entities = _wire_string_array(data["entity_ids"], "entity_ids")
        horizon = data["horizon_months"]
        if horizon is not None:
            horizon = _integer(horizon, "horizon_months")
        try:
            return cls(
                request_id=data["request_id"],
                idempotency_key=data["idempotency_key"],
                question=data["question"],
                entity_ids=entities,
                as_of=_wire_date(data["as_of"], "as_of"),
                period_start=_wire_date(data["period_start"], "period_start"),
                period_end=_wire_date(data["period_end"], "period_end"),
                answer_kind=data["answer_kind"],
                horizon_months=horizon,
                locale=data["locale"],
                timezone=data["timezone"],
            )
        except ResearchContractError:
            raise
        except (TypeError, KeyError, ValueError, OverflowError) as exc:
            raise ResearchContractError("invalid_field", "research request contains an invalid field") from exc


def canonical_request_hash(request: ResearchRequest) -> str:
    _require(type(request) is ResearchRequest, "invalid_field", "request must be a ResearchRequest")
    canonical = request.to_dict()
    canonical.pop("request_id")
    canonical.pop("idempotency_key")
    canonical["entity_ids"] = sorted(canonical["entity_ids"])
    payload = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def check_request_identity(existing_hash: object, incoming_request: ResearchRequest) -> str:
    existing = _hash(existing_hash, "existing_hash", "request_conflict")
    incoming = canonical_request_hash(incoming_request)
    if existing != incoming:
        _fail("request_conflict", "idempotency key is already bound to a different request")
    return "duplicate"


@dataclass(frozen=True)
class ResearchBudget:
    policy_version: str
    max_steps: int
    max_tool_calls: int
    max_search_calls: int
    max_llm_calls: int
    max_input_tokens: int
    max_output_tokens: int
    deadline: datetime
    finalization_llm_calls: int
    finalization_input_tokens: int
    finalization_output_tokens: int

    def __post_init__(self) -> None:
        _exact_str(self.policy_version, "policy_version", "invalid_budget")
        _require(self.policy_version == POLICY_VERSION, "invalid_budget", "unsupported research budget policy")
        _integer(self.max_steps, "max_steps", minimum=1, maximum=32, code="invalid_budget")
        _integer(self.max_tool_calls, "max_tool_calls", minimum=0, maximum=128, code="invalid_budget")
        _integer(self.max_search_calls, "max_search_calls", minimum=0, maximum=32, code="invalid_budget")
        _integer(self.max_llm_calls, "max_llm_calls", minimum=1, maximum=16, code="invalid_budget")
        _integer(self.max_input_tokens, "max_input_tokens", minimum=1, maximum=1_000_000, code="invalid_budget")
        _integer(self.max_output_tokens, "max_output_tokens", minimum=1, maximum=100_000, code="invalid_budget")
        _aware_datetime(self.deadline, "deadline", "invalid_budget")
        _integer(self.finalization_llm_calls, "finalization_llm_calls", minimum=1, code="invalid_budget")
        _integer(self.finalization_input_tokens, "finalization_input_tokens", minimum=1, code="invalid_budget")
        _integer(self.finalization_output_tokens, "finalization_output_tokens", minimum=1, code="invalid_budget")
        _require(self.finalization_llm_calls <= self.max_llm_calls,
                 "invalid_budget", "finalization_llm_calls exceeds max_llm_calls")
        _require(self.finalization_input_tokens <= self.max_input_tokens,
                 "invalid_budget", "finalization_input_tokens exceeds max_input_tokens")
        _require(self.finalization_output_tokens <= self.max_output_tokens,
                 "invalid_budget", "finalization_output_tokens exceeds max_output_tokens")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": BUDGET_SCHEMA_VERSION,
            "policy_version": self.policy_version,
            "max_steps": self.max_steps,
            "max_tool_calls": self.max_tool_calls,
            "max_search_calls": self.max_search_calls,
            "max_llm_calls": self.max_llm_calls,
            "max_input_tokens": self.max_input_tokens,
            "max_output_tokens": self.max_output_tokens,
            "deadline": _utc_iso(self.deadline),
            "finalization_llm_calls": self.finalization_llm_calls,
            "finalization_input_tokens": self.finalization_input_tokens,
            "finalization_output_tokens": self.finalization_output_tokens,
        }

    @classmethod
    def from_dict(cls, value: object) -> ResearchBudget:
        data = _wire_object(value, _BUDGET_KEYS, "research budget")
        _wire_version(data, BUDGET_SCHEMA_VERSION)
        integer_fields = (
            "max_steps", "max_tool_calls", "max_search_calls", "max_llm_calls",
            "max_input_tokens", "max_output_tokens", "finalization_llm_calls",
            "finalization_input_tokens", "finalization_output_tokens",
        )
        values = {name: _integer(data[name], name) for name in integer_fields}
        try:
            return cls(
                policy_version=data["policy_version"],
                deadline=_wire_datetime(data["deadline"], "deadline"),
                **values,
            )
        except ResearchContractError:
            raise
        except (TypeError, KeyError, ValueError, OverflowError) as exc:
            raise ResearchContractError("invalid_field", "research budget contains an invalid field") from exc


@dataclass(frozen=True)
class ResearchUsage:
    tool_calls: int = 0
    search_calls: int = 0
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    def __post_init__(self) -> None:
        for name in ("tool_calls", "search_calls", "llm_calls", "input_tokens", "output_tokens"):
            _integer(getattr(self, name), name, minimum=0, code="invalid_usage")

    def to_dict(self) -> dict[str, int]:
        return {
            "tool_calls": self.tool_calls,
            "search_calls": self.search_calls,
            "llm_calls": self.llm_calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
        }

    @classmethod
    def from_dict(cls, value: object) -> ResearchUsage:
        data = _wire_object(value, _USAGE_KEYS, "research usage")
        values = {name: _integer(data[name], name) for name in _USAGE_KEYS}
        try:
            return cls(**values)
        except ResearchContractError:
            raise
        except (TypeError, KeyError, ValueError, OverflowError) as exc:
            raise ResearchContractError("invalid_usage", "research usage contains an invalid field") from exc


@dataclass(frozen=True)
class ResearchStep:
    step_id: str
    kind: str
    obligation_ids: tuple[str, ...]
    depends_on: tuple[str, ...]
    allocation: ResearchUsage

    def __post_init__(self) -> None:
        _text(self.step_id, "step_id", max_length=128, identifier=True, code="invalid_step")
        _exact_str(self.kind, "kind", "invalid_step")
        _require(self.kind in _STEP_KINDS, "invalid_step", "step kind is unsupported")
        obligations = _string_tuple(self.obligation_ids, "obligation_ids", nonempty=True, unique=True,
                                    code="invalid_step")
        dependencies = _string_tuple(self.depends_on, "depends_on", unique=True,
                                     code="invalid_step")
        _require(len(obligations) <= 16, "invalid_step", "a step may reference at most 16 obligations")
        _require(len(dependencies) <= 32, "invalid_step", "a step may have at most 32 dependencies")
        _require(self.step_id not in dependencies, "invalid_step", "a step cannot depend on itself")
        _require(type(self.allocation) is ResearchUsage, "invalid_step", "allocation must be ResearchUsage")
        if self.kind != "retrieve":
            _require(self.allocation.tool_calls == 0 and self.allocation.search_calls == 0,
                     "invalid_step", "only retrieve steps may allocate tool or search calls")
        if self.kind in {"synthesize", "verify"}:
            _require(self.allocation.llm_calls >= 1,
                     "invalid_step", "synthesize and verify steps must allocate an LLM call")

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "kind": self.kind,
            "obligation_ids": list(self.obligation_ids),
            "depends_on": list(self.depends_on),
            "allocation": self.allocation.to_dict(),
        }

    @classmethod
    def from_dict(cls, value: object) -> ResearchStep:
        data = _wire_object(value, _STEP_KEYS, "research step")
        try:
            return cls(
                step_id=data["step_id"],
                kind=data["kind"],
                obligation_ids=_wire_string_array(data["obligation_ids"], "obligation_ids"),
                depends_on=_wire_string_array(data["depends_on"], "depends_on"),
                allocation=ResearchUsage.from_dict(data["allocation"]),
            )
        except ResearchContractError:
            raise
        except (TypeError, KeyError, ValueError, OverflowError) as exc:
            raise ResearchContractError("invalid_step", "research step contains an invalid field") from exc


@dataclass(frozen=True)
class ResearchGap:
    obligation_id: str
    reason_code: str

    def __post_init__(self) -> None:
        _text(self.obligation_id, "obligation_id", max_length=128, identifier=True, code="invalid_gap")
        _exact_str(self.reason_code, "reason_code", "invalid_gap")
        _require(self.reason_code in _GAP_REASONS, "invalid_gap", "gap reason_code is unsupported")

    def to_dict(self) -> dict[str, str]:
        return {"obligation_id": self.obligation_id, "reason_code": self.reason_code}

    @classmethod
    def from_dict(cls, value: object) -> ResearchGap:
        data = _wire_object(value, _GAP_KEYS, "research gap")
        try:
            return cls(obligation_id=data["obligation_id"], reason_code=data["reason_code"])
        except ResearchContractError:
            raise
        except (TypeError, KeyError, ValueError, OverflowError) as exc:
            raise ResearchContractError("invalid_gap", "research gap contains an invalid field") from exc


def _usage_sum(items: tuple[ResearchUsage, ...]) -> ResearchUsage:
    return ResearchUsage(
        tool_calls=sum(item.tool_calls for item in items),
        search_calls=sum(item.search_calls for item in items),
        llm_calls=sum(item.llm_calls for item in items),
        input_tokens=sum(item.input_tokens for item in items),
        output_tokens=sum(item.output_tokens for item in items),
    )


@dataclass(frozen=True)
class ResearchPlan:
    plan_id: str
    version: int
    request_hash: str
    policy_version: str
    budget: ResearchBudget
    root_obligation_ids: tuple[str, ...]
    steps: tuple[ResearchStep, ...]
    unmet_obligations: tuple[ResearchGap, ...] = ()

    def __post_init__(self) -> None:
        _text(self.plan_id, "plan_id", max_length=128, identifier=True, code="invalid_plan")
        _integer(self.version, "version", minimum=1, code="invalid_plan")
        _hash(self.request_hash, "request_hash", "invalid_plan")
        _exact_str(self.policy_version, "policy_version", "invalid_plan")
        _require(self.policy_version == POLICY_VERSION, "invalid_plan", "unsupported research plan policy")
        _require(type(self.budget) is ResearchBudget, "invalid_plan", "budget must be ResearchBudget")
        _require(self.budget.policy_version == self.policy_version,
                 "invalid_plan", "plan and budget policy versions must match")
        roots = _string_tuple(self.root_obligation_ids, "root_obligation_ids", unique=True,
                              code="invalid_plan")
        _require(1 <= len(roots) <= 16, "invalid_plan", "root_obligation_ids must contain 1 to 16 ids")
        root_set = set(roots)
        steps = _tuple(self.steps, "steps", "invalid_plan")
        _require(1 <= len(steps) <= self.budget.max_steps,
                 "invalid_plan", "steps must be within the budget max_steps")
        _require(all(type(step) is ResearchStep for step in steps),
                 "invalid_plan", "steps must contain ResearchStep values")
        step_by_id: dict[str, ResearchStep] = {}
        for step in steps:
            _require(step.step_id not in step_by_id, "invalid_plan", "step ids must be unique")
            step_by_id[step.step_id] = step
            _require(set(step.obligation_ids).issubset(root_set),
                     "invalid_plan", "steps may reference only root obligations")
        for step in steps:
            _require(set(step.depends_on).issubset(step_by_id),
                     "invalid_plan", f"step {step.step_id!r} has a missing dependency")

        finalize_steps = tuple(step for step in steps if step.kind == "finalize")
        _require(len(finalize_steps) == 1, "invalid_plan", "a plan must contain exactly one finalize step")
        finalizer = finalize_steps[0]

        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(step_id: str) -> set[str]:
            if step_id in visiting:
                _fail("invalid_plan", "step dependency graph must be acyclic")
            if step_id in visited:
                return set()
            visiting.add(step_id)
            ancestors: set[str] = set()
            for dependency in step_by_id[step_id].depends_on:
                ancestors.add(dependency)
                ancestors.update(visit(dependency))
            visiting.remove(step_id)
            visited.add(step_id)
            return ancestors

        finalize_ancestors = visit(finalizer.step_id)
        for step in steps:
            visit(step.step_id)
        nonfinal_ids = {step.step_id for step in steps if step.kind != "finalize"}
        _require(nonfinal_ids.issubset(finalize_ancestors), "invalid_plan",
                 "every non-finalize step must be a transitive dependency of finalize")

        gaps = _tuple(self.unmet_obligations, "unmet_obligations", "invalid_plan")
        _require(all(type(gap) is ResearchGap for gap in gaps),
                 "invalid_plan", "unmet_obligations must contain ResearchGap values")
        gap_ids = tuple(gap.obligation_id for gap in gaps)
        _require(len(set(gap_ids)) == len(gap_ids), "invalid_plan", "gap obligation ids must be unique")
        _require(set(gap_ids).issubset(root_set), "invalid_plan", "gaps may reference only root obligations")
        covered = {
            obligation_id
            for step in steps if step.kind != "finalize"
            for obligation_id in step.obligation_ids
        }
        unmet = set(gap_ids)
        _require(covered.isdisjoint(unmet), "invalid_plan", "covered and unmet roots must be disjoint")
        _require(covered | unmet == root_set, "invalid_plan",
                 "each root obligation needs a non-finalize step or an explicit gap")

        allocations = tuple(step.allocation for step in steps)
        total = _usage_sum(allocations)
        nonfinal = _usage_sum(tuple(step.allocation for step in steps if step.kind != "finalize"))
        reserve = self.budget
        _require(finalizer.allocation.llm_calls >= reserve.finalization_llm_calls
                 and finalizer.allocation.input_tokens >= reserve.finalization_input_tokens
                 and finalizer.allocation.output_tokens >= reserve.finalization_output_tokens,
                 "invalid_plan", "finalize allocation must include the protected reserve")
        _require(nonfinal.tool_calls <= reserve.max_tool_calls
                 and nonfinal.search_calls <= reserve.max_search_calls
                 and nonfinal.llm_calls <= reserve.max_llm_calls - reserve.finalization_llm_calls
                 and nonfinal.input_tokens <= reserve.max_input_tokens - reserve.finalization_input_tokens
                 and nonfinal.output_tokens <= reserve.max_output_tokens - reserve.finalization_output_tokens,
                 "invalid_plan", "non-finalize allocations consume the finalization reserve")
        _require(total.tool_calls <= reserve.max_tool_calls
                 and total.search_calls <= reserve.max_search_calls
                 and total.llm_calls <= reserve.max_llm_calls
                 and total.input_tokens <= reserve.max_input_tokens
                 and total.output_tokens <= reserve.max_output_tokens,
                 "invalid_plan", "plan allocations exceed a hard budget cap")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": PLAN_SCHEMA_VERSION,
            "plan_id": self.plan_id,
            "version": self.version,
            "request_hash": self.request_hash,
            "policy_version": self.policy_version,
            "budget": self.budget.to_dict(),
            "root_obligation_ids": list(self.root_obligation_ids),
            "steps": [step.to_dict() for step in self.steps],
            "unmet_obligations": [gap.to_dict() for gap in self.unmet_obligations],
        }

    @classmethod
    def from_dict(cls, value: object) -> ResearchPlan:
        data = _wire_object(value, _PLAN_KEYS, "research plan")
        _wire_version(data, PLAN_SCHEMA_VERSION)
        roots = _wire_string_array(data["root_obligation_ids"], "root_obligation_ids")
        step_values = _wire_array(data["steps"], "steps")
        gap_values = _wire_array(data["unmet_obligations"], "unmet_obligations")
        try:
            return cls(
                plan_id=data["plan_id"],
                version=_integer(data["version"], "version"),
                request_hash=data["request_hash"],
                policy_version=data["policy_version"],
                budget=ResearchBudget.from_dict(data["budget"]),
                root_obligation_ids=roots,
                steps=tuple(ResearchStep.from_dict(item) for item in step_values),
                unmet_obligations=tuple(ResearchGap.from_dict(item) for item in gap_values),
            )
        except ResearchContractError:
            raise
        except (TypeError, KeyError, ValueError, OverflowError) as exc:
            raise ResearchContractError("invalid_plan", "research plan contains an invalid field") from exc


class ResearchRunState(str, Enum):
    ACCEPTED = "accepted"
    BUDGET_RESERVED = "budget_reserved"
    QUEUED = "queued"
    RUNNING = "running"
    VALIDATING = "validating"
    PUBLISHING = "publishing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class ResearchAnswerState(str, Enum):
    FULL = "full"
    PARTIAL = "partial"
    INSUFFICIENT = "insufficient"


_TERMINAL_STATES = frozenset({
    ResearchRunState.COMPLETED, ResearchRunState.FAILED,
    ResearchRunState.CANCELLED, ResearchRunState.EXPIRED,
})


@dataclass(frozen=True)
class ResearchRunSnapshot:
    run_id: str
    request_hash: str
    plan_version: int
    state: ResearchRunState = ResearchRunState.ACCEPTED
    cancellation_epoch: int = 0
    cancel_requested: bool = False
    answer_state: ResearchAnswerState | None = None

    def __post_init__(self) -> None:
        _text(self.run_id, "run_id", max_length=128, identifier=True, code="invalid_run")
        _hash(self.request_hash, "request_hash", "invalid_run")
        _integer(self.plan_version, "plan_version", minimum=1, code="invalid_run")
        _enum(self.state, ResearchRunState, "state", "invalid_run")
        _integer(self.cancellation_epoch, "cancellation_epoch", minimum=0, code="invalid_run")
        _bool(self.cancel_requested, "cancel_requested", "invalid_run")
        if self.answer_state is not None:
            _enum(self.answer_state, ResearchAnswerState, "answer_state", "invalid_run")
        _require((self.state is ResearchRunState.COMPLETED) == (self.answer_state is not None),
                 "invalid_run", "only completed runs must carry exactly one answer_state")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": RUN_SCHEMA_VERSION,
            "run_id": self.run_id,
            "request_hash": self.request_hash,
            "plan_version": self.plan_version,
            "state": self.state.value,
            "cancellation_epoch": self.cancellation_epoch,
            "cancel_requested": self.cancel_requested,
            "answer_state": self.answer_state.value if self.answer_state else None,
        }

    @classmethod
    def from_dict(cls, value: object) -> ResearchRunSnapshot:
        data = _wire_object(value, _RUN_KEYS, "research run snapshot")
        _wire_version(data, RUN_SCHEMA_VERSION)
        state_raw = _exact_str(data["state"], "state")
        answer_raw = data["answer_state"]
        if answer_raw is not None:
            answer_raw = _exact_str(answer_raw, "answer_state")
        try:
            return cls(
                run_id=data["run_id"],
                request_hash=data["request_hash"],
                plan_version=_integer(data["plan_version"], "plan_version"),
                state=ResearchRunState(state_raw),
                cancellation_epoch=_integer(data["cancellation_epoch"], "cancellation_epoch"),
                cancel_requested=data["cancel_requested"],
                answer_state=ResearchAnswerState(answer_raw) if answer_raw is not None else None,
            )
        except ResearchContractError:
            raise
        except (TypeError, KeyError, ValueError, OverflowError) as exc:
            raise ResearchContractError("invalid_run", "research run snapshot contains an invalid field") from exc


@dataclass(frozen=True)
class ResearchCheckpoint:
    run_id: str
    request_hash: str
    plan_version: int
    cancellation_epoch: int
    completed_step_ids: tuple[str, ...]
    usage: ResearchUsage

    def __post_init__(self) -> None:
        _text(self.run_id, "run_id", max_length=128, identifier=True, code="invalid_checkpoint")
        _hash(self.request_hash, "request_hash", "invalid_checkpoint")
        _integer(self.plan_version, "plan_version", minimum=1, code="invalid_checkpoint")
        _integer(self.cancellation_epoch, "cancellation_epoch", minimum=0, code="invalid_checkpoint")
        _string_tuple(self.completed_step_ids, "completed_step_ids", unique=True,
                      code="invalid_checkpoint")
        _require(type(self.usage) is ResearchUsage, "invalid_checkpoint", "usage must be ResearchUsage")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": CHECKPOINT_SCHEMA_VERSION,
            "run_id": self.run_id,
            "request_hash": self.request_hash,
            "plan_version": self.plan_version,
            "cancellation_epoch": self.cancellation_epoch,
            "completed_step_ids": list(self.completed_step_ids),
            "usage": self.usage.to_dict(),
        }

    @classmethod
    def from_dict(cls, value: object) -> ResearchCheckpoint:
        data = _wire_object(value, _CHECKPOINT_KEYS, "research checkpoint")
        _wire_version(data, CHECKPOINT_SCHEMA_VERSION)
        try:
            return cls(
                run_id=data["run_id"],
                request_hash=data["request_hash"],
                plan_version=_integer(data["plan_version"], "plan_version"),
                cancellation_epoch=_integer(data["cancellation_epoch"], "cancellation_epoch"),
                completed_step_ids=_wire_string_array(data["completed_step_ids"], "completed_step_ids"),
                usage=ResearchUsage.from_dict(data["usage"]),
            )
        except ResearchContractError:
            raise
        except (TypeError, KeyError, ValueError, OverflowError) as exc:
            raise ResearchContractError("invalid_checkpoint", "research checkpoint contains an invalid field") from exc
