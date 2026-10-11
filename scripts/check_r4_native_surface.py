"""Fresh loopback-only PostgreSQL runner for the P4 native-surface tests.

This runner imports only safe process/path helpers from the frozen sustained
runner. It does not inherit that runner's module list, output root, or unsafe
"any socket error means stopped" cleanup decision. The default mode runs the
isolated PostgreSQL suite; ``--inventory`` is read-only and never starts a DB.
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import uuid


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = ROOT / "output" / "r4_sustained_20261011_to20261012" / "native_surface"
RUNS_ROOT = OUTPUT_ROOT / "postgres_runs"
BACKEND = ROOT / "backend"
VENV_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
PG_BIN = Path(r"C:\Program Files\PostgreSQL\17\bin")
FROZEN_RUNNER = ROOT / "scripts" / "check_r4_sustained_acceptance.py"

BASELINE_MODULES = (
    "ai_chat.tests_research_contracts",
    "ai_chat.tests_research_lifecycle",
    "ai_chat.tests_research_execution",
    "ai_chat.tests_research_evidence",
    "ai_chat.tests_research_repository",
    "ai_chat.tests_research_concurrency",
    "ai_chat.tests_research_api",
    "ai_chat.tests_research_transport",
    "ai_chat.tests_research_live",
    "ai_chat.tests_research_live_storage",
    "ai_chat.tests_research_preparation",
    "ai_chat.tests_research_multitarget",
    "ai_chat.tests_research_evaluation",
    "ai_chat.tests_research_prepared_bundle",
    "ai_chat.tests_research_source_diagnostics",
)
PREPARED_V2_MODULES = (
    "ai_chat.tests_research_prepared_job",
    "ai_chat.tests_research_prepared_job_acceptance",
)
NATIVE_AXES_MODULES = ("ai_chat.tests_research_native_axes",)
MODULE_GROUPS = {
    "baseline": BASELINE_MODULES,
    "prepared_v2": PREPARED_V2_MODULES,
    "native_axes": NATIVE_AXES_MODULES,
}
MODULES = BASELINE_MODULES + PREPARED_V2_MODULES + NATIVE_AXES_MODULES

# Frozen from the final P4 native-surface AST inventory. A code/test or method
# name change now disables the PostgreSQL run until this inventory is reviewed.
EXPECTED_BASELINE_TEST_METHODS = 208
EXPECTED_PREPARED_V2_TEST_METHODS = 63
EXPECTED_NATIVE_AXES_TEST_METHODS = 6
EXPECTED_TEST_METHODS = (EXPECTED_BASELINE_TEST_METHODS
                         + EXPECTED_PREPARED_V2_TEST_METHODS
                         + EXPECTED_NATIVE_AXES_TEST_METHODS)
EXPECTED_REDIS_SKIP_MARKERS = 4
EXPECTED_INVENTORY_SHA256 = "d14688fc3241e4d777fea1a5cf1a89fad682c37d1c87a1de17aecd950b9f4374"

REPORT_SCHEMA = "r4-native-surface-postgres-acceptance/v1"
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


class RunnerError(RuntimeError):
    """A required isolated acceptance step failed closed."""


def _load_frozen_helpers():
    checked = FROZEN_RUNNER.resolve(strict=False)
    if not checked.is_file():
        raise RunnerError("frozen sustained runner helper file is missing")
    spec = importlib.util.spec_from_file_location("r4_frozen_sustained_helpers", checked)
    if spec is None or spec.loader is None:
        raise RunnerError("could not load the frozen sustained runner helpers")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # The cluster deletion helper validates against this module global.
    module.RUNS_ROOT = RUNS_ROOT
    return module


HELPERS = _load_frozen_helpers()


def _relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _safe_runs_root() -> Path:
    root_resolved = ROOT.resolve(strict=False)
    output = HELPERS._ensure_directory(ROOT / "output", ROOT)
    sustained = HELPERS._ensure_directory(
        output / "r4_sustained_20261011_to20261012", output)
    surface = HELPERS._ensure_directory(sustained / "native_surface", sustained)
    runs = HELPERS._ensure_directory(RUNS_ROOT, surface)
    if not surface.resolve(strict=False).is_relative_to(output.resolve(strict=False)):
        raise RunnerError("native-surface output escaped the repository output directory")
    if not runs.resolve(strict=False).is_relative_to(root_resolved):
        raise RunnerError("native-surface run output escaped the repository")
    return runs


def _discover_module_inventory(dotted: str) -> dict:
    module_name = dotted.rsplit(".", 1)[1]
    source = HELPERS._checked_path(BACKEND / "ai_chat" / f"{module_name}.py", BACKEND)
    source_bytes = source.read_bytes()
    tree = ast.parse(source_bytes.decode("utf-8"), filename=str(source))
    classes: dict[str, list[str]] = {}
    module_level: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            methods = sorted(
                child.name for child in node.body
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                and child.name.startswith("test_")
            )
            if methods:
                classes[node.name] = methods
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            module_level.append(node.name)
    return {
        "module": dotted,
        "path": _relative(source),
        "sha256": hashlib.sha256(source_bytes).hexdigest(),
        "test_classes": classes,
        "module_level_test_functions": sorted(module_level),
        "method_count": sum(map(len, classes.values())) + len(module_level),
    }


def _scan_inventory() -> dict:
    modules = {dotted: _discover_module_inventory(dotted) for dotted in MODULES}
    groups = {
        group: sum(modules[module]["method_count"] for module in members)
        for group, members in MODULE_GROUPS.items()
    }
    payload = json.dumps(modules, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "schema_version": "r4-native-surface-test-inventory/v1",
        "groups": groups,
        "total": sum(groups.values()),
        "modules": modules,
        "inventory_sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        "redis_status": "NOT_RUN",
        "provider_calls": 0,
        "warehouse_reads": 0,
        "warehouse_writes": 0,
    }


def _verify_inventory() -> dict:
    if not EXPECTED_INVENTORY_SHA256:
        raise RunnerError("frozen native-surface inventory digest is not set; PostgreSQL run is disabled")
    inventory = _scan_inventory()
    expected = {
        "baseline": EXPECTED_BASELINE_TEST_METHODS,
        "prepared_v2": EXPECTED_PREPARED_V2_TEST_METHODS,
        "native_axes": EXPECTED_NATIVE_AXES_TEST_METHODS,
    }
    if inventory["groups"] != expected:
        raise RunnerError(f"test-method inventory drift: expected {expected}, found {inventory['groups']}")
    if inventory["total"] != EXPECTED_TEST_METHODS:
        raise RunnerError(f"expected {EXPECTED_TEST_METHODS} test methods, found {inventory['total']}")
    if inventory["inventory_sha256"] != EXPECTED_INVENTORY_SHA256:
        raise RunnerError("test names or source hashes changed after the frozen inventory")
    if any(module["module_level_test_functions"] for module in inventory["modules"].values()):
        raise RunnerError("unexpected module-level test function found outside a frozen test class")
    return inventory


def _port_state(port: int) -> str:
    """Only explicit refusal proves the local listener is closed."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5.0):
            return "OPEN"
    except TimeoutError:
        return "UNKNOWN_TIMEOUT"
    except ConnectionRefusedError:
        return "CLOSED_CONNECTION_REFUSED"
    except OSError as error:
        if getattr(error, "winerror", None) == 10061:
            return "CLOSED_CONNECTION_REFUSED"
        return f"UNKNOWN_OSERROR_{getattr(error, 'winerror', None) or error.errno}"


