"""Reusable real-PostgreSQL, real-clock synthetic acceptance cases for R4 P5.

This module is a harness library, not a repeated unittest soak loop.  The
supervisor runs bounded case families once per scheduled interval and stores
each durable-state witness in its owned run directory.
"""
from __future__ import annotations

# Scenario workers classify and retain every ordinary application defect so
# safe independent bounded cases can continue; broad catches are deliberate.
# ruff: noqa: BLE001
import builtins
import ctypes
import hashlib
import importlib.util
import inspect
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from django.apps import apps

if not apps.is_installed("ai_chat.research_store"):
    raise unittest.SkipTest("P5 harness requires config.settings_research_test")

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import OperationalError, close_old_connections, connection
from django.test import override_settings

from ai_chat.application.research.execution import reconcile_costs
from ai_chat.application.research.preparation import prepare_evidence
from ai_chat.application.research.prepared_pipeline import PreparedResearchPipeline
from ai_chat.domain.research_contracts import (
    ResearchContractError,
    ResearchUsage,
    canonical_request_hash,
)
from ai_chat.domain.research_execution import (
    ResearchAttemptCost,
    ResearchAuthority,
)
from ai_chat.domain.research_execution import (
    ResearchReservation as DomainResearchReservation,
)
from ai_chat.domain.research_prepared_job import (
    TEST_DOUBLE_MODEL_VERSION,
    ResearchPreparedArtifactManifest,
    ResearchPreparedJobRequest,
    ResearchPreparedPlan,
)
from ai_chat.infrastructure.research_preparation_repository import (
    ResearchPreparationRepository,
)
from ai_chat.infrastructure.research_prepared_repository import (
    ResearchPreparedRepository,
)
from ai_chat.infrastructure.research_repository import ResearchRepository
from ai_chat.infrastructure.research_sources import (
    GovernedResearchSourceAdapter,
    ResearchSourcePolicy,
)
from ai_chat.research_store.models import (
    ChatResearchRun,
    PublishedResearchArtifact,
    ResearchCheckpoint,
    ResearchEvent,
    ResearchOutbox,
    ResearchOwner,
    ResearchPreparation,
    ResearchReservation,
    ResearchSettlement,
    ResearchStepAttempt,
)
from ai_chat.research_store.models import (
    ResearchUsage as ResearchUsageRecord,
)
from ai_chat.tests_research_contracts import make_request as make_v1_request
from ai_chat.tests_research_lifecycle import make_budget as make_v1_budget
from ai_chat.tests_research_lifecycle import make_plan as make_v1_plan
from ai_chat.tests_research_multitarget import source_row, v2_request

UTC = timezone.utc
_JOURNAL_LOCK = threading.Lock()
CASE_FAMILIES = (
    "P5_01_fresh_full_partial_empty",
    "P5_02_maximum_native_axes",
    "P5_03_duplicate_admission_execution_burst",
    "P5_04_distinct_owner_intent_burst",
    "P5_05_os_loss_after_dispatch",
    "P5_06_os_loss_after_confirmed_receipt",
    "P5_07_os_loss_after_publication",
    "P5_08_long_age_artifact_reads",
    "P5_09_short_current_grant_expiry",
    "P5_10_source_and_owner_epoch_changes",
    "P5_11_lost_response_and_replay",
    "P5_12_terminal_holds_and_v1_sentinel",
)
MAX_CLIENTS = 64
MAX_OWNERS = 128
MAX_PREPARATIONS = 2304
MAX_LOGICAL_JOBS = 2200
MAX_UNKNOWN_HOLD_CASES = 32
MAX_PREPARATIONS_PER_OWNER = 18
PENDING_LIMIT_PER_OWNER = 2
DAILY_PREPARATION_LIMIT_PER_OWNER = 20
MAX_OUTPUT_GIB = 1
MAX_PROCESS_WORKING_SET_GIB = 3
TEST_DOUBLE_FINAL_USAGE = {
    "tool_calls": 0,
    "search_calls": 0,
    "llm_calls": 1,
    "input_tokens": 80,
    "output_tokens": 24,
}


def utc_now() -> datetime:
    """Use the host wall clock for every application timestamp."""
    return datetime.now(UTC)


def assert_test_double_final_usage(usage: object) -> None:
    if type(usage) is not dict or usage != TEST_DOUBLE_FINAL_USAGE:
        raise AssertionError(f"bounded finalizer usage changed: {usage!r}")


def _canonical_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha256(value) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _fsync_append(path: Path, payload: dict) -> None:
    """Append one complete JSONL record and make the invocation durable."""
    encoded = (_canonical_json(payload) + "\n").encode("utf-8")
    if len(encoded) > 65536:
        raise ValueError("P5 append-only journal record exceeds the 64 KiB bound")
    # Barrier clients share one append lock. Crash-child writes never overlap
    # a parent write because the supervisor waits for its ACK before logging.
    with _JOURNAL_LOCK:
        descriptor = os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
        try:
            written = os.write(descriptor, encoded)
            if written != len(encoded):
                raise OSError("append-only journal write was partial")
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _exclusive_json(path: Path, payload: dict) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise AssertionError(f"invalid append-only journal record at line {line_number}") from exc
    return rows


def require_isolated_profile() -> None:
    """Fail closed unless this process is the dedicated provider-free profile."""
    if getattr(settings, "SETTINGS_MODULE", None) != "config.settings_research_test":
        raise AssertionError("P5 requires config.settings_research_test identity")
    if getattr(settings, "RESEARCH_ENABLED", True) is not False:
        raise AssertionError("RESEARCH_ENABLED must remain false")
    if getattr(settings, "RESEARCH_LIVE_MODE", True) is not False:
        raise AssertionError("RESEARCH_LIVE_MODE must be explicitly false")
    if getattr(settings, "RESEARCH_FIXTURE_MODE", True) is not False:
        raise AssertionError("RESEARCH_FIXTURE_MODE must remain false")
    if getattr(settings, "RESEARCH_SOURCE_ONLY_MODE", False) is not True:
        raise AssertionError("RESEARCH_SOURCE_ONLY_MODE must be explicitly true in this isolated process")
    if getattr(settings, "RESEARCH_PENDING_LIMIT", None) != PENDING_LIMIT_PER_OWNER:
        raise AssertionError("P5 requires the unchanged per-owner pending limit of two")
    if getattr(settings, "RESEARCH_PREPARATION_DAILY_LIMIT", DAILY_PREPARATION_LIMIT_PER_OWNER) != DAILY_PREPARATION_LIMIT_PER_OWNER:
        raise AssertionError("P5 requires the unchanged per-owner daily preparation limit of twenty")


@contextmanager
def isolated_profile():
    """Set the exact runtime-only profile values without editing settings files."""
    with override_settings(
        SETTINGS_MODULE="config.settings_research_test",
        RESEARCH_ENABLED=False,
        RESEARCH_LIVE_MODE=False,
        RESEARCH_FIXTURE_MODE=False,
        RESEARCH_SOURCE_ONLY_MODE=True,
        RESEARCH_PENDING_LIMIT=PENDING_LIMIT_PER_OWNER,
        RESEARCH_PREPARATION_DAILY_LIMIT=DAILY_PREPARATION_LIMIT_PER_OWNER,
    ):
        require_isolated_profile()
        yield


@dataclass(frozen=True)
class SyntheticSourceSpec:
    corpus_id: str
    source_version: str
    source_sha256: str
    policy_version: str
    objective_ids: tuple[str, ...]
    entity_ids: tuple[str, ...]
    present_pairs: tuple[tuple[str, str], ...]
    values: tuple[tuple[str, str, str], ...]

    def to_dict(self) -> dict:
        return {
            "corpus_id": self.corpus_id,
            "source_version": self.source_version,
            "source_sha256": self.source_sha256,
            "policy_version": self.policy_version,
            "objective_ids": list(self.objective_ids),
            "entity_ids": list(self.entity_ids),
            "present_pairs": [list(pair) for pair in self.present_pairs],
            "values": [list(item) for item in self.values],
        }

    @classmethod
    def from_dict(cls, value: dict) -> SyntheticSourceSpec:
        expected = {
            "corpus_id", "source_version", "source_sha256", "policy_version",
            "objective_ids", "entity_ids", "present_pairs", "values",
        }
        if type(value) is not dict or set(value) != expected:
            raise ValueError("synthetic source specification has unexpected fields")
        return cls(
            corpus_id=value["corpus_id"],
            source_version=value["source_version"],
            source_sha256=value["source_sha256"],
            policy_version=value["policy_version"],
            objective_ids=tuple(value["objective_ids"]),
            entity_ids=tuple(value["entity_ids"]),
            present_pairs=tuple(tuple(pair) for pair in value["present_pairs"]),
            values=tuple(tuple(item) for item in value["values"]),
        )


@dataclass
class SyntheticCase:
    case_id: str
    owner: object
    authority: ResearchAuthority
    source_spec: SyntheticSourceSpec
    warehouse: SyntheticMemoryWarehouse
    source: object
    preparations: ResearchPreparationRepository
    repository: ResearchPreparedRepository
    snapshot: object
    job_request: ResearchPreparedJobRequest
    run_id: str


class SyntheticMemoryWarehouse:
    """Per-case source rows with the same four-axis query contract as R2."""

    def __init__(self, rows=None):
        # Preserve an explicitly empty collection: it represents a real source
        # gap and must not fall back to a default fixture row.
        self.data = list(rows) if rows is not None else []

    def rows(self, *, entity, metric, period_end, corpus_id):
        return tuple(
            deepcopy(row)
            for row in self.data
            if row["ticker"] == entity
            and row["metric_key"] == metric
            and row["fact_period"] == period_end
            and row["corpus_id"] == corpus_id
        )


def expected_source_root_matrix(objectives, entities, missing_pairs=()):
    """Return exact native roots and the metric/excerpt roots that should gap."""
    objective_ids = tuple(objectives)
    entity_ids = tuple(entities)
    pairs = {tuple(pair) for pair in missing_pairs}
    axes = {(entity, objective) for entity in entity_ids for objective in objective_ids}
    if not pairs.issubset(axes):
        raise ValueError("a synthetic missing pair is outside the requested source axes")
    roots = {
        f"{kind}:{entity}:{objective}"
        for entity in entity_ids
        for objective in objective_ids
        for kind in ("metric", "excerpt")
    }
    missing = {
        f"{kind}:{entity}:{objective}"
        for entity, objective in pairs
        for kind in ("metric", "excerpt")
    }
    return roots, missing


class IssuedLeaseCapture:
    """Capture actual leases returned by the execution's winning acquire."""

    def __init__(self, run_id):
        self.run_id = str(run_id)
        self._lock = threading.Lock()
        self._leases = []

    def install(self, repository):
        original = repository.acquire_prepared

        def capture(*args, **kwargs):
            lease = original(*args, **kwargs)
            if lease is not None:
                if str(lease.run_id) != self.run_id:
                    raise AssertionError("captured execution lease belongs to another native run")
                with self._lock:
                    self._leases.append(lease)
            return lease

        repository.acquire_prepared = capture

    def require_winner(self):
        with self._lock:
            leases = tuple(self._leases)
        if len(leases) != 1 or str(leases[0].run_id) != self.run_id:
            raise AssertionError(
                f"expected one actually issued winning lease for {self.run_id}; observed {len(leases)}"
            )
        return leases[0]


def _deterministic_value(seed: int, entity: str, objective: str) -> Decimal:
    digest = hashlib.sha256(f"{seed}:{entity}:{objective}".encode()).hexdigest()
    return Decimal(int(digest[:10], 16) % 900000 + 1000)


def make_source_spec(
    case_id: str,
    objectives: tuple[str, ...],
    entities: tuple[str, ...],
    *,
    seed: int,
    missing_pairs: tuple[tuple[str, str], ...] = (),
) -> SyntheticSourceSpec:
    present_pairs = tuple(
        (entity, objective)
        for entity in entities
        for objective in objectives
        if (entity, objective) not in set(missing_pairs)
    )
    values = tuple(
        (entity, objective, str(_deterministic_value(seed, entity, objective)))
        for entity in entities
        for objective in objectives
    )
    source_sha = hashlib.sha256(f"p5:{case_id}:{seed}".encode()).hexdigest()
    return SyntheticSourceSpec(
        corpus_id="p5-synthetic-corpus",
        source_version=f"p5-synthetic-v{seed % 1000000:06d}",
        source_sha256=source_sha,
        policy_version="p5-synthetic-source-policy/v1",
        objective_ids=tuple(objectives),
        entity_ids=tuple(entities),
        present_pairs=present_pairs,
        values=values,
    )


def build_source(spec: SyntheticSourceSpec, principal_id: str):
    """Create a new in-memory governed source bound only to fake rows and owner."""
    values = {(entity, objective): Decimal(value) for entity, objective, value in spec.values}
    rows = []
    for entity, objective in spec.present_pairs:
        row = source_row(entity, objective, values[(entity, objective)])
        row["corpus_id"] = spec.corpus_id
        row["version_id"] = spec.source_version
        row["source_sha256"] = spec.source_sha256
        row["projection_sha256"] = spec.source_sha256
        row["source_uri"] = f"https://example.invalid/p5/{spec.source_version}/{entity}/{objective}"
        row["source_metadata"] = {**row["source_metadata"], "synthetic_case": True}
        rows.append(row)
    policy = ResearchSourcePolicy(
        corpus_id=spec.corpus_id,
        approved_versions=((spec.source_version, spec.source_sha256),),
        principal_ids=(principal_id,),
        version=spec.policy_version,
        external_processing=True,
    )
    warehouse = SyntheticMemoryWarehouse(rows)
    source = GovernedResearchSourceAdapter(warehouse, policy)
    return warehouse, source


_OWNER_POOL: dict[int, int] = {}
_OWNER_POOL_LOCK = threading.Lock()


def _new_owner(case_id: str, owner_slot: int | None = None):
    if owner_slot is not None and (type(owner_slot) is not int or not 0 <= owner_slot < MAX_OWNERS):
        raise ValueError(f"owner slot must be within 0..{MAX_OWNERS - 1}")
    with _OWNER_POOL_LOCK:
        user_model = get_user_model()
        if owner_slot is not None and owner_slot in _OWNER_POOL:
            user = user_model.objects.get(pk=_OWNER_POOL[owner_slot], is_active=True)
            owner_row = ResearchOwner.objects.get(tenant_id=f"user:{user.pk}", principal_id=str(user.pk))
            authority = ResearchAuthority(
                tenant_id=owner_row.tenant_id,
                principal_id=owner_row.principal_id,
                authorization_epoch=owner_row.authorization_epoch,
                policy_epoch=owner_row.policy_epoch,
                allowed=owner_row.allowed,
            )
            return user, authority
        named_users = user_model.objects.filter(username__startswith="p5-owner-").count()
        if named_users >= MAX_OWNERS:
            raise RuntimeError(f"P5 fake-owner limit ({MAX_OWNERS}) reached")
        user = user_model.objects.create_user(
            username=f"p5-owner-{uuid4().hex}",
            password=None,
        )
        authority = ResearchAuthority(
            tenant_id=f"user:{user.pk}",
            principal_id=str(user.pk),
            authorization_epoch=0,
            policy_epoch=0,
            allowed=True,
        )
        ResearchPreparationRepository().provision_owner(authority)
        if owner_slot is not None:
            _OWNER_POOL[owner_slot] = user.pk
        return user, authority


def synthetic_authority_for_slot(owner_slot: int) -> ResearchAuthority:
    """Provision a bounded synthetic owner without creating a native job."""
    require_isolated_profile()
    _user, authority = _new_owner(f"p5-dedicated-owner-{owner_slot}", owner_slot=owner_slot)
    return authority


def create_synthetic_case(
    case_id: str,
    *,
    objectives: tuple[str, ...] = ("dividends_paid",),
    entities: tuple[str, ...] = ("SSI",),
    seed: int = 1,
    missing_pairs: tuple[tuple[str, str], ...] = (),
    journal_path: Path | None = None,
    owner_slot: int | None = None,
) -> SyntheticCase:
    """Build a fresh user, policy, preparation, plan, reservation and run."""
    require_isolated_profile()
    if ResearchPreparation.objects.count() >= MAX_PREPARATIONS:
        raise RuntimeError(f"P5 preparation limit ({MAX_PREPARATIONS}) reached")
    native_jobs = ChatResearchRun.objects.filter(
        request_payload__schema_version="research-job-request/v2"
    ).count()
    if native_jobs >= MAX_LOGICAL_JOBS:
        raise RuntimeError(f"P5 logical-job limit ({MAX_LOGICAL_JOBS}) reached")
    case_id = str(case_id)
    owner, authority = _new_owner(case_id, owner_slot=owner_slot)
    owner_row = ResearchOwner.objects.get(
        tenant_id=authority.tenant_id, principal_id=authority.principal_id
    )
    if ResearchPreparation.objects.filter(owner_id=owner_row.pk).count() >= MAX_PREPARATIONS_PER_OWNER:
        raise RuntimeError("P5 fake owner reached its 18-preparation operating limit")
    source_spec = make_source_spec(
        case_id, objectives, entities, seed=seed, missing_pairs=missing_pairs
    )
    warehouse, source = build_source(source_spec, authority.principal_id)
    preparations = ResearchPreparationRepository()
    repository = ResearchPreparedRepository(test_double_allowed=True)
    now = utc_now()
    preparations.preflight(authority, now=now)
    request = v2_request(
        objectives,
        entities,
        request_id=f"p5-prep-{uuid4().hex}",
        idempotency_key=f"p5-prep-key-{uuid4().hex}",
        as_of=now.date(),
    )
    snapshot = prepare_evidence(request, authority, source, clock=utc_now)
    snapshot, duplicate_prep = preparations.save(snapshot, authority, source, now=utc_now())
    if duplicate_prep:
        raise AssertionError("fresh P5 source preparation unexpectedly deduplicated")
    job_request = ResearchPreparedJobRequest(
        request_id=f"p5-job-{uuid4().hex}",
        idempotency_key=f"p5-job-key-{uuid4().hex}",
        preparation_id=snapshot.preparation_id,
        preparation_content_hash=snapshot.content_hash,
    )
    run_snapshot, duplicate = repository.admit_prepared(
        job_request,
        authority,
        preparations,
        source,
        allowance=Decimal(2),
        pending_limit=settings.RESEARCH_PENDING_LIMIT,
        clock=utc_now,
    )
    if duplicate:
        raise AssertionError("fresh P5 native admission unexpectedly deduplicated")
    case = SyntheticCase(
        case_id=case_id,
        owner=owner,
        authority=authority,
        source_spec=source_spec,
        warehouse=warehouse,
        source=source,
        preparations=preparations,
        repository=repository,
        snapshot=snapshot,
        job_request=job_request,
        run_id=run_snapshot.run_id,
    )
    if journal_path is not None:
        case_journal = Path(journal_path)
        _fsync_append(case_journal, {
            "kind": "case_created",
            "case_id": case.case_id,
            "run_id": case.run_id,
            "preparation_id": snapshot.preparation_id,
            "seed": seed,
            "actual_utc": utc_now().isoformat(),
        })
    return case


def reopen_synthetic_case(run_id: str, source_spec: SyntheticSourceSpec) -> SyntheticCase:
    """Rebuild this synthetic source from explicit child arguments and stored prep."""
    require_isolated_profile()
    run = ChatResearchRun.objects.select_related("owner").get(pk=run_id)
    owner = run.owner
    user = get_user_model().objects.get(pk=owner.principal_id, is_active=True)
    authority = ResearchAuthority(
        tenant_id=owner.tenant_id,
        principal_id=owner.principal_id,
        authorization_epoch=owner.authorization_epoch,
        policy_epoch=owner.policy_epoch,
        allowed=owner.allowed,
    )
    warehouse, source = build_source(source_spec, authority.principal_id)
    preparations = ResearchPreparationRepository()
    repository = ResearchPreparedRepository(test_double_allowed=True)
    job_request = ResearchPreparedJobRequest.from_dict(run.request_payload)
    snapshot = preparations.read(
        job_request.preparation_id, authority, source, now=utc_now()
    )
    return SyntheticCase(
        case_id=f"child-{run_id}",
        owner=user,
        authority=authority,
        source_spec=source_spec,
        warehouse=warehouse,
        source=source,
        preparations=preparations,
        repository=repository,
        snapshot=snapshot,
        job_request=job_request,
        run_id=str(run_id),
    )


class JournaledSelectionDouble:
    """Explicit, bounded no-provider finalizer with an fsynced call ledger."""
    fixture = True
    model_version = TEST_DOUBLE_MODEL_VERSION

    def __init__(self, *, journal_path: Path, run_id: str, pause_after_model_entry=None, after_result=None):
        self.journal_path = Path(journal_path)
        self.run_id = str(run_id)
        self.pause_after_model_entry = pause_after_model_entry
        self.after_result = after_result
        self.calls = 0

    def finalize(self, bundle, *, request, plan):
        self.calls += 1
        # Record and fsync entry before the process-loss boundary. A killed
        # process must not imply that the model double produced usage or a
        # response, but the durable marker proves the model double was entered.
        _fsync_append(self.journal_path, {
            "kind": "finalizer_entered",
            "run_id": self.run_id,
            "plan_id": plan.plan_id,
            "at_utc": utc_now().isoformat(),
            "pid": os.getpid(),
        })
        if self.pause_after_model_entry is not None:
            self.pause_after_model_entry({
                "run_id": self.run_id,
                "plan_id": plan.plan_id,
                "evidence_count": len(bundle.evidence),
                "model_entry_count": invocation_count(self.journal_path, self.run_id),
            })
        evidence_ids = tuple(item.evidence_id for item in bundle.evidence)
        usage = ResearchUsage(llm_calls=1, input_tokens=80, output_tokens=24)
        if self.after_result is not None:
            self.after_result({
                "run_id": self.run_id,
                "plan_id": plan.plan_id,
                "selected_ids": evidence_ids,
                "usage": usage.to_dict(),
            })
        return evidence_ids, usage


def invocation_count(journal_path: Path, run_id: str) -> int:
    return sum(
        row.get("kind") == "finalizer_entered" and row.get("run_id") == str(run_id)
        for row in load_jsonl(Path(journal_path))
    )


