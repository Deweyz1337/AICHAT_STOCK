"""Offline regression checks for the request-scoped LQ01 validation reuse."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from ai_chat.infrastructure.g2_request_validation import (
    RequestSourceBindingError,
    is_source_free_worker_unavailable,
    request_scoped_validated_value,
    request_validation_cache_info,
    request_validation_scope,
)

_SYNTHETIC_PACKET = {
    "manifest_sha256": "a" * 64,
    "canonical_sha256": "b" * 64,
    "claim_identity": {
        "claim_id": "claim-1",
        "predicate": "DISCLOSES_RELATED_PARTY",
        "claim_scope": "assertion-1",
        "entity_id": "entity-1",
    },
    "clocks": {
        "source_known_as_of": None,
        "source_observed_as_of": None,
        "publication_at": None,
        "valid_from": None,
        "valid_to": None,
    },
    "authority": {
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "human_direct_fact_approval": False,
        "complete_source_coverage": False,
        "coverage_status": "partial",
    },
    "scope": {
        "business_code": "LQ01",
        "ticker": "FOX",
        "native_ticker": "FOX",
        "query_name": "lq01_reviewed_source_table",
    },
    "citation_pairs": [
        ["evidence-1", "assertion-1"],
        ["evidence-2", "assertion-1"],
    ],
}

class RequestScopedLQ01ValidationTests(unittest.TestCase):
    def _fixture_bundle(self, directory: str) -> tuple[Path, dict[Path, str]]:
        path = Path(directory) / "synthetic-pinned-manifest.json"
        raw = json.dumps(
            {"schema": "synthetic-lq01-bundle/v1", "payload": _SYNTHETIC_PACKET},
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        path.write_bytes(raw)
        return path, {path: hashlib.sha256(raw).hexdigest()}

    def test_ten_repeated_profile_checks_preserve_exact_packet_and_hash(self) -> None:
        with tempfile.TemporaryDirectory(prefix="g2-lq-cache-") as directory:
            path, pins = self._fixture_bundle(directory)
            expected_packet = copy.deepcopy(_SYNTHETIC_PACKET)
            request = {
                "turn_id": "synthetic-turn-1",
                "tenant": "public",
                "principal": "test-principal",
                "service_plan": "free",
                "locale": "vi",
                "input_text": "synthetic request",
                "request_payload": {"known_as_of": None, "ticker": "FOX"},
            }
            calls = {"count": 0}

            def validate_synthetic_bundle():
                calls["count"] += 1
                return copy.deepcopy(_SYNTHETIC_PACKET)

            before_calls = 0
            before_packet = None
            for _ in range(10):
                before_calls += 1
                before_packet = validate_synthetic_bundle()
            self.assertEqual(before_calls, 10)

            calls["count"] = 0
            after_packets = []
            with request_validation_scope(request):
                for _ in range(10):
                    after_packets.append(request_scoped_validated_value(
                        "lq01_profile",
                        source_paths=pins,
                        loader=validate_synthetic_bundle,
                    ))
                info = request_validation_cache_info()

            self.assertEqual(calls["count"], 1)
            self.assertEqual(info["hits"], 9)
            self.assertEqual(info["misses"], 1)
            self.assertEqual(info["source_file_count"], 1)
            self.assertEqual(after_packets, [expected_packet] * 10)
            self.assertEqual(after_packets[-1], before_packet)
            self.assertEqual(after_packets[-1]["manifest_sha256"], "a" * 64)
            self.assertEqual(after_packets[-1]["canonical_sha256"], "b" * 64)
            self.assertEqual(after_packets[-1]["claim_identity"], expected_packet["claim_identity"])
            self.assertEqual(after_packets[-1]["clocks"], expected_packet["clocks"])
            self.assertEqual(after_packets[-1]["authority"], expected_packet["authority"])
            self.assertEqual(after_packets[-1]["scope"], expected_packet["scope"])
            self.assertEqual(after_packets[-1]["citation_pairs"], expected_packet["citation_pairs"])

            # Identical bytes with a different timestamp remain reusable; the
            # lookup is tied to content hashes, not mtime or file metadata.
            with request_validation_scope(request):
                request_scoped_validated_value(
                    "lq01_profile", source_paths=pins, loader=validate_synthetic_bundle,
                )
                os.utime(path, None)
                for _ in range(3):
                    request_scoped_validated_value(
                        "lq01_profile", source_paths=pins, loader=validate_synthetic_bundle,
                    )
                self.assertEqual(request_validation_cache_info()["hits"], 3)

    def test_changed_request_identity_or_clock_starts_a_fresh_scope(self) -> None:
        with tempfile.TemporaryDirectory(prefix="g2-lq-request-") as directory:
            _path, pins = self._fixture_bundle(directory)
            request = {
                "turn_id": "synthetic-turn-1",
                "tenant": "public",
                "principal": "test-principal",
                "service_plan": "free",
                "locale": "vi",
                "request_payload": {"known_as_of": "2025-12-31", "ticker": "FOX"},
            }
            calls = {"count": 0}

            def load():
                calls["count"] += 1
                return copy.deepcopy(_SYNTHETIC_PACKET)

            with request_validation_scope(request):
                request_scoped_validated_value("profile", source_paths=pins, loader=load)
                request_scoped_validated_value("profile", source_paths=pins, loader=load)
                self.assertEqual(request_validation_cache_info()["hits"], 1)

            changed_clock = copy.deepcopy(request)
            changed_clock["request_payload"]["known_as_of"] = "2026-01-01"
            with request_validation_scope(changed_clock):
                request_scoped_validated_value("profile", source_paths=pins, loader=load)

            changed_identity = copy.deepcopy(request)
            changed_identity["turn_id"] = "synthetic-turn-2"
            with request_validation_scope(changed_identity):
                request_scoped_validated_value("profile", source_paths=pins, loader=load)

            self.assertEqual(calls["count"], 3)

    def test_source_mutation_blocks_same_and_new_cache_keys(self) -> None:
        with tempfile.TemporaryDirectory(prefix="g2-lq-mutation-") as directory:
            path, pins = self._fixture_bundle(directory)
            calls = {"count": 0}

            def load():
                calls["count"] += 1
                return copy.deepcopy(_SYNTHETIC_PACKET)

            with request_validation_scope({"turn_id": "synthetic-mutation-turn"}):
                request_scoped_validated_value("profile", source_paths=pins, loader=load)
                path.write_bytes(b'{"schema":"mutated"}')
                with self.assertRaises(RequestSourceBindingError):
                    request_scoped_validated_value("profile", source_paths=pins, loader=load)
                with self.assertRaises(RequestSourceBindingError):
                    request_scoped_validated_value("new_key", source_paths=pins, loader=load)

            self.assertEqual(calls["count"], 1)

    def test_same_cache_key_cannot_change_its_declared_source_set_or_pin(self) -> None:
        with tempfile.TemporaryDirectory(prefix="g2-lq-key-bundle-") as directory:
            path_a, pins_a = self._fixture_bundle(directory)
            path_b = Path(directory) / "second-source.json"
            raw_b = b'{"schema":"synthetic-second-source/v1"}'
            path_b.write_bytes(raw_b)
            pins_ab = {**pins_a, path_b: hashlib.sha256(raw_b).hexdigest()}
            calls = {"count": 0}

            def load():
                calls["count"] += 1
                return copy.deepcopy(_SYNTHETIC_PACKET)

            with request_validation_scope({"turn_id": "synthetic-key-bundle"}):
                request_scoped_validated_value("profile", source_paths=pins_a, loader=load)
                with self.assertRaises(RequestSourceBindingError):
                    request_scoped_validated_value("profile", source_paths=pins_ab, loader=load)
            self.assertEqual(calls["count"], 1)

            with request_validation_scope({"turn_id": "synthetic-key-pin-downgrade"}):
                request_scoped_validated_value("profile", source_paths=pins_a, loader=load)
                with self.assertRaises(RequestSourceBindingError):
                    request_scoped_validated_value("profile", source_paths=[path_a], loader=load)
            self.assertEqual(calls["count"], 2)

            with request_validation_scope({"turn_id": "synthetic-distinct-key-union"}):
                first = request_scoped_validated_value("profile", source_paths=pins_a, loader=load)
                second = request_scoped_validated_value("manifest", source_paths={path_b: hashlib.sha256(raw_b).hexdigest()}, loader=load)
                first_again = request_scoped_validated_value("profile", source_paths=pins_a, loader=load)
                info = request_validation_cache_info()
                path_b.write_bytes(b'{"schema":"mutated-second-source"}')
                with self.assertRaises(RequestSourceBindingError):
                    request_scoped_validated_value(
                        "manifest",
                        source_paths={path_b: hashlib.sha256(raw_b).hexdigest()},
                        loader=load,
                    )
            self.assertEqual(first, second)
            self.assertEqual(first, first_again)
            self.assertEqual(info["source_file_count"], 2)
            self.assertEqual(info["hits"], 1)
            self.assertEqual(calls["count"], 4)

    def test_initial_pin_mismatch_falls_back_to_the_full_validator(self) -> None:
        with tempfile.TemporaryDirectory(prefix="g2-lq-initial-mismatch-") as directory:
            path, _pins = self._fixture_bundle(directory)
            wrong_pins = {path: "0" * 64}
            calls = {"count": 0}

            def load():
                calls["count"] += 1
                return {"full_validator_ran": True}

            with request_validation_scope({"turn_id": "synthetic-initial-mismatch"}):
                result = request_scoped_validated_value(
                    "profile", source_paths=wrong_pins, loader=load,
                )
                self.assertEqual(result, {"full_validator_ran": True})
                self.assertFalse(request_validation_cache_info()["misses"])
            self.assertEqual(calls["count"], 1)

    def test_unpinned_path_iterable_reuses_content_verified_value(self) -> None:
        with tempfile.TemporaryDirectory(prefix="g2-lq-unpinned-iterable-") as directory:
            path, _pins = self._fixture_bundle(directory)
            calls = {"count": 0}

            def load():
                calls["count"] += 1
                return {"validated": True}

            with request_validation_scope({"turn_id": "synthetic-unpinned-iterable"}):
                first = request_scoped_validated_value("profile", source_paths=[path], loader=load)
                second = request_scoped_validated_value("profile", source_paths=[path], loader=load)
                info = request_validation_cache_info()
            self.assertEqual(first, second)
            self.assertEqual(calls["count"], 1)
            self.assertEqual(info["hits"], 1)

    def test_cached_result_is_deep_copied_for_each_caller(self) -> None:
        with tempfile.TemporaryDirectory(prefix="g2-lq-copy-") as directory:
            _path, pins = self._fixture_bundle(directory)

            def load():
                return copy.deepcopy(_SYNTHETIC_PACKET)

            with request_validation_scope({"turn_id": "synthetic-copy"}):
                first = request_scoped_validated_value("profile", source_paths=pins, loader=load)
                first["claim_identity"]["claim_id"] = "caller-mutated"
                second = request_scoped_validated_value("profile", source_paths=pins, loader=load)
                self.assertEqual(second["claim_identity"], _SYNTHETIC_PACKET["claim_identity"])

    def test_only_exact_source_free_worker_failure_skips_packet_projection(self) -> None:
        def answer(**overrides):
            value = {
                "state": "insufficient",
                "capability_id": "relationship_graph",
                "text": "Không thể xác minh bản nguồn thử qua bộ truy vấn đã khóa.",
                "claims": (),
                "evidence": (),
                "degradation": "g2_native_worker_unavailable",
                "routing_metadata": {
                    "g2_test_snapshot": True,
                    "coverage_status": "unknown",
                    "source_authority_status": "NOT_VERIFIED",
                    "factual_authority_verified": False,
                    "complete_source_coverage": False,
                },
            }
            value.update(overrides)
            return SimpleNamespace(**value)

        self.assertTrue(is_source_free_worker_unavailable(answer()))
        self.assertFalse(is_source_free_worker_unavailable(answer(claims=({"claim_id": "x"},))))
        self.assertFalse(is_source_free_worker_unavailable(answer(evidence=(object(),))))
        self.assertFalse(is_source_free_worker_unavailable(answer(text="untrusted answer")))
        self.assertFalse(is_source_free_worker_unavailable(answer(
            routing_metadata={
                "g2_test_snapshot": True,
                "coverage_status": "unknown",
                "source_authority_status": "NOT_VERIFIED",
                "factual_authority_verified": True,
                "complete_source_coverage": False,
            },
        )))
        self.assertFalse(is_source_free_worker_unavailable(answer(
            routing_metadata={
                "g2_test_snapshot": True,
                "coverage_status": "unknown",
                "source_authority_status": "NOT_VERIFIED",
                "factual_authority_verified": False,
                "complete_source_coverage": False,
                "routing_payload": {"native_answer": {"text": "source bytes"}},
            },
        )))
        for native_database_used in (False, True):
            self.assertFalse(is_source_free_worker_unavailable(answer(
                routing_metadata={
                    "g2_test_snapshot": True,
                    "coverage_status": "unknown",
                    "source_authority_status": "NOT_VERIFIED",
                    "factual_authority_verified": False,
                    "complete_source_coverage": False,
                    "native_database_used": native_database_used,
                },
            )))
        final_route = {
            "g2_test_snapshot": True,
            "coverage_status": "unknown",
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "complete_source_coverage": False,
            "plan_version": "coverage-first-v2",
            "selected_routes": ["R2"],
            "attempted_routes": ["R2"],
            "coverage_qualified_routes": [],
            "answering_routes": [],
            "route_candidates": [{
                "obligation_id": "document-1", "route_id": "R2",
                "coverage": "none", "reason_code": "discovery_not_run",
            }],
            "reason_codes": ["discovery_not_run"],
            "coverage": ["none"],
            "confidence": 0.0,
            "lq01_original_auto_trace": {
                "query_name": "lq01_reviewed_source_table", "route_id": "R2",
                "reason": "automatic", "plan_mode": "automatic",
                "plan_version": "coverage-first-v2", "obligation_id": "document-1",
                "obligation_kind": "document_fact", "obligation_operation": "coordinate",
                "period_context": "2025", "compiled_report_context_period": None,
                "candidate_reasons": ["discovery_not_run"],
            },
        }
        self.assertTrue(is_source_free_worker_unavailable(
            answer(routing_metadata=final_route), allow_service_observability=True,
        ))
        final_route["lq01_original_auto_trace"]["source_payload"] = {"raw": "bytes"}
        self.assertFalse(is_source_free_worker_unavailable(
            answer(routing_metadata=final_route), allow_service_observability=True,
        ))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
