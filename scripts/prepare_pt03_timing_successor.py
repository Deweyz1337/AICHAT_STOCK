"""Prepare a static, opt-in PT03 timing successor from pinned historical files.

The builder only reads source text, verifies hashes, parses Python ASTs, and
writes a new output bundle. It never imports the project, starts a worker,
loads settings, or accesses a database.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path

PT03_RELATIVE = Path(
    "output/r3_g2_ui_20261008/full_runtime_enable001/"
    "ts07_pt03_combined_runtime_candidate001"
)
PINS = {
    "repository": "b3cfd3cea3b3fa314736d6fa96a8644154248d382674fe5395adc7a3e7cd8ac0",
    "service": "70941e1e50c47ad99a2ad7f69599a542bf022fa6a94cab3a3259cef3e95e9760",
    "worker": "fb641b2c50d8c67da79dda30b617c04374132cc7e06531ce1a864f03d8387af3",
    "timing_helper": "cd160c6e57912d0b89f703792ea4272a649e349bbd234ea3508c8b02f5d81c50",
}

REPOSITORY_RELATIVE = Path(
    "evidence/current_chat_rollout_preparation216/"
    "msn_role_reference_binding_successor001/overlay/backend/ai_chat/"
    "infrastructure/g2_test_financial_snapshot_repository.py"
)
SERVICE_RELATIVE = Path(
    "evidence/current_chat_rollout_preparation219/"
    "strict_compatibility_successor001/consumer_successors/"
    "service_ts07_validation_origin_compatibility001.py"
)
WORKER_RELATIVE = Path("backend/ai_chat/infrastructure/g2_ui_snapshot_native_worker.py")
TIMING_HELPER_RELATIVE = Path("backend/ai_chat/infrastructure/g2_phase_timing.py")

OUTPUT_RELATIVE = Path("output/lq_pt_timeout_offline_20261016")
TIMING_ENV = "AI_CHAT_G2_PT03_PHASE_TIMING"
TRACE_PROBE_TEMPLATE = r'''"""Synthetic comparison of the exact pinned PT03 trace callback before/after."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path

PT03_RELATIVE = Path("output/r3_g2_ui_20261008/full_runtime_enable001/ts07_pt03_combined_runtime_candidate001")
REPOSITORY_RELATIVE = Path(
    "evidence/current_chat_rollout_preparation216/msn_role_reference_binding_successor001/"
    "overlay/backend/ai_chat/infrastructure/g2_test_financial_snapshot_repository.py"
)
DERIVATIVE_RELATIVE = Path("backend/ai_chat/infrastructure/g2_test_financial_snapshot_repository.py")
EXPECTED_SOURCE_SHA = "__SOURCE_SHA__"
EXPECTED_DERIVATIVE_SHA = "__DERIVATIVE_SHA__"
SOURCE_ROOT: Path | None = None


def _function_source(source: str, name: str) -> str:
    tree = ast.parse(source)
    matches = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == name
    ]
    if len(matches) != 1:
        raise AssertionError("expected exactly one " + name)
    node = matches[0]
    return "".join(source.splitlines(keepends=True)[node.lineno - 1 : node.end_lineno])


def _literal_assignment(source: str, name: str):
    tree = ast.parse(source)
    matches = [
        node for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)
    ]
    if len(matches) != 1:
        raise AssertionError("expected one assignment for " + name)
    return ast.literal_eval(matches[0].value)


def _load_trace_function(source: str, filename: str, path_counter: dict[str, int]):
    class CountingPath:
        def __init__(self, value):
            self.value = Path(value)

        def resolve(self, *args, **kwargs):
            path_counter["resolve"] += 1
            return self.value.resolve(*args, **kwargs)

        def read_bytes(self):
            return self.value.read_bytes()

    namespace = {
        "Path": CountingPath,
        "hashlib": hashlib,
        "json": json,
        "re": re,
        "sys": sys,
    }
    exec(compile(source, filename, "exec"), namespace, namespace)
    return namespace["_pt03_trace_verification_call"]


class PT03StageError(Exception):
    pass


def _module(path: Path, source: str, **bindings):
    path.write_text(source, encoding="utf-8")
    namespace = {"__file__": str(path), **bindings}
    exec(compile(source, str(path), "exec"), namespace, namespace)
    return types.SimpleNamespace(**namespace)


def _run_fixture(
    trace_source: str,
    trace_filename: str,
    reader,
    stage,
    unrelated,
    path_counter,
    *,
    mode="success",
    wrong_origin=None,
):
    trace_function = _load_trace_function(trace_source, trace_filename, path_counter)

    def invoke():
        unrelated()
        if wrong_origin is not None:
            rogue_result = wrong_origin.verify_pt03_envelope_readonly()
            if mode == "wrong_origin_only":
                return bool(rogue_result and stage.verify_exact_pt03_staged_envelope())
        if mode == "raise":
            reader.verify_pt03_envelope_readonly()
            stage.verify_exact_pt03_staged_envelope()
            return True
        if mode == "caught_stage_error":
            reader.verify_pt03_envelope_readonly()
            try:
                stage.verify_exact_pt03_staged_envelope()
            except PT03StageError:
                return False
            return True
        return (
            reader.verify_pt03_envelope_readonly()
            and stage.verify_exact_pt03_staged_envelope()
        )

    return trace_function(reader, stage, {"synthetic": "rule"}, invoke)


class TracePrefilterSyntheticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if SOURCE_ROOT is None:
            raise AssertionError("--source-root must be supplied before unittest.main")
        source_path = (SOURCE_ROOT.resolve() / PT03_RELATIVE / REPOSITORY_RELATIVE)
        successor_root = Path(__file__).resolve().parents[1]
        derivative_path = successor_root / DERIVATIVE_RELATIVE
        source_raw = source_path.read_bytes()
        derivative_raw = derivative_path.read_bytes()
        if hashlib.sha256(source_raw).hexdigest() != EXPECTED_SOURCE_SHA:
            raise AssertionError("historical repository pin mismatch")
        if hashlib.sha256(derivative_raw).hexdigest() != EXPECTED_DERIVATIVE_SHA:
            raise AssertionError("prepared repository pin mismatch")
        cls.original_repository = source_raw.decode("utf-8")
        cls.derivative_repository = derivative_raw.decode("utf-8")
        cls.original_source = _function_source(cls.original_repository, "_pt03_trace_verification_call")
        cls.derivative_source = _function_source(cls.derivative_repository, "_pt03_trace_verification_call")
        original_bootstrap = _literal_assignment(cls.original_repository, "_COMBINED_TS07_WORKER_BOOTSTRAP")
        derivative_original_bootstrap = _literal_assignment(
            cls.derivative_repository, "_COMBINED_TS07_WORKER_BOOTSTRAP"
        )
        timing_bootstrap = _literal_assignment(
            cls.derivative_repository, "_PT03_TIMING_WORKER_BOOTSTRAP"
        )
        if original_bootstrap != derivative_original_bootstrap:
            raise AssertionError("default bootstrap body changed")
        if (
            'timed_phase("source_bundle_validation")' not in timing_bootstrap
            or '"ai_chat.infrastructure.g2_phase_timing"' not in timing_bootstrap
            or "pt03_timing_helper_origin_or_pin_mismatch" not in timing_bootstrap
            or timing_bootstrap.index('timed_phase("source_bundle_validation")')
                > timing_bootstrap.index("runpy.run_path(str(worker), run_name=\"__main__\")")
        ):
            raise AssertionError("separate timing bootstrap wiring is incomplete")
        # The pinned diagnostic retains only workspace-relative frames.
        # Keep owned fixtures beneath that workspace without relying on TEMP.
        owned_temp_root = SOURCE_ROOT.resolve() / "tmp/lq_pt_timeout_offline_20261016"
        owned_temp_root.mkdir(parents=True, exist_ok=True)
        cls.temp = tempfile.TemporaryDirectory(prefix="pt03-trace-synthetic-", dir=owned_temp_root)
        root = Path(cls.temp.name)
        reader_path = root / "reader_fixture.py"
        false_reader_path = root / "reader_false_fixture.py"
        stage_path = root / "stage_fixture.py"
        error_stage_path = root / "stage_error_fixture.py"
        rogue_path = root / "wrong_origin_fixture.py"
        noise_path = root / "unrelated_fixture.py"
        cls.reader = _module(
            reader_path, "def verify_pt03_envelope_readonly():\n    return True\n"
        )
        cls.false_reader = _module(
            false_reader_path, "def verify_pt03_envelope_readonly():\n    return False\n"
        )
        cls.stage = _module(
            stage_path, "def verify_exact_pt03_staged_envelope():\n    return True\n"
        )
        cls.error_stage = _module(
            error_stage_path,
            "def verify_exact_pt03_staged_envelope():\n    raise PT03StageError('synthetic')\n",
            PT03StageError=PT03StageError,
        )
        cls.rogue = _module(
            rogue_path, "def verify_pt03_envelope_readonly():\n    return True\n"
        )
        noise = _module(
            noise_path,
            "def unrelated_leaf(value):\n    return value + 1\n\n"
            "def unrelated_work():\n    total = 0\n"
            "    for value in range(200):\n        total += unrelated_leaf(value)\n"
            "    return total\n"
        )
        cls.unrelated = staticmethod(noise.unrelated_work)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_unrelated_frames_skip_path_resolution(self):
        self.assertIsNone(sys.gettrace(), "run this probe without an active debugger/profiler")
        before_count = {"resolve": 0}
        after_count = {"resolve": 0}
        before = _run_fixture(
            self.original_source, "<original-trace>", self.reader, self.stage,
            self.unrelated, before_count,
        )
        after = _run_fixture(
            self.derivative_source, "<prepared-trace>", self.reader, self.stage,
            self.unrelated, after_count,
        )
        self.assertLess(after_count["resolve"], before_count["resolve"])
        self.assertEqual(after_count["resolve"], 7)
        self.assertTrue(before_count["resolve"] > 7)
        self.assertEqual(before, after)
        print(json.dumps({
            "synthetic_path_resolve_calls_before": before_count["resolve"],
            "synthetic_path_resolve_calls_after": after_count["resolve"],
            "historical_latency_causality": "NOT_PROVEN",
        }, sort_keys=True))

    def test_false_return_keeps_identical_verifier_diagnostics(self):
        before = _run_fixture(
            self.original_source, "<original-false>", self.false_reader, self.stage,
            self.unrelated, {"resolve": 0},
        )
        after = _run_fixture(
            self.derivative_source, "<prepared-false>", self.false_reader, self.stage,
            self.unrelated, {"resolve": 0},
        )
        self.assertEqual(before, after)
        self.assertFalse(after[0])
        self.assertFalse(after[1]["reader_return_bool"])
        self.assertIsNone(after[1]["stage_return_line"])

    def test_caught_stage_exception_diagnostics_are_identical(self):
        before = _run_fixture(
            self.original_source, "<original-exception>", self.reader, self.error_stage,
            self.unrelated, {"resolve": 0}, mode="caught_stage_error",
        )
        after = _run_fixture(
            self.derivative_source, "<prepared-exception>", self.reader, self.error_stage,
            self.unrelated, {"resolve": 0}, mode="caught_stage_error",
        )
        self.assertEqual(before, after)
        self.assertFalse(after[0])
        self.assertEqual(after[1]["stage_exception_types"], ["PT03StageError"])
        chain = after[1]["stage_exception_chain"]
        self.assertIsInstance(chain, list)
        self.assertGreaterEqual(len(chain), 1)
        self.assertLessEqual(len(chain), 8)
        self.assertEqual(set(chain[-1]), {"path", "function", "line"})
        self.assertEqual(after[1]["stage_exception_origin"], chain[-1])

    def test_same_name_wrong_origin_does_not_become_reader_observation(self):
        before = _run_fixture(
            self.original_source, "<original-wrong-origin>", self.reader, self.stage,
            self.unrelated, {"resolve": 0}, mode="wrong_origin_only", wrong_origin=self.rogue,
        )
        after = _run_fixture(
            self.derivative_source, "<prepared-wrong-origin>", self.reader, self.stage,
            self.unrelated, {"resolve": 0}, mode="wrong_origin_only", wrong_origin=self.rogue,
        )
        self.assertEqual(before, after)
        self.assertTrue(after[0])
        self.assertIsNone(after[1]["reader_return_line"])
        self.assertIsNone(after[1]["reader_return_bool"])
        self.assertTrue(after[1]["stage_return_bool"])

    def test_preexisting_trace_bypasses_new_trace_without_replacement(self):
        self.assertIsNone(sys.gettrace(), "run this probe without an active debugger/profiler")
        previous = sys.gettrace()
        def sentinel(frame, event, arg):
            return sentinel
        try:
            sys.settrace(sentinel)
            result, diagnostic = _run_fixture(
                self.derivative_source, "<prepared-existing-trace>", self.reader, self.stage,
                self.unrelated, {"resolve": 0},
            )
            self.assertTrue(result)
            self.assertFalse(diagnostic["trace_installed"])
            self.assertIs(sys.gettrace(), sentinel)
        finally:
            sys.settrace(previous)

    def test_trace_restored_after_verifier_exception(self):
        self.assertIsNone(sys.gettrace(), "run this probe without an active debugger/profiler")
        previous = sys.gettrace()
        for source, filename in (
            (self.original_source, "<original-raised-exception>"),
            (self.derivative_source, "<prepared-raised-exception>"),
        ):
            with self.assertRaisesRegex(PT03StageError, "synthetic"):
                _run_fixture(
                    source, filename, self.reader, self.error_stage,
                    self.unrelated, {"resolve": 0}, mode="raise",
                )
            self.assertIs(sys.gettrace(), previous)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", type=Path, required=True)
    arguments, unittest_arguments = parser.parse_known_args()
    SOURCE_ROOT = arguments.source_root
    sys.argv = [sys.argv[0], *unittest_arguments]
    unittest.main(verbosity=2)
