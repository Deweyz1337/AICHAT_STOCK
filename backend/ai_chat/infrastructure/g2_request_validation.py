"""Request-scoped, content-bound reuse for expensive closed G2 validators.

The cache exists only for one service request.  A cached value is reusable only
while every source file registered during that request still has the same
SHA-256 digest.  It deliberately does not key on paths, timestamps, or file
metadata, and callers still perform their request, scope, clock, and answer
checks on every invocation.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class RequestSourceBindingError(RuntimeError):
    """A source bundle could not be verified or changed within one request."""


@dataclass(frozen=True)
class _ValidatedValue:
    value: Any
    declared_sources: tuple[tuple[str, str | None], ...]


@dataclass
class _RequestState:
    request_sha256: str | None
    source_sha256_by_path: dict[str, str] = field(default_factory=dict)
    expected_sha256_by_path: dict[str, str | None] = field(default_factory=dict)
    values: dict[str, _ValidatedValue] = field(default_factory=dict)
    hits: int = 0
    misses: int = 0

    @property
    def source_bundle_sha256(self) -> str | None:
        if not self.source_sha256_by_path:
            return None
        payload = json.dumps(
            sorted(
                (path, self.expected_sha256_by_path.get(path), digest)
                for path, digest in self.source_sha256_by_path.items()
            ),
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    @staticmethod
    def _expected_paths(paths: Iterable[Path] | dict[Path, str | None]) -> dict[Path, str | None]:
        if isinstance(paths, dict):
            return {
                Path(path): None if digest is None else str(digest).lower()
                for path, digest in paths.items()
            }
        return {Path(path): None for path in paths}

    @staticmethod
    def _declared_sources(paths: dict[Path, str | None]) -> tuple[tuple[str, str | None], ...]:
        """Normalize one key's exact declared source set, including its pins."""
        result: dict[str, str | None] = {}
        try:
            for raw_path, expected in paths.items():
                resolved = Path(raw_path).resolve(strict=True)
                key = os.path.normcase(os.path.normpath(str(resolved)))
                if key in result and result[key] is not None and expected is not None and result[key] != expected:
                    raise OSError("source_bundle_member_pin_disagrees")
                if expected is not None or key not in result:
                    result[key] = expected
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            raise RequestSourceBindingError("request_source_bundle_unavailable") from exc
        if not result:
            raise RequestSourceBindingError("request_source_bundle_empty")
        return tuple(sorted(result.items()))

    def _read_paths(self, paths: dict[Path, str | None]) -> dict[str, str]:
        result: dict[str, str] = {}
        try:
            expected_by_key: dict[str, str | None] = {}
            for raw_path, expected in paths.items():
                path = Path(raw_path).resolve(strict=True)
                if not path.is_file():
                    raise OSError("source_bundle_member_not_file")
                key = os.path.normcase(os.path.normpath(str(path)))
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                if expected is not None and digest != expected:
                    raise OSError("source_bundle_member_pin_mismatch")
                previous = result.get(key)
                if previous is not None and previous != digest:
                    raise OSError("source_bundle_member_disagrees")
                result[key] = digest
                prior_expected = expected_by_key.get(key)
                if prior_expected is not None and expected is not None and prior_expected != expected:
                    raise OSError("source_bundle_member_pin_disagrees")
                expected_by_key[key] = expected or prior_expected
            self._last_expected_by_path = expected_by_key
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            raise RequestSourceBindingError("request_source_bundle_unavailable") from exc
        if not result:
            raise RequestSourceBindingError("request_source_bundle_empty")
        return result

    def bind_sources(self, paths: Iterable[Path] | dict[Path, str | None]) -> None:
        """Add content pins, first proving all existing pins are still live."""
        expected_paths = self._expected_paths(paths)
        current = self._read_paths(expected_paths)
        current_expected = dict(self._last_expected_by_path)
        if self.source_sha256_by_path and not set(self.source_sha256_by_path).issubset(current):
            self.verify_sources()
        for key, digest in current.items():
            previous = self.source_sha256_by_path.get(key)
            if previous is not None and previous != digest:
                self.values.clear()
                raise RequestSourceBindingError("request_source_bundle_changed")
            expected = current_expected.get(key)
            prior_expected = self.expected_sha256_by_path.get(key)
            if prior_expected is not None and expected is not None and prior_expected != expected:
                self.values.clear()
                raise RequestSourceBindingError("request_source_bundle_pin_changed")
        self.source_sha256_by_path.update(current)
        for key, expected in current_expected.items():
            if expected is not None or key not in self.expected_sha256_by_path:
                self.expected_sha256_by_path[key] = expected

    def verify_sources(self) -> None:
        if not self.source_sha256_by_path:
            raise RequestSourceBindingError("request_source_bundle_unbound")
        expected_paths = {
            Path(path): self.expected_sha256_by_path.get(path)
            for path in self.source_sha256_by_path
        }
        current = self._read_paths(expected_paths)
        if current != self.source_sha256_by_path:
            self.values.clear()
            raise RequestSourceBindingError("request_source_bundle_changed")


