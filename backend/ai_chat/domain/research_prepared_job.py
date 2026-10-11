"""Strict source-bound v2 research job contracts.

These DTOs keep the native prepared-job identity separate from the older v1
request/plan wire format. They validate structure and hashes; callers still
need a fresh authoritative preparation read to authorize source use.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID

from .research_contracts import (
    POLICY_VERSION,
    ResearchBudget,
    ResearchContractError,
    ResearchGap,
    ResearchPlan,
    ResearchRequest,
    ResearchStep,
    ResearchUsage,
    _aware_datetime,
    _bool,
    _date,
    _hash,
    _integer,
    _string_tuple,
    _text,
    _utc_iso,
    _wire_array,
    _wire_date,
    _wire_datetime,
    _wire_object,
    _wire_string_array,
    _wire_version,
    canonical_request_hash,
)
from .research_evidence import (
    EVIDENCE_POLICY,
    VALIDATOR_VERSION,
    AcceptedEvidence,
    ResearchFinding,
    identifier,
)
from .research_preparation import PREPARATION_SCHEMA_V1, PREPARATION_SCHEMA_V2
from .research_preparation_request import (
    ResearchPreparationRequest,
    canonical_preparation_request_hash,
)

JOB_REQUEST_SCHEMA_VERSION = "research-job-request/v2"
PLAN_SCHEMA_V1 = "research-plan/v1"
PLAN_SCHEMA_V2 = "research-plan/v2"
CLOSED_RECEIPT_SCHEMA_V2 = "research-closed-receipt/v2"
ARTIFACT_SCHEMA_V2 = "research-artifact/v2"
FINALIZATION_MODE = "closed_evidence_selection"
TEST_DOUBLE_PROVENANCE = "test_double"
PROVIDER_PROVENANCE = "provider"
TEST_DOUBLE_MODEL_VERSION = "test-double/closed-evidence-selection/v2"

JOB_REQUEST_KEYS = frozenset(
    {
        "schema_version",
        "request_id",
        "idempotency_key",
        "preparation_id",
        "preparation_content_hash",
        "finalization_mode",
    }
)
BINDING_KEYS = frozenset(
    {
        "preparation_id",
        "preparation_content_hash",
        "preparation_request_hash",
        "original_preparation_schema",
        "source_policy_hash",
        "prepared_bundle_hash",
    }
)
PLAN_V2_KEYS = frozenset(
    {
        "schema_version",
        "plan_id",
        "version",
        "request_hash",
        "policy_version",
        "budget",
        "root_obligation_ids",
        "steps",
        "unmet_obligations",
        "preparation_binding",
        "source_request",
        "source_missing_obligations",
        "finalization_mode",
        "execution_provenance",
        "source_provenance",
    }
)
CLOSED_RECEIPT_V2_KEYS = frozenset(
    {
        "schema_version",
        "run_id",
        "attempt_id",
        "step_id",
        "request_hash",
        "plan_version",
        "plan_content_hash",
        "preparation_binding",
        "binding_hash",
        "closed_evidence_hash",
        "source_missing_obligations",
        "evidence",
        "findings",
        "usage",
        "execution_provenance",
        "source_provenance",
        "provider_calls",
    }
)
ARTIFACT_V2_KEYS = frozenset(
    {
        "schema_version",
        "run_id",
        "request_hash",
        "plan_version",
        "plan_content_hash",
        "as_of",
        "answer_state",
        "findings",
        "evidence",
        "missing_obligations",
        "source_missing_obligations",
        "limitations",
        "model_version",
        "fixture",
        "policy_version",
        "validator_version",
        "preparation_binding",
        "binding_hash",
        "closed_evidence_hash",
        "finalization_mode",
        "execution_provenance",
        "source_provenance",
        "provider_calls",
        "prepared_expires_at",
        "expires_at",
    }
)
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_LEGACY_QUESTION_OBJECTIVES = {
    "Tóm tắt cổ tức đã trả và trích đoạn nguồn.": "dividends_paid",
    "Tóm tắt tiền trả nợ vay và trích đoạn nguồn.": "repayments_of_borrowings",
    "Tóm tắt dư nợ cho vay ký quỹ và trích đoạn nguồn.": "margin_lending",
    "Tóm tắt doanh thu thuần và trích đoạn nguồn.": "net_revenue",
    "Tóm tắt tổng tài sản và trích đoạn nguồn.": "total_assets",
}


def _canonical_json(value: object) -> str:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError, OverflowError) as exc:
        raise ResearchContractError(
            "invalid_shape", "Value is not canonical JSON data"
        ) from exc


def _canonical_hash(value: object) -> str:
    try:
        encoded = _canonical_json(value).encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise ResearchContractError(
            "invalid_shape", "Canonical JSON contains invalid Unicode"
        ) from exc
    return hashlib.sha256(encoded).hexdigest()


def _strict_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ResearchContractError(
                "invalid_shape", f"JSON contains duplicate key: {key}"
            )
        result[key] = value
    return result


def _reject_constant(value: str):
    raise ResearchContractError(
        "invalid_shape", f"JSON contains non-standard constant: {value}"
    )


def loads_strict_research_json(raw: str | bytes) -> object:
    """Parse JSON while rejecting duplicate keys and NaN/Infinity at any depth."""
    if type(raw) is bytes:
        try:
            raw = raw.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise ResearchContractError("invalid_shape", "JSON must use UTF-8") from exc
    if type(raw) is not str:
        raise ResearchContractError(
            "invalid_shape", "JSON input must be text or UTF-8 bytes"
        )
    try:
        return json.loads(
            raw, object_pairs_hook=_strict_pairs, parse_constant=_reject_constant
        )
    except ResearchContractError:
        raise
    except (
        json.JSONDecodeError,
        UnicodeDecodeError,
        TypeError,
        ValueError,
        RecursionError,
    ) as exc:
        raise ResearchContractError("invalid_shape", "JSON input is malformed") from exc


def _canonical_uuid(value: object, name: str) -> str:
    result = _text(value, name, max_length=36, identifier=True, code="invalid_request")
    if not _UUID_RE.fullmatch(result):
        raise ResearchContractError(
            "invalid_request", f"{name} must be a canonical UUID"
        )
    try:
        parsed = UUID(result)
    except (ValueError, AttributeError) as exc:
        raise ResearchContractError(
            "invalid_request", f"{name} must be a canonical UUID"
        ) from exc
    if str(parsed) != result:
        raise ResearchContractError(
            "invalid_request", f"{name} must be a canonical UUID"
        )
    return result


def _provenance(value: object, name: str) -> str:
    result = _text(
        value, name, max_length=32, identifier=True, code="invalid_provenance"
    )
    if result not in {TEST_DOUBLE_PROVENANCE, PROVIDER_PROVENANCE}:
        raise ResearchContractError("invalid_provenance", f"{name} is unsupported")
    return result


def _source_provenance(value: object) -> str:
    result = _text(
        value,
        "source_provenance",
        max_length=32,
        identifier=True,
        code="invalid_provenance",
    )
    if result not in {TEST_DOUBLE_PROVENANCE, "governed_source"}:
        raise ResearchContractError(
            "invalid_provenance", "source_provenance is unsupported"
        )
    return result


def _parse_native_source_request(value: object, binding: PreparationBinding):
    raw = value
    if binding.original_preparation_schema == PREPARATION_SCHEMA_V1:
        if type(value) is ResearchRequest:
            parsed = value
        elif type(value) is dict:
            parsed = ResearchRequest.from_dict(value)
        else:
            raise ResearchContractError(
                "invalid_plan", "V1 source_request has the wrong native type"
            )
        request_hash = canonical_request_hash(parsed)
        native = parsed.to_dict()
        objective_id = _LEGACY_QUESTION_OBJECTIVES.get(parsed.question)
        if objective_id is None:
            raise ResearchContractError(
                "unsupported_scope", "V1 source request is outside the prepared catalog"
            )
        if (
            parsed.answer_kind != "factual_memo"
            or parsed.locale != "vi"
            or not 1 <= len(parsed.entity_ids) <= 2
            or parsed.period_start != date(parsed.period_end.year, 1, 1)
            or parsed.period_end != date(parsed.period_end.year, 12, 31)
        ):
            raise ResearchContractError(
                "unsupported_scope", "V1 source request is outside the prepared scope"
            )
        roots = tuple(
            f"{kind}:{entity}:{objective_id}"
            for entity in parsed.entity_ids
            for kind in ("metric", "excerpt")
        )
    elif binding.original_preparation_schema == PREPARATION_SCHEMA_V2:
        if type(value) is ResearchPreparationRequest:
            parsed = value
        elif type(value) is dict:
            parsed = ResearchPreparationRequest.from_dict(value)
        else:
            raise ResearchContractError(
                "invalid_plan", "V2 source_request has the wrong native type"
            )
        request_hash = canonical_preparation_request_hash(parsed)
        native = parsed.to_dict()
        roots = tuple(
            f"{kind}:{entity}:{objective}"
            for entity in parsed.entity_ids
            for objective in parsed.objective_ids
            for kind in ("metric", "excerpt")
        )
    else:
        raise ResearchContractError(
            "invalid_plan", "Unsupported original preparation schema"
        )
    if (
        type(raw) is dict and raw != native
    ) or request_hash != binding.preparation_request_hash:
        raise ResearchContractError(
            "preparation_conflict", "Native source request differs from its binding"
        )
    return parsed, roots


def _source_request(value: object, binding: PreparationBinding):
    if type(value) not in {ResearchRequest, ResearchPreparationRequest}:
        raise ResearchContractError(
            "invalid_plan", "source_request must be a native immutable request"
        )
    return _parse_native_source_request(value, binding)


def canonical_prepared_job_request_hash(request: ResearchPreparedJobRequest) -> str:
    if type(request) is not ResearchPreparedJobRequest:
        raise ResearchContractError(
            "invalid_request", "request must be ResearchPreparedJobRequest"
        )
    value = request.to_dict()
    value.pop("request_id")
    value.pop("idempotency_key")
    return _canonical_hash(value)


def canonical_closed_evidence_hash(
    evidence: tuple[AcceptedEvidence, ...] | list[AcceptedEvidence],
) -> str:
    if type(evidence) not in {tuple, list} or any(
        type(item) is not AcceptedEvidence for item in evidence
    ):
        raise ResearchContractError(
            "invalid_evidence", "evidence must contain AcceptedEvidence values"
        )
    if len(evidence) > 128:
        raise ResearchContractError(
            "invalid_evidence", "closed evidence exceeds its bounded size"
        )
    _validate_prepared_evidence(evidence)
    ordered = sorted(
        evidence,
        key=lambda item: (
            item.observation.reference.obligation_id,
            item.observation.reference.evidence_id,
        ),
    )
    evidence_ids = [item.observation.reference.evidence_id for item in ordered]
    if len(set(evidence_ids)) != len(evidence_ids):
        raise ResearchContractError(
            "invalid_evidence", "closed evidence IDs must be unique"
        )
    return _canonical_hash([item.to_dict() for item in ordered])


def _validate_prepared_evidence(evidence) -> None:
    for item in evidence:
        reference = item.observation.reference
        if (
            item.grant.fixture
            or reference.source_kind == "fixture"
            or reference.coverage != "exact"
        ):
            raise ResearchContractError(
                "invalid_evidence",
                "Prepared jobs require exact non-fixture source evidence",
            )


def _validate_closed_findings(findings, evidence) -> None:
    evidence_by_id = {item.observation.reference.evidence_id: item for item in evidence}
    if len(evidence_by_id) != len(evidence):
        raise ResearchContractError(
            "invalid_evidence", "Closed evidence IDs must be unique"
        )
    finding_ids = [item.finding_id for item in findings]
    if len(set(finding_ids)) != len(finding_ids):
        raise ResearchContractError("invalid_finding", "Finding IDs must be unique")
    for finding in findings:
        if finding.kind != "fact":
            raise ResearchContractError(
                "invalid_finding", "Prepared findings must be factual"
            )
        cited = [
            evidence_by_id.get(evidence_id) for evidence_id in finding.evidence_ids
        ]
        if any(item is None for item in cited):
            raise ResearchContractError(
                "invalid_finding", "Finding cites evidence outside the closed set"
            )
        cited = [item for item in cited if item is not None]
        if any(
            item.observation.reference.obligation_id != finding.obligation_id
            for item in cited
        ):
            raise ResearchContractError(
                "invalid_finding", "Finding cites a different obligation"
            )
        if not any(
            item.observation.text == finding.text
            and item.observation.value == finding.value
            for item in cited
        ):
            raise ResearchContractError(
                "invalid_finding",
                "Finding text/value must be copied from selected evidence",
            )


@dataclass(frozen=True)
class ResearchPreparedJobRequest:
    request_id: str
    idempotency_key: str
    preparation_id: str
    preparation_content_hash: str
    finalization_mode: str = FINALIZATION_MODE

    def __post_init__(self) -> None:
        _text(
            self.request_id,
            "request_id",
            max_length=128,
            identifier=True,
            code="invalid_request",
        )
        _text(
            self.idempotency_key,
            "idempotency_key",
            max_length=128,
            identifier=True,
            code="invalid_request",
        )
        _canonical_uuid(self.preparation_id, "preparation_id")
        _hash(
            self.preparation_content_hash, "preparation_content_hash", "invalid_request"
        )
        if (
            type(self.finalization_mode) is not str
            or self.finalization_mode != FINALIZATION_MODE
        ):
            raise ResearchContractError(
                "unsupported_mode", "Unsupported prepared job finalization mode"
            )

    @property
    def schema_version(self) -> str:
        return JOB_REQUEST_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": JOB_REQUEST_SCHEMA_VERSION,
            "request_id": self.request_id,
            "idempotency_key": self.idempotency_key,
            "preparation_id": self.preparation_id,
            "preparation_content_hash": self.preparation_content_hash,
            "finalization_mode": self.finalization_mode,
        }

    @classmethod
    def from_dict(cls, value: object) -> ResearchPreparedJobRequest:
        data = _wire_object(value, JOB_REQUEST_KEYS, "prepared job request")
        _wire_version(data, JOB_REQUEST_SCHEMA_VERSION)
        try:
            return cls(
                request_id=data["request_id"],
                idempotency_key=data["idempotency_key"],
                preparation_id=data["preparation_id"],
                preparation_content_hash=data["preparation_content_hash"],
                finalization_mode=data["finalization_mode"],
            )
        except ResearchContractError:
            raise
        except (TypeError, KeyError, ValueError, OverflowError) as exc:
            raise ResearchContractError(
                "invalid_request", "Prepared job request contains an invalid field"
            ) from exc

    @classmethod
    def from_json(cls, raw: str | bytes) -> ResearchPreparedJobRequest:
        return cls.from_dict(loads_strict_research_json(raw))


@dataclass(frozen=True)
class PreparationBinding:
    preparation_id: str
    preparation_content_hash: str
    preparation_request_hash: str
    original_preparation_schema: str
    source_policy_hash: str
    prepared_bundle_hash: str

    def __post_init__(self) -> None:
        _canonical_uuid(self.preparation_id, "preparation_id")
        _hash(
            self.preparation_content_hash, "preparation_content_hash", "invalid_binding"
        )
        _hash(
            self.preparation_request_hash, "preparation_request_hash", "invalid_binding"
        )
        if type(
            self.original_preparation_schema
        ) is not str or self.original_preparation_schema not in {
            PREPARATION_SCHEMA_V1,
            PREPARATION_SCHEMA_V2,
        }:
            raise ResearchContractError(
                "invalid_binding", "Unsupported original preparation schema"
            )
        _hash(self.source_policy_hash, "source_policy_hash", "invalid_binding")
        _hash(self.prepared_bundle_hash, "prepared_bundle_hash", "invalid_binding")

    def to_dict(self) -> dict[str, str]:
        return {
            "preparation_id": self.preparation_id,
            "preparation_content_hash": self.preparation_content_hash,
            "preparation_request_hash": self.preparation_request_hash,
            "original_preparation_schema": self.original_preparation_schema,
            "source_policy_hash": self.source_policy_hash,
            "prepared_bundle_hash": self.prepared_bundle_hash,
        }

    @property
    def binding_hash(self) -> str:
        return _canonical_hash(self.to_dict())

    @classmethod
    def from_dict(cls, value: object) -> PreparationBinding:
        data = _wire_object(value, BINDING_KEYS, "preparation binding")
        try:
            return cls(**data)
        except ResearchContractError:
            raise
        except (TypeError, KeyError, ValueError, OverflowError) as exc:
            raise ResearchContractError(
                "invalid_binding", "Preparation binding contains an invalid field"
            ) from exc

    @classmethod
    def from_json(cls, raw: str | bytes) -> PreparationBinding:
        return cls.from_dict(loads_strict_research_json(raw))


@dataclass(frozen=True)
class ResearchPreparedPlan:
    plan_id: str
    version: int
    request_hash: str
    policy_version: str
    budget: ResearchBudget
    root_obligation_ids: tuple[str, ...]
    steps: tuple[ResearchStep, ...]
    unmet_obligations: tuple[ResearchGap, ...]
    preparation_binding: PreparationBinding
    source_request: ResearchRequest | ResearchPreparationRequest
    source_missing_obligations: tuple[str, ...]
    finalization_mode: str
    execution_provenance: str
    source_provenance: str

    def __post_init__(self) -> None:
        _text(
            self.plan_id,
            "plan_id",
            max_length=128,
            identifier=True,
            code="invalid_plan",
        )
        _integer(self.version, "version", minimum=1, code="invalid_plan")
        _hash(self.request_hash, "request_hash", "invalid_plan")
        if (
            type(self.policy_version) is not str
            or self.policy_version != POLICY_VERSION
        ):
            raise ResearchContractError(
                "invalid_plan", "Unsupported prepared plan policy"
            )
        if type(self.budget) is not ResearchBudget:
            raise ResearchContractError(
                "invalid_plan", "budget must be ResearchBudget/v1"
            )
        if type(self.preparation_binding) is not PreparationBinding:
            raise ResearchContractError(
                "invalid_plan", "preparation_binding must be PreparationBinding"
            )
        if (
            type(self.finalization_mode) is not str
            or self.finalization_mode != FINALIZATION_MODE
        ):
            raise ResearchContractError(
                "invalid_plan", "Unsupported prepared finalization mode"
            )
        _provenance(self.execution_provenance, "execution_provenance")
        _source_provenance(self.source_provenance)
        if type(self.source_request) not in {
            ResearchRequest,
            ResearchPreparationRequest,
        }:
            raise ResearchContractError(
                "invalid_plan", "source_request must be a native immutable request"
            )

        _, expected_roots = _source_request(
            self.source_request, self.preparation_binding
        )
        roots = _string_tuple(
            self.root_obligation_ids,
            "root_obligation_ids",
            unique=True,
            code="invalid_plan",
        )
        if roots != expected_roots or not 2 <= len(roots) <= 12:
            raise ResearchContractError(
                "invalid_plan", "Plan roots differ from native preparation requirements"
            )
        if type(self.source_missing_obligations) is not tuple:
            raise ResearchContractError(
                "invalid_plan", "source_missing_obligations must be a tuple"
            )
        missing = _string_tuple(
            self.source_missing_obligations,
            "source_missing_obligations",
            unique=True,
            code="invalid_plan",
        )
        root_positions = {root: index for index, root in enumerate(roots)}
        if any(root not in root_positions for root in missing):
            raise ResearchContractError(
                "invalid_plan", "Source gaps must be plan roots"
            )
        if tuple(sorted(missing, key=root_positions.__getitem__)) != missing:
            raise ResearchContractError(
                "invalid_plan", "Source gaps must preserve canonical root order"
            )

        # Compose the unchanged v1 structural validator only for common DAG,
        # allocation and budget invariants. The durable DTO remains natively v2.
        if type(self.steps) is not tuple or type(self.unmet_obligations) is not tuple:
            raise ResearchContractError(
                "invalid_plan", "steps and unmet_obligations must be tuples"
            )
        common = ResearchPlan(
            self.plan_id,
            self.version,
            self.request_hash,
            self.policy_version,
            self.budget,
            roots,
            self.steps,
            self.unmet_obligations,
        )
        del common
        if self.unmet_obligations:
            raise ResearchContractError(
                "invalid_plan", "Prepared plans schedule every root"
            )
        if len(self.steps) != 2:
            raise ResearchContractError(
                "invalid_plan", "Prepared plans require exactly two steps"
            )
        load, finalize = self.steps
        all_roots = roots
        if (
            load.step_id != "load-prepared"
            or load.kind != "retrieve"
            or load.obligation_ids != all_roots
            or load.depends_on != ()
            or load.allocation != ResearchUsage(tool_calls=1)
        ):
            raise ResearchContractError("invalid_plan", "Invalid prepared-load step")
        if (
            finalize.step_id != "finalize"
            or finalize.kind != "finalize"
            or finalize.obligation_ids != all_roots
            or finalize.depends_on != ("load-prepared",)
            or finalize.allocation.tool_calls != 0
            or finalize.allocation.search_calls != 0
            or finalize.allocation.llm_calls != 1
            or finalize.allocation.input_tokens != self.budget.finalization_input_tokens
            or finalize.allocation.output_tokens
            != self.budget.finalization_output_tokens
        ):
            raise ResearchContractError(
                "invalid_plan", "Invalid prepared finalization step"
            )
        if (
            self.budget.max_steps != 2
            or self.budget.max_tool_calls != 1
            or self.budget.max_search_calls != 0
            or self.budget.max_llm_calls != 1
            or self.budget.finalization_llm_calls != 1
            or self.budget.max_input_tokens != 16000
            or self.budget.finalization_input_tokens != 16000
            or not 64 <= self.budget.max_output_tokens <= 4096
            or self.budget.finalization_output_tokens != self.budget.max_output_tokens
        ):
            raise ResearchContractError(
                "invalid_plan", "Prepared budget differs from exact one-call caps"
            )
        expected_job_hash = _canonical_hash(
            {
                "schema_version": JOB_REQUEST_SCHEMA_VERSION,
                "preparation_id": self.preparation_binding.preparation_id,
                "preparation_content_hash": self.preparation_binding.preparation_content_hash,
                "finalization_mode": self.finalization_mode,
            }
        )
        if self.request_hash != expected_job_hash:
            raise ResearchContractError(
                "invalid_plan", "Prepared plan hash differs from native v2 job identity"
            )

    @property
    def schema_version(self) -> str:
        return PLAN_SCHEMA_V2

    @property
    def plan_content_hash(self) -> str:
        return _canonical_hash(self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": PLAN_SCHEMA_V2,
            "plan_id": self.plan_id,
            "version": self.version,
            "request_hash": self.request_hash,
            "policy_version": self.policy_version,
            "budget": self.budget.to_dict(),
            "root_obligation_ids": list(self.root_obligation_ids),
            "steps": [item.to_dict() for item in self.steps],
            "unmet_obligations": [item.to_dict() for item in self.unmet_obligations],
            "preparation_binding": self.preparation_binding.to_dict(),
            "source_request": self.source_request.to_dict(),
            "source_missing_obligations": list(self.source_missing_obligations),
            "finalization_mode": self.finalization_mode,
            "execution_provenance": self.execution_provenance,
            "source_provenance": self.source_provenance,
        }

    @classmethod
    def from_dict(cls, value: object) -> ResearchPreparedPlan:
        data = _wire_object(value, PLAN_V2_KEYS, "prepared research plan")
        _wire_version(data, PLAN_SCHEMA_V2)
        steps = _wire_array(data["steps"], "steps")
        gaps = _wire_array(data["unmet_obligations"], "unmet_obligations")
        binding = PreparationBinding.from_dict(data["preparation_binding"])
        source_request, _ = _parse_native_source_request(
            data["source_request"], binding
        )
        return cls(
            plan_id=data["plan_id"],
            version=_integer(data["version"], "version"),
            request_hash=data["request_hash"],
            policy_version=data["policy_version"],
            budget=ResearchBudget.from_dict(data["budget"]),
            root_obligation_ids=_wire_string_array(
                data["root_obligation_ids"], "root_obligation_ids"
            ),
            steps=tuple(ResearchStep.from_dict(item) for item in steps),
            unmet_obligations=tuple(ResearchGap.from_dict(item) for item in gaps),
            preparation_binding=binding,
            source_request=source_request,
            source_missing_obligations=_wire_string_array(
                data["source_missing_obligations"], "source_missing_obligations"
            ),
            finalization_mode=data["finalization_mode"],
            execution_provenance=data["execution_provenance"],
            source_provenance=data["source_provenance"],
        )

    @classmethod
    def from_json(cls, raw: str | bytes) -> ResearchPreparedPlan:
        return cls.from_dict(loads_strict_research_json(raw))


@dataclass(frozen=True)
class ResearchClosedReceipt:
    run_id: str
    attempt_id: str
    step_id: str
    request_hash: str
    plan_version: int
    plan_content_hash: str
    preparation_binding: PreparationBinding
    binding_hash: str
    closed_evidence_hash: str
    source_missing_obligations: tuple[str, ...]
    evidence: tuple[AcceptedEvidence, ...]
    findings: tuple[ResearchFinding, ...]
    usage: ResearchUsage
    execution_provenance: str
    source_provenance: str
    provider_calls: int

    def __post_init__(self) -> None:
        _canonical_uuid(self.run_id, "run_id")
        _canonical_uuid(self.attempt_id, "attempt_id")
        _text(
            self.step_id,
            "step_id",
            max_length=128,
            identifier=True,
            code="invalid_receipt",
        )
        if self.step_id not in {"load-prepared", "finalize"}:
            raise ResearchContractError(
                "invalid_receipt", "Unsupported prepared receipt step"
            )
        _hash(self.request_hash, "request_hash", "invalid_receipt")
        _integer(self.plan_version, "plan_version", minimum=1, code="invalid_receipt")
        _hash(self.plan_content_hash, "plan_content_hash", "invalid_receipt")
        if type(self.preparation_binding) is not PreparationBinding:
            raise ResearchContractError("invalid_receipt", "Invalid receipt binding")
        _hash(self.binding_hash, "binding_hash", "invalid_receipt")
        if self.binding_hash != self.preparation_binding.binding_hash:
            raise ResearchContractError(
                "invalid_receipt", "Receipt binding hash differs"
            )
        _hash(self.closed_evidence_hash, "closed_evidence_hash", "invalid_receipt")
        missing = _string_tuple(
            self.source_missing_obligations,
            "source_missing_obligations",
            unique=True,
            code="invalid_receipt",
        )
        if type(self.evidence) is not tuple or any(
            type(item) is not AcceptedEvidence for item in self.evidence
        ):
            raise ResearchContractError(
                "invalid_receipt", "Receipt evidence is invalid"
            )
        if type(self.findings) is not tuple or any(
            type(item) is not ResearchFinding for item in self.findings
        ):
            raise ResearchContractError(
                "invalid_receipt", "Receipt findings are invalid"
            )
        if len(self.evidence) > 128 or len(self.findings) > 128 or len(missing) > 12:
            raise ResearchContractError(
                "invalid_receipt", "Receipt exceeds its bounded collection size"
            )
        if type(self.usage) is not ResearchUsage:
            raise ResearchContractError("invalid_receipt", "Receipt usage is invalid")
        _provenance(self.execution_provenance, "execution_provenance")
        _source_provenance(self.source_provenance)
        _integer(
            self.provider_calls, "provider_calls", minimum=0, code="invalid_receipt"
        )
        if (
            self.execution_provenance == TEST_DOUBLE_PROVENANCE
            and self.provider_calls != 0
        ):
            raise ResearchContractError(
                "invalid_receipt", "Test-double receipts cannot claim provider calls"
            )
        if self.execution_provenance == PROVIDER_PROVENANCE:
            expected_calls = 0 if self.step_id == "load-prepared" else 1
            if self.provider_calls != expected_calls:
                raise ResearchContractError(
                    "invalid_receipt",
                    "Provider call count differs from the bounded step",
                )
        if self.step_id == "load-prepared":
            if self.findings or self.usage != ResearchUsage(tool_calls=1):
                raise ResearchContractError(
                    "invalid_receipt",
                    "Load receipt must account for one logical tool call",
                )
            _validate_prepared_evidence(self.evidence)
            refs = [item.observation.reference for item in self.evidence]
            keys = [(item.obligation_id, item.evidence_id) for item in refs]
            if len({item.evidence_id for item in refs}) != len(refs) or keys != sorted(
                keys
            ):
                raise ResearchContractError(
                    "invalid_receipt", "Load evidence must be unique and canonical"
                )
            if (
                canonical_closed_evidence_hash(self.evidence)
                != self.closed_evidence_hash
            ):
                raise ResearchContractError(
                    "invalid_receipt", "Load evidence digest differs"
                )
        elif self.evidence:
            raise ResearchContractError(
                "invalid_receipt", "Finalization receipt cannot replace closed evidence"
            )
        if self.step_id == "finalize" and (
            self.usage.llm_calls != 1
            or self.usage.tool_calls != 0
            or self.usage.search_calls != 0
            or self.usage.input_tokens > 16000
            or self.usage.output_tokens > 4096
        ):
            raise ResearchContractError(
                "invalid_receipt", "Finalization usage exceeds the one-call reserve"
            )
        for value in missing:
            identifier(value, "source_missing_obligation")

    @property
    def schema_version(self) -> str:
        return CLOSED_RECEIPT_SCHEMA_V2

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": CLOSED_RECEIPT_SCHEMA_V2,
            "run_id": self.run_id,
            "attempt_id": self.attempt_id,
            "step_id": self.step_id,
            "request_hash": self.request_hash,
            "plan_version": self.plan_version,
            "plan_content_hash": self.plan_content_hash,
            "preparation_binding": self.preparation_binding.to_dict(),
            "binding_hash": self.binding_hash,
            "closed_evidence_hash": self.closed_evidence_hash,
            "source_missing_obligations": list(self.source_missing_obligations),
            "evidence": [item.to_dict() for item in self.evidence],
            "findings": [item.to_dict() for item in self.findings],
            "usage": self.usage.to_dict(),
            "execution_provenance": self.execution_provenance,
            "source_provenance": self.source_provenance,
            "provider_calls": self.provider_calls,
        }

    @classmethod
    def from_dict(cls, value: object) -> ResearchClosedReceipt:
        data = _wire_object(value, CLOSED_RECEIPT_V2_KEYS, "prepared closed receipt")
        _wire_version(data, CLOSED_RECEIPT_SCHEMA_V2)
        evidence = _wire_array(data["evidence"], "evidence")
        findings = _wire_array(data["findings"], "findings")
        missing = _wire_string_array(
            data["source_missing_obligations"], "source_missing_obligations"
        )
        if len(evidence) > 128 or len(findings) > 128 or len(missing) > 12:
            raise ResearchContractError(
                "invalid_receipt", "Receipt exceeds its bounded collection size"
            )
        return cls(
            run_id=data["run_id"],
            attempt_id=data["attempt_id"],
            step_id=data["step_id"],
            request_hash=data["request_hash"],
            plan_version=_integer(data["plan_version"], "plan_version"),
            plan_content_hash=data["plan_content_hash"],
            preparation_binding=PreparationBinding.from_dict(
                data["preparation_binding"]
            ),
            binding_hash=data["binding_hash"],
            closed_evidence_hash=data["closed_evidence_hash"],
            source_missing_obligations=missing,
            evidence=tuple(AcceptedEvidence.from_dict(item) for item in evidence),
            findings=tuple(ResearchFinding.from_dict(item) for item in findings),
            usage=ResearchUsage.from_dict(data["usage"]),
            execution_provenance=data["execution_provenance"],
            source_provenance=data["source_provenance"],
            provider_calls=_integer(data["provider_calls"], "provider_calls"),
        )

    @classmethod
    def from_json(cls, raw: str | bytes) -> ResearchClosedReceipt:
        return cls.from_dict(loads_strict_research_json(raw))


@dataclass(frozen=True)
class ResearchPreparedArtifactManifest:
    run_id: str
    request_hash: str
    plan_version: int
    plan_content_hash: str
    as_of: date
    answer_state: str
    findings: tuple[ResearchFinding, ...]
    evidence: tuple[AcceptedEvidence, ...]
    missing_obligations: tuple[str, ...]
    source_missing_obligations: tuple[str, ...]
    limitations: tuple[str, ...]
    model_version: str
    fixture: bool
    policy_version: str
    validator_version: str
    preparation_binding: PreparationBinding
    binding_hash: str
    closed_evidence_hash: str
    finalization_mode: str
    execution_provenance: str
    source_provenance: str
    provider_calls: int
    prepared_expires_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        _canonical_uuid(self.run_id, "run_id")
        _hash(self.request_hash, "request_hash", "invalid_artifact")
        _integer(self.plan_version, "plan_version", minimum=1, code="invalid_artifact")
        _hash(self.plan_content_hash, "plan_content_hash", "invalid_artifact")
        _date(self.as_of, "as_of", "invalid_artifact")
        if type(self.answer_state) is not str or self.answer_state not in {
            "full",
            "partial",
            "insufficient",
        }:
            raise ResearchContractError("invalid_artifact", "Unsupported answer state")
        if type(self.findings) is not tuple or any(
            type(item) is not ResearchFinding for item in self.findings
        ):
            raise ResearchContractError("invalid_artifact", "Invalid findings")
        if type(self.evidence) is not tuple or any(
            type(item) is not AcceptedEvidence for item in self.evidence
        ):
            raise ResearchContractError("invalid_artifact", "Invalid evidence")
        if len(self.evidence) > 128 or len(self.findings) > 128:
            raise ResearchContractError(
                "invalid_artifact", "Artifact exceeds its bounded collection size"
            )
        _validate_prepared_evidence(self.evidence)
        missing = _string_tuple(
            self.missing_obligations,
            "missing_obligations",
            unique=True,
            code="invalid_artifact",
        )
        source_missing = _string_tuple(
            self.source_missing_obligations,
            "source_missing_obligations",
            unique=True,
            code="invalid_artifact",
        )
        if len(missing) > 12 or len(source_missing) > 12:
            raise ResearchContractError(
                "invalid_artifact", "Artifact gaps exceed their bounded collection size"
            )
        if any(item not in missing for item in source_missing):
            raise ResearchContractError(
                "invalid_artifact", "Source gaps must remain in the artifact gaps"
            )
        _string_tuple(
            self.limitations,
            "limitations",
            identifiers=False,
            unique=True,
            code="invalid_artifact",
        )
        identifier(self.model_version, "model_version")
        _bool(self.fixture, "fixture", "invalid_artifact")
        if (
            type(self.policy_version) is not str
            or self.policy_version != EVIDENCE_POLICY
        ):
            raise ResearchContractError(
                "invalid_artifact", "Unsupported evidence policy version"
            )
        if (
            type(self.validator_version) is not str
            or self.validator_version != VALIDATOR_VERSION
        ):
            raise ResearchContractError(
                "unsupported_version", "Unsupported factual validator"
            )
        if type(self.preparation_binding) is not PreparationBinding:
            raise ResearchContractError(
                "invalid_artifact", "Invalid preparation binding"
            )
        _hash(self.binding_hash, "binding_hash", "invalid_artifact")
        if self.binding_hash != self.preparation_binding.binding_hash:
            raise ResearchContractError(
                "invalid_artifact", "Artifact binding hash differs"
            )
        _hash(self.closed_evidence_hash, "closed_evidence_hash", "invalid_artifact")
        if (
            type(self.finalization_mode) is not str
            or self.finalization_mode != FINALIZATION_MODE
        ):
            raise ResearchContractError(
                "invalid_artifact", "Unsupported finalization mode"
            )
        _provenance(self.execution_provenance, "execution_provenance")
        _source_provenance(self.source_provenance)
        _integer(
            self.provider_calls, "provider_calls", minimum=0, code="invalid_artifact"
        )
        expected_fixture = (
            self.execution_provenance == TEST_DOUBLE_PROVENANCE
            or self.source_provenance == TEST_DOUBLE_PROVENANCE
        )
        if self.fixture is not expected_fixture:
            raise ResearchContractError(
                "invalid_artifact",
                "Artifact fixture flag differs from source/model provenance",
            )
        if self.execution_provenance == TEST_DOUBLE_PROVENANCE and (
            self.model_version != TEST_DOUBLE_MODEL_VERSION or self.provider_calls != 0
        ):
            raise ResearchContractError(
                "invalid_artifact", "Test-double artifact provenance is inconsistent"
            )
        if (
            self.execution_provenance == PROVIDER_PROVENANCE
            and self.provider_calls != 1
        ):
            raise ResearchContractError(
                "invalid_artifact", "Provider artifact must record one actual call"
            )
        if self.answer_state == "full" and (missing or not self.findings):
            raise ResearchContractError(
                "invalid_artifact", "Full answer must cover all roots with findings"
            )
        if self.answer_state == "partial" and (not missing or not self.findings):
            raise ResearchContractError(
                "invalid_artifact", "Partial answer must have findings and gaps"
            )
        if self.answer_state == "insufficient" and self.findings:
            raise ResearchContractError(
                "invalid_artifact", "Insufficient answer cannot contain findings"
            )
        _aware_datetime(
            self.prepared_expires_at, "prepared_expires_at", "invalid_artifact"
        )
        _aware_datetime(self.expires_at, "expires_at", "invalid_artifact")
        if self.expires_at > self.prepared_expires_at:
            raise ResearchContractError(
                "invalid_artifact", "Artifact cannot outlive its preparation"
            )
        evidence_ids = [
            item.observation.reference.evidence_id for item in self.evidence
        ]
        if len(set(evidence_ids)) != len(evidence_ids):
            raise ResearchContractError(
                "invalid_artifact", "Artifact evidence IDs must be unique"
            )
        _validate_closed_findings(self.findings, self.evidence)
        for item in self.evidence:
            if self.expires_at > item.grant.valid_until:
                raise ResearchContractError(
                    "invalid_artifact",
                    "Artifact cannot outlive an original source grant",
                )
        if canonical_closed_evidence_hash(self.evidence) != self.closed_evidence_hash:
            raise ResearchContractError(
                "invalid_artifact", "Artifact closed-evidence digest differs"
            )

    @property
    def schema_version(self) -> str:
        return ARTIFACT_SCHEMA_V2

    @property
    def content_hash(self) -> str:
        return _canonical_hash(self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": ARTIFACT_SCHEMA_V2,
            "run_id": self.run_id,
            "request_hash": self.request_hash,
            "plan_version": self.plan_version,
            "plan_content_hash": self.plan_content_hash,
            "as_of": self.as_of.isoformat(),
            "answer_state": self.answer_state,
            "findings": [item.to_dict() for item in self.findings],
            "evidence": [item.to_dict() for item in self.evidence],
            "missing_obligations": list(self.missing_obligations),
            "source_missing_obligations": list(self.source_missing_obligations),
            "limitations": list(self.limitations),
            "model_version": self.model_version,
            "fixture": self.fixture,
            "policy_version": self.policy_version,
            "validator_version": self.validator_version,
            "preparation_binding": self.preparation_binding.to_dict(),
            "binding_hash": self.binding_hash,
            "closed_evidence_hash": self.closed_evidence_hash,
            "finalization_mode": self.finalization_mode,
            "execution_provenance": self.execution_provenance,
            "source_provenance": self.source_provenance,
            "provider_calls": self.provider_calls,
            "prepared_expires_at": _utc_iso(self.prepared_expires_at),
            "expires_at": _utc_iso(self.expires_at),
        }

    @classmethod
    def from_dict(cls, value: object) -> ResearchPreparedArtifactManifest:
        data = _wire_object(value, ARTIFACT_V2_KEYS, "prepared research artifact")
        _wire_version(data, ARTIFACT_SCHEMA_V2)
        findings = _wire_array(data["findings"], "findings")
        evidence = _wire_array(data["evidence"], "evidence")
        missing = _wire_string_array(data["missing_obligations"], "missing_obligations")
        source_missing = _wire_string_array(
            data["source_missing_obligations"], "source_missing_obligations"
        )
        limitations = _wire_string_array(data["limitations"], "limitations")
        if (
            len(findings) > 128
            or len(evidence) > 128
            or len(missing) > 12
            or len(source_missing) > 12
        ):
            raise ResearchContractError(
                "invalid_artifact", "Artifact exceeds its bounded collection size"
            )
        return cls(
            run_id=data["run_id"],
            request_hash=data["request_hash"],
            plan_version=_integer(data["plan_version"], "plan_version"),
            plan_content_hash=data["plan_content_hash"],
            as_of=_wire_date(data["as_of"], "as_of"),
            answer_state=data["answer_state"],
            findings=tuple(ResearchFinding.from_dict(item) for item in findings),
            evidence=tuple(AcceptedEvidence.from_dict(item) for item in evidence),
            missing_obligations=missing,
            source_missing_obligations=source_missing,
            limitations=limitations,
            model_version=data["model_version"],
            fixture=data["fixture"],
            policy_version=data["policy_version"],
            validator_version=data["validator_version"],
            preparation_binding=PreparationBinding.from_dict(
                data["preparation_binding"]
            ),
            binding_hash=data["binding_hash"],
            closed_evidence_hash=data["closed_evidence_hash"],
            finalization_mode=data["finalization_mode"],
            execution_provenance=data["execution_provenance"],
            source_provenance=data["source_provenance"],
            provider_calls=_integer(data["provider_calls"], "provider_calls"),
            prepared_expires_at=_wire_datetime(
                data["prepared_expires_at"], "prepared_expires_at"
            ),
            expires_at=_wire_datetime(data["expires_at"], "expires_at"),
        )

    @classmethod
    def from_json(cls, raw: str | bytes) -> ResearchPreparedArtifactManifest:
        return cls.from_dict(loads_strict_research_json(raw))


def parse_research_plan(value: object) -> ResearchPlan | ResearchPreparedPlan:
    """Dispatch only the exact v1 and v2 plan DTOs."""
    if type(value) is not dict:
        raise ResearchContractError("invalid_shape", "research plan must be an object")
    version = value.get("schema_version")
    if version == PLAN_SCHEMA_V1:
        return ResearchPlan.from_dict(value)
    if version == PLAN_SCHEMA_V2:
        return ResearchPreparedPlan.from_dict(value)
    raise ResearchContractError(
        "unsupported_version", "Unsupported research plan version"
    )
