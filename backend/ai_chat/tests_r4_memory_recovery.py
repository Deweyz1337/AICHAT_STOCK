"""No-database tests for the separately gated R4 memory-recovery extension."""
from __future__ import annotations

import copy
import hashlib
import io
import json
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import r4_memory_diagnostics as diagnostics
import run_r4_memory_recovery as recovery

UTC = timezone.utc
OLD_FIXED_TARGET = datetime(2026, 10, 12, 6, 0, tzinfo=UTC)


def _import_frozen_runner():
    path = ROOT / "scripts" / "run_r4_native_v2_soak.py"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return recovery._load_base_runner(digest)


def _passing_slots():
    slots = []
    for index, tier in enumerate(recovery.REQUIRED_BURST_TIERS):
        families = {}
        for family in recovery.BURST_FAMILIES:
            families[family] = {
                "case_id": f"{family.lower()}-{index + 1:06d}",
                "status": "PASS",
                "tier": tier,
                "reported_distinct_backend_pids": tier,
            }
        slots.append({
            "ordinal": index + 1,
            "expected_tier": tier,
            "tier": tier,
            "started_at_utc": (datetime(2026, 10, 12, tzinfo=UTC)
                               + timedelta(seconds=index * 3600)).isoformat(),
            "elapsed_monotonic_seconds": index * 3600.0,
            "families": families,
        })
    return slots


class MemoryRecoveryPolicyTests(unittest.TestCase):
    def test_recovery_target_is_new_and_requires_the_full_real_profile(self):
        now = datetime(2026, 10, 12, 7, 30, tzinfo=UTC)
        recovery.validate_profile_window(now, now + timedelta(seconds=16_200))
        with self.assertRaises(recovery.RecoveryGateError):
            recovery.validate_profile_window(now, OLD_FIXED_TARGET)
        with self.assertRaises(recovery.RecoveryGateError):
            recovery.validate_profile_window(now, now + timedelta(seconds=16_199))
        with self.assertRaises(recovery.RecoveryGateError):
            recovery.validate_profile_window(now, now + timedelta(seconds=18_001))

    def test_recovery_extension_leaves_old_target_caps_and_case_storage_methods_unchanged(self):
        runner = _import_frozen_runner()
        self.assertEqual(runner.DEFAULT_TARGET_UTC, OLD_FIXED_TARGET)
        self.assertEqual(runner.MAX_CLIENTS, 64)
        self.assertEqual(runner.STARTUP_MIN_AVAILABLE_BYTES, 1024 ** 3)
        self.assertEqual(runner.TIER32_MIN_AVAILABLE_BYTES, 1024 ** 3)
        self.assertEqual(runner.TIER64_MIN_AVAILABLE_BYTES, 1536 * 1024 ** 2)
        self.assertEqual(runner.STEADY_MIN_AVAILABLE_BYTES, 512 * 1024 ** 2)
        self.assertEqual(runner.MAX_PROCESS_WORKING_SET_BYTES, 3 * 1024 ** 3)
        self.assertEqual(runner.MAX_OUTPUT_BYTES, 1024 ** 3)
        recovery_class = recovery.make_recovery_supervisor_class(runner)
        self.assertIs(recovery_class._record_case, runner.RunSupervisor._record_case)
        self.assertIs(recovery_class._remember_completed, runner.RunSupervisor._remember_completed)

    def test_profile_rejects_explicit_source_binding_scope_drift(self):
        self.assertEqual(len(recovery.OLD_SOURCE_PATHS), 13)
        self.assertEqual(len(recovery.NEW_SOURCE_PATHS), 3)
        self.assertEqual(len(recovery.EXPECTED_SOURCE_PATHS), 16)
        self.assertIn("scripts/run_r4_native_v2_soak.py", recovery.OLD_SOURCE_PATHS)
        self.assertIn("scripts/run_r4_memory_recovery.py", recovery.NEW_SOURCE_PATHS)
        self.assertNotIn("scripts/r4_native_v2_crash_child.py", recovery.NEW_SOURCE_PATHS)

    def test_unknown_memory_diagnostic_latches_once_without_replacing_first_failure(self):
        class FrozenBase:
            class RunSupervisor:
                pass

        supervisor_type = recovery.make_recovery_supervisor_class(FrozenBase)
        supervisor = object.__new__(supervisor_type)
        supervisor.resource_cap_latched = False
        supervisor.resource_cap_events = []
        supervisor.first_failure = {"family": "existing_resource_failure"}
        supervisor._memory_diagnostic_failure_recorded = False
        supervisor._memory_sample_count = 4
        events = []
        failures = []
        supervisor._best_effort_event = lambda name, data: events.append((name, data))
        supervisor._next_case_id = lambda family: f"{family}-memory-unknown"
        supervisor._record_failure = lambda family, case_id, exc, witness: failures.append(
            (family, case_id, type(exc).__name__, witness)
        )
        sample = {
            "captured_at_utc": "2026-10-12T08:00:00+00:00",
            "elapsed_monotonic_seconds": 60.0,
            "system": {"status": "UNKNOWN"},
            "controller": {"status": "PASS"},
            "owned_postgres": {"status": "UNKNOWN"},
            "errors": [{"component": "owned_postgres"}],
        }
        supervisor._latch_memory_diagnostic_failure(sample)
        supervisor._latch_memory_diagnostic_failure(sample)
        self.assertTrue(supervisor.resource_cap_latched)
        self.assertEqual(len(supervisor.resource_cap_events), 1)
        self.assertEqual(len(events), 1)
        self.assertEqual(len(failures), 1)
        self.assertEqual(supervisor.first_failure, {"family": "existing_resource_failure"})

    def test_ordered_real_hour_ledger_accepts_only_two_families_per_each_slot(self):
        slots = _passing_slots()
        self.assertEqual(recovery.validate_ordered_burst_slots(slots), [])

        missing = slots[:-1]
        self.assertTrue(any("was not run" in item for item in recovery.validate_ordered_burst_slots(missing)))

        accelerated = _passing_slots()
        accelerated[3]["elapsed_monotonic_seconds"] = 10_799.0
        self.assertTrue(any("accelerated" in item for item in recovery.validate_ordered_burst_slots(accelerated)))

        wrong_order = _passing_slots()
        wrong_order[3]["tier"] = 32
        self.assertTrue(any("ordered 64-client" in item for item in recovery.validate_ordered_burst_slots(wrong_order)))

        wrong_pids = _passing_slots()
        wrong_pids[2]["families"][recovery.BURST_FAMILIES[0]]["reported_distinct_backend_pids"] = 31
        self.assertTrue(any("did not pass" in item for item in recovery.validate_ordered_burst_slots(wrong_pids)))

        too_late = _passing_slots()
        too_late[-1]["elapsed_monotonic_seconds"] = 15_840.0
        self.assertTrue(any("six-minute new-effect cutoff" in item
                            for item in recovery.validate_ordered_burst_slots(too_late)))

        duplicate = _passing_slots()
        duplicate[1]["families"][recovery.BURST_FAMILIES[0]]["case_id"] = duplicate[0]["families"][recovery.BURST_FAMILIES[0]]["case_id"]
        self.assertTrue(any("reused" in item for item in recovery.validate_ordered_burst_slots(duplicate)))

    def test_maximum_axis_repeat_requires_distinct_exact_case_ids(self):
        exact = {"status": "PASS", "case_id": "max-1", "detail": {
            "root_count": 12, "objectives": ["dividends_paid", "net_revenue", "total_assets"],
            "entities": ["SSI", "ABC"],
        }}
        duplicate = {**exact, "case_id": "max-1"}
        self.assertEqual(recovery.count_distinct_maximum_axis_successes([exact, duplicate]), 1)
        second = {**exact, "case_id": "max-2"}
        self.assertEqual(recovery.count_distinct_maximum_axis_successes([exact, second]), 2)