_ACTIVE_REQUEST: ContextVar[_RequestState | None] = ContextVar(
    "g2_request_validation_state", default=None,
)


def _stable_request_value(value: Any) -> Any:
    """Convert JSON-like request and authorization values into a stable shape."""
    if value is None or type(value) in (str, int, float, bool):
        return value
    if isinstance(value, dict):
        if any(type(key) is not str for key in value):
            raise TypeError("request_binding_key_not_string")
        return {key: _stable_request_value(value[key]) for key in sorted(value)}
    if isinstance(value, (list, tuple)):
        return [_stable_request_value(item) for item in value]
    raise TypeError("request_binding_value_not_json")


def _request_digest(binding: Any) -> str | None:
    try:
        encoded = json.dumps(
            _stable_request_value(binding),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError):
        return None
    return hashlib.sha256(encoded).hexdigest()


@contextmanager
def request_validation_scope(binding: Any) -> Iterator[None]:
    """Open a fresh cache scope bound to this request and its authorization."""
    token = _ACTIVE_REQUEST.set(_RequestState(request_sha256=_request_digest(binding)))
    try:
        yield
    finally:
        _ACTIVE_REQUEST.reset(token)


def request_scoped_validated_value(
    key: str,
    *,
    source_paths: Iterable[Path] | dict[Path, str | None],
    loader: Callable[[], Any],
) -> Any:
    """Reuse a validated object only inside the active request and byte bundle.

    The loader runs normally outside a request scope.  Within a scope, an
    uncacheable request or unavailable source file also falls back to the
    original loader.  A bundle that changes after a successful validation
    raises, so the request cannot continue with stale authorization data.
    """
    state = _ACTIVE_REQUEST.get()
    if state is None or state.request_sha256 is None:
        return loader()

    try:
        expected_paths = state._expected_paths(source_paths)
    except (OSError, RuntimeError, TypeError, ValueError):
        if state.source_sha256_by_path or key in state.values:
            state.values.clear()
            raise RequestSourceBindingError("request_source_bundle_unavailable")
        return loader()
    try:
        declared_sources = state._declared_sources(expected_paths)
    except RequestSourceBindingError:
        if state.source_sha256_by_path or key in state.values:
            state.values.clear()
            raise
        return loader()

    had_bound_sources = bool(state.source_sha256_by_path)
    try:
        state.bind_sources(expected_paths)
    except RequestSourceBindingError:
        if had_bound_sources or key in state.values:
            state.values.clear()
            raise
        return loader()

    if key in state.values:
        entry = state.values[key]
        if entry.declared_sources != declared_sources:
            state.values.clear()
            raise RequestSourceBindingError("request_source_declaration_changed")
        state.hits += 1
        return copy.deepcopy(entry.value)

    before = dict(state.source_sha256_by_path)
    value = loader()
    state.verify_sources()
    if state.source_sha256_by_path != before:
        state.values.clear()
        raise RequestSourceBindingError("request_source_bundle_changed_during_validation")
    state.misses += 1
    state.values[key] = _ValidatedValue(
        value=copy.deepcopy(value),
        declared_sources=declared_sources,
    )
    return copy.deepcopy(value)


def request_validation_cache_info() -> dict[str, Any]:
    """Return bounded test diagnostics without exposing request or source data."""
    state = _ACTIVE_REQUEST.get()
    if state is None:
        return {"active": False, "source_file_count": 0, "hits": 0, "misses": 0}
    return {
        "active": True,
        "request_sha256": state.request_sha256,
        "source_bundle_sha256": state.source_bundle_sha256,
        "source_file_count": len(state.source_sha256_by_path),
        "hits": state.hits,
        "misses": state.misses,
    }


def _valid_worker_diagnostics(route: dict[str, Any]) -> bool:
    if "g2_worker_return_code" in route and type(route["g2_worker_return_code"]) is not int:
        return False
    if "g2_worker_status" in route:
        status = route["g2_worker_status"]
        if not isinstance(status, str) or status not in {"ERROR", "REFUSED", "FAIL", "PASS", "UNKNOWN"}:
            return False
    if "g2_worker_error_code" in route:
        value = route["g2_worker_error_code"]
        if not isinstance(value, str) or not value or len(value) > 64:
            return False
    if "g2_worker_error_phase" in route:
        phase = route["g2_worker_error_phase"]
        if not isinstance(phase, str) or phase not in {
            "request_input", "snapshot_validation", "canonical_decode", "review_artifacts",
            "human_approval", "entrypoint_pin", "runtime_components", "entrypoint_runtime",
            "component_runtime", "review_admission", "native_execution", "answer_binding",
        }:
            return False
    return True


