"""Create a loopback-only disposable PostgreSQL cluster and run R4 acceptance.

Never connects to project knowledge databases. Stops only this harness cluster.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import uuid
import time


ROOT = Path(__file__).resolve().parents[1]
PG_BIN = Path(r"C:\Program Files\PostgreSQL\17\bin")
OUTPUT = Path(os.environ.get("R4_TEST_OUTPUT_ROOT", str(ROOT / "output" / "r4_continuation_20261008"))).resolve()
if not OUTPUT.is_relative_to((ROOT / "output").resolve()):
    raise ValueError("R4 acceptance output must stay in the project output directory")
CLUSTER = OUTPUT / ("pg-test-" + uuid.uuid4().hex[:10])
FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def command(args, *, env=None):
    # Windows pg_ctl descendants may inherit a pipe and keep communicate()
    # blocked after the controller exits. A file avoids waiting for pipe EOF.
    log_path = OUTPUT / ("command-" + uuid.uuid4().hex[:10] + ".log")
    with log_path.open("w", encoding="utf-8") as log:
        result = subprocess.run([str(item) for item in args], cwd=ROOT / "backend", env=env,
                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                timeout=120, creationflags=FLAGS)
    output = log_path.read_text(encoding="utf-8", errors="replace")
    print(output, flush=True)
    if result.returncode:
        raise RuntimeError(f"Command {Path(str(args[0])).name} failed with code {result.returncode}")
    return output


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    CLUSTER.mkdir()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    started = False
    redis_container = None
    try:
        command([PG_BIN / "initdb.exe", "-D", CLUSTER, "-U", "r4_test", "--auth=trust", "--encoding=UTF8", "--locale=C"])
        command([PG_BIN / "pg_ctl.exe", "-D", CLUSTER, "-l", CLUSTER / "server.log", "-o",
                 f"-h 127.0.0.1 -p {port} -c shared_buffers=64MB -c max_connections=24", "-w", "start"])
        started = True
        command([PG_BIN / "createdb.exe", "-h", "127.0.0.1", "-p", port, "-U", "r4_test", "r4_isolated"])
        environment = dict(os.environ)
        environment["R4_TEST_PG_PORT"] = str(port)
        image_id = command(["docker", "image", "inspect", "redis:7-alpine", "--format", "{{.Id}}"]).strip()
        redis_container = "r4-test-" + uuid.uuid4().hex[:10]
        command(["docker", "run", "--detach", "--rm", "--name", redis_container,
                 "--label", "aichat.r4.disposable=true", "--publish", "127.0.0.1::6379", image_id])
        binding = json.loads(command(["docker", "inspect", redis_container, "--format", "{{json .NetworkSettings.Ports}}"])
                             .strip())["6379/tcp"][0]
        redis_port = int(binding["HostPort"])
        environment["R4_TEST_REDIS_PORT"] = str(redis_port)
        from redis import Redis
        redis = Redis(host="127.0.0.1", port=redis_port, socket_connect_timeout=1)
        for _ in range(50):
            try:
                if redis.ping():
                    break
            except Exception:
                time.sleep(0.1)
        else:
            raise RuntimeError("Disposable Redis did not become ready")
        output = command([sys.executable, "manage.py", "test", "ai_chat.tests_research_contracts",
            "ai_chat.tests_research_lifecycle", "ai_chat.tests_research_execution", "ai_chat.tests_research_evidence",
            "ai_chat.tests_research_repository", "ai_chat.tests_research_concurrency", "ai_chat.tests_research_api",
            "ai_chat.tests_research_transport", "ai_chat.tests_research_live", "ai_chat.tests_research_live_storage",
            "ai_chat.tests_research_preparation",
            "--settings=config.settings_research_test", "--verbosity=2", "--noinput"], env=environment)
        (OUTPUT / "postgres_acceptance.log").write_text(output, encoding="utf-8")
        (OUTPUT / "postgres_environment.json").write_text(json.dumps({
            "cluster": str(CLUSTER), "host": "127.0.0.1", "port": port,
            "database": "test_r4_isolated", "knowledge_connected": False,
            "redis_container": redis_container, "redis_port": redis_port, "redis_image": image_id,
        }, indent=2), encoding="utf-8")
    finally:
        try:
            if redis_container:
                command(["docker", "stop", redis_container])
        finally:
            if started or (CLUSTER / "postmaster.pid").exists():
                command([PG_BIN / "pg_ctl.exe", "-D", CLUSTER, "-m", "fast", "-w", "stop"])


if __name__ == "__main__":
    main()
