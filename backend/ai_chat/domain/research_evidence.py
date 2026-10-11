"""Research evidence records. Producer observations carry no admission authority."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import Decimal

from .research_contracts import (
    ResearchContractError, _aware_datetime, _bool, _date, _hash, _integer,
    _string_tuple, _text, _utc_iso, _wire_datetime, _wire_date, _wire_object,
)

EVIDENCE_POLICY = "r4-evidence-admission/v1"
VALIDATOR_VERSION = "r4-factual-validation/v1"


def require(condition: bool, code: str, message: str) -> None:
    if not condition:
        raise ResearchContractError(code, message)


def identifier(value: object, name: str) -> None:
    _text(value, name, max_length=128, identifier=True)


def vocabulary(value: object, name: str, choices: set[str]) -> None:
    require(type(value) is str and value in choices, "invalid_evidence", f"Invalid {name}")


def _json_value(value):
    if type(value) is datetime:
        return _utc_iso(value)
    if type(value) is date:
        return value.isoformat()
    if type(value) is Decimal:
        return str(value)
    if isinstance(value, dict):
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return value


def wire(record) -> dict:
    return _json_value(asdict(record))


def digest(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    require(type(value) is str, "invalid_evidence", "Value must be a decimal string")
    try:
        result = Decimal(value)
    except Exception as exc:
        raise ResearchContractError("invalid_evidence", "Invalid decimal") from exc
    require(result.is_finite(), "invalid_evidence", "Value must be finite")
    require(len(value) <= 100, "invalid_evidence", "Value is too long")
    return result


@dataclass(frozen=True)
class ResearchEvidenceRequirement:
    obligation_id: str
    entity_id: str
    period_start: date
    period_end: date
    period_kind: str
    scope: str
    unit: str
    require_exact: bool = True

    def __post_init__(self):
        for key in ("obligation_id", "entity_id", "scope", "unit"):
            identifier(getattr(self, key), key)
        _date(self.period_start, "period_start")
        _date(self.period_end, "period_end")
        require(self.period_start <= self.period_end, "invalid_evidence", "Invalid period")
        vocabulary(self.period_kind, "period_kind", {"year", "quarter", "ytd", "instant"})
        _bool(self.require_exact, "require_exact")


@dataclass(frozen=True)
class ResearchEvidenceReference:
    evidence_id: str
    obligation_id: str
    entity_id: str
    source_kind: str
    source_id: str
    source_version: str
    source_hash: str
    locator: str
    period_start: date
    period_end: date
    period_kind: str
    known_as_of: date
    scope: str
    unit: str
    coverage: str
    missing: tuple[str, ...] = ()

    def __post_init__(self):
        ResearchEvidenceRequirement(self.obligation_id, self.entity_id, self.period_start,
                                    self.period_end, self.period_kind, self.scope, self.unit)
        for key in ("evidence_id", "source_id", "source_version"):
            identifier(getattr(self, key), key)
        vocabulary(self.source_kind, "source_kind", {"structured", "document", "graph", "fixture"})
        _hash(self.source_hash, "source_hash")
        _text(self.locator, "locator", max_length=1000)
        _date(self.known_as_of, "known_as_of")
        require(self.period_end <= self.known_as_of, "invalid_evidence", "Actual period is in the future")
        vocabulary(self.coverage, "coverage", {"exact", "partial", "none", "error"})
        _string_tuple(self.missing, "missing", unique=True)
        require(self.coverage != "exact" or not self.missing, "invalid_evidence", "Exact coverage has gaps")
        require(self.coverage != "partial" or bool(self.missing), "invalid_evidence", "Partial coverage needs gaps")

    def to_dict(self):
        return wire(self)

    @classmethod
    def from_dict(cls, data):
        data = dict(_wire_object(data, frozenset(cls.__dataclass_fields__), "evidence reference"))
        for key in ("period_start", "period_end", "known_as_of"):
            data[key] = _wire_date(data[key], key)
        require(type(data["missing"]) is list, "invalid_shape", "Missing must be an array")
        data["missing"] = tuple(data["missing"])
        return cls(**data)


@dataclass(frozen=True)
class CandidateObservation:
    reference: ResearchEvidenceReference
    text: str
    value: Decimal | None = None

    def __post_init__(self):
        require(type(self.reference) is ResearchEvidenceReference, "invalid_evidence", "Invalid reference")
        _text(self.text, "text", max_length=8000)
        require(self.value is None or (type(self.value) is Decimal and self.value.is_finite()
                                      and len(str(self.value)) <= 100),
                "invalid_evidence", "Invalid reported value")

    def to_dict(self):
        return wire(self)

    @classmethod
    def from_dict(cls, data):
        data = _wire_object(data, frozenset(cls.__dataclass_fields__), "observation")
        return cls(ResearchEvidenceReference.from_dict(data["reference"]), data["text"], _decimal(data["value"]))


@dataclass(frozen=True)
class ResearchSourceGrant:
    tenant_id: str
    principal_id: str
    source_id: str
    source_version: str
    source_hash: str
    authorization_epoch: int
    policy_epoch: int
    source_epoch: int
    valid_until: datetime
    published: bool
    revoked: bool
    access: bool
    process: bool
    persist: bool
    raw_display: bool
    derived_display: bool
    fixture: bool

    def __post_init__(self):
        for key in ("tenant_id", "principal_id", "source_id", "source_version"):
            identifier(getattr(self, key), key)
        _hash(self.source_hash, "source_hash")
        for key in ("authorization_epoch", "policy_epoch", "source_epoch"):
            _integer(getattr(self, key), key, minimum=0)
        _aware_datetime(self.valid_until, "valid_until")
        for key in ("published", "revoked", "access", "process", "persist", "raw_display", "derived_display", "fixture"):
            _bool(getattr(self, key), key)

    def to_dict(self):
        return wire(self)

    @classmethod
    def from_dict(cls, data):
        data = dict(_wire_object(data, frozenset(cls.__dataclass_fields__), "source grant"))
        data["valid_until"] = _wire_datetime(data["valid_until"], "valid_until")
        return cls(**data)


@dataclass(frozen=True)
class AcceptedEvidence:
    observation: CandidateObservation
    grant: ResearchSourceGrant
    accepted_at: datetime
    policy_version: str = EVIDENCE_POLICY
    validator_version: str = VALIDATOR_VERSION

    def __post_init__(self):
        require(type(self.observation) is CandidateObservation and type(self.grant) is ResearchSourceGrant,
                "invalid_evidence", "Invalid admission record")
        _aware_datetime(self.accepted_at, "accepted_at")
        require(self.policy_version == EVIDENCE_POLICY and self.validator_version == VALIDATOR_VERSION,
                "unsupported_version", "Unsupported admission version")

    def to_dict(self):
        return wire(self)

    @classmethod
    def from_dict(cls, data):
        data = _wire_object(data, frozenset(cls.__dataclass_fields__), "accepted evidence")
        return cls(CandidateObservation.from_dict(data["observation"]), ResearchSourceGrant.from_dict(data["grant"]),
                   _wire_datetime(data["accepted_at"], "accepted_at"), data["policy_version"], data["validator_version"])


@dataclass(frozen=True)
class ResearchFinding:
    finding_id: str
    obligation_id: str
    kind: str
    text: str
    evidence_ids: tuple[str, ...]
    value: Decimal | None = None

    def __post_init__(self):
        identifier(self.finding_id, "finding_id")
        identifier(self.obligation_id, "obligation_id")
        vocabulary(self.kind, "finding kind", {"fact", "inference", "assumption"})
        _text(self.text, "text", max_length=8000)
        _string_tuple(self.evidence_ids, "evidence_ids", nonempty=True, unique=True)
        require(self.value is None or (type(self.value) is Decimal and self.value.is_finite()
                                      and len(str(self.value)) <= 100), "invalid_finding", "Invalid value")

    def to_dict(self):
        return wire(self)

    @classmethod
    def from_dict(cls, data):
        data = dict(_wire_object(data, frozenset(cls.__dataclass_fields__), "finding"))
        require(type(data["evidence_ids"]) is list, "invalid_shape", "Evidence IDs must be an array")
        data["evidence_ids"] = tuple(data["evidence_ids"])
        data["value"] = _decimal(data["value"])
        return cls(**data)


@dataclass(frozen=True)
class ResearchArtifactManifest:
    run_id: str
    request_hash: str
    plan_version: int
    as_of: date
    answer_state: str
    findings: tuple[ResearchFinding, ...]
    evidence: tuple[AcceptedEvidence, ...]
    missing_obligations: tuple[str, ...]
    limitations: tuple[str, ...]
    model_version: str
    fixture: bool
    policy_version: str = EVIDENCE_POLICY
    validator_version: str = VALIDATOR_VERSION

    def __post_init__(self):
        identifier(self.run_id, "run_id")
        _hash(self.request_hash, "request_hash")
        _integer(self.plan_version, "plan_version", minimum=1)
        _date(self.as_of, "as_of")
        vocabulary(self.answer_state, "answer_state", {"full", "partial", "insufficient"})
        require(type(self.findings) is tuple and all(type(item) is ResearchFinding for item in self.findings),
                "invalid_artifact", "Invalid findings")
        require(type(self.evidence) is tuple and all(type(item) is AcceptedEvidence for item in self.evidence),
                "invalid_artifact", "Invalid evidence")
        _string_tuple(self.missing_obligations, "missing_obligations", unique=True)
        _string_tuple(self.limitations, "limitations", identifiers=False, unique=True)
        identifier(self.model_version, "model_version")
        _bool(self.fixture, "fixture")
        require(self.policy_version == EVIDENCE_POLICY and self.validator_version == VALIDATOR_VERSION,
                "unsupported_version", "Unsupported artifact version")

    def to_dict(self):
        return {"schema_version": "research-artifact/v1", **wire(self)}

    @property
    def content_hash(self):
        return digest(self.to_dict())

    @classmethod
    def from_dict(cls, data):
        data = dict(_wire_object(data, frozenset(cls.__dataclass_fields__) | {"schema_version"}, "artifact"))
        require(data.pop("schema_version") == "research-artifact/v1", "unsupported_version", "Unsupported artifact")
        data["as_of"] = _wire_date(data["as_of"], "as_of")
        for key, parser in (("findings", ResearchFinding.from_dict), ("evidence", AcceptedEvidence.from_dict)):
            require(type(data[key]) is list, "invalid_shape", f"{key} must be an array")
            data[key] = tuple(parser(item) for item in data[key])
        for key in ("missing_obligations", "limitations"):
            require(type(data[key]) is list, "invalid_shape", f"{key} must be an array")
            data[key] = tuple(data[key])
        return cls(**data)
