"""Durable, source-fenced one-call execution for prepared research jobs."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Protocol

from ...domain.research_contracts import (
    ResearchContractError,
    ResearchRequest,
    ResearchUsage,
    _aware_datetime,
)
from ...domain.research_evidence import (
    EVIDENCE_POLICY,
    VALIDATOR_VERSION,
    AcceptedEvidence,
    ResearchFinding,
    require,
)
from ...domain.research_preparation_request import ResearchPreparationRequest
from ...domain.research_prepared_bundle import PreparedEvidenceBundle
from ...domain.research_prepared_job import (
    TEST_DOUBLE_MODEL_VERSION,
    TEST_DOUBLE_PROVENANCE,
    ResearchClosedReceipt,
    ResearchPreparedArtifactManifest,
    ResearchPreparedJobRequest,
    ResearchPreparedPlan,
    canonical_closed_evidence_hash,
    canonical_prepared_job_request_hash,
)
from .prepared_job import (
    PreparedContext,
    load_prepared_context,
    monotonic_clock,
    require_prepared_context_current,
)


class PreparedSynthesisPort(Protocol):
    """Select IDs from the immutable prepared bundle; never author facts."""

    model_version: str
    fixture: bool

    def finalize(
        self,
        bundle: PreparedEvidenceBundle,
        *,
        request: ResearchRequest | ResearchPreparationRequest,
        plan: ResearchPreparedPlan,
    ) -> tuple[tuple[str, ...], ResearchUsage]: ...


class FixturePreparedSynthesizer:
    """Deterministic in-process test double for the deferred one-call gate."""

    model_version = TEST_DOUBLE_MODEL_VERSION
    fixture = True

    def finalize(self, bundle, *, request, plan):
        del request, plan
        return tuple(item.evidence_id for item in bundle.evidence), ResearchUsage(
            llm_calls=1, input_tokens=10, output_tokens=10
        )


def render_prepared_artifact(artifact: ResearchPreparedArtifactManifest) -> str:
    """Render only server-validated facts, source gaps and provenance."""
    provenance = (
        f"execution={artifact.execution_provenance}; "
        f"source={artifact.source_provenance}; provider_calls={artifact.provider_calls}"
    )
    lines = [
        "Synthetic prepared research" if artifact.fixture else "Prepared research memo",
        f"As of: {artifact.as_of.isoformat()}",
        f"Provenance: {provenance}",
    ]
    for finding in artifact.findings:
        citation_text = ", ".join(finding.evidence_ids)
        value = f" ({finding.value})" if finding.value is not None else ""
        lines.append(f"- {finding.text}{value} [{citation_text}]")
    if artifact.missing_obligations:
        lines.append(
            "Missing obligations: " + ", ".join(artifact.missing_obligations)
        )
    if artifact.source_missing_obligations:
        lines.append(
            "Source gaps: " + ", ".join(artifact.source_missing_obligations)
        )
    lines.extend("Limitation: " + item for item in artifact.limitations)
    return "\n".join(lines)


def canonical_prepared_evidence(
    evidence: tuple[AcceptedEvidence, ...],
) -> tuple[AcceptedEvidence, ...]:
    """Order immutable accepted objects by native obligation and evidence ID."""
    require(
        type(evidence) is tuple
        and all(type(item) is AcceptedEvidence for item in evidence),
        "invalid_evidence",
        "Prepared evidence must be an exact accepted-evidence tuple",
    )
    return tuple(
        sorted(
            evidence,
            key=lambda item: (
                item.observation.reference.obligation_id,
                item.observation.reference.evidence_id,
            ),
        )
    )


def findings_for_selected_ids(
    selected_ids: tuple[str, ...], evidence: tuple[AcceptedEvidence, ...]
) -> tuple[ResearchFinding, ...]:
    """Build exact facts from the closed evidence set after validating ID output."""
    require(
        type(selected_ids) is tuple
        and all(type(item) is str for item in selected_ids)
        and len(selected_ids) <= 128
        and len(set(selected_ids)) == len(selected_ids),
        "invalid_finding",
        "Finalizer must return a bounded unique tuple of evidence IDs",
    )
    by_id = {item.observation.reference.evidence_id: item for item in evidence}
    require(
        len(by_id) == len(evidence) and set(selected_ids) <= set(by_id),
        "unsupported_claim",
        "Finalizer selected evidence outside the immutable prepared set",
    )
    # Canonical source order, independent of model output ordering.
    ordered = sorted(
        selected_ids,
        key=lambda item: (
            by_id[item].observation.reference.obligation_id,
            by_id[item].observation.reference.evidence_id,
        ),
    )
    findings = []
    for index, evidence_id in enumerate(ordered, 1):
        item = by_id[evidence_id]
        reference = item.observation.reference
        findings.append(
            ResearchFinding(
                finding_id=f"prepared-finding-{index}",
                obligation_id=reference.obligation_id,
                kind="fact",
                text=item.observation.text,
                evidence_ids=(evidence_id,),
                value=item.observation.value,
            )
        )
    return tuple(findings)


def prepared_coverage(
    plan: ResearchPreparedPlan,
    evidence: tuple[AcceptedEvidence, ...],
    findings: tuple[ResearchFinding, ...],
) -> tuple[str, ...]:
    """Return all uncovered roots in the native canonical plan order."""
    by_id = {item.observation.reference.evidence_id: item for item in evidence}
    covered = set()
    for finding in findings:
        require(
            finding.obligation_id in plan.root_obligation_ids
            and finding.kind == "fact"
            and finding.evidence_ids
            and all(item in by_id for item in finding.evidence_ids),
            "unsupported_claim",
            "Finding is outside the prepared roots or evidence set",
        )
        cited = [by_id[item] for item in finding.evidence_ids]
        require(
            all(
                item.observation.reference.obligation_id == finding.obligation_id
                for item in cited
            )
            and any(
                item.observation.text == finding.text
                and item.observation.value == finding.value
                for item in cited
            ),
            "unsupported_claim",
            "Finding differs from its exact prepared evidence",
        )
        if all(item.observation.reference.coverage == "exact" for item in cited):
            covered.add(finding.obligation_id)
    return tuple(root for root in plan.root_obligation_ids if root not in covered)


def build_prepared_artifact(
    run_id: str,
    plan: ResearchPreparedPlan,
    context: PreparedContext,
    load_receipt: ResearchClosedReceipt,
    finalize_receipt: ResearchClosedReceipt,
    synthesizer: PreparedSynthesisPort,
    *,
    now: datetime,
) -> ResearchPreparedArtifactManifest:
    """Derive the manifest from exact durable receipts and fresh source context."""
    _aware_datetime(now, "now")
    require_prepared_context_current(context, now=now)
    evidence = canonical_prepared_evidence(context.snapshot.evidence)
    findings = finalize_receipt.findings
    require(
        load_receipt.evidence == evidence
        and finalize_receipt.evidence == ()
        and load_receipt.closed_evidence_hash
        == finalize_receipt.closed_evidence_hash
        == canonical_closed_evidence_hash(evidence),
        "closed_evidence_mismatch",
        "Durable receipts differ from the freshly prepared evidence set",
    )
    require(
        load_receipt.source_missing_obligations
        == finalize_receipt.source_missing_obligations
        == plan.source_missing_obligations
        == context.snapshot.missing_obligations,
        "completion_mismatch",
        "Source gaps changed during prepared execution",
    )
    missing = prepared_coverage(plan, evidence, findings)
    answer_state = (
        "full" if not missing else "partial" if findings else "insufficient"
    )
    original_expiries = [item.grant.valid_until for item in evidence]
    expires_at = min(
        [context.valid_until, context.snapshot.expires_at, *original_expiries]
    )
    require(now < expires_at, "source_expired", "Prepared rights expired before publication")
    fixture = (
        plan.execution_provenance == TEST_DOUBLE_PROVENANCE
        or plan.source_provenance == TEST_DOUBLE_PROVENANCE
    )
    model_version = (
        TEST_DOUBLE_MODEL_VERSION
        if plan.execution_provenance == TEST_DOUBLE_PROVENANCE
        else synthesizer.model_version
    )
    return ResearchPreparedArtifactManifest(
        run_id=run_id,
        request_hash=plan.request_hash,
        plan_version=plan.version,
        plan_content_hash=plan.plan_content_hash,
        as_of=plan.source_request.as_of,
        answer_state=answer_state,
        findings=findings,
        evidence=evidence,
        missing_obligations=missing,
        source_missing_obligations=plan.source_missing_obligations,
        limitations=(
            "Closed evidence selection only; no causal, directional or completeness inference.",
            "Synthetic source/model adapters were used; provider calls are deferred.",
        )
        + (("Some prepared obligations lack selected exact evidence.",) if missing else ()),
        model_version=model_version,
        fixture=fixture,
        policy_version=EVIDENCE_POLICY,
        validator_version=VALIDATOR_VERSION,
        preparation_binding=plan.preparation_binding,
        binding_hash=plan.preparation_binding.binding_hash,
        closed_evidence_hash=load_receipt.closed_evidence_hash,
        finalization_mode=plan.finalization_mode,
        execution_provenance=plan.execution_provenance,
        source_provenance=plan.source_provenance,
        provider_calls=0,
        prepared_expires_at=context.snapshot.expires_at,
        expires_at=expires_at,
    )


class PreparedResearchPipeline:
    """Execute the fixed load + closed-evidence-selection two-step plan."""

    def __init__(
        self,
        repository,
        preparation_repository,
        source_authority,
        synthesizer: PreparedSynthesisPort,
        *,
        test_double_allowed: bool = False,
    ):
        require(
            type(test_double_allowed) is bool,
            "invalid_request",
            "test_double_allowed must be boolean",
        )
        self.repository = repository
        self.preparation_repository = preparation_repository
        self.source_authority = source_authority
        self.synthesizer = synthesizer
        self.test_double_allowed = test_double_allowed

    def _require_test_mode(self):
        require(
            self.test_double_allowed,
            "provider_deferred",
            "Prepared provider execution remains deferred",
        )
        from django.conf import settings

        require(
            getattr(settings, "SETTINGS_MODULE", None)
            == "config.settings_research_test",
            "research_gated",
            "Test doubles are available only in the isolated research test profile",
        )
        require(
            type(getattr(self.synthesizer, "fixture", None)) is bool
            and self.synthesizer.fixture
            and getattr(self.synthesizer, "model_version", None)
            == TEST_DOUBLE_MODEL_VERSION,
            "research_gated",
            "Prepared tests require the named in-process finalizer double",
        )

    def _fresh_context(self, job_request, authority, *, clock):
        return load_prepared_context(
            self.preparation_repository,
            job_request,
            authority,
            self.source_authority,
            clock=clock,
        )

    @staticmethod
    def _receipt_by_step(receipts):
        result = {}
        for value in receipts:
            receipt = ResearchClosedReceipt.from_dict(value)
            require(
                receipt.step_id not in result,
                "receipt_conflict",
                "Duplicate closed receipt step",
            )
            result[receipt.step_id] = receipt
        return result

    def execute(self, run_id, authority, *, clock):
        self._require_test_mode()
        require(callable(clock), "invalid_request", "clock must be callable")
        clock = monotonic_clock(clock)
        if self.repository.settle_completed_prepared(run_id, authority):
            # Completed rows need only same-owner economic reconciliation.
            # Source freshness remains mandatory for every artifact read or
            # publication replay, but expired source packages cannot reopen a
            # completed execution or expose its stored output here.
            return None
        lease = self.repository.acquire_prepared(
            run_id,
            authority,
            self.preparation_repository,
            self.source_authority,
            clock=clock,
            ttl_seconds=120,
        )
        if lease is None:
            # A completed publication may have committed before its caller
            # recorded settlement. Settlement is idempotent and never invokes
            # the finalizer, so a retry can safely close that recovery seam.
            self.repository.settle(run_id, authority)
            return None

        payload = self.repository.resume_prepared_payload(
            lease,
            authority,
            self.preparation_repository,
            self.source_authority,
            clock=clock,
        )
        job_request = ResearchPreparedJobRequest.from_dict(payload["request"])
        plan = ResearchPreparedPlan.from_dict(payload["plan"])
        require(
            canonical_prepared_job_request_hash(job_request)
            == plan.request_hash
            == lease.request_hash
            and plan.execution_provenance == TEST_DOUBLE_PROVENANCE
            and plan.source_provenance == TEST_DOUBLE_PROVENANCE,
            "prepared_identity_mismatch",
            "Prepared run provenance or identity changed",
        )
        context = self._fresh_context(job_request, authority, clock=clock)
        require(
            context.binding == plan.preparation_binding
            and context.snapshot.request == plan.source_request
            and context.snapshot.missing_obligations
            == plan.source_missing_obligations,
            "preparation_conflict",
            "Current source preparation differs from the durable plan",
        )
        require_prepared_context_current(context, now=clock())

        completed = (
            tuple(payload["checkpoint"]["completed_step_ids"])
            if payload["checkpoint"]
            else ()
        )
        receipts = self._receipt_by_step(payload["receipts"])
        evidence = receipts.get("load-prepared")
        if evidence is not None:
            evidence_values = evidence.evidence
            closed_hash = evidence.closed_evidence_hash
        else:
            evidence_values = ()
            closed_hash = canonical_closed_evidence_hash(())

        for step in plan.steps:
            if step.step_id in completed:
                continue
            if step.step_id == "load-prepared":
                context = self.repository.prepare_prepared_context(
                    lease,
                    authority,
                    self.preparation_repository,
                    self.source_authority,
                    clock=clock,
                )
                attempt_id = self.repository.prepare_prepared_attempt(
                    lease,
                    authority,
                    step.step_id,
                    self.preparation_repository,
                    self.source_authority,
                    clock=clock,
                    allowance=Decimal(1),
                    allocated_usage=step.allocation,
                )
                context = self.repository.mark_prepared_dispatched(
                    lease,
                    authority,
                    attempt_id,
                    self.preparation_repository,
                    self.source_authority,
                    clock=clock,
                )
                evidence_values = canonical_prepared_evidence(
                    context.snapshot.evidence
                )
                require(
                    len(evidence_values) <= 128,
                    "invalid_evidence",
                    "Prepared evidence exceeds the receipt limit",
                )
                closed_hash = canonical_closed_evidence_hash(evidence_values)
                receipt = ResearchClosedReceipt(
                    run_id=lease.run_id,
                    attempt_id=attempt_id,
                    step_id=step.step_id,
                    request_hash=plan.request_hash,
                    plan_version=plan.version,
                    plan_content_hash=plan.plan_content_hash,
                    preparation_binding=plan.preparation_binding,
                    binding_hash=plan.preparation_binding.binding_hash,
                    closed_evidence_hash=closed_hash,
                    source_missing_obligations=plan.source_missing_obligations,
                    evidence=evidence_values,
                    findings=(),
                    usage=ResearchUsage(tool_calls=1),
                    execution_provenance=plan.execution_provenance,
                    source_provenance=plan.source_provenance,
                    provider_calls=0,
                )
                self.repository.resolve_prepared_attempt(
                    lease,
                    authority,
                    attempt_id,
                    receipt,
                    self.preparation_repository,
                    self.source_authority,
                    actual_usage=receipt.usage,
                    clock=clock,
                )
                receipts[step.step_id] = receipt
            elif step.step_id == "finalize":
                require(
                    "load-prepared" in receipts,
                    "checkpoint_dependencies",
                    "Prepared evidence must be durable before selection",
                )
                context = self.repository.prepare_prepared_context(
                    lease,
                    authority,
                    self.preparation_repository,
                    self.source_authority,
                    clock=clock,
                )
                load_receipt = receipts["load-prepared"]
                canonical_evidence = canonical_prepared_evidence(
                    context.snapshot.evidence
                )
                require(
                    load_receipt.evidence == canonical_evidence
                    and load_receipt.closed_evidence_hash
                    == canonical_closed_evidence_hash(canonical_evidence),
                    "closed_evidence_mismatch",
                    "Prepared evidence changed before finalization",
                )
                attempt_id = self.repository.prepare_prepared_attempt(
                    lease,
                    authority,
                    step.step_id,
                    self.preparation_repository,
                    self.source_authority,
                    clock=clock,
                    allowance=Decimal(1),
                    allocated_usage=step.allocation,
                )
                context = self.repository.mark_prepared_dispatched(
                    lease,
                    authority,
                    attempt_id,
                    self.preparation_repository,
                    self.source_authority,
                    clock=clock,
                )
                canonical_evidence = canonical_prepared_evidence(
                    context.snapshot.evidence
                )
                require(
                    load_receipt.evidence == canonical_evidence
                    and load_receipt.closed_evidence_hash
                    == canonical_closed_evidence_hash(canonical_evidence),
                    "closed_evidence_mismatch",
                    "Prepared evidence changed at the finalizer dispatch boundary",
                )
                selected_ids, usage = self.synthesizer.finalize(
                    context.bundle,
                    request=plan.source_request,
                    plan=plan,
                )
                require(
                    type(usage) is ResearchUsage
                    and usage.llm_calls == 1
                    and usage.tool_calls == 0
                    and usage.search_calls == 0
                    and usage.input_tokens <= step.allocation.input_tokens
                    and usage.output_tokens <= step.allocation.output_tokens,
                    "invalid_usage",
                    "Prepared finalizer exceeded its one-call token allocation",
                )
                try:
                    findings = findings_for_selected_ids(
                        selected_ids, load_receipt.evidence
                    )
                    finalize_receipt = ResearchClosedReceipt(
                        run_id=lease.run_id,
                        attempt_id=attempt_id,
                        step_id=step.step_id,
                        request_hash=plan.request_hash,
                        plan_version=plan.version,
                        plan_content_hash=plan.plan_content_hash,
                        preparation_binding=plan.preparation_binding,
                        binding_hash=plan.preparation_binding.binding_hash,
                        closed_evidence_hash=load_receipt.closed_evidence_hash,
                        source_missing_obligations=plan.source_missing_obligations,
                        evidence=(),
                        findings=findings,
                        usage=usage,
                        execution_provenance=plan.execution_provenance,
                        source_provenance=plan.source_provenance,
                        provider_calls=0,
                    )
                except Exception:
                    # The trusted bounded usage proves that the model call
                    # completed even though its selection was rejected.
                    self.repository.resolve_prepared_attempt(
                        lease,
                        authority,
                        attempt_id,
                        None,
                        self.preparation_repository,
                        self.source_authority,
                        actual_usage=usage,
                        clock=clock,
                    )
                    raise
                self.repository.resolve_prepared_attempt(
                    lease,
                    authority,
                    attempt_id,
                    finalize_receipt,
                    self.preparation_repository,
                    self.source_authority,
                    actual_usage=usage,
                    clock=clock,
                )
                receipts[step.step_id] = finalize_receipt
            else:
                raise ResearchContractError(
                    "invalid_plan", "Prepared plan has an unknown bounded step"
                )
            completed = (*completed, step.step_id)
            self.repository.checkpoint_prepared(
                lease,
                authority,
                completed,
                self.preparation_repository,
                self.source_authority,
                clock=clock,
            )

        load_receipt = receipts["load-prepared"]
        finalize_receipt = receipts["finalize"]
        context = self.repository.prepare_prepared_context(
            lease,
            authority,
            self.preparation_repository,
            self.source_authority,
            clock=clock,
        )
        artifact = build_prepared_artifact(
            lease.run_id,
            plan,
            context,
            load_receipt,
            finalize_receipt,
            self.synthesizer,
            now=clock(),
        )
        self.repository.advance_prepared(
            lease,
            authority,
            "validating",
            self.preparation_repository,
            self.source_authority,
            clock=clock,
        )
        self.repository.advance_prepared(
            lease,
            authority,
            "publishing",
            self.preparation_repository,
            self.source_authority,
            clock=clock,
        )
        artifact_id = self.repository.publish_prepared(
            lease,
            authority,
            artifact,
            self.preparation_repository,
            self.source_authority,
            clock=clock,
        )
        self.repository.settle(lease.run_id, authority)
        return artifact_id


__all__ = [
    "FixturePreparedSynthesizer",
    "PreparedResearchPipeline",
    "PreparedSynthesisPort",
    "build_prepared_artifact",
    "canonical_prepared_evidence",
    "findings_for_selected_ids",
    "prepared_coverage",
    "render_prepared_artifact",
]