'''


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _read_pinned(path: Path, expected: str, label: str) -> str:
    raw = path.read_bytes()
    if label == "timing helper":
        raw = raw.replace(b"\r\n", b"\n")
    actual = _sha(raw)
    if actual != expected:
        raise RuntimeError(f"{label} source pin mismatch: {actual}")
    return raw.decode("utf-8")


def _replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"patch anchor mismatch for {label}: expected 1, got {count}")
    return text.replace(old, new, 1)


def _line_indices(lines: list[str], marker: str, start: int = 0) -> list[int]:
    return [index for index in range(start, len(lines)) if marker in lines[index]]


def _wrap_region(
    source: str,
    start_marker: str,
    end_marker: str,
    phase: str,
    *,
    start_occurrence: int = 0,
    end_occurrence: int = 0,
) -> str:
    """Wrap [start_marker, end_marker) with a timing span, preserving code."""
    lines = source.splitlines(keepends=True)
    starts = _line_indices(lines, start_marker)
    if start_occurrence >= len(starts):
        raise RuntimeError(f"missing phase start anchor: {start_marker}")
    start = starts[start_occurrence]
    ends = _line_indices(lines, end_marker, start + 1)
    if end_occurrence >= len(ends):
        raise RuntimeError(f"missing phase end anchor after {start_marker}: {end_marker}")
    end = ends[end_occurrence]
    if end <= start:
        raise RuntimeError(f"invalid phase region: {phase}")
    indent = lines[start][: len(lines[start]) - len(lines[start].lstrip())]
    body = []
    for line in lines[start:end]:
        if line.strip():
            if not line.startswith(indent):
                raise RuntimeError(f"indentation mismatch in phase region: {phase}")
            body.append(indent + "    " + line[len(indent) :])
        else:
            body.append(line)
    wrapped = [indent + f"with timed_phase({phase!r}):\n", *body]
    return "".join([*lines[:start], *wrapped, *lines[end:]])


def _wrap_single_line(source: str, marker: str, phase: str) -> str:
    lines = source.splitlines(keepends=True)
    found = _line_indices(lines, marker)
    if len(found) != 1:
        raise RuntimeError(f"single-line phase anchor mismatch {marker!r}: {len(found)}")
    index = found[0]
    line = lines[index]
    indent = line[: len(line) - len(line.lstrip())]
    lines[index : index + 1] = [
        indent + f"with timed_phase({phase!r}):\n",
        indent + "    " + line[len(indent) :],
    ]
    return "".join(lines)


def _insert_timing_import(source: str, *, worker: bool = False) -> str:
    if "g2_phase_timing import" in source:
        raise RuntimeError("source already contains timing helper import")
    if worker:
        return _replace_once(
            source,
            "if str(_WORKSPACE_BACKEND) not in sys.path:\n    sys.path.append(str(_WORKSPACE_BACKEND))\n",
            "if str(_WORKSPACE_BACKEND) not in sys.path:\n    sys.path.append(str(_WORKSPACE_BACKEND))\n\n"
            "import ai_chat.infrastructure.g2_phase_timing as _pt03_timing_helper\n"
            "from ai_chat.infrastructure.g2_phase_timing import timed_phase\n"
            "_pt03_timing_helper_path = (PROJECT_ROOT / \"ai_chat\" / \"infrastructure\" / \"g2_phase_timing.py\").resolve()\n"
            "if (Path(str(getattr(_pt03_timing_helper, \"__file__\", \"\"))).resolve() != _pt03_timing_helper_path\n"
            "    or Path(str(getattr(getattr(_pt03_timing_helper, \"__spec__\", None), \"origin\", \"\"))).resolve() != _pt03_timing_helper_path\n"
            f"    or hashlib.sha256(_pt03_timing_helper_path.read_bytes()).hexdigest() != \"{PINS['timing_helper']}\"):\n"
            "    raise RuntimeError(\"pt03_timing_helper_origin_or_pin_mismatch\")\n",
            "worker timing import after package-path setup",
        )
    import_line = (
        "from ai_chat.infrastructure.g2_phase_timing import observed_phase, timed_phase\n"
    )
    return _replace_once(
        source,
        "from __future__ import annotations\n",
        "from __future__ import annotations\n\n" + import_line,
        "timing import",
    )


def _function_node(tree: ast.AST, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    matches = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
    ]
    if len(matches) != 1:
        raise RuntimeError(f"function selection mismatch for {name}: {len(matches)}")
    return matches[0]


def _decorate_function(source: str, name: str, phase: str) -> str:
    tree = ast.parse(source)
    function = _function_node(tree, name)
    lines = source.splitlines(keepends=True)
    insert_at = function.lineno - 1
    lines.insert(insert_at, f"{' ' * function.col_offset}@observed_phase({phase!r})\n")
    return "".join(lines)


def _wrap_ast_node(
    source: str,
    function_name: str,
    marker: str,
    phase: str,
    *,
    node_type: type[ast.stmt] | None = None,
    must_contain: str | None = None,
) -> str:
    tree = ast.parse(source)
    function = _function_node(tree, function_name)
    lines = source.splitlines(keepends=True)
    marker_lines = [
        index + 1
        for index in range(function.lineno - 1, function.end_lineno or function.lineno)
        if marker in lines[index]
    ]
    if not marker_lines:
        raise RuntimeError(f"AST anchor missing {function_name}:{marker!r}")
    candidates: list[ast.stmt] = []
    for node in ast.walk(function):
        if not isinstance(node, ast.stmt):
            continue
        if node_type is not None and not isinstance(node, node_type):
            continue
        segment = "".join(lines[node.lineno - 1 : node.end_lineno or node.lineno])
        if must_contain is not None and must_contain not in segment:
            continue
        if not any(
            node.lineno <= target_line <= (node.end_lineno or node.lineno)
            for target_line in marker_lines
        ):
            continue
        candidates.append(node)
    if not candidates:
        raise RuntimeError(f"AST statement not found for {function_name}:{marker!r}")
    node = min(candidates, key=lambda item: ((item.end_lineno or item.lineno) - item.lineno, -item.lineno))
    start = node.lineno - 1
    end = node.end_lineno or node.lineno
    indent = " " * node.col_offset
    body = []
    for line in lines[start:end]:
        if line.strip():
            body.append(indent + "    " + line[len(indent) :])
        else:
            body.append(line)
    lines[start:end] = [indent + f"with timed_phase({phase!r}):\n", *body]
    return "".join(lines)


def _wrap_function_tail(source: str, function_name: str, start_marker: str, phase: str) -> str:
    tree = ast.parse(source)
    function = _function_node(tree, function_name)
    lines = source.splitlines(keepends=True)
    found = [
        index
        for index in range(function.lineno - 1, function.end_lineno or function.lineno)
        if start_marker in lines[index]
    ]
    if len(found) != 1:
        raise RuntimeError(f"function-tail anchor mismatch {function_name}:{start_marker!r}")
    start = found[0]
    end = function.end_lineno or function.lineno
    indent = lines[start][: len(lines[start]) - len(lines[start].lstrip())]
    body = []
    for line in lines[start:end]:
        if line.strip():
            body.append(indent + "    " + line[len(indent) :])
        else:
            body.append(line)
    lines[start:end] = [indent + f"with timed_phase({phase!r}):\n", *body]
    return "".join(lines)


def _replace_in_function(source: str, function_name: str, old: str, new: str, label: str) -> str:
    tree = ast.parse(source)
    function = _function_node(tree, function_name)
    lines = source.splitlines(keepends=True)
    start = function.lineno - 1
    end = function.end_lineno or function.lineno
    function_source = "".join(lines[start:end])
    function_source = _replace_once(function_source, old, new, label)
    lines[start:end] = [function_source]
    return "".join(lines)


def _instrument_service(source: str) -> str:
    source = _insert_timing_import(source)
    source = source.replace(
        "from ai_chat.infrastructure.g2_phase_timing import observed_phase, timed_phase\n",
        "from ai_chat.infrastructure.g2_phase_timing import timing_session, timed_phase\n",
        1,
    )
    timing_decorator = '''\
