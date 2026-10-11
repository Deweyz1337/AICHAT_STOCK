"""Run the provider-free R4 continuation suite against a fresh loopback PostgreSQL cluster.

Redis coverage is enabled only when the local Docker daemon and an already
present redis:7-alpine image are available. This runner never pulls images,
uses shared databases/brokers, or imports the project's normal settings.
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
import time
import uuid


ROOT = Path(__file__).resolve().parents[1]
CONTINUATION_OUTPUT = ROOT / "output" / "r4_continuation_model_independent_20261011"
RUNS_ROOT = CONTINUATION_OUTPUT / "postgres_runs"
BACKEND = ROOT / "backend"
VENV_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
PG_BIN = Path(r"C:\Program Files\PostgreSQL\17\bin")
MODULES = (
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
EXPECTED_TESTS = 202
REDIS_TESTS = 4
REPORT_SCHEMA = "r4-continuation-postgres-run/v1"
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
TEST_SUMMARY_RE = re.compile(r"Ran\s+(\d+)\s+tests?\s+in\s+([0-9.]+)[ \t]*s\b")
RESULT_COUNTS_RE = re.compile(r"(?:FAILED|OK)\s*\(([^)]*)\)")
COUNT_RE = re.compile(r"(failures|errors|skipped)=(\d+)")


class RunnerError(RuntimeError):
    """A required isolated test-run step failed."""


def _relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _checked_path(path: Path, boundary: Path, *, allow_missing_final: bool = False) -> Path:
    """Resolve containment and reject symlink/junction traversal under a trusted boundary."""
    boundary_abs = Path(os.path.abspath(boundary))
    path_abs = Path(os.path.abspath(path))
    if path_abs == boundary_abs or not path_abs.is_relative_to(boundary_abs):
        raise RunnerError("test output path is outside its trusted parent")
    boundary_resolved = boundary_abs.resolve(strict=False)
    path_resolved = path_abs.resolve(strict=False)
    if path_resolved == boundary_resolved or not path_resolved.is_relative_to(boundary_resolved):
        raise RunnerError("resolved test output path is outside its trusted parent")
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    current = boundary_abs
    for part in path_abs.relative_to(boundary_abs).parts:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            if allow_missing_final and current == path_abs:
                return path_abs
            raise RunnerError("test output path component is missing")
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & reparse_flag:
            raise RunnerError("test output path contains a symlink or reparse point")
    return path_abs


def _ensure_output_directory(path: Path, boundary: Path) -> Path:
    """Create one missing output directory beneath a checked real parent."""
    boundary_abs = Path(os.path.abspath(boundary))
    path_abs = Path(os.path.abspath(path))
    if path_abs.parent != boundary_abs:
        raise RunnerError("test output directory is outside its trusted parent")
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    try:
        boundary_info = boundary_abs.lstat()
    except OSError as exc:
        raise RunnerError("trusted output boundary is unavailable") from exc
    if (stat.S_ISLNK(boundary_info.st_mode)
            or getattr(boundary_info, "st_file_attributes", 0) & reparse_flag):
        raise RunnerError("trusted output boundary contains a symlink or reparse point")
    if not stat.S_ISDIR(boundary_info.st_mode):
        raise RunnerError("trusted output boundary is not a directory")
    _checked_path(path_abs, boundary_abs, allow_missing_final=True)
    try:
        path_abs.mkdir()
    except FileExistsError:
        pass
    except OSError as exc:
        raise RunnerError("test output directory cannot be created safely") from exc
    try:
        path_info = path_abs.lstat()
    except OSError as exc:
        raise RunnerError("test output directory is unavailable") from exc
    if (stat.S_ISLNK(path_info.st_mode)
            or getattr(path_info, "st_file_attributes", 0) & reparse_flag):
        raise RunnerError("test output directory contains a symlink or reparse point")
    if not stat.S_ISDIR(path_info.st_mode):
        raise RunnerError("test output path component is not a directory")
    return _checked_path(path_abs, boundary_abs)


def _safe_output_root() -> Path:
    resolved_root = ROOT.resolve(strict=False)
    output_root = ROOT / "output"
    _ensure_output_directory(output_root, ROOT)
    _ensure_output_directory(CONTINUATION_OUTPUT, output_root)
    checked_output = _checked_path(output_root, ROOT)
    resolved_output = checked_output.resolve(strict=False)
    if resolved_output == resolved_root or not resolved_output.is_relative_to(resolved_root):
        raise RunnerError("resolved output directory is outside the project root")
    _checked_path(CONTINUATION_OUTPUT, output_root)
    resolved_output = output_root.resolve(strict=False)
    resolved_continuation = _checked_path(CONTINUATION_OUTPUT, ROOT).resolve(strict=False)
    if (resolved_continuation == resolved_output
            or not resolved_continuation.is_relative_to(resolved_output)
            or not resolved_continuation.is_relative_to(resolved_root)):
        raise RunnerError("continuation output path is outside the repository output directory")
    _checked_path(RUNS_ROOT, CONTINUATION_OUTPUT, allow_missing_final=True)
    RUNS_ROOT.mkdir(parents=True, exist_ok=True)
    checked_runs = _checked_path(RUNS_ROOT, ROOT)
    resolved_runs = checked_runs.resolve(strict=False)
    if (resolved_runs == resolved_continuation
            or not resolved_runs.is_relative_to(resolved_continuation)
            or not resolved_runs.is_relative_to(resolved_root)):
        raise RunnerError("postgres run output path is unsafe")
    return checked_runs


def _command(run_dir: Path, label: str, args, *, environment=None,
             timeout: int = 60, cwd: Path = BACKEND, check: bool = True) -> dict:
    log_path = run_dir / f"{label}.log"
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


def _read_log(run_dir: Path, result: dict) -> str:
    path = ROOT / result["log_path"]
    return path.read_text(encoding="utf-8", errors="replace")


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


def _discover_test_count() -> int:
    total = 0
    for dotted in MODULES:
        name = dotted.rsplit(".", 1)[1]
        source = BACKEND / "ai_chat" / f"{name}.py"
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for cls in (node for node in tree.body if isinstance(node, ast.ClassDef)):
            total += sum(
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name.startswith("test_")
                for node in cls.body
            )
    return total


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


def _redis_tests_status(redis_status: str, test_result: dict, tests: dict) -> str:
    """Account for the Redis slice only when its test process completed cleanly."""
    if redis_status != "READY":
        if tests.get("redis_skip_markers") == REDIS_TESTS and tests.get("skipped") == REDIS_TESTS:
            return "NOT_RUN"
        return "FAIL"

    redis_slice_passed = (
        test_result.get("exit_code") == 0
        and not test_result.get("timed_out")
        and tests.get("summary_found") is True
        and tests.get("ran") == EXPECTED_TESTS
        and tests.get("failures") == 0
        and tests.get("errors") == 0
        and tests.get("redis_skip_markers") == 0
    )
    return "PASS" if redis_slice_passed else "FAIL"


def _delete_owned_cluster(cluster: Path, run_dir: Path) -> bool:
    """Remove only the fresh cluster after verifying absolute containment and no reparse points."""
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
        raise RunnerError("refusing to remove a PostgreSQL cluster outside the project root")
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
                raise RunnerError("refusing to recursively remove a cluster containing a reparse point")
    shutil.rmtree(cluster_abs)
    return not cluster_abs.exists()


def _docker_preflight(run_dir: Path) -> tuple[dict, str | None]:
    executable = shutil.which("docker")
    if executable is None:
        return {"status": "NOT_RUN", "reason": "Docker CLI is unavailable"}, None
    daemon = _command(run_dir, "docker_version", [executable, "version", "--format", "{{.Server.Version}}"],
                      timeout=12, check=False)
    daemon_output = _read_log(run_dir, daemon).strip()
    if daemon["exit_code"] != 0 or daemon["timed_out"]:
        return {"status": "NOT_RUN", "reason": "Docker daemon unavailable",
                "preflight_log": daemon["log_path"]}, None
    image = _command(run_dir, "redis_image_inspect", [executable, "image", "inspect", "redis:7-alpine",
                      "--format", "{{.Id}}"], timeout=12, check=False)
    image_id = _read_log(run_dir, image).strip()
    if image["exit_code"] != 0 or image["timed_out"] or not image_id:
        return {"status": "NOT_RUN", "reason": "redis:7-alpine image is not already available; pulling is disabled",
                "preflight_log": image["log_path"], "docker_version": daemon_output,
                "docker_version_log": daemon["log_path"]}, None
    return {"status": "READY", "docker_version": daemon_output, "image_id": image_id,
            "image_source": "local image inspect only; no pull",
            "docker_version_log": daemon["log_path"], "image_inspect_log": image["log_path"]}, image_id


def _start_redis(run_dir: Path, docker: str, image_id: str) -> tuple[dict, str | None, int | None]:
    container = "r4-continuation-" + uuid.uuid4().hex[:12]
    start = _command(run_dir, "redis_container_start", [docker, "run", "--detach", "--rm", "--name", container,
                      "--label", "aichat.r4.continuation.test=true", "--publish", "127.0.0.1::6379", image_id],
                     timeout=45, check=False)
    if start["exit_code"] != 0 or start["timed_out"]:
        return {"status": "NOT_RUN", "reason": "dedicated Redis container did not start",
                "container_name": container, "start_log": start["log_path"]}, container, None
    inspect = _command(run_dir, "redis_container_inspect", [docker, "inspect", container,
                          "--format", "{{json .NetworkSettings.Ports}}"], timeout=15, check=False)
    if inspect["exit_code"] != 0 or inspect["timed_out"]:
        return {"status": "NOT_RUN", "reason": "could not inspect the dedicated Redis loopback binding",
                "container_name": container, "start_log": start["log_path"],
                "inspect_log": inspect["log_path"]}, container, None
    try:
        bindings = json.loads(_read_log(run_dir, inspect).strip())
        binding = bindings["6379/tcp"][0]
        redis_port = int(binding["HostPort"])
        host_ip = binding["HostIp"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError, ValueError):
        return {"status": "NOT_RUN", "reason": "Redis host binding was malformed",
                "container_name": container, "inspect_log": inspect["log_path"]}, container, None
    if host_ip != "127.0.0.1":
        return {"status": "NOT_RUN", "reason": "Redis binding is not loopback-only",
                "container_name": container, "host_ip": host_ip}, container, None
    from redis import Redis
    client = Redis(host="127.0.0.1", port=redis_port, socket_connect_timeout=1, socket_timeout=1)
    for _ in range(40):
        try:
            if client.ping():
                client.close()
                return {"status": "READY", "container_name": container,
                        "host": "127.0.0.1", "port": redis_port}, container, redis_port
        except Exception:
            time.sleep(0.2)
    client.close()
    return {"status": "NOT_RUN", "reason": "dedicated Redis did not become ready",
            "container_name": container, "host": "127.0.0.1", "port": redis_port}, container, None


def _stop_owned_redis(run_dir: Path, docker: str, container: str) -> tuple[str, list[dict]]:
    commands = []
    stop = _command(run_dir, "redis_container_stop", [docker, "stop", container],
                    timeout=30, check=False)
    commands.append(stop)
    if stop["exit_code"] == 0 and not stop["timed_out"]:
        return "STOPPED", commands
    inspect = _command(run_dir, "redis_container_cleanup_inspect", [docker, "inspect", container,
                         "--format", "{{.Id}}"], timeout=15, check=False)
    commands.append(inspect)
    inspect_text = _read_log(run_dir, inspect).lower()
    if inspect["exit_code"] != 0 and not inspect["timed_out"] and (
            "no such object" in inspect_text or "no such container" in inspect_text):
        return "ABSENT", commands
    return "FAILED_OR_UNKNOWN", commands


def _write_json(path: Path, data: dict) -> None:
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as output:
        output.write(payload)
        output.flush()
        os.fsync(output.fileno())


def run() -> tuple[int, dict]:
    runs_root = _safe_output_root()
    run_id = uuid.uuid4().hex
    run_dir = runs_root / run_id
    run_dir.mkdir()
    run_dir = _checked_path(run_dir, runs_root)
    if not run_dir.resolve(strict=False).is_relative_to(runs_root.resolve(strict=False)):
        raise RunnerError("fresh run directory escaped the output root")
    cluster = run_dir / "pgdata"
    cluster.mkdir()
    cluster_log = run_dir / "postgres-server.log"
    port = _free_loopback_port()
    docker_path = shutil.which("docker")
    commands: list[dict] = []
    preflight = {
        "venv_python": str(VENV_PYTHON),
        "venv_python_exists": VENV_PYTHON.is_file(),
        "postgres_bin": str(PG_BIN),
        "postgres_17_binaries_exist": all((PG_BIN / name).is_file()
                                          for name in ("initdb.exe", "pg_ctl.exe", "createdb.exe")),
        "redis": {"status": "NOT_RUN", "reason": "not checked yet"},
    }
    pg_started = False
    postgres_stop_command = None
    redis_container = None
    redis_port = None
    redis_report = {"status": "NOT_RUN", "reason": "Docker preflight incomplete"}
    tests = {"planned": EXPECTED_TESTS, "ran": 0, "passed": 0, "skipped": 0,
             "failures": 0, "errors": 0, "summary_found": False}
    test_command = None
    test_log = None
    primary_error = None
    cleanup = {"postgres_stop_command": "NOT_NEEDED", "postgres_port_closed": None,
               "postgres_cluster_removed": False, "redis_container_stop": "NOT_NEEDED"}
    exit_code = 1

    try:
        if not preflight["venv_python_exists"]:
            raise RunnerError("required project .venv/Scripts/python.exe is missing")
        if not preflight["postgres_17_binaries_exist"]:
            raise RunnerError("required PostgreSQL 17 tools are missing")
        actual_test_count = _discover_test_count()
        preflight["static_test_methods"] = actual_test_count
        if actual_test_count != EXPECTED_TESTS:
            raise RunnerError(f"expected {EXPECTED_TESTS} test methods, found {actual_test_count}")

        docker_status, image_id = _docker_preflight(run_dir)
        preflight["redis"] = docker_status
        if image_id and docker_path:
            redis_report, redis_container, redis_port = _start_redis(run_dir, docker_path, image_id)
            if redis_report["status"] != "READY":
                preflight["redis"]["container_start"] = redis_report

        commands.append(_command(run_dir, "postgres_initdb", [PG_BIN / "initdb.exe", "-D", cluster,
            "-U", "r4_test", "--auth=trust", "--encoding=UTF8", "--locale=C"], timeout=120))
        commands.append(_command(run_dir, "postgres_start", [PG_BIN / "pg_ctl.exe", "-D", cluster,
            "-l", cluster_log, "-o",
            f"-h 127.0.0.1 -p {port} -c listen_addresses=127.0.0.1 -c shared_buffers=64MB -c max_connections=24",
            "-w", "start"], timeout=90))
        pg_started = True
        commands.append(_command(run_dir, "postgres_createdb", [PG_BIN / "createdb.exe", "-h", "127.0.0.1",
            "-p", str(port), "-U", "r4_test", "r4_isolated"], timeout=45))

        environment = dict(os.environ)
        # Never inherit an ambient Redis or PostgreSQL test target: only this
        # run's loopback services may be exposed to the child test process.
        for key in ("R4_TEST_REDIS_PORT", "R4_TEST_PG_PORT", "R4_TEST_PG_DB"):
            environment.pop(key, None)
        environment["R4_TEST_PG_PORT"] = str(port)
        if redis_report["status"] == "READY" and redis_port is not None:
            environment["R4_TEST_REDIS_PORT"] = str(redis_port)

        test_command = [VENV_PYTHON, "manage.py", "test", *MODULES,
                        "--settings=config.settings_research_test", "--verbosity=2", "--noinput"]
        test_label = "r4_django_integration"
        test_result = _command(run_dir, test_label, test_command, environment=environment,
                               timeout=900, check=False)
        commands.append(test_result)
        test_log = test_result["log_path"]
        test_output = _read_log(run_dir, test_result)
        tests = _result_counts(test_output)
        tests["planned"] = EXPECTED_TESTS
        tests["expected_redis_skips_when_not_ready"] = REDIS_TESTS if redis_report["status"] != "READY" else 0
        tests["postgres_skip_markers"] = test_output.count("Requires isolated PostgreSQL")
        tests["redis_skip_markers"] = test_output.count("Requires disposable Redis")
        tests["process_exit_code"] = test_result["exit_code"]
        tests["process_timed_out"] = test_result["timed_out"]

        redis_skip_ok = (
            tests["redis_skip_markers"] == REDIS_TESTS and tests["skipped"] == REDIS_TESTS
            if redis_report["status"] != "READY"
            else tests["redis_skip_markers"] == 0
        )
        pg_ok = (test_result["exit_code"] == 0 and tests["summary_found"]
                 and tests["ran"] == EXPECTED_TESTS and tests["postgres_skip_markers"] == 0
                 and tests["failures"] == 0 and tests["errors"] == 0 and redis_skip_ok)
        tests["status"] = "PASS" if pg_ok else "FAIL"
        redis_report["tests_status"] = _redis_tests_status(redis_report["status"], test_result, tests)
        redis_report["tests_skipped"] = tests["redis_skip_markers"]
        redis_report["tests_expected"] = REDIS_TESTS
        exit_code = 0 if pg_ok else 2
    except (OSError, RunnerError) as exc:
        primary_error = f"{type(exc).__name__}: {exc}"
        exit_code = 2
    finally:
        if redis_container and docker_path:
            cleanup["redis_container_stop"], stop_commands = _stop_owned_redis(
                run_dir, docker_path, redis_container)
            commands.extend(stop_commands)
        if pg_started or (cluster / "postmaster.pid").exists():
            stop = _command(run_dir, "postgres_stop", [PG_BIN / "pg_ctl.exe", "-D", cluster,
                               "-m", "fast", "-w", "stop"], timeout=90, check=False)
            commands.append(stop)
            postgres_stop_command = stop
            cleanup["postgres_stop_command"] = stop["status"]
        cleanup["postgres_port_closed"] = _port_closed(port)
        if cluster_log.exists():
            # Save a bounded diagnostic copy before deleting the ephemeral data cluster.
            server_log = cluster_log.read_text(encoding="utf-8", errors="replace")
            (run_dir / "postgres_server_tail.log").write_text(server_log[-200_000:], encoding="utf-8")
        stop_is_safe = cleanup["postgres_stop_command"] in {"PASS", "NOT_NEEDED"}
        if cleanup["postgres_port_closed"] and stop_is_safe:
            try:
                cleanup["postgres_cluster_removed"] = _delete_owned_cluster(cluster, run_dir)
            except (OSError, RunnerError) as exc:
                cleanup["postgres_cluster_removed"] = False
                cleanup["cluster_cleanup_error"] = f"{type(exc).__name__}: {exc}"
        else:
            cleanup["postgres_cluster_removed"] = False
            cleanup["cluster_cleanup_error"] = "PostgreSQL stop/port check did not prove the owned cluster is stopped"

    tests["planned"] = EXPECTED_TESTS
    tests["cleanup_complete"] = bool(cleanup["postgres_cluster_removed"]
                                     and cleanup["postgres_port_closed"]
                                     and cleanup["postgres_stop_command"] in {"PASS", "NOT_NEEDED"}
                                     and cleanup["redis_container_stop"] in {"STOPPED", "ABSENT", "NOT_NEEDED"})
    if tests.get("status") == "PASS" and not tests["cleanup_complete"]:
        tests["status"] = "FAIL_CLEANUP"
        exit_code = 2
    if primary_error:
        tests["status"] = "NOT_RUN" if tests.get("ran", 0) == 0 else "FAIL"

    overall = ("PASS" if tests.get("status") == "PASS" and redis_report.get("tests_status") == "PASS"
               else "PARTIAL_REDIS_NOT_RUN" if tests.get("status") == "PASS"
               and redis_report.get("tests_status") == "NOT_RUN" else "FAIL")
    summary = {
        "schema_version": REPORT_SCHEMA,
        "run_id": run_id,
        "overall_status": overall,
        "postgres_integration_status": tests.get("status", "NOT_RUN"),
        "planned_tests": EXPECTED_TESTS,
        "redis_dependent_test_count": REDIS_TESTS,
        "test_counts": tests,
        "postgres": {"host": "127.0.0.1", "port": port, "cluster_path": _relative(cluster),
                     "database": "r4_isolated", "django_test_database": "test_r4_isolated",
                     "knowledge_database_connected": False, "settings": "config.settings_research_test"},
        "redis": redis_report,
        "preflight": preflight,
        "commands": commands,
        "test_log": test_log,
        "cleanup": cleanup,
        "primary_error": primary_error,
    }
    _write_json(run_dir / "summary.json", summary)
    environment_receipt = {
        "schema_version": "r4-continuation-test-environment/v1",
        "run_id": run_id,
        "postgres_host": "127.0.0.1",
        "postgres_port": port,
        "postgres_cluster_removed": cleanup["postgres_cluster_removed"],
        "postgres_database": "r4_isolated",
        "django_test_database": "test_r4_isolated",
        "knowledge_database_connected": False,
        "settings_module": "config.settings_research_test",
        "redis_status": redis_report.get("tests_status", "NOT_RUN"),
        "redis_host": redis_report.get("host"),
        "redis_port": redis_report.get("port"),
        "redis_container_name": redis_container,
        "redis_container_cleanup": cleanup["redis_container_stop"],
        "provider_calls": 0,
        "warehouse_writes": 0,
    }
    _write_json(run_dir / "environment.json", environment_receipt)
    return exit_code, summary


def main() -> int:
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
        "redis_status": summary["redis"].get("tests_status", "NOT_RUN"),
        "summary_path": next(
            command["log_path"].rsplit("/", 1)[0] + "/summary.json"
            for command in summary["commands"] if command["label"] == "r4_django_integration"
        ) if summary["test_log"] else None,
        "cleanup": summary["cleanup"],
    }, ensure_ascii=False, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