class OwnedMemoryIdentityTests(unittest.TestCase):
    def _records(self):
        image = r"C:\Program Files\PostgreSQL\17\bin\postgres.exe"
        return image, {
            "pid": 100,
            "parent_pid": None,
            "image_path": image,
            "creation_filetime": "0000000000000100",
            "status": "PASS",
            "working_set_bytes": 2048,
            "private_bytes": 1024,
            "pagefile_bytes": 512,
        }, [{
            "pid": 101,
            "parent_pid": 100,
            "image_path": image,
            "creation_filetime": "0000000000000110",
            "status": "PASS",
            "working_set_bytes": 4096,
            "private_bytes": 2048,
            "pagefile_bytes": 1024,
        }]

    def test_postmaster_and_backend_require_exact_image_creation_and_parent_bindings(self):
        image, postmaster, backends = self._records()
        proof = diagnostics.validate_postgres_process_identities(
            postmaster=postmaster, backend_processes=backends, expected_image=Path(image),
            minimum_creation_filetime="0000000000000100",
        )
        self.assertEqual(proof["status"], "PASS")
        self.assertEqual(proof["postmaster_pid"], 100)
        self.assertEqual(proof["backend_pids"], [101])

        bad_creation = [dict(backends[0], creation_filetime="0000000000000099")]
        with self.assertRaises(diagnostics.DiagnosticsError):
            diagnostics.validate_postgres_process_identities(
                postmaster=postmaster, backend_processes=bad_creation, expected_image=Path(image),
                minimum_creation_filetime="0000000000000100",
            )

        bad_parent = [dict(backends[0], parent_pid=999)]
        with self.assertRaises(diagnostics.DiagnosticsError):
            diagnostics.validate_postgres_process_identities(
                postmaster=postmaster, backend_processes=bad_parent, expected_image=Path(image),
            )

        bad_image = [dict(backends[0], image_path=r"C:\Other\postgres.exe")]
        with self.assertRaises(diagnostics.DiagnosticsError):
            diagnostics.validate_postgres_process_identities(
                postmaster=postmaster, backend_processes=bad_image, expected_image=Path(image),
            )

        duplicate_pid = [dict(backends[0], pid=100, parent_pid=100)]
        with self.assertRaises(diagnostics.DiagnosticsError):
            diagnostics.validate_postgres_process_identities(
                postmaster=postmaster, backend_processes=duplicate_pid, expected_image=Path(image),
            )

    def test_backend_cannot_predate_its_postmaster_even_when_both_postdate_run_start(self):
        image, postmaster, backends = self._records()
        earlier_backend = [dict(backends[0], creation_filetime="00000000000000f0")]
        self.assertGreaterEqual(int(earlier_backend[0]["creation_filetime"], 16), 0x80)
        self.assertGreaterEqual(int(postmaster["creation_filetime"], 16), 0x80)
        with self.assertRaisesRegex(diagnostics.DiagnosticsError, "predates its bound owned postmaster"):
            diagnostics.validate_postgres_process_identities(
                postmaster=postmaster, backend_processes=earlier_backend,
                expected_image=Path(image), minimum_creation_filetime="0000000000000080",
            )

    def test_unknown_per_process_metrics_never_become_zero_memory(self):
        _image, postmaster, backends = self._records()
        self.assertEqual(diagnostics.summarize_process_memory([postmaster, *backends])["private_bytes"], 3072)
        unknown = dict(backends[0], private_bytes=None)
        result = diagnostics.summarize_process_memory([postmaster, unknown])
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertIsNone(result["private_bytes"])

    def test_postmaster_pid_file_binds_database_data_directory_and_port(self):
        # Parsing is deliberately independent of a live/created cluster. The
        # identity is a normalized absolute path, subsequently cross-checked
        # against the parent's ordinary contained pgdata directory before any
        # process handle is opened.
        data_dir = ROOT
        content = f"100\n{data_dir}\n1\n54321\n"
        parsed = diagnostics.parse_postmaster_pid_file(
            content, expected_data_directory=data_dir, expected_port=54321,
        )
        self.assertEqual(parsed["pid"], 100)
        self.assertEqual(parsed["start_time_unix_seconds"], 1)
        self.assertEqual(Path(parsed["data_directory"]), data_dir)
        with self.assertRaises(diagnostics.DiagnosticsError):
            diagnostics.parse_postmaster_pid_file(
                content, expected_data_directory=data_dir, expected_port=54322,
            )
        with self.assertRaises(diagnostics.DiagnosticsError):
            diagnostics.parse_postmaster_pid_file(
                content, expected_data_directory=data_dir.parent, expected_port=54321,
            )
        with self.assertRaises(diagnostics.DiagnosticsError):
            diagnostics.parse_postmaster_pid_file(
                content.replace("100\n", "0\n", 1),
                expected_data_directory=data_dir, expected_port=54321,
            )

    def test_postmaster_start_time_and_run_latch_bind_creation_identity(self):
        start = int(datetime(2026, 10, 12, tzinfo=UTC).timestamp())
        creation = diagnostics.utc_to_filetime_hex(datetime.fromtimestamp(start, UTC))
        binding = diagnostics.validate_postmaster_start_binding(start, creation)
        self.assertEqual(binding["status"], "PASS")
        self.assertEqual(binding["delta_seconds"], 0)
        with self.assertRaises(diagnostics.DiagnosticsError):
            diagnostics.validate_postmaster_start_binding(start, diagnostics.utc_to_filetime_hex(
                datetime.fromtimestamp(start + 6, UTC),
            ))
        identity = {"pid": 100, "creation_filetime": creation}
        self.assertEqual(diagnostics.bind_stable_postmaster_identity(None, identity), identity)
        with self.assertRaises(diagnostics.DiagnosticsError):
            diagnostics.bind_stable_postmaster_identity(identity, {**identity, "pid": 101})
        with self.assertRaises(diagnostics.DiagnosticsError):
            diagnostics.bind_stable_postmaster_identity(identity, {
                **identity, "creation_filetime": diagnostics.utc_to_filetime_hex(
                    datetime.fromtimestamp(start + 1, UTC),
                ),
            })

    def test_bounded_file_identity_rejects_replace_or_growth(self):
        base = {"st_mode": 0, "st_dev": 2, "st_ino": 4, "st_size": 4,
                "st_mtime_ns": 10, "st_ctime_ns": 11, "st_file_attributes": 0}
        base["st_mode"] = __import__("stat").S_IFREG
        opened = SimpleNamespace(**base)
        changed_inode = SimpleNamespace(**{**base, "st_ino": 5})
        changed_size = SimpleNamespace(**{**base, "st_size": 5})
        signature = diagnostics.validate_stable_file_snapshots(
            opened, opened, opened, content_size=4, maximum_size=16,
        )
        self.assertEqual(signature[1], 4)
        with self.assertRaises(diagnostics.DiagnosticsError):
            diagnostics.validate_stable_file_snapshots(
                opened, opened, changed_inode, content_size=4, maximum_size=16,
            )
        with self.assertRaises(diagnostics.DiagnosticsError):
            diagnostics.validate_stable_file_snapshots(
                opened, opened, changed_size, content_size=4, maximum_size=16,
            )

    def test_bad_or_unknown_database_pid_set_fails_closed_before_open_process(self):
        activity = {"status": "PASS", "database": "r4_isolated", "port": 54321,
                    "max_connections": 80, "backend_pids": list(range(1, 82))}
        pass_system = {"status": "PASS", "physical_available_bytes": 2 * 1024 ** 3,
                       "commit_headroom_bytes": 2 * 1024 ** 3}
        pass_controller = {"status": "PASS", "working_set_bytes": 1, "private_bytes": 1,
                          "pagefile_bytes": 1}
        with mock.patch.object(diagnostics, "system_memory_snapshot", return_value=pass_system), \
                mock.patch.object(diagnostics, "current_process_memory", return_value=pass_controller), \
                mock.patch.object(diagnostics, "_probe_exact_process", side_effect=AssertionError("PID probe must not run")):
            sample = diagnostics.capture_sample(
                run_dir=Path("unused"), runs_root=Path("unused"), expected_port=54321,
                postgres_activity=activity, expected_postgres_image=Path("postgres.exe"),
            )
        self.assertEqual(sample["status"], "UNKNOWN")
        self.assertEqual(sample["owned_postgres"]["status"], "UNKNOWN")
        self.assertIsNone(sample["owned_postgres"]["memory_totals"]["private_bytes"])

        empty_activity = {**activity, "backend_pids": []}
        with mock.patch.object(diagnostics, "system_memory_snapshot", return_value=pass_system), \
                mock.patch.object(diagnostics, "current_process_memory", return_value=pass_controller), \
                mock.patch.object(diagnostics, "_probe_exact_process",
                                  side_effect=AssertionError("empty PID set must fail before opening a process")):
            empty = diagnostics.capture_sample(
                run_dir=Path("unused"), runs_root=Path("unused"), expected_port=54321,
                postgres_activity=empty_activity, expected_postgres_image=Path("postgres.exe"),
            )
        self.assertEqual(empty["owned_postgres"]["status"], "UNKNOWN")

    def test_capture_sample_latches_postmaster_identity_and_rejects_replacement(self):
        start = int(datetime(2026, 10, 12, tzinfo=UTC).timestamp())
        creation = diagnostics.utc_to_filetime_hex(datetime.fromtimestamp(start, UTC))
        image = r"C:\Program Files\PostgreSQL\17\bin\postgres.exe"
        postmaster_id = {"pid": 100, "data_directory": str(ROOT),
                         "start_time_unix_seconds": start, "port": 54321}
        postmaster = {"pid": 100, "parent_pid": None, "image_path": image,
                      "creation_filetime": creation, "status": "PASS",
                      "working_set_bytes": 100, "private_bytes": 80, "pagefile_bytes": 90}
        backend = {"pid": 101, "parent_pid": 100, "image_path": image,
                   "creation_filetime": diagnostics.utc_to_filetime_hex(
                       datetime.fromtimestamp(start + 1, UTC),
                   ), "status": "PASS", "working_set_bytes": 50,
                   "private_bytes": 40, "pagefile_bytes": 45}
        activity = {"status": "PASS", "database": "r4_isolated", "port": 54321,
                    "max_connections": 80, "backend_pids": [101]}
        with mock.patch.object(diagnostics, "system_memory_snapshot", return_value={
                    "status": "PASS", "physical_available_bytes": 2 * 1024 ** 3,
                    "commit_headroom_bytes": 2 * 1024 ** 3}), \
                mock.patch.object(diagnostics, "current_process_memory", return_value={
                    "status": "PASS", "working_set_bytes": 10, "private_bytes": 8,
                    "pagefile_bytes": 9}), \
                mock.patch.object(diagnostics, "_read_postmaster_identity", return_value=postmaster_id), \
                mock.patch.object(diagnostics, "_probe_exact_process", side_effect=[postmaster, backend]):
            first = diagnostics.capture_sample(
                run_dir=ROOT, runs_root=ROOT.parent, expected_port=54321,
                postgres_activity=activity, expected_postgres_image=Path(image),
            )
        self.assertEqual(first["owned_postgres"]["status"], "PASS")
        expected = first["owned_postgres"]["postmaster_identity"]
        with mock.patch.object(diagnostics, "system_memory_snapshot", return_value={
                    "status": "PASS", "physical_available_bytes": 2 * 1024 ** 3,
                    "commit_headroom_bytes": 2 * 1024 ** 3}), \
                mock.patch.object(diagnostics, "current_process_memory", return_value={
                    "status": "PASS", "working_set_bytes": 10, "private_bytes": 8,
                    "pagefile_bytes": 9}), \
                mock.patch.object(diagnostics, "_read_postmaster_identity", return_value=postmaster_id), \
                mock.patch.object(diagnostics, "_probe_exact_process",
                                  side_effect=[{**postmaster, "creation_filetime": backend["creation_filetime"]}, backend]):
            replaced = diagnostics.capture_sample(
                run_dir=ROOT, runs_root=ROOT.parent, expected_port=54321,
                postgres_activity=activity, expected_postgres_image=Path(image),
                expected_postmaster_identity=expected,
            )
        self.assertEqual(replaced["owned_postgres"]["status"], "UNKNOWN")

    def test_missing_database_identity_is_unknown_but_startup_not_run_is_explicit(self):
        system = {"status": "PASS", "physical_available_bytes": 2 * 1024 ** 3,
                  "commit_headroom_bytes": 2 * 1024 ** 3}
        controller = {"status": "PASS", "working_set_bytes": 1, "private_bytes": 1,
                      "pagefile_bytes": 1}
        common = {
            "run_dir": ROOT, "runs_root": ROOT.parent, "expected_port": 54321,
            "expected_postgres_image": Path("postgres.exe"),
        }
        with mock.patch.object(diagnostics, "system_memory_snapshot", return_value=system), \
                mock.patch.object(diagnostics, "current_process_memory", return_value=controller), \
                mock.patch.object(diagnostics, "_probe_exact_process",
                                  side_effect=AssertionError("database identity is not proven")):
            missing = diagnostics.capture_sample(
                **common, postgres_activity={"status": None},
            )
            startup = diagnostics.capture_sample(
                **common, postgres_activity={"status": "NOT_RUN"},
            )
        self.assertEqual(missing["status"], "UNKNOWN")
        self.assertEqual(missing["owned_postgres"]["status"], "UNKNOWN")
        self.assertEqual(startup["status"], "PASS")
        self.assertEqual(startup["owned_postgres"]["status"], "NOT_RUN")