def make_pipeline(
    case: SyntheticCase,
    *,
    journal_path: Path,
    source=None,
    pause_after_model_entry=None,
    after_result=None,
):
    synthesizer = JournaledSelectionDouble(
        journal_path=journal_path,
        run_id=case.run_id,
        pause_after_model_entry=pause_after_model_entry,
        after_result=after_result,
    )
    pipeline = PreparedResearchPipeline(
        case.repository,
        case.preparations,
        case.source if source is None else source,
        synthesizer,
        test_double_allowed=True,
    )
    return pipeline, synthesizer


def execute_case(
    case: SyntheticCase,
    *,
    journal_path: Path,
    issued_lease_capture: IssuedLeaseCapture | None = None,
) -> ResearchPreparedArtifactManifest:
    require_isolated_profile()
    if issued_lease_capture is not None:
        issued_lease_capture.install(case.repository)
    pipeline, _synthesizer = make_pipeline(case, journal_path=journal_path)
    pipeline.execute(case.run_id, case.authority, clock=utc_now)
    return case.repository.read_prepared_artifact(
        case.run_id,
        case.authority,
        case.preparations,
        case.source,
        clock=utc_now,
    )


def _model_image(case: SyntheticCase) -> dict:
    run = ChatResearchRun.objects.get(pk=case.run_id)
    reservation = ResearchReservation.objects.filter(run_id=case.run_id).first()
    plan = ResearchPreparedPlan.from_dict(run.plan_payload)
    attempts = list(ResearchStepAttempt.objects.filter(run_id=case.run_id).order_by("step_id", "ordinal"))
    checkpoints = list(ResearchCheckpoint.objects.filter(run_id=case.run_id).order_by("sequence"))
    events = list(ResearchEvent.objects.filter(run_id=case.run_id).order_by("sequence"))
    artifact = PublishedResearchArtifact.objects.filter(run_id=case.run_id).first()
    settlement = ResearchSettlement.objects.filter(reservation__run_id=case.run_id).first()
    return {
        "run": {
            "id": str(run.pk), "owner_id": run.owner_id, "state": run.state,
            "answer_state": run.answer_state, "request_hash": run.request_hash,
            "request_payload_hash": _sha256(run.request_payload),
            "plan_payload_hash": _sha256(run.plan_payload),
            "plan_version": run.plan_version, "deadline": run.deadline.isoformat(),
            "lease_epoch": run.lease_epoch, "lease_until": run.lease_until.isoformat() if run.lease_until else None,
            "lease_authorization_epoch": run.lease_authorization_epoch,
            "lease_policy_epoch": run.lease_policy_epoch,
            "cancellation_epoch": run.cancellation_epoch, "recovery_count": run.recovery_count,
            "event_sequence": run.event_sequence, "attempt_set_closed": run.attempt_set_closed,
            "usage": run.usage,
        },
        "plan": {
            "execution_provenance": plan.execution_provenance,
            "source_provenance": plan.source_provenance,
            "finalization_mode": plan.finalization_mode,
            "steps": [{
                "step_id": step.step_id,
                "kind": step.kind,
                "allocation": step.allocation.to_dict(),
            } for step in plan.steps],
            "max_steps": plan.budget.max_steps,
            "max_tool_calls": plan.budget.max_tool_calls,
            "max_search_calls": plan.budget.max_search_calls,
            "max_llm_calls": plan.budget.max_llm_calls,
            "max_input_tokens": plan.budget.max_input_tokens,
            "max_output_tokens": plan.budget.max_output_tokens,
            "finalization_llm_calls": plan.budget.finalization_llm_calls,
            "finalization_input_tokens": plan.budget.finalization_input_tokens,
            "finalization_output_tokens": plan.budget.finalization_output_tokens,
            "root_obligation_ids": list(plan.root_obligation_ids),
            "source_missing_obligations": list(plan.source_missing_obligations),
            "binding_hash": plan.preparation_binding.binding_hash,
            "plan_content_hash": plan.plan_content_hash,
        },
        "reservation": None if reservation is None else {
            "id": str(reservation.pk), "amount": str(reservation.amount), "currency": reservation.currency,
        },
        "attempts": [{
            "id": str(item.pk), "step_id": item.step_id, "ordinal": item.ordinal,
            "lease_epoch": item.lease_epoch, "state": item.state,
            "allowance": str(item.allowance), "cost_outcome": item.cost_outcome,
            "actual_cost": str(item.actual_cost) if item.actual_cost is not None else None,
            "allocated_usage": item.allocated_usage, "actual_usage": item.actual_usage,
            "provider_receipt_hash": _sha256(item.provider_receipt) if item.provider_receipt is not None else None,
            "output_hash": _sha256(item.output_payload) if item.output_payload is not None else None,
            "usage_rows": ResearchUsageRecord.objects.filter(attempt=item).count(),
        } for item in attempts],
        "checkpoints": [{
            "sequence": item.sequence, "lease_epoch": item.lease_epoch,
            "payload": item.payload, "evidence_hash": _sha256(item.evidence_payload),
            "output_hash": _sha256(item.output_payload),
        } for item in checkpoints],
        "outbox": list(ResearchOutbox.objects.filter(run_id=case.run_id).order_by("generation").values_list(
            "generation", "deliveries", "delivered_at")),
        "events": [{
            "sequence": item.sequence, "event_type": item.event_type,
            "payload": item.payload, "created_at": item.created_at.isoformat(),
        } for item in events],
        "artifact": None if artifact is None else {
            "id": str(artifact.pk), "content_hash": artifact.content_hash,
            "manifest_hash": _sha256(artifact.manifest),
            "rendered_text_hash": hashlib.sha256(artifact.rendered_text.encode("utf-8")).hexdigest(),
            "fixture": artifact.fixture, "revoked": artifact.revoked,
            "expires_at": artifact.expires_at.isoformat(),
            "execution_provenance": artifact.manifest.get("execution_provenance"),
            "source_provenance": artifact.manifest.get("source_provenance"),
            "provider_calls": artifact.manifest.get("provider_calls"),
            "model_version": artifact.manifest.get("model_version"),
        },
        "settlement": None if settlement is None else {
            "id": str(settlement.pk), "reservation_id": str(settlement.reservation_id),
            "confirmed_charge": str(settlement.confirmed_charge),
            "refunded_amount": str(settlement.refunded_amount),
        },
    }


def persisted_witness(case: SyntheticCase, *, invocation_journal: Path) -> dict:
    image = _model_image(case)
    image["preparation"] = {
        "id": case.snapshot.preparation_id,
        "content_hash": case.snapshot.content_hash,
        "request_hash": case.snapshot.request_hash,
        "prepared_at": case.snapshot.prepared_at.isoformat(),
        "expires_at": case.snapshot.expires_at.isoformat(),
        "source_policy_hash": case.snapshot.source_policy_hash,
        "roots": [item.obligation_id for item in case.snapshot.requirements],
        "missing": list(case.snapshot.missing_obligations),
    }
    image["finalizer_invocations"] = invocation_count(invocation_journal, case.run_id)
    try:
        result = case.repository.settle(case.run_id, case.authority)
        image["reconciliation"] = {
            "settlement_ready": result.settlement_ready,
            "confirmed_charge": str(result.confirmed_charge),
            "pending_hold": str(result.pending_hold),
            "refundable_amount": None if result.refundable_amount is None else str(result.refundable_amount),
        }
    except ResearchContractError as exc:
        image["reconciliation_error"] = exc.code
    return image


def read_only_persisted_witness(case: SyntheticCase, *, invocation_journal: Path) -> dict:
    """Capture completed state without settlement or any other write path."""
    image = _model_image(case)
    image["preparation"] = {
        "id": case.snapshot.preparation_id,
        "content_hash": case.snapshot.content_hash,
        "request_hash": case.snapshot.request_hash,
        "prepared_at": case.snapshot.prepared_at.isoformat(),
        "expires_at": case.snapshot.expires_at.isoformat(),
        "source_policy_hash": case.snapshot.source_policy_hash,
        "roots": [item.obligation_id for item in case.snapshot.requirements],
        "missing": list(case.snapshot.missing_obligations),
    }
    image["finalizer_invocations"] = invocation_count(invocation_journal, case.run_id)
    return image


def read_terminal_unknown_image(case: SyntheticCase, *, invocation_journal: Path) -> dict:
    """Read an unknown native run and its economics without settling it."""
    model = _model_image(case)
    run = ChatResearchRun.objects.only("error_code").get(pk=case.run_id)
    reservation_row = ResearchReservation.objects.filter(run_id=case.run_id).first()
    if reservation_row is None:
        raise AssertionError("terminal unknown run lost its durable reservation")
    attempts = tuple(
        ResearchAttemptCost(
            item["id"], Decimal(item["allowance"]), item["cost_outcome"],
            Decimal(item["actual_cost"]) if item["actual_cost"] is not None else None,
        )
        for item in model["attempts"]
    )
    reconciled = reconcile_costs(
        DomainResearchReservation(
            str(reservation_row.pk), str(case.run_id), Decimal(reservation_row.amount),
            reservation_row.currency, reservation_row.policy_version,
        ),
        attempts,
        attempt_set_closed=model["run"]["attempt_set_closed"],
    )
    return {
        "model": model,
        "error_code": run.error_code,
        "reconciliation": {
            "confirmed_charge": str(reconciled.confirmed_charge),
            "pending_hold": str(reconciled.pending_hold),
            "refundable_amount": (
                None if reconciled.refundable_amount is None else str(reconciled.refundable_amount)
            ),
            "settlement_ready": reconciled.settlement_ready,
        },
        "journal_entries": invocation_count(invocation_journal, case.run_id),
        "settlement_count": ResearchSettlement.objects.filter(
            reservation__run_id=case.run_id,
        ).count(),
        "artifact_count": PublishedResearchArtifact.objects.filter(run_id=case.run_id).count(),
    }


def assert_terminal_unknown_transition(
    original: dict,
    before: dict,
    after: dict,
    *,
    observed_at: datetime,
    pre_recovery_at: datetime,
    recovery_changes: list[str],
    v1_run_id: str,
    v1_expected_image: dict,
    v1_after_image: dict,
    was_terminal_before: bool,
) -> dict:
    """Prove terminal lifecycle state while keeping all unknown economics held."""
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise AssertionError("terminal observation must use an aware real timestamp")
    observed_at = observed_at.astimezone(UTC)
    if pre_recovery_at.tzinfo is None or pre_recovery_at.utcoffset() is None:
        raise AssertionError("terminal preimage must use an aware actual timestamp")
    pre_recovery_at = pre_recovery_at.astimezone(UTC)
    original_model = original["model"]
    before_model = before["model"]
    after_model = after["model"]
    original_run = original_model["run"]
    before_run = before_model["run"]
    after_run = after_model["run"]
    if (original_run["state"] != "running" or original["error_code"] != ""
            or original_run["attempt_set_closed"] is not False):
        raise AssertionError("original dispatch-loss image is not the expected active unknown native run")
    try:
        deadline = datetime.fromisoformat(original_run["deadline"])
        if deadline.tzinfo is None or deadline.utcoffset() is None:
            raise ValueError("naive deadline")
        deadline = deadline.astimezone(UTC)
    except (KeyError, TypeError, ValueError) as exc:
        raise AssertionError("unknown run lost its original aware deadline") from exc
    if observed_at < deadline:
        raise AssertionError("native unknown terminal proof cannot precede its unchanged deadline")
    if pre_recovery_at < deadline or pre_recovery_at > observed_at:
        raise AssertionError("terminal preimage time is outside the real post-deadline recovery window")

    immutable_run_fields = (
        "id", "owner_id", "answer_state", "request_hash", "request_payload_hash",
        "plan_payload_hash", "plan_version", "deadline", "usage",
    )
    reconciliation_images = []
    original_final = next(item for item in original_model["attempts"] if item["step_id"] == "finalize")
    for image_name, witness in (("original", original), ("before", before), ("after", after)):
        image = witness["model"]
        run = image["run"]
        if image_name != "original" and any(run.get(key) != original_run.get(key) for key in immutable_run_fields):
            raise AssertionError(f"{image_name} terminal image changed native request, plan, deadline, or usage")
        if image["plan"] != original_model["plan"]:
            raise AssertionError(f"{image_name} terminal image changed the immutable native plan")
        if image["reservation"] != original_model["reservation"]:
            raise AssertionError(f"{image_name} terminal image changed the durable reservation")
        if len(image["attempts"]) != len(original_model["attempts"]):
            raise AssertionError(f"{image_name} terminal image changed the attempt set")
        for original_attempt, attempt in zip(original_model["attempts"], image["attempts"]):
            immutable_attempt_fields = (
                "id", "step_id", "ordinal", "lease_epoch", "state", "allowance", "cost_outcome", "allocated_usage",
                "actual_cost", "actual_usage", "provider_receipt_hash", "output_hash", "usage_rows",
            )
            if any(attempt.get(key) != original_attempt.get(key) for key in immutable_attempt_fields):
                raise AssertionError(f"{image_name} terminal image changed attempt identity or allocation")
        final_attempts = [item for item in image["attempts"] if item["step_id"] == "finalize"]
        if (len(final_attempts) != 1
                or final_attempts[0]["ordinal"] != 1
                or final_attempts[0]["state"] != "abandoned"
                or final_attempts[0]["cost_outcome"] != "unknown"
                or final_attempts[0]["actual_cost"] is not None
                or final_attempts[0]["actual_usage"] is not None
                or final_attempts[0]["output_hash"] is not None
                or final_attempts[0]["provider_receipt_hash"] is not None
                or final_attempts[0]["usage_rows"] != 0):
            raise AssertionError(f"{image_name} terminal image did not preserve exactly one unknown final attempt")
        reconciliation = witness["reconciliation"]
        try:
            economic_image = (
                Decimal(reconciliation["confirmed_charge"]),
                Decimal(reconciliation["pending_hold"]),
                None if reconciliation["refundable_amount"] is None
                else Decimal(reconciliation["refundable_amount"]),
                reconciliation["settlement_ready"],
            )
        except (InvalidOperation, KeyError, TypeError, ValueError) as exc:
            raise AssertionError(f"{image_name} terminal image has invalid hold reconciliation") from exc
        expected_hold = Decimal(original_final["allowance"])
        if (economic_image[0] != Decimal(0) or economic_image[1] != expected_hold
                or economic_image[2] is not None or economic_image[3] is not False):
            raise AssertionError(f"{image_name} terminal image changed the exact unknown-hold reconciliation")
        reconciliation_images.append(economic_image)
        if (image["artifact"] is not None or image["settlement"] is not None):
            raise AssertionError(f"{image_name} terminal unknown image gained output or settlement")
    if len(set(reconciliation_images)) != 1:
        raise AssertionError("unknown hold reconciliation changed across original, pre-recovery, and terminal reads")
    for image_name, image in (("original", original), ("before", before), ("after", after)):
        if (image["journal_entries"] != 1 or image["settlement_count"] != 0
                or image["artifact_count"] != 0):
            raise AssertionError(f"{image_name} terminal image changed model-entry, settlement, or artifact counts")
    if before["error_code"] != ("deadline_exceeded" if was_terminal_before else ""):
        raise AssertionError("terminal preimage has an unexpected lifecycle error code")
    if before_run["attempt_set_closed"] is not was_terminal_before:
        raise AssertionError("terminal preimage has an unexpected attempt-set closure state")

    expected_terminal_event = {
        "event_type": "expired",
        "payload": {"state": "expired", "reason_code": "deadline_exceeded"},
    }
    events_before = before_model["events"]
    events_after = after_model["events"]
    terminal_events = [
        event for event in events_after
        if event["event_type"] == "expired"
        and event["payload"] == expected_terminal_event["payload"]
    ]
    if (len(terminal_events) != 1
            or terminal_events[0]["sequence"] != after_run["event_sequence"]):
        raise AssertionError("terminal run lacks one final deadline_exceeded event")
    event_time = datetime.fromisoformat(terminal_events[0]["created_at"])
    if (event_time.tzinfo is None or event_time.utcoffset() is None
            or event_time.astimezone(UTC) < deadline or event_time.astimezone(UTC) > observed_at):
        raise AssertionError("terminal event is not bounded by the actual deadline and observation time")

    if was_terminal_before:
        if event_time.astimezone(UTC) > pre_recovery_at:
            raise AssertionError("already-terminal event was created after the captured pre-recovery image")
        if (before_run["state"] != "expired" or before["error_code"] != "deadline_exceeded"
                or before_run["attempt_set_closed"] is not True):
            raise AssertionError("already-terminal observation did not contain the exact deadline terminal state")
        if after != before or str(original_run["id"]) in recovery_changes:
            raise AssertionError("already-terminal observation falsely claims a recovery transition")
        claim = "OBSERVED_ALREADY_TERMINAL"
    else:
        if event_time.astimezone(UTC) < pre_recovery_at:
            raise AssertionError("new terminal event predates the captured nonterminal pre-recovery image")
        if before_run["state"] in {"expired", "failed", "cancelled", "completed"}:
            raise AssertionError("terminal transition preimage was already terminal")
        if str(original_run["id"]) not in recovery_changes:
            raise AssertionError("typed prepared recovery did not report the unknown run transition")
        expected_model = deepcopy(before_model)
        expected_model["run"]["state"] = "expired"
        expected_model["run"]["attempt_set_closed"] = True
        expected_model["run"]["event_sequence"] += 1
        if len(events_after) != len(events_before) + 1 or events_after[:-1] != events_before:
            raise AssertionError("terminal recovery changed the event history beyond one appended event")
        expected_event = {
            "sequence": expected_model["run"]["event_sequence"],
            **expected_terminal_event,
            "created_at": events_after[-1]["created_at"],
        }
        expected_model["events"].append(expected_event)
        if events_after[-1] != expected_event or after_model != expected_model:
            raise AssertionError("terminal recovery changed state outside its one deadline event")
        if after["error_code"] != "deadline_exceeded":
            raise AssertionError("typed prepared recovery did not persist deadline_exceeded")
        claim = "TRANSITIONED_BY_TYPED_PREPARED_RECOVERY"

    if (after_run["state"] != "expired" or after["error_code"] != "deadline_exceeded"
            or after_run["attempt_set_closed"] is not True):
        raise AssertionError("native unknown run lacks exact expired/deadline_exceeded/closed state")
    if (v1_after_image != v1_expected_image
            or _sha256(v1_after_image) != _sha256(v1_expected_image)):
        raise AssertionError("typed native recovery changed the exact v1 sentinel image")
    if v1_run_id in recovery_changes:
        raise AssertionError("typed native-v2 recovery included the v1 sentinel run")
    if len(recovery_changes) != len(set(recovery_changes)):
        raise AssertionError("prepared recovery returned duplicate run IDs")
    return {
        "status": "PASS",
        "claim": claim,
        "run_id": str(original_run["id"]),
        "deadline_utc": deadline.isoformat(),
        "pre_recovery_at_utc": pre_recovery_at.isoformat(),
        "observed_at_utc": observed_at.isoformat(),
        "terminal_event": terminal_events[0],
        "terminal_image_sha256": _sha256(after),
        "v1_run_id": v1_run_id,
        "v1_image_sha256": _sha256(v1_after_image),
        "recovery_changes": list(recovery_changes),
    }


def assert_successful_case(case: SyntheticCase, *, invocation_journal: Path) -> dict:
    image = persisted_witness(case, invocation_journal=invocation_journal)
    run = image["run"]
    if run["state"] != "completed":
        raise AssertionError(f"expected completed run, got {run['state']}")
    if image["reservation"] is None or Decimal(image["reservation"]["amount"]) != Decimal(2):
        raise AssertionError("native run must retain its exact two-credit reservation")
    plan = image["plan"]
    expected = {
        "max_steps": 2, "max_tool_calls": 1, "max_search_calls": 0,
        "max_llm_calls": 1, "max_input_tokens": 16000,
        "finalization_llm_calls": 1, "finalization_input_tokens": 16000,
    }
    if any(plan[key] != value for key, value in expected.items()):
        raise AssertionError(f"native plan caps changed: {plan}")
    if not 64 <= plan["max_output_tokens"] <= 4096 or plan["finalization_output_tokens"] != plan["max_output_tokens"]:
        raise AssertionError("native plan output token cap changed")
    if len(image["attempts"]) != 2 or {item["step_id"] for item in image["attempts"]} != {"load-prepared", "finalize"}:
        raise AssertionError("successful execution must use the exact two native steps")
    if plan["execution_provenance"] != "test_double" or plan["source_provenance"] != "test_double":
        raise AssertionError("successful job did not retain explicit synthetic source/model provenance")
    if plan["finalization_mode"] != "closed_evidence_selection" or len(plan["steps"]) != 2:
        raise AssertionError("native v2 plan no longer has its exact two-step closed-evidence mode")
    allocations = {item["step_id"]: item["allocation"] for item in plan["steps"]}
    if allocations != {
        "load-prepared": {"tool_calls": 1, "search_calls": 0, "llm_calls": 0, "input_tokens": 0, "output_tokens": 0},
        "finalize": {"tool_calls": 0, "search_calls": 0, "llm_calls": 1, "input_tokens": 16000,
                     "output_tokens": plan["max_output_tokens"]},
    }:
        raise AssertionError(f"native step allocations changed: {allocations}")
    for attempt in image["attempts"]:
        if attempt["ordinal"] != 1 or attempt["state"] != "resolved" or attempt["cost_outcome"] != "confirmed":
            raise AssertionError(f"attempt is not a single confirmed receipt: {attempt}")
        if (Decimal(attempt["allowance"]) != Decimal(1)
                or Decimal(attempt["actual_cost"]) != Decimal(0)
                or attempt["usage_rows"] != 1 or attempt["actual_usage"] is None):
            raise AssertionError(f"attempt lacks exactly one simulated usage receipt: {attempt}")
        usage = attempt["actual_usage"]
        if attempt["step_id"] == "load-prepared" and usage["tool_calls"] != 1:
            raise AssertionError("load attempt did not record exactly one tool call")
        if attempt["step_id"] == "finalize":
            assert_test_double_final_usage(usage)
            if (usage["input_tokens"] > plan["max_input_tokens"]
                    or usage["output_tokens"] > plan["max_output_tokens"]):
                raise AssertionError("closed-evidence model double exceeded its one-call allocation")
    if image["finalizer_invocations"] != 1:
        raise AssertionError("the explicit model double must be entered exactly once")
    if (image["artifact"] is None or image["artifact"]["fixture"] is not True
            or image["artifact"]["provider_calls"] != 0
            or image["artifact"]["execution_provenance"] != "test_double"
            or image["artifact"]["source_provenance"] != "test_double"
            or image["artifact"]["model_version"] != TEST_DOUBLE_MODEL_VERSION):
        raise AssertionError("completed native run has no explicit test-double artifact")
    if sum(item["event_type"] == "completed" for item in image["events"]) != 1:
        raise AssertionError("completed event must be committed exactly once")
    if image["settlement"] is None:
        raise AssertionError("successful native run must have exactly one settlement")
    if image["reconciliation"]["settlement_ready"] is not True:
        raise AssertionError("successful completed run did not reconcile")
    return image


