import asyncio
import io
import json
import os
import subprocess
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

from ai_chat.infrastructure import g2_phase_timing as timing

TRACE_ID = "0123456789abcdef0123456789abcdef"
OTHER_TRACE_ID = "fedcba9876543210fedcba9876543210"


def _line(event):
    return (
        timing.EVENT_PREFIX
        + json.dumps(event, separators=(",", ":"), sort_keys=True)
        + "\n"
    )


def _start(trace_id=TRACE_ID, *, span_id=1, phase="worker_imports", parent_span_id=None):
    return {
        "event": "start",
        "parent_span_id": parent_span_id,
        "phase": phase,
        "span_id": span_id,
        "trace_id": trace_id,
        "v": 1,
    }


def _end(trace_id=TRACE_ID, *, span_id=1, phase="worker_imports", duration_ns=17):
    return {
        "duration_ns": duration_ns,
        "event": "end",
        "phase": phase,
        "span_id": span_id,
        "status": "ok",
        "trace_id": trace_id,
        "v": 1,
    }


class G2PhaseTimingTests(unittest.TestCase):
    def setUp(self):
        os.environ.pop(timing.TRACE_ENV, None)
        timing._state = None
        timing._SPAN_STACK.set(())
        timing._SESSION_STATE.set(None)

    def test_successful_nested_spans_are_summarized(self):
        output = io.StringIO()
        with (
            patch.dict(os.environ, {timing.TRACE_ENV: TRACE_ID}),
            redirect_stderr(output),
            timing.timed_phase("worker_imports"),
            timing.timed_phase("request_read"),
        ):
            pass

        summary = timing.summarize_worker_timing(output.getvalue(), TRACE_ID)
        self.assertTrue(summary["valid"])
        self.assertTrue(summary["complete"])
        self.assertEqual(summary["error_code"], None)
        self.assertEqual(summary["total_events"], 4)
        self.assertEqual(summary["completed_spans"], 2)
        self.assertEqual(summary["phase_counts"], {"worker_imports": 1, "request_read": 1})
        self.assertGreaterEqual(summary["phase_duration_ns"]["worker_imports"], 0)
        self.assertGreaterEqual(summary["phase_duration_ns"]["request_read"], 0)
        json.dumps(summary)

    def test_parent_timing_sessions_are_nested_context_local_and_do_not_mutate_env(self):
        outer_output = io.StringIO()
        inner_output = io.StringIO()
        original_trace = "not-a-valid-worker-trace"
        with patch.dict(os.environ, {timing.TRACE_ENV: original_trace}), timing.timing_session(
            outer_output
        ) as outer:
            with timing.timed_phase("service_total"), timing.timing_session(
                inner_output
            ) as inner, timing.timed_phase("request_validation"):
                pass
            with timing.timed_phase("persistence"):
                pass
            self.assertEqual(os.environ.get(timing.TRACE_ENV), original_trace)

        outer_summary = outer.summary()
        inner_summary = inner.summary()
        self.assertNotEqual(outer_summary["trace_id"], inner_summary["trace_id"])
        self.assertTrue(outer_summary["valid"])
        self.assertTrue(outer_summary["complete"])
        self.assertEqual(
            outer_summary["phase_counts"], {"service_total": 1, "persistence": 1}
        )
        self.assertTrue(inner_summary["valid"])
        self.assertTrue(inner_summary["complete"])
        self.assertEqual(inner_summary["phase_counts"], {"request_validation": 1})
        self.assertIn(timing.EVENT_PREFIX, outer_output.getvalue())
        self.assertIn(timing.EVENT_PREFIX, inner_output.getvalue())

    def test_timing_session_uses_current_stderr_by_default(self):
        output = io.StringIO()
        with (
            redirect_stderr(output),
            timing.timing_session(),
            timing.timed_phase("source_selection"),
        ):
            pass
        self.assertIn(timing.EVENT_PREFIX, output.getvalue())

    def test_concurrent_async_sessions_keep_events_and_spans_isolated(self):
        left_output = io.StringIO()
        right_output = io.StringIO()

        async def record(output, nested_phase):
            with timing.timing_session(output) as session, timing.timed_phase(
                "service_total"
            ):
                await asyncio.sleep(0)
                with timing.timed_phase(nested_phase):
                    await asyncio.sleep(0)
            return session

        async def run_both():
            return await asyncio.gather(
                record(left_output, "source_selection"),
                record(right_output, "repository_dispatch"),
            )

        left, right = asyncio.run(run_both())
        left_summary = left.summary()
        right_summary = right.summary()
        self.assertNotEqual(left_summary["trace_id"], right_summary["trace_id"])
        self.assertTrue(left_summary["complete"])
        self.assertTrue(right_summary["complete"])
        self.assertEqual(
            left_summary["phase_counts"],
            {"service_total": 1, "source_selection": 1},
        )
        self.assertEqual(
            right_summary["phase_counts"],
            {"service_total": 1, "repository_dispatch": 1},
        )
        self.assertNotIn("repository_dispatch", left_summary["phase_counts"])
        self.assertNotIn("source_selection", right_summary["phase_counts"])

    def test_inherited_task_cannot_append_after_its_session_closes(self):
        output = io.StringIO()
        ready = asyncio.Event()
        release = asyncio.Event()

        async def delayed_child():
            ready.set()
            await release.wait()
            with timing.timed_phase("request_read"):
                pass

        async def run_child_after_parent_exits():
            with timing.timing_session(output) as session:
                with timing.timed_phase("service_total"):
                    pass
                child = asyncio.create_task(delayed_child())
                await ready.wait()
            release.set()
            await child
            return session

        session = asyncio.run(run_child_after_parent_exits())
        summary = session.summary()
        self.assertTrue(summary["complete"])
        self.assertEqual(summary["phase_counts"], {"service_total": 1})
        self.assertNotIn("request_read", summary["phase_counts"])

    def test_exception_is_reraised_without_recording_exception_text(self):
        secret = "raw /private/path and bearer-value must never appear"
        output = io.StringIO()
        with (
            patch.dict(os.environ, {timing.TRACE_ENV: TRACE_ID}),
            redirect_stderr(output),
            self.assertRaisesRegex(RuntimeError, "bearer-value"),
            timing.timed_phase("request_validation"),
        ):
            raise RuntimeError(secret)

        self.assertNotIn(secret, output.getvalue())
        self.assertNotIn("private/path", output.getvalue())
        summary = timing.summarize_worker_timing(output.getvalue(), TRACE_ID)
        self.assertTrue(summary["valid"])
        self.assertTrue(summary["complete"])
        self.assertEqual(summary["phase_counts"], {"request_validation": 1})
        self.assertNotIn(secret, json.dumps(summary))
        self.assertIn('"status":"error"', output.getvalue())

    def test_disabled_for_absent_malformed_or_unknown_trace_id(self):
        for trace_id in (None, "A" * 32, "a" * 31, "g" * 32):
            with self.subTest(trace_id=trace_id):
                output = io.StringIO()
                if trace_id is None:
                    os.environ.pop(timing.TRACE_ENV, None)
                    manager = patch.dict(os.environ, {}, clear=False)
                else:
                    manager = patch.dict(os.environ, {timing.TRACE_ENV: trace_id})
                with manager, redirect_stderr(output), timing.timed_phase("worker_imports"):
                    pass
                self.assertEqual(output.getvalue(), "")

    def test_allowlist_contains_worker_and_parent_boundaries(self):
        expected = {
            "worker_imports",
            "request_read",
            "request_validation",
            "profile_validation",
            "profile_semantic_validation",
            "snapshot_validation",
            "authorization_validation",
            "native_execution",
            "native_entrypoint_import",
            "native_entrypoint_run",
            "native_receipt_validation",
            "projection_validation",
            "result_serialization",
            "canonical_validation",
            "source_bundle_validation",
            "temp_input_validation",
            "temp_input_materialization",
            "native_gate_validation",
            "output_archival",
            "request_selection",
            "product_manifest_validation",
            "service_total",
            "source_selection",
            "obligation_normalization",
            "source_witness_planning",
            "repository_dispatch",
            "stage_readback",
            "snapshot_selection",
            "worker_process",
            "worker_output_parse",
            "native_projection",
            "answer_composition",
            "final_validation",
            "persistence",
        }
        self.assertEqual(set(timing.PHASE_NAME_ORDER), expected)
        self.assertEqual(timing.PHASE_NAMES, frozenset(expected))

    def test_unknown_phase_is_a_noop(self):
        output = io.StringIO()
        with (
            patch.dict(os.environ, {timing.TRACE_ENV: TRACE_ID}),
            redirect_stderr(output),
            timing.timed_phase("unreviewed_phase_name"),
        ):
            pass
        self.assertEqual(output.getvalue(), "")

    def test_parser_rejects_malformed_mismatched_and_impossible_lifecycle(self):
        malformed = timing.summarize_worker_timing(
            timing.EVENT_PREFIX + '{"token":"secret",}\n', TRACE_ID
        )
        self.assertFalse(malformed["valid"])
        self.assertEqual(malformed["error_code"], "malformed_json")
        self.assertNotIn("secret", json.dumps(malformed))

        mismatched = timing.summarize_worker_timing(_line(_start(OTHER_TRACE_ID)), TRACE_ID)
        self.assertFalse(mismatched["valid"])
        self.assertEqual(mismatched["error_code"], "trace_mismatch")
        self.assertEqual(mismatched["trace_id"], TRACE_ID)
        self.assertNotIn(OTHER_TRACE_ID, json.dumps(mismatched))

        impossible = timing.summarize_worker_timing(_line(_end()), TRACE_ID)
        self.assertFalse(impossible["valid"])
        self.assertEqual(impossible["error_code"], "out_of_order_end")

        wrong_parent = _line(_start(span_id=1)) + _line(
            _start(span_id=2, phase="request_read", parent_span_id=99)
        )
        parent_summary = timing.summarize_worker_timing(wrong_parent, TRACE_ID)
        self.assertFalse(parent_summary["valid"])
        self.assertEqual(parent_summary["error_code"], "inactive_parent")

    def test_truncated_capture_keeps_last_started_phase(self):
        captured = _line(_start(phase="native_execution")) + timing.EVENT_PREFIX + '{"event":"end"'
        summary = timing.summarize_worker_timing(captured, TRACE_ID)
        self.assertFalse(summary["valid"])
        self.assertFalse(summary["complete"])
        self.assertTrue(summary["truncated"])
        self.assertEqual(summary["last_incomplete_phase"], "native_execution")
        self.assertEqual(summary["error_code"], "truncated_event_line")

    def test_event_limit_and_byte_bound_are_reported(self):
        output = io.StringIO()
        with patch.dict(os.environ, {timing.TRACE_ENV: TRACE_ID}), redirect_stderr(output):
            def enter_nested(depth):
                if depth == 0:
                    return
                with timing.timed_phase("worker_imports"):
                    enter_nested(depth - 1)

            enter_nested(64)

        encoded = output.getvalue().encode("utf-8")
        self.assertLessEqual(len(encoded), timing.MAX_TRACE_BYTES)
        summary = timing.summarize_worker_timing(encoded, TRACE_ID)
        self.assertTrue(summary["valid"])
        self.assertFalse(summary["complete"])
        self.assertTrue(summary["truncated"])
        self.assertEqual(summary["error_code"], "event_limit")
        self.assertEqual(summary["total_events"], timing.MAX_EVENT_COUNT)
        self.assertEqual(summary["last_incomplete_phase"], "worker_imports")

    def test_byte_limit_is_reported_before_the_event_limit(self):
        output = io.StringIO()
        with (
            patch.dict(os.environ, {timing.TRACE_ENV: TRACE_ID}),
            patch.object(timing, "MAX_TRACE_BYTES", 1024),
            redirect_stderr(output),
        ):
            def enter_nested(depth):
                if depth == 0:
                    return
                with timing.timed_phase("worker_imports"):
                    enter_nested(depth - 1)

            enter_nested(5)

        encoded = output.getvalue().encode("utf-8")
        self.assertLessEqual(len(encoded), 1024)
        summary = timing.summarize_worker_timing(encoded, TRACE_ID)
        self.assertTrue(summary["valid"])
        self.assertFalse(summary["complete"])
        self.assertTrue(summary["truncated"])
        self.assertEqual(summary["error_code"], "byte_limit")

    def test_malformed_unhashable_fields_are_rejected_without_raising(self):
        event = _start()
        event["phase"] = ["secret"]
        summary = timing.summarize_worker_timing(_line(event), TRACE_ID)
        self.assertFalse(summary["valid"])
        self.assertEqual(summary["error_code"], "malformed_start")
        self.assertNotIn("secret", json.dumps(summary))

    def test_run_observed_worker_preserves_result_and_caller_environment(self):
        original_env = {"PRESERVED": "value"}
        returned = subprocess.CompletedProcess(["offline-worker"], 0, stdout="ok", stderr="")
        received = {}

        def fake_run(command, **kwargs):
            received["command"] = command
            received["kwargs"] = kwargs
            return returned

        callback_values = []
        with patch.object(timing.subprocess, "run", side_effect=fake_run):
            result = timing.run_observed_worker(
                ["offline-worker"],
                env=original_env,
                timeout=9,
                capture_output=True,
                timing_callback=callback_values.append,
            )

        self.assertIs(result, returned)
        self.assertEqual(received["command"], ["offline-worker"])
        self.assertEqual(received["kwargs"]["timeout"], 9)
        self.assertTrue(received["kwargs"]["capture_output"])
        self.assertEqual(received["kwargs"]["env"]["PRESERVED"], "value")
        trace_id = received["kwargs"]["env"][timing.TRACE_ENV]
        self.assertRegex(trace_id, r"\A[0-9a-f]{32}\Z")
        self.assertEqual(original_env, {"PRESERVED": "value"})
        self.assertEqual(callback_values[0]["error_code"], "no_events")

    def test_timeout_attaches_partial_safe_summary_and_calls_callback(self):
        errors = []
        callbacks = []

        def fake_run(command, **kwargs):
            trace_id = kwargs["env"][timing.TRACE_ENV]
            exc = subprocess.TimeoutExpired(
                command,
                kwargs["timeout"],
                stderr=_line(_start(trace_id, phase="native_entrypoint_run")).encode("utf-8"),
            )
            errors.append(exc)
            raise exc

        with patch.object(timing.subprocess, "run", side_effect=fake_run):
            try:
                timing.run_observed_worker(
                    ["offline-worker"], timeout=0.01, timing_callback=callbacks.append
                )
            except subprocess.TimeoutExpired as exc:
                caught = exc
            else:
                self.fail("expected TimeoutExpired")

        self.assertIs(caught, errors[0])
        self.assertIs(caught.g2_timing_summary, callbacks[0])
        self.assertTrue(callbacks[0]["valid"])
        self.assertFalse(callbacks[0]["complete"])
        self.assertEqual(callbacks[0]["last_incomplete_phase"], "native_entrypoint_run")

    def test_timeout_with_truncated_line_retains_last_complete_start(self):
        errors = []

        def fake_run(command, **kwargs):
            trace_id = kwargs["env"][timing.TRACE_ENV]
            exc = subprocess.TimeoutExpired(
                command,
                0.01,
                stderr=(
                    _line(_start(trace_id, phase="request_read"))
                    + timing.EVENT_PREFIX
                    + '{"event":"end"'
                ).encode("utf-8"),
            )
            errors.append(exc)
            raise exc

        with (
            patch.object(timing.subprocess, "run", side_effect=fake_run),
            self.assertRaises(subprocess.TimeoutExpired) as caught,
        ):
            timing.run_observed_worker(["offline-worker"], timeout=0.01)
        self.assertIs(caught.exception, errors[0])
        self.assertEqual(
            caught.exception.g2_timing_summary["last_incomplete_phase"], "request_read"
        )
        self.assertEqual(caught.exception.g2_timing_summary["error_code"], "truncated_event_line")

    def test_observed_phase_decorator_preserves_result_and_metadata(self):
        @timing.observed_phase("request_selection")
        def select_request(value):
            """Original function documentation."""
            return value + 1

        self.assertEqual(select_request.__name__, "select_request")
        self.assertEqual(select_request.__doc__, "Original function documentation.")
        self.assertEqual(select_request(3), 4)

    def test_telemetry_writer_and_callback_failures_do_not_change_worker_outcome(self):
        class BrokenStderr:
            def write(self, _value):
                raise OSError("secret writer detail")

            def flush(self):
                raise OSError("secret flush detail")

        with (
            patch.dict(os.environ, {timing.TRACE_ENV: TRACE_ID}),
            patch.object(timing.sys, "stderr", BrokenStderr()),
            self.assertRaisesRegex(ValueError, "application failure"),
            timing.timed_phase("native_execution"),
        ):
            raise ValueError("application failure")

        returned = subprocess.CompletedProcess(["offline-worker"], 0, stderr="")
        with patch.object(timing.subprocess, "run", return_value=returned):
            result = timing.run_observed_worker(
                ["offline-worker"], timing_callback=lambda _summary: (_ for _ in ()).throw(
                    RuntimeError("callback failure")
                )
            )
        self.assertIs(result, returned)

    def test_trace_id_generation_failure_falls_back_to_original_call(self):
        returned = subprocess.CompletedProcess(["offline-worker"], 0)
        original_kwargs = {"timeout": 2}
        with (
            patch.object(timing.uuid, "uuid4", side_effect=OSError("unavailable")),
            patch.object(timing.subprocess, "run", return_value=returned) as run_mock,
        ):
            result = timing.run_observed_worker(["offline-worker"], **original_kwargs)
        self.assertIs(result, returned)
        run_mock.assert_called_once_with(["offline-worker"], **original_kwargs)


if __name__ == "__main__":
    unittest.main()