def _valid_lq01_service_observability(route: dict[str, Any]) -> bool:
    route_ids = {"R1", "R2", "R3", "R4"}

    def string_list(value: Any, *, choices: set[str] | None = None) -> bool:
        return (
            isinstance(value, (list, tuple))
            and len(value) <= 100
            and all(isinstance(item, str) and len(item) <= 128 for item in value)
            and (choices is None or all(item in choices for item in value))
        )

    for name in ("selected_routes", "attempted_routes", "coverage_qualified_routes", "answering_routes"):
        if name in route and not string_list(route[name], choices=route_ids):
            return False
    if "reason_codes" in route and not string_list(route["reason_codes"]):
        return False
    if "coverage" in route and not string_list(route["coverage"], choices={"exact", "partial", "none"}):
        return False
    if "plan_version" in route and (
        not isinstance(route["plan_version"], str) or len(route["plan_version"]) > 128
    ):
        return False
    if "confidence" in route:
        confidence = route["confidence"]
        if type(confidence) not in (int, float) or not math.isfinite(confidence) or not 0 <= confidence <= 1:
            return False
    if "route_candidates" in route:
        candidates = route["route_candidates"]
        if not isinstance(candidates, (list, tuple)) or len(candidates) > 100:
            return False
        for item in candidates:
            if not isinstance(item, dict) or set(item) != {"obligation_id", "route_id", "coverage", "reason_code"}:
                return False
            if (
                not isinstance(item["obligation_id"], str) or len(item["obligation_id"]) > 128
                or not isinstance(item["route_id"], str) or item["route_id"] not in route_ids
                or not isinstance(item["coverage"], str) or item["coverage"] not in {"exact", "partial", "none"}
                or not isinstance(item["reason_code"], str) or len(item["reason_code"]) > 128
            ):
                return False
    if "lq01_original_auto_trace" in route:
        trace = route["lq01_original_auto_trace"]
        trace_keys = {
            "query_name", "route_id", "reason", "plan_mode", "plan_version",
            "obligation_id", "obligation_kind", "obligation_operation", "period_context",
            "compiled_report_context_period", "candidate_reasons",
        }
        reasons = trace.get("candidate_reasons") if isinstance(trace, dict) else None
        if (
            not isinstance(trace, dict) or set(trace) != trace_keys
            or not isinstance(trace.get("query_name"), str) or trace.get("query_name") not in {
                "lq01_reviewed_source_table", "lq01_named_company_lookup001",
                "lq01_government_time_clue_lookup001",
            }
            or trace.get("route_id") != "R2"
            or trace.get("plan_mode") != "automatic"
            or trace.get("plan_version") != "coverage-first-v2"
            or trace.get("obligation_id") != "document-1"
            or trace.get("obligation_kind") != "document_fact"
            or trace.get("obligation_operation") != "coordinate"
            or trace.get("period_context") != "2025"
            or trace.get("compiled_report_context_period") not in (None, "2025-12-31")
            or not isinstance(trace.get("reason"), str) or len(trace["reason"]) > 128
            or not isinstance(reasons, (list, tuple)) or not reasons or len(reasons) > 32
            or not all(isinstance(item, str) and item in {
                "source_probe_negative", "missing_input_entity", "discovery_not_run",
                "financial_requirement_unresolved",
            } for item in reasons)
        ):
            return False
    return True


def is_source_free_worker_unavailable(
    answer: Any, *, allow_service_observability: bool = False,
) -> bool:
    """Recognize only the typed, empty LQ01 worker failure and bounded route fields."""
    route = getattr(answer, "routing_metadata", None)
    if not isinstance(route, dict):
        return False
    state = getattr(answer, "state", None)
    if not isinstance(state, str):
        state = getattr(state, "value", state)
    base_route_keys = {
        "g2_test_snapshot", "coverage_status", "source_authority_status",
        "factual_authority_verified", "complete_source_coverage",
        "g2_worker_return_code", "g2_worker_status", "g2_worker_error_code",
        "g2_worker_error_phase",
    }
    service_route_keys = {
        "plan_version", "selected_routes", "attempted_routes",
        "coverage_qualified_routes", "answering_routes", "route_candidates",
        "reason_codes", "coverage", "confidence", "lq01_original_auto_trace",
    }
    allowed_route_keys = base_route_keys | (service_route_keys if allow_service_observability else set())
    return bool(
        str(state).casefold() == "insufficient"
        and getattr(answer, "capability_id", None) == "relationship_graph"
        and getattr(answer, "degradation", None) == "g2_native_worker_unavailable"
        and getattr(answer, "text", None)
        == "Không thể xác minh bản nguồn thử qua bộ truy vấn đã khóa."
        and not tuple(getattr(answer, "claims", ()) or ())
        and not tuple(getattr(answer, "evidence", ()) or ())
        and route.get("g2_test_snapshot") is True
        and route.get("coverage_status") == "unknown"
        and route.get("source_authority_status") == "NOT_VERIFIED"
        and route.get("factual_authority_verified") is False
        and route.get("complete_source_coverage") is False
        and set(route).issubset(allowed_route_keys)
        and _valid_worker_diagnostics(route)
        and (not allow_service_observability or _valid_lq01_service_observability(route))
    )