def assert_expected_denial(operation, expected_codes: tuple[str, ...]) -> str:
    try:
        operation()
    except ResearchContractError as exc:
        if exc.code not in expected_codes:
            raise AssertionError(f"expected denial in {expected_codes}, received {exc.code}") from exc
        return exc.code
    raise AssertionError(f"expected a current-source or owner denial: {expected_codes}")


def _set_bounded_connection_timeouts() -> int:
    connection.ensure_connection()
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        pid = int(cursor.fetchone()[0])
        cursor.execute("SET statement_timeout = '8s'")
        cursor.execute("SET lock_timeout = '4s'")
    return pid


def run_pg_barrier(operations: list, *, timeout_seconds: float = 25.0) -> tuple[list[int], list, list[int]]:
    """Run N thread-local clients; query their live PIDs before barrier release."""
    if not operations or len(operations) > MAX_CLIENTS:
        raise ValueError("barrier width must be within the P5 connection limit")
    pid_lock = threading.Lock()
    pids: list[int] = []
    barrier_pids: list[int] = []

    def inspect_live_clients():
        with connection.cursor() as cursor:
            cursor.execute("SET statement_timeout = '1500ms'")
            cursor.execute("SELECT pid FROM pg_stat_activity WHERE datname = current_database() ORDER BY pid")
            barrier_pids.extend(int(row[0]) for row in cursor.fetchall())
            cursor.execute("SET statement_timeout = '8s'")

    barrier = threading.Barrier(len(operations), action=inspect_live_clients)

    def worker(operation):
        close_old_connections()
        try:
            pid = _set_bounded_connection_timeouts()
            with pid_lock:
                pids.append(pid)
            barrier.wait(timeout=timeout_seconds)
            return operation()
        finally:
            try:
                connection.close()
            finally:
                close_old_connections()

    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=len(operations), thread_name_prefix="p5-pg-client") as pool:
        futures = [pool.submit(worker, operation) for operation in operations]
        results = []
        for future in futures:
            results.append(future.result(timeout=timeout_seconds + 12))
    if len(pids) != len(operations) or len(set(pids)) != len(operations):
        raise AssertionError(f"expected {len(operations)} distinct PostgreSQL backend PIDs, got {pids}")
    if not set(pids).issubset(set(barrier_pids)):
        raise AssertionError("live pg_stat_activity snapshot missed one or more barrier client PIDs")
    if len(set(pids)) != len(operations):
        raise AssertionError("barrier clients did not hold distinct live PostgreSQL backends")
    return pids, results, barrier_pids


def duplicate_admission_and_execution_burst(
    case: SyntheticCase,
    *,
    client_count: int,
    invocation_journal: Path,
) -> dict:
    if client_count not in {32, 64}:
        raise ValueError("P5 duplicate burst tiers are 32 or 64 clients")
    admission_ops = []
    for _ in range(client_count):
        def admit_one():
            repository = ResearchPreparedRepository(test_double_allowed=True)
            try:
                snapshot, duplicate = repository.admit_prepared(
                    case.job_request, case.authority, case.preparations, case.source,
                    allowance=Decimal(2), pending_limit=settings.RESEARCH_PENDING_LIMIT, clock=utc_now,
                )
                return {"classification": "admitted", "run_id": snapshot.run_id, "duplicate": duplicate}
            except ResearchContractError as exc:
                return {"classification": "denied", "code": exc.code}
            except (TimeoutError, OperationalError) as exc:
                return {"classification": "timed_out", "error_type": type(exc).__name__, "error": str(exc)}
            except Exception as exc:
                return {"classification": "error", "error_type": type(exc).__name__, "error": str(exc)}
        admission_ops.append(admit_one)
    admission_pids, admissions, admission_activity_pids = run_pg_barrier(admission_ops)
    admission_classes = {}
    for result in admissions:
        classification = result["classification"]
        admission_classes[classification] = admission_classes.get(classification, 0) + 1
    if any(result["classification"] != "admitted" for result in admissions):
        raise AssertionError(f"duplicate admission burst had denied, timed-out or failed clients: {admission_classes}")
    if {result["run_id"] for result in admissions} != {case.run_id}:
        raise AssertionError("duplicate admission did not converge on one native run")
    if sum(not result["duplicate"] for result in admissions) != 0:
        raise AssertionError("original admission was expected before the duplicate burst")

    execution_ops = []
    lease_capture = IssuedLeaseCapture(case.run_id)
    for _ in range(client_count):
        def execute_one():
            repository = ResearchPreparedRepository(test_double_allowed=True)
            lease_capture.install(repository)
            pipeline = PreparedResearchPipeline(
                repository, case.preparations, case.source,
                JournaledSelectionDouble(journal_path=invocation_journal, run_id=case.run_id),
                test_double_allowed=True,
            )
            try:
                result = pipeline.execute(case.run_id, case.authority, clock=utc_now)
                return {"classification": "returned" if result is not None else "idempotent_noop"}
            except ResearchContractError as exc:
                return {"classification": "denied", "code": exc.code}
            except (TimeoutError, OperationalError) as exc:
                return {"classification": "timed_out", "error_type": type(exc).__name__, "error": str(exc)}
            except Exception as exc:
                return {"classification": "error", "error_type": type(exc).__name__, "error": str(exc)}
        execution_ops.append(execute_one)
    execution_pids, executions, execution_activity_pids = run_pg_barrier(execution_ops)
    execution_classes = {}
    for result in executions:
        classification = result["classification"]
        execution_classes[classification] = execution_classes.get(classification, 0) + 1
    unexpected = [item for item in executions if item["classification"] in {"error", "timed_out"}]
    if unexpected:
        raise AssertionError(f"duplicate execution burst contained database/runtime timeouts or errors: {unexpected[:3]}")
    original_execution_lease = lease_capture.require_winner()
    image = assert_successful_case(case, invocation_journal=invocation_journal)
    if image["finalizer_invocations"] != 1:
        raise AssertionError("duplicate execution burst entered finalizer more than once")
    if ResearchReservation.objects.filter(run_id=case.run_id).count() != 1:
        raise AssertionError("duplicate admission created multiple reservations")
    if ResearchOutbox.objects.filter(run_id=case.run_id).count() != 1:
        raise AssertionError("duplicate admission created an extra generation-zero outbox")
    before_replay = persisted_witness(case, invocation_journal=invocation_journal)
    replay_pipeline = PreparedResearchPipeline(
        case.repository, case.preparations, case.source,
        JournaledSelectionDouble(journal_path=invocation_journal, run_id=case.run_id),
        test_double_allowed=True,
    )
    if replay_pipeline.execute(case.run_id, case.authority, clock=utc_now) is not None:
        raise AssertionError("completed same-run replay attempted new execution work")
    replay_artifact = case.repository.read_prepared_artifact(
        case.run_id, case.authority, case.preparations, case.source, clock=utc_now,
    )
    replay_artifact_id = case.repository.publish_prepared(
        original_execution_lease, case.authority, replay_artifact, case.preparations, case.source, clock=utc_now,
    )
    after_replay = persisted_witness(case, invocation_journal=invocation_journal)
    if before_replay != after_replay:
        raise AssertionError("same-run replay changed immutable artifact, event, attempt or settlement state")
    if replay_artifact.content_hash != image["artifact"]["content_hash"]:
        raise AssertionError("same-run artifact read changed the immutable manifest hash")
    if str(replay_artifact_id) != image["artifact"]["id"]:
        raise AssertionError("same-run publication replay created or returned a different artifact")
    return {
        "client_count": client_count,
        "admission_backend_pids": admission_pids,
        "execution_backend_pids": execution_pids,
        "admission_barrier_pg_activity_pids": admission_activity_pids,
        "execution_barrier_pg_activity_pids": execution_activity_pids,
        "admission_classifications": admission_classes,
        "admissions": admissions,
        "execution_classifications": execution_classes,
        "execution_denials": [item for item in executions if item["classification"] == "denied"],
        "same_run_artifact_replay_hash": replay_artifact.content_hash,
        "same_run_replay_immutable": True,
        "witness": image,
    }


def distinct_owner_execution_burst(
    cases: list[SyntheticCase],
    *,
    invocation_journal: Path,
) -> dict:
    if len(cases) not in {32, 64}:
        raise ValueError("P5 distinct-owner burst tiers are 32 or 64 clients")
    operations = []
    for case in cases:
        def execute_one(case=case):
            repository = ResearchPreparedRepository(test_double_allowed=True)
            pipeline = PreparedResearchPipeline(
                repository, case.preparations, case.source,
                JournaledSelectionDouble(journal_path=invocation_journal, run_id=case.run_id),
                test_double_allowed=True,
            )
            try:
                result = pipeline.execute(case.run_id, case.authority, clock=utc_now)
                return {"classification": "returned" if result is not None else "idempotent_noop", "run_id": case.run_id}
            except ResearchContractError as exc:
                return {"classification": "denied", "code": exc.code, "run_id": case.run_id}
            except (TimeoutError, OperationalError) as exc:
                return {"classification": "timed_out", "error_type": type(exc).__name__, "error": str(exc), "run_id": case.run_id}
            except Exception as exc:
                return {"classification": "error", "error_type": type(exc).__name__, "error": str(exc), "run_id": case.run_id}
        operations.append(execute_one)
    pids, results, activity_pids = run_pg_barrier(operations, timeout_seconds=40.0)
    classifications = {}
    for result in results:
        classification = result["classification"]
        classifications[classification] = classifications.get(classification, 0) + 1
    if len(results) != len(cases) or any(result["classification"] not in {"returned", "idempotent_noop"} for result in results):
        raise AssertionError(f"distinct-owner burst did not complete every independent job: {classifications}")
    owner_ids = {case.owner.pk for case in cases}
    run_ids = {case.run_id for case in cases}
    if len(owner_ids) != len(cases) or len(run_ids) != len(cases):
        raise AssertionError("distinct-owner burst reused an owner or run")
    witnesses = []
    for case in cases:
        image = assert_successful_case(case, invocation_journal=invocation_journal)
        owner_row = ResearchOwner.objects.get(
            tenant_id=case.authority.tenant_id,
            principal_id=case.authority.principal_id,
        )
        if image["run"]["owner_id"] != owner_row.pk:
            raise AssertionError("synthetic owner crossed a native run boundary")
        prep_row = ResearchPreparation.objects.get(pk=case.snapshot.preparation_id)
        if prep_row.owner_id != owner_row.pk:
            raise AssertionError("synthetic preparation crossed a fake owner boundary")
        witnesses.append(image)
    return {
        "client_count": len(cases),
        "backend_pids": pids,
        "barrier_pg_activity_pids": activity_pids,
        "execution_classifications": classifications,
        "owner_ids": sorted(owner_ids),
        "run_ids": sorted(run_ids),
        "outputs": classifications.get("returned", 0),
        "witnesses": witnesses,
    }


def create_v1_sentinel(authority: ResearchAuthority) -> dict:
    """Create an actual-now valid v1 admission and lease for recovery isolation."""
    now = utc_now()
    request = make_v1_request(
        request_id=f"p5-v1-{uuid4().hex}",
        idempotency_key=f"p5-v1-key-{uuid4().hex}",
        entity_ids=("SSI",),
        as_of=now.date(),
    )
    budget = make_v1_budget(deadline=now + timedelta(seconds=12))
    plan = make_v1_plan(budget=budget, request_hash=__import__(
        "ai_chat.domain.research_contracts", fromlist=["canonical_request_hash"]
    ).canonical_request_hash(request))
    v1_repository = ResearchRepository()
    snapshot, duplicate = v1_repository.admit(
        request, plan, authority,
        allowance=Decimal(min(
            128,
            plan.budget.max_tool_calls
            + plan.budget.max_search_calls
            + plan.budget.max_llm_calls,
        )),
        pending_limit=settings.RESEARCH_PENDING_LIMIT, now=now,
    )
    if duplicate:
        raise AssertionError("fresh v1 sentinel unexpectedly deduplicated")
    lease = v1_repository.acquire(snapshot.run_id, authority, now=utc_now())
    if lease is None:
        raise AssertionError("actual-now v1 sentinel did not acquire a real lease")
    image = v1_state_image(snapshot.run_id)
    return {"run_id": snapshot.run_id, "lease_until": lease.valid_until.isoformat(), "image": image}


def v1_state_image(run_id: str) -> dict:
    run = ChatResearchRun.objects.get(pk=run_id)
    reservation = ResearchReservation.objects.get(run_id=run_id)
    return {
        "run": {
            "state": run.state, "request_hash": run.request_hash,
            "request_payload": run.request_payload, "plan_payload": run.plan_payload,
            "plan_version": run.plan_version, "deadline": run.deadline.isoformat(),
            "lease_epoch": run.lease_epoch,
            "lease_until": run.lease_until.isoformat() if run.lease_until else None,
            "usage": run.usage, "attempt_set_closed": run.attempt_set_closed,
            "recovery_count": run.recovery_count, "event_sequence": run.event_sequence,
        },
        "reservation": {"id": str(reservation.pk), "amount": str(reservation.amount)},
        "attempts": list(ResearchStepAttempt.objects.filter(run_id=run_id).order_by("step_id", "ordinal").values(
            "step_id", "ordinal", "state", "cost_outcome", "actual_cost", "allocated_usage",
            "actual_usage", "provider_receipt", "output_payload")),
        "events": list(ResearchEvent.objects.filter(run_id=run_id).order_by("sequence").values_list(
            "sequence", "event_type", "payload")),
        "outbox": list(ResearchOutbox.objects.filter(run_id=run_id).order_by("generation").values_list(
            "generation", "deliveries", "delivered_at")),
        "settlements": list(ResearchSettlement.objects.filter(reservation__run_id=run_id).values(
            "confirmed_charge", "refunded_amount")),
    }


def assert_unknown_hold(case: SyntheticCase, *, invocation_journal: Path) -> dict:
    run = ChatResearchRun.objects.get(pk=case.run_id)
    final_attempt = ResearchStepAttempt.objects.get(run_id=case.run_id, step_id="finalize")
    result = case.repository.settle(case.run_id, case.authority)
    if (final_attempt.cost_outcome not in {"in_flight", "unknown"}
            or final_attempt.actual_cost is not None
            or final_attempt.actual_usage is not None
            or final_attempt.output_payload is not None):
        raise AssertionError("OS loss after dispatch must preserve unknown final usage")
    if ResearchUsageRecord.objects.filter(attempt=final_attempt).exists():
        raise AssertionError("unknown finalizer dispatch cannot claim a simulated usage receipt")
    if result.pending_hold <= 0 or result.refundable_amount is not None or result.settlement_ready:
        raise AssertionError("unknown final usage must remain a positive unreconciled hold")
    if ResearchSettlement.objects.filter(reservation__run_id=case.run_id).exists():
        raise AssertionError("unknown final usage cannot create a settlement or refund")
    if PublishedResearchArtifact.objects.filter(run_id=case.run_id).exists():
        raise AssertionError("unknown final usage cannot publish output")
    attempt_identity = list(ResearchStepAttempt.objects.filter(run_id=case.run_id).order_by("step_id", "ordinal").values_list("step_id", "ordinal"))
    if attempt_identity != [("finalize", 1), ("load-prepared", 1)]:
        raise AssertionError("unknown final usage must retain exactly one load and one finalizer attempt")
    if invocation_count(invocation_journal, case.run_id) != 1:
        raise AssertionError("dispatch-loss boundary must follow exactly one fsynced model-entry marker")
    return {
        "run_state": run.state,
        "attempt": {
            "id": str(final_attempt.pk), "state": final_attempt.state,
            "cost_outcome": final_attempt.cost_outcome, "actual_cost": None,
            "actual_usage": final_attempt.actual_usage,
        },
        "pending_hold": str(result.pending_hold),
        "refundable_amount": None,
        "settlement_ready": False,
        "settlements": 0,
        "artifacts": 0,
        "finalizer_invocations": 1,
    }


def assert_confirmed_receipt_recovered(
    case: SyntheticCase,
    *,
    journal_path: Path,
    expected_final_attempt: dict | None = None,
) -> dict:
    pipeline = PreparedResearchPipeline(
        case.repository,
        case.preparations,
        case.source,
        JournaledSelectionDouble(journal_path=journal_path, run_id=case.run_id),
        test_double_allowed=True,
    )
    pipeline.execute(case.run_id, case.authority, clock=utc_now)
    image = assert_successful_case(case, invocation_journal=journal_path)
    if image["finalizer_invocations"] != 1:
        raise AssertionError("confirmed receipt recovery invoked the finalizer again")
    final_attempt = next(item for item in image["attempts"] if item["step_id"] == "finalize")
    if final_attempt["usage_rows"] != 1 or final_attempt["ordinal"] != 1:
        raise AssertionError("confirmed receipt must be reused exactly once")
    if expected_final_attempt is not None:
        matched_fields = (
            "id", "ordinal", "state", "cost_outcome", "allowance", "allocated_usage", "actual_cost", "actual_usage",
            "provider_receipt_hash", "output_hash", "usage_rows",
        )
        if any(final_attempt.get(key) != expected_final_attempt.get(key) for key in matched_fields):
            raise AssertionError("recovery changed the exact pre-kill final attempt or confirmed receipt")
    return image


class ShortCurrentGrantProxy:
    """Delegate the synthetic authority while shortening only returned rights."""
    def __init__(self, base, expires_at: datetime):
        self._base = base
        self._expires_at = expires_at
        self.policy = base.policy
        self.warehouse = base.warehouse
        self.fixture = base.fixture

    def validate_access(self, *args, **kwargs):
        return self._base.validate_access(*args, **kwargs)

    def retrieve(self, *args, **kwargs):
        return self._base.retrieve(*args, **kwargs)

    def current_grant(self, *args, **kwargs):
        grant = self._base.current_grant(*args, **kwargs)
        return replace(grant, valid_until=self._expires_at)

    def __getattr__(self, name):
        return getattr(self._base, name)


def run_short_grant_expiry(
    case: SyntheticCase,
    *,
    journal_path: Path,
    dispatch_owner_slot: int,
) -> dict:
    lease_capture = IssuedLeaseCapture(case.run_id)
    artifact = execute_case(
        case, journal_path=journal_path, issued_lease_capture=lease_capture,
    )
    original_execution_lease = lease_capture.require_winner()
    artifact_hash = artifact.content_hash
    original_expiry = artifact.expires_at
    case_started = utc_now()
    short_expiry = case_started + timedelta(seconds=3)
    proxy = ShortCurrentGrantProxy(case.source, short_expiry)
    fresh_read = case.repository.read_prepared_artifact(
        case.run_id, case.authority, case.preparations, proxy, clock=utc_now,
    )
    if fresh_read.content_hash != artifact_hash or fresh_read.expires_at != original_expiry:
        raise AssertionError("fresh current rights changed the immutable artifact")
    while utc_now() < short_expiry:
        threading.Event().wait(min(0.25, max(0.0, (short_expiry - utc_now()).total_seconds())))
    # This proxy only changes the grant's real three-second validity window.
    # Treating a generic missing/forbidden result as expiry would hide a broken
    # replay argument or an unrelated policy denial.
    expected_codes = ("source_expired",)
    read_code = assert_expected_denial(
        lambda: case.repository.read_prepared_artifact(
            case.run_id, case.authority, case.preparations, proxy, clock=utc_now,
        ), expected_codes,
    )
    publish_code = assert_expected_denial(
        lambda: case.repository.publish_prepared(
            original_execution_lease, case.authority, artifact, case.preparations, proxy, clock=utc_now,
        ), expected_codes,
    )
    stored = PublishedResearchArtifact.objects.get(run_id=case.run_id)
    if stored.content_hash != artifact_hash or stored.expires_at != original_expiry:
        raise AssertionError("temporary current-right expiry mutated the immutable artifact")
    dispatch_case = create_synthetic_case(
        f"{case.case_id}-short-dispatch",
        seed=int(uuid4().hex[:8], 16),
        journal_path=journal_path,
        owner_slot=dispatch_owner_slot,
    )
    dispatch_started = utc_now()
    dispatch_expiry = dispatch_started + timedelta(seconds=3)
    dispatch_proxy = ShortCurrentGrantProxy(dispatch_case.source, dispatch_expiry)
    while utc_now() < dispatch_expiry:
        threading.Event().wait(min(0.25, max(0.0, (dispatch_expiry - utc_now()).total_seconds())))
    pipeline, _double = make_pipeline(
        dispatch_case, journal_path=journal_path, source=dispatch_proxy,
    )
    dispatch_code = assert_expected_denial(
        lambda: pipeline.execute(dispatch_case.run_id, dispatch_case.authority, clock=utc_now),
        expected_codes,
    )
    dispatch_run = ChatResearchRun.objects.get(pk=dispatch_case.run_id)
    if dispatch_run.state != "queued" or ResearchStepAttempt.objects.filter(run_id=dispatch_case.run_id).exists():
        raise AssertionError("expired source rights allowed a native dispatch or attempt")
    if invocation_count(journal_path, dispatch_case.run_id) != 0:
        raise AssertionError("expired source rights entered the finalizer")
    return {
        "case_started_utc": case_started.isoformat(),
        "short_current_expiry_utc": short_expiry.isoformat(),
        "fresh_read_hash": fresh_read.content_hash,
        "read_denial_code": read_code,
        "publish_denial_code": publish_code,
        "artifact_content_hash": artifact_hash,
        "artifact_original_expiry": original_expiry.isoformat(),
        "artifact_count": PublishedResearchArtifact.objects.filter(run_id=case.run_id).count(),
        "settlement_count": ResearchSettlement.objects.filter(reservation__run_id=case.run_id).count(),
        "dispatch_case_run_id": dispatch_case.run_id,
        "dispatch_current_expiry_utc": dispatch_expiry.isoformat(),
        "dispatch_denial_code": dispatch_code,
        "dispatch_finalizer_invocations": 0,
        "dispatch_attempt_count": 0,
    }