class RecoverySupervisorRuntimeTests(unittest.TestCase):
    def _make_sample(self, *, available=2 * 1024 ** 3, total_private=2048,
                     postmaster_private=1024, controller_ws=100,
                     controller_status="PASS"):
        return {
            "schema_version": diagnostics.SCHEMA_VERSION,
            "status": "PASS",
            "captured_at_utc": datetime.now(UTC).isoformat(),
            "elapsed_monotonic_seconds": 1.0,
            "system": {"status": "PASS", "physical_available_bytes": available,
                       "commit_headroom_bytes": 2 * 1024 ** 3},
            "controller": {"status": controller_status, "working_set_bytes": controller_ws,
                           "private_bytes": 80, "pagefile_bytes": 90},
            "owned_postgres": {
                "status": "PASS",
                "postmaster_identity": {"pid": 100, "creation_filetime": "0000000000000100"},
                "postmaster": {"working_set_bytes": 500, "private_bytes": postmaster_private},
                "memory_totals": {"status": "PASS", "process_count": 2,
                                  "working_set_bytes": 700, "private_bytes": total_private,
                                  "pagefile_bytes": 600},
            },
            "errors": [],
        }

    def _supervisor(self, samples, *, capture_delay=0.0):
        class FrozenBase:
            P5_RUNS_ROOT = ROOT.parent
            PG_BIN = Path("C:/Program Files/PostgreSQL/17/bin")
            SoakError = RuntimeError
            MAX_PROCESS_WORKING_SET_BYTES = 3 * 1024 ** 3
            STARTUP_MIN_AVAILABLE_BYTES = 1024 ** 3
            STEADY_MIN_AVAILABLE_BYTES = 512 * 1024 ** 2

            @staticmethod
            def _required_available_for_burst_tier(tier):
                return (1024 ** 3) if tier == 32 else (1536 * 1024 ** 2)

            class RunSupervisor:
                def _resource_snapshot(self, *, startup=False):
                    return {"postgres_activity": {
                        "status": "PASS", "database": "r4_isolated", "port": 54321,
                        "max_connections": 80, "backend_pids": [101],
                    }}

                def _run_fresh_cycle(self, cycle_index):
                    self.effect_calls += 1

        supervisor_type = recovery.make_recovery_supervisor_class(FrozenBase)
        supervisor = object.__new__(supervisor_type)

        def capture_sample(**_kwargs):
            if capture_delay:
                recovery.time.sleep(capture_delay)
            return copy.deepcopy(samples.pop(0))

        supervisor._diagnostics = SimpleNamespace(
            capture_sample=capture_sample,
            utc_to_filetime_hex=lambda _value: "0000000000000100",
        )
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        supervisor._telemetry_path = Path(temp.name) / "memory_samples.jsonl"
        supervisor._telemetry_stream = supervisor._telemetry_path.open("x+b")
        supervisor._telemetry_identity = recovery._stream_identity(supervisor._telemetry_stream)[:2]
        self.addCleanup(lambda: supervisor._close_telemetry_safely())
        supervisor._telemetry_size = 0
        supervisor._telemetry_problem = None
        supervisor._memory_sample_lock = threading.Lock()
        supervisor._last_memory_sample_mono = None
        supervisor._last_memory_sample = None
        supervisor._expected_postmaster_identity = None
        supervisor._first_postgres_memory_sample = False
        supervisor._memory_sample_count = 0
        supervisor._memory_unknown_count = 0
        supervisor._memory_postgres_sample_count = 0
        supervisor._memory_min_physical_available = None
        supervisor._memory_min_commit_headroom = None
        supervisor._memory_peak_controller_ws = 0
        supervisor._memory_peak_controller_private = 0
        supervisor._memory_peak_postmaster_ws = 0
        supervisor._memory_peak_postmaster_private = 0
        supervisor._memory_peak_postgres_ws_total = 0
        supervisor._memory_peak_postgres_private_total = 0
        supervisor._memory_first_controller = None
        supervisor._memory_first_postgres = None
        supervisor._memory_last_controller = None
        supervisor._memory_last_postgres = None
        supervisor._memory_diagnostic_failure_recorded = False
        supervisor._controller_working_set_cap_recorded = False
        supervisor.recovery_burst_slots = []
        supervisor._telemetry_path.parent.mkdir(parents=True, exist_ok=True)
        supervisor.run_dir = ROOT
        supervisor.port = 54321
        supervisor.environment = {}
        supervisor.approval = {}
        supervisor.target = datetime.now(UTC) + timedelta(hours=6)
        supervisor.case_cutoff_utc = supervisor.target - timedelta(minutes=6)
        supervisor.actual_started_utc = datetime.now(UTC)
        supervisor.started_monotonic = recovery.time.monotonic()
        supervisor.postgres_started = True
        supervisor.resource_cap_latched = False
        supervisor._last_recovery_burst_started_mono = None
        supervisor.resource_cap_events = []
        supervisor.first_failure = None
        supervisor.stop_requested = threading.Event()
        supervisor.runtime_effects_suppressed = False
        supervisor.clock_drift_detected = False
        supervisor.completed_watch = {}
        supervisor.family_results = {}
        supervisor.families = {}
        supervisor.unknown_terminal_watches = {}
        supervisor.long_age_cases = []
        supervisor.v1_sentinel_watches = []
        supervisor.effect_calls = 0
        supervisor.not_run_rows = []
        supervisor._best_effort_event = lambda *_args, **_kwargs: None
        supervisor._record_failure = lambda *_args, **_kwargs: None
        supervisor._check_runtime_stop = lambda: None
        supervisor.update_progress = lambda: None
        supervisor._next_case_id = lambda family: f"{family}-test"
        supervisor.record_not_run = lambda family, detail: supervisor.not_run_rows.append((family, detail))
        return supervisor

    def test_telemetry_constructor_closes_open_handle_and_preserves_first_error(self):
        class FrozenBase:
            class RunSupervisor:
                def __init__(self, **_kwargs):
                    pass

        supervisor_type = recovery.make_recovery_supervisor_class(FrozenBase)
        original_identity = recovery._stream_identity
        for failure_kind in ("identity", "fsync"):
            with self.subTest(failure_kind=failure_kind), tempfile.TemporaryDirectory(dir=ROOT) as temp:
                telemetry_path = Path(temp) / "memory_samples.jsonl"
                opened_streams = []

                def observe_stream(stream, captured=opened_streams):
                    captured.append(stream)
                    return original_identity(stream)

                failure = (recovery.RecoveryGateError("injected telemetry identity failure")
                           if failure_kind == "identity" else OSError("injected telemetry fsync failure"))
                with mock.patch.object(recovery, "_stream_identity", side_effect=observe_stream):
                    if failure_kind == "identity":
                        identity_calls = []

                        def identity_side_effect(*_args, calls=identity_calls, injected=failure, **_kwargs):
                            if not calls:
                                calls.append(True)
                                return
                            raise injected

                        with (
                            mock.patch.object(
                                recovery, "_ordinary_telemetry_identity", side_effect=identity_side_effect,
                            ) as path_identity,
                            self.assertRaises(type(failure)) as raised,
                        ):
                            supervisor_type(
                                diagnostics=SimpleNamespace(),
                                run_id="00000000-0000-0000-0000-000000000001",
                                run_dir=Path(temp), port=54321, environment={}, approval={},
                                target=datetime.now(UTC), telemetry_path=telemetry_path,
                            )
                        self.assertEqual(path_identity.call_count, 2)
                    else:
                        with (
                            mock.patch.object(recovery.os, "fsync", side_effect=failure),
                            self.assertRaises(type(failure)) as raised,
                        ):
                            supervisor_type(
                                diagnostics=SimpleNamespace(),
                                run_id="00000000-0000-0000-0000-000000000001",
                                run_dir=Path(temp), port=54321, environment={}, approval={},
                                target=datetime.now(UTC), telemetry_path=telemetry_path,
                            )
                self.assertIs(raised.exception, failure)
                self.assertEqual(len(opened_streams), 1)
                self.assertTrue(opened_streams[0].closed)

    def test_first_and_later_pass_postgres_samples_use_actual_resource_snapshot_path(self):
        supervisor = self._supervisor([
            self._make_sample(total_private=2048, postmaster_private=1024),
            self._make_sample(total_private=4096, postmaster_private=2048),
        ])
        supervisor._resource_snapshot()
        self.assertEqual(supervisor._memory_postgres_sample_count, 1)
        self.assertEqual(supervisor._memory_peak_postgres_private_total, 2048)
        self.assertEqual(supervisor._expected_postmaster_identity["pid"], 100)

        supervisor._last_memory_sample_mono = recovery.time.monotonic() - 61
        supervisor._resource_snapshot()
        self.assertEqual(supervisor._memory_postgres_sample_count, 2)
        self.assertEqual(supervisor._memory_peak_postgres_private_total, 4096)
        summary = supervisor._memory_diagnostics_summary()
        self.assertEqual(summary["status"], "PASS")
        self.assertEqual(summary["telemetry_bytes"], supervisor._telemetry_size)
        self.assertIsNotNone(summary["telemetry_sha256"])
        self.assertTrue(supervisor._telemetry_stream.closed)

    def test_delayed_fresh_memory_capture_latches_below_floor_before_any_case_effect(self):
        sample = self._make_sample(available=400 * 1024 ** 2)
        supervisor = self._supervisor([sample], capture_delay=0.01)
        supervisor._run_fresh_cycle(0)
        self.assertEqual(supervisor.effect_calls, 0)
        self.assertTrue(supervisor.resource_cap_latched)
        self.assertEqual(len(supervisor.not_run_rows), 1)
        self.assertEqual(supervisor.not_run_rows[0][0], "P5_01_fresh_full_partial_empty")
        self.assertEqual(supervisor.first_failure["family"], "resource_cap")

    def test_inherited_read_snapshot_latches_steady_and_startup_floors(self):
        steady = self._supervisor([
            self._make_sample(available=600 * 1024 ** 2),
            self._make_sample(available=400 * 1024 ** 2),
        ])
        steady._resource_snapshot()
        self.assertFalse(steady.resource_cap_latched)
        steady._resource_snapshot(force_memory_sample=True)
        self.assertTrue(steady.resource_cap_latched)
        self.assertEqual(steady.resource_cap_events[-1]["required_available_bytes"], 512 * 1024 ** 2)

        startup = self._supervisor([self._make_sample(available=900 * 1024 ** 2)])
        startup._resource_snapshot(startup=True)
        self.assertTrue(startup.resource_cap_latched)
        self.assertEqual(startup.resource_cap_events[-1]["required_available_bytes"], 1024 ** 3)

    def test_fresh_controller_sample_above_cap_latches_over_under_cap_parent_snapshot(self):
        sample = self._make_sample(controller_ws=3 * 1024 ** 3 + 1)
        supervisor = self._supervisor([sample])

        snapshot = supervisor._resource_snapshot()

        self.assertEqual(snapshot["postgres_activity"]["status"], "PASS")
        self.assertTrue(supervisor.resource_cap_latched)
        event = supervisor.resource_cap_events[-1]
        self.assertEqual(event["limits"], ["controller_working_set_above_unchanged_cap"])
        self.assertEqual(event["maximum_working_set_bytes"], 3 * 1024 ** 3)
        self.assertEqual(event["measured_working_set_bytes"], 3 * 1024 ** 3 + 1)
        allowed, reason = supervisor._fresh_effect_gate(boundary="steady_state")
        self.assertFalse(allowed)
        self.assertIn("latched resource cap", reason)
        self.assertEqual(supervisor.effect_calls, 0)

    def test_unknown_fresh_controller_working_set_latches_before_inherited_effects(self):
        sample = self._make_sample(controller_ws=None)
        supervisor = self._supervisor([sample])

        supervisor._resource_snapshot()

        self.assertTrue(supervisor.resource_cap_latched)
        self.assertEqual(supervisor._last_memory_sample["status"], "UNKNOWN")
        self.assertEqual(supervisor._last_memory_sample["controller"]["status"], "UNKNOWN")
        self.assertEqual(supervisor.first_failure["family"], "recovery_memory_diagnostics")
        allowed, reason = supervisor._fresh_effect_gate(boundary="steady_state")
        self.assertFalse(allowed)
        self.assertIn("latched resource cap", reason)
        self.assertEqual(supervisor.effect_calls, 0)

    def test_hourly_burst_due_uses_actual_previous_start_and_waits_only_real_boundary_delay(self):
        supervisor = self._supervisor([self._make_sample()])
        supervisor.started_monotonic = 0.0
        supervisor._last_recovery_burst_started_mono = 4000.0
        clock = [7599.75]
        sleeps = []

        def fake_sleep(duration):
            sleeps.append(duration)
            clock[0] += duration

        self.assertEqual(supervisor._burst_slot_due_monotonic(3), 7600.0)
        with mock.patch.object(recovery.time, "monotonic", side_effect=lambda: clock[0]), \
                mock.patch.object(recovery.time, "sleep", side_effect=fake_sleep):
            self.assertTrue(supervisor._wait_for_burst_slot_due(3))
        self.assertEqual(clock[0], 7600.0)
        self.assertEqual(sleeps, [0.25])

    def test_target_override_restores_frozen_default_after_success_or_error(self):
        base = SimpleNamespace(DEFAULT_TARGET_UTC=OLD_FIXED_TARGET)
        target = OLD_FIXED_TARGET + timedelta(days=1)
        okay = SimpleNamespace(run_loop=lambda *, until, smoke: {"until": until, "smoke": smoke})
        result = recovery.run_with_scoped_target(base, okay, target=target, smoke=False)
        self.assertEqual(result["until"], target)
        self.assertEqual(base.DEFAULT_TARGET_UTC, OLD_FIXED_TARGET)
        failing = SimpleNamespace(run_loop=lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("test")))
        with self.assertRaisesRegex(RuntimeError, "test"):
            recovery.run_with_scoped_target(base, failing, target=target, smoke=False)
        self.assertEqual(base.DEFAULT_TARGET_UTC, OLD_FIXED_TARGET)


