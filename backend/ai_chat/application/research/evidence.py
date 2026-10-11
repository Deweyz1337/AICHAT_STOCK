"""Consumer admission and closed-evidence factual publication guards."""

from datetime import datetime, timezone
from typing import Protocol

from ...domain.research_contracts import ResearchRequest, ResearchPlan, ResearchRunSnapshot, canonical_request_hash, _aware_datetime
from ...domain.research_execution import ResearchAuthority
from ...domain.research_evidence import (
    AcceptedEvidence, CandidateObservation, ResearchArtifactManifest,
    ResearchEvidenceReference, ResearchEvidenceRequirement, ResearchFinding,
    ResearchSourceGrant, require,
)


class ResearchEvidencePort(Protocol):
    def retrieve(self, requirement: ResearchEvidenceRequirement, *, request: ResearchRequest,
                 authority: ResearchAuthority) -> tuple[CandidateObservation, ...]: ...


class ResearchSourceAuthorityPort(Protocol):
    def current_grant(self, reference: ResearchEvidenceReference, *, authority: ResearchAuthority,
                      now: datetime) -> ResearchSourceGrant: ...


def validate_source_grant(reference, grant, authority, *, now, fixture_allowed=False):
    _aware_datetime(now, "now")
    require(type(reference) is ResearchEvidenceReference and type(grant) is ResearchSourceGrant
            and type(authority) is ResearchAuthority and type(fixture_allowed) is bool,
            "invalid_evidence", "Invalid source authority inputs")
    require(authority.allowed and (grant.tenant_id, grant.principal_id, grant.authorization_epoch, grant.policy_epoch)
            == (authority.tenant_id, authority.principal_id, authority.authorization_epoch, authority.policy_epoch),
            "authorization_changed", "Source authority no longer matches owner")
    require((grant.source_id, grant.source_version, grant.source_hash)
            == (reference.source_id, reference.source_version, reference.source_hash),
            "source_changed", "Source identity changed")
    require(grant.published and not grant.revoked and grant.access and grant.process and grant.persist
            and grant.raw_display and grant.derived_display,
            "source_forbidden", "Required source rights are unavailable")
    require(now.astimezone(timezone.utc) < grant.valid_until.astimezone(timezone.utc),
            "source_expired", "Source authorization expired")
    require(grant.fixture == (reference.source_kind == "fixture") and (not grant.fixture or fixture_allowed),
            "fixture_forbidden", "Fixture source cannot enter a real research artifact")


def admit_observation(observation, requirement, request, authority, source_authority, *, now, fixture_allowed=False):
    _aware_datetime(now, "now")
    require(type(observation) is CandidateObservation and type(requirement) is ResearchEvidenceRequirement
            and type(request) is ResearchRequest and type(authority) is ResearchAuthority
            and type(fixture_allowed) is bool, "invalid_evidence", "Invalid admission inputs")
    ref = observation.reference
    require(requirement.entity_id in request.entity_ids and request.period_start <= requirement.period_start
            <= requirement.period_end <= request.period_end, "evidence_mismatch", "Requirement outside request")
    for key in ("obligation_id", "entity_id", "period_start", "period_end", "period_kind", "scope", "unit"):
        require(getattr(ref, key) == getattr(requirement, key), "evidence_mismatch", f"Evidence {key} does not match")
    require(ref.known_as_of <= request.as_of, "future_evidence", "Evidence was not known as of request date")
    require(ref.coverage in {"exact", "partial"} and (not requirement.require_exact or ref.coverage == "exact"),
            "insufficient_evidence", "Evidence coverage does not meet requirement")
    grant = source_authority.current_grant(ref, authority=authority, now=now)
    validate_source_grant(ref, grant, authority, now=now, fixture_allowed=fixture_allowed)
    return AcceptedEvidence(observation, grant, now)


