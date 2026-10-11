"""Server-owned fixture compilation, scope and synthetic provenance."""
from datetime import date, timedelta
from decimal import Decimal

from ...domain.research_contracts import ResearchBudget, ResearchPlan, ResearchStep, ResearchUsage, canonical_request_hash
from ...domain.research_evidence import CandidateObservation, ResearchEvidenceReference, ResearchEvidenceRequirement, ResearchSourceGrant, digest, require
from ...infrastructure.research_fixture import FixtureResearchEvidencePort, FixtureResearchSourceAuthority
from .pipeline import FixtureResearchSynthesizer, ResearchPipeline

FIXTURE_QUESTION = "Summarize the reported revenue for the selected period."


def compile_fixture(request, *, now):
    require(request.answer_kind == "factual_memo" and request.question == FIXTURE_QUESTION
            and request.entity_ids == ("DEMO",) and request.period_start == date(2025, 1, 1)
            and request.period_end == date(2025, 12, 31) and request.as_of >= date(2026, 1, 2),
            "unsupported_scope", "Only the explicit synthetic DEMO/2025 revenue fixture is enabled")
    budget = ResearchBudget("r4-internal-hard-caps/v1", 2, 1, 0, 1, 1000, 500,
                            now + timedelta(seconds=120), 1, 1000, 500)
    plan = ResearchPlan("fixture-plan", 1, canonical_request_hash(request), budget.policy_version, budget,
        ("reported-revenue",), (ResearchStep("retrieve", "retrieve", ("reported-revenue",), (), ResearchUsage(tool_calls=1)),
          ResearchStep("finalize", "finalize", ("reported-revenue",), ("retrieve",),
                       ResearchUsage(llm_calls=1, input_tokens=1000, output_tokens=500))))
    return plan


def fixture_services(repository, authority, *, now):
    requirement = ResearchEvidenceRequirement("reported-revenue", "DEMO", date(2025, 1, 1), date(2025, 12, 31),
                                               "year", "consolidated", "VND")
    text = "Synthetic DEMO reported revenue; this value is not a financial fact."
    source_hash = digest({"text": text, "value": "123.456789", "version": "fixture/v1"})
    reference = ResearchEvidenceReference("fixture-revenue", "reported-revenue", "DEMO", "fixture", "synthetic-demo", "fixture/v1",
        source_hash, "synthetic:DEMO:2025:revenue", date(2025, 1, 1), date(2025, 12, 31), "year", date(2026, 1, 2),
        "consolidated", "VND", "exact")
    grant = ResearchSourceGrant(authority.tenant_id, authority.principal_id, reference.source_id, reference.source_version,
        reference.source_hash, authority.authorization_epoch, authority.policy_epoch, 1, now + timedelta(days=1),
        True, False, True, True, True, True, True, True)
    source = FixtureResearchSourceAuthority((grant,))
    pipeline = ResearchPipeline(repository, FixtureResearchEvidencePort((CandidateObservation(reference, text, Decimal("123.456789")),)),
                                source, FixtureResearchSynthesizer(), fixture_allowed=True)
    return pipeline, source, (requirement,)
