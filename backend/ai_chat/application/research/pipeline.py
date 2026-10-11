"""Bounded retrieval DAG and one closed-evidence factual finalization."""

from datetime import date
from decimal import Decimal
from typing import Protocol

from ...domain.research_contracts import ResearchUsage, ResearchRequest, ResearchPlan
from ...domain.research_evidence import (
    AcceptedEvidence, ResearchArtifactManifest, ResearchEvidenceRequirement,
    ResearchFinding, require,
)
from .evidence import admit_observation, validate_source_grant


class ResearchSynthesisPort(Protocol):
    model_version: str
    fixture: bool

    def finalize(self, evidence: tuple[AcceptedEvidence, ...], *, request: ResearchRequest,
                 plan: ResearchPlan) -> tuple[tuple[ResearchFinding, ...], ResearchUsage]: ...


class FixtureResearchSynthesizer:
    model_version = "fixture-synthesis/v1"
    fixture = True

    def finalize(self, evidence, *, request, plan):
        findings = tuple(ResearchFinding(f"finding-{index}", item.observation.reference.obligation_id,
            "fact", item.observation.text, (item.observation.reference.evidence_id,), item.observation.value)
            for index, item in enumerate(evidence, 1))
        return findings, ResearchUsage(llm_calls=1, input_tokens=10, output_tokens=10)


