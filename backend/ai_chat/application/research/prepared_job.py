"""Compile a prepared source package into a native one-call research plan."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from ...domain.research_contracts import (
    POLICY_VERSION,
    ResearchBudget,
    ResearchContractError,
    ResearchRequest,
    ResearchStep,
    ResearchUsage,
    _aware_datetime,
)
from ...domain.research_evidence import require
from ...domain.research_preparation import (
    PREPARATION_SCHEMA_V1,
    PREPARATION_SCHEMA_V2,
    ResearchPreparationSnapshot,
)
from ...domain.research_preparation_request import ResearchPreparationRequest
from ...domain.research_prepared_bundle import PreparedEvidenceBundle
from ...domain.research_prepared_job import (
    FINALIZATION_MODE,
    PROVIDER_PROVENANCE,
    TEST_DOUBLE_PROVENANCE,
    PreparationBinding,
    ResearchPreparedJobRequest,
    ResearchPreparedPlan,
    canonical_prepared_job_request_hash,
    parse_research_plan,
)
from .evidence import validate_source_grant
from .prepared_bundle import _build_bundle

_LOAD_BOUND = timedelta(seconds=60)
_RUN_BOUND = timedelta(seconds=180)


class MonotonicClock:
    """Reject a clock that moves backwards across blocking execution stages."""

    def __init__(self, clock):
        require(callable(clock), "invalid_request", "clock must be callable")
        self._clock = clock
        self._last = None

    def __call__(self):
        now = self._clock()
        _aware_datetime(now, "clock")
        now_utc = now.astimezone(timezone.utc)
        require(
            self._last is None or self._last <= now_utc,
            "clock_rollback",
            "Prepared execution clock moved backwards",
        )
        self._last = now_utc
        return now_utc

    @property
    def last_valid(self):
        return self._last


def monotonic_clock(clock):
    return clock if type(clock) is MonotonicClock else MonotonicClock(clock)


@dataclass(frozen=True)
class PreparedContext:
    """Ephemeral result of one owner-scoped source preparation read."""

    snapshot: ResearchPreparationSnapshot
    bundle: PreparedEvidenceBundle
    binding: PreparationBinding
    current_grant_expires_at: datetime | None = None

    def __post_init__(self) -> None:
        require(
            type(self.snapshot) is ResearchPreparationSnapshot,
            "invalid_preparation",
            "Prepared context requires a validated snapshot",
        )
        require(
            type(self.bundle) is PreparedEvidenceBundle,
            "invalid_preparation",
            "Prepared context requires a canonical bundle",
        )
        require(
            type(self.binding) is PreparationBinding,
            "invalid_preparation",
            "Prepared context requires a server binding",
        )
        if self.current_grant_expires_at is not None:
            _aware_datetime(self.current_grant_expires_at, "current_grant_expires_at")
            require(
                self.snapshot.prepared_at < self.current_grant_expires_at,
                "invalid_preparation",
                "Current source rights expiry precedes preparation creation",
            )
        require(
            self.bundle == _build_bundle(self.snapshot),
            "preparation_conflict",
            "Prepared bundle differs from the canonical source projection",
        )
        original_schema = _original_preparation_schema(self.snapshot)
        require(
            self.bundle.preparation_id == self.snapshot.preparation_id
            and self.bundle.preparation_content_hash == self.snapshot.content_hash
            and self.bundle.request_hash == self.snapshot.request_hash
            and self.bundle.source_policy_hash == self.snapshot.source_policy_hash
            and self.bundle.original_preparation_schema == original_schema
            and self.bundle.as_of == self.snapshot.request.as_of
            and self.bundle.period_start == self.snapshot.request.period_start
            and self.bundle.period_end == self.snapshot.request.period_end
            and self.bundle.prepared_at == self.snapshot.prepared_at
            and self.bundle.expires_at == self.snapshot.expires_at
            and self.binding.original_preparation_schema == original_schema
            and self.binding.preparation_id == self.snapshot.preparation_id
            and self.binding.preparation_content_hash == self.snapshot.content_hash
            and self.binding.preparation_request_hash == self.snapshot.request_hash
            and self.binding.source_policy_hash == self.snapshot.source_policy_hash
            and self.binding.prepared_bundle_hash == self.bundle.content_hash,
            "preparation_conflict",
            "Prepared context differs from its source snapshot",
        )

    @property
    def source_request(self) -> dict:
        return self.snapshot.request.to_dict()

    @property
    def valid_until(self):
        if self.current_grant_expires_at is None:
            return self.snapshot.expires_at
        return min(self.snapshot.expires_at, self.current_grant_expires_at)


def require_prepared_context_current(context: PreparedContext, *, now) -> None:
    """Check ephemeral current-rights expiry after a blocking boundary."""
    require(
        type(context) is PreparedContext,
        "invalid_preparation",
        "context must be PreparedContext",
    )
    _aware_datetime(now, "now")
    require(
        context.snapshot.prepared_at <= now < context.valid_until,
        "source_expired",
        "Preparation or current source rights expired",
    )


def _original_preparation_schema(snapshot: ResearchPreparationSnapshot) -> str:
    if type(snapshot.request) is ResearchRequest:
        return PREPARATION_SCHEMA_V1
    if type(snapshot.request) is ResearchPreparationRequest:
        return PREPARATION_SCHEMA_V2
    raise ResearchContractError(
        "invalid_preparation", "Unsupported native preparation request"
    )


def load_prepared_context(
    preparation_repository, job_request, authority, source, *, clock
) -> PreparedContext:
    """Read a preparation exactly once and return its immutable bundle binding.

    The repository read is the authorization boundary. Hashes below bind the
    returned values but do not replace that fresh source-rights validation.
    """
    require(
        type(job_request) is ResearchPreparedJobRequest,
        "invalid_request",
        "job_request must be ResearchPreparedJobRequest",
    )
    require(callable(clock), "invalid_request", "clock must be callable")
    clock = monotonic_clock(clock)
    started = clock()
    _aware_datetime(started, "clock")
    deadline = started + _LOAD_BOUND

    snapshot = preparation_repository.read(
        job_request.preparation_id,
        authority,
        source,
        now=started,
    )
    after_read = clock()
    _aware_datetime(after_read, "clock")
    require(
        started <= after_read < deadline,
        "deadline_exceeded",
        "Prepared context read exceeded its bound",
    )
    require(
        type(snapshot) is ResearchPreparationSnapshot,
        "invalid_preparation",
        "Repository returned an invalid preparation snapshot",
    )
    require(
        snapshot.preparation_id == job_request.preparation_id,
        "preparation_conflict",
        "Preparation ID changed during source read",
    )
    require(
        snapshot.content_hash == job_request.preparation_content_hash,
        "preparation_conflict",
        "Preparation content hash changed",
    )
    require(
        snapshot.prepared_at <= after_read < snapshot.expires_at,
        "source_expired",
        "Preparation expired during source read",
    )

    validate_access = getattr(source, "validate_access", None)
    require(
        callable(validate_access),
        "source_forbidden",
        "Prepared context requires a current all-root source access authority",
    )
    access_started = clock()
    require(
        after_read <= access_started < deadline
        and snapshot.prepared_at <= access_started < snapshot.expires_at,
        "deadline_exceeded",
        "Prepared all-root access refresh exceeded its bound",
    )
    validate_access(
        snapshot.requirements,
        authority=authority,
        source_authority=source,
        now=access_started,
    )
    access_finished = clock()
    require(
        access_started <= access_finished < deadline
        and snapshot.prepared_at <= access_finished < snapshot.expires_at,
        "deadline_exceeded",
        "Prepared all-root access refresh exceeded its bound",
    )

    current_grant_expiries = []
    last_check = access_finished
    if snapshot.evidence:
        current_grant = getattr(source, "current_grant", None)
        require(
            callable(current_grant),
            "source_forbidden",
            "Prepared context requires a current source-grant authority",
        )
        for admitted in snapshot.evidence:
            grant_check_started = clock()
            _aware_datetime(grant_check_started, "clock")
            require(
                last_check <= grant_check_started < deadline
                and snapshot.prepared_at <= grant_check_started < snapshot.expires_at,
                "deadline_exceeded",
                "Prepared source-grant refresh exceeded its bound",
            )
            fresh_grant = current_grant(
                admitted.observation.reference,
                authority=authority,
                now=grant_check_started,
            )
            grant_check_finished = clock()
            _aware_datetime(grant_check_finished, "clock")
            require(
                grant_check_started <= grant_check_finished < deadline
                and snapshot.prepared_at <= grant_check_finished < snapshot.expires_at,
                "deadline_exceeded",
                "Prepared source-grant refresh exceeded its bound",
            )
            validate_source_grant(
                admitted.observation.reference,
                fresh_grant,
                authority,
                now=grant_check_finished,
            )
            require(
                fresh_grant.source_epoch == admitted.grant.source_epoch,
                "source_changed",
                "Source changed after preparation",
            )
            current_grant_expiries.append(fresh_grant.valid_until)
            last_check = grant_check_finished

    bundle = _build_bundle(snapshot)
    binding = PreparationBinding(
        preparation_id=snapshot.preparation_id,
        preparation_content_hash=snapshot.content_hash,
        preparation_request_hash=snapshot.request_hash,
        original_preparation_schema=_original_preparation_schema(snapshot),
        source_policy_hash=snapshot.source_policy_hash,
        prepared_bundle_hash=bundle.content_hash,
    )
    before_return = clock()
    _aware_datetime(before_return, "clock")
    require(
        last_check <= before_return < deadline,
        "deadline_exceeded",
        "Prepared context build exceeded its bound",
    )
    require(
        snapshot.prepared_at <= before_return < snapshot.expires_at,
        "source_expired",
        "Preparation expired before context return",
    )
    require(
        all(before_return < expiry for expiry in current_grant_expiries),
        "source_expired",
        "Current source rights expired before context return",
    )
    return PreparedContext(
        snapshot=snapshot,
        bundle=bundle,
        binding=binding,
        current_grant_expires_at=min(current_grant_expiries, default=None),
    )


def compile_prepared_job(
    job_request,
    context,
    *,
    now,
    execution_provenance,
    source_provenance,
    max_output_tokens=2048,
) -> ResearchPreparedPlan:
    """Create the bounded plan from a fresh prepared context and native request."""
    require(
        type(job_request) is ResearchPreparedJobRequest,
        "invalid_request",
        "job_request must be ResearchPreparedJobRequest",
    )
    require(
        type(context) is PreparedContext,
        "invalid_preparation",
        "context must be PreparedContext",
    )
    _aware_datetime(now, "now")
    if type(max_output_tokens) is not int or not 64 <= max_output_tokens <= 4096:
        raise ResearchContractError(
            "invalid_budget", "max_output_tokens must be 64 to 4096"
        )
    if type(execution_provenance) is not str or execution_provenance not in {
        TEST_DOUBLE_PROVENANCE,
        PROVIDER_PROVENANCE,
    }:
        raise ResearchContractError(
            "invalid_provenance", "Unsupported execution provenance"
        )
    if type(source_provenance) is not str or source_provenance not in {
        TEST_DOUBLE_PROVENANCE,
        "governed_source",
    }:
        raise ResearchContractError(
            "invalid_provenance", "Unsupported source provenance"
        )
    binding = context.binding
    require(
        binding.preparation_id == job_request.preparation_id
        and binding.preparation_content_hash == job_request.preparation_content_hash,
        "preparation_conflict",
        "Job request differs from the freshly loaded preparation",
    )
    require(
        job_request.finalization_mode == FINALIZATION_MODE,
        "unsupported_mode",
        "Unsupported prepared finalization mode",
    )
    require(
        context.snapshot.prepared_at <= now < context.snapshot.expires_at,
        "source_expired",
        "Preparation expired before plan compilation",
    )

    roots = tuple(item.obligation_id for item in context.snapshot.requirements)
    require(
        roots and len(roots) <= 12 and len(set(roots)) == len(roots),
        "invalid_preparation",
        "Preparation has invalid canonical roots",
    )
    source_missing = tuple(context.snapshot.missing_obligations)
    require(
        all(item in roots for item in source_missing),
        "invalid_preparation",
        "Preparation gaps differ from its canonical roots",
    )

    deadline = min(now + _RUN_BOUND, context.snapshot.expires_at)
    require(
        now < deadline, "source_expired", "Prepared job has no remaining execution time"
    )
    budget = ResearchBudget(
        policy_version=POLICY_VERSION,
        max_steps=2,
        max_tool_calls=1,
        max_search_calls=0,
        max_llm_calls=1,
        max_input_tokens=16000,
        max_output_tokens=max_output_tokens,
        deadline=deadline,
        finalization_llm_calls=1,
        finalization_input_tokens=16000,
        finalization_output_tokens=max_output_tokens,
    )
    load_step = ResearchStep(
        step_id="load-prepared",
        kind="retrieve",
        obligation_ids=roots,
        depends_on=(),
        allocation=ResearchUsage(tool_calls=1),
    )
    finalize_step = ResearchStep(
        step_id="finalize",
        kind="finalize",
        obligation_ids=roots,
        depends_on=("load-prepared",),
        allocation=ResearchUsage(
            llm_calls=1, input_tokens=16000, output_tokens=max_output_tokens
        ),
    )
    plan = ResearchPreparedPlan(
        plan_id=str(uuid4()),
        version=1,
        request_hash=canonical_prepared_job_request_hash(job_request),
        policy_version=POLICY_VERSION,
        budget=budget,
        root_obligation_ids=roots,
        steps=(load_step, finalize_step),
        unmet_obligations=(),
        preparation_binding=binding,
        source_request=context.snapshot.request,
        source_missing_obligations=source_missing,
        finalization_mode=job_request.finalization_mode,
        execution_provenance=execution_provenance,
        source_provenance=source_provenance,
    )
    return plan


__all__ = [
    "MonotonicClock",
    "PreparedContext",
    "compile_prepared_job",
    "load_prepared_context",
    "monotonic_clock",
    "parse_research_plan",
    "require_prepared_context_current",
]
