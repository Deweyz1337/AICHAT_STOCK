"""Bounded, opt-in worker phase timing with a small stderr JSONL protocol.

This module deliberately depends only on the Python standard library. It does
not inspect application settings or inputs; phase names and status values are
the only descriptive values written to stderr.

Summary completeness means the recorded span lifecycle is balanced; it does not
prove that native work succeeded. Durations include nested phases and therefore
must not be summed across parent and child phase totals.
"""

from __future__ import annotations

import contextvars
import functools
import inspect
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, TypeVar

TRACE_ENV = "AI_CHAT_G2_TIMING_TRACE_ID"
EVENT_PREFIX = "G2_PHASE_V1 "
_EVENT_PREFIX_BYTES = EVENT_PREFIX.encode("ascii")
SUMMARY_SCHEMA = "g2_phase_timing_summary_v1"

PHASE_NAME_ORDER = (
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
)
PHASE_NAMES = frozenset(PHASE_NAME_ORDER)

MAX_EVENT_COUNT = 128
MAX_TRACE_BYTES = 64 * 1024
MAX_EVENT_LINE_BYTES = 512
MAX_STDERR_INPUT_BYTES = 1024 * 1024

_TRACE_ID_RE = re.compile(r"\A[0-9a-f]{32}\Z")
_SPAN_STACK: contextvars.ContextVar[tuple[int, ...]] = contextvars.ContextVar(
    "g2_phase_timing_span_stack", default=()
)
_STATE_LOCK = threading.Lock()


@dataclass
class _TraceState:
    trace_id: str
    stream: Any = None
    captured_events: list[bytes] | None = None
    event_count: int = 0
    byte_count: int = 0
    next_span_id: int = 1
    disabled: bool = False
    limited: bool = False
    active: bool = True
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


_state: _TraceState | None = None
_SESSION_STATE: contextvars.ContextVar[_TraceState | None] = contextvars.ContextVar(
    "g2_phase_timing_session_state", default=None
)


def _valid_trace_id(value: object) -> bool:
    return isinstance(value, str) and _TRACE_ID_RE.fullmatch(value) is not None


def _trace_state(trace_id: str) -> _TraceState:
    global _state
    with _STATE_LOCK:
        if _state is None or _state.trace_id != trace_id:
            _state = _TraceState(trace_id=trace_id)
        return _state