def mutate_synthetic_source(case: SyntheticCase, *, revoked: bool = False, version_bump: bool = False) -> None:
    """Only alter the fresh per-case in-memory rows; never shared source policy."""
    for row in case.warehouse.data:
        if revoked:
            row["source_metadata"] = {**row["source_metadata"], "revoked": True}
        if version_bump:
            row["version_id"] = row["version_id"] + "-bumped"
            row["source_sha256"] = hashlib.sha256(row["source_sha256"].encode("ascii")).hexdigest()
            row["projection_sha256"] = row["source_sha256"]


def bump_owner_authority(case: SyntheticCase, *, allowed: bool = True) -> ResearchAuthority:
    new_authority = ResearchAuthority(
        tenant_id=case.authority.tenant_id,
        principal_id=case.authority.principal_id,
        authorization_epoch=case.authority.authorization_epoch + 1,
        policy_epoch=case.authority.policy_epoch + 1,
        allowed=allowed,
    )
    ResearchPreparationRepository().provision_owner(new_authority)
    return new_authority


def audit_hold_and_v1_sentinel(
    case: SyntheticCase,
    *,
    invocation_journal: Path,
    v1_authority: ResearchAuthority | None = None,
) -> dict:
    unknown = assert_unknown_hold(case, invocation_journal=invocation_journal)
    # Keep the v1 isolation sentinel on a separate owner from the retained
    # native-v2 unknown hold and from the owner/rights fault pool.
    sentinel = create_v1_sentinel(v1_authority or case.authority)
    lease_until = datetime.fromisoformat(sentinel["lease_until"])
    deadline = datetime.fromisoformat(sentinel["image"]["run"]["deadline"])
    until = max(lease_until, deadline) + timedelta(seconds=1)
    while utc_now() < until:
        time_left = (until - utc_now()).total_seconds()
        threading.Event().wait(min(0.5, max(0.0, time_left)))
    before = v1_state_image(sentinel["run_id"])
    if before != sentinel["image"]:
        raise AssertionError("v1 sentinel changed while its real lease and deadline elapsed")
    changes = case.repository.recover_prepared(clock=utc_now, max_recoveries=3, limit=32)
    after = v1_state_image(sentinel["run_id"])
    if before != after:
        raise AssertionError("native-v2 recovery altered the actual-now v1 sentinel")
    if sentinel["run_id"] in changes:
        raise AssertionError("native-v2 recovery returned a v1 run")
    return {
        "unknown_hold": unknown,
        "v1_sentinel_run_id": sentinel["run_id"],
        "v1_deadline_elapsed": utc_now().isoformat(),
        "v1_image_hash_at_admission": _sha256(sentinel["image"]),
        "v1_image_hash_before": _sha256(before),
        "v1_image_hash_after": _sha256(after),
        "v1_image": before,
        "v1_unchanged": True,
        "prepared_recovery_changes": changes,
    }


