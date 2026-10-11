"""Pure v2 prepared-job contract tests; no database, provider, or source I/O."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import hashlib
import os
import json
from pathlib import Path
import runpy
import subprocess
import sys
import stat
import tempfile
from zoneinfo import ZoneInfo
from unittest import TestCase
from unittest.mock import patch
from jsonschema import Draft202012Validator, FormatChecker

from ai_chat.application.research.preparation import prepare_evidence
from ai_chat.application.research.prepared_job import (
    MonotonicClock,
    PreparedContext,
    compile_prepared_job,
    load_prepared_context,
)
from ai_chat.domain.research_contracts import ResearchContractError
from ai_chat.domain.research_contracts import ResearchUsage
from ai_chat.domain.research_evidence import (
    EVIDENCE_POLICY,
    VALIDATOR_VERSION,
    ResearchFinding,
)
from ai_chat.domain.research_prepared_job import (
    PreparationBinding,
    ResearchClosedReceipt,
    ResearchPreparedArtifactManifest,
    ResearchPreparedJobRequest,
    ResearchPreparedPlan,
    TEST_DOUBLE_MODEL_VERSION,
    canonical_closed_evidence_hash,
    canonical_prepared_job_request_hash,
    parse_research_plan,
)
from ai_chat.tests_research_live import NOW, source_fixture
from ai_chat.tests_research_multitarget import (
    OBJECTIVE_CATALOG,
    V2_SCHEMA_PATH,
    rows_for,
    source_for,
    v2_payload,
    v2_request,
)
from ai_chat.tests_research_lifecycle import make_plan


PREPARATION_ID = "10000000-0000-4000-8000-000000000001"
PREPARATION_HASH = "a" * 64
RUN_ID = "a0000000-0000-4000-8000-000000000001"
LOAD_ATTEMPT_ID = "b0000000-0000-4000-8000-000000000001"
FINALIZE_ATTEMPT_ID = "c0000000-0000-4000-8000-000000000002"
ROOT = Path(__file__).resolve().parents[2]
PREPARED_JOB_SCHEMA_PATH = ROOT / "contracts" / "ai_chat" / "research" / "v2" / "research_prepared_job.schema.json"
SUSTAINED_RUNNER = ROOT / "scripts" / "check_r4_sustained_acceptance.py"


def prepared_job_payload(**changes):
    payload = {
        "schema_version": "research-job-request/v2",
        "request_id": "job-request-001",
        "idempotency_key": "job-key-001",
        "preparation_id": PREPARATION_ID,
        "preparation_content_hash": PREPARATION_HASH,
        "finalization_mode": "closed_evidence_selection",
    }
    payload.update(changes)
    return payload


class SnapshotReadPort:
    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.calls = []

    def read(self, preparation_id, authority, source, *, now):
        self.calls.append((preparation_id, authority, source, now))
        return self.snapshot


def prepared_context_for(objectives=("dividends_paid",), entities=("SSI",), *, rows=None):
    if rows is None:
        rows = rows_for(objectives, entities)
    authority, _, source = source_for(rows)
    source_request = v2_request(objectives, entities)
    snapshot = prepare_evidence(source_request, authority, source, clock=lambda: NOW)
    job_request = ResearchPreparedJobRequest(
        request_id="job-request-001",
        idempotency_key="job-key-001",
        preparation_id=snapshot.preparation_id,
        preparation_content_hash=snapshot.content_hash,
    )
    repository = SnapshotReadPort(snapshot)
    context = load_prepared_context(repository, job_request, authority, source, clock=lambda: NOW)
    return authority, source, source_request, snapshot, job_request, repository, context


class PreparedJobRequestContractTests(TestCase):
    def test_native_request_roundtrip_keeps_only_the_exact_client_reference(self):
        payload = prepared_job_payload()
        request = ResearchPreparedJobRequest.from_dict(payload)

        self.assertEqual(request.to_dict(), payload)
        self.assertEqual(request.preparation_id, PREPARATION_ID)
        self.assertEqual(request.preparation_content_hash, PREPARATION_HASH)
        self.assertEqual(request.finalization_mode, "closed_evidence_selection")

    def test_unknown_authority_model_budget_and_provenance_fields_are_rejected(self):
        forbidden_fields = (
            "tenant_id", "principal_id", "authorization_epoch", "policy_epoch",
            "source_request", "preparation_binding", "evidence", "policy", "model",
            "provider", "provenance", "budget", "test_double_allowed", "plan",
        )
        for field in forbidden_fields:
            with self.subTest(field=field):
                candidate = prepared_job_payload()
                candidate[field] = "client-controlled"
                with self.assertRaises(ResearchContractError):
                    ResearchPreparedJobRequest.from_dict(candidate)

    def test_unsupported_versions_modes_and_noncanonical_scalars_fail_closed(self):
        candidates = (
            prepared_job_payload(schema_version="research-job-request/v1"),
            prepared_job_payload(finalization_mode="deterministic_zero_model"),
            prepared_job_payload(preparation_id="not-a-uuid"),
            prepared_job_payload(preparation_content_hash="A" * 64),
            prepared_job_payload(preparation_content_hash=True),
            prepared_job_payload(request_id=True),
            prepared_job_payload(idempotency_key="   "),
            prepared_job_payload(extra="not-allowed"),
        )
        for candidate in candidates:
            with self.subTest(candidate=candidate):
                with self.assertRaises(ResearchContractError):
                    ResearchPreparedJobRequest.from_dict(candidate)

    def test_strict_json_parser_rejects_duplicate_keys_and_non_json_constants(self):
        duplicate_key_json = (
            '{"schema_version":"research-job-request/v2",'
            '"request_id":"first","request_id":"second",'
            '"idempotency_key":"job-key-001",'
            f'"preparation_id":"{PREPARATION_ID}",'
            f'"preparation_content_hash":"{PREPARATION_HASH}",'
            '"finalization_mode":"closed_evidence_selection"}'
        )
        invalid_constant_json = prepared_job_payload_json(
            preparation_content_hash="placeholder"
        ).replace('"preparation_content_hash":"placeholder"', '"preparation_content_hash":NaN')
        for raw in (duplicate_key_json, invalid_constant_json):
            with self.subTest(raw=raw):
                with self.assertRaises(ResearchContractError):
                    ResearchPreparedJobRequest.from_json(raw)

    def test_semantic_hash_excludes_transport_ids_but_binds_preparation_and_mode(self):
        first = ResearchPreparedJobRequest.from_dict(prepared_job_payload())
        transport_only_change = ResearchPreparedJobRequest.from_dict(prepared_job_payload(
            request_id="job-request-rotated", idempotency_key="job-key-rotated"))
        self.assertEqual(canonical_prepared_job_request_hash(first),
                         canonical_prepared_job_request_hash(transport_only_change))

        hash_payload = first.to_dict()
        hash_payload.pop("request_id")
        hash_payload.pop("idempotency_key")
        expected = hashlib.sha256(json.dumps(
            hash_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")).hexdigest()
        self.assertEqual(canonical_prepared_job_request_hash(first), expected)

        changes = (
            {"preparation_id": "10000000-0000-4000-8000-000000000002"},
            {"preparation_content_hash": "b" * 64},
        )
        first_hash = canonical_prepared_job_request_hash(first)
        for change in changes:
            with self.subTest(change=change):
                changed = ResearchPreparedJobRequest.from_dict(prepared_job_payload(**change))
                self.assertNotEqual(first_hash, canonical_prepared_job_request_hash(changed))

    def test_wire_mapping_is_immutable_and_unknown_fields_do_not_mutate_the_request(self):
        payload = prepared_job_payload()
        untouched = deepcopy(payload)
        request = ResearchPreparedJobRequest.from_dict(payload)
        payload["preparation_content_hash"] = "c" * 64

        self.assertEqual(request.to_dict(), untouched)
        self.assertEqual(request.preparation_content_hash, PREPARATION_HASH)

    def test_new_test_inventory_is_checkout_relative_from_an_unrelated_working_directory(self):
        completed = subprocess.run(
            [sys.executable, str(SUSTAINED_RUNNER), "--inventory"],
            cwd=Path(tempfile.gettempdir()),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        inventory = json.loads(completed.stdout)
        self.assertEqual(inventory["baseline"], 208)
        self.assertEqual(inventory["prepared_v2"], 63)
        self.assertEqual(inventory["total"], 271)
        self.assertEqual(inventory["total"], inventory["baseline"] + inventory["prepared_v2"])

    def test_runner_command_environment_drops_ambient_database_and_secret_settings(self):
        runner = runpy.run_path(str(SUSTAINED_RUNNER))
        isolated_environment = runner["_isolated_environment"]
        synthetic_ambient = {
            "PGHOST": "ambient-remote-host.example",
            "PGPORT": "15432",
            "PGDATABASE": "ambient_remote_db",
            "PGUSER": "ambient_remote_user",
            "PGPASSWORD": "synthetic-pg-secret",
            "PGHOSTADDR": "198.51.100.20",
            "PGSERVICE": "ambient-remote-service",
            "PGSERVICEFILE": r"C:\ambient\pg_service.conf",
            "PGPASSFILE": r"C:\ambient\pgpass.conf",
            "PGOPTIONS": "-c search_path=outside",
            "PGSSLMODE": "require",
            "PGCONNECT_TIMEOUT": "3",
            "pgCaseVariant": "synthetic-case-check",
            "DATABASE_URL": "postgresql://ambient.example/remote",
            "REDIS_URL": "redis://ambient.example/0",
            "PROVIDER_API_KEY": "synthetic-provider-secret",
            "SOURCE_WAREHOUSE_TOKEN": "synthetic-source-secret",
            "R4_TEST_REDIS_PORT": "6380",
        }
        with patch.dict(os.environ, synthetic_ambient, clear=False):
            command_environment = isolated_environment(54321)

        command_names = {key.upper() for key in command_environment}
        for injected_name in synthetic_ambient:
            with self.subTest(name=injected_name):
                self.assertNotIn(injected_name.upper(), command_names)
        self.assertFalse(any(name.startswith("PG") for name in command_names))
        self.assertEqual(command_environment["R4_TEST_PG_PORT"], "54321")
        self.assertIn("PATH", command_names)
        for runtime_name in runner["RUNTIME_ENVIRONMENT_KEYS"]:
            if any(key.upper() == runtime_name for key in os.environ):
                self.assertIn(runtime_name, command_names)

    def test_runner_rejects_real_junction_and_unlinks_without_touching_target(self):
        if os.name != "nt":
            self.skipTest("Windows junction traversal guard")

        runner = runpy.run_path(str(SUSTAINED_RUNNER))
        runner_error = runner["RunnerError"]
        checked_path = runner["_checked_path"]
        root = Path(tempfile.mkdtemp(prefix=".r4-junction-", dir=ROOT))
        trusted = root / "trusted"
        target = root / "target"
        junction = trusted / "reparse"
        sentinel = target / "sentinel.txt"
        link_removed = False
        try:
            case_root = root.resolve(strict=True)
            repository_root = ROOT.resolve(strict=True)
            self.assertTrue(case_root.is_relative_to(repository_root))
            for owned_path in (trusted, target, junction, sentinel):
                self.assertTrue(owned_path.resolve(strict=False).is_relative_to(case_root))
            trusted.mkdir()
            target.mkdir()
            sentinel.write_text("owned target sentinel", encoding="utf-8")
            original_sentinel = sentinel.read_bytes()
            ps_literal = lambda path: "'" + str(path).replace("'", "''") + "'"
            junction_script = (
                "$ErrorActionPreference = 'Stop'; New-Item -ItemType Junction "
                f"-Path {ps_literal(junction)} -Target {ps_literal(target)} | Out-Null"
            )
            completed = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", junction_script],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=15,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self.assertEqual(completed.returncode, 0, completed.stdout)
            self.assertEqual(junction.resolve(strict=True), target.resolve(strict=True))
            self.assertTrue(junction.resolve(strict=True).is_relative_to(case_root))
            reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            self.assertTrue(junction.lstat().st_file_attributes & reparse_flag)
            with self.assertRaises(runner_error):
                checked_path(junction / "sentinel.txt", trusted)

            os.rmdir(junction)
            link_removed = True
            self.assertTrue(sentinel.is_file())
            self.assertEqual(sentinel.read_bytes(), original_sentinel)
        finally:
            if not link_removed and os.path.lexists(junction):
                os.rmdir(junction)
            if sentinel.exists():
                sentinel.unlink()
            if target.exists():
                target.rmdir()
            if trusted.exists():
                trusted.rmdir()
            if root.exists():
                root.rmdir()


class PreparedJobCompilerContractTests(TestCase):
    def test_request_schema_and_domain_parser_accept_the_same_native_shape(self):
        schema = json.loads((ROOT / "contracts" / "ai_chat" / "research" / "v2"
                             / "research_prepared_job.schema.json").read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        payload = prepared_job_payload()
        validator.validate(payload)
        self.assertEqual(ResearchPreparedJobRequest.from_dict(payload).to_dict(), payload)

        for invalid in (
            {**payload, "source_request": v2_payload()},
            {**payload, "test_double_allowed": True},
            {**payload, "preparation_content_hash": "A" * 64},
            {**payload, "schema_version": "research-job-request/v1"},
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaises(Exception):
                    validator.validate(invalid)
                with self.assertRaises(ResearchContractError):
                    ResearchPreparedJobRequest.from_dict(invalid)

    def test_preparation_binding_hash_covers_exact_six_server_fields(self):
        binding = PreparationBinding(
            preparation_id=PREPARATION_ID,
            preparation_content_hash="a" * 64,
            preparation_request_hash="b" * 64,
            original_preparation_schema="research-preparation/v2",
            source_policy_hash="c" * 64,
            prepared_bundle_hash="d" * 64,
        )
        wire = binding.to_dict()
        expected = hashlib.sha256(json.dumps(
            wire, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")).hexdigest()
        self.assertEqual(len(wire), 6)
        self.assertNotIn("binding_hash", wire)
        self.assertEqual(binding.binding_hash, expected)
        self.assertEqual(PreparationBinding.from_dict(wire), binding)

        with self.assertRaises(ResearchContractError):
            PreparationBinding.from_dict({**wire, "binding_hash": binding.binding_hash})

    def test_loader_performs_one_fresh_owner_scoped_read_and_derives_binding(self):
        authority, source, _, snapshot, job_request, repository, context = prepared_context_for()
        self.assertIsInstance(context, PreparedContext)
        self.assertEqual(len(repository.calls), 1)
        self.assertEqual(repository.calls[0], (snapshot.preparation_id, authority, source, NOW))
        self.assertEqual(context.binding.preparation_id, snapshot.preparation_id)
        self.assertEqual(context.binding.preparation_content_hash, snapshot.content_hash)
        self.assertEqual(context.binding.preparation_request_hash, snapshot.request_hash)
        self.assertEqual(context.binding.original_preparation_schema, "research-preparation/v2")
        self.assertEqual(context.binding.source_policy_hash, snapshot.source_policy_hash)
        self.assertEqual(context.binding.prepared_bundle_hash, context.bundle.content_hash)
        self.assertEqual(context.source_request, snapshot.request.to_dict())

        different_id = ResearchPreparedJobRequest(
            request_id=job_request.request_id,
            idempotency_key=job_request.idempotency_key,
            preparation_id="10000000-0000-4000-8000-000000000099",
            preparation_content_hash=job_request.preparation_content_hash,
        )
        with self.assertRaises(ResearchContractError):
            load_prepared_context(repository, different_id, authority, source, clock=lambda: NOW)

    def test_monotonic_clock_compares_utc_instants_across_dst_folds(self):
        eastern = ZoneInfo("America/New_York")
        utc = timezone.utc
        fold_rollback = [
            datetime(2026, 11, 1, 1, 30, tzinfo=eastern, fold=1),
            datetime(2026, 11, 1, 1, 30, 1, tzinfo=eastern, fold=0),
        ]
        with self.subTest(case="fold rollback despite later wall time"):
            clock = MonotonicClock(lambda: fold_rollback.pop(0))
            last_valid = datetime(2026, 11, 1, 6, 30, tzinfo=utc)
            self.assertEqual(clock(), last_valid)
            with self.assertRaises(ResearchContractError) as raised:
                clock()
            self.assertEqual(raised.exception.code, "clock_rollback")
            self.assertEqual(clock.last_valid, last_valid)

        fold_forward = [
            datetime(2026, 11, 1, 1, 50, tzinfo=eastern, fold=0),
            datetime(2026, 11, 1, 1, 10, tzinfo=eastern, fold=1),
        ]
        with self.subTest(case="UTC advances while local wall clock falls"):
            clock = MonotonicClock(lambda: fold_forward.pop(0))
            first_utc = datetime(2026, 11, 1, 5, 50, tzinfo=utc)
            second_utc = datetime(2026, 11, 1, 6, 10, tzinfo=utc)
            self.assertEqual(clock(), first_utc)
            self.assertEqual(clock(), second_utc)
            self.assertEqual(clock.last_valid, second_utc)

        fixed_offset = timezone(timedelta(hours=-5))
        equivalent_instants = [
            datetime(2026, 11, 1, 1, 30, tzinfo=fixed_offset),
            datetime(2026, 11, 1, 6, 30, tzinfo=utc),
        ]
        with self.subTest(case="fixed-offset and UTC representations of one instant"):
            clock = MonotonicClock(lambda: equivalent_instants.pop(0))
            same_instant = datetime(2026, 11, 1, 6, 30, tzinfo=utc)
            self.assertEqual(clock(), same_instant)
            self.assertEqual(clock(), same_instant)
            self.assertEqual(clock.last_valid, same_instant)

        utc_rollback = [
            datetime(2026, 11, 1, 6, 30, tzinfo=utc),
            datetime(2026, 11, 1, 6, 29, 59, tzinfo=utc),
        ]
        with self.subTest(case="ordinary UTC rollback remains strict"):
            clock = MonotonicClock(lambda: utc_rollback.pop(0))
            last_valid = datetime(2026, 11, 1, 6, 30, tzinfo=utc)
            self.assertEqual(clock(), last_valid)
            with self.assertRaises(ResearchContractError) as raised:
                clock()
            self.assertEqual(raised.exception.code, "clock_rollback")
            self.assertEqual(clock.last_valid, last_valid)

    def test_slow_equal_deadline_and_rollback_source_reads_are_rejected(self):
        authority, source, _, snapshot, job_request, repository, _ = prepared_context_for()

        def clock_values(*values):
            items = iter(values)
            return lambda: next(items)

        for readings in (
            (NOW, NOW + timedelta(seconds=60)),
            (NOW, NOW - timedelta(seconds=1)),
            (NOW, NOW + timedelta(seconds=1), NOW),
        ):
            with self.subTest(readings=readings):
                with self.assertRaises(ResearchContractError):
                    load_prepared_context(repository, job_request, authority, source,
                                          clock=clock_values(*readings))

        expired_read = NOW + (snapshot.expires_at - NOW) + timedelta(microseconds=1)
        with self.assertRaises(ResearchContractError):
            load_prepared_context(repository, job_request, authority, source,
                                  clock=clock_values(NOW, expired_read))

    def test_current_grant_expiry_after_blocking_read_is_rejected(self):
        authority, source, _, snapshot, job_request, repository, _ = prepared_context_for()
        now = [NOW]

        class SlowReadPort:
            def read(self, preparation_id, read_authority, read_source, *, now):
                result = repository.read(preparation_id, read_authority, read_source, now=now)
                self.read_finished = True
                current_now[0] = NOW + timedelta(seconds=2)
                return result

        class ShortGrantSource:
            def __init__(self):
                self.calls = 0

            def validate_access(self, requirements, *, authority, source_authority, now):
                return source.validate_access(
                    requirements, authority=authority, source_authority=source_authority, now=now,
                )

            def current_grant(self, reference, *, authority, now):
                self.calls += 1
                fresh = source.current_grant(reference, authority=authority, now=now)
                return replace(fresh, valid_until=NOW + timedelta(seconds=1))

        current_now = now
        source_with_short_grant = ShortGrantSource()
        slow_repository = SlowReadPort()
        slow_repository.read_finished = False
        with self.assertRaises(ResearchContractError):
            load_prepared_context(
                slow_repository, job_request, authority, source_with_short_grant,
                clock=lambda: current_now[0],
            )
        self.assertTrue(slow_repository.read_finished)
        self.assertGreater(source_with_short_grant.calls, 0)
        self.assertEqual(snapshot.preparation_id, job_request.preparation_id)

    def test_last_slow_grant_refresh_cannot_outlive_an_earlier_checked_grant(self):
        authority, source, _, snapshot, job_request, repository, _ = prepared_context_for()
        self.assertGreaterEqual(len(snapshot.evidence), 2)
        current_now = [NOW]

        class AdvancingGrantSource:
            def __init__(self):
                self.calls = 0

            def validate_access(self, requirements, *, authority, source_authority, now):
                return source.validate_access(
                    requirements, authority=authority, source_authority=source_authority, now=now,
                )

            def current_grant(self, reference, *, authority, now):
                self.calls += 1
                grant = source.current_grant(reference, authority=authority, now=now)
                if self.calls == 1:
                    return replace(grant, valid_until=NOW + timedelta(seconds=1))
                current_now[0] = NOW + timedelta(seconds=2)
                return grant

        refreshed_source = AdvancingGrantSource()
        with self.assertRaises(ResearchContractError):
            load_prepared_context(
                repository, job_request, authority, refreshed_source,
                clock=lambda: current_now[0],
            )
        self.assertEqual(refreshed_source.calls, len(snapshot.evidence))

    def test_partial_evidence_refreshes_the_exact_full_root_authority(self):
        objectives = ("dividends_paid", "margin_lending", "total_assets")
        entities = ("SSI", "ABC")
        authority, source, _, snapshot, job_request, repository, _ = prepared_context_for(
            objectives, entities,
            rows=rows_for(("dividends_paid",), ("SSI",)),
        )
        self.assertLess(len(snapshot.evidence), len(snapshot.requirements))
        self.assertEqual(len(snapshot.requirements), 12)
        observed = []
        original_validate_access = source.validate_access

        def record_all_roots(requirements, *, authority, source_authority, now):
            observed.append(tuple(requirements))
            return original_validate_access(
                requirements, authority=authority, source_authority=source_authority, now=now,
            )

        source.validate_access = record_all_roots
        context = load_prepared_context(
            repository, job_request, authority, source, clock=lambda: NOW,
        )
        self.assertEqual(context.snapshot, snapshot)
        self.assertEqual(observed, [snapshot.requirements])

    def test_same_epoch_grant_renewal_may_outlive_but_not_extend_preparation(self):
        authority, source, _, snapshot, job_request, repository, _ = prepared_context_for()

        class RenewedSource:
            def validate_access(self, requirements, *, authority, source_authority, now):
                return source.validate_access(
                    requirements, authority=authority, source_authority=source_authority, now=now,
                )

            def current_grant(self, reference, *, authority, now):
                grant = source.current_grant(reference, authority=authority, now=now)
                return replace(grant, valid_until=snapshot.expires_at + timedelta(days=1))

        renewed = load_prepared_context(
            repository, job_request, authority, RenewedSource(), clock=lambda: NOW,
        )
        self.assertGreater(renewed.current_grant_expires_at, snapshot.expires_at)
        self.assertEqual(renewed.valid_until, snapshot.expires_at)

    def test_max_matrix_plan_keeps_all_twelve_roots_axes_and_v1_budget(self):
        objectives = ("dividends_paid", "margin_lending", "total_assets")
        entities = ("SSI", "ABC")
        authority, source, source_request, snapshot, job_request, _, context = prepared_context_for(
            objectives, entities,
        )
        plan = compile_prepared_job(
            job_request, context, now=NOW, execution_provenance="test_double",
            source_provenance="test_double", max_output_tokens=1024,
        )

        expected_roots = tuple(
            f"{kind}:{entity}:{objective}"
            for entity in source_request.entity_ids
            for objective in source_request.objective_ids
            for kind in ("metric", "excerpt")
        )
        self.assertEqual(len(expected_roots), 12)
        self.assertEqual(plan.root_obligation_ids, expected_roots)
        self.assertEqual(tuple(item.obligation_id for item in snapshot.requirements), expected_roots)
        self.assertEqual(plan.source_missing_obligations, snapshot.missing_obligations)
        self.assertEqual(plan.unmet_obligations, ())
        self.assertEqual(plan.source_request.to_dict(), source_request.to_dict())
        self.assertIs(type(plan.source_request), type(source_request))
        self.assertEqual(plan.source_request.to_dict()["schema_version"], "research-preparation-request/v2")
        self.assertEqual(plan.finalization_mode, "closed_evidence_selection")
        self.assertEqual([step.step_id for step in plan.steps], ["load-prepared", "finalize"])
        self.assertEqual(plan.steps[0].obligation_ids, expected_roots)
        self.assertEqual(plan.steps[0].allocation.to_dict(), {"tool_calls": 1, "search_calls": 0,
                         "llm_calls": 0, "input_tokens": 0, "output_tokens": 0})
        self.assertEqual(plan.steps[1].obligation_ids, expected_roots)
        self.assertEqual(plan.steps[1].depends_on, ("load-prepared",))
        self.assertEqual(plan.steps[1].allocation.llm_calls, 1)
        self.assertEqual(plan.budget.max_steps, 2)
        self.assertEqual(plan.budget.max_tool_calls, 1)
        self.assertEqual(plan.budget.max_search_calls, 0)
        self.assertEqual(plan.budget.max_llm_calls, 1)
        self.assertEqual(plan.budget.finalization_llm_calls, 1)
        self.assertEqual(plan.budget.max_input_tokens, 16000)
        self.assertEqual(plan.budget.finalization_input_tokens, 16000)
        self.assertEqual(plan.budget.max_output_tokens, 1024)
        self.assertEqual(plan.budget.finalization_output_tokens, 1024)
        self.assertEqual(plan.budget.deadline, NOW + timedelta(seconds=180))

        for requirement in snapshot.requirements:
            _, entity, objective = requirement.obligation_id.split(":")
            self.assertIn(entity, entities)
            self.assertEqual(requirement.scope, "consolidated")
            self.assertEqual(requirement.unit, "VND")
            expected_kind = OBJECTIVE_CATALOG[objective].period_kind
            self.assertEqual(requirement.period_kind, expected_kind)
            if expected_kind == "instant":
                self.assertEqual(requirement.period_start, date(2025, 12, 31))
                self.assertEqual(requirement.period_end, date(2025, 12, 31))
            else:
                self.assertEqual(requirement.period_start, date(2025, 1, 1))
                self.assertEqual(requirement.period_end, date(2025, 12, 31))

    def test_partial_and_empty_packages_keep_exact_source_gaps_in_load_plan(self):
        objectives = ("dividends_paid", "net_revenue")
        entities = ("SSI", "ABC")
        partial_rows = rows_for(("dividends_paid",), ("SSI",))
        _, _, _, partial_snapshot, partial_job, _, partial_context = prepared_context_for(
            objectives, entities, rows=partial_rows,
        )
        partial_plan = compile_prepared_job(
            partial_job, partial_context, now=NOW, execution_provenance="test_double",
            source_provenance="test_double",
        )
        self.assertEqual(len(partial_plan.root_obligation_ids), 8)
        self.assertEqual(partial_plan.source_missing_obligations, partial_snapshot.missing_obligations)
        self.assertTrue(partial_plan.source_missing_obligations)
        self.assertEqual(partial_plan.unmet_obligations, ())
        self.assertEqual(partial_plan.steps[0].obligation_ids, partial_plan.root_obligation_ids)

        _, _, _, empty_snapshot, empty_job, _, empty_context = prepared_context_for(
            objectives, entities, rows=[],
        )
        empty_plan = compile_prepared_job(
            empty_job, empty_context, now=NOW, execution_provenance="test_double",
            source_provenance="test_double",
        )
        self.assertEqual(len(empty_plan.root_obligation_ids), 8)
        self.assertEqual(empty_plan.source_missing_obligations, empty_snapshot.missing_obligations)
        self.assertEqual(len(empty_plan.source_missing_obligations), 8)
        self.assertEqual(empty_plan.unmet_obligations, ())

    def test_v1_native_preparation_retains_its_original_schema_and_root_count(self):
        authority, _, source, source_request, _ = source_fixture()
        snapshot = prepare_evidence(source_request, authority, source, clock=lambda: NOW)
        job_request = ResearchPreparedJobRequest(
            request_id="v1-job-request", idempotency_key="v1-job-key",
            preparation_id=snapshot.preparation_id,
            preparation_content_hash=snapshot.content_hash,
        )
        context = load_prepared_context(SnapshotReadPort(snapshot), job_request, authority,
                                        source, clock=lambda: NOW)
        plan = compile_prepared_job(
            job_request, context, now=NOW, execution_provenance="test_double",
            source_provenance="test_double",
        )
        self.assertEqual(context.binding.original_preparation_schema, "research-preparation/v1")
        self.assertEqual(plan.source_request.to_dict()["schema_version"], "research-request/v1")
        self.assertEqual(len(plan.root_obligation_ids), 2)
        self.assertEqual(plan.root_obligation_ids, tuple(item.obligation_id for item in snapshot.requirements))

    def test_plan_roundtrip_dispatch_is_exact_and_v2_never_downcasts(self):
        _, _, _, _, job_request, _, context = prepared_context_for()
        plan = compile_prepared_job(
            job_request, context, now=NOW, execution_provenance="test_double",
            source_provenance="test_double",
        )
        wire = plan.to_dict()
        self.assertEqual(ResearchPreparedPlan.from_dict(wire), plan)
        self.assertEqual(parse_research_plan(wire), plan)
        self.assertEqual(plan.schema_version, "research-plan/v2")

        legacy_discriminator = deepcopy(wire)
        legacy_discriminator["schema_version"] = "research-plan/v1"
        with self.assertRaises(ResearchContractError):
            parse_research_plan(legacy_discriminator)
        unknown_nested = deepcopy(wire)
        unknown_nested["preparation_binding"]["server_secret"] = "forbidden"
        with self.assertRaises(ResearchContractError):
            ResearchPreparedPlan.from_dict(unknown_nested)
        duplicate_nested = json.dumps(wire, ensure_ascii=False, separators=(",", ":"))
        duplicate_nested = duplicate_nested.replace(
            '"preparation_id":"' + wire["preparation_binding"]["preparation_id"] + '",',
            '"preparation_id":"' + wire["preparation_binding"]["preparation_id"]
            + '","preparation_id":"' + wire["preparation_binding"]["preparation_id"] + '",',
            1,
        )
        with self.assertRaises(ResearchContractError):
            ResearchPreparedPlan.from_json(duplicate_nested)
        bad_source_axes = deepcopy(wire)
        bad_source_axes["source_request"]["schema_version"] = "research-request/v1"
        with self.assertRaises(ResearchContractError):
            ResearchPreparedPlan.from_dict(bad_source_axes)

        legacy_plan = make_plan(request_hash="b" * 64)
        self.assertEqual(parse_research_plan(legacy_plan.to_dict()), legacy_plan)

    def test_plan_identity_and_semantic_binding_mutations_are_rejected(self):
        _, _, _, _, job_request, _, context = prepared_context_for()
        plan = compile_prepared_job(
            job_request, context, now=NOW, execution_provenance="test_double",
            source_provenance="test_double",
        )
        wire = plan.to_dict()
        mutations = []

        changed_hash = deepcopy(wire)
        changed_hash["request_hash"] = "f" * 64
        mutations.append(changed_hash)
        changed_roots = deepcopy(wire)
        changed_roots["root_obligation_ids"].pop()
        mutations.append(changed_roots)
        changed_source_request_hash = deepcopy(wire)
        changed_source_request_hash["source_request"]["objective_ids"] = ["total_assets"]
        mutations.append(changed_source_request_hash)
        changed_binding_id = deepcopy(wire)
        changed_binding_id["preparation_binding"]["preparation_id"] = "10000000-0000-4000-8000-000000000099"
        mutations.append(changed_binding_id)
        changed_binding_request = deepcopy(wire)
        changed_binding_request["preparation_binding"]["preparation_request_hash"] = "e" * 64
        mutations.append(changed_binding_request)
        changed_original_schema = deepcopy(wire)
        changed_original_schema["preparation_binding"]["original_preparation_schema"] = "research-preparation/v1"
        mutations.append(changed_original_schema)

        for candidate in mutations:
            with self.subTest(candidate=candidate):
                with self.assertRaises(ResearchContractError):
                    ResearchPreparedPlan.from_dict(candidate)

    def test_plan_source_request_is_native_deeply_immutable_and_serializes_copies(self):
        _, _, source_request, _, job_request, _, context = prepared_context_for()
        plan = compile_prepared_job(
            job_request, context, now=NOW, execution_provenance="test_double",
            source_provenance="test_double",
        )
        original = source_request.to_dict()
        incoming_wire = plan.to_dict()
        parsed = ResearchPreparedPlan.from_dict(incoming_wire)
        original_hash = parsed.plan_content_hash

        incoming_wire["source_request"]["entity_ids"][0] = "MUTATED"
        incoming_wire["source_request"]["objective_ids"].append("total_assets")
        self.assertEqual(parsed.source_request.to_dict(), original)

        with self.assertRaises((AttributeError, TypeError)):
            parsed.source_request.entity_ids = ("MUTATED",)
        if hasattr(parsed.source_request.entity_ids, "append"):
            with self.assertRaises((AttributeError, TypeError)):
                parsed.source_request.entity_ids.append("MUTATED")

        outgoing_wire = parsed.to_dict()
        outgoing_wire["source_request"]["entity_ids"][0] = "SERIALIZATION-MUTATION"
        outgoing_wire["source_request"]["objective_ids"].clear()
        self.assertEqual(parsed.source_request.to_dict(), original)
        self.assertEqual(parsed.plan_content_hash, original_hash)
        self.assertEqual(parsed.to_dict()["source_request"], original)

    def test_context_rejects_internally_valid_forged_bundle_projection_even_when_rehashed(self):
        _, _, _, snapshot, _, _, context = prepared_context_for()
        self.assertTrue(context.bundle.evidence)
        forged_record = replace(context.bundle.evidence[0], text="Changed source text")
        forged_bundle = replace(
            context.bundle,
            evidence=(forged_record, *context.bundle.evidence[1:]),
        )
        forged_binding = replace(context.binding, prepared_bundle_hash=forged_bundle.content_hash)
        self.assertEqual(forged_bundle.preparation_id, snapshot.preparation_id)
        self.assertEqual(forged_bundle.preparation_content_hash, snapshot.content_hash)
        self.assertEqual(forged_bundle.request_hash, snapshot.request_hash)
        self.assertNotEqual(forged_bundle.content_hash, context.bundle.content_hash)
        with self.assertRaises(ResearchContractError):
            PreparedContext(snapshot=snapshot, bundle=forged_bundle, binding=forged_binding)

    def test_invalid_output_reserve_and_provenance_are_rejected(self):
        _, _, _, _, job_request, _, context = prepared_context_for()
        for tokens in (True, 63, 4097):
            with self.subTest(tokens=tokens):
                with self.assertRaises(ResearchContractError):
                    compile_prepared_job(
                        job_request, context, now=NOW, execution_provenance="test_double",
                        source_provenance="test_double", max_output_tokens=tokens,
                    )
        for execution, source in (("test_double", "governed_source"),
                                  ("provider", "test_double")):
            with self.subTest(execution=execution, source=source):
                plan = compile_prepared_job(
                    job_request, context, now=NOW, execution_provenance=execution,
                    source_provenance=source,
                )
                self.assertEqual(plan.execution_provenance, execution)
                self.assertEqual(plan.source_provenance, source)

        with self.assertRaises(ResearchContractError):
            compile_prepared_job(
                job_request, context, now=NOW, execution_provenance="unknown",
                source_provenance="unknown",
            )


class PreparedClosedReceiptAndArtifactContractTests(TestCase):
    def _closed_bundle(self):
        authority, source, source_request, snapshot, job_request, _, context = prepared_context_for()
        plan = compile_prepared_job(
            job_request, context, now=NOW, execution_provenance="test_double",
            source_provenance="test_double",
        )
        evidence = tuple(sorted(snapshot.evidence, key=lambda item: (
            item.observation.reference.obligation_id,
            item.observation.reference.evidence_id,
        )))
        findings = []
        for index, root in enumerate(plan.root_obligation_ids):
            accepted = next((item for item in evidence
                             if item.observation.reference.obligation_id == root), None)
            if accepted is not None:
                findings.append(ResearchFinding(
                    finding_id=f"fact-{index + 1}",
                    obligation_id=root,
                    kind="fact",
                    text=accepted.observation.text,
                    evidence_ids=(accepted.observation.reference.evidence_id,),
                    value=accepted.observation.value,
                ))
        findings = tuple(findings)
        missing = tuple(root for root in plan.root_obligation_ids
                        if root not in {finding.obligation_id for finding in findings})
        closed_hash = canonical_closed_evidence_hash(evidence)
        common = {
            "run_id": RUN_ID,
            "request_hash": plan.request_hash,
            "plan_version": plan.version,
            "plan_content_hash": plan.plan_content_hash,
            "preparation_binding": plan.preparation_binding,
            "binding_hash": plan.preparation_binding.binding_hash,
            "closed_evidence_hash": closed_hash,
            "source_missing_obligations": plan.source_missing_obligations,
            "execution_provenance": "test_double",
            "source_provenance": "test_double",
        }
        load_receipt = ResearchClosedReceipt(
            step_id="load-prepared", attempt_id=LOAD_ATTEMPT_ID, evidence=evidence, findings=(),
            usage=ResearchUsage(tool_calls=1), provider_calls=0, **common,
        )
        finalize_receipt = ResearchClosedReceipt(
            step_id="finalize", attempt_id=FINALIZE_ATTEMPT_ID, evidence=(), findings=findings,
            usage=ResearchUsage(llm_calls=1, input_tokens=32, output_tokens=24),
            provider_calls=0, **common,
        )
        artifact_evidence = evidence
        if artifact_evidence:
            # Keep a shorter original grant than the preparation lifetime so
            # the source-grant expiry ceiling is tested independently.
            shorter_grant = NOW + timedelta(hours=12)
            artifact_evidence = tuple(
                replace(item, grant=replace(item.grant, valid_until=shorter_grant))
                for item in evidence
            )
            evidence_by_id = {
                item.observation.reference.evidence_id: item for item in artifact_evidence
            }
            findings = tuple(replace(
                finding,
                text=evidence_by_id[finding.evidence_ids[0]].observation.text,
                value=evidence_by_id[finding.evidence_ids[0]].observation.value,
            ) for finding in findings)
        grant_deadlines = [item.grant.valid_until for item in artifact_evidence]
        artifact_expiry = min([snapshot.expires_at, *grant_deadlines]) if grant_deadlines else snapshot.expires_at
        artifact = ResearchPreparedArtifactManifest(
            run_id=RUN_ID,
            request_hash=plan.request_hash,
            plan_version=plan.version,
            plan_content_hash=plan.plan_content_hash,
            as_of=source_request.as_of,
            answer_state="full" if not missing else ("partial" if findings else "insufficient"),
            findings=findings,
            evidence=artifact_evidence,
            missing_obligations=missing,
            source_missing_obligations=plan.source_missing_obligations,
            limitations=("Synthetic source and synthesis; usage is simulated.",),
            model_version=TEST_DOUBLE_MODEL_VERSION,
            fixture=True,
            policy_version=EVIDENCE_POLICY,
            validator_version=VALIDATOR_VERSION,
            preparation_binding=plan.preparation_binding,
            binding_hash=plan.preparation_binding.binding_hash,
            closed_evidence_hash=canonical_closed_evidence_hash(artifact_evidence),
            finalization_mode=plan.finalization_mode,
            execution_provenance="test_double",
            source_provenance="test_double",
            provider_calls=0,
            prepared_expires_at=snapshot.expires_at,
            expires_at=artifact_expiry,
        )
        return snapshot, plan, load_receipt, finalize_receipt, artifact

    def test_all_native_dto_schemas_match_parsers_for_v1_and_v2_source_requests(self):
        schema = json.loads(PREPARED_JOB_SCHEMA_PATH.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        _, v2_plan, load_receipt, _, artifact = self._closed_bundle()
        self.assertEqual(schema["$ref"], "#/$defs/job_request_v2")
        job_payload = prepared_job_payload()
        Draft202012Validator(schema, format_checker=FormatChecker()).validate(job_payload)
        job_with_internal_fields = {**job_payload, "authority": {"tenant_id": "client-controlled"}}
        with self.assertRaises(Exception):
            Draft202012Validator(schema, format_checker=FormatChecker()).validate(job_with_internal_fields)

        v1_authority, _, v1_source, v1_request, _ = source_fixture()
        v1_snapshot = prepare_evidence(v1_request, v1_authority, v1_source, clock=lambda: NOW)
        v1_job = ResearchPreparedJobRequest(
            request_id="schema-v1-job", idempotency_key="schema-v1-key",
            preparation_id=v1_snapshot.preparation_id,
            preparation_content_hash=v1_snapshot.content_hash,
        )
        v1_context = load_prepared_context(
            SnapshotReadPort(v1_snapshot), v1_job, v1_authority, v1_source, clock=lambda: NOW,
        )
        v1_plan = compile_prepared_job(
            v1_job, v1_context, now=NOW, execution_provenance="test_double",
            source_provenance="test_double",
        )
        self.assertEqual(v1_plan.preparation_binding.original_preparation_schema, "research-preparation/v1")
        self.assertEqual(v2_plan.preparation_binding.original_preparation_schema, "research-preparation/v2")

        definitions = {
            "job_request_v2": (ResearchPreparedJobRequest.from_dict(prepared_job_payload()),
                                ResearchPreparedJobRequest.from_dict),
            "binding_v2": (v2_plan.preparation_binding, PreparationBinding.from_dict),
            "prepared_plan_v2": (v2_plan, ResearchPreparedPlan.from_dict),
            "closed_receipt_v2": (load_receipt, ResearchClosedReceipt.from_dict),
            "prepared_artifact_v2": (artifact, ResearchPreparedArtifactManifest.from_dict),
        }
        ref_validator = lambda name: Draft202012Validator({
            "$schema": schema["$schema"],
            "$defs": schema["$defs"],
            "$ref": f"#/$defs/{name}",
        }, format_checker=FormatChecker())

        for plan in (v1_plan, v2_plan):
            payload = plan.to_dict()
            definition = schema["$defs"]["prepared_plan_v2"]
            self.assertEqual(set(definition["properties"]), set(payload))
            self.assertEqual(set(definition["required"]), set(payload))
            self.assertIs(definition["additionalProperties"], False)
            ref_validator("prepared_plan_v2").validate(payload)
            self.assertEqual(ResearchPreparedPlan.from_dict(payload), plan)

        for name, (dto, parser) in definitions.items():
            payload = dto.to_dict()
            definition = schema["$defs"][name]
            with self.subTest(definition=name):
                self.assertEqual(set(definition["properties"]), set(payload))
                self.assertEqual(set(definition["required"]), set(payload))
                self.assertIs(definition["additionalProperties"], False)
                ref_validator(name).validate(payload)
                self.assertEqual(parser(payload), dto)

                invalid = deepcopy(payload)
                invalid["unexpected_client_field"] = "forbidden"
                with self.assertRaises(Exception):
                    ref_validator(name).validate(invalid)
                with self.assertRaises(ResearchContractError):
                    parser(invalid)

        artifact_validator = ref_validator("prepared_artifact_v2")
        _, _, _, _, test_double_artifact = self._closed_bundle()
        provider_artifact = replace(
            test_double_artifact,
            execution_provenance="provider",
            source_provenance="governed_source",
            provider_calls=1,
            model_version="provider-model-v1",
            fixture=False,
        )
        artifact_validator.validate(provider_artifact.to_dict())
        provider_claims_fixture = provider_artifact.to_dict()
        provider_claims_fixture["fixture"] = True
        with self.assertRaises(Exception):
            artifact_validator.validate(provider_claims_fixture)
        with self.assertRaises(ResearchContractError):
            ResearchPreparedArtifactManifest.from_dict(provider_claims_fixture)
        test_double_without_fixture = test_double_artifact.to_dict()
        test_double_without_fixture["fixture"] = False
        with self.assertRaises(Exception):
            artifact_validator.validate(test_double_without_fixture)
        with self.assertRaises(ResearchContractError):
            ResearchPreparedArtifactManifest.from_dict(test_double_without_fixture)
        noncanonical_run_id = test_double_artifact.to_dict()
        noncanonical_run_id["run_id"] = RUN_ID.upper()
        with self.assertRaises(Exception):
            artifact_validator.validate(noncanonical_run_id)
        with self.assertRaises(ResearchContractError):
            ResearchPreparedArtifactManifest.from_dict(noncanonical_run_id)

    def test_closed_receipts_roundtrip_bind_plan_binding_evidence_and_one_llm(self):
        snapshot, plan, load_receipt, finalize_receipt, _ = self._closed_bundle()
        self.assertTrue(all(not item.grant.fixture for item in snapshot.evidence))
        self.assertTrue(all(item.observation.reference.source_kind != "fixture"
                            for item in snapshot.evidence))
        self.assertEqual(load_receipt.schema_version, "research-closed-receipt/v2")
        self.assertEqual(load_receipt.evidence, tuple(sorted(snapshot.evidence, key=lambda item: (
            item.observation.reference.obligation_id,
            item.observation.reference.evidence_id,
        ))))
        self.assertEqual(load_receipt.findings, ())
        self.assertEqual(load_receipt.usage, ResearchUsage(tool_calls=1))
        self.assertEqual(finalize_receipt.evidence, ())
        self.assertEqual(finalize_receipt.usage.llm_calls, 1)
        self.assertEqual(finalize_receipt.provider_calls, 0)
        for receipt in (load_receipt, finalize_receipt):
            with self.subTest(step=receipt.step_id):
                wire = receipt.to_dict()
                self.assertEqual(ResearchClosedReceipt.from_dict(wire), receipt)
                self.assertEqual(ResearchClosedReceipt.from_json(json.dumps(wire)), receipt)
                self.assertEqual(receipt.request_hash, plan.request_hash)
                self.assertEqual(receipt.plan_content_hash, plan.plan_content_hash)
                self.assertEqual(receipt.binding_hash, plan.preparation_binding.binding_hash)
                self.assertEqual(receipt.run_id, RUN_ID)
                self.assertEqual(receipt.attempt_id, LOAD_ATTEMPT_ID if receipt.step_id == "load-prepared"
                                 else FINALIZE_ATTEMPT_ID)

        bad_binding = load_receipt.to_dict()
        bad_binding["binding_hash"] = "f" * 64
        with self.assertRaises(ResearchContractError):
            ResearchClosedReceipt.from_dict(bad_binding)
        bad_digest = load_receipt.to_dict()
        bad_digest["closed_evidence_hash"] = "f" * 64
        with self.assertRaises(ResearchContractError):
            ResearchClosedReceipt.from_dict(bad_digest)
        bad_final_usage = finalize_receipt.to_dict()
        bad_final_usage["usage"]["llm_calls"] = 2
        with self.assertRaises(ResearchContractError):
            ResearchClosedReceipt.from_dict(bad_final_usage)
        bad_load_evidence = load_receipt.to_dict()
        bad_load_evidence["evidence"].pop()
        with self.assertRaises(ResearchContractError):
            ResearchClosedReceipt.from_dict(bad_load_evidence)
        bad_final_evidence = finalize_receipt.to_dict()
        bad_final_evidence["evidence"] = load_receipt.to_dict()["evidence"]
        with self.assertRaises(ResearchContractError):
            ResearchClosedReceipt.from_dict(bad_final_evidence)
        for key in ("run_id", "attempt_id"):
            bad_identity = finalize_receipt.to_dict()
            bad_identity[key] = "not-a-canonical-uuid"
            with self.subTest(identity=key):
                with self.assertRaises(ResearchContractError):
                    ResearchClosedReceipt.from_dict(bad_identity)
            uppercase_identity = finalize_receipt.to_dict()
            uppercase_identity[key] = uppercase_identity[key].upper()
            with self.subTest(identity=f"{key}-uppercase"):
                with self.assertRaises(ResearchContractError):
                    ResearchClosedReceipt.from_dict(uppercase_identity)
        bad_step_key = finalize_receipt.to_dict()
        bad_step_key["unrecognized"] = "must-not-survive"
        with self.assertRaises(ResearchContractError):
            ResearchClosedReceipt.from_dict(bad_step_key)

        nested_duplicate = json.dumps(load_receipt.to_dict(), ensure_ascii=False, separators=(",", ":"))
        binding_id = load_receipt.preparation_binding.preparation_id
        nested_duplicate = nested_duplicate.replace(
            '"preparation_id":"' + binding_id + '",',
            '"preparation_id":"' + binding_id + '","preparation_id":"' + binding_id + '",',
            1,
        )
        with self.assertRaises(ResearchContractError):
            ResearchClosedReceipt.from_json(nested_duplicate)

    def test_artifact_roundtrip_preserves_fixture_provenance_and_rejects_invention(self):
        _, plan, _, _, artifact = self._closed_bundle()
        wire = artifact.to_dict()
        restored = ResearchPreparedArtifactManifest.from_dict(wire)
        self.assertEqual(restored, artifact)
        self.assertEqual(ResearchPreparedArtifactManifest.from_json(json.dumps(wire)), artifact)
        self.assertEqual(artifact.schema_version, "research-artifact/v2")
        self.assertEqual(artifact.content_hash, restored.content_hash)
        self.assertEqual(artifact.policy_version, EVIDENCE_POLICY)
        self.assertEqual(artifact.validator_version, VALIDATOR_VERSION)
        self.assertTrue(artifact.fixture)
        self.assertEqual(artifact.execution_provenance, "test_double")
        self.assertEqual(artifact.source_provenance, "test_double")
        self.assertEqual(artifact.model_version, TEST_DOUBLE_MODEL_VERSION)
        self.assertEqual(artifact.provider_calls, 0)
        self.assertEqual(artifact.closed_evidence_hash,
                         canonical_closed_evidence_hash(artifact.evidence))
        self.assertEqual(artifact.binding_hash, plan.preparation_binding.binding_hash)

        mutations = []
        invented_text = deepcopy(wire)
        invented_text["findings"][0]["text"] = "A factual claim absent from the cited source."
        mutations.append(invented_text)
        foreign_citation = deepcopy(wire)
        foreign_citation["findings"][0]["evidence_ids"] = ["evidence-outside-closed-set"]
        mutations.append(foreign_citation)
        foreign_obligation = deepcopy(wire)
        foreign_obligation["findings"][0]["obligation_id"] = "metric:OTHER:total_assets"
        mutations.append(foreign_obligation)
        bad_binding_hash = deepcopy(wire)
        bad_binding_hash["binding_hash"] = "f" * 64
        mutations.append(bad_binding_hash)
        bad_evidence_hash = deepcopy(wire)
        bad_evidence_hash["closed_evidence_hash"] = "f" * 64
        mutations.append(bad_evidence_hash)
        false_fixture = deepcopy(wire)
        false_fixture["fixture"] = False
        mutations.append(false_fixture)
        invalid_run_id = deepcopy(wire)
        invalid_run_id["run_id"] = "run-id-not-a-uuid"
        mutations.append(invalid_run_id)
        uppercase_run_id = deepcopy(wire)
        uppercase_run_id["run_id"] = uppercase_run_id["run_id"].upper()
        mutations.append(uppercase_run_id)
        unknown_field = deepcopy(wire)
        unknown_field["client_supplied_authority"] = "must-not-survive"
        mutations.append(unknown_field)
        for candidate in mutations:
            with self.subTest(candidate=candidate):
                with self.assertRaises(ResearchContractError):
                    ResearchPreparedArtifactManifest.from_dict(candidate)

        provider_with_false_fixture = replace(
            artifact,
            execution_provenance="provider",
            source_provenance="governed_source",
            provider_calls=1,
            model_version="provider-model-v1",
            fixture=False,
        )
        self.assertFalse(provider_with_false_fixture.fixture)
        with self.assertRaises(ResearchContractError):
            replace(provider_with_false_fixture, fixture=True)

        nested_duplicate = json.dumps(wire, ensure_ascii=False, separators=(",", ":"))
        binding_id = artifact.preparation_binding.preparation_id
        nested_duplicate = nested_duplicate.replace(
            '"preparation_id":"' + binding_id + '",',
            '"preparation_id":"' + binding_id + '","preparation_id":"' + binding_id + '",',
            1,
        )
        with self.assertRaises(ResearchContractError):
            ResearchPreparedArtifactManifest.from_json(nested_duplicate)

    def test_artifact_expiry_is_bounded_by_preparation_and_each_original_grant(self):
        snapshot, _, _, _, artifact = self._closed_bundle()
        self.assertEqual(artifact.prepared_expires_at, snapshot.expires_at)
        self.assertLessEqual(artifact.expires_at, artifact.prepared_expires_at)
        self.assertTrue(all(artifact.expires_at <= item.grant.valid_until for item in artifact.evidence))

        late_for_preparation = artifact.to_dict()
        late_for_preparation["expires_at"] = (artifact.prepared_expires_at + timedelta(microseconds=1)).isoformat()
        with self.assertRaises(ResearchContractError):
            ResearchPreparedArtifactManifest.from_dict(late_for_preparation)

        if artifact.evidence:
            shortest_grant = min(item.grant.valid_until for item in artifact.evidence)
            self.assertLess(shortest_grant, artifact.prepared_expires_at)
            late_for_grant = artifact.to_dict()
            late_for_grant["expires_at"] = (shortest_grant + timedelta(microseconds=1)).isoformat()
            with self.assertRaises(ResearchContractError):
                ResearchPreparedArtifactManifest.from_dict(late_for_grant)

    def test_empty_artifact_keeps_every_source_gap_and_prep_expiry(self):
        objectives, entities = ("dividends_paid", "net_revenue"), ("SSI", "ABC")
        _, source, source_request, snapshot, job_request, _, context = prepared_context_for(
            objectives, entities, rows=[],
        )
        plan = compile_prepared_job(
            job_request, context, now=NOW, execution_provenance="test_double",
            source_provenance="test_double",
        )
        artifact = ResearchPreparedArtifactManifest(
            run_id="d0000000-0000-4000-8000-000000000002",
            request_hash=plan.request_hash,
            plan_version=plan.version,
            plan_content_hash=plan.plan_content_hash,
            as_of=source_request.as_of,
            answer_state="insufficient",
            findings=(),
            evidence=(),
            missing_obligations=plan.root_obligation_ids,
            source_missing_obligations=plan.source_missing_obligations,
            limitations=("Synthetic source and synthesis; usage is simulated.",),
            model_version=TEST_DOUBLE_MODEL_VERSION,
            fixture=True,
            policy_version=EVIDENCE_POLICY,
            validator_version=VALIDATOR_VERSION,
            preparation_binding=plan.preparation_binding,
            binding_hash=plan.preparation_binding.binding_hash,
            closed_evidence_hash=canonical_closed_evidence_hash(()),
            finalization_mode=plan.finalization_mode,
            execution_provenance="test_double",
            source_provenance="test_double",
            provider_calls=0,
            prepared_expires_at=snapshot.expires_at,
            expires_at=snapshot.expires_at,
        )
        self.assertEqual(len(artifact.missing_obligations), 8)
        self.assertEqual(artifact.source_missing_obligations, snapshot.missing_obligations)
        self.assertEqual(artifact.prepared_expires_at, snapshot.expires_at)
        self.assertEqual(artifact.expires_at, snapshot.expires_at)

        erased_source_gaps = artifact.to_dict()
        erased_source_gaps["missing_obligations"] = []
        with self.assertRaises(ResearchContractError):
            ResearchPreparedArtifactManifest.from_dict(erased_source_gaps)
        fallback_expiry = artifact.to_dict()
        fallback_expiry["expires_at"] = (snapshot.expires_at + timedelta(days=1)).isoformat()
        with self.assertRaises(ResearchContractError):
            ResearchPreparedArtifactManifest.from_dict(fallback_expiry)

    def test_receipt_and_artifact_reject_more_than_128_findings(self):
        _, _, _, finalize_receipt, artifact = self._closed_bundle()
        base = artifact.findings[0]
        too_many = tuple(replace(base, finding_id=f"fact-overflow-{index:03d}")
                         for index in range(129))
        for build in (
            lambda: replace(finalize_receipt, findings=too_many),
            lambda: replace(artifact, findings=too_many),
        ):
            with self.subTest(builder=build):
                with self.assertRaises(ResearchContractError):
                    build()


def prepared_job_payload_json(**changes):
    payload = prepared_job_payload(**changes)
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