def _event_line(event: dict[str, Any]) -> bytes:
    encoded = json.dumps(event, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    return f"{EVENT_PREFIX}{encoded}\n".encode()


def _write_line_locked(state: _TraceState, line: bytes) -> bool:
    if state.disabled or state.limited:
        return False
    if state.event_count >= MAX_EVENT_COUNT or state.byte_count + len(line) > MAX_TRACE_BYTES:
        return False
    if len(line) > MAX_EVENT_LINE_BYTES:
        state.disabled = True
        return False
    try:
        stream = state.stream if state.stream is not None else sys.stderr
        stream.write(line.decode("utf-8"))
        stream.flush()
    except Exception:  # noqa: BLE001
        # Timing output is best-effort and must never change application flow.
        state.disabled = True
        return False
    state.event_count += 1
    state.byte_count += len(line)
    if state.captured_events is not None:
        state.captured_events.append(line)
    return True


def _write_limit_locked(state: _TraceState, reason: str) -> None:
    if state.disabled or state.limited:
        return
    line = _event_line(
        {"event": "limit", "reason": reason, "trace_id": state.trace_id, "v": 1}
    )
    if _write_line_locked(state, line):
        state.limited = True


def _emit_start(state: _TraceState, phase: str, parent_span_id: int | None) -> int | None:
    with state.lock:
        if state.disabled or state.limited:
            return None
        span_id = state.next_span_id
        event = {
            "event": "start",
            "parent_span_id": parent_span_id,
            "phase": phase,
            "span_id": span_id,
            "trace_id": state.trace_id,
            "v": 1,
        }
        line = _event_line(event)
        if state.event_count >= MAX_EVENT_COUNT - 1:
            _write_limit_locked(state, "event_limit")
            return None
        if state.byte_count + len(line) > MAX_TRACE_BYTES - MAX_EVENT_LINE_BYTES:
            _write_limit_locked(state, "byte_limit")
            return None
        if not _write_line_locked(state, line):
            return None
        state.next_span_id += 1
        return span_id


def _emit_end(
    state: _TraceState,
    phase: str,
    span_id: int,
    duration_ns: int,
    status: str,
) -> None:
    with state.lock:
        if state.disabled or state.limited:
            return
        line = _event_line(
            {
                "duration_ns": duration_ns,
                "event": "end",
                "phase": phase,
                "span_id": span_id,
                "status": status,
                "trace_id": state.trace_id,
                "v": 1,
            }
        )
        if state.event_count >= MAX_EVENT_COUNT - 1:
            _write_limit_locked(state, "event_limit")
            return
        if state.byte_count + len(line) > MAX_TRACE_BYTES - MAX_EVENT_LINE_BYTES:
            _write_limit_locked(state, "byte_limit")
            return
        _write_line_locked(state, line)


def _safe_monotonic_ns() -> int | None:
    try:
        return time.monotonic_ns()
    except Exception:  # noqa: BLE001
        # A failed timer is telemetry-only; do not log potentially sensitive details.
        return None


def _active_state() -> _TraceState | None:
    session_state = _SESSION_STATE.get()
    if session_state is not None and session_state.active:
        return session_state
    trace_id = os.environ.get(TRACE_ENV, "")
    if not _valid_trace_id(trace_id):
        return None
    return _trace_state(trace_id)


def _begin_phase(
    name: str,
) -> tuple[_TraceState, int, int, contextvars.Token[tuple[int, ...]]] | None:
    state = _active_state()
    if state is None or not state.active:
        return None
    started_at = _safe_monotonic_ns()
    if started_at is None:
        return None
    stack = _SPAN_STACK.get()
    span_id = _emit_start(state, name, stack[-1] if stack else None)
    if span_id is None:
        return None
    try:
        stack_token = _SPAN_STACK.set((*stack, span_id))
    except Exception:  # noqa: BLE001
        # The already-emitted start remains a safe incomplete span.
        with state.lock:
            state.disabled = True
        return None
    return state, span_id, started_at, stack_token


@contextmanager
def timed_phase(name: str) -> Iterator[None]:
    """Record an allowlisted phase when the parent supplied a valid trace ID."""
    if not isinstance(name, str) or name not in PHASE_NAMES:
        yield
        return
    try:
        setup = _begin_phase(name)
    except Exception:  # noqa: BLE001
        # Instrumentation setup failure degrades to an uninstrumented span.
        setup = None
    if setup is None:
        yield
        return
    state, span_id, started_at, stack_token = setup

    status = "ok"
    try:
        yield
    except BaseException:
        status = "error"
        raise
    finally:
        try:
            _SPAN_STACK.reset(stack_token)
        except Exception:  # noqa: BLE001, S110
            # Do not log telemetry cleanup details or mask the application result.
            pass
        finished_at = _safe_monotonic_ns()
        if finished_at is not None:
            try:
                _emit_end(state, name, span_id, max(0, finished_at - started_at), status)
            except Exception:  # noqa: BLE001, S110
                # Do not log telemetry write details or mask the application result.
                pass


_Decorated = TypeVar("_Decorated", bound=Callable[..., Any])


def observed_phase(name: str) -> Callable[[_Decorated], _Decorated]:
    """Decorate a function with an opt-in timing span, preserving its metadata."""

    def decorate(function: _Decorated) -> _Decorated:
        if inspect.iscoroutinefunction(function):

            @functools.wraps(function)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                with timed_phase(name):
                    return await function(*args, **kwargs)

            return async_wrapper  # type: ignore[return-value]

        @functools.wraps(function)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            with timed_phase(name):
                return function(*args, **kwargs)

        return wrapper  # type: ignore[return-value]

    return decorate


@dataclass(frozen=True)
class TimingSession:
    """A context-local recorder with a safe post-run summary."""

    _state: _TraceState

    def summary(self) -> dict[str, Any]:
        try:
            with self._state.lock:
                captured = b"".join(self._state.captured_events or ())
            return summarize_worker_timing(captured, self._state.trace_id)
        except Exception:  # noqa: BLE001
            # Parsing is diagnostic-only; never let telemetry affect the caller.
            return _empty_summary(
                self._state.trace_id if _valid_trace_id(self._state.trace_id) else None,
                error_code="parser_failure",
            )


@contextmanager
def timing_session(stream: Any = None) -> Iterator[TimingSession]:
    """Create an isolated in-process timing trace without changing the environment.

    The session captures at most the same 128 events / 64 KiB as worker traces,
    writes each event to ``stream`` (or current stderr), and restores any outer
    session when the context exits.
    """
    try:
        trace_id = uuid.uuid4().hex
        if not _valid_trace_id(trace_id):
            trace_id = ""
    except Exception:  # noqa: BLE001
        # UUID generation is diagnostic-only; invalid IDs disable this session.
        trace_id = ""
    state = _TraceState(
        trace_id=trace_id,
        stream=sys.stderr if stream is None else stream,
        captured_events=[],
        disabled=not _valid_trace_id(trace_id),
    )
    session = TimingSession(state)
    try:
        token = _SESSION_STATE.set(state)
    except Exception:  # noqa: BLE001
        # Telemetry context setup must not prevent the wrapped work from running.
        token = None
        state.disabled = True
    try:
        stack_token = _SPAN_STACK.set(())
    except Exception:  # noqa: BLE001
        # Telemetry context setup must not prevent the wrapped work from running.
        stack_token = None
        state.disabled = True
    try:
        yield session
    finally:
        with state.lock:
            state.active = False
        if stack_token is not None:
            try:
                _SPAN_STACK.reset(stack_token)
            except Exception:  # noqa: BLE001, S110
                # Do not log context cleanup details from best-effort telemetry.
                pass
        if token is not None:
            try:
                _SESSION_STATE.reset(token)
            except Exception:  # noqa: BLE001, S110
                # Do not log context cleanup details from best-effort telemetry.
                pass


def _empty_summary(trace_id: str | None, *, error_code: str) -> dict[str, Any]:
    return {
        "schema": SUMMARY_SCHEMA,
        "trace_id": trace_id,
        "valid": False,
        "complete": False,
        "truncated": error_code == "stderr_input_limit",
        "error_code": error_code,
        "total_events": 0,
        "completed_spans": 0,
        "phase_counts": {},
        "phase_duration_ns": {},
        "phase_max_duration_ns": {},
        "last_incomplete_phase": None,
    }


def _unique_object_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _reject_json_constant(_value: str) -> None:
    raise ValueError("nonstandard JSON constant")


def summarize_worker_timing(stderr: bytes | str | None, trace_id: str) -> dict[str, Any]:
    """Parse timing JSONL into a sanitized, JSON-serializable summary.

    Invalid telemetry is represented by ``valid=False`` and a fixed error code;
    no input text or unrecognized values are copied into the returned object.
    A valid prefix with open spans is incomplete rather than malformed, which is
    useful when a worker is terminated after its last flushed start event.
    ``complete`` indicates balanced timing events only, not successful native
    execution. Parent-span durations include their children and are not additive.
    """
    if not _valid_trace_id(trace_id):
        return _empty_summary(None, error_code="invalid_expected_trace_id")
    if stderr is None:
        return _empty_summary(trace_id, error_code="no_events")
    if isinstance(stderr, bytes):
        raw = stderr
    elif isinstance(stderr, str):
        if len(stderr) > MAX_STDERR_INPUT_BYTES:
            return _empty_summary(trace_id, error_code="stderr_input_limit")
        try:
            raw = stderr.encode("utf-8")
        except UnicodeError:
            return _empty_summary(trace_id, error_code="invalid_encoding")
    else:
        return _empty_summary(trace_id, error_code="unsupported_stderr_type")
    if len(raw) > MAX_STDERR_INPUT_BYTES:
        return _empty_summary(trace_id, error_code="stderr_input_limit")
    active: dict[int, dict[str, Any]] = {}
    seen_spans: set[int] = set()
    phase_counts: dict[str, int] = {}
    phase_duration_ns: dict[str, int] = {}
    phase_max_duration_ns: dict[str, int] = {}
    event_count = 0
    completed_spans = 0
    protocol_bytes = 0
    next_span_id = 1
    terminal_limit = False
    error_code: str | None = None

    def fail(code: str) -> None:
        nonlocal error_code
        if error_code is None:
            error_code = code

    for raw_line in raw.splitlines(keepends=True):
        if not raw_line.startswith(_EVENT_PREFIX_BYTES):
            continue
        if terminal_limit:
            fail("event_after_limit")
            break
        if not raw_line.endswith(b"\n"):
            fail("truncated_event_line")
            break
        line_bytes = raw_line
        protocol_bytes += len(line_bytes)
        if protocol_bytes > MAX_TRACE_BYTES:
            fail("trace_byte_limit")
            break
        if len(line_bytes) > MAX_EVENT_LINE_BYTES:
            fail("event_line_limit")
            break
        if event_count >= MAX_EVENT_COUNT:
            fail("event_count_limit")
            break
        try:
            payload = raw_line[len(_EVENT_PREFIX_BYTES) : -1].decode("utf-8")
        except UnicodeError:
            fail("invalid_encoding")
            break
        try:
            event = json.loads(
                payload,
                object_pairs_hook=_unique_object_pairs,
                parse_constant=_reject_json_constant,
            )
        except (json.JSONDecodeError, UnicodeError, ValueError):
            fail("malformed_json")
            break
        if not isinstance(event, dict):
            fail("malformed_event")
            break
        if event.get("trace_id") != trace_id:
            fail("trace_mismatch")
            break
        if type(event.get("v")) is not int or event["v"] != 1:
            fail("unsupported_version")
            break
        kind = event.get("event")
        if kind == "start":
            if set(event) != {"event", "parent_span_id", "phase", "span_id", "trace_id", "v"}:
                fail("malformed_start")
                break
            phase = event.get("phase")
            span_id = event.get("span_id")
            parent_span_id = event.get("parent_span_id")
            if (
                not isinstance(phase, str)
                or phase not in PHASE_NAMES
                or type(span_id) is not int
                or span_id < 1
            ):
                fail("malformed_start")
                break
            if parent_span_id is not None and type(parent_span_id) is not int:
                fail("malformed_start")
                break
            if span_id != next_span_id or span_id in seen_spans:
                fail("out_of_order_start")
                break
            if parent_span_id is not None and parent_span_id not in active:
                fail("inactive_parent")
                break
            active[span_id] = {"phase": phase, "parent_span_id": parent_span_id}
            seen_spans.add(span_id)
            next_span_id += 1
        elif kind == "end":
            if set(event) != {
                "duration_ns", "event", "phase", "span_id", "status", "trace_id", "v"
            }:
                fail("malformed_end")
                break
            phase = event.get("phase")
            span_id = event.get("span_id")
            duration_ns = event.get("duration_ns")
            status = event.get("status")
            if (
                not isinstance(phase, str)
                or phase not in PHASE_NAMES
                or type(span_id) is not int
                or type(duration_ns) is not int
                or duration_ns < 0
                or not isinstance(status, str)
                or status not in {"ok", "error"}
            ):
                fail("malformed_end")
                break
            started = active.get(span_id)
            if started is None or started["phase"] != phase:
                fail("out_of_order_end")
                break
            if any(item["parent_span_id"] == span_id for item in active.values()):
                fail("parent_closed_before_child")
                break
            del active[span_id]
            completed_spans += 1
            phase_counts[phase] = phase_counts.get(phase, 0) + 1
            phase_duration_ns[phase] = phase_duration_ns.get(phase, 0) + duration_ns
            phase_max_duration_ns[phase] = max(
                phase_max_duration_ns.get(phase, 0), duration_ns
            )
        elif kind == "limit":
            if set(event) != {"event", "reason", "trace_id", "v"}:
                fail("malformed_limit")
                break
            reason = event.get("reason")
            if (
                not isinstance(reason, str)
                or reason not in {"event_limit", "byte_limit"}
                or event_count == 0
            ):
                fail("malformed_limit")
                break
            terminal_limit = True
            fail(reason)
        else:
            fail("unknown_event")
            break
        event_count += 1

    if event_count == 0 and error_code is None:
        error_code = "no_events"
    if error_code is None and active:
        error_code = "incomplete"

    last_incomplete_phase = None
    if active:
        last_span_id = max(active)
        last_incomplete_phase = active[last_span_id]["phase"]

    valid = error_code in {None, "incomplete", "event_limit", "byte_limit"}
    complete = valid and error_code is None and not active and not terminal_limit
    return {
        "schema": SUMMARY_SCHEMA,
        "trace_id": trace_id,
        "valid": valid,
        "complete": complete,
        "truncated": terminal_limit
        or error_code
        in {"truncated_event_line", "trace_byte_limit", "event_line_limit", "event_count_limit"},
        "error_code": error_code,
        "total_events": event_count,
        "completed_spans": completed_spans,
        "phase_counts": {
            phase: phase_counts[phase] for phase in PHASE_NAME_ORDER if phase in phase_counts
        },
        "phase_duration_ns": {
            phase: phase_duration_ns[phase]
            for phase in PHASE_NAME_ORDER
            if phase in phase_duration_ns
        },
        "phase_max_duration_ns": {
            phase: phase_max_duration_ns[phase]
            for phase in PHASE_NAME_ORDER
            if phase in phase_max_duration_ns
        },
        "last_incomplete_phase": last_incomplete_phase,
    }


def _fallback_summary(trace_id: str) -> dict[str, Any]:
    # Used only if parsing telemetry itself unexpectedly fails.
    return _empty_summary(trace_id, error_code="parser_failure")


def _notify_timing_callback(
    callback: Callable[[dict[str, Any]], Any] | None, summary: dict[str, Any]
) -> None:
    if callback is None:
        return
    try:
        callback(summary)
    except Exception:  # noqa: BLE001, S110
        # Observability callbacks are best-effort and cannot alter worker flow.
        # Callback exception details may contain inputs and are intentionally omitted.
        pass


def run_observed_worker(
    command: Any,
    *,
    timing_callback: Callable[[dict[str, Any]], Any] | None = None,
    **kwargs: Any,
) -> subprocess.CompletedProcess[Any]:
    """Call ``subprocess.run`` with opt-in timing and preserve its outcomes.

    A fresh per-invocation trace ID is injected into a copied child environment,
    so nested workers do not accidentally reuse a parent's event sequence. The
    original ``CompletedProcess`` is returned unchanged. On timeout the same
    ``TimeoutExpired`` instance is re-raised with a sanitized ``g2_timing_summary``
    attribute when possible.
    """
    try:
        trace_id = uuid.uuid4().hex
        if not _valid_trace_id(trace_id):
            # Preserve subprocess.run's caller-controlled check behavior exactly.
            return subprocess.run(command, **kwargs)  # noqa: PLW1510
        caller_env = kwargs.get("env")
        child_env = dict(os.environ if caller_env is None else caller_env)
        if caller_env is not None and child_env and all(
            isinstance(key, bytes) for key in child_env
        ):
            child_env[TRACE_ENV.encode("ascii")] = trace_id.encode("ascii")
        else:
            child_env[TRACE_ENV] = trace_id
        call_kwargs = dict(kwargs)
        call_kwargs["env"] = child_env
    except Exception:  # noqa: BLE001
        # Fall back to the caller's exact subprocess arguments if telemetry setup
        # fails; subprocess.run remains responsible for normal argument errors.
        return subprocess.run(command, **kwargs)  # noqa: PLW1510

    try:
        # Forward check unchanged so subprocess.run keeps caller-specified semantics.
        result = subprocess.run(command, **call_kwargs)  # noqa: PLW1510
    except subprocess.TimeoutExpired as exc:
        try:
            summary = summarize_worker_timing(exc.stderr, trace_id)
        except Exception:  # noqa: BLE001
            # A parser failure degrades to a safe fixed summary, never raw stderr.
            summary = _fallback_summary(trace_id)
        try:
            exc.g2_timing_summary = summary
        except Exception:  # noqa: BLE001, S110
            # Some exception instances disallow attributes; do not mask the timeout.
            pass
        _notify_timing_callback(timing_callback, summary)
        raise
    try:
        summary = summarize_worker_timing(getattr(result, "stderr", None), trace_id)
    except Exception:  # noqa: BLE001
        # A parser failure degrades to a safe fixed summary, never raw stderr.
        summary = _fallback_summary(trace_id)
    _notify_timing_callback(timing_callback, summary)
    return result


__all__ = [
    "EVENT_PREFIX",
    "MAX_EVENT_COUNT",
    "MAX_EVENT_LINE_BYTES",
    "MAX_STDERR_INPUT_BYTES",
    "MAX_TRACE_BYTES",
    "PHASE_NAMES",
    "SUMMARY_SCHEMA",
    "TRACE_ENV",
    "TimingSession",
    "observed_phase",
    "run_observed_worker",
    "summarize_worker_timing",
    "timed_phase",
    "timing_session",
]
