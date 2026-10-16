"""Exercise the pinned worker body with synthetic dependencies, never Native I/O."""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ai_chat.infrastructure.g2_request_validation import (
    RequestSourceBindingError,
    request_scoped_validated_value,
)

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "lq_preparation_under_test", ROOT / "scripts/prepare_lq01_validation_successor.py",
)
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)
FIXTURE = Path(__file__).with_name("test_fixtures") / "lq01_worker004_pinned.py.txt"


class Refusal(ValueError):
    pass


class WorkerRequestScopeTests(unittest.TestCase):
    def setUp(self):
        self.source = FIXTURE.read_text(encoding="utf-8")
        self.assertEqual(hashlib.sha256(self.source.encode()).hexdigest(), BUILDER.PINS["worker"])
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.fixture = Path(self.temporary.name) / "synthetic-profile.txt"
        self.fixture.write_text("synthetic profile v1", encoding="utf-8")
        self.pin = hashlib.sha256(self.fixture.read_bytes()).hexdigest()
        self.loads = 0
        self.native_calls = 0
        self.authorization_calls = 0
        self.snapshot_effect = lambda: None
        self.authorized = True
        self.request = {
            "snapshot": {"manifest_sha256": "synthetic-manifest"},
            "business_code": "LQ01", "query_name": "synthetic-query",
            "query_text": "synthetic question", "requested_tickers": [],
            "source_role_filter": "", "source_table_query_operation": None,
            "observed_as_of": None, "ticker": None, "operation": "lookup",
            "fetch_all": False, "knowledge_as_of": None, "period_from": None,
            "period_to": None, "requested_date": None, "requested_scope": "",
        }

    def profile(self):
        def loader():
            self.loads += 1
            return {"queries": {"synthetic-query": {"query": {"text": "synthetic question"}}}}
        return request_scoped_validated_value(
            "worker-synthetic-profile", source_paths={self.fixture: self.pin}, loader=loader,
        )

    def authorization(self):
        self.authorization_calls += 1
        if not self.authorized:
            raise Refusal("synthetic_authorization_revoked")
        return {"native_execution_authorized": False}

    def query_name(self, text):
        return "synthetic-query" if text == self.profile()["queries"]["synthetic-query"]["query"]["text"] else None

    def snapshot(self, **kwargs):
        self.profile()
        self.snapshot_effect()

    def native(self, **kwargs):
        self.profile()
        self.authorization()
        self.native_calls += 1
        return {
            "answer": {"synthetic": True}, "native_database_used": False,
            "entrypoint_sha256": "synthetic", "invocation_id": "synthetic",
            "receipt_sha256": "synthetic", "native_answer_sha256": "synthetic",
        }

    def projection(self, *args):
        self.profile()

    def compile_worker(self, source):
        module = ast.parse(source)
        selected = [node for node in module.body if isinstance(node, ast.FunctionDef) and node.name in {"run_request", "_run_request_validated"}]
        globals_ = {
            "Any": Any, "Mapping": Mapping, "BUSINESS_CODE": "LQ01",
            "SOURCE_TICKER": "SYNTHETIC", "LQ01Refusal": Refusal,
            "load_lq01_profile": self.profile, "query_name_for_text": self.query_name,
            "validate_snapshot": self.snapshot,
            "verify_storage_preparation_authorization": self.authorization,
            "run_authorized_native_query": self.native,
            "validate_native_projection": self.projection,
        }
        # Only SHA-pinned function ASTs run, with synthetic dependencies above.
        exec(compile(ast.Module(body=selected, type_ignores=[]), "<pinned-worker-functions-only>", "exec"), globals_)  # noqa: S102
        return globals_["run_request"]

    def candidate(self):
        return self.compile_worker(BUILDER._patch_worker_request_scope(self.source))

    def test_original_validator_body_is_identical_after_rename(self):
        original = next(node for node in ast.parse(self.source).body if isinstance(node, ast.FunctionDef) and node.name == "run_request")
        patched = next(node for node in ast.parse(BUILDER._patch_worker_request_scope(self.source)).body if isinstance(node, ast.FunctionDef) and node.name == "_run_request_validated")
        self.assertEqual([ast.dump(node) for node in original.body], [ast.dump(node) for node in patched.body])

    def test_same_packet_and_one_loader_within_worker(self):
        before = self.compile_worker(self.source)(self.request)
        self.assertGreater(self.loads, 1)
        self.loads = 0
        after = self.candidate()(self.request)
        self.assertEqual(before, after)
        self.assertEqual(self.loads, 1)

    def test_separate_worker_requests_are_cold(self):
        worker = self.candidate()
        worker(self.request)
        worker(self.request)
        self.assertEqual(self.loads, 2)

    def test_source_change_after_binding_fails_before_native_call(self):
        self.snapshot_effect = lambda: self.fixture.write_text("mutated", encoding="utf-8")
        with self.assertRaises(RequestSourceBindingError):
            self.candidate()(self.request)
        self.assertEqual(self.native_calls, 0)

    def test_source_disappears_after_binding_fails_before_native_call(self):
        self.snapshot_effect = self.fixture.unlink
        with self.assertRaises(RequestSourceBindingError):
            self.candidate()(self.request)
        self.assertEqual(self.native_calls, 0)

    def test_authorization_rechecked_after_profile_hit(self):
        self.snapshot_effect = lambda: setattr(self, "authorized", False)
        with self.assertRaisesRegex(Refusal, "synthetic_authorization_revoked"):
            self.candidate()(self.request)
        self.assertEqual(self.loads, 1)
        self.assertEqual(self.authorization_calls, 1)
        self.assertEqual(self.native_calls, 0)

    def test_invalid_original_fields_and_scope_still_refused(self):
        for request in ({**self.request, "extra": True}, {**self.request, "fetch_all": True}, {**self.request, "query_text": "different"}):
            with self.subTest(request_keys=len(request)), self.assertRaises(Refusal):
                self.candidate()(request)
        self.assertEqual(self.native_calls, 0)

    def test_failed_request_does_not_leak_scope_to_next_request(self):
        worker = self.candidate()
        with self.assertRaises(Refusal):
            worker({**self.request, "fetch_all": True})
        self.assertEqual(self.loads, 1)
        worker(self.request)
        self.assertEqual(self.loads, 2)

    def test_unknown_or_duplicate_patch_anchor_is_rejected(self):
        for source in ("def different(): pass\n", self.source + self.source):
            with self.assertRaises(RuntimeError):
                BUILDER._patch_worker_request_scope(source)