class ResearchPipeline:
    def __init__(self, repository, evidence_port, source_authority, synthesizer, *, fixture_allowed=False, live_allowed=False):
        require(type(fixture_allowed) is bool and type(live_allowed) is bool, "invalid_request", "Invalid research setting")
        fixture = getattr(synthesizer, "fixture", None)
        require(type(fixture) is bool and ((fixture_allowed and fixture and not live_allowed)
                or (live_allowed and not fixture and not fixture_allowed)),
                "research_gated", "Research must use one explicitly enabled mode")
        self.fixture = fixture
        self.repository = repository
        self.evidence_port = evidence_port
        self.source_authority = source_authority
        self.synthesizer = synthesizer

    def execute(self, run_id, authority, requirements, *, clock):
        require(type(requirements) is tuple and all(type(item) is ResearchEvidenceRequirement for item in requirements),
                "invalid_evidence", "Requirements must be immutable")
        lease = self.repository.acquire(run_id, authority, now=clock(), ttl_seconds=120)
        if lease is None:
            return None
        payload = self.repository.resume_payload(lease, authority, now=clock())
        request = ResearchRequest.from_dict(payload["request"])
        plan = ResearchPlan.from_dict(payload["plan"])
        require(request.answer_kind == "factual_memo", "directional_gated", "Directional acceptance is unavailable")
        require({item.obligation_id for item in requirements} == set(plan.root_obligation_ids)
                and len(requirements) == len(plan.root_obligation_ids), "invalid_plan", "Requirement roots differ from plan")
        require(len(plan.steps) >= 2 and plan.steps[-1].kind == "finalize"
                and all(step.kind == "retrieve" for step in plan.steps[:-1]),
                "unsupported_plan", "This factual pipeline supports bounded retrieval then one finalization")
        completed = list(payload["checkpoint"]["completed_step_ids"]) if payload["checkpoint"] else []
        evidence = tuple(AcceptedEvidence.from_dict(item) for receipt in payload["receipts"]
                         for item in receipt.get("evidence", []))
        findings = tuple(ResearchFinding.from_dict(item) for receipt in payload["receipts"]
                         for item in receipt.get("findings", []))
        for step in plan.steps:
            if step.step_id in completed:
                continue
            # The adapter performs a source-rights preflight before any paid read.
            step_requirements = tuple(item for item in requirements if item.obligation_id in step.obligation_ids)
            if step.kind == "retrieve":
                self.evidence_port.validate_access(step_requirements, authority=authority,
                    source_authority=self.source_authority, now=clock())
            else:
                for item in evidence:
                    current = self.source_authority.current_grant(item.observation.reference,
                        authority=authority, now=clock())
                    validate_source_grant(item.observation.reference, current, authority, now=clock(), fixture_allowed=self.fixture)
                    require(current.source_epoch == item.grant.source_epoch, "source_changed", "Evidence changed before finalization")
                if hasattr(self.synthesizer, "preflight"):
                    self.synthesizer.preflight(evidence, request=request, plan=plan)
            attempt_id = self.repository.prepare_attempt(lease, authority, step.step_id,
                allowance=Decimal("1"), allocated_usage=step.allocation, now=clock())
            self.repository.mark_dispatched(lease, authority, attempt_id, now=clock())
            if step.kind == "retrieve":
                admitted = []
                for requirement in step_requirements:
                    candidates = self.evidence_port.retrieve(requirement, request=request, authority=authority)
                    require(type(candidates) is tuple and len(candidates) <= 128,
                            "invalid_evidence", "Evidence retrieval exceeded bounds")
                    for candidate in candidates:
                        admitted.append(admit_observation(candidate, requirement, request, authority,
                            self.source_authority, now=clock(), fixture_allowed=self.fixture))
                require(len(evidence) + len(admitted) <= 128, "invalid_evidence", "Combined evidence exceeded bounds")
                evidence = (*evidence, *admitted)
                output = {"evidence": [item.to_dict() for item in admitted]}
                usage = ResearchUsage(tool_calls=1)
                cost = Decimal("0")
            else:
                from .provider_contracts import ResearchProviderFailure
                try:
                    findings, usage = self.synthesizer.finalize(evidence, request=request, plan=plan)
                except ResearchProviderFailure as exc:
                    if exc.code == "provider_quota_exhausted":
                        self.repository.block_provider(self.synthesizer.provider_key)
                    if exc.receipt:
                        self.repository.record_provider_receipt(run_id, authority, attempt_id, exc.receipt)
                    if exc.usage is not None:
                        # A refused/invalid result can still have confirmed
                        # usage. Keep that receipt even though it cannot publish.
                        self.repository.resolve_attempt(run_id, authority, attempt_id, outcome="confirmed",
                            actual_cost=self.synthesizer.confirmed_internal_cost,
                            actual_usage=exc.usage, output=None, now=clock())
                    raise
                require(type(findings) is tuple and all(type(item) is ResearchFinding for item in findings),
                        "invalid_finding", "Synthesizer must return immutable typed findings")
                output = {"findings": [item.to_dict() for item in findings]}
                if not self.fixture:
                    output["provider_receipt"] = self.synthesizer.last_receipt
                    self.repository.record_provider_receipt(run_id, authority, attempt_id, self.synthesizer.last_receipt)
                cost = Decimal("0") if self.fixture else self.synthesizer.confirmed_internal_cost
            self.repository.resolve_attempt(run_id, authority, attempt_id, outcome="confirmed", actual_cost=cost,
                actual_usage=usage, output=output, now=clock())
            completed.append(step.step_id)
            self.repository.checkpoint(lease, authority, tuple(completed), now=clock())
        evidence_ids = {item.observation.reference.evidence_id for item in evidence}
        require(all(set(finding.evidence_ids) <= evidence_ids for finding in findings),
                "unsupported_claim", "Synthesizer cited unavailable evidence")
        covered = {finding.obligation_id for finding in findings if all(
            next(item for item in evidence if item.observation.reference.evidence_id == evidence_id)
            .observation.reference.coverage == "exact" for evidence_id in finding.evidence_ids)}
        missing = tuple(key for key in plan.root_obligation_ids if key not in covered)
        artifact = ResearchArtifactManifest(run_id, plan.request_hash, plan.version, request.as_of,
            "full" if not missing else "partial" if findings else "insufficient", findings, evidence, missing,
            (("Synthetic fixtures; no live source or provider was used.",) if self.fixture else
             ("Factual source selection only; no causal, directional or completeness inference.",
              "Provider tokens are measured; internal quota credits are not a reconciled provider invoice."))
             + (("Some obligations lack exact evidence.",) if missing else ()),
            self.synthesizer.model_version, self.fixture)
        self.repository.advance(lease, authority, "validating", now=clock())
        self.repository.advance(lease, authority, "publishing", now=clock())
        artifact_id = self.repository.publish(lease, authority, artifact, self.source_authority,
                                              now=clock(), fixture_allowed=self.fixture)
        self.repository.settle(run_id, authority)
        return artifact_id
