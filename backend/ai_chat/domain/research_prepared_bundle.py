"""Immutable, model-neutral projection of a freshly validated preparation.

Bundles are data handoffs, not authority. Parsing or hashing a serialized bundle
does not revalidate source rights and must never substitute for a fresh
owner-scoped preparation read before future use.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from .research_contracts import (
    ResearchContractError,
    _aware_datetime,
    _date,
    _hash,
    _string_tuple,
    _text,
    _utc_iso,
    _wire_date,
    _wire_datetime,
    _wire_object,
)
from .research_evidence import digest, identifier, require
from .research_preparation_request import (
    PREPARATION_OBJECTIVE_LABELS,
    PREPARATION_OBJECTIVE_ORDER,
)


PREPARED_EVIDENCE_BUNDLE_SCHEMA = "research-prepared-bundle/v1"
PREPARED_BUNDLE_CONTINUATION_GATE = "model_selection_and_provider_gate_required"
_PREPARATION_SCHEMAS = {"research-preparation/v1", "research-preparation/v2"}
_PERIOD_KINDS = {
    "dividends_paid": "year",
    "repayments_of_borrowings": "year",
    "margin_lending": "instant",
    "net_revenue": "year",
    "total_assets": "instant",
}
_EVIDENCE_POLICY = "r4-evidence-admission/v1"
_VALIDATOR_VERSION = "r4-factual-validation/v1"


def _decimal(value):
    if value is None:
        return None
    require(type(value) is str, "invalid_evidence", "Value must be a decimal string")
    try:
        result = Decimal(value)
    except Exception as exc:
        raise ResearchContractError("invalid_evidence", "Invalid decimal") from exc
    require(result.is_finite() and len(value) <= 100,
            "invalid_evidence", "Value must be finite and bounded")
    return result


def _decimal_wire(value):
    return None if value is None else str(value)


@dataclass(frozen=True)
class PreparedEvidenceRecord:
    """Evidence content and provenance without source-grant capabilities."""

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
    text: str
    value: Decimal | None
    accepted_at: datetime
    policy_version: str = _EVIDENCE_POLICY
    validator_version: str = _VALIDATOR_VERSION

    def __post_init__(self):
        for key in ("evidence_id", "obligation_id", "entity_id", "source_id", "source_version", "scope", "unit"):
            identifier(getattr(self, key), key)
        require(type(self.source_kind) is str and self.source_kind in {"structured", "document", "graph"},
                "invalid_evidence", "Invalid source kind")
        _hash(self.source_hash, "source_hash")
        _text(self.locator, "locator", max_length=1000)
        _text(self.text, "text", max_length=8000)
        _date(self.period_start, "period_start")
        _date(self.period_end, "period_end")
        _date(self.known_as_of, "known_as_of")
        require(self.period_start <= self.period_end <= self.known_as_of,
                "invalid_evidence", "Invalid evidence period")
        require(type(self.period_kind) is str and self.period_kind in {"year", "quarter", "ytd", "instant"},
                "invalid_evidence", "Invalid evidence period kind")
        require(self.value is None or (type(self.value) is Decimal and self.value.is_finite()
                                       and len(str(self.value)) <= 100),
                "invalid_evidence", "Invalid evidence value")
        _aware_datetime(self.accepted_at, "accepted_at")
        require(self.policy_version == _EVIDENCE_POLICY and self.validator_version == _VALIDATOR_VERSION,
                "unsupported_version", "Unsupported evidence admission version")

    def to_dict(self):
        return {
            "evidence_id": self.evidence_id,
            "obligation_id": self.obligation_id,
            "entity_id": self.entity_id,
            "source_kind": self.source_kind,
            "source_id": self.source_id,
            "source_version": self.source_version,
            "source_hash": self.source_hash,
            "locator": self.locator,
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "period_kind": self.period_kind,
            "known_as_of": self.known_as_of.isoformat(),
            "scope": self.scope,
            "unit": self.unit,
            "text": self.text,
            "value": _decimal_wire(self.value),
            "accepted_at": _utc_iso(self.accepted_at),
            "policy_version": self.policy_version,
            "validator_version": self.validator_version,
        }

    @classmethod
    def from_dict(cls, value):
        fields = frozenset(cls.__dataclass_fields__)
        data = dict(_wire_object(value, fields, "prepared evidence"))
        for key in ("period_start", "period_end", "known_as_of"):
            data[key] = _wire_date(data[key], key)
        data["accepted_at"] = _wire_datetime(data["accepted_at"], "accepted_at")
        data["value"] = _decimal(data["value"])
        return cls(**data)


@dataclass(frozen=True)
class PreparedEvidenceObligation:
    obligation_id: str
    kind: str
    evidence_ids: tuple[str, ...]
    status: str

    def __post_init__(self):
        identifier(self.obligation_id, "obligation_id")
        require(type(self.kind) is str and self.kind in {"metric", "excerpt"},
                "invalid_bundle", "Invalid obligation kind")
        evidence_ids = _string_tuple(self.evidence_ids, "evidence_ids", nonempty=False, unique=True)
        require(evidence_ids == tuple(sorted(evidence_ids)), "invalid_bundle", "Evidence IDs must be canonical")
        expected = "covered" if evidence_ids else "gap"
        require(self.status == expected, "invalid_bundle", "Obligation status must match its evidence IDs")

    def to_dict(self):
        return {
            "obligation_id": self.obligation_id,
            "kind": self.kind,
            "evidence_ids": list(self.evidence_ids),
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, value):
        data = dict(_wire_object(value, frozenset(cls.__dataclass_fields__), "prepared obligation"))
        require(type(data["evidence_ids"]) is list, "invalid_shape", "evidence_ids must be an array")
        data["evidence_ids"] = tuple(data["evidence_ids"])
        return cls(**data)


@dataclass(frozen=True)
class PreparedEvidenceEntity:
    entity_id: str
    obligations: tuple[PreparedEvidenceObligation, ...]

    def __post_init__(self):
        identifier(self.entity_id, "entity_id")
        require(type(self.obligations) is tuple and len(self.obligations) == 2
                and all(type(item) is PreparedEvidenceObligation for item in self.obligations)
                and tuple(item.kind for item in self.obligations) == ("metric", "excerpt"),
                "invalid_bundle", "Each entity must have metric and excerpt obligations in order")

    def to_dict(self):
        return {"entity_id": self.entity_id, "obligations": [item.to_dict() for item in self.obligations]}

    @classmethod
    def from_dict(cls, value):
        data = dict(_wire_object(value, frozenset(cls.__dataclass_fields__), "prepared entity"))
        require(type(data["obligations"]) is list, "invalid_shape", "obligations must be an array")
        data["obligations"] = tuple(PreparedEvidenceObligation.from_dict(item) for item in data["obligations"])
        return cls(**data)


@dataclass(frozen=True)
class PreparedEvidenceObjective:
    objective_id: str
    label: str
    period_kind: str
    entities: tuple[PreparedEvidenceEntity, ...]

    def __post_init__(self):
        require(type(self.objective_id) is str and self.objective_id in PREPARATION_OBJECTIVE_LABELS,
                "unsupported_scope", "Unsupported objective")
        require(self.label == PREPARATION_OBJECTIVE_LABELS[self.objective_id],
                "invalid_bundle", "Objective label is not server-owned")
        require(self.period_kind == _PERIOD_KINDS[self.objective_id],
                "invalid_bundle", "Objective period kind is not server-owned")
        require(type(self.entities) is tuple and 1 <= len(self.entities) <= 2
                and all(type(item) is PreparedEvidenceEntity for item in self.entities),
                "invalid_bundle", "Invalid objective entities")
        entity_ids = tuple(item.entity_id for item in self.entities)
        require(entity_ids == tuple(sorted(set(entity_ids))), "invalid_bundle", "Entity order must be canonical")

    def to_dict(self):
        return {
            "objective_id": self.objective_id,
            "label": self.label,
            "period_kind": self.period_kind,
            "entities": [item.to_dict() for item in self.entities],
        }

    @classmethod
    def from_dict(cls, value):
        data = dict(_wire_object(value, frozenset(cls.__dataclass_fields__), "prepared objective"))
        require(type(data["entities"]) is list, "invalid_shape", "entities must be an array")
        data["entities"] = tuple(PreparedEvidenceEntity.from_dict(item) for item in data["entities"])
        return cls(**data)


@dataclass(frozen=True)
class PreparedEvidenceBundle:
    preparation_id: str
    preparation_content_hash: str
    request_hash: str
    source_policy_hash: str
    original_preparation_schema: str
    as_of: date
    period_start: date
    period_end: date
    prepared_at: datetime
    expires_at: datetime
    objectives: tuple[PreparedEvidenceObjective, ...]
    evidence: tuple[PreparedEvidenceRecord, ...]
    continuation_gate: str = PREPARED_BUNDLE_CONTINUATION_GATE
    model_calls: int = 0

    def __post_init__(self):
        identifier(self.preparation_id, "preparation_id")
        for key in ("preparation_content_hash", "request_hash", "source_policy_hash"):
            _hash(getattr(self, key), key)
        require(type(self.original_preparation_schema) is str
                and self.original_preparation_schema in _PREPARATION_SCHEMAS,
                "unsupported_version", "Unsupported source preparation schema")
        _date(self.as_of, "as_of")
        _date(self.period_start, "period_start")
        _date(self.period_end, "period_end")
        require(self.period_start == date(self.period_end.year, 1, 1)
                and self.period_end == date(self.period_end.year, 12, 31)
                and self.period_end <= self.as_of,
                "invalid_bundle", "Only completed annual source periods are supported")
        for key in ("prepared_at", "expires_at"):
            _aware_datetime(getattr(self, key), key)
        require(self.prepared_at < self.expires_at
                and self.expires_at - self.prepared_at <= timedelta(hours=24),
                "invalid_bundle", "Invalid source package lifetime")
        require(type(self.objectives) is tuple and 1 <= len(self.objectives) <= 3
                and all(type(item) is PreparedEvidenceObjective for item in self.objectives),
                "invalid_bundle", "Invalid objective matrix")
        objective_ids = tuple(item.objective_id for item in self.objectives)
        order = {objective_id: index for index, objective_id in enumerate(PREPARATION_OBJECTIVE_ORDER)}
        require(len(set(objective_ids)) == len(objective_ids)
                and objective_ids == tuple(sorted(objective_ids, key=order.__getitem__)),
                "invalid_bundle", "Objective order must be canonical")
        require(self.original_preparation_schema != "research-preparation/v1" or len(self.objectives) == 1,
                "invalid_bundle", "V1 preparation supports exactly one objective")

        entity_ids = tuple(item.entity_id for item in self.objectives[0].entities)
        require(all(tuple(entity.entity_id for entity in item.entities) == entity_ids for item in self.objectives),
                "invalid_bundle", "Every objective must cover the same selected entities")
        roots = {}
        for objective in self.objectives:
            for entity in objective.entities:
                for obligation in entity.obligations:
                    expected_id = f"{obligation.kind}:{entity.entity_id}:{objective.objective_id}"
                    require(obligation.obligation_id == expected_id, "invalid_bundle",
                            "Obligation does not match its objective/entity pair")
                    roots[expected_id] = (obligation, objective, entity)
        require(1 <= len(roots) <= 12, "invalid_bundle", "Bundle exceeds the root bound")
        require(type(self.evidence) is tuple and len(self.evidence) <= 128
                and all(type(item) is PreparedEvidenceRecord for item in self.evidence),
                "invalid_bundle", "Invalid evidence records")
        evidence_ids = tuple(item.evidence_id for item in self.evidence)
        require(len(set(evidence_ids)) == len(evidence_ids), "duplicate_evidence", "Duplicate evidence records")
        require(self.evidence == tuple(sorted(self.evidence, key=lambda item: (item.obligation_id, item.evidence_id))),
                "invalid_bundle", "Evidence records must be canonical")
        per_root = {root: [] for root in roots}
        for item in self.evidence:
            root = roots.get(item.obligation_id)
            require(root is not None and item.entity_id in entity_ids,
                    "invalid_bundle", "Evidence is outside the selected matrix")
            _, objective, entity = root
            require(item.entity_id == entity.entity_id and item.period_kind == objective.period_kind
                    and item.scope == "consolidated" and item.unit == "VND"
                    and item.period_end == self.period_end
                    and item.period_start == (self.period_end if objective.period_kind == "instant" else self.period_start)
                    and item.known_as_of <= self.as_of and item.accepted_at <= self.prepared_at,
                    "invalid_bundle", "Evidence does not match the selected source axes")
            per_root[item.obligation_id].append(item.evidence_id)
        for root, (obligation, _, _) in roots.items():
            expected_ids = tuple(sorted(per_root[root]))
            require(obligation.evidence_ids == expected_ids,
                    "invalid_bundle", "Matrix evidence references do not match the evidence records")
            require(obligation.status == ("covered" if expected_ids else "gap"),
                    "invalid_bundle", "Matrix gap status does not match evidence")
        require(self.continuation_gate == PREPARED_BUNDLE_CONTINUATION_GATE,
                "invalid_bundle", "Continuation gate is server-owned")
        require(type(self.model_calls) is int and self.model_calls == 0,
                "invalid_bundle", "Prepared handoff must not make model calls")

    def to_dict(self):
        return {
            "schema_version": PREPARED_EVIDENCE_BUNDLE_SCHEMA,
            "preparation_id": self.preparation_id,
            "preparation_content_hash": self.preparation_content_hash,
            "request_hash": self.request_hash,
            "source_policy_hash": self.source_policy_hash,
            "original_preparation_schema": self.original_preparation_schema,
            "as_of": self.as_of.isoformat(),
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "prepared_at": _utc_iso(self.prepared_at),
            "expires_at": _utc_iso(self.expires_at),
            "objectives": [item.to_dict() for item in self.objectives],
            "evidence": [item.to_dict() for item in self.evidence],
            "continuation_gate": self.continuation_gate,
            "model_calls": self.model_calls,
        }

    @property
    def content_hash(self):
        """Canonical integrity digest only; it does not prove current rights."""
        return digest(self.to_dict())

    @property
    def bundle_hash(self):
        return self.content_hash

    @classmethod
    def from_dict(cls, value):
        fields = frozenset(cls.__dataclass_fields__) | {"schema_version"}
        data = dict(_wire_object(value, fields, "prepared bundle"))
        require(data.pop("schema_version") == PREPARED_EVIDENCE_BUNDLE_SCHEMA,
                "unsupported_version", "Unsupported prepared bundle")
        for key in ("as_of", "period_start", "period_end"):
            data[key] = _wire_date(data[key], key)
        for key in ("prepared_at", "expires_at"):
            data[key] = _wire_datetime(data[key], key)
        require(type(data["objectives"]) is list and type(data["evidence"]) is list,
                "invalid_shape", "Bundle objectives and evidence must be arrays")
        data["objectives"] = tuple(PreparedEvidenceObjective.from_dict(item) for item in data["objectives"])
        data["evidence"] = tuple(PreparedEvidenceRecord.from_dict(item) for item in data["evidence"])
        return cls(**data)
