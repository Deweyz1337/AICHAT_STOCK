"""Server-owned bounded factual requests; independent of Chat/R3 orchestration."""
from datetime import date, timedelta
import json
from pathlib import Path

from ...domain.research_contracts import ResearchBudget, ResearchPlan, ResearchStep, ResearchUsage, canonical_request_hash, ResearchContractError
from ...domain.research_evidence import ResearchEvidenceRequirement, require
from ...infrastructure.research_sources import GovernedResearchSourceAdapter, ReadOnlyResearchWarehouse, ResearchSourcePolicy

QUESTIONS = {
    "Tóm tắt cổ tức đã trả và trích đoạn nguồn.": ("dividends_paid", "year"),
    "Tóm tắt tiền trả nợ vay và trích đoạn nguồn.": ("repayments_of_borrowings", "year"),
    "Tóm tắt dư nợ cho vay ký quỹ và trích đoạn nguồn.": ("margin_lending", "instant"),
    "Tóm tắt doanh thu thuần và trích đoạn nguồn.": ("net_revenue", "year"),
    "Tóm tắt tổng tài sản và trích đoạn nguồn.": ("total_assets", "instant"),
}


def requirements_for(request):
    require(request.answer_kind == "factual_memo" and request.question in QUESTIONS
            and 1 <= len(request.entity_ids) <= 2 and request.locale == "vi"
            and request.period_start == date(request.period_end.year, 1, 1)
            and request.period_end == date(request.period_end.year, 12, 31),
            "unsupported_scope", "Only the explicit annual factual memo templates are enabled")
    metric, kind = QUESTIONS[request.question]
    start = request.period_end if kind == "instant" else request.period_start
    return tuple(ResearchEvidenceRequirement(f"{prefix}:{entity}:{metric}", entity, start,
        request.period_end, kind, "consolidated", "VND")
        for entity in request.entity_ids for prefix in ("metric", "excerpt"))


def compile_live(request, *, now, max_output_tokens=2048):
    requirements = requirements_for(request)
    roots = tuple(item.obligation_id for item in requirements)
    budget = ResearchBudget("r4-internal-hard-caps/v1", len(roots) + 1, len(roots), 0, 1,
        16000, max_output_tokens, now + timedelta(seconds=180), 1, 16000, max_output_tokens)
    retrievals = tuple(ResearchStep(f"retrieve-{index}", "retrieve", (root,), (), ResearchUsage(tool_calls=1))
                       for index, root in enumerate(roots, 1))
    final = ResearchStep("finalize", "finalize", roots, tuple(step.step_id for step in retrievals),
                        ResearchUsage(llm_calls=1, input_tokens=16000, output_tokens=max_output_tokens))
    return ResearchPlan("r4-live-factual", 2, canonical_request_hash(request), budget.policy_version,
                        budget, roots, (*retrievals, final))


def load_policy(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ResearchContractError("source_forbidden", "Source policy is unavailable") from exc
    require(type(data) is dict and set(data) == {"corpus_id", "approved_versions", "principal_ids", "version", "external_processing"},
            "source_forbidden", "Unexpected source policy fields")
    require(type(data["approved_versions"]) is dict and type(data["principal_ids"]) is list
            and type(data["corpus_id"]) is str and data["version"] == "r4-internal-source-policy/v1"
            and all(type(key) is str and type(value) is str for key, value in data["approved_versions"].items())
            and all(type(value) is str for value in data["principal_ids"]), "source_forbidden", "Invalid source policy shape")
    return ResearchSourcePolicy(data["corpus_id"], tuple(sorted(data["approved_versions"].items())),
        tuple(data["principal_ids"]), data["version"], data["external_processing"])


def live_source_services(authority, *, settings):
    require(settings.RESEARCH_ENABLED and settings.RESEARCH_LIVE_MODE and not settings.RESEARCH_FIXTURE_MODE,
            "research_gated", "Live research is not explicitly enabled")
    policy = load_policy(settings.RESEARCH_SOURCE_POLICY_FILE)
    adapter = GovernedResearchSourceAdapter(ReadOnlyResearchWarehouse(settings.RESEARCH_WAREHOUSE), policy,
        policy_loader=lambda: load_policy(settings.RESEARCH_SOURCE_POLICY_FILE))
    adapter.validate_access((), authority=authority, source_authority=adapter, now=None)
    return adapter


def live_services(repository, authority, *, settings):
    # The source-only profile must refuse even a forged direct job POST.
    require(not getattr(settings, "RESEARCH_SOURCE_ONLY_MODE", False),
            "provider_deferred", "Provider work is explicitly deferred")
    from ...infrastructure.research_model import ProviderResearchSynthesizer, ResearchModelConfig, provider_key
    from .pipeline import ResearchPipeline
    adapter = live_source_services(authority, settings=settings)
    require(set(settings.RESEARCH_MODEL_CONFIG) == {"base_url", "model", "api_key", "api_kind", "timeout_seconds", "max_output_tokens"},
            "provider_not_configured", "Dedicated R4 provider configuration is incomplete")
    config = ResearchModelConfig(**settings.RESEARCH_MODEL_CONFIG)
    require(not repository.provider_blocked(provider_key(settings.RESEARCH_MODEL_CONFIG)),
            "provider_quota_exhausted", "Provider quota must be restored before another job")
    synthesizer = ProviderResearchSynthesizer(config, external_processing_allowed=adapter.policy.external_processing)
    return ResearchPipeline(repository, adapter, adapter, synthesizer, live_allowed=True), adapter
