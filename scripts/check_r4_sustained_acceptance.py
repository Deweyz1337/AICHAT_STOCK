"""Run the sustained R4 suite on a fresh, loopback-only PostgreSQL cluster.

The runner never imports project production settings, reads provider/source
configuration, contacts a real provider, or targets the shared knowledge DB.
Each invocation gets a new receipt directory below the prepared-v2 output.
Redis-dependent tests remain NOT_RUN unless a separate disposable Redis run is
added and independently recorded.
"""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import subprocess
import sys
import uuid


ROOT = Path(__file__).resolve().parents[1]
PREPARED_V2_OUTPUT = ROOT / "output" / "r4_sustained_20261011_to20261012" / "durable_v2"
RUNS_ROOT = PREPARED_V2_OUTPUT / "postgres_runs"
BACKEND = ROOT / "backend"
VENV_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
PG_BIN = Path(r"C:\Program Files\PostgreSQL\17\bin")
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
MODULES = BASELINE_MODULES + PREPARED_V2_MODULES

# Freeze these only after both new test modules and the tracked implementation
# are complete. 202 is the verified post-prerequisite baseline; the v2 count is
# deliberately explicit so the runner rejects accidental test-count drift.
EXPECTED_BASELINE_TEST_METHODS = 202
EXPECTED_PREPARED_V2_TEST_METHODS = 63  # 32 pure contracts + 31 PostgreSQL acceptance cases.
EXPECTED_TEST_METHODS = EXPECTED_BASELINE_TEST_METHODS + EXPECTED_PREPARED_V2_TEST_METHODS
EXPECTED_REDIS_SKIP_MARKERS = 4
RUNTIME_ENVIRONMENT_KEYS = frozenset({
    "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP",
    "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA",
})
REPORT_SCHEMA = "r4-sustained-prepared-job-acceptance/v1"
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
TEST_SUMMARY_RE = re.compile(r"Ran\s+(\d+)\s+tests?\s+in\s+([0-9.]+)[ \t]*s\b")
RESULT_COUNTS_RE = re.compile(r"(?:FAILED|OK)\s*\(([^)]*)\)")
COUNT_RE = re.compile(r"(failures|errors|skipped)=(\d+)")


class RunnerError(RuntimeError):
    """A required isolated acceptance-run step failed."""


def _relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _checked_path(path: Path, boundary: Path, *, allow_missing_final: bool = False) -> Path:
    """Resolve containment and reject symlink/junction traversal."""
    boundary_abs = Path(os.path.abspath(boundary))
    path_abs = Path(os.path.abspath(path))
    if path_abs == boundary_abs or not path_abs.is_relative_to(boundary_abs):
        raise RunnerError("test path is outside its trusted parent")
    boundary_resolved = boundary_abs.resolve(strict=False)
    path_resolved = path_abs.resolve(strict=False)
    if path_resolved == boundary_resolved or not path_resolved.is_relative_to(boundary_resolved):
        raise RunnerError("resolved test path is outside its trusted parent")
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    current = boundary_abs
    for part in path_abs.relative_to(boundary_abs).parts:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            if allow_missing_final and current == path_abs:
                return path_abs
            raise RunnerError("test path component is missing")
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & reparse_flag:
            raise RunnerError("test path contains a symlink or reparse point")
    return path_abs


def _ensure_directory(path: Path, boundary: Path) -> Path:
    checked = _checked_path(path, boundary, allow_missing_final=True)
    if not checked.exists():
        checked.mkdir()
    return _checked_path(checked, boundary)


def _safe_runs_root() -> Path:
    root_resolved = ROOT.resolve(strict=False)
    output_root = _ensure_directory(ROOT / "output", ROOT)
    sustained_output = _ensure_directory(output_root / "r4_sustained_20261011_to20261012", output_root)
    durable_output = _ensure_directory(sustained_output / "durable_v2", sustained_output)
    if not durable_output.resolve(strict=False).is_relative_to(output_root.resolve(strict=False)):
        raise RunnerError("durable-v2 output path escaped the repository output directory")
    if not durable_output.resolve(strict=False).is_relative_to(root_resolved):
        raise RunnerError("durable-v2 output path escaped the repository")
    checked_runs = _ensure_directory(RUNS_ROOT, durable_output)
    if not checked_runs.resolve(strict=False).is_relative_to(durable_output.resolve(strict=False)):
        raise RunnerError("acceptance run output path is unsafe")
    return checked_runs


