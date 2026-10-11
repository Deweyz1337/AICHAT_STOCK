"""An immutable source package, deliberately separate from a research answer/job."""
from dataclasses import dataclass
from datetime import datetime

from .research_contracts import (ResearchContractError, ResearchRequest, _aware_datetime,
                                 _hash, _wire_date, _wire_datetime, _wire_object, canonical_request_hash)
from .research_evidence import (AcceptedEvidence, ResearchEvidenceRequirement, digest,
                                identifier, require, wire)
from .research_preparation_request import (ResearchPreparationRequest,
                                           canonical_preparation_request_hash)


PREPARATION_SCHEMA_V1 = "research-preparation/v1"
PREPARATION_SCHEMA_V2 = "research-preparation/v2"


@dataclass(frozen=True)
class ResearchPreparationSnapshot:
    preparation_id: str
    request: ResearchRequest | ResearchPreparationRequest
    request_hash: str
    source_policy_hash: str
    prepared_at: datetime
    expires_at: datetime
    requirements: tuple[ResearchEvidenceRequirement, ...]
    evidence: tuple[AcceptedEvidence, ...]
    missing_obligations: tuple[str, ...]

    def __post_init__(self):
        identifier(self.preparation_id, "preparation_id")
        is_v1 = type(self.request) is ResearchRequest
        is_v2 = type(self.request) is ResearchPreparationRequest
        require(is_v1 or is_v2, "invalid_preparation", "Invalid request")
        _hash(self.request_hash, "request_hash")
        _hash(self.source_policy_hash, "source_policy_hash")
        expected_request_hash = (canonical_request_hash(self.request) if is_v1
                                 else canonical_preparation_request_hash(self.request))
        require(self.request_hash == expected_request_hash, "request_conflict", "Request hash changed")
        for key in ("prepared_at", "expires_at"):
            _aware_datetime(getattr(self, key), key)
        require(self.prepared_at < self.expires_at, "invalid_preparation", "Invalid lifetime")
        max_roots = 4 if is_v1 else 12
        require(type(self.requirements) is tuple and 1 <= len(self.requirements) <= max_roots
                and all(type(item) is ResearchEvidenceRequirement for item in self.requirements),
                "invalid_preparation", "Invalid requirements")
        roots = {item.obligation_id for item in self.requirements}
        require(len(roots) == len(self.requirements), "invalid_preparation", "Duplicate requirements")
        require(type(self.evidence) is tuple and len(self.evidence) <= 128
                and all(type(item) is AcceptedEvidence and not item.grant.fixture for item in self.evidence),
                "invalid_preparation", "Only admitted real-source evidence can enter this package")
        refs = [item.observation.reference for item in self.evidence]
        require(len({item.evidence_id for item in refs}) == len(refs), "duplicate_evidence", "Duplicate source evidence")
        require(all(item.obligation_id in roots and item.coverage == "exact" for item in refs),
                "invalid_preparation", "Evidence outside requirements")
        expected_missing = tuple(item.obligation_id for item in self.requirements
                                 if item.obligation_id not in {ref.obligation_id for ref in refs})
        require(type(self.missing_obligations) is tuple and self.missing_obligations == expected_missing,
                "completion_mismatch", "Source gaps must remain explicit")

    @property
    def source_state(self):
        return "ready" if not self.missing_obligations else "partial" if self.evidence else "empty"

    def to_dict(self):
        # Preserve the v1 wire shape exactly; v2 remains a separate source-only contract.
        schema_version = PREPARATION_SCHEMA_V1 if type(self.request) is ResearchRequest else PREPARATION_SCHEMA_V2
        return {"schema_version": schema_version, **wire(self), "request": self.request.to_dict()}

    @property
    def content_hash(self):
        return digest(self.to_dict())

    @classmethod
    def from_dict(cls, data):
        data = dict(_wire_object(data, frozenset(cls.__dataclass_fields__) | {"schema_version"}, "preparation"))
        schema_version = data.pop("schema_version")
        if schema_version == PREPARATION_SCHEMA_V1:
            data["request"] = ResearchRequest.from_dict(data["request"])
            max_roots = 4
        elif schema_version == PREPARATION_SCHEMA_V2:
            data["request"] = ResearchPreparationRequest.from_dict(data["request"])
            max_roots = 12
        else:
            raise ResearchContractError("unsupported_version", "Unsupported preparation")
        for key in ("prepared_at", "expires_at"):
            data[key] = _wire_datetime(data[key], key)
        require(type(data["requirements"]) is list and type(data["evidence"]) is list
                and type(data["missing_obligations"]) is list, "invalid_shape", "Expected arrays")
        require(1 <= len(data["requirements"]) <= max_roots, "invalid_preparation", "Invalid requirements")
        requirements = []
        for raw in data["requirements"]:
            raw = dict(_wire_object(raw, frozenset(ResearchEvidenceRequirement.__dataclass_fields__), "requirement"))
            for key in ("period_start", "period_end"):
                raw[key] = _wire_date(raw[key], key)
            requirements.append(ResearchEvidenceRequirement(**raw))
        data["requirements"] = tuple(requirements)
        data["evidence"] = tuple(AcceptedEvidence.from_dict(item) for item in data["evidence"])
        data["missing_obligations"] = tuple(data["missing_obligations"])
        return cls(**data)