import functools as _pt03_functools
import json as _pt03_json
import os as _pt03_os
import sys as _pt03_sys


def _pt03_phase_observed_service(function):
    @_pt03_functools.wraps(function)
    def wrapped(*args, **kwargs):
        if _pt03_os.environ.get("AI_CHAT_G2_PT03_PHASE_TIMING") != "1":
            return function(*args, **kwargs)
        with timing_session() as session:
            try:
                with timed_phase("service_total"):
                    return function(*args, **kwargs)
            finally:
                try:
                    summary = session.summary()
                    _pt03_sys.stderr.write(
                        "G2_PT03_SERVICE_TIMING_SUMMARY "
                        + _pt03_json.dumps(summary, sort_keys=True, separators=(",", ":"))
                        + "\\n"
                    )
                    _pt03_sys.stderr.flush()
                except Exception:  # noqa: BLE001
                    pass

    return wrapped

'''
    source = _replace_once(
        source,
        "from ai_chat.infrastructure.g2_phase_timing import timing_session, timed_phase\n",
        "from ai_chat.infrastructure.g2_phase_timing import timing_session, timed_phase\n\n"
        + timing_decorator,
        "service timing session decorator",
    )
    tree = ast.parse(source)
    run = _function_node(tree, "run")
    lines = source.splitlines(keepends=True)
    lines.insert(run.lineno - 1, " " * run.col_offset + "@_pt03_phase_observed_service\n")
    source = "".join(lines)
    source = _wrap_region(
        source,
        "pt03_candidate_text = False",
        "source_tickerless_unit = bool(",
        "source_selection",
    )
    source = _wrap_ast_node(
        source,
        "run",
        "pt03_obligations, _pt03_normalizer_trace = pt03_semantic.source_correct_obligation(",
        "obligation_normalization",
        node_type=ast.Assign,
    )
    source = _wrap_ast_node(
        source,
        "run",
        "route, _pt03_witness_trace = pt03_semantic.source_document_witness_plan(",
        "source_witness_planning",
        node_type=ast.Assign,
    )
    source = _wrap_region(
        source,
        'if "execution_plan" in execute_parameters:',
        "lq01_native_text = None",
        "repository_dispatch",
    )
    lines = source.splitlines(keepends=True)
    render_lines = _line_indices(
        lines,
        "from ai_chat.infrastructure.pt03_vsh_partial_sample_presentation_contract_combined001 import render_concise_answer",
    )
    if len(render_lines) != 1:
        raise RuntimeError("PT03 render anchor mismatch")
    render_start = next(
        (index for index in range(render_lines[0] - 1, -1, -1) if lines[index].strip() == "if pt03_source_tickerless:"),
        None,
    )
    publish = _line_indices(lines, "return self.repository.publish(turn, answer)")
    if render_start is None or len(publish) != 1 or publish[0] <= render_start:
        raise RuntimeError("PT03 render/publish phase anchors invalid")
    indent = lines[render_start][: len(lines[render_start]) - len(lines[render_start].lstrip())]
    body = []
    for line in lines[render_start : publish[0]]:
        if line.strip():
            body.append(indent + "    " + line[len(indent) :])
        else:
            body.append(line)
    lines[render_start : publish[0]] = [indent + "with timed_phase('answer_composition'):\n", *body]
    source = "".join(lines)
    source = _wrap_single_line(source, "return self.repository.publish(turn, answer)", "persistence")
    ast.parse(source)
    return source


def _instrument_worker(source: str) -> str:
    source = _insert_timing_import(source, worker=True)
    source = _wrap_region(
        source,
        "from ai_chat.infrastructure.g2_ui_manifest_registry import",
        "_PINNED_RUNTIME_ARCHIVE_RELATIVE = Path(",
        "worker_imports",
    )
    source = _wrap_region(
        source,
        '_set_worker_failure_phase("snapshot_validation")',
        "ftel20_data_contract = None",
        "snapshot_validation",
    )
    source = _wrap_region(
        source,
        '_set_worker_failure_phase("pt03_stage_authorization")',
        "else:",
        "profile_validation",
    )
    source = _wrap_region(
        source,
        '_set_worker_failure_phase("entrypoint_runtime")',
        '_set_worker_failure_phase("component_runtime")',
        "native_entrypoint_import",
    )
    source = _wrap_ast_node(
        source,
        "_run",
        "native_result = module._run_native_answers(",
        "native_entrypoint_run",
        node_type=ast.Assign,
    )
    source = _wrap_region(
        source,
        '_set_worker_failure_phase("native_execution")',
        '_set_worker_failure_phase("answer_binding")',
        "native_execution",
    )
    source = _wrap_ast_node(
        source,
        "_run",
        "if typed_pt03_result:",
        "native_receipt_validation",
        node_type=ast.If,
        must_contain="pt03_helper.validate_native_packet",
    )
    source = _wrap_ast_node(
        source,
        "_run",
        "pt03_helper.validate_native_packet(pt03_profile, pt03_native_packet)",
        "projection_validation",
        node_type=ast.Expr,
    )
    source = _wrap_ast_node(
        source,
        "main",
        "request_raw = Path(sys.argv[1]).read_bytes()",
        "request_read",
        node_type=ast.Assign,
    )
    source = _wrap_ast_node(
        source,
        "main",
        'request = json.loads(request_raw.decode("utf-8"))',
        "request_validation",
        node_type=ast.Assign,
    )
    source = _wrap_ast_node(
        source,
        "main",
        "print(json.dumps(result, ensure_ascii=False, separators=(\",\", \":\")))",
        "result_serialization",
        node_type=ast.Expr,
    )
    ast.parse(source)
    return source


def _timing_runtime_helpers(worker_sha: str) -> str:
    return f'''\

