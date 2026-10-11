"""Explicitly opted-in, read-only dependency probe for the configured R4 warehouse."""
from __future__ import annotations

import argparse
import ast
import json
import os
from pathlib import Path
import stat
import sys


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
R4_INTERNAL_SETTINGS = BACKEND / "config" / "settings_research_internal.py"
EXPECTED_ENV_KEYS = {
    "host": "R4_KNOWLEDGE_HOST",
    "port": "R4_KNOWLEDGE_PORT",
    "dbname": "R4_KNOWLEDGE_DB",
    "user": "R4_KNOWLEDGE_USER",
    "password": "R4_KNOWLEDGE_PASSWORD",
}


class _InvalidArguments(Exception):
    pass


class _QuietArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's normal error includes user-supplied tokens, which may be sensitive.
        raise _InvalidArguments from None


def _literal_env_expression(node, *, key: str, allow_int: bool):
    if allow_int and isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "int":
        if len(node.args) != 1 or node.keywords:
            raise ValueError
        node = node.args[0]
        cast_int = True
    else:
        cast_int = False
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get" and isinstance(node.func.value, ast.Attribute)
            and node.func.value.attr == "environ" and isinstance(node.func.value.value, ast.Name)
            and node.func.value.value.id == "os" and len(node.args) == 2 and not node.keywords
            and isinstance(node.args[0], ast.Constant) and node.args[0].value == key
            and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, (str, int))):
        raise ValueError
    value = os.environ.get(key, node.args[1].value)
    return int(value) if cast_int else value


def _load_configured_r4_target() -> dict:
    """Read only the R4 warehouse assignment; do not import the wider settings module."""
    expected_path = Path(os.path.abspath(R4_INTERNAL_SETTINGS))
    root_path = Path(os.path.abspath(ROOT))
    if expected_path == root_path or not expected_path.is_relative_to(root_path):
        raise ValueError
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    current = root_path
    for part in expected_path.relative_to(root_path).parts:
        current = current / part
        info = current.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & reparse_flag:
            raise ValueError
    if not expected_path.is_file():
        raise ValueError
    source_path = expected_path
    source = source_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(source_path))
    assignment = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "RESEARCH_WAREHOUSE"
            for target in node.targets
        ):
            assignment = node.value
            break
    if not isinstance(assignment, ast.Dict) or len(assignment.keys) != len(EXPECTED_ENV_KEYS):
        raise ValueError
    config = {}
    for key_node, value_node in zip(assignment.keys, assignment.values):
        if not isinstance(key_node, ast.Constant) or key_node.value not in EXPECTED_ENV_KEYS:
            raise ValueError
        key = key_node.value
        config[key] = _literal_env_expression(
            value_node, key=EXPECTED_ENV_KEYS[key], allow_int=(key == "port")
        )
    if set(config) != set(EXPECTED_ENV_KEYS):
        raise ValueError
    return config


def _emit(payload: dict) -> None:
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def main(argv=None) -> int:
    parser = _QuietArgumentParser(
        description="Probe only the configured loopback R4 warehouse dependency."
    )
    parser.add_argument(
        "--live-read", action="store_true",
        help="explicitly allow the bounded connection/read-only/catalog probe",
    )
    try:
        args = parser.parse_args(argv)
    except _InvalidArguments:
        _emit({"schema_version": "r4-source-diagnostic/v1", "status": "NOT_RUN",
               "reason": "invalid_arguments"})
        return 2
    except SystemExit as exit_request:
        return int(exit_request.code or 0)

    if not args.live_read:
        _emit({"schema_version": "r4-source-diagnostic/v1", "status": "NOT_RUN",
               "reason": "explicit_live_read_required"})
        return 3

    # Import the pure probe only after explicit opt-in. The profile is parsed for
    # its five R4_KNOWLEDGE_* settings without importing Django settings, loading
    # .env/provider files, or touching unrelated local session state.
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    from ai_chat.infrastructure.research_source_diagnostics import probe_research_source

    try:
        config = _load_configured_r4_target()
    except Exception:
        result = probe_research_source(None)
    else:
        result = probe_research_source(config)
    _emit(result)
    return 0 if result.get("status") == "PASS" else 2 if result.get("status") == "FAIL" else 3


if __name__ == "__main__":
    raise SystemExit(main())
