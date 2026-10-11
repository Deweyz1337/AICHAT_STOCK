"""Load a fresh source preparation as a model-neutral evidence handoff."""

from datetime import timedelta

from ...domain.research_contracts import ResearchContractError, ResearchRequest, _aware_datetime, _hash
from ...domain.research_evidence import identifier, require
from ...domain.research_preparation import (
    PREPARATION_SCHEMA_V1,
    PREPARATION_SCHEMA_V2,
    ResearchPreparationSnapshot,
)
from ...domain.research_preparation_request import ResearchPreparationRequest
from ...domain.research_prepared_bundle import (
    PREPARED_BUNDLE_CONTINUATION_GATE,
    PreparedEvidenceBundle,
    PreparedEvidenceEntity,
    PreparedEvidenceObligation,
    PreparedEvidenceObjective,
    PreparedEvidenceRecord,
)
from .preparation_catalog import OBJECTIVE_CATALOG, OBJECTIVE_ORDER, legacy_objective_id


_LOAD_BOUND = timedelta(seconds=60)


def _request_objectives(request):
    if type(request) is ResearchPreparationRequest:
        return request.objective_ids, PREPARATION_SCHEMA_V2
    if type(request) is ResearchRequest:
        objective_id = legacy_objective_id(request.question)
        require(objective_id is not None, "unsupported_scope", "V1 request is not a permitted catalog template")
        return (objective_id,), PREPARATION_SCHEMA_V1
    raise ResearchContractError("invalid_preparation", "Unsupported preparation request")


def _record(accepted):
    observation = accepted.observation
    reference = observation.reference
    require(not accepted.grant.fixture and reference.coverage == "exact",
            "invalid_preparation", "Only admitted non-fixture exact evidence can enter a bundle")
    return PreparedEvidenceRecord(
        evidence_id=reference.evidence_id,
        obligation_id=reference.obligation_id,
        entity_id=reference.entity_id,
        source_kind=reference.source_kind,
        source_id=reference.source_id,
        source_version=reference.source_version,
        source_hash=reference.source_hash,
        locator=reference.locator,
        period_start=reference.period_start,
        period_end=reference.period_end,
        period_kind=reference.period_kind,
        known_as_of=reference.known_as_of,
        scope=reference.scope,
        unit=reference.unit,
        text=observation.text,
        value=observation.value,
        accepted_at=accepted.accepted_at,
        policy_version=accepted.policy_version,
        validator_version=accepted.validator_version,
    )