_PT03_TIMING_WORKER_RELATIVE = Path("backend/ai_chat/infrastructure/g2_ui_snapshot_native_worker.py")
_PT03_TIMING_WORKER_SHA256 = "{worker_sha}"
_PT03_TIMING_ENV = "{TIMING_ENV}"


def _pt03_phase_timing_enabled() -> bool:
    return os.environ.get(_PT03_TIMING_ENV) == "1"


def _pt03_timing_worker_path() -> Path:
    # The unchanged source worker remains independently verified before the
    # derivative can be selected. The derivative lives beside this repository
    # in the explicitly prepared successor bundle.
    _combined_worker_path()
    bundle_root = Path(__file__).resolve().parents[3]
    path = (bundle_root / _PT03_TIMING_WORKER_RELATIVE).resolve()
    try:
        path.relative_to(bundle_root.resolve())
        raw = path.read_bytes()
    except (OSError, ValueError) as exc:
        raise ValueError("pt03_timing_worker_unavailable") from exc
    if hashlib.sha256(raw).hexdigest() != _PT03_TIMING_WORKER_SHA256:
        raise ValueError("pt03_timing_worker_pin_mismatch")
    return path


def _pt03_timing_summary_callback(summary: dict[str, Any]) -> None:
    # run_observed_worker returns only an allowlisted, size-bounded summary.
    if not isinstance(summary, dict):
        return
    try:
        sys.stderr.write("G2_PT03_TIMING_SUMMARY " + json.dumps(summary, sort_keys=True, separators=(",", ":")) + "\\n")
        sys.stderr.flush()
    except Exception:  # noqa: BLE001
        pass
'''


def _extract_string_assignment(source: str, name: str) -> str:
    tree = ast.parse(source)
    values: list[str] = []
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == name for target in node.targets):
            continue
        try:
            value = ast.literal_eval(node.value)
        except (TypeError, ValueError):
            continue
        if isinstance(value, str):
            values.append(value)
    if len(values) != 1:
        raise RuntimeError(f"expected one literal string assignment for {name}")
    return values[0]


def _timing_bootstrap_source(original: str) -> str:
    """Copy the pinned bootstrap and time only its existing pre-worker gates."""
    scope_start = "# The candidate package tree is intentionally isolated"
    run_start = "sys.argv = [str(worker), str(request)]\n"
    if original.count(scope_start) != 1 or original.count(run_start) != 1:
        raise RuntimeError("pinned worker bootstrap boundaries changed")
    start = original.index(scope_start)
    stop = original.index(run_start)
    if stop <= start:
        raise RuntimeError("pinned worker bootstrap boundaries are out of order")
    preamble = original[:start]
    validation = original[start:stop]
    tail = original[stop:]
    helper_setup = f'''_pt03_timing_helper_path = (worker.parent / "g2_phase_timing.py").resolve()
_pt03_timing_bundle_root = worker.parents[3].resolve()
try:
    _pt03_timing_helper_path.relative_to(_pt03_timing_bundle_root)
    _pt03_timing_helper_raw = _pt03_timing_helper_path.read_bytes()
except (OSError, ValueError) as exc:
    raise RuntimeError("pt03_timing_helper_unavailable") from exc
if hashlib.sha256(_pt03_timing_helper_raw).hexdigest() != "{PINS["timing_helper"]}":
    raise RuntimeError("pt03_timing_helper_pin_mismatch")
_pt03_timing_helper_name = "ai_chat.infrastructure.g2_phase_timing"
_pt03_timing_helper_module = sys.modules.get(_pt03_timing_helper_name)
if _pt03_timing_helper_module is None:
    _pt03_timing_helper_spec = importlib.util.spec_from_file_location(
        _pt03_timing_helper_name, _pt03_timing_helper_path,
    )
    if _pt03_timing_helper_spec is None or _pt03_timing_helper_spec.loader is None:
        raise RuntimeError("pt03_timing_helper_spec_invalid")
    _pt03_timing_helper_module = importlib.util.module_from_spec(_pt03_timing_helper_spec)
    sys.modules[_pt03_timing_helper_name] = _pt03_timing_helper_module
    try:
        _pt03_timing_helper_spec.loader.exec_module(_pt03_timing_helper_module)
    except BaseException:
        sys.modules.pop(_pt03_timing_helper_name, None)
        raise
_pt03_timing_parent = importlib.import_module("ai_chat.infrastructure")
_pt03_timing_existing_child = getattr(_pt03_timing_parent, "g2_phase_timing", None)
if _pt03_timing_existing_child not in (None, _pt03_timing_helper_module):
    raise RuntimeError("pt03_timing_helper_parent_binding_invalid")
_pt03_timing_parent.g2_phase_timing = _pt03_timing_helper_module
if (
    Path(str(getattr(_pt03_timing_helper_module, "__file__", ""))).resolve() != _pt03_timing_helper_path
    or Path(str(getattr(getattr(_pt03_timing_helper_module, "__spec__", None), "origin", ""))).resolve()
        != _pt03_timing_helper_path
    or hashlib.sha256(_pt03_timing_helper_path.read_bytes()).hexdigest() != "{PINS["timing_helper"]}"
):
    raise RuntimeError("pt03_timing_helper_origin_or_pin_mismatch")