def validate_artifact(artifact, request, plan, run, authority, source_authority, *, now, fixture_allowed=False):
    _aware_datetime(now, "now")
    require(type(artifact) is ResearchArtifactManifest and type(request) is ResearchRequest
            and type(plan) is ResearchPlan and type(run) is ResearchRunSnapshot and type(authority) is ResearchAuthority
            and type(fixture_allowed) is bool,
            "invalid_artifact", "Invalid artifact inputs")
    require(artifact.run_id == run.run_id and artifact.request_hash == run.request_hash == plan.request_hash
            == canonical_request_hash(request) and artifact.plan_version == run.plan_version == plan.version
            and artifact.as_of == request.as_of, "artifact_mismatch", "Artifact identity mismatch")
    require(not run.cancel_requested and authority.allowed, "authorization_changed", "Publication is no longer permitted")
    require(request.answer_kind == "factual_memo", "directional_gated", "Directional research has not passed acceptance")
    require(len(artifact.evidence) <= 128 and len(artifact.findings) <= 128, "invalid_artifact", "Artifact too large")
    refs = [item.observation.reference for item in artifact.evidence]
    require(len({ref.evidence_id for ref in refs}) == len(refs), "duplicate_evidence", "Duplicate evidence IDs")
    require(len({item.finding_id for item in artifact.findings}) == len(artifact.findings),
            "duplicate_finding", "Duplicate finding IDs")
    require(artifact.fixture == any(item.grant.fixture for item in artifact.evidence)
            or (artifact.fixture and not artifact.evidence and fixture_allowed),
            "fixture_mismatch", "Artifact fixture label does not match evidence")
    evidence = {item.observation.reference.evidence_id: item for item in artifact.evidence}
    for item in artifact.evidence:
        ref = item.observation.reference
        require(item.accepted_at.astimezone(timezone.utc) <= now.astimezone(timezone.utc),
                "future_evidence", "Admission timestamp is in the future")
        require(ref.obligation_id in plan.root_obligation_ids and ref.entity_id in request.entity_ids
                and request.period_start <= ref.period_start <= ref.period_end <= request.period_end
                and ref.known_as_of <= request.as_of, "evidence_mismatch", "Evidence outside request")
        current = source_authority.current_grant(ref, authority=authority, now=now)
        validate_source_grant(ref, current, authority, now=now, fixture_allowed=fixture_allowed)
        require(current.source_epoch == item.grant.source_epoch, "source_changed", "Source epoch changed after admission")
    covered = set()
    for finding in artifact.findings:
        require(finding.obligation_id in plan.root_obligation_ids, "invalid_finding", "Unknown obligation")
        require(finding.kind == "fact", "unsupported_finding", "Inference/assumption acceptance is not enabled")
        require(all(key in evidence for key in finding.evidence_ids), "unsupported_claim", "Unknown citation")
        cited = [evidence[key].observation for key in finding.evidence_ids]
        require(all(item.reference.obligation_id == finding.obligation_id for item in cited),
                "unsupported_claim", "Citation belongs to a different obligation")
        # Exact producer statement/value is the conservative factual validator.
        # A model cannot certify a new factual paraphrase or invent a number.
        require(any(item.text == finding.text and item.value == finding.value for item in cited),
                "unsupported_claim", "Citation does not support factual statement/value")
        if all(item.reference.coverage == "exact" for item in cited):
            covered.add(finding.obligation_id)
    missing = set(plan.root_obligation_ids) - covered
    require(set(artifact.missing_obligations) == missing, "completion_mismatch", "Missing obligations were hidden")
    expected = "full" if not missing else "partial" if artifact.findings else "insufficient"
    require(artifact.answer_state == expected, "completion_mismatch", "Answer state does not match evidence")
    require(not missing or bool(artifact.limitations), "completion_mismatch", "Incomplete answer requires limitations")
    return artifact


def render_artifact(artifact: ResearchArtifactManifest) -> str:
    lines = ["Synthetic fixture research" if artifact.fixture else "Research memo", f"As of: {artifact.as_of}"]
    for finding in artifact.findings:
        value = f" ({finding.value})" if finding.value is not None else ""
        lines.append(f"- {finding.text}{value} [{', '.join(finding.evidence_ids)}]")
    if artifact.missing_obligations:
        lines.append("Missing obligations: " + ", ".join(artifact.missing_obligations))
    lines.extend("Limitation: " + item for item in artifact.limitations)
    return "\n".join(lines)