def _build_bundle(snapshot):
    request = snapshot.request
    objective_ids, schema = _request_objectives(request)
    objective_rank = {objective_id: index for index, objective_id in enumerate(OBJECTIVE_ORDER)}
    objective_ids = tuple(sorted(objective_ids, key=objective_rank.__getitem__))
    entity_ids = tuple(sorted(request.entity_ids))
    requirements = {item.obligation_id: item for item in snapshot.requirements}
    expected_roots = {}

    for objective_id in objective_ids:
        objective = OBJECTIVE_CATALOG[objective_id]
        start = request.period_end if objective.period_kind == "instant" else request.period_start
        for entity_id in entity_ids:
            for kind in ("metric", "excerpt"):
                root = f"{kind}:{entity_id}:{objective_id}"
                expected_roots[root] = (objective, entity_id, kind, start)

    require(set(requirements) == set(expected_roots), "invalid_preparation",
            "Preparation roots do not match the selected catalog matrix")
    for root, (objective, entity_id, _kind, start) in expected_roots.items():
        requirement = requirements[root]
        require(requirement.entity_id == entity_id and requirement.period_start == start
                and requirement.period_end == request.period_end
                and requirement.period_kind == objective.period_kind
                and requirement.scope == "consolidated" and requirement.unit == "VND"
                and requirement.require_exact is True,
                "invalid_preparation", "Preparation requirement differs from its catalog root")

    records = tuple(sorted((_record(item) for item in snapshot.evidence),
                           key=lambda item: (item.obligation_id, item.evidence_id)))
    records_by_root = {root: [] for root in expected_roots}
    for item in records:
        require(item.obligation_id in records_by_root, "invalid_preparation",
                "Evidence is outside the selected catalog matrix")
        records_by_root[item.obligation_id].append(item.evidence_id)

    missing = tuple(item.obligation_id for item in snapshot.requirements
                    if not records_by_root[item.obligation_id])
    require(snapshot.missing_obligations == missing, "invalid_preparation",
            "Preparation gap list differs from its evidence matrix")

    objectives = []
    for objective_id in objective_ids:
        catalog = OBJECTIVE_CATALOG[objective_id]
        entities = []
        for entity_id in entity_ids:
            obligations = []
            for kind in ("metric", "excerpt"):
                root = f"{kind}:{entity_id}:{objective_id}"
                evidence_ids = tuple(sorted(records_by_root[root]))
                obligations.append(PreparedEvidenceObligation(
                    obligation_id=root,
                    kind=kind,
                    evidence_ids=evidence_ids,
                    status="covered" if evidence_ids else "gap",
                ))
            entities.append(PreparedEvidenceEntity(entity_id, tuple(obligations)))
        objectives.append(PreparedEvidenceObjective(
            objective_id=objective_id,
            label=catalog.label,
            period_kind=catalog.period_kind,
            entities=tuple(entities),
        ))

    return PreparedEvidenceBundle(
        preparation_id=snapshot.preparation_id,
        preparation_content_hash=snapshot.content_hash,
        request_hash=snapshot.request_hash,
        source_policy_hash=snapshot.source_policy_hash,
        original_preparation_schema=schema,
        as_of=request.as_of,
        period_start=request.period_start,
        period_end=request.period_end,
        prepared_at=snapshot.prepared_at,
        expires_at=snapshot.expires_at,
        objectives=tuple(objectives),
        evidence=records,
        continuation_gate=PREPARED_BUNDLE_CONTINUATION_GATE,
        model_calls=0,
    )


def load_prepared_bundle(repository, preparation_id, expected_content_hash, authority, source, *, clock):
    """Return a canonical bundle only after a fresh owner/right-validated read.

    The repository read remains authoritative. The bundle digest and parser are
    structural integrity tools only; neither confers source rights or permits
    future use without resolving and validating the preparation again.
    """
    identifier(preparation_id, "preparation_id")
    _hash(expected_content_hash, "expected_content_hash")
    require(callable(clock), "invalid_request", "clock must be callable")
    started = clock()
    _aware_datetime(started, "clock")
    deadline = started + _LOAD_BOUND

    # read() scopes by owner and rechecks current policy/grants/epochs/expiry.
    snapshot = repository.read(preparation_id, authority, source, now=started)
    after_read = clock()
    _aware_datetime(after_read, "clock")
    require(started <= after_read < deadline, "deadline_exceeded", "Prepared bundle read exceeded its deadline")
    require(type(snapshot) is ResearchPreparationSnapshot,
            "invalid_preparation", "Repository returned an invalid source package")
    require(snapshot.preparation_id == preparation_id, "preparation_conflict",
            "Preparation ID changed during bundle read")
    require(snapshot.content_hash == expected_content_hash, "preparation_conflict",
            "Preparation content binding changed")
    require(snapshot.prepared_at <= after_read < snapshot.expires_at,
            "source_expired", "Source package expired during bundle read")

    bundle = _build_bundle(snapshot)
    before_return = clock()
    _aware_datetime(before_return, "clock")
    require(after_read <= before_return < deadline, "deadline_exceeded", "Prepared bundle build exceeded its deadline")
    require(snapshot.prepared_at <= before_return < snapshot.expires_at,
            "source_expired", "Source package expired before bundle return")
    return bundle