'''
    indented_validation = "\n".join(
        "    " + line if line else "" for line in validation.rstrip("\n").splitlines()
    )
    return (
        preamble
        + helper_setup
        + '\nwith _pt03_timing_helper_module.timed_phase("source_bundle_validation"):\n'
        + indented_validation
        + "\n"
        + tail
    )


def _instrument_repository(source: str, worker_sha: str) -> str:
    source = _insert_timing_import(source)
    source = source.replace(
        "from ai_chat.infrastructure.g2_phase_timing import observed_phase, timed_phase\n",
        "from ai_chat.infrastructure.g2_phase_timing import (\n"
        "    observed_phase, run_observed_worker, timed_phase,\n"
        ")\n",
        1,
    )
    source = _decorate_function(source, "_pt03_profile_for_obligation", "profile_validation")
    source = _decorate_function(source, "take_pt03_verified_projection", "native_projection")
    source = _wrap_ast_node(
        source,
        "_pt03_profile_for_obligation",
        'with readonly_reader.authorized_readonly_alias("PT03", "verify_exact_pt03_staged_envelope")',
        "stage_readback",
        node_type=ast.With,
    )
    source = _wrap_ast_node(
        source,
        "_answer_pt03",
        'with readonly_reader.authorized_readonly_alias("PT03", "verify_exact_pt03_staged_envelope")',
        "stage_readback",
        node_type=ast.With,
    )
    source = _wrap_region(
        source,
        "versions = list(KnowledgeDocumentVersion.objects.using(alias).select_related(\"document\").filter(",
        "_version, snapshot = choices[0]",
        "snapshot_selection",
    )
    source = source.replace(
        "_COMBINED_WORKER_SHA256 = \"fb641b2c50d8c67da79dda30b617c04374132cc7e06531ce1a864f03d8387af3\"\n",
        "_COMBINED_WORKER_SHA256 = \"fb641b2c50d8c67da79dda30b617c04374132cc7e06531ce1a864f03d8387af3\"\n"
        + _timing_runtime_helpers(worker_sha),
        1,
    )
    if "_PT03_TIMING_WORKER_SHA256" not in source:
        raise RuntimeError("failed to add timing worker pin")
    source = _replace_once(
        source,
        "def _combined_worker_command(worker_path: Path, request_path: Path) -> list[str]:\n"
        '    """Run the exact combined worker with the verified candidate bootstrap."""\n'
        "    expected_worker = _combined_worker_path()\n"
        "    if Path(worker_path).resolve() != expected_worker:\n"
        '        raise ValueError("combined_worker_request_path_invalid")\n'
        "    stage_path = _combined_ts07_stage_path()\n"
        "    _verify_combined_core_modules()\n"
        "    return [\n"
        "        sys.executable, \"-X\", \"utf8\", \"-B\", \"-c\", _COMBINED_WORKER_BOOTSTRAP,\n"
        "        str(expected_worker), str(Path(request_path).resolve()), str(stage_path),\n"
        "        _COMBINED_WORKER_SHA256, _COMBINED_TS07_STAGE_SHA256,\n"
        "        str(_COMBINED_CANDIDATE_ROOT.resolve()),\n"
        "    ]\n",
        "def _combined_worker_command(\n"
        "    worker_path: Path, request_path: Path, *, timing_worker: bool = False,\n"
        ") -> list[str]:\n"
        '    """Run either the original pinned worker or its explicit timing derivative."""\n'
        "    if timing_worker:\n"
        "        if not _pt03_phase_timing_enabled():\n"
        '            raise ValueError("pt03_timing_not_explicitly_enabled")\n'
        "        expected_worker = _pt03_timing_worker_path()\n"
        "        expected_worker_sha = _PT03_TIMING_WORKER_SHA256\n"
        "    else:\n"
        "        expected_worker = _combined_worker_path()\n"
        "        expected_worker_sha = _COMBINED_WORKER_SHA256\n"
        "    if Path(worker_path).resolve() != expected_worker:\n"
        '        raise ValueError("combined_worker_request_path_invalid")\n'
        "    stage_path = _combined_ts07_stage_path()\n"
        "    _verify_combined_core_modules()\n"
        "    worker_bootstrap = (\n"
        "        _PT03_TIMING_WORKER_BOOTSTRAP if timing_worker else _COMBINED_WORKER_BOOTSTRAP\n"
        "    )\n"
        "    return [\n"
        "        sys.executable, \"-X\", \"utf8\", \"-B\", \"-c\", worker_bootstrap,\n"
        "        str(expected_worker), str(Path(request_path).resolve()), str(stage_path),\n"
        "        expected_worker_sha, _COMBINED_TS07_STAGE_SHA256,\n"
        "        str(_COMBINED_CANDIDATE_ROOT.resolve()),\n"
        "    ]\n",
        "combined worker command",
    )
    original_bootstrap = _extract_string_assignment(source, "_COMBINED_TS07_WORKER_BOOTSTRAP")
    timing_bootstrap = _timing_bootstrap_source(original_bootstrap)
    original_bootstrap_alias = "_COMBINED_WORKER_BOOTSTRAP = _COMBINED_TS07_WORKER_BOOTSTRAP\n"
    source = _replace_once(
        source,
        original_bootstrap_alias,
        original_bootstrap_alias
        + f"_PT03_TIMING_WORKER_BOOTSTRAP = {timing_bootstrap!r}\n",
        "separate opt-in PT03 timing bootstrap",
    )
    old_select = (
        "        try:\n"
        "            worker_path = _combined_worker_path()\n"
        "        except ValueError:\n"
        '            return _unavailable("g2_pt03_worker_bundle_changed", "Gói truy vấn PT03 đã ghim không còn nguyên vẹn.")\n'
    )
    new_select = (
        "        try:\n"
        "            timing_enabled = _pt03_phase_timing_enabled()\n"
        "            worker_path = _pt03_timing_worker_path() if timing_enabled else _combined_worker_path()\n"
        "        except ValueError:\n"
        '            return _unavailable("g2_pt03_worker_bundle_changed", "Gói truy vấn PT03 đã ghim không còn nguyên vẹn.")\n'
    )
    source = _replace_in_function(source, "_answer_pt03", old_select, new_select, "PT03 worker path selection")
    old_call = (
        "                completed = subprocess.run(\n"
        "                    _combined_worker_command(worker_path, request_path),\n"
        "                    capture_output=True, text=True, encoding=\"utf-8\", errors=\"replace\",\n"
        '                    timeout=float(getattr(settings, "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC", 45)),\n'
        "                    check=False, creationflags=getattr(subprocess, \"CREATE_NO_WINDOW\", 0), env=worker_env,\n"
        "                )\n"
    )
    new_call = (
        "                command = _combined_worker_command(worker_path, request_path, timing_worker=timing_enabled)\n"
        "                with timed_phase(\"worker_process\"):\n"
        "                    if timing_enabled:\n"
        "                        completed = run_observed_worker(\n"
        "                            command, timing_callback=_pt03_timing_summary_callback,\n"
        "                            capture_output=True, text=True, encoding=\"utf-8\", errors=\"replace\",\n"
        '                            timeout=float(getattr(settings, "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC", 45)),\n'
        "                            check=False, creationflags=getattr(subprocess, \"CREATE_NO_WINDOW\", 0), env=worker_env,\n"
        "                        )\n"
        "                    else:\n"
        "                        completed = subprocess.run(\n"
        "                            command, capture_output=True, text=True, encoding=\"utf-8\", errors=\"replace\",\n"
        '                            timeout=float(getattr(settings, "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC", 45)),\n'
        "                            check=False, creationflags=getattr(subprocess, \"CREATE_NO_WINDOW\", 0), env=worker_env,\n"
        "                        )\n"
    )
    source = _replace_in_function(source, "_answer_pt03", old_call, new_call, "PT03 worker process")
    source = _wrap_ast_node(
        source,
        "_answer_pt03",
        "output = json.loads((completed.stdout or \"{}\").splitlines()[-1])",
        "worker_output_parse",
        node_type=ast.Assign,
    )
    source = _wrap_function_tail(
        source,
        "_answer_pt03",
        'admission = output.get("admission") if isinstance(output.get("admission"), dict) else {}',
        "native_projection",
    )
    source = _wrap_ast_node(
        source,
        "_answer_pt03",
        "completed.returncode != 0",
        "final_validation",
        node_type=ast.If,
        must_contain='output.get("status") != "PASS"',
    )
    source = _instrument_trace_prefilter(source)
    ast.parse(source)
    return source


def _instrument_trace_prefilter(source: str) -> str:
    old = '''    def trace(frame, event, arg):
        try:
            filename = Path(frame.f_code.co_filename).resolve()
        except (OSError, TypeError, ValueError):
            return None
        target = targets.get(filename)
        if target is None or frame.f_code.co_name != target[1]:
            return None
        key = target[0]