class P5HarnessPureContracts(unittest.TestCase):
    """Small pure checks for the harness contracts, independent of soak loops."""

    @staticmethod
    def load_supervisor_module():
        root = Path(__file__).resolve().parents[2]
        path = root / "scripts" / "run_r4_native_v2_soak.py"
        spec = importlib.util.spec_from_file_location("r4_native_v2_soak_contract_test", path)
        if spec is None or spec.loader is None:
            raise AssertionError("P5 supervisor module could not be loaded for pure contract checks")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module

    @staticmethod
    def _terminal_unknown_fixture(
        *, run_id="unknown-run-1", terminal=False, event_time="2026-10-12T00:03:00+00:00",
    ):
        run = {
            "id": run_id, "owner_id": 41, "state": "running" if not terminal else "expired",
            "answer_state": None, "request_hash": "a" * 64, "request_payload_hash": "b" * 64,
            "plan_payload_hash": "c" * 64, "plan_version": 2,
            "deadline": "2026-10-12T00:02:00+00:00", "lease_epoch": 2,
            "lease_until": "2026-10-12T00:04:00+00:00", "lease_authorization_epoch": 3,
            "lease_policy_epoch": 5, "cancellation_epoch": 0, "recovery_count": 1,
            "event_sequence": 3 if terminal else 2, "attempt_set_closed": terminal,
            "usage": {"tool_calls": 0, "search_calls": 0, "llm_calls": 0, "input_tokens": 0, "output_tokens": 0},
        }
        final_attempt = {
            "id": "attempt-final-1", "step_id": "finalize", "ordinal": 1, "lease_epoch": 1,
            "state": "abandoned", "allowance": "1.00", "cost_outcome": "unknown",
            "actual_cost": None, "allocated_usage": {"llm_calls": 1, "input_tokens": 16000},
            "actual_usage": None, "provider_receipt_hash": None, "output_hash": None, "usage_rows": 0,
        }
        load_attempt = {
            "id": "attempt-load-1", "step_id": "load-prepared", "ordinal": 1, "lease_epoch": 1,
            "state": "completed", "allowance": "1.00", "cost_outcome": "confirmed",
            "actual_cost": "0.00", "allocated_usage": {"tool_calls": 1},
            "actual_usage": {"tool_calls": 1}, "provider_receipt_hash": "d" * 64,
            "output_hash": "e" * 64, "usage_rows": 1,
        }
        events = [
            {"sequence": 1, "event_type": "accepted", "payload": {"state": "accepted"},
             "created_at": "2026-10-12T00:00:00+00:00"},
            {"sequence": 2, "event_type": "running", "payload": {"state": "running"},
             "created_at": "2026-10-12T00:00:01+00:00"},
        ]
        if terminal:
            events.append({
                "sequence": 3, "event_type": "expired",
                "payload": {"state": "expired", "reason_code": "deadline_exceeded"},
                "created_at": event_time,
            })
        model = {
            "run": run,
            "plan": {"plan_content_hash": "f" * 64, "steps": [{"step_id": "load-prepared"}, {"step_id": "finalize"}]},
            "reservation": {"id": "reservation-1", "amount": "2.00", "currency": "internal_credit"},
            "attempts": [final_attempt, load_attempt],
            "checkpoints": [{"sequence": 1, "output_hash": "e" * 64}],
            "outbox": [(1, 0, None), (2, 0, None)],
            "events": events,
            "artifact": None,
            "settlement": None,
        }
        return {
            "model": model,
            "error_code": "deadline_exceeded" if terminal else "",
            "reconciliation": {
                "confirmed_charge": "0.00", "pending_hold": "1.00",
                "refundable_amount": None, "settlement_ready": False,
            },
            "journal_entries": 1, "settlement_count": 0, "artifact_count": 0,
        }

    @staticmethod
    def _transition_fixture(before, *, event_time="2026-10-12T00:02:02+00:00"):
        after = deepcopy(before)
        after["model"]["run"].update({
            "state": "expired", "attempt_set_closed": True, "event_sequence": 3,
        })
        after["model"]["events"].append({
            "sequence": 3, "event_type": "expired",
            "payload": {"state": "expired", "reason_code": "deadline_exceeded"},
            "created_at": event_time,
        })
        after["error_code"] = "deadline_exceeded"
        return after

    def test_terminal_unknown_scheduler_captures_due_preimage_and_audits_read_only(self):
        supervisor = self.load_supervisor_module()
        deadline = datetime(2026, 10, 12, 0, 2, tzinfo=UTC)
        original = self._terminal_unknown_fixture()
        before = self._terminal_unknown_fixture()
        after = self._transition_fixture(before)
        v1 = {"run": {"id": "v1-sentinel-1", "state": "expired"}, "events": ["fixed"]}
        now = {"value": deadline - timedelta(seconds=1)}
        reads = []
        writes = []

        class FakeSoak:
            def utc_now(self):
                return now["value"]

            def read_terminal_unknown_image(self, _case, *, invocation_journal):
                reads.append(invocation_journal)
                return before if len(reads) == 1 else after

            def assert_terminal_unknown_transition(self, *args, **kwargs):
                return assert_terminal_unknown_transition(*args, **kwargs)

            def v1_state_image(self, _run_id):
                reads.append("v1_read")
                return v1

            def _sha256(self, value):
                return _sha256(value)

        runner = object.__new__(supervisor.RunSupervisor)
        runner.soak = FakeSoak()
        run_root = Path(__file__).resolve().parents[2] / "output" / "r4_sustained_20261011_to20261012" / "soak_foundation" / "build_attempt015"
        run_root.mkdir(parents=True, exist_ok=True)
        temporary_run = tempfile.TemporaryDirectory(prefix="terminal-scheduler-", dir=run_root)
        self.addCleanup(temporary_run.cleanup)
        runner.run_dir = Path(temporary_run.name)
        runner.terminal_proofs_dir = runner.run_dir / "terminal_proofs"
        runner.terminal_proofs_dir.mkdir()
        runner.invocation_journal = Path("invocations.jsonl")
        runner.v1_sentinel_watches = [{"run_id": "v1-sentinel-1", "image": v1, "image_hash": _sha256(v1)}]
        runner.unknown_hold_ids = ["unknown-run-1"]
        runner.unknown_terminal_watches = {
            "unknown-run-1": {
                "case": object(), "case_id": "source-unknown-run-1", "deadline_utc": deadline.isoformat(),
                "original_image": original, "status": "WAITING_FOR_REAL_DEADLINE_RECOVERY",
                "v1_run_id": "v1-sentinel-1", "v1_image": v1, "v1_image_hash": _sha256(v1),
            },
        }

        self.assertEqual(runner._capture_due_unknown_terminal_preimages(), {})
        self.assertEqual(reads, [])
        self.assertEqual(runner.unknown_terminal_watches["unknown-run-1"]["pre_recovery_status"], "NOT_DUE")

        now["value"] = deadline + timedelta(seconds=2)
        captured = runner._capture_due_unknown_terminal_preimages()
        self.assertEqual(captured, {"unknown-run-1": before})
        self.assertEqual(len(reads), 1)
        proof = runner._verify_due_unknown_terminal_watches(["unknown-run-1", "confirmed-run-1"])
        self.assertEqual(proof[0]["claim"], "TRANSITIONED_BY_TYPED_PREPARED_RECOVERY")
        self.assertEqual(runner.unknown_terminal_watches["unknown-run-1"]["status"], "PASS")
        evidence = runner.unknown_terminal_watches["unknown-run-1"]["proof"]["raw_evidence"]
        self.assertTrue((runner.run_dir / evidence["path"]).is_file())

        runner.invocation_journal = Path("invocations.jsonl")
        self.assertEqual(runner._audit_unknown_terminal_watches(), [])
        self.assertEqual(len(reads), 5)  # preimage, terminal read, v1 proof, and native/v1 audit reads
        runner.soak.read_terminal_unknown_image = lambda *_args, **_kwargs: writes.append("read") or original
        self.assertTrue(runner._audit_unknown_terminal_watches())
        self.assertEqual(writes, ["read"])

    def test_terminal_unknown_evidence_persists_and_reloads_both_claims(self):
        supervisor = self.load_supervisor_module()
        deadline = datetime(2026, 10, 12, 0, 2, tzinfo=UTC)
        observed = deadline + timedelta(seconds=5)
        run_root = Path(__file__).resolve().parents[2] / "output" / "r4_sustained_20261011_to20261012" / "soak_foundation" / "build_attempt015"
        run_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="terminal-proof-readback-", dir=run_root) as temporary:
            run_dir = Path(temporary)
            proof_dir = run_dir / "terminal_proofs"
            proof_dir.mkdir()
            original = self._terminal_unknown_fixture(run_id="transition-run")
            transition_before = self._terminal_unknown_fixture(run_id="transition-run")
            transition_after = self._transition_fixture(
                transition_before, event_time=observed.isoformat(),
            )
            observed_before = self._terminal_unknown_fixture(
                run_id="observed-run",
                terminal=True, event_time=(deadline + timedelta(seconds=4)).isoformat(),
            )
            v1_images = {
                "v1-transition": {"run": {"id": "v1-transition", "state": "expired"}, "events": ["fixed"]},
                "v1-observed": {"run": {"id": "v1-observed", "state": "expired"}, "events": ["fixed"]},
            }
            before_images = {"transition-run": transition_before, "observed-run": observed_before}
            after_images = {"transition-run": transition_after, "observed-run": observed_before}
            read_counts = {key: 0 for key in before_images}

            class FakeSoak:
                def utc_now(self):
                    return observed

                def read_terminal_unknown_image(self, case, *, invocation_journal):
                    run_id = case
                    read_counts[run_id] += 1
                    return before_images[run_id] if read_counts[run_id] == 1 else after_images[run_id]

                def assert_terminal_unknown_transition(self, *args, **kwargs):
                    return assert_terminal_unknown_transition(*args, **kwargs)

                def v1_state_image(self, run_id):
                    return v1_images[run_id]

                def _sha256(self, value):
                    return _sha256(value)

            runner = object.__new__(supervisor.RunSupervisor)
            runner.soak = FakeSoak()
            runner.run_dir = run_dir
            runner.terminal_proofs_dir = proof_dir
            runner.invocation_journal = run_dir / "invocations.jsonl"
            runner.unknown_hold_ids = ["transition-run", "observed-run"]
            runner.unknown_terminal_watches = {}
            for run_id, case_id, v1_run_id, before in (
                ("transition-run", "source-transition", "v1-transition", transition_before),
                ("observed-run", "source-observed", "v1-observed", observed_before),
            ):
                image = self._terminal_unknown_fixture(run_id=run_id)
                if run_id == "transition-run":
                    image = original
                runner.unknown_terminal_watches[run_id] = {
                    "case": run_id,
                    "case_id": case_id,
                    "deadline_utc": deadline.isoformat(),
                    "original_image": image,
                    "status": "WAITING_FOR_REAL_DEADLINE_RECOVERY",
                    "pre_recovery_status": "NOT_CAPTURED",
                    "v1_run_id": v1_run_id,
                    "v1_image": v1_images[v1_run_id],
                    "v1_image_hash": _sha256(v1_images[v1_run_id]),
                }

            captured = runner._capture_due_unknown_terminal_preimages()
            self.assertEqual(set(captured), set(before_images))
            proofs = runner._verify_due_unknown_terminal_watches(
                ["transition-run", "confirmed-run"], recovery_case_id="confirmed-case",
            )
            self.assertEqual({proof["claim"] for proof in proofs}, {
                "TRANSITIONED_BY_TYPED_PREPARED_RECOVERY", "OBSERVED_ALREADY_TERMINAL",
            })
            self.assertEqual({proof["pre_recovery_at_utc"] for proof in proofs}, {observed.isoformat()})

            for proof in proofs:
                reference = proof["raw_evidence"]
                evidence_path = run_dir / reference["path"]
                raw_bytes = evidence_path.read_bytes()
                saved = json.loads(raw_bytes.decode("utf-8"))
                self.assertEqual(hashlib.sha256(raw_bytes).hexdigest(), reference["sha256"])
                self.assertEqual(len(raw_bytes), reference["bytes"])
                for image_key, image in saved["images"].items():
                    self.assertEqual(_sha256(image), saved["image_sha256"][image_key])
                self.assertEqual(saved["v1"]["expected_image"], saved["v1"]["after_image"])
                self.assertEqual(saved["proof"]["claim"], proof["claim"])
                self.assertEqual(saved["terminal_event"], proof["terminal_event"])
                self.assertEqual(saved["recovery_changes"], proof["recovery_changes"])
                # JSON reload converts the real tuple-shaped outbox to a list;
                # canonical semantic image hashes still match the original.
                self.assertIsInstance(saved["images"]["pre_recovery"]["model"]["outbox"], list)
                original_image = before_images[proof["run_id"]]
                self.assertEqual(_sha256(saved["images"]["pre_recovery"]), _sha256(original_image))

            # The final coverage path must be verifiable from disk after the
            # large in-memory images are discarded.
            for watch in runner.unknown_terminal_watches.values():
                for key in ("original_image", "pre_recovery", "terminal_image", "v1_image"):
                    watch.pop(key, None)
            families = {"P5_12_terminal_holds_and_v1_sentinel": {"status": "PASS", "pass": 2}}
            coverage = runner._apply_terminal_unknown_coverage(families, [])
            self.assertEqual(coverage["status"], "PASS")
            self.assertEqual(len(coverage["proofs"]), 2)
            self.assertTrue(all(item["raw_evidence"]["sha256"] for item in coverage["proofs"]))
            tampered_path = run_dir / coverage["proofs"][0]["raw_evidence"]["path"]
            tampered_path.write_bytes(tampered_path.read_bytes() + b" ")
            tampered_families = {"P5_12_terminal_holds_and_v1_sentinel": {"status": "PASS", "pass": 2}}
            self.assertEqual(
                runner._apply_terminal_unknown_coverage(tampered_families, [])["status"], "FAIL",
            )
            self.assertEqual(tampered_families["P5_12_terminal_holds_and_v1_sentinel"]["status"], "FAIL")

            # A failed write/readback cannot leave a claimed proof.
            failed_dir = run_dir / "failed"
            failed_proof_dir = failed_dir / "terminal_proofs"
            failed_proof_dir.mkdir(parents=True)
            failing_runner = object.__new__(supervisor.RunSupervisor)
            failing_runner.soak = FakeSoak()
            failing_runner.run_dir = failed_dir
            failing_runner.terminal_proofs_dir = failed_proof_dir
            failing_runner.invocation_journal = run_dir / "invocations.jsonl"
            failing_runner.unknown_terminal_watches = {
                "transition-run": {
                    "case": "transition-run", "case_id": "failed-source",
                    "deadline_utc": deadline.isoformat(), "original_image": original,
                    "pre_recovery_status": "CAPTURED", "pre_recovery": transition_before,
                    "pre_recovery_utc": observed.isoformat(), "status": "WAITING",
                    "v1_run_id": "v1-transition", "v1_image": v1_images["v1-transition"],
                    "v1_image_hash": _sha256(v1_images["v1-transition"]),
                },
            }
            with (
                patch.object(supervisor, "_write_exclusive_json", side_effect=OSError("disk full")),
                self.assertRaises(OSError),
            ):
                failing_runner._verify_due_unknown_terminal_watches(
                    ["transition-run"], recovery_case_id="failed-recovery",
                )
            failed_watch = failing_runner.unknown_terminal_watches["transition-run"]
            self.assertEqual(failed_watch["status"], "FAIL")
            self.assertNotIn("proof", failed_watch)

    def test_terminal_recovery_rechecks_stop_and_resource_after_preimage_capture(self):
        supervisor = self.load_supervisor_module()
        for latch in ("stop", "resource"):
            with self.subTest(latch=latch):
                repository = SimpleNamespace(recover_prepared=Mock(return_value=["unknown-run"]))
                case = SimpleNamespace(run_id="unknown-run", case_id="source-case", repository=repository)
                runner = object.__new__(supervisor.RunSupervisor)
                runner.runtime_effects_suppressed = False
                runner.stop_requested = threading.Event()
                runner.resource_cap_latched = False
                runner.invocation_journal = Path("invocations.jsonl")
                runner.unknown_hold_ids = []
                runner.unknown_terminal_watches = {
                    "unknown-run": {"pre_recovery_status": "NOT_CAPTURED", "status": "WAITING"},
                }
                runner._refresh_allocation_latch = lambda _runner=runner: not _runner.resource_cap_latched
                runner._next_case_id = lambda _family: "confirmed-case"
                runner._case = lambda *_args, _case=case, **_kwargs: _case
                runner._launch_and_kill_boundary = lambda *_args, **_kwargs: {
                    "ack": {"nonce": "owned"}, "database_witness": {"run_id": "unknown-run"},
                    "exit_code": 0, "owned_child": {"pid": 123},
                }
                runner._wait_actual_lease_expiry = lambda _case: {"wait_utc_seconds": 120.0}
                runner.soak = SimpleNamespace(read_only_persisted_witness=lambda *_args, **_kwargs: {})
                records = []
                runner.record_not_run = lambda family, detail, _records=records: _records.append(("NOT_RUN", family, detail))
                runner._record_case = lambda family, case_id, status, witness, *, detail=None, _records=records: _records.append(
                    (status, family, detail or {}),
                )

                def capture_blocking_preimage(_runner=runner, _latch=latch):
                    _runner.unknown_terminal_watches["unknown-run"]["pre_recovery_status"] = "CAPTURED"
                    if _latch == "stop":
                        _runner.stop_requested.set()
                    else:
                        _runner.resource_cap_latched = True
                    return {"unknown-run": {"captured": True}}

                runner._capture_due_unknown_terminal_preimages = capture_blocking_preimage
                _case, child = runner._run_os_loss_case(
                    "P5_06_os_loss_after_confirmed_receipt", "after_confirmed",
                    owner_slot=121, seed=10,
                )
                self.assertEqual(repository.recover_prepared.call_count, 0)
                self.assertFalse(child.get("unknown_terminal_proofs"))
                self.assertTrue(records)
                self.assertTrue(all(record[0] == "NOT_RUN" for record in records))
                expected = "NOT_RUN_RUNTIME_STOP" if latch == "stop" else "NOT_RUN_RESOURCE_CAP"
                self.assertEqual(runner.unknown_terminal_watches["unknown-run"]["pre_recovery_status"], expected)

    def test_terminal_unknown_oracle_rejects_economic_event_and_v1_drift(self):
        observed = datetime(2026, 10, 12, 0, 2, 2, tzinfo=UTC)
        original = self._terminal_unknown_fixture()
        before = self._terminal_unknown_fixture()
        v1 = {"run": {"id": "v1-sentinel-1"}}
        valid_after = self._transition_fixture(before)
        valid = {
            "observed_at": observed,
            "pre_recovery_at": observed - timedelta(seconds=1),
            "recovery_changes": ["unknown-run-1", "confirmed-run-1"],
            "v1_run_id": "v1-sentinel-1", "v1_expected_image": v1, "v1_after_image": v1,
            "was_terminal_before": False,
        }
        proof = assert_terminal_unknown_transition(original, before, valid_after, **valid)
        self.assertEqual(proof["status"], "PASS")

        deadline = datetime.fromisoformat(before["model"]["run"]["deadline"])
        boundary_after = self._transition_fixture(before, event_time=deadline.isoformat())
        boundary_proof = assert_terminal_unknown_transition(
            original, before, boundary_after,
            observed_at=deadline, pre_recovery_at=deadline,
            recovery_changes=["unknown-run-1"],
            v1_run_id="v1-sentinel-1", v1_expected_image=v1, v1_after_image=v1,
            was_terminal_before=False,
        )
        self.assertEqual(boundary_proof["claim"], "TRANSITIONED_BY_TYPED_PREPARED_RECOVERY")
        backdated_after = self._transition_fixture(
            before, event_time="2026-10-12T00:02:01+00:00",
        )
        with self.assertRaisesRegex(AssertionError, "predates the captured nonterminal"):
            assert_terminal_unknown_transition(
                original, before, backdated_after,
                observed_at=datetime(2026, 10, 12, 0, 2, 3, tzinfo=UTC),
                pre_recovery_at=datetime(2026, 10, 12, 0, 2, 2, tzinfo=UTC),
                recovery_changes=["unknown-run-1"],
                v1_run_id="v1-sentinel-1", v1_expected_image=v1, v1_after_image=v1,
                was_terminal_before=False,
            )

        mutations = (
            (lambda image: image["model"]["run"].update({"state": "failed"}), valid),
            (lambda image: image.update({"error_code": "worker_lost"}), valid),
            (lambda image: image["model"]["run"].update({"attempt_set_closed": False}), valid),
            (lambda image: image["model"]["events"][-1]["payload"].update({"reason_code": "worker_lost"}), valid),
            (lambda image: image["reconciliation"].update({"pending_hold": "0.00"}), valid),
            (lambda image: image["model"]["attempts"][0].update({"output_hash": "changed"}), valid),
            (lambda image: image["model"].update({"artifact": {"id": "unexpected"}}), valid),
            (lambda _image: None, {**valid, "recovery_changes": ["confirmed-run-1"]}),
            (lambda _image: None, {**valid, "v1_after_image": {"run": {"id": "changed"}}}),
            (lambda _image: None, {**valid, "observed_at": datetime(2026, 10, 12, 0, 1, 59, tzinfo=UTC)}),
        )
        for index, (mutate, arguments) in enumerate(mutations):
            with self.subTest(mutation=index), self.assertRaises(AssertionError):
                changed = deepcopy(valid_after)
                mutate(changed)
                assert_terminal_unknown_transition(original, before, changed, **arguments)

        preimage_mutations = (
            lambda image: image["model"]["attempts"][1].update({"state": "abandoned"}),
            lambda image: image["model"]["attempts"][1].update({"cost_outcome": "unknown"}),
            lambda image: image["reconciliation"].update({"pending_hold": "2.00"}),
        )
        for index, mutate in enumerate(preimage_mutations):
            with self.subTest(preimage_mutation=index), self.assertRaises(AssertionError):
                changed_before = deepcopy(before)
                mutate(changed_before)
                assert_terminal_unknown_transition(original, changed_before, valid_after, **valid)

        changed_original = deepcopy(original)
        changed_original["reconciliation"]["pending_hold"] = "2.00"
        with self.assertRaises(AssertionError):
            assert_terminal_unknown_transition(changed_original, before, valid_after, **valid)

        already_terminal = self._terminal_unknown_fixture(
            terminal=True, event_time="2026-10-12T00:02:01+00:00",
        )
        observed_claim = assert_terminal_unknown_transition(
            original, already_terminal, already_terminal,
            observed_at=observed,
            pre_recovery_at=observed - timedelta(seconds=1),
            recovery_changes=["confirmed-run-1"],
            v1_run_id="v1-sentinel-1", v1_expected_image=v1, v1_after_image=v1,
            was_terminal_before=True,
        )
        self.assertEqual(observed_claim["claim"], "OBSERVED_ALREADY_TERMINAL")

    def test_summary_requires_explicit_terminal_proof(self):
        supervisor = self.load_supervisor_module()
        runner = object.__new__(supervisor.RunSupervisor)
        runner.unknown_terminal_watches = {}
        runner.unknown_hold_ids = []
        runner.soak = SimpleNamespace(_sha256=_sha256)
        families = {"P5_12_terminal_holds_and_v1_sentinel": {"status": "PASS", "pass": 3}}
        gaps = []
        coverage = runner._apply_terminal_unknown_coverage(families, gaps)
        self.assertEqual(coverage["status"], "NOT_PROVEN")
        self.assertEqual(families["P5_12_terminal_holds_and_v1_sentinel"]["status"], "NOT_PROVEN")
        self.assertTrue(any("terminal lifecycle is NOT_PROVEN" in item for item in gaps))

        # A preserved scenario failure remains a failure rather than being
        # hidden by the summary's missing-proof classification.
        families["P5_12_terminal_holds_and_v1_sentinel"]["status"] = "FAIL"
        runner._apply_terminal_unknown_coverage(families, [])
        self.assertEqual(families["P5_12_terminal_holds_and_v1_sentinel"]["status"], "FAIL")

        proof = {
            "status": "PASS", "run_id": "unknown-run-1", "v1_run_id": "v1-sentinel-1",
            "terminal_image_sha256": "e" * 64, "v1_image_sha256": "f" * 64,
            "claim": "TRANSITIONED_BY_TYPED_PREPARED_RECOVERY",
            "deadline_utc": "2026-10-12T00:02:00+00:00",
            "pre_recovery_at_utc": "2026-10-12T00:02:01+00:00",
            "observed_at_utc": "2026-10-12T00:02:02+00:00",
            "terminal_event": {},
            "recovery_changes": ["unknown-run-1"],
        }
        runner.unknown_hold_ids = ["unknown-run-1"]
        runner.unknown_terminal_watches = {
            "unknown-run-1": {
                "status": "PASS", "proof": proof,
                "case_id": "source-case", "terminal_image_sha256": proof["terminal_image_sha256"],
                "v1_run_id": "v1-sentinel-1",
            },
        }
        families["P5_12_terminal_holds_and_v1_sentinel"]["status"] = "PASS"
        missing_raw = runner._apply_terminal_unknown_coverage(families, [])
        self.assertEqual(missing_raw["status"], "FAIL")
        self.assertEqual(families["P5_12_terminal_holds_and_v1_sentinel"]["status"], "FAIL")

        runner.unknown_terminal_watches["unknown-run-1"]["status"] = "NOT_PROVEN"
        runner.unknown_hold_ids = ["unknown-run-1", "missing-terminal-proof"]
        missing = runner._apply_terminal_unknown_coverage(
            {"P5_12_terminal_holds_and_v1_sentinel": {"status": "PASS"}}, [],
        )
        self.assertEqual(missing["status"], "NOT_PROVEN")
        self.assertEqual(
            missing["unproven_run_ids"], ["missing-terminal-proof", "unknown-run-1"],
        )

        runner.unknown_hold_ids = ["unknown-run-1", "failed-terminal-proof"]
        runner.unknown_terminal_watches["failed-terminal-proof"] = {"status": "FAIL"}
        failed_families = {"P5_12_terminal_holds_and_v1_sentinel": {"status": "PASS"}}
        failed = runner._apply_terminal_unknown_coverage(failed_families, [])
        self.assertEqual(failed["status"], "FAIL")
        self.assertEqual(failed_families["P5_12_terminal_holds_and_v1_sentinel"]["status"], "FAIL")

    def test_synthetic_source_filters_all_four_axes_and_exact_native_roots(self):
        now = datetime(2026, 10, 12, 12, 0, tzinfo=UTC)
        authority = ResearchAuthority(
            tenant_id="user:p5-source-filter-regression",
            principal_id="p5-source-filter-regression",
            authorization_epoch=0,
            policy_epoch=0,
            allowed=True,
        )
        objectives = ("dividends_paid", "net_revenue", "total_assets")
        entities = ("SSI", "ABC")
        full_spec = make_source_spec(
            "pure-six-axis", objectives, entities, seed=811, missing_pairs=(),
        )
        warehouse, source = build_source(full_spec, authority.principal_id)
        request = v2_request(objectives, entities, as_of=now.date())
        full = prepare_evidence(request, authority, source, clock=lambda: now)
        roots, expected_missing = expected_source_root_matrix(objectives, entities)
        self.assertEqual(len(roots), 12)
        self.assertEqual(expected_missing, set())
        self.assertEqual({item.obligation_id for item in full.requirements}, roots)
        self.assertEqual(full.missing_obligations, ())
        self.assertEqual(full.source_state, "ready")

        # Each query discriminator matters independently. The returned row is
        # also detached from the warehouse so adapter/source mutations cannot
        # contaminate the synthetic fixtures used by a later requirement.
        matching = warehouse.rows(
            entity="SSI", metric="dividends_paid", period_end=date(2025, 12, 31),
            corpus_id=full_spec.corpus_id,
        )
        self.assertEqual(len(matching), 1)
        matching[0]["source_metadata"]["synthetic_case"] = False
        self.assertTrue(next(row for row in warehouse.data if row["ticker"] == "SSI"
                             and row["metric_key"] == "dividends_paid")["source_metadata"]["synthetic_case"])
        base_filters = {
            "entity": "SSI", "metric": "dividends_paid",
            "period_end": date(2025, 12, 31), "corpus_id": full_spec.corpus_id,
        }
        filters = {
            "entity": {"entity": "NOPE"},
            "metric": {"metric": "not_a_metric"},
            "period_end": {"period_end": date(2025, 12, 30)},
            "corpus_id": {"corpus_id": "other-corpus"},
        }
        for axis, changed in filters.items():
            with self.subTest(axis=axis):
                self.assertEqual(warehouse.rows(**{**base_filters, **changed}), ())

        partial_spec = make_source_spec(
            "pure-exact-partial", ("dividends_paid", "net_revenue"), ("SSI", "ABC"),
            seed=812, missing_pairs=(("ABC", "net_revenue"),),
        )
        partial_warehouse, partial_source = build_source(partial_spec, authority.principal_id)
        partial = prepare_evidence(
            v2_request(partial_spec.objective_ids, partial_spec.entity_ids, as_of=now.date()),
            authority, partial_source, clock=lambda: now,
        )
        partial_roots, partial_missing = expected_source_root_matrix(
            partial_spec.objective_ids, partial_spec.entity_ids, (("ABC", "net_revenue"),),
        )
        self.assertEqual(len(partial_roots), 8)
        self.assertEqual(set(partial.missing_obligations), partial_missing)
        self.assertEqual(partial_missing, {
            "metric:ABC:net_revenue", "excerpt:ABC:net_revenue",
        })
        self.assertEqual(partial.source_state, "partial")
        self.assertTrue(partial_warehouse.data)

        empty_spec = make_source_spec(
            "pure-explicit-empty", ("repayments_of_borrowings",), ("SSI",),
            seed=813, missing_pairs=(("SSI", "repayments_of_borrowings"),),
        )
        empty_warehouse, empty_source = build_source(empty_spec, authority.principal_id)
        empty = prepare_evidence(
            v2_request(empty_spec.objective_ids, empty_spec.entity_ids, as_of=now.date()),
            authority, empty_source, clock=lambda: now,
        )
        empty_roots, empty_missing = expected_source_root_matrix(
            empty_spec.objective_ids, empty_spec.entity_ids,
            (("SSI", "repayments_of_borrowings"),),
        )
        self.assertEqual(empty_warehouse.data, [])
        self.assertEqual(set(empty.missing_obligations), empty_roots)
        self.assertEqual(empty_missing, empty_roots)
        self.assertEqual(empty.source_state, "empty")

    def test_issued_lease_capture_keeps_only_the_actual_non_none_winner(self):
        winning = SimpleNamespace(run_id="run-lease-capture")

        class Repository:
            def __init__(self, results):
                self.results = iter(results)

            def acquire_prepared(self, *args, **kwargs):
                return next(self.results)

        capture = IssuedLeaseCapture("run-lease-capture")
        repository = Repository([None, winning, None])
        capture.install(repository)
        self.assertIsNone(repository.acquire_prepared())
        self.assertIs(repository.acquire_prepared(), winning)
        self.assertIsNone(repository.acquire_prepared())
        self.assertIs(capture.require_winner(), winning)

        empty_capture = IssuedLeaseCapture("run-lease-capture")
        empty_repository = Repository([None])
        empty_capture.install(empty_repository)
        empty_repository.acquire_prepared()
        with self.assertRaisesRegex(AssertionError, "actually issued winning lease"):
            empty_capture.require_winner()

    def test_v1_sentinel_builds_exact_bounded_admission_and_acquires_without_database(self):
        class AdmissionCaptureRepository:
            def __init__(self):
                self.admission = None
                self.acquisition = None
                self.issued_lease = SimpleNamespace(
                    valid_until=datetime(2026, 10, 12, 4, 30, 1, tzinfo=UTC),
                )

            def admit(self, request, plan, actual_authority, *, allowance, pending_limit, now):
                self.admission = {
                    "request": request,
                    "plan": plan,
                    "authority": actual_authority,
                    "allowance": allowance,
                    "pending_limit": pending_limit,
                    "now": now,
                }
                return SimpleNamespace(run_id="captured-v1-sentinel"), False

            def acquire(self, run_id, actual_authority, *, now):
                self.acquisition = {
                    "run_id": run_id,
                    "authority": actual_authority,
                    "now": now,
                }
                return self.issued_lease

        admission_now = datetime(2026, 10, 12, 4, 30, tzinfo=UTC)
        acquire_now = admission_now + timedelta(seconds=1)
        authority = ResearchAuthority(
            tenant_id="user:p5-v1-sentinel-capture",
            principal_id="p5-v1-sentinel-capture",
            authorization_epoch=7,
            policy_epoch=11,
            allowed=True,
        )
        repository = AdmissionCaptureRepository()
        sentinel_image = {"run": {"state": "accepted", "plan_version": 1}}

        with (
            patch(
                "ai_chat.tests_research_prepared_soak.utc_now",
                side_effect=(admission_now, acquire_now),
            ),
            patch(
                "ai_chat.tests_research_prepared_soak.ResearchRepository",
                return_value=repository,
            ),
            patch(
                "ai_chat.tests_research_prepared_soak.v1_state_image",
                return_value=sentinel_image,
            ),
        ):
            result = create_v1_sentinel(authority)

        self.assertIsNotNone(repository.admission)
        self.assertIsNotNone(repository.acquisition)
        admitted = repository.admission
        acquired = repository.acquisition
        request = admitted["request"]
        plan = admitted["plan"]
        self.assertTrue(request.request_id.startswith("p5-v1-"))
        self.assertTrue(request.idempotency_key.startswith("p5-v1-key-"))
        self.assertEqual(request.entity_ids, ("SSI",))
        self.assertEqual(request.as_of, admission_now.date())
        self.assertEqual(plan.request_hash, canonical_request_hash(request))
        self.assertEqual(plan.version, 1)
        self.assertEqual(plan.budget.deadline, admission_now + timedelta(seconds=12))
        self.assertEqual(
            (
                plan.budget.max_tool_calls,
                plan.budget.max_search_calls,
                plan.budget.max_llm_calls,
            ),
            (2, 1, 2),
        )
        self.assertEqual(admitted["allowance"], Decimal(5))
        self.assertEqual(admitted["pending_limit"], 2)
        self.assertIs(admitted["authority"], authority)
        self.assertEqual(admitted["now"], admission_now)
        self.assertEqual(acquired["run_id"], "captured-v1-sentinel")
        self.assertIs(acquired["authority"], authority)
        self.assertEqual(acquired["now"], acquire_now)
        self.assertEqual(result["run_id"], acquired["run_id"])
        self.assertEqual(result["lease_until"], repository.issued_lease.valid_until.isoformat())
        self.assertIs(result["image"], sentinel_image)

    @unittest.skipUnless(os.name == "nt", "the actual process-handle contract is Windows-specific")
    def test_actual_windows_child_handle_probe_is_no_database_and_reaps_both_handles(self):
        supervisor = self.load_supervisor_module()
        if not supervisor.VENV_PYTHON.is_file():
            self.skipTest("the existing isolated Python interpreter is unavailable")
        source_spec_raw = json.dumps(
            {"entity": "ABC", "objective": "net_revenue", "label": "doanh thu thuần"},
            ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        )
        probe_code = (
            "import hashlib,json,os,sys; "
            "spec=sys.argv[1]; "
            "print(json.dumps({'pid':os.getpid(),'source_spec':spec,"
            "'source_spec_sha256':hashlib.sha256(spec.encode('utf-8')).hexdigest()},"
            "ensure_ascii=True),flush=True); "
            "sys.stdin.readline()"
        )
        args = [str(supervisor.VENV_PYTHON), "-c", probe_code, source_spec_raw]
        environment = supervisor._safe_runtime_environment()
        process = supervisor.subprocess.Popen(
            args, cwd=supervisor.ROOT, env=environment,
            stdin=supervisor.subprocess.PIPE, stdout=supervisor.subprocess.PIPE,
            stderr=supervisor.subprocess.PIPE, text=True,
            creationflags=supervisor.NO_WINDOW, close_fds=True,
        )
        interpreter = None
        try:
            line_ready = threading.Event()
            line_result = []

            def read_identity_line():
                try:
                    line_result.append(process.stdout.readline())
                except BaseException as exc:
                    line_result.append(exc)
                finally:
                    line_ready.set()

            reader = threading.Thread(target=read_identity_line, name="p5-no-db-process-probe", daemon=True)
            reader.start()
            self.assertTrue(line_ready.wait(10), "bounded child did not announce its own process ID")
            self.assertTrue(line_result and isinstance(line_result[0], str) and line_result[0].strip())
            announced = json.loads(line_result[0])
            self.assertEqual(set(announced), {"pid", "source_spec", "source_spec_sha256"})
            self.assertIs(type(announced["pid"]), int)
            self.assertEqual(announced["source_spec"], source_spec_raw)
            self.assertEqual(
                announced["source_spec_sha256"],
                hashlib.sha256(source_spec_raw.encode("utf-8")).hexdigest(),
            )
            interpreter = supervisor._open_verified_interpreter_handle(
                process,
                interpreter_pid=announced["pid"],
                expected_args=args,
                ack_at_utc=datetime.now(UTC).isoformat(),
                validate_crash_contract=False,
            )
            self.assertEqual(interpreter.pid, announced["pid"])
            self.assertEqual(interpreter.identity["argv"][1:], args[1:])
            self.assertEqual(interpreter.identity["argv"][-1], source_spec_raw)
            wrong_args = list(args)
            wrong_args[-1] = source_spec_raw.replace("doanh thu thuần", "doanh thu khác")
            with self.assertRaisesRegex(supervisor.SoakError, "command line differs"):
                supervisor._open_verified_interpreter_handle(
                    process,
                    interpreter_pid=announced["pid"],
                    expected_args=wrong_args,
                    ack_at_utc=datetime.now(UTC).isoformat(),
                    validate_crash_contract=False,
                )
            self.assertIsNone(interpreter.poll(), "a wrong expected argv must refuse without killing the owned child")
            interpreter.kill()
            interpreter_exit = interpreter.wait(timeout=10)
            self.assertIs(type(interpreter_exit), int)
            interpreter.close()
            self.assertTrue(interpreter._closed)
            try:
                launcher_exit = process.wait(timeout=10)
            except supervisor.subprocess.TimeoutExpired:
                process.kill()
                launcher_exit = process.wait(timeout=10)
            self.assertIs(type(launcher_exit), int)
            print("P5_NO_DB_OWNED_CHILD_WITNESS=" + json.dumps({
                "launcher_pid": process.pid,
                "launcher_creation_filetime_100ns": supervisor._owned_process_creation_filetime(process),
                "launcher_wait_exit_code": launcher_exit,
                "interpreter_pid": interpreter.pid,
                "interpreter_creation_filetime_100ns": interpreter.creation_filetime,
                "interpreter_parent_pid": interpreter.identity["parent_pid"],
                "interpreter_image_path": interpreter.identity["image_path"],
                "interpreter_argv_sha256": hashlib.sha256(
                    supervisor._json_bytes(interpreter.identity["argv"])
                ).hexdigest(),
                "same_pid_alias": interpreter.pid == process.pid,
                "wrong_argv_refused_without_kill": True,
                "source_spec_sha256_utf8": announced["source_spec_sha256"],
                "source_spec_unicode_round_trip": announced["source_spec"] == source_spec_raw,
                "interpreter_wait_exit_code": interpreter_exit,
                "interpreter_handle_closed": interpreter._closed,
                "launcher_reaped": process.poll() == launcher_exit,
                "paired_processes_reaped": (
                    process.poll() is not None and interpreter._closed and type(interpreter_exit) is int
                ),
                "database_or_service_started": False,
            }, sort_keys=True))
        finally:
            if interpreter is None and process.poll() is None:
                try:
                    process.stdin.write("\n")
                    process.stdin.flush()
                except (BrokenPipeError, OSError):
                    pass
            if interpreter is not None and not interpreter._closed:
                try:
                    if interpreter.poll() is None:
                        interpreter.kill()
                    interpreter.wait(timeout=10)
                    interpreter.close()
                except (OSError, supervisor.subprocess.TimeoutExpired):
                    pass
            if process.poll() is None:
                try:
                    process.wait(timeout=10)
                except supervisor.subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        # A Windows pipe can surface EINVAL after its child
                        # has already closed the inherited endpoint.
                        pass

    def test_runtime_migration_targets_the_installed_research_app_without_database_io(self):
        supervisor = self.load_supervisor_module()
        installed_configs = list(apps.get_app_configs())
        installed_research_config = apps.get_app_config("ai_chat_research")

        self.assertEqual(
            supervisor._installed_research_store_label(installed_configs),
            installed_research_config.label,
        )
        self.assertEqual(
            supervisor._migration_app_labels(installed_configs),
            ("contenttypes", "auth", "sessions", installed_research_config.label),
        )

        migration_code = supervisor._runtime_migration_code()
        # The actual registry-derived selectors tested above are embedded in
        # the child command that calls migrate; this check does not start a
        # service, open a database connection or use a copied app-name list.
        self.assertIn(inspect.getsource(supervisor._installed_research_store_label).strip(), migration_code)
        self.assertIn(inspect.getsource(supervisor._migration_app_labels).strip(), migration_code)
        self.assertIn("_migration_app_labels(apps.get_app_configs())", migration_code)
        self.assertIn("for app_label in migration_app_labels:", migration_code)
        self.assertIn("call_command('migrate', app_label, interactive=False, verbosity=1)", migration_code)
        self.assertNotIn("'research_store')", migration_code)

    def test_early_parent_cleanup_skips_django_import_and_keeps_owned_pg_cleanup(self):
        supervisor = self.load_supervisor_module()
        actions = []
        runner = object.__new__(supervisor.RunSupervisor)
        runner._django_setup_attempted = False
        runner.profile_context = None
        runner.cleanup_errors = []
        runner.first_failure = {
            "family": "runtime_startup",
            "detail": {"error": "migration command failed before parent Django setup"},
        }
        original_failure = json.loads(json.dumps(runner.first_failure))
        runner._runtime_finalization_attempted = False
        runner._runtime_cleanup_result = None
        runner.runtime_effects_suppressed = False
        runner.stop_requested = threading.Event()
        runner.crash_thread = None
        runner.run_dir = Path(tempfile.gettempdir()) / f"p5-early-cleanup-{uuid4().hex}"
        runner._event = lambda _name, _data=None: None
        runner._best_effort_event = lambda _name, _data=None: None
        runner._reap_owned_children = lambda: (actions.append("reap") or {
            "status": "PASS", "owned_count": 0, "reaped_count": 0,
            "safe_to_stop": True, "failures": [],
        })
        runner.stop_and_clean_postgres = lambda: (actions.append("owned_pg_cleanup") or {
            "status": "PASS", "cluster_retained": False,
        })
        attempted_django_db_imports = []
        original_import = builtins.__import__

        def forbid_django_db_import(name, *args, **kwargs):
            if name == "django.db" or name.startswith("django.db."):
                attempted_django_db_imports.append(name)
                raise AssertionError("early cleanup must not initialize Django database wrappers")
            return original_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=forbid_django_db_import):
            cleanup = runner._finalize_owned_runtime()

        self.assertEqual(attempted_django_db_imports, [])
        self.assertEqual(actions, ["reap", "owned_pg_cleanup"])
        self.assertEqual(cleanup["django_close"]["connection_close"], "NOT_REQUIRED")
        self.assertEqual(cleanup["postgres"]["status"], "PASS")
        self.assertEqual(cleanup["status"], "PASS")
        self.assertEqual(runner.first_failure, original_failure)

    @staticmethod
    def valid_p4_postgres_receipt(supervisor):
        counts = {
            "planned": 277,
            "ran": 277,
            "passed": 273,
            "skipped": 4,
            "failures": 0,
            "errors": 0,
            "summary_found": True,
            "status": "PASS",
            "baseline_expected": 208,
            "prepared_v2_expected": 63,
            "native_axes_expected": 6,
            "postgres_skip_markers": 0,
            "redis_skip_markers": 4,
            "process_exit_code": 0,
            "process_timed_out": False,
            "redis_test_status": "NOT_RUN",
            "cleanup_complete": True,
        }
        return {
            "schema_version": supervisor.P4_POSTGRES_SCHEMA,
            "overall_status": "PARTIAL_REDIS_NOT_RUN",
            "postgres_integration_status": "PASS",
            "planned_tests": 277,
            "test_counts": counts,
            "inventory": {
                "schema_version": "r4-native-surface-test-inventory/v1",
                "total": 277,
                "groups": {"baseline": 208, "prepared_v2": 63, "native_axes": 6},
                "redis_status": "NOT_RUN",
                "provider_calls": 0,
                "warehouse_reads": 0,
                "warehouse_writes": 0,
            },
            "postgres": {
                "host": "127.0.0.1",
                "database": "r4_isolated",
                "settings": "config.settings_research_test",
                "knowledge_database_connected": False,
            },
            "redis": {"status": "NOT_RUN", "expected_skip_markers": 4},
            "provider_calls": 0,
            "warehouse_reads": 0,
            "warehouse_writes": 0,
            "cleanup": {
                "postgres_stop_command": "PASS",
                "postgres_port_state": "CLOSED_CONNECTION_REFUSED",
                "postgres_cluster_removed": True,
            },
            "commands": [
                {
                    "label": "r4_native_surface_django",
                    "status": "PASS",
                    "exit_code": 0,
                    "timed_out": False,
                },
                {
                    "label": "postgres_stop",
                    "status": "PASS",
                    "exit_code": 0,
                    "timed_out": False,
                },
            ],
        }

    @staticmethod
    def valid_p4_browser_receipt(supervisor, source_hash):
        return {
            "schema_version": supervisor.P4_BROWSER_SCHEMA,
            "status": "PASS",
            "component": supervisor.P4_BOUND_CARD_PATH,
            "source_sha256": source_hash,
            "generated_page_only": True,
            "app_mount": False,
            "production_vite": False,
            "browser_closed": True,
            "server_closed": True,
            "cleanup_status": "PASS",
            "cleanup_errors": [],
            "external_request_count": 0,
            "outside_requests": [],
            "provider_calls": 0,
            "warehouse_reads": 0,
            "checks": [{"name": "generated card contract", "status": "PASS"}],
        }

    def test_scenario_registry_covers_the_twelve_named_families(self):
        self.assertEqual(len(CASE_FAMILIES), 12)
        self.assertEqual(
            tuple(f"P5_{index:02d}_" for index in range(1, 13)),
            tuple(family[:6] for family in CASE_FAMILIES),
        )

    def test_synthetic_source_spec_round_trips_without_credentials(self):
        spec = make_source_spec("pure", ("dividends_paid",), ("SSI",), seed=19)
        self.assertEqual(SyntheticSourceSpec.from_dict(spec.to_dict()), spec)
        encoded = _canonical_json(spec.to_dict()).lower()
        self.assertNotIn("password", encoded)
        self.assertNotIn("api_key", encoded)
        self.assertNotIn("token", encoded)

    def test_native_call_caps_are_not_expanded_by_harness(self):
        self.assertEqual(MAX_CLIENTS, 64)
        self.assertEqual(MAX_OWNERS, 128)
        self.assertEqual(MAX_PREPARATIONS, 2304)
        self.assertEqual(MAX_LOGICAL_JOBS, 2200)
        self.assertEqual(MAX_UNKNOWN_HOLD_CASES, 32)
        self.assertEqual(MAX_PREPARATIONS_PER_OWNER, 18)
        self.assertEqual(PENDING_LIMIT_PER_OWNER, 2)
        self.assertEqual(DAILY_PREPARATION_LIMIT_PER_OWNER, 20)

    def test_environment_profile_is_explicitly_checked(self):
        with isolated_profile():
            self.assertIs(settings.RESEARCH_SOURCE_ONLY_MODE, True)
            self.assertIs(settings.RESEARCH_ENABLED, False)
            self.assertEqual(settings.RESEARCH_PENDING_LIMIT, 2)
            self.assertEqual(settings.RESEARCH_PREPARATION_DAILY_LIMIT, 20)

    def test_p4_postgres_gate_requires_actual_pg_schema_counts_and_owned_cleanup(self):
        supervisor = self.load_supervisor_module()
        receipt = self.valid_p4_postgres_receipt(supervisor)
        self.assertEqual(supervisor._validate_p4_postgres_receipt(receipt)["status"], "PASS")

        generic_wrapper = {"status": "PASS"}
        with self.assertRaises(supervisor.SoakError):
            supervisor._validate_p4_postgres_receipt(generic_wrapper)

        for mutation in (
            {"test_counts": {"redis_skip_markers": 3}},
            {"test_counts": {"process_exit_code": 1}},
            {"cleanup": {"postgres_cluster_removed": False}},
            {"postgres": {"database": "default"}},
        ):
            changed = json.loads(json.dumps(receipt))
            for key, value in mutation.items():
                if isinstance(value, dict) and isinstance(changed.get(key), dict):
                    changed[key].update(value)
                else:
                    changed[key] = value
            with self.subTest(mutation=mutation), self.assertRaises(supervisor.SoakError):
                supervisor._validate_p4_postgres_receipt(changed)

        failed_process = json.loads(json.dumps(receipt))
        failed_process["commands"][0]["exit_code"] = 1
        failed_process["commands"][0]["status"] = "FAIL"
        with self.assertRaises(supervisor.SoakError):
            supervisor._validate_p4_postgres_receipt(failed_process)

    def test_p4_browser_gate_binds_current_card_and_owned_cleanup(self):
        supervisor = self.load_supervisor_module()
        source_hash = "a" * 64
        bound = {supervisor.P4_BOUND_CARD_PATH: source_hash}
        receipt = self.valid_p4_browser_receipt(supervisor, source_hash)
        self.assertEqual(
            supervisor._validate_p4_browser_receipt(receipt, bound_files=bound)["source_sha256"],
            source_hash,
        )

        for field, value in (
            ("source_sha256", "b" * 64),
            ("external_request_count", 1),
            ("browser_closed", False),
            ("cleanup_status", "FAIL"),
            ("checks", [{"name": "generated card contract", "status": "FAIL"}]),
        ):
            changed = dict(receipt)
            changed[field] = value
            with self.subTest(field=field), self.assertRaises(supervisor.SoakError):
                supervisor._validate_p4_browser_receipt(changed, bound_files=bound)

    def test_owned_postgres_port_probe_treats_only_refusal_as_closed(self):
        supervisor = self.load_supervisor_module()
        with patch("socket.create_connection", side_effect=ConnectionRefusedError(10061, "refused")):
            self.assertEqual(supervisor._strict_port_state(54321), "CLOSED")
        with patch("socket.create_connection", side_effect=TimeoutError("probe timeout")):
            self.assertEqual(supervisor._strict_port_state(54321), "UNKNOWN")
        with patch("socket.create_connection", side_effect=PermissionError("probe denied")):
            self.assertEqual(supervisor._strict_port_state(54321), "UNKNOWN")

    def test_runtime_window_rejects_late_smoke_and_unbounded_full_start(self):
        supervisor = self.load_supervisor_module()
        near_target = supervisor.DEFAULT_TARGET_UTC - timedelta(minutes=2)
        with patch.object(supervisor, "_utc_now", return_value=near_target), self.assertRaises(supervisor.SoakError):
            supervisor._validate_smoke_and_until(SimpleNamespace(smoke_seconds=600, until=None))

        too_early = supervisor.DEFAULT_TARGET_UTC - timedelta(hours=19)
        with patch.object(supervisor, "_utc_now", return_value=too_early), self.assertRaises(supervisor.SoakError):
            supervisor._validate_smoke_and_until(SimpleNamespace(smoke_seconds=None, until=None))

    def test_combined_checkpoint_lineage_is_exactly_thirteen_paths(self):
        supervisor = self.load_supervisor_module()
        root = Path(__file__).resolve().parents[2]
        base = root / "output" / "r4_sustained_20261011_to20261012"
        checkpoints = [
            json.loads((base / "native_surface" / "checkpoint.json").read_text(encoding="utf-8")),
            json.loads((base / "soak_foundation" / "checkpoint.json").read_text(encoding="utf-8")),
            json.loads((base / "native_surface" / "inventory_compatibility" / "checkpoint.json").read_text(encoding="utf-8")),
            json.loads((base / "soak_foundation" / "combined_checkpoint_attempt004.json").read_text(encoding="utf-8")),
        ]
        paths = supervisor._validate_checkpoint_lineage(*checkpoints)
        self.assertEqual(len(paths), 13)
        self.assertEqual(paths, supervisor.EXPECTED_P4_PATHS | supervisor.EXPECTED_P5_PATHS | {
            supervisor.INVENTORY_TRANSFER_PATH,
        })

        with self.assertRaises(supervisor.SoakError):
            changed_compatibility = json.loads(json.dumps(checkpoints[2]))
            changed_compatibility["additional_owned_paths"].append("scripts/unapproved.py")
            supervisor._validate_checkpoint_lineage(
                checkpoints[0], checkpoints[1], changed_compatibility, checkpoints[3],
            )

        with self.assertRaises(supervisor.SoakError):
            changed_combined = json.loads(json.dumps(checkpoints[3]))
            changed_combined["predecessor_checkpoints"][0]["sha256"] = "0" * 64
            supervisor._validate_checkpoint_lineage(
                checkpoints[0], checkpoints[1], checkpoints[2], changed_combined,
            )

    def test_resource_floors_use_available_memory_without_total_ram_threshold(self):
        supervisor = self.load_supervisor_module()
        self.assertEqual(supervisor.STARTUP_MIN_AVAILABLE_BYTES, 1024 ** 3)
        self.assertEqual(supervisor.TIER32_MIN_AVAILABLE_BYTES, 1024 ** 3)
        self.assertEqual(supervisor.TIER64_MIN_AVAILABLE_BYTES, 1536 * 1024 ** 2)
        self.assertEqual(supervisor.STEADY_MIN_AVAILABLE_BYTES, 512 * 1024 ** 2)
        self.assertEqual(supervisor.MAX_PROCESS_WORKING_SET_BYTES, 3 * 1024 ** 3)
        self.assertEqual(supervisor.MAX_OUTPUT_BYTES, 1024 ** 3)
        self.assertFalse(hasattr(supervisor, "MIN_HOST_RAM_BYTES"))
        self.assertTrue(supervisor._available_memory_meets({"status": "PASS", "available_bytes": 1536 * 1024 ** 2}, supervisor._required_available_for_burst_tier(64)))
        self.assertFalse(supervisor._available_memory_meets({"status": "PASS", "available_bytes": 1536 * 1024 ** 2 - 1}, supervisor._required_available_for_burst_tier(64)))
        self.assertFalse(supervisor._available_memory_meets({"status": "UNKNOWN", "available_bytes": 8 * 1024 ** 3}, supervisor.STARTUP_MIN_AVAILABLE_BYTES))

    def test_dispatch_loss_callback_follows_fsynced_model_entry(self):
        with tempfile.TemporaryDirectory(
            prefix="r4_p5_entry_boundary_",
            dir=Path(__file__).resolve().parents[2],
        ) as temporary:
            journal = Path(temporary) / "invocations.jsonl"
            observed = []

            def pause_after_entry(extra):
                self.assertEqual(invocation_count(journal, "pure-boundary"), 1)
                self.assertEqual(extra["model_entry_count"], 1)
                observed.append(extra)

            double = JournaledSelectionDouble(
                journal_path=journal,
                run_id="pure-boundary",
                pause_after_model_entry=pause_after_entry,
            )
            selected, usage = double.finalize(
                SimpleNamespace(evidence=[]),
                request=None,
                plan=SimpleNamespace(plan_id="pure-plan"),
            )
            self.assertEqual(selected, ())
            self.assertEqual(usage.llm_calls, 1)
            self.assertEqual(len(observed), 1)
            self.assertEqual(invocation_count(journal, "pure-boundary"), 1)

    def test_sol_review_payload_binds_all_current_paths_and_checkpoint_ancestors(self):
        supervisor = self.load_supervisor_module()
        bound_files = {
            path: f"{index:064x}"
            for index, path in enumerate(sorted(
                supervisor.EXPECTED_P4_PATHS | supervisor.EXPECTED_P5_PATHS | {
                    supervisor.INVENTORY_TRANSFER_PATH,
                },
            ), start=1)
        }
        checkpoint_bindings = {
            "p4_checkpoint": supervisor.P4_CHECKPOINT_REF,
            "p5_checkpoint": supervisor.P5_CHECKPOINT_REF,
            "compatibility_checkpoint": supervisor.COMPATIBILITY_CHECKPOINT_REF,
            "combined_checkpoint": supervisor.COMBINED_CHECKPOINT_REF,
        }
        receipt = {
            "status": "READY_FOR_RUNTIME",
            "reviewer": "independent-sol-a",
            "bound_files_sha256": bound_files,
            "checkpoint_bindings": checkpoint_bindings,
        }
        self.assertEqual(
            supervisor._validate_sol_review_payload(
                receipt, current_hashes=bound_files, checkpoint_bindings=checkpoint_bindings,
            ),
            "independent-sol-a",
        )
        self.assertEqual(supervisor._sol_reviewer_role(receipt, "independent-sol-a"), "independent")
        self.assertEqual(
            supervisor._sol_reviewer_role({"reviewer_role": "architecture"}, "sol-architecture-a"),
            "architecture",
        )
        with self.assertRaises(supervisor.SoakError):
            supervisor._sol_reviewer_role({"reviewer": "unclassified-sol"}, "unclassified-sol")

        changed = json.loads(json.dumps(receipt))
        changed["bound_files_sha256"].pop(next(iter(changed["bound_files_sha256"])))
        with self.assertRaises(supervisor.SoakError):
            supervisor._validate_sol_review_payload(
                changed, current_hashes=bound_files, checkpoint_bindings=checkpoint_bindings,
            )

        changed = json.loads(json.dumps(receipt))
        changed["checkpoint_bindings"]["compatibility_checkpoint"]["sha256"] = "0" * 64
        with self.assertRaises(supervisor.SoakError):
            supervisor._validate_sol_review_payload(
                changed, current_hashes=bound_files, checkpoint_bindings=checkpoint_bindings,
            )

    def test_native_guard_record_and_verification_bind_all_thirteen_postimages(self):
        supervisor = self.load_supervisor_module()
        expected_paths = (
            supervisor.EXPECTED_P4_PATHS | supervisor.EXPECTED_P5_PATHS | {
                supervisor.INVENTORY_TRANSFER_PATH,
            }
        )
        bound_files = {
            path: f"{index:064x}"
            for index, path in enumerate(sorted(expected_paths), start=1)
        }
        ownership = {"p5_owner": sorted(expected_paths)}
        record = {
            "schema_version": "r4-foundation-postimage-report/v2",
            "manifest_path": supervisor.COMBINED_CHECKPOINT_REF["path"],
            "manifest_sha256": supervisor.COMBINED_CHECKPOINT_REF["sha256"],
            "guard_status_at_record": "CLEAN",
            "ownership": ownership,
            "authorized_owned_overlap": {},
            "protected_postimages": {"scripts/another-protected-file.py": "a" * 64},
            "owned_postimages": {
                path: {"before": None, "postimage": digest}
                for path, digest in bound_files.items()
            },
        }
        extracted = supervisor._native_guard_postimage_hashes(
            record,
            expected_paths=expected_paths,
            combined_checkpoint_ref=supervisor.COMBINED_CHECKPOINT_REF,
            combined_ownership=ownership,
        )
        self.assertEqual(extracted, bound_files)

        malformed = json.loads(json.dumps(record))
        malformed["owned_postimages"].pop(next(iter(expected_paths)))
        with self.assertRaises(supervisor.SoakError):
            supervisor._native_guard_postimage_hashes(
                malformed,
                expected_paths=expected_paths,
                combined_checkpoint_ref=supervisor.COMBINED_CHECKPOINT_REF,
                combined_ownership=ownership,
            )

        verification = {
            "schema_version": "r4-foundation-postimage-report/v2",
            "comparison_status": "CLEAN",
            "owned_postimage_status": {path: "MATCH" for path in expected_paths},
            "authorized_owned_overlap": {},
            "protected_status": {
                "scripts/another-protected-file.py": {"baseline": "MATCH", "postimage": "MATCH"},
            },
            "protected_diff_from_baseline": [],
            "protected_diff_since_record": [],
            "secret_or_database_content_printed": False,
            "rollback_available": False,
        }
        supervisor._assert_native_guard_verification(
            verification, expected_paths=expected_paths, guard_record=record,
        )

        root = Path(supervisor.ROOT)

        def referenced_json(entry, *, label):
            if label == "current combined guard":
                return root / "guard.json", record
            self.assertEqual(label, "current combined guard verification")
            return root / "verify.json", verification

        with patch.object(supervisor, "_referenced_json", side_effect=referenced_json), patch.object(
            supervisor,
            "_load_foundation_guard_helper",
            return_value=SimpleNamespace(verify=lambda *_args: verification),
        ):
            result = supervisor._verify_combined_guard(
                {
                    "status": "CLEAN",
                    "path": "output/guard.json",
                    "sha256": "c" * 64,
                    "bound_files_sha256": bound_files,
                    "verification": {"path": "output/verify.json", "sha256": "d" * 64},
                },
                expected_paths=expected_paths,
                current_hashes=bound_files,
                combined_checkpoint={"ownership": ownership},
            )
        self.assertEqual(result["path"], "guard.json")
        self.assertEqual(result["verification"]["path"], "verify.json")

        with self.assertRaises(supervisor.SoakError):
            supervisor._verify_combined_guard(
                {
                    "status": "CLEAN", "path": "output/guard.json", "sha256": "c" * 64,
                    "verification": {"path": "output/verify.json", "sha256": "d" * 64},
                },
                expected_paths=expected_paths,
                current_hashes=bound_files,
                combined_checkpoint={"ownership": ownership},
            )

        changed = json.loads(json.dumps(verification))
        changed["owned_postimage_status"][next(iter(expected_paths))] = "CHANGED"
        with self.assertRaises(supervisor.SoakError):
            supervisor._assert_native_guard_verification(
                changed, expected_paths=expected_paths, guard_record=record,
            )

        changed = json.loads(json.dumps(verification))
        changed["protected_diff_since_record"] = ["scripts/another-protected-file.py"]
        with self.assertRaises(supervisor.SoakError):
            supervisor._assert_native_guard_verification(
                changed, expected_paths=expected_paths, guard_record=record,
            )

    def test_boundary_receipt_hash_is_canonical_and_newline_independent(self):
        supervisor = self.load_supervisor_module()
        value = {"output": {"label": "Công ty", "rows": [1, {"ok": True}]}, "usage": {"llm_calls": 1}}
        supervisor_hash = supervisor._semantic_value_sha256(value)
        recovered_hash = _sha256(value)
        file_hash = hashlib.sha256(supervisor._json_bytes(value)).hexdigest()
        self.assertEqual(supervisor_hash, recovered_hash)
        self.assertNotEqual(supervisor_hash, file_hash)
        changed = json.loads(json.dumps(value, ensure_ascii=False))
        changed["output"]["rows"][1]["ok"] = False
        self.assertNotEqual(supervisor._semantic_value_sha256(changed), recovered_hash)

    def test_unknown_retry_allows_only_one_deadline_bounded_acquire_transition(self):
        supervisor = self.load_supervisor_module()
        started = datetime(2026, 10, 11, 19, 0, tzinfo=UTC)
        finished = started + timedelta(seconds=1)
        deadline = started + timedelta(minutes=20)
        before = {
            "preparation": {"id": "prep-1", "content_hash": "a" * 64},
            "run": {
                "id": "run-1", "owner_id": 1, "state": "queued", "request_hash": "b" * 64,
                "request_payload_hash": "payload-hash-a", "plan_payload_hash": "c" * 64,
                "plan_version": "native-v2-test", "answer_state": "pending",
                "deadline": deadline.isoformat(),
                "lease_epoch": 4, "lease_until": None, "lease_authorization_epoch": 0,
                "lease_policy_epoch": 0, "cancellation_epoch": 0, "recovery_count": 1,
                "event_sequence": 3, "attempt_set_closed": False, "usage": {"llm_calls": 1},
            },
            "plan": {"binding_hash": "d" * 64, "budget": {"max_llm_calls": 2}},
            "reservation": {"id": "reserve-1", "amount": "2.00"},
            "attempts": [
                {"id": "load-1", "step_id": "load-prepared", "ordinal": 1, "allowance": "1.00",
                 "allocated_usage": {"tool_calls": 0}, "actual_cost": "0", "actual_usage": {"tool_calls": 0},
                 "provider_receipt_hash": "e" * 64, "output_hash": "f" * 64, "usage_rows": 1,
                 "cost_outcome": "confirmed", "state": "confirmed", "lease_epoch": 1},
                {"id": "final-1", "step_id": "finalize", "ordinal": 1, "allowance": "1.00",
                 "allocated_usage": {"llm_calls": 1}, "actual_cost": None, "actual_usage": None,
                 "provider_receipt_hash": None, "output_hash": None, "usage_rows": 0,
                 "cost_outcome": "unknown", "state": "abandoned", "lease_epoch": 1},
            ],
            "checkpoints": [{"sequence": 1, "output_hash": "1" * 64}],
            "outbox": [[1, 0, None]],
            "events": [
                {"sequence": 1, "event_type": "accepted", "payload": {"state": "accepted"}},
                {"sequence": 2, "event_type": "queued", "payload": {"state": "queued"}},
                {"sequence": 3, "event_type": "recovery", "payload": {"state": "queued", "reason_code": "worker_lost"}},
            ],
            "artifact": None, "settlement": None, "finalizer_invocations": 1,
            "reconciliation": None, "reconciliation_error": None,
        }
        after = json.loads(json.dumps(before))
        after["run"].update({
            "state": "running", "lease_epoch": 5,
            "lease_until": (started + timedelta(seconds=120)).isoformat(),
            "lease_authorization_epoch": 7, "lease_policy_epoch": 9, "event_sequence": 4,
        })
        after["events"].append({"sequence": 4, "event_type": "running", "payload": {"state": "running"}})
        hold_before = {
            "run_state": "queued", "attempt": {"id": "final-1", "state": "abandoned", "cost_outcome": "unknown"},
            "pending_hold": "1.00", "refundable_amount": None, "settlement_ready": False,
            "settlements": 0, "artifacts": 0, "finalizer_invocations": 1,
        }
        hold_after = {**hold_before, "run_state": "running"}
        authority = SimpleNamespace(authorization_epoch=7, policy_epoch=9)
        result = supervisor.RunSupervisor._assert_unknown_retry_acquire(
            before, after, hold_before=hold_before, hold_after=hold_after,
            retry_started_utc=started, retry_finished_utc=finished, authority=authority,
        )
        self.assertTrue(result["positive_unsettled_hold_preserved"])
        self.assertEqual(result["model_entry_count_before_and_after"], 1)

        clamped_before = json.loads(json.dumps(before))
        clamped_after = json.loads(json.dumps(after))
        clamped_deadline = started + timedelta(seconds=90)
        clamped_before["run"]["deadline"] = clamped_deadline.isoformat()
        clamped_after["run"].update({
            "deadline": clamped_deadline.isoformat(),
            "lease_until": clamped_deadline.isoformat(),
        })
        clamped_result = supervisor.RunSupervisor._assert_unknown_retry_acquire(
            clamped_before, clamped_after, hold_before=hold_before, hold_after=hold_after,
            retry_started_utc=started, retry_finished_utc=finished, authority=authority,
        )
        self.assertEqual(clamped_result["lease_until_utc"], clamped_deadline.isoformat())

        mutations = (
            lambda value: value["attempts"][1]["allocated_usage"].update({"llm_calls": 2}),
            lambda value: value["run"].update({"lease_until": (started + timedelta(seconds=119)).isoformat()}),
            lambda value: value["run"].update({"lease_until": (started + timedelta(seconds=122)).isoformat()}),
            lambda value: value["run"].update({"lease_until": (deadline + timedelta(seconds=1)).isoformat()}),
            lambda value: value["run"].update({"request_payload_hash": "mutated-payload-hash"}),
            lambda value: value["run"].update({"plan_version": "mutated-plan-version"}),
            lambda value: value["run"].update({"answer_state": "mutated-answer-state"}),
            lambda value: value["events"].append({"sequence": 5, "event_type": "completed", "payload": {"state": "completed"}}),
            lambda value: value.update({"finalizer_invocations": 2}),
        )
        for mutate in mutations:
            changed = json.loads(json.dumps(after))
            mutate(changed)
            with self.subTest(mutation=mutate), self.assertRaises(AssertionError):
                supervisor.RunSupervisor._assert_unknown_retry_acquire(
                    before, changed, hold_before=hold_before, hold_after=hold_after,
                    retry_started_utc=started, retry_finished_utc=finished, authority=authority,
                )

    def test_fail_but_exact_child_reaped_still_attempts_owned_cluster_cleanup(self):
        supervisor = self.load_supervisor_module()

        class ChildProcess:
            pid = 424242

            def __init__(self):
                self.returncode = None
                self.kill_called = False
                self.wait_called = False

            def poll(self):
                return self.returncode

            def kill(self):
                self.kill_called = True

            def wait(self, timeout=None):
                self.wait_called = True
                self.returncode = -9
                return self.returncode

        child = ChildProcess()
        interpreter = ChildProcess()
        interpreter.identity = {
            "pid": child.pid,
            "parent_pid": 1,
            "creation_filetime_100ns": "owned-filetime",
            "image_path": str(supervisor.VENV_PYTHON),
            "argv": [str(supervisor.VENV_PYTHON), "owned-crash-child"],
        }
        interpreter.creation_filetime = "owned-filetime"
        interpreter._closed = False

        def close_interpreter():
            interpreter._closed = True

        interpreter.close = close_interpreter
        actions = []
        runner = object.__new__(supervisor.RunSupervisor)
        runner.owned_child_lock = threading.RLock()
        runner.owned_children = [{
            "pid": child.pid, "windows_creation_filetime_100ns": "owned-filetime",
            "launcher_pid": child.pid, "launcher_reaped": False, "exit_code": None,
            "interpreter_pid": child.pid, "interpreter_creation_filetime_100ns": "owned-filetime",
            "interpreter_parent_pid": 1, "interpreter_image_path": str(supervisor.VENV_PYTHON),
            "interpreter_argv_sha256": hashlib.sha256(supervisor._json_bytes(interpreter.identity["argv"])).hexdigest(),
            "interpreter_identity_status": "BOUND", "interpreter_reaped": False,
            "interpreter_handle_closed": False, "same_pid_alias": True,
        }]
        runner.owned_child_handles = [child]
        runner.owned_interpreter_handles = [interpreter]
        runner.cleanup_errors = []
        runner.runtime_effects_suppressed = False
        runner.first_failure = {
            "family": "scenario_exception", "detail": {"error": "boundary child survived its deadline"},
        }
        original_failure = json.loads(json.dumps(runner.first_failure))
        runner._runtime_finalization_attempted = False
        runner._runtime_cleanup_result = None
        runner.stop_requested = threading.Event()
        worker = threading.Thread(target=lambda: None)
        worker.start()
        worker.join(timeout=1)
        runner.crash_thread = worker
        runner.run_dir = Path(tempfile.gettempdir()) / f"p5-child-cleanup-{uuid4().hex}"
        runner._event = lambda _name, _data=None: None
        runner.close_django = lambda: (actions.append("django_close") or {"status": "PASS", "failures": []})
        runner.stop_and_clean_postgres = lambda: (actions.append("contained_postgres_cleanup") or {
            "status": "PASS", "cluster_retained": False,
        })

        with (patch.object(supervisor, "_owned_process_creation_filetime", return_value="owned-filetime"),
              patch.object(supervisor, "_verify_bound_interpreter_identity", return_value=(True, ""))):
            cleanup = runner._finalize_owned_runtime()

        self.assertTrue(child.kill_called)
        self.assertTrue(child.wait_called)
        self.assertTrue(interpreter.kill_called, cleanup)
        self.assertTrue(interpreter.wait_called)
        self.assertTrue(interpreter._closed)
        self.assertEqual(cleanup["owned_child_reap"]["status"], "FAIL")
        self.assertTrue(cleanup["owned_child_reap"]["safe_to_stop"])
        self.assertEqual(actions, ["django_close", "contained_postgres_cleanup"])
        self.assertEqual(cleanup["postgres"]["status"], "PASS")
        self.assertEqual(cleanup["status"], "FAIL")
        self.assertEqual(runner.first_failure, original_failure)

    def test_unknown_or_missing_owned_child_identity_retains_cluster(self):
        supervisor = self.load_supervisor_module()

        class FakeProcess:
            def __init__(self, pid, creation, *, returncode=None, unknown=False):
                self.pid = pid
                self.creation_filetime = creation
                self.returncode = returncode
                self.unknown = unknown
                self.kill_called = False
                self.wait_called = False

            def poll(self):
                if self.unknown:
                    raise PermissionError("injected exact-handle liveness uncertainty")
                return self.returncode

            def kill(self):
                self.kill_called = True

            def wait(self, timeout=None):
                self.wait_called = True
                self.returncode = -9
                return self.returncode

        class FakeInterpreter(FakeProcess):
            def __init__(self, pid, creation, parent_pid, *, returncode=None, unknown=False):
                super().__init__(pid, creation, returncode=returncode, unknown=unknown)
                self.creation_filetime = creation
                self.identity = {
                    "pid": pid, "parent_pid": parent_pid,
                    "creation_filetime_100ns": creation,
                    "image_path": str(supervisor.VENV_PYTHON),
                    "argv": [str(supervisor.VENV_PYTHON), "owned-crash-child", "--nonce", "probe"],
                }
                self._closed = False

            def close(self):
                self._closed = True

        class RetainedPgdata:
            @staticmethod
            def exists():
                return True

        class RetainedRunDirectory:
            def __truediv__(self, child):
                if child != "pgdata":
                    raise AssertionError("finalizer checked an unexpected path")
                return RetainedPgdata()

        def make_runner(records, launchers, interpreters, run_dir):
            actions = []
            runner = object.__new__(supervisor.RunSupervisor)
            runner.owned_child_lock = threading.RLock()
            runner.owned_children = records
            runner.owned_child_handles = launchers
            runner.owned_interpreter_handles = interpreters
            runner.cleanup_errors = []
            runner.runtime_effects_suppressed = False
            runner.first_failure = {"family": "scenario_exception", "detail": {"error": "original"}}
            runner._runtime_finalization_attempted = False
            runner._runtime_cleanup_result = None
            runner.stop_requested = threading.Event()
            runner.crash_thread = None
            runner.run_dir = run_dir
            runner._event = lambda _name, _data=None: None
            runner.close_django = lambda: (actions.append("django_close") or {"status": "PASS", "failures": []})
            runner.stop_and_clean_postgres = lambda: (actions.append("unsafe_postgres_cleanup") or {
                "status": "PASS", "cluster_retained": False,
            })
            return runner, actions

        launcher = FakeProcess(313131, "0000000000000010", returncode=0)
        unknown_interpreter = FakeInterpreter(
            313132, "0000000000000011", launcher.pid, unknown=True,
        )
        unknown_record = self._fake_owned_process_record(supervisor, launcher, unknown_interpreter)
        unknown_runner, unknown_actions = make_runner(
            [unknown_record], [launcher], [unknown_interpreter], RetainedRunDirectory(),
        )
        with (patch.object(supervisor, "_owned_process_creation_filetime", side_effect=lambda item: item.creation_filetime),
              patch.object(supervisor, "_verify_bound_interpreter_identity", return_value=(True, ""))):
            unknown_cleanup = unknown_runner._finalize_owned_runtime()
        self.assertFalse(unknown_cleanup["owned_child_reap"]["safe_to_stop"])
        self.assertEqual(unknown_actions, ["django_close"])
        self.assertEqual(unknown_cleanup["postgres"]["status"], "FAIL")
        self.assertTrue(unknown_cleanup["postgres"]["cluster_retained"])
        self.assertFalse(unknown_interpreter.kill_called)

        # The launcher is already dead, but a live split interpreter whose
        # ancestry cannot be revalidated must still block PG shutdown.
        dead_launcher = FakeProcess(323232, "0000000000000020", returncode=0)
        live_interpreter = FakeInterpreter(
            323233, "0000000000000021", dead_launcher.pid,
        )
        live_record = self._fake_owned_process_record(supervisor, dead_launcher, live_interpreter)
        live_runner, live_actions = make_runner(
            [live_record], [dead_launcher], [live_interpreter], RetainedRunDirectory(),
        )
        with (patch.object(supervisor, "_owned_process_creation_filetime", side_effect=lambda item: item.creation_filetime),
              patch.object(supervisor, "_verify_bound_interpreter_identity", return_value=(False, "parent proof lost"))):
            live_cleanup = live_runner._finalize_owned_runtime()
        self.assertFalse(live_cleanup["owned_child_reap"]["safe_to_stop"])
        self.assertEqual(live_actions, ["django_close"])
        self.assertTrue(live_cleanup["postgres"]["cluster_retained"])
        self.assertFalse(live_interpreter.kill_called)

        missing_launcher = FakeProcess(414141, "0000000000000030", returncode=0)
        missing_record = {
            "pid": missing_launcher.pid, "launcher_pid": missing_launcher.pid,
            "windows_creation_filetime_100ns": missing_launcher.creation_filetime,
            "reaped": False, "exit_code": None,
        }
        missing_runner, missing_actions = make_runner(
            [missing_record], [missing_launcher], [None], RetainedRunDirectory(),
        )
        with patch.object(supervisor, "_owned_process_creation_filetime", side_effect=lambda item: item.creation_filetime):
            missing_cleanup = missing_runner._finalize_owned_runtime()
        self.assertFalse(missing_cleanup["owned_child_reap"]["safe_to_stop"])
        self.assertEqual(missing_actions, ["django_close"])
        self.assertEqual(missing_cleanup["postgres"]["status"], "FAIL")
        self.assertTrue(missing_cleanup["postgres"]["cluster_retained"])

        # A closed interpreter handle is not terminal proof by itself. The
        # exact wait result and close flag must already be copied to the
        # ownership row before cleanup can stop PostgreSQL.
        closed_launcher = FakeProcess(424242, "0000000000000040", returncode=0)
        closed_interpreter = FakeInterpreter(
            424243, "0000000000000041", closed_launcher.pid, returncode=-9,
        )
        closed_interpreter._closed = True
        closed_record = self._fake_owned_process_record(
            supervisor, closed_launcher, closed_interpreter,
        )
        closed_runner, closed_actions = make_runner(
            [closed_record], [closed_launcher], [closed_interpreter], RetainedRunDirectory(),
        )
        with (patch.object(supervisor, "_owned_process_creation_filetime", side_effect=lambda item: item.creation_filetime),
              patch.object(supervisor, "_verify_bound_interpreter_identity", return_value=(True, ""))):
            closed_cleanup = closed_runner._finalize_owned_runtime()
        self.assertFalse(closed_cleanup["owned_child_reap"]["safe_to_stop"])
        self.assertEqual(closed_actions, ["django_close"])
        self.assertEqual(closed_cleanup["postgres"]["status"], "FAIL")
        self.assertTrue(closed_cleanup["postgres"]["cluster_retained"])
        self.assertFalse(closed_interpreter.kill_called)

    def test_successful_popen_metadata_failure_remains_uncertain_and_retains_cluster(self):
        supervisor = self.load_supervisor_module()

        class Launcher:
            pid = 525252

            def __init__(self):
                self.returncode = None
                self.kill_called = False
                self.wait_called = False

            def poll(self):
                return self.returncode

            def kill(self):
                self.kill_called = True

            def wait(self, timeout=None):
                self.wait_called = True
                self.returncode = -9
                return self.returncode

        class RetainedPgdata:
            @staticmethod
            def exists():
                return True

        class RetainedRunDirectory:
            def __truediv__(self, child):
                if child != "pgdata":
                    raise AssertionError("finalizer checked an unexpected path")
                return RetainedPgdata()

        launcher = Launcher()
        runner = object.__new__(supervisor.RunSupervisor)
        runner.owned_child_lock = threading.RLock()
        runner.control_lock = threading.RLock()
        runner.owned_children = []
        runner.owned_child_handles = []
        runner.owned_interpreter_handles = []
        runner.owned_spawn_uncertainties = {}
        child_id = str(uuid4())
        owned = {
            "pid": None, "launcher_pid": None,
            "windows_creation_filetime_100ns": None,
            "child_id": child_id, "run_id": "run-p5-metadata-failure",
            "phase": "after_dispatch", "nonce": str(uuid4()),
            "script_sha256": "a" * 64, "source_spec_sha256": "b" * 64,
            "started_utc": datetime.now(UTC).isoformat(),
            "child_dir": f"children/{child_id}", "log_path": f"children/{child_id}/child.log",
            "ack_path": f"children/{child_id}/ack.json", "reaped": False,
            "launcher_reaped": False, "interpreter_reaped": False,
            "interpreter_identity_status": "PENDING_ACK",
            "spawn_accounting_status": "PENDING_SPAWN",
        }
        spawn_state = {}
        original_failure = {
            "family": "scenario_exception",
            "detail": {"error_type": "OSError", "error": "injected creation metadata failure"},
        }
        runner.cleanup_errors = []
        runner.runtime_effects_suppressed = False
        runner.first_failure = deepcopy(original_failure)
        runner._runtime_finalization_attempted = False
        runner._runtime_cleanup_result = None
        runner.stop_requested = threading.Event()
        runner.crash_thread = None
        runner._event = lambda _name, _data=None: None
        actions = []
        runner.close_django = lambda: (actions.append("django_close") or {"status": "PASS", "failures": []})
        runner.stop_and_clean_postgres = lambda: (actions.append("postgres_stop") or {
            "status": "PASS", "cluster_retained": False,
        })
        runner.run_dir = RetainedRunDirectory()

        with (patch.object(supervisor.subprocess, "Popen", return_value=launcher),
              patch.object(supervisor, "_owned_process_creation_filetime",
                           side_effect=OSError("injected creation metadata failure"))):
            with self.assertRaisesRegex(OSError, "injected creation metadata failure"):
                runner._spawn_registered_launcher(
                    ["owned-child"], cwd=Path("."), env={}, stdout=None,
                    owned=owned, spawn_state=spawn_state,
                )

            # The exact successful Popen and prebuilt row are visible even
            # though the first fallible identity lookup failed.
            self.assertIs(spawn_state["process"], launcher)
            self.assertEqual(runner.owned_children, [owned])
            self.assertEqual(runner.owned_child_handles, [launcher])
            self.assertEqual(runner.owned_interpreter_handles, [None])
            self.assertIs(runner.owned_spawn_uncertainties[child_id]["process"], launcher)
            self.assertEqual(runner.owned_spawn_uncertainties[child_id]["status"], "SPAWNED_UNBOUND")

            pair_result = runner._terminate_owned_pair(
                launcher, owned, None, expected_kill=False,
            )
            self.assertFalse(pair_result["reaped"])
            self.assertTrue(pair_result["errors"])
            # Even a terminal launcher does not erase the unbound
            # interpreter uncertainty left by the successful Popen.
            launcher.returncode = 0
            cleanup = runner._finalize_owned_runtime()

        self.assertFalse(cleanup["owned_child_reap"]["safe_to_stop"])
        self.assertEqual(cleanup["owned_child_reap"]["launcher_reaped_count"], 1)
        self.assertEqual(cleanup["owned_child_reap"]["pending_spawn_uncertainties"], [child_id])
        self.assertEqual(actions, ["django_close"])
        self.assertEqual(cleanup["postgres"]["status"], "FAIL")
        self.assertTrue(cleanup["postgres"]["cluster_retained"])
        self.assertEqual(runner.first_failure, original_failure)
        self.assertFalse(launcher.kill_called)

    def test_progress_and_resource_sampling_during_interpreter_closed_launcher_pending(self):
        supervisor = self.load_supervisor_module()

        class Launcher:
            pid = 626262

            def __init__(self):
                self.returncode = None
                self.kill_called = False
                self.wait_entered = threading.Event()
                self.release_wait = threading.Event()

            def poll(self):
                return self.returncode

            def kill(self):
                self.kill_called = True

            def wait(self, timeout=None):
                self.wait_entered.set()
                if not self.release_wait.wait(timeout=5):
                    raise supervisor.subprocess.TimeoutExpired("owned-launcher", timeout)
                self.returncode = -9
                return self.returncode

        class Interpreter:
            pid = 626263
            creation_filetime = "0000000000000061"

            def __init__(self, parent_pid):
                self.returncode = None
                self._closed = False
                self.poll_calls = 0
                self.kill_called = False
                self.identity = {
                    "pid": self.pid, "parent_pid": parent_pid,
                    "creation_filetime_100ns": self.creation_filetime,
                    "image_path": str(supervisor.VENV_PYTHON),
                    "argv": [str(supervisor.VENV_PYTHON), "owned-crash-child", "--nonce", "interleave"],
                }

            def poll(self):
                if self._closed:
                    raise AssertionError("closed interpreter handle was polled")
                self.poll_calls += 1
                return self.returncode

            def kill(self):
                self.kill_called = True
                self.returncode = -9

            def wait(self, timeout=None):
                return self.returncode

            def close(self):
                self._closed = True

        launcher = Launcher()
        interpreter = Interpreter(launcher.pid)
        owned = {
            "pid": launcher.pid, "launcher_pid": launcher.pid,
            "windows_creation_filetime_100ns": "0000000000000060",
            "child_id": "interleave-pair", "run_id": "run-p5-interleave",
            "phase": "after_dispatch", "nonce": "interleave",
            "reaped": False, "launcher_reaped": False, "interpreter_reaped": False,
            "interpreter_identity_status": "BOUND",
            "interpreter_pid": interpreter.pid,
            "interpreter_creation_filetime_100ns": interpreter.creation_filetime,
        }
        runner = object.__new__(supervisor.RunSupervisor)
        runner.owned_child_lock = threading.RLock()
        runner.control_lock = threading.RLock()
        runner.owned_children = [owned]
        runner.owned_child_handles = [launcher]
        runner.owned_interpreter_handles = [interpreter]
        runner.owned_spawn_uncertainties = {}
        runner.run_id = "run-p5-interleave"
        runner.run_dir = Path(tempfile.gettempdir())
        runner.progress_path = runner.run_dir / "unused-p5-progress.json"
        runner.actual_started_utc = datetime.now(UTC)
        runner.started_monotonic = time.monotonic()
        runner.target = runner.actual_started_utc + timedelta(minutes=10)
        runner.current_phase = "interpreter_closed_launcher_pending"
        runner.case_totals = {"PASS": 0, "FAIL": 0, "NOT_RUN": 0}
        runner.families = {}
        runner.first_failure = None
        runner.resource_cap_latched = False
        runner.resource_cap_events = []
        runner.post_cap_log_baseline_bytes = None
        runner.log_growth_limit_reached = False
        runner.log_growth_suppressed_count = 0
        runner.log_growth_suppressed_cases = []
        runner.long_age_cases = []
        runner.unknown_hold_ids = []
        runner.last_audit_utc = None
        runner.next_deadlines = []
        runner.observed_pg_backend_pids = set()
        runner.postgres_started = False
        runner._resource_cap_signatures = set()
        runner._resource_cap_failure_recorded = False
        runner._event = lambda _name, _data=None: None
        runner._postgres_activity_snapshot = lambda: {"status": "NOT_RUN"}
        captured_progress = []
        results = []
        errors = []
        snapshot_sizes = {id(launcher): 8192}

        def process_working_set(process):
            if process is None:
                return 4096
            if id(process) == id(interpreter):
                raise AssertionError("closed interpreter should not be measured")
            return snapshot_sizes.get(id(process), 8192)

        def terminate_pair():
            try:
                results.append(runner._terminate_owned_pair(
                    launcher, owned, interpreter, expected_kill=True,
                ))
            except BaseException as exc:
                errors.append(exc)

        thread = threading.Thread(target=terminate_pair)
        memory = {"status": "PASS", "available_bytes": 8 * 1024**3}
        with (patch.object(supervisor, "_verify_bound_interpreter_identity", return_value=(True, "")),
              patch.object(supervisor, "_owned_process_creation_filetime", return_value=owned["windows_creation_filetime_100ns"]),
              patch.object(supervisor, "_global_memory", return_value=memory),
              patch.object(supervisor, "_process_working_set", side_effect=process_working_set),
              patch.object(supervisor, "_directory_bytes", return_value=0),
              patch.object(supervisor, "_atomic_progress", side_effect=lambda _path, value: captured_progress.append(value))):
            thread.start()
            self.assertTrue(launcher.wait_entered.wait(timeout=3), "launcher wait did not reach the paired interval")
            self.assertTrue(interpreter._closed)
            self.assertTrue(owned["interpreter_reaped"])
            self.assertTrue(owned["interpreter_handle_closed"])
            self.assertEqual(owned["interpreter_exit_code"], -9)
            self.assertFalse(owned["reaped"])
            poll_calls_after_close = interpreter.poll_calls

            runner.update_progress()
            progress_row = captured_progress[-1]["resources"]["owned_child_working_set_bytes"][str(launcher.pid)]
            resource = runner._resource_snapshot(startup=False)
            resource_row = resource["owned_child_working_set_bytes"][str(launcher.pid)]

            for row in (progress_row, resource_row):
                self.assertEqual(row["launcher_status"], "LIVE")
                self.assertEqual(row["launcher_working_set_bytes"], 8192)
                self.assertEqual(row["interpreter_status"], "TERMINAL_CLOSED")
                self.assertIsNone(row["interpreter_working_set_bytes"])
            self.assertEqual(interpreter.poll_calls, poll_calls_after_close)
            self.assertFalse(resource["resource_cap_latched"])
            self.assertEqual(resource["cap_events"], [])

            launcher.release_wait.set()
            thread.join(timeout=3)

        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertTrue(results[0]["reaped"])
        self.assertEqual(results[0]["errors"], [])
        self.assertTrue(owned["reaped"])

    @staticmethod
    def _fake_owned_process_record(supervisor, launcher, interpreter):
        return {
            "pid": launcher.pid, "launcher_pid": launcher.pid,
            "windows_creation_filetime_100ns": launcher.creation_filetime,
            "reaped": False, "launcher_reaped": False, "exit_code": None,
            "interpreter_pid": interpreter.pid,
            "interpreter_creation_filetime_100ns": interpreter.creation_filetime,
            "interpreter_parent_pid": interpreter.identity["parent_pid"],
            "interpreter_image_path": interpreter.identity["image_path"],
            "interpreter_argv_sha256": hashlib.sha256(
                supervisor._json_bytes(interpreter.identity["argv"])
            ).hexdigest(),
            "interpreter_identity_status": "BOUND", "interpreter_reaped": False,
            "interpreter_handle_closed": False, "same_pid_alias": False,
            "ack_at_utc": datetime(2026, 10, 12, 0, 0, tzinfo=UTC).isoformat(),
        }

    def test_unsafe_owned_postgres_path_refuses_stop_before_command(self):
        supervisor = self.load_supervisor_module()
        runner = object.__new__(supervisor.RunSupervisor)
        runner.run_dir = Path(tempfile.gettempdir()) / f"outside-p5-owned-root-{uuid4().hex}"
        runner.run_id = runner.run_dir.name
        runner.port = 54329
        commands = []
        runner.command = lambda *args, **kwargs: (commands.append((args, kwargs)) or {"status": "unexpected"})
        runner._best_effort_event = lambda _name, _data=None: None

        cleanup = runner.stop_and_clean_postgres()

        self.assertEqual(cleanup["status"], "FAIL")
        self.assertTrue(cleanup["stop_not_attempted"])
        self.assertEqual(commands, [])

    def test_atomic_progress_first_create_replacement_and_path_guards(self):
        supervisor = self.load_supervisor_module()
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory(prefix="p5-progress-contract-", dir=root / "output") as temporary:
            parent = Path(temporary)
            target = parent / "progress.json"
            initial = {"phase": "startup", "sequence": 1}
            replacement = {"phase": "preflight", "sequence": 2}

            supervisor._atomic_progress(target, initial)
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), initial)
            supervisor._atomic_progress(target, replacement)
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), replacement)
            self.assertEqual(list(parent.iterdir()), [target])

            temporary_collision = parent / f".{target.name}.{os.getpid()}.tmp"
            temporary_collision.write_text("reserved temp", encoding="utf-8")
            with self.assertRaisesRegex(supervisor.SoakError, "temporary path unexpectedly exists"):
                supervisor._atomic_progress(target, {"phase": "must-not-replace"})
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), replacement)
            temporary_collision.unlink()

            target_directory = parent / "progress-directory"
            target_directory.mkdir()
            with self.assertRaisesRegex(supervisor.SoakError, "regular file"):
                supervisor._atomic_progress(target_directory, {"phase": "blocked"})

            non_directory_parent = parent / "ordinary-file"
            non_directory_parent.write_text("not a directory", encoding="utf-8")
            with self.assertRaisesRegex(supervisor.SoakError, "ordinary directory"):
                supervisor._atomic_progress(non_directory_parent / "progress.json", {"phase": "blocked"})

            foreign_parent = Path(tempfile.gettempdir()) / f"p5-foreign-progress-{uuid4().hex}"
            with self.assertRaises(supervisor.SAFE_HELPERS.RunnerError):
                supervisor._atomic_progress(foreign_parent / "progress.json", {"phase": "blocked"})
            self.assertFalse(foreign_parent.exists())

    def test_atomic_progress_retries_real_windows_reader_without_delete_share(self):
        if os.name != "nt":
            self.skipTest("requires Windows file-sharing semantics")
        supervisor = self.load_supervisor_module()
        root = Path(__file__).resolve().parents[2]
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.argtypes = [
            ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
            ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
        ]
        kernel32.CreateFileW.restype = ctypes.c_void_p
        kernel32.GetFileSizeEx.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_longlong)]
        kernel32.GetFileSizeEx.restype = ctypes.c_int
        kernel32.ReadFile.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p,
        ]
        kernel32.ReadFile.restype = ctypes.c_int
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int

        with tempfile.TemporaryDirectory(
            prefix="p5-progress-share-lock-", dir=root / "output",
        ) as temporary:
            parent = Path(temporary)
            target = parent / "progress.json"
            initial = {"phase": "old-complete", "sequence": 1}
            replacement = {"phase": "new-complete", "sequence": 2, "payload": [1, 2, 3]}
            supervisor._atomic_progress(target, initial)
            raw_handle = kernel32.CreateFileW(
                str(target),
                0x80000000,  # GENERIC_READ
                0x00000001 | 0x00000002,  # FILE_SHARE_READ | FILE_SHARE_WRITE; deliberately no DELETE
                None,
                3,  # OPEN_EXISTING
                0x00000080,  # FILE_ATTRIBUTE_NORMAL
                None,
            )
            invalid_handle = ctypes.c_void_p(-1).value
            if raw_handle is None or int(raw_handle) == invalid_handle:
                raise ctypes.WinError(ctypes.get_last_error())
            handle = ctypes.c_void_p(raw_handle)

            size = ctypes.c_longlong()
            if not kernel32.GetFileSizeEx(handle, ctypes.byref(size)):
                error = ctypes.WinError(ctypes.get_last_error())
                kernel32.CloseHandle(handle)
                raise error
            old_buffer = ctypes.create_string_buffer(size.value)
            bytes_read = ctypes.c_uint32()
            if not kernel32.ReadFile(
                handle, old_buffer, size.value, ctypes.byref(bytes_read), None,
            ):
                error = ctypes.WinError(ctypes.get_last_error())
                kernel32.CloseHandle(handle)
                raise error
            self.assertEqual(
                json.loads(old_buffer.raw[:bytes_read.value].decode("utf-8")), initial,
            )

            observed_denials = []
            first_denial = threading.Event()
            outcome = {}
            real_replace = supervisor.os.replace

            def observe_replace(source, destination):
                try:
                    return real_replace(source, destination)
                except PermissionError as exc:
                    if getattr(exc, "winerror", None) in {5, 32, 33}:
                        observed_denials.append(exc.winerror)
                        first_denial.set()
                    raise

            def write_progress():
                try:
                    supervisor._atomic_progress(target, replacement)
                except Exception as exc:
                    outcome["error"] = exc
                else:
                    outcome["status"] = "complete"

            worker = threading.Thread(target=write_progress, name="p5-progress-replace-retry", daemon=True)
            try:
                with patch.object(supervisor.os, "replace", side_effect=observe_replace):
                    worker.start()
                    try:
                        self.assertTrue(first_denial.wait(timeout=3.0))
                        self.assertTrue(worker.is_alive())
                        self.assertEqual(
                            json.loads(target.read_text(encoding="utf-8")), initial,
                            "the old target remains readable and complete while delete sharing is denied",
                        )
                    finally:
                        if not kernel32.CloseHandle(handle):
                            raise ctypes.WinError(ctypes.get_last_error())
                        handle = None
                        worker.join(timeout=4.0)
            finally:
                if handle is not None:
                    kernel32.CloseHandle(handle)
                if worker.is_alive():
                    worker.join(timeout=4.0)

            self.assertFalse(worker.is_alive(), "progress writer must finish within the bounded retry window")
            self.assertEqual(outcome, {"status": "complete"})
            self.assertTrue(observed_denials, "the test must observe a real Windows replace denial")
            self.assertTrue(set(observed_denials) <= {5, 32, 33})
            self.assertEqual(
                json.loads(target.read_text(encoding="utf-8")), replacement,
                "the replacement must be complete JSON after the reader releases its handle",
            )
            self.assertEqual(list(parent.iterdir()), [target])

    def test_atomic_progress_retry_exhaustion_and_nonretryable_errors_preserve_evidence(self):
        if os.name != "nt":
            self.skipTest("retry classification is Windows-specific")
        supervisor = self.load_supervisor_module()
        root = Path(__file__).resolve().parents[2]

        def make_sharing_error():
            error = PermissionError(13, "injected Windows sharing violation")
            error.winerror = 32
            return error

        with tempfile.TemporaryDirectory(prefix="p5-progress-exhaustion-", dir=root / "output") as temporary:
            parent = Path(temporary)
            target = parent / "progress.json"
            initial = {"phase": "old", "sequence": 1}
            replacement = {"phase": "new", "sequence": 2}
            supervisor._atomic_progress(target, initial)
            old_bytes = target.read_bytes()
            expected_temp_bytes = supervisor._json_bytes(replacement, pretty=True)
            errors = []
            calls = []

            def always_denied(_source, _destination):
                calls.append(1)
                error = make_sharing_error()
                errors.append(error)
                raise error

            started = time.monotonic()
            with (patch.object(supervisor.os, "replace", side_effect=always_denied),
                  patch.object(supervisor, "PROGRESS_REPLACE_MAX_ATTEMPTS", 3),
                  patch.object(supervisor, "PROGRESS_REPLACE_RETRY_WINDOW_SECONDS", 0.5),
                  patch.object(supervisor, "PROGRESS_REPLACE_RETRY_BASE_SECONDS", 0.001),
                  patch.object(supervisor, "PROGRESS_REPLACE_RETRY_MAX_SECONDS", 0.002),
                  self.assertRaises(PermissionError) as caught):
                supervisor._atomic_progress(target, replacement)
            elapsed = time.monotonic() - started
            self.assertIs(caught.exception, errors[-1])
            self.assertEqual(len(calls), 3, "attempt exhaustion must have a strict upper bound")
            self.assertLess(elapsed, 0.5)
            self.assertEqual(target.read_bytes(), old_bytes)
            temporary_files = list(parent.glob(".progress.json.*.tmp"))
            self.assertEqual(len(temporary_files), 1)
            self.assertEqual(temporary_files[0].read_bytes(), expected_temp_bytes)

            time_window_dir = parent / "time-window"
            time_window_dir.mkdir()
            time_window_target = time_window_dir / "progress.json"
            supervisor._atomic_progress(time_window_target, initial)
            time_window_old_bytes = time_window_target.read_bytes()
            time_window_calls = []
            time_window_errors = []

            def denied_until_time_window(_source, _destination):
                time_window_calls.append(1)
                error = make_sharing_error()
                time_window_errors.append(error)
                raise error

            time_window_started = time.monotonic()
            with (patch.object(supervisor.os, "replace", side_effect=denied_until_time_window),
                  patch.object(supervisor, "PROGRESS_REPLACE_MAX_ATTEMPTS", 50),
                  patch.object(supervisor, "PROGRESS_REPLACE_RETRY_WINDOW_SECONDS", 0.025),
                  patch.object(supervisor, "PROGRESS_REPLACE_RETRY_BASE_SECONDS", 0.01),
                  patch.object(supervisor, "PROGRESS_REPLACE_RETRY_MAX_SECONDS", 0.01),
                  self.assertRaises(PermissionError) as time_window_caught):
                supervisor._atomic_progress(time_window_target, replacement)
            time_window_elapsed = time.monotonic() - time_window_started
            self.assertIs(time_window_caught.exception, time_window_errors[-1])
            self.assertGreaterEqual(len(time_window_calls), 1)
            self.assertLess(len(time_window_calls), 50, "monotonic retry deadline must cap repeated attempts")
            self.assertLess(time_window_elapsed, 0.5)
            self.assertEqual(time_window_target.read_bytes(), time_window_old_bytes)
            time_window_temp = list(time_window_dir.glob(".progress.json.*.tmp"))
            self.assertEqual(len(time_window_temp), 1)
            self.assertEqual(time_window_temp[0].read_bytes(), expected_temp_bytes)

            permanent_dir = parent / "permanent"
            permanent_dir.mkdir()
            permanent_target = permanent_dir / "progress.json"
            supervisor._atomic_progress(permanent_target, initial)
            permanent_old_bytes = permanent_target.read_bytes()
            nonretryable = PermissionError(13, "injected nonretryable denial without WinError")
            permanent_calls = []

            def deny_without_winerror(_source, _destination):
                permanent_calls.append(1)
                raise nonretryable

            with (patch.object(supervisor.os, "replace", side_effect=deny_without_winerror),
                  self.assertRaises(PermissionError) as permanent_caught):
                supervisor._atomic_progress(permanent_target, replacement)
            self.assertIs(permanent_caught.exception, nonretryable)
            self.assertEqual(permanent_calls, [1], "non-WinError or unclassified denials are not retried")
            self.assertEqual(permanent_target.read_bytes(), permanent_old_bytes)
            permanent_temp = list(permanent_dir.glob(".progress.json.*.tmp"))
            self.assertEqual(len(permanent_temp), 1)
            self.assertEqual(permanent_temp[0].read_bytes(), expected_temp_bytes)

    def test_atomic_progress_revalidates_target_after_transient_replace_denial(self):
        if os.name != "nt":
            self.skipTest("retry classification is Windows-specific")
        supervisor = self.load_supervisor_module()
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory(prefix="p5-progress-path-change-", dir=root / "output") as temporary:
            parent = Path(temporary)
            target = parent / "progress.json"
            initial = {"phase": "old", "sequence": 1}
            replacement = {"phase": "new", "sequence": 2}
            sidecar = parent / "safe-target.txt"
            sidecar.write_text("read-only reparse target", encoding="utf-8")
            supervisor._atomic_progress(target, initial)
            calls = []
            mutation = {}

            def change_target_after_denial(source, destination):
                calls.append((source, destination))
                target.unlink()
                try:
                    os.symlink(sidecar, target, target_is_directory=False)
                    mutation["kind"] = "symlink"
                except OSError:
                    target.mkdir()
                    mutation["kind"] = "directory"
                error = PermissionError(13, "injected Windows sharing violation")
                error.winerror = 32
                raise error

            expected_guard_errors = (supervisor.SoakError, supervisor.SAFE_HELPERS.RunnerError)
            with (patch.object(supervisor.os, "replace", side_effect=change_target_after_denial),
                  self.assertRaises(expected_guard_errors)):
                supervisor._atomic_progress(target, replacement)
            self.assertEqual(len(calls), 1, "revalidation must block a second replace call")
            if mutation["kind"] == "symlink":
                self.assertTrue(target.is_symlink(), "available Windows symlink must be rejected as a reparse path")
            else:
                self.assertTrue(target.is_dir(), "directory substitution must be rejected before retry")
            print(f"P5_PROGRESS_RETRY_PATH_MUTATION_WITNESS={mutation['kind']}")
            temporary_files = list(parent.glob(".progress.json.*.tmp"))
            self.assertEqual(len(temporary_files), 1)
            self.assertEqual(
                temporary_files[0].read_bytes(),
                supervisor._json_bytes(replacement, pretty=True),
                "path-guard failure retains the complete fsynced temp for diagnosis",
            )

    def test_post_start_exception_still_attempts_every_safe_cleanup_step(self):
        supervisor_module = self.load_supervisor_module()
        runner = object.__new__(supervisor_module.RunSupervisor)
        runner.stop_requested = threading.Event()
        runner.runtime_effects_suppressed = False
        runner._runtime_started_attempted = False
        runner._runtime_finalization_attempted = False
        runner._runtime_cleanup_result = None
        runner.cleanup_errors = []
        runner.first_failure = None
        runner.crash_thread = None
        runner.actual_started_utc = datetime.now(UTC)
        runner.started_monotonic = 0.0
        runner.run_id = f"pure-cleanup-{uuid4().hex}"
        runner.owned_children = []
        runner.owned_child_handles = []
        runner.run_dir = Path(tempfile.gettempdir()) / f"p5-cleanup-contract-{uuid4().hex}"
        runner.postgres_started = False
        runner.resource_cap_latched = False

        def event(name, _data=None):
            if name in {"owned_runtime_cleanup_failed", "owned_runtime_finalized"}:
                raise OSError("diagnostic disk fault")

        runner._event = event
        runner.update_progress = lambda: None
        runner.start_postgres = lambda: setattr(runner, "postgres_started", True)
        runner.setup_django = lambda: None
        actions = []
        runner._reap_owned_children = lambda: (actions.append("reap") or {
            "status": "PASS", "owned_count": 0, "reaped_count": 0, "safe_to_stop": True, "failures": [],
        })

        def close_django():
            actions.append("django_close")
            raise OSError("injected connection-close failure")

        runner.close_django = close_django
        runner.stop_and_clean_postgres = lambda: (actions.append("postgres_cleanup") or {
            "status": "PASS", "cluster_retained": False,
        })

        def resource_snapshot(*, startup=False):
            if startup:
                return {"available_bytes": 4 * 1024 ** 3}
            raise OSError("injected post-start resource snapshot failure")

        with patch.object(runner, "_resource_snapshot", side_effect=resource_snapshot), self.assertRaisesRegex(
            OSError, "post-start resource snapshot",
        ):
            runner.run_loop(until=datetime.now(UTC) + timedelta(seconds=5), smoke=True)

        self.assertEqual(actions, ["reap", "django_close", "postgres_cleanup"])
        self.assertEqual(runner.first_failure["family"], "owned_runtime_exception")
        self.assertIn("resource snapshot", runner.first_failure["detail"]["error"])
        self.assertEqual(runner._runtime_cleanup_result["status"], "FAIL")
        self.assertTrue(runner._runtime_finalization_attempted)