def run() -> tuple[int, dict]:
    inventory = _verify_inventory()
    runs_root = _safe_runs_root()
    run_id = uuid.uuid4().hex
    run_dir = HELPERS._checked_path(runs_root / run_id, runs_root, allow_missing_final=True)
    run_dir.mkdir()
    run_dir = HELPERS._checked_path(run_dir, runs_root)
    cluster = HELPERS._checked_path(run_dir / "pgdata", run_dir, allow_missing_final=True)
    cluster.mkdir()
    port = HELPERS._free_loopback_port()
    environment = HELPERS._isolated_environment(port)
    cluster_log = run_dir / "postgres-server.log"
    commands: list[dict] = []
    tests = {"planned": EXPECTED_TEST_METHODS, "ran": 0, "passed": 0, "skipped": 0,
             "failures": 0, "errors": 0, "summary_found": False}
    pg_started = False
    pg_start_attempted = False
    test_log = None
    primary_error = None
    cleanup = {"postgres_stop_command": "NOT_NEEDED", "postgres_port_state": "UNKNOWN",
               "postgres_cluster_removed": False}
    exit_code = 1
    preflight = {
        "test_inventory": inventory,
        "venv_python_exists": VENV_PYTHON.is_file(),
        "postgres_17_binaries_exist": all((PG_BIN / name).is_file()
                                          for name in ("initdb.exe", "pg_ctl.exe", "createdb.exe")),
        "redis_status": "NOT_RUN",
        "redis_reason": "No isolated Redis runtime was provisioned; these tests run only against fresh PostgreSQL.",
        "provider_calls_expected": 0,
        "warehouse_reads_expected": 0,
        "warehouse_writes_expected": 0,
    }

    def run_command(label, args, *, timeout, check=True):
        try:
            result = HELPERS._command(run_dir, label, args, environment=environment,
                                      timeout=timeout, check=False)
        except (OSError, RunnerError, HELPERS.RunnerError) as error:
            log_path = run_dir / f"{label}.log"
            commands.append({
                "label": label,
                "status": "ERROR",
                "log_path": _relative(log_path) if log_path.exists() else None,
                "exception": f"{type(error).__name__}: {error}",
            })
            raise RunnerError(f"{label} failed before command completion") from error
        commands.append(result)
        if check and (result["timed_out"] or result["exit_code"] != 0):
            raise RunnerError(f"{label} failed; see {result['log_path']}")
        return result

    try:
        if not preflight["venv_python_exists"]:
            raise RunnerError("required project .venv/Scripts/python.exe is missing")
        if not preflight["postgres_17_binaries_exist"]:
            raise RunnerError("required PostgreSQL 17 binaries are missing")
        run_command("postgres_initdb", [PG_BIN / "initdb.exe", "-D", cluster,
            "-U", "r4_test", "--auth=trust", "--encoding=UTF8", "--locale=C"], timeout=120)
        pg_start_attempted = True
        run_command("postgres_start", [PG_BIN / "pg_ctl.exe", "-D", cluster,
            "-l", cluster_log, "-o",
            f"-h 127.0.0.1 -p {port} -c listen_addresses=127.0.0.1 -c shared_buffers=64MB -c max_connections=24",
            "-w", "start"], timeout=90)
        pg_started = True
        run_command("postgres_createdb", [PG_BIN / "createdb.exe", "-h", "127.0.0.1",
            "-p", str(port), "-U", "r4_test", "r4_isolated"], timeout=45)
        command = [VENV_PYTHON, "manage.py", "test", *MODULES,
                   "--settings=config.settings_research_test", "--verbosity=2", "--noinput"]
        result = run_command("r4_native_surface_django", command, timeout=1200, check=False)
        test_log = result["log_path"]
        output = HELPERS._read_log(result)
        tests = HELPERS._result_counts(output)
        tests.update({
            "planned": EXPECTED_TEST_METHODS,
            "baseline_expected": EXPECTED_BASELINE_TEST_METHODS,
            "prepared_v2_expected": EXPECTED_PREPARED_V2_TEST_METHODS,
            "native_axes_expected": EXPECTED_NATIVE_AXES_TEST_METHODS,
            "postgres_skip_markers": output.count("Requires isolated PostgreSQL"),
            "redis_skip_markers": output.count("Requires disposable Redis"),
            "process_exit_code": result["exit_code"],
            "process_timed_out": result["timed_out"],
        })
        redis_skip_ok = (tests["skipped"] == EXPECTED_REDIS_SKIP_MARKERS
                         and tests["redis_skip_markers"] == EXPECTED_REDIS_SKIP_MARKERS)
        pg_ok = (result["exit_code"] == 0 and not result["timed_out"]
                 and tests["summary_found"] and tests["ran"] == EXPECTED_TEST_METHODS
                 and tests["postgres_skip_markers"] == 0 and tests["failures"] == 0
                 and tests["errors"] == 0 and redis_skip_ok)
        tests["status"] = "PASS" if pg_ok else "FAIL"
        tests["redis_test_status"] = "NOT_RUN" if redis_skip_ok else "FAIL"
        exit_code = 0 if pg_ok else 2
    except (OSError, RunnerError, HELPERS.RunnerError) as error:
        primary_error = f"{type(error).__name__}: {error}"
        exit_code = 2
    finally:
        if pg_started or pg_start_attempted or (cluster / "postmaster.pid").exists():
            try:
                stop = HELPERS._command(run_dir, "postgres_stop", [PG_BIN / "pg_ctl.exe", "-D", cluster,
                    "-m", "fast", "-w", "stop"], environment=environment, timeout=90, check=False)
                commands.append(stop)
                cleanup["postgres_stop_command"] = stop["status"]
                if stop["status"] != "PASS":
                    cleanup["postgres_stop_error"] = f"Stop command failed; see {stop['log_path']}"
            except (OSError, RunnerError, HELPERS.RunnerError) as error:
                cleanup["postgres_stop_command"] = "ERROR"
                cleanup["postgres_stop_error"] = f"{type(error).__name__}: {error}"
                stop_log = run_dir / "postgres_stop.log"
                commands.append({"label": "postgres_stop", "status": "ERROR",
                                 "log_path": _relative(stop_log) if stop_log.exists() else None,
                                 "exception": cleanup["postgres_stop_error"]})
        try:
            cleanup["postgres_port_state"] = _port_state(port)
        except (OSError, RunnerError, HELPERS.RunnerError) as error:
            cleanup["postgres_port_state"] = "UNKNOWN_PROBE_ERROR"
            cleanup["port_probe_error"] = f"{type(error).__name__}: {error}"
        try:
            if cluster_log.exists():
                log_tail = run_dir / "postgres_server_tail.log"
                checked_tail = HELPERS._checked_path(log_tail, run_dir, allow_missing_final=True)
                with checked_tail.open("x", encoding="utf-8", newline="\n") as output:
                    output.write(cluster_log.read_text(encoding="utf-8", errors="replace")[-200_000:])
        except (OSError, RunnerError, HELPERS.RunnerError) as error:
            cleanup["server_log_tail_error"] = f"{type(error).__name__}: {error}"
        if (cleanup["postgres_port_state"] == "CLOSED_CONNECTION_REFUSED"
                and cleanup["postgres_stop_command"] in {"PASS", "NOT_NEEDED"}):
            try:
                cleanup["postgres_cluster_removed"] = HELPERS._delete_owned_cluster(cluster, run_dir)
            except (OSError, RunnerError, HELPERS.RunnerError) as error:
                cleanup["cluster_cleanup_error"] = f"{type(error).__name__}: {error}"
        else:
            cleanup["cluster_cleanup_error"] = "Listener closure was not proven by explicit connection refusal; cluster retained."

    tests["cleanup_complete"] = bool(cleanup["postgres_cluster_removed"]
                                     and cleanup["postgres_port_state"] == "CLOSED_CONNECTION_REFUSED"
                                     and cleanup["postgres_stop_command"] in {"PASS", "NOT_NEEDED"})
    if tests.get("status") == "PASS" and not tests["cleanup_complete"]:
        tests["status"] = "FAIL_CLEANUP"
        exit_code = 2
    if primary_error:
        tests["status"] = "NOT_RUN" if tests.get("ran", 0) == 0 else "FAIL"
    summary = {
        "schema_version": REPORT_SCHEMA,
        "run_id": run_id,
        "overall_status": "PARTIAL_REDIS_NOT_RUN" if tests.get("status") == "PASS" else tests.get("status", "NOT_RUN"),
        "postgres_integration_status": tests.get("status", "NOT_RUN"),
        "planned_tests": EXPECTED_TEST_METHODS,
        "test_counts": tests,
        "inventory": inventory,
        "postgres": {"host": "127.0.0.1", "port": port, "cluster_path": _relative(cluster),
                     "database": "r4_isolated", "django_test_database": "test_r4_isolated",
                     "knowledge_database_connected": False, "settings": "config.settings_research_test"},
        "redis": {"status": "NOT_RUN", "reason": preflight["redis_reason"],
                  "expected_skip_markers": EXPECTED_REDIS_SKIP_MARKERS},
        "provider_calls": 0,
        "warehouse_reads": 0,
        "warehouse_writes": 0,
        "preflight": preflight,
        "commands": commands,
        "test_log": test_log,
        "cleanup": cleanup,
        "primary_error": primary_error,
    }
    HELPERS._write_json(run_dir / "summary.json", summary)
    HELPERS._write_json(run_dir / "environment.json", {
        "schema_version": "r4-native-surface-environment/v1",
        "run_id": run_id,
        "postgres_host": "127.0.0.1",
        "postgres_port": port,
        "postgres_database": "r4_isolated",
        "django_test_database": "test_r4_isolated",
        "postgres_cluster_removed": cleanup["postgres_cluster_removed"],
        "knowledge_database_connected": False,
        "settings_module": "config.settings_research_test",
        "redis_status": "NOT_RUN",
        "provider_calls": 0,
        "warehouse_reads": 0,
        "warehouse_writes": 0,
    })
    return exit_code, summary


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["--inventory"]:
        try:
            print(json.dumps(_scan_inventory(), ensure_ascii=False, sort_keys=True))
            return 0
        except (OSError, RunnerError, HELPERS.RunnerError, SyntaxError) as error:
            print(json.dumps({"status": "FAIL", "error": f"{type(error).__name__}: {error}"},
                             ensure_ascii=False, sort_keys=True), file=sys.stderr)
            return 2
    if args:
        print(json.dumps({"status": "FAIL", "error": "unsupported runner option"},
                         ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return 2
    try:
        code, summary = run()
    except (OSError, RunnerError, HELPERS.RunnerError, SyntaxError) as error:
        print(json.dumps({"status": "FAIL", "error": f"{type(error).__name__}: {error}"},
                         ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps({
        "overall_status": summary["overall_status"],
        "postgres_integration_status": summary["postgres_integration_status"],
        "test_counts": summary["test_counts"],
        "redis_status": summary["redis"]["status"],
        "summary_path": f"output/r4_sustained_20261011_to20261012/native_surface/postgres_runs/{summary['run_id']}/summary.json",
        "cleanup": summary["cleanup"],
    }, ensure_ascii=False, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