'''
    new = '''    target_function_names = frozenset(target[1] for target in targets.values())

    def trace(frame, event, arg):
        code = frame.f_code
        function_name = code.co_name
        if function_name not in target_function_names:
            return None
        if event != "call" and event != "return" and event != "exception":
            return trace
        try:
            filename = Path(code.co_filename).resolve()
        except (OSError, TypeError, ValueError):
            return None
        target = targets.get(filename)
        if target is None or function_name != target[1]:
            return None
        key = target[0]
'''
    return _replace_in_function(
        source,
        "_pt03_trace_verification_call",
        old,
        new,
        "PT03 trace callback path-resolution prefilter",
    )


def _static_wiring_checks(service: str, repository: str, worker: str, timing_helper: str) -> list[str]:
    service_tree = ast.parse(service)
    repository_tree = ast.parse(repository)
    worker_tree = ast.parse(worker)
    helper_tree = ast.parse(timing_helper)

    def phase_calls(tree: ast.AST) -> set[str]:
        phases: set[str] = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            if node.func.id not in {"timed_phase", "observed_phase"} or not node.args:
                continue
            if isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                phases.add(node.args[0].value)
        return phases

    service_phases = phase_calls(service_tree)
    required_service_phases = {
        "service_total", "source_selection", "obligation_normalization",
        "source_witness_planning", "repository_dispatch", "answer_composition", "persistence",
    }
    if not required_service_phases.issubset(service_phases):
        raise RuntimeError("service AST timing phase wiring incomplete")
    if "AI_CHAT_G2_PT03_PHASE_TIMING" not in service or "timing_session()" not in service:
        raise RuntimeError("service timing session is not explicitly environment-gated")
    repo_phases = phase_calls(repository_tree)
    required_repo_phases = {
        "profile_validation", "stage_readback", "snapshot_selection", "worker_process",
        "worker_output_parse", "native_projection", "final_validation",
    }
    if not required_repo_phases.issubset(repo_phases):
        raise RuntimeError("repository AST timing phase wiring incomplete")
    if f'_COMBINED_WORKER_SHA256 = "{PINS["worker"]}"' not in repository:
        raise RuntimeError("original worker source pin changed")
    if "run_observed_worker(" not in repository or "timing_worker: bool = False" not in repository:
        raise RuntimeError("timing worker dispatch is missing opt-in guard")
    if 'timeout=float(getattr(settings, "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC", 45))' not in repository:
        raise RuntimeError("45-second worker timeout setting was changed")
    trace_root = _function_node(repository_tree, "_pt03_trace_verification_call")
    trace_callbacks = [
        node for node in ast.walk(trace_root)
        if isinstance(node, ast.FunctionDef) and node.name == "trace"
    ]
    if len(trace_callbacks) != 1:
        raise RuntimeError("PT03 verifier trace callback selection changed")
    trace_callback = ast.get_source_segment(repository, trace_callbacks[0]) or ""
    if not (
        "function_name = code.co_name" in trace_callback
        and trace_callback.index("function_name not in target_function_names")
            < trace_callback.index("Path(code.co_filename).resolve()")
        and trace_callback.index('event != "exception"')
            < trace_callback.index("Path(code.co_filename).resolve()")
        and "target = targets.get(filename)" in trace_callback
    ):
        raise RuntimeError("PT03 verifier path-resolution prefilter wiring is incomplete")
    worker_phases = phase_calls(worker_tree)
    required_worker_phases = {
        "worker_imports", "snapshot_validation", "profile_validation", "native_execution",
        "native_entrypoint_run", "native_receipt_validation", "projection_validation",
        "request_read", "request_validation", "result_serialization",
    }
    if not required_worker_phases.issubset(worker_phases):
        raise RuntimeError("worker AST timing phase wiring incomplete")
    helper_import = "import ai_chat.infrastructure.g2_phase_timing as _pt03_timing_helper"
    if worker.index(helper_import) < worker.index("sys.path.append(str(_WORKSPACE_BACKEND))"):
        raise RuntimeError("worker helper import precedes namespace package path setup")
    if "pt03_timing_helper_origin_or_pin_mismatch" not in worker:
        raise RuntimeError("worker does not bind timing helper to the prepared candidate copy")
    timing_bootstrap = _extract_string_assignment(repository, "_PT03_TIMING_WORKER_BOOTSTRAP")
    bootstrap_checks = {
        "helper_sha": f'hexdigest() != "{PINS["timing_helper"]}"' in timing_bootstrap,
        "timed_span": 'timed_phase("source_bundle_validation")' in timing_bootstrap,
        "canonical_name": '"ai_chat.infrastructure.g2_phase_timing"' in timing_bootstrap,
        "parent_binding": "pt03_timing_helper_parent_binding_invalid" in timing_bootstrap,
        "pre_worker_scope": (
            'timed_phase("source_bundle_validation")' in timing_bootstrap
            and timing_bootstrap.index('timed_phase("source_bundle_validation")')
                < timing_bootstrap.index("sys.argv = [str(worker), str(request)]")
                < timing_bootstrap.index("runpy.run_path(str(worker), run_name=\"__main__\")")
        ),
    }
    if not all(bootstrap_checks.values()):
        raise RuntimeError(f"timing bootstrap wiring incomplete: {bootstrap_checks}")
    original_bootstrap_aliases = [
        node for node in repository_tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "_COMBINED_WORKER_BOOTSTRAP" for target in node.targets)
        and isinstance(node.value, ast.Name)
        and node.value.id == "_COMBINED_TS07_WORKER_BOOTSTRAP"
    ]
    if len(original_bootstrap_aliases) != 1:
        raise RuntimeError("default worker bootstrap alias changed")
    helper_defs = {
        node.name
        for node in ast.walk(helper_tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    if not {"timed_phase", "timing_session", "run_observed_worker"}.issubset(helper_defs):
        raise RuntimeError("pinned timing helper API is incomplete")
    return [
        "all generated Python parses with ast.parse",
        "service spans are gated by a per-request timing_session opt-in",
        "repository default dispatch retains the original worker pin and 45-second timeout",
        "timing dispatch requires the explicit flag and a separate derivative-worker pin",
        "worker timing import follows the namespace-package path extension",
        "worker timing uses the pinned helper API and records partial child traces safely",
        "timing-only bootstrap loads the exact adjacent helper and times pre-worker bundle validation",
        "default worker bootstrap remains the exact original alias",
        "PT03 trace callback filters by verifier name and event before resolving frame paths",
        "synthetic trace probe source parses without importing the application",
    ]


def _fresh_output(project_root: Path) -> Path:
    parent = project_root / OUTPUT_RELATIVE
    parent.mkdir(parents=True, exist_ok=True)
    for number in range(1, 1000):
        candidate = parent / f"pt03_successor_{number:03d}"
        if not candidate.exists():
            return candidate
    raise RuntimeError("no unused PT03 successor directory remains")


def prepare(source_root: Path, project_root: Path) -> Path:
    source_root = source_root.resolve()
    project_root = project_root.resolve()
    historical_root = source_root / PT03_RELATIVE
    repository = _read_pinned(historical_root / REPOSITORY_RELATIVE, PINS["repository"], "repository")
    service = _read_pinned(historical_root / SERVICE_RELATIVE, PINS["service"], "service")
    worker = _read_pinned(historical_root / WORKER_RELATIVE, PINS["worker"], "worker")
    timing_helper = _read_pinned(source_root / TIMING_HELPER_RELATIVE, PINS["timing_helper"], "timing helper")

    instrumented_worker = _instrument_worker(worker)
    worker_sha = _sha(instrumented_worker.encode("utf-8"))
    instrumented_repository = _instrument_repository(repository, worker_sha)
    instrumented_service = _instrument_service(service)
    static_checks = _static_wiring_checks(
        instrumented_service, instrumented_repository, instrumented_worker, timing_helper
    )
    for label, source in (
        ("repository", instrumented_repository),
        ("service", instrumented_service),
        ("worker", instrumented_worker),
        ("timing helper", timing_helper),
    ):
        ast.parse(source, filename=f"{label}.py")

    target = _fresh_output(project_root)
    files = {
        Path("backend/ai_chat/infrastructure/g2_test_financial_snapshot_repository.py"): instrumented_repository,
        Path("backend/ai_chat/application/service.py"): instrumented_service,
        Path("backend/ai_chat/infrastructure/g2_ui_snapshot_native_worker.py"): instrumented_worker,
        TIMING_HELPER_RELATIVE: timing_helper,
    }
    for relative, content in files.items():
        path = target / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
    derived = {
        relative.as_posix(): _sha((target / relative).read_bytes())
        for relative in files
    }
    provenance = {
        "schema": "pt03_static_timing_successor_provenance_v1",
        "source_root": str(source_root),
        "historical_bundle": str(historical_root),
        "historical_source_sha256": PINS,
        "timing_helper_hash_mode": "SHA-256 after CRLF-to-LF normalization; historical runtime source pins use raw byte hashes",
        "derived_sha256": derived,
        "timing_opt_in_environment": f"{TIMING_ENV}=1",
        "worker_timeout_source": "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC, default 45 seconds (unchanged)",
        "ui_deadline_source": "unchanged at caller; no deadline setting modified",
        "source_authority": "original PT03 product, stage, manifest, source, native, and core pins unchanged",
        "original_worker_pin": PINS["worker"],
        "timing_worker_pin": worker_sha,
        "runtime_activation": "NOT_RUN",
        "tests": "NOT_RUN",
        "static_transformations": [
            "added bounded g2_phase_timing spans around existing PT03 service/repository/worker phases",
            "added a timing-only child bootstrap span for existing pre-worker source/core/stage validation",
            "added a separate derivative worker hash and explicit timing-only dispatch branch",
            "default dispatch still selects the original worker hash and subprocess.run call semantics",
            "timing worker uses run_observed_worker with a fresh child trace and sanitized partial timeout summary",
            "prefiltered PT03 trace events by two verifier names and relevant event kinds before frame-path resolution",
        ],
        "static_ast_checks": static_checks,
        "synthetic_trace_probe": "forensics/trace_prefilter_synthetic_test.py",
    }
    (target / "provenance.json").write_text(
        json.dumps(provenance, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    (target / "README.md").write_text(
        "# PT03 timing successor (static, opt-in)\n\n"
        "This bundle is a preparation artifact. It has not been imported or run. "
        "The original p216 repository, p219 service, and p1 worker pins are recorded in `provenance.json`. "
        "The timing worker is a separately hashed derivative. Product/source/native/stage/core authority pins "
        "and the existing worker timeout remain unchanged.\n\n"
        f"The derivative dispatch is selected only when `{TIMING_ENV}=1` is explicitly present in the process environment. "
        "Without that variable, the original worker path and original SHA-256 pin are used. "
        "A trace ID is generated afresh for each observed child process; a timeout summary is bounded and sanitized.\n\n"
        "An offline synthetic probe compares the exact pinned historical trace callback with its derivative using "
        "temporary fixture modules and counts `Path.resolve()` calls; it has not been run here.\n\n"
        "No runtime activation, UI test, database read, source read, provider call, or model call was performed.\n",
        encoding="utf-8",
        newline="\n",
    )
    probe = TRACE_PROBE_TEMPLATE.replace("__SOURCE_SHA__", PINS["repository"]).replace(
        "__DERIVATIVE_SHA__", derived["backend/ai_chat/infrastructure/g2_test_financial_snapshot_repository.py"]
    )
    ast.parse(probe, filename="forensics/trace_prefilter_synthetic_test.py")
    probe_path = target / "forensics" / "trace_prefilter_synthetic_test.py"
    probe_path.parent.mkdir(parents=True, exist_ok=True)
    probe_path.write_text(probe, encoding="utf-8", newline="\n")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source-root",
        type=Path,
        help="workspace containing the exact pinned historical bundle and timing helper",
    )
    args = parser.parse_args()
    project_root = Path(__file__).resolve().parents[1]
    source_root = (args.source_root or project_root).resolve()
    target = prepare(source_root, project_root)
    print(target)
    print((target / "provenance.json").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