class RecoveryGateLifecycleTests(unittest.TestCase):
    def _approval_fixture(self, *, expires_delta=120):
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        directory = Path(temp.name)
        now = datetime.now(UTC).replace(microsecond=0)
        source_bindings = {
            path: (hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
                   if path == "scripts/r4_memory_diagnostics.py"
                   else hashlib.sha256(path.encode("utf-8")).hexdigest())
            for path in recovery.EXPECTED_SOURCE_PATHS
        }
        checkpoint_bindings = {}

        def write_json(name, value):
            path = directory / name
            raw = recovery._json_bytes(value)
            path.write_bytes(raw)
            return {"path": path.relative_to(ROOT).as_posix(),
                    "sha256": hashlib.sha256(raw).hexdigest()}

        for key in recovery.CHECKPOINT_KEYS:
            checkpoint_bindings[key] = write_json(f"{key}.json", {"checkpoint": key})
        target = (now + timedelta(seconds=17_000)).isoformat()
        owned_run_root = "output/r4_sustained_20261011_to20261012/p5_soak_runs"
        base_ref = write_json("base.json", {"provenance": True})
        guard_record = {
            "schema_version": "r4-p5-memory-recovery-current-guard/v1",
            "status": "CLEAN", "bound_files_sha256": source_bindings,
        }
        guard_ref = write_json("guard.json", guard_record)
        guard = {**guard_ref, "status": "CLEAN", "bound_files_sha256": source_bindings}
        common = {
            "status": "READY_FOR_RUNTIME",
            "profile": {"name": recovery.PROFILE_NAME,
                        "duration_seconds": recovery.PROFILE_SECONDS},
            "target_utc": target, "owned_run_root": owned_run_root,
            "bound_files_sha256": source_bindings,
            "checkpoint_bindings": checkpoint_bindings,
        }
        readiness = {
            **common,
            "schema_version": "r4-p5-memory-recovery-readiness/v1",
            "created_at_utc": (now - timedelta(seconds=10)).isoformat(),
            "host_memory_preflight": {
                "status": "PASS", "physical_available_bytes": 2 * 1024 ** 3,
                "captured_at_utc": (now - timedelta(seconds=10)).isoformat(),
            },
        }
        readiness_ref = write_json("readiness.json", readiness)
        sol_refs = []
        for index, (role, reviewer) in enumerate((("architecture", "sol-a"),
                                                   ("independent", "sol-b"))):
            sol = {
                **common,
                "schema_version": "r4-p5-memory-recovery-sol-review/v1",
                "reviewer_role": role, "reviewer_id": reviewer,
                "created_at_utc": (now - timedelta(seconds=10)).isoformat(),
            }
            sol_refs.append(write_json(f"sol-{index}.json", sol))
        approval = {
            "schema_version": "r4-p5-memory-recovery-runtime-approval/v1",
            "status": "MEMORY_RECOVERY_RUNTIME_APPROVED",
            "profile": {"name": recovery.PROFILE_NAME,
                        "duration_seconds": recovery.PROFILE_SECONDS},
            "target_utc": target,
            "issued_at_utc": (now - timedelta(seconds=10)).isoformat(),
            "expires_at_utc": (now + timedelta(seconds=expires_delta)).isoformat(),
            "owned_run_root": owned_run_root,
            "base_review_receipt": base_ref,
            "source_bindings": source_bindings,
            "checkpoint_bindings": checkpoint_bindings,
            "current_guard": guard,
            "sol_review_receipts": sol_refs,
            "root_readiness": readiness_ref,
        }
        approval_ref = write_json("approval.json", approval)

        class FakeRunner:
            P4_CHECKPOINT_REF = checkpoint_bindings["p4_checkpoint"]
            P5_CHECKPOINT_REF = checkpoint_bindings["p5_checkpoint"]
            COMPATIBILITY_CHECKPOINT_REF = checkpoint_bindings["compatibility_checkpoint"]
            COMBINED_CHECKPOINT_REF = checkpoint_bindings["combined_checkpoint"]
            P4_CHECKPOINT_DEFAULT = directory / "p4.json"
            P5_CHECKPOINT_DEFAULT = directory / "p5.json"
            COMPATIBILITY_CHECKPOINT_DEFAULT = directory / "compat.json"
            COMBINED_CHECKPOINT_DEFAULT = directory / "combined.json"

            def verify_runtime_approval(self, **_kwargs):
                return {"status": "P4_P5_RUNTIME_APPROVED",
                        "bound_files_sha256": {
                            key: source_bindings[key] for key in recovery.OLD_SOURCE_PATHS
                        }, "review_receipt": base_ref}

        return {
            "now": now, "directory": directory, "approval": approval,
            "approval_path": directory / "approval.json", "approval_ref": approval_ref,
            "source_bindings": source_bindings, "checkpoint_bindings": checkpoint_bindings,
            "guard_ref": guard_ref, "sol_refs": sol_refs,
            "runner": FakeRunner(), "owned_run_root": owned_run_root,
        }

    def _verify_fixture(self, fixture, *, now=None):
        with mock.patch.object(recovery, "_hash_source_map", return_value=fixture["source_bindings"]), \
                mock.patch.object(recovery, "_load_base_runner", return_value=fixture["runner"]):
            return recovery.verify_recovery_approval(fixture["approval_path"], now=now or fixture["now"])

    def _rewrite_approval(self, fixture):
        raw = recovery._json_bytes(fixture["approval"])
        fixture["approval_path"].write_bytes(raw)
        fixture["approval_ref"]["sha256"] = hashlib.sha256(raw).hexdigest()

    def test_approval_gate_rejects_tampered_source_guard_review_and_noncanonical_target(self):
        fixture = self._approval_fixture()
        approved, _runner = self._verify_fixture(fixture)
        self.assertEqual(approved["status"], "MEMORY_RECOVERY_RUNTIME_APPROVED")
        self.assertEqual(approved["current_guard"]["status"], "CLEAN")
        self.assertEqual(len(approved["sol_review_receipts"]), 2)
        self.assertNotEqual(approved["base_review_receipt"], None)

        bad_source = self._approval_fixture()
        key = next(iter(bad_source["approval"]["source_bindings"]))
        bad_source["approval"]["source_bindings"][key] = "0" * 64
        self._rewrite_approval(bad_source)
        with self.assertRaises(recovery.RecoveryGateError):
            self._verify_fixture(bad_source)

        bad_guard = self._approval_fixture()
        guard_path = ROOT / bad_guard["guard_ref"]["path"]
        guard_path.write_bytes(recovery._json_bytes({"status": "DIRTY"}))
        with self.assertRaises(recovery.RecoveryGateError):
            self._verify_fixture(bad_guard)

        duplicate_role = self._approval_fixture()
        second_path = ROOT / duplicate_role["sol_refs"][1]["path"]
        second_review = json.loads(second_path.read_text(encoding="utf-8"))
        second_review["reviewer_role"] = "architecture"
        second_ref = self._rewrite_json_ref(second_path, second_review)
        duplicate_role["approval"]["sol_review_receipts"][1] = second_ref
        self._rewrite_approval(duplicate_role)
        with self.assertRaises(recovery.RecoveryGateError):
            self._verify_fixture(duplicate_role)

        noncanonical = self._approval_fixture()
        noncanonical["approval"]["target_utc"] = noncanonical["approval"]["target_utc"].replace("+00:00", "Z")
        self._rewrite_approval(noncanonical)
        with self.assertRaises(recovery.RecoveryGateError):
            self._verify_fixture(noncanonical)

        baseline_only = self._approval_fixture()
        baseline_only["approval"].pop("root_readiness")
        self._rewrite_approval(baseline_only)
        with self.assertRaises(recovery.RecoveryGateError):
            self._verify_fixture(baseline_only)
        for case in (bad_source, bad_guard, duplicate_role, noncanonical, baseline_only):
            self.assertFalse((case["directory"] / "run_uuid").exists())

    def test_review_json_rejects_duplicate_object_keys(self):
        with self.assertRaisesRegex(recovery.RecoveryGateError, "duplicate"):
            recovery._decode_json_object(b'{"status":"PASS","status":"FAIL"}', label="test")

    def _rewrite_json_ref(self, path, value):
        raw = recovery._json_bytes(value)
        path.write_bytes(raw)
        return {"path": path.relative_to(ROOT).as_posix(),
                "sha256": hashlib.sha256(raw).hexdigest()}

    def test_expiry_during_final_reference_reads_blocks_run_directory_effects(self):
        fixture = self._approval_fixture(expires_delta=1)
        prior, _runner = self._verify_fixture(fixture)
        before = set(fixture["directory"].iterdir())
        later = fixture["now"] + timedelta(seconds=2)
        with mock.patch.object(recovery, "_utc_now", side_effect=[fixture["now"], later]), \
                mock.patch.object(recovery, "_hash_source_map", return_value=fixture["source_bindings"]), \
                mock.patch.object(recovery, "_load_base_runner", return_value=fixture["runner"]), \
                mock.patch.object(recovery, "_launch_resource_prerequisite", return_value={"status": "PASS"}), \
                self.assertRaisesRegex(recovery.RecoveryGateError, "expired|stale"):
            recovery._final_pre_run_directory_gate(
                fixture["approval_path"], prior, SimpleNamespace(),
            )
        self.assertEqual(set(fixture["directory"].iterdir()), before)

    def test_main_rechecks_approval_after_diagnostics_before_any_run_directory_effect(self):
        fixture = self._approval_fixture(expires_delta=1)
        runner = fixture["runner"]
        runner.P5_RUNS_ROOT = ROOT / "output" / "r4_sustained_20261011_to20261012" / "p5_soak_runs"
        effects = []
        runner.SAFE_HELPERS = SimpleNamespace(_free_loopback_port=lambda: 54321)
        runner._safe_runtime_environment = lambda pg_port=None: {"PGPORT": str(pg_port or "unset")}
        runner._ensure_child_env = lambda _environment: None
        runner._contained_run_root = lambda: runner.P5_RUNS_ROOT
        runner._install_safe_environment = lambda _environment: effects.append("environment")
        runner._create_run_directory = lambda _root: effects.append("run_directory")
        clock = [fixture["now"]]
        before = set(fixture["directory"].iterdir())

        def expire_during_capture(_diagnostics):
            clock[0] = fixture["now"] + timedelta(seconds=2)
            return {"status": "PASS"}

        with mock.patch.object(recovery, "_utc_now", side_effect=lambda: clock[0]), \
                mock.patch.object(recovery, "_hash_source_map", return_value=fixture["source_bindings"]), \
                mock.patch.object(recovery, "_load_base_runner", return_value=runner), \
                mock.patch.object(recovery, "_launch_resource_prerequisite", side_effect=expire_during_capture), \
                mock.patch("sys.stderr", new=io.StringIO()) as stderr:
            result = recovery.main(["--recovery-approval", str(fixture["approval_path"])])
        self.assertEqual(result, 2)
        self.assertIn("expired", stderr.getvalue())
        self.assertEqual(effects, [])
        self.assertEqual(set(fixture["directory"].iterdir()), before)

    @unittest.skipUnless(sys.platform == "win32", "Windows process counters are required")
    def test_actual_controller_process_metrics_are_read_from_own_pseudohandle(self):
        measured = diagnostics.current_process_memory()
        self.assertEqual(measured["status"], "PASS")
        for key in ("working_set_bytes", "private_bytes", "pagefile_bytes"):
            self.assertIs(type(measured[key]), int)
            self.assertGreater(measured[key], 0)


if __name__ == "__main__":
    unittest.main()
