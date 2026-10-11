"""Explicit synthetic adapters; never substitute these for governed live sources."""

from ..domain.research_evidence import CandidateObservation, ResearchSourceGrant, require


class FixtureResearchEvidencePort:
    def __init__(self, observations: tuple[CandidateObservation, ...]):
        require(type(observations) is tuple and all(type(item) is CandidateObservation
                and item.reference.source_kind == "fixture" for item in observations),
                "invalid_evidence", "Fixture adapter needs immutable synthetic observations")
        self.observations = observations

    def validate_access(self, requirements, *, authority, source_authority, now):
        from ..application.research.evidence import validate_source_grant
        roots = {item.obligation_id for item in requirements}
        for item in self.observations:
            if item.reference.obligation_id in roots:
                grant = source_authority.current_grant(item.reference, authority=authority, now=now)
                validate_source_grant(item.reference, grant, authority, now=now, fixture_allowed=True)

    def retrieve(self, requirement, *, request, authority):
        require(authority.allowed, "source_forbidden", "Research authority denied")
        return tuple(item for item in self.observations if item.reference.obligation_id == requirement.obligation_id)


class FixtureResearchSourceAuthority:
    def __init__(self, grants: tuple[ResearchSourceGrant, ...]):
        require(type(grants) is tuple and all(type(item) is ResearchSourceGrant and item.fixture for item in grants),
                "invalid_evidence", "Fixture authority needs synthetic grants")
        self.grants = {(item.tenant_id, item.principal_id, item.source_id, item.source_version): item for item in grants}

    def current_grant(self, reference, *, authority, now):
        key = (authority.tenant_id, authority.principal_id, reference.source_id, reference.source_version)
        require(key in self.grants, "source_forbidden", "No current source grant")
        return self.grants[key]