def _command(run_dir: Path, label: str, args, *, environment=None,
             timeout: int = 60, cwd: Path = BACKEND, check: bool = True) -> dict:
    log_path = _checked_path(run_dir / f"{label}.log", run_dir, allow_missing_final=True)
    with log_path.open("x", encoding="utf-8", newline="\n") as log:
        try:
            completed = subprocess.run(
                [str(item) for item in args], cwd=cwd, env=environment,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                timeout=timeout, creationflags=NO_WINDOW, check=False,
            )
            returncode = completed.returncode
            timed_out = False
        except subprocess.TimeoutExpired:
            returncode = None
            timed_out = True
    result = {
        "label": label,
        "log_path": _relative(log_path),
        "exit_code": returncode,
        "timed_out": timed_out,
        "status": "TIMEOUT" if timed_out else ("PASS" if returncode == 0 else "FAIL"),
    }
    if check and (timed_out or returncode != 0):
        raise RunnerError(f"{label} failed; see {_relative(log_path)}")
    return result


def _read_log(result: dict) -> str:
    return (ROOT / result["log_path"]).read_text(encoding="utf-8", errors="replace")


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _port_closed(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return False
    except OSError:
        return True


def _discover_test_count(modules) -> int:
    total = 0
    for dotted in modules:
        name = dotted.rsplit(".", 1)[1]
        source = _checked_path(BACKEND / "ai_chat" / f"{name}.py", BACKEND)
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for cls in (node for node in tree.body if isinstance(node, ast.ClassDef)):
            total += sum(
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name.startswith("test_")
                for node in cls.body
            )
    return total


def _verify_test_inventory() -> dict:
    if EXPECTED_PREPARED_V2_TEST_METHODS <= 0:
        raise RunnerError("prepared-v2 test count is not frozen; acceptance run is disabled")
    inventory = _scan_test_inventory()
    baseline = inventory["baseline"]
    prepared_v2 = inventory["prepared_v2"]
    if baseline != EXPECTED_BASELINE_TEST_METHODS:
        raise RunnerError(f"expected {EXPECTED_BASELINE_TEST_METHODS} baseline methods, found {baseline}")
    if prepared_v2 != EXPECTED_PREPARED_V2_TEST_METHODS:
        raise RunnerError(f"expected {EXPECTED_PREPARED_V2_TEST_METHODS} prepared-v2 methods, found {prepared_v2}")
    return inventory


def _scan_test_inventory() -> dict:
    baseline = _discover_test_count(BASELINE_MODULES)
    prepared_v2 = _discover_test_count(PREPARED_V2_MODULES)
    return {"baseline": baseline, "prepared_v2": prepared_v2,
            "total": baseline + prepared_v2, "frozen": EXPECTED_PREPARED_V2_TEST_METHODS > 0
            and prepared_v2 == EXPECTED_PREPARED_V2_TEST_METHODS}


def _result_counts(output: str) -> dict:
    summary = TEST_SUMMARY_RE.search(output)
    if summary is None:
        return {"ran": None, "duration_seconds": None, "passed": None,
                "skipped": None, "failures": None, "errors": None,
                "summary_found": False}
    ran = int(summary.group(1))
    duration = float(summary.group(2))
    trailer = output[summary.end():]
    result_line = None
    for match in RESULT_COUNTS_RE.finditer(trailer):
        result_line = match.group(1)
    counts = {"failures": 0, "errors": 0, "skipped": 0}
    if result_line:
        counts.update({key: int(value) for key, value in COUNT_RE.findall(result_line)})
    passed = ran - counts["skipped"] - counts["failures"] - counts["errors"]
    return {"ran": ran, "duration_seconds": duration, "passed": max(0, passed),
            "skipped": counts["skipped"], "failures": counts["failures"],
            "errors": counts["errors"], "summary_found": True}


def _write_json(path: Path, data: dict) -> None:
    checked = _checked_path(path, path.parent, allow_missing_final=True)
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    with checked.open("x", encoding="utf-8", newline="\n") as output:
        output.write(payload)
        output.flush()
        os.fsync(output.fileno())


def _delete_owned_cluster(cluster: Path, run_dir: Path) -> bool:
    """Remove only this UUID run's fresh cluster after containment checks."""
    try:
        cluster_info = cluster.lstat()
    except FileNotFoundError:
        return True
    _checked_path(run_dir, RUNS_ROOT)
    cluster_abs = _checked_path(cluster, run_dir)
    resolved_root = ROOT.resolve(strict=False)
    resolved_run = run_dir.resolve(strict=False)
    resolved_cluster = cluster_abs.resolve(strict=False)
    if (resolved_run == resolved_root or not resolved_run.is_relative_to(resolved_root)
            or resolved_cluster == resolved_root or not resolved_cluster.is_relative_to(resolved_root)):
        raise RunnerError("refusing to remove a PostgreSQL cluster outside this repository")
    if resolved_cluster == resolved_run or not resolved_cluster.is_relative_to(resolved_run):
        raise RunnerError("refusing to remove a PostgreSQL cluster outside this run directory")
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    if (stat.S_ISLNK(cluster_info.st_mode)
            or getattr(cluster_info, "st_file_attributes", 0) & reparse_flag
            or not stat.S_ISDIR(cluster_info.st_mode)):
        raise RunnerError("refusing to remove an unexpected PostgreSQL cluster path")
    for current, directories, files in os.walk(cluster, topdown=True, followlinks=False):
        for name in directories + files:
            item = Path(current) / name
            info = item.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & reparse_flag:
                raise RunnerError("refusing to remove a cluster containing a reparse point")
    shutil.rmtree(cluster_abs)
    return not cluster_abs.exists()


def _isolated_environment(port: int) -> dict[str, str]:
    # Read values only after filtering names. In particular, no ambient PG,
    # provider/source, database, or cache configuration crosses this boundary.
    environment = {
        key: os.environ[key]
        for key in os.environ
        if key.upper() in RUNTIME_ENVIRONMENT_KEYS
    }
    environment["R4_TEST_PG_PORT"] = str(port)
    return environment


def run() -> tuple[int, dict]:
    test_inventory = _verify_test_inventory()
    runs_root = _safe_runs_root()
    run_id = uuid.uuid4().hex
    run_dir = runs_root / run_id
    run_dir.mkdir()
    run_dir = _checked_path(run_dir, runs_root)
    cluster = run_dir / "pgdata"
    cluster.mkdir()
    port = _free_loopback_port()
    isolated_environment = _isolated_environment(port)
    cluster_log = run_dir / "postgres-server.log"
    commands: list[dict] = []
    preflight = {
        "venv_python_exists": VENV_PYTHON.is_file(),
        "postgres_17_binaries_exist": all((PG_BIN / name).is_file()
                                          for name in ("initdb.exe", "pg_ctl.exe", "createdb.exe")),
        "test_inventory": test_inventory,
        "redis_status": "NOT_RUN",
        "redis_reason": "No disposable Redis runtime was provisioned for this PostgreSQL acceptance run.",
        "provider_calls_expected": 0,
        "warehouse_reads_expected": 0,
        "warehouse_writes_expected": 0,
    }
    pg_started = False
    tests = {"planned": EXPECTED_TEST_METHODS, "ran": 0, "passed": 0, "skipped": 0,
             "failures": 0, "errors": 0, "summary_found": False}
    test_log = None
    primary_error = None
    cleanup = {"postgres_stop_command": "NOT_NEEDED", "postgres_port_closed": None,
               "postgres_cluster_removed": False}
    exit_code = 1

    try:
        if not preflight["venv_python_exists"]:
            raise RunnerError("required project .venv/Scripts/python.exe is missing")
        if not preflight["postgres_17_binaries_exist"]:
            raise RunnerError("required PostgreSQL 17 tools are missing")
        commands.append(_command(run_dir, "postgres_initdb", [PG_BIN / "initdb.exe", "-D", cluster,
            "-U", "r4_test", "--auth=trust", "--encoding=UTF8", "--locale=C"],
            environment=isolated_environment, timeout=120))
        commands.append(_command(run_dir, "postgres_start", [PG_BIN / "pg_ctl.exe", "-D", cluster,
            "-l", cluster_log, "-o",
            f"-h 127.0.0.1 -p {port} -c listen_addresses=127.0.0.1 -c shared_buffers=64MB -c max_connections=24",
            "-w", "start"], environment=isolated_environment, timeout=90))
        pg_started = True
        commands.append(_command(run_dir, "postgres_createdb", [PG_BIN / "createdb.exe", "-h", "127.0.0.1",
            "-p", str(port), "-U", "r4_test", "r4_isolated"],
            environment=isolated_environment, timeout=45))
        test_command = [VENV_PYTHON, "manage.py", "test", *MODULES,
                        "--settings=config.settings_research_test", "--verbosity=2", "--noinput"]
        test_result = _command(run_dir, "r4_django_integration", test_command,
                                environment=isolated_environment, timeout=1200, check=False)
        commands.append(test_result)
        test_log = test_result["log_path"]
        test_output = _read_log(test_result)
        tests = _result_counts(test_output)
        tests.update({
            "planned": EXPECTED_TEST_METHODS,
            "baseline_expected": EXPECTED_BASELINE_TEST_METHODS,
            "prepared_v2_expected": EXPECTED_PREPARED_V2_TEST_METHODS,
            "postgres_skip_markers": test_output.count("Requires isolated PostgreSQL"),
            "redis_skip_markers": test_output.count("Requires disposable Redis"),
            "process_exit_code": test_result["exit_code"],
            "process_timed_out": test_result["timed_out"],
        })
        redis_skip_ok = (tests["redis_skip_markers"] == EXPECTED_REDIS_SKIP_MARKERS
                         and tests["skipped"] == EXPECTED_REDIS_SKIP_MARKERS)
        pg_ok = (test_result["exit_code"] == 0 and not test_result["timed_out"]
                 and tests["summary_found"] and tests["ran"] == EXPECTED_TEST_METHODS
                 and tests["postgres_skip_markers"] == 0 and tests["failures"] == 0
                 and tests["errors"] == 0 and redis_skip_ok)
        tests["status"] = "PASS" if pg_ok else "FAIL"
        tests["redis_test_status"] = "NOT_RUN" if redis_skip_ok else "FAIL"
        exit_code = 0 if pg_ok else 2
    except (OSError, RunnerError) as exc:
        primary_error = f"{type(exc).__name__}: {exc}"
        exit_code = 2
    finally:
        if pg_started or (cluster / "postmaster.pid").exists():
            stop = _command(run_dir, "postgres_stop", [PG_BIN / "pg_ctl.exe", "-D", cluster,
                               "-m", "fast", "-w", "stop"],
                            environment=isolated_environment, timeout=90, check=False)
            commands.append(stop)
            cleanup["postgres_stop_command"] = stop["status"]
        cleanup["postgres_port_closed"] = _port_closed(port)
        if cluster_log.exists():
            server_log = cluster_log.read_text(encoding="utf-8", errors="replace")
            tail = run_dir / "postgres_server_tail.log"
            with tail.open("x", encoding="utf-8", newline="\n") as output:
                output.write(server_log[-200_000:])
        if cleanup["postgres_port_closed"] and cleanup["postgres_stop_command"] in {"PASS", "NOT_NEEDED"}:
            try:
                cleanup["postgres_cluster_removed"] = _delete_owned_cluster(cluster, run_dir)
            except (OSError, RunnerError) as exc:
                cleanup["cluster_cleanup_error"] = f"{type(exc).__name__}: {exc}"
        else:
            cleanup["cluster_cleanup_error"] = "PostgreSQL stop/port check did not prove the owned cluster is stopped"

    tests["cleanup_complete"] = bool(cleanup["postgres_cluster_removed"]
                                     and cleanup["postgres_port_closed"]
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
        "postgres": {"host": "127.0.0.1", "port": port, "cluster_path": _relative(cluster),
                     "database": "r4_isolated", "django_test_database": "test_r4_isolated",
                     "knowledge_database_connected": False, "settings": "config.settings_research_test"},
        "redis": {"status": "NOT_RUN", "reason": preflight["redis_reason"]},
        "provider_calls": 0,
        "warehouse_reads": 0,
        "warehouse_writes": 0,
        "preflight": preflight,
        "commands": commands,
        "test_log": test_log,
        "cleanup": cleanup,
        "primary_error": primary_error,
    }
    _write_json(run_dir / "summary.json", summary)
    _write_json(run_dir / "environment.json", {
        "schema_version": "r4-sustained-prepared-job-environment/v1",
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
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["--inventory"]:
        try:
            print(json.dumps(_scan_test_inventory(), ensure_ascii=False, sort_keys=True))
            return 0
        except (OSError, RunnerError) as exc:
            print(json.dumps({"status": "FAIL", "error": f"{type(exc).__name__}: {exc}"},
                             ensure_ascii=False, sort_keys=True), file=sys.stderr)
            return 2
    if argv:
        print(json.dumps({"status": "FAIL", "error": "unsupported runner option"},
                         ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return 2
    try:
        exit_code, summary = run()
    except (OSError, RunnerError) as exc:
        print(json.dumps({"status": "FAIL", "error": f"{type(exc).__name__}: {exc}"},
                         ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps({
        "overall_status": summary["overall_status"],
        "postgres_integration_status": summary["postgres_integration_status"],
        "test_counts": summary["test_counts"],
        "redis_status": summary["redis"]["status"],
        "summary_path": next((item["log_path"].rsplit("/", 1)[0] + "/summary.json"
                               for item in summary["commands"]
                               if item["label"] == "r4_django_integration"), None),
        "cleanup": summary["cleanup"],
    }, ensure_ascii=False, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
