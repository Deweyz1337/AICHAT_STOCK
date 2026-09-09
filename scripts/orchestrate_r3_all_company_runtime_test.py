"""Independent CLI/runtime regressions for the all-company R3 orchestrator.

These tests deliberately replace the Django/DB and child-command boundaries
with local fakes.  They validate control-flow safety without touching the
evaluation database, a server, B.AI, or an external service.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import orchestrate_r3_all_company as pipeline  # noqa: E402


def _company(ticker: str, *, eligible: bool = False) -> dict:
    return {
        "ticker": ticker,
        "source_versions": [],
        "blocker_codes": [],
        "source_blockers": [],
        "identity": {"identity_blockers": []},
        "readiness": {
            "all_company_ready": False,
            "all_source_versions_ready": False,
            "has_some_eligible_relations": eligible,
            "active_release_relation_count": 0,
            "graph_eligible": 1 if eligible else 0,
        },
    }


def _readiness(*, eligible_first: bool = False) -> dict:
    companies = [_company("AAA", eligible=eligible_first)]
    companies.extend(_company(f"X{i:03d}") for i in range(1, pipeline.EXPECTED_TICKER_COUNT))
    return {
        "schema": "readiness/v1",
        "corpus_id": "corpus",
        "tenant_key": "public",
        "companies": companies,
        "summary": {"graph_eligible_candidate_count": 1 if eligible_first else 0},
        "observed_active_release": {},
    }


def _queue() -> dict:
    return {
        "schema": "queue/v1",
        "policy_version": "queue/v1",
        "corpus_id": "corpus",
        "tenant_key": "public",
        "scope": {"corpus_id": "corpus", "tenant_key": "public", "ticker_count": 401},
        "cases": [],
    }


@contextmanager
def _fake_main_modules(*, readiness: dict, queue: dict, graph_release=None):
    """Provide only the modules imported lazily by ``pipeline.main``."""

    fake_django = types.ModuleType("django")
    fake_django.setup = lambda: None
    fake_ai_knowledge = types.ModuleType("ai_knowledge")
    fake_ai_knowledge.__path__ = []
    fake_models = types.ModuleType("ai_knowledge.models")
    fake_models.KnowledgeDocumentVersion = object
    fake_application = types.ModuleType("ai_knowledge.application")
    fake_application.__path__ = []
    fake_db_router = types.ModuleType("ai_knowledge.db_router")
    fake_db_router.knowledge_database_alias = lambda: "knowledge"
    fake_readiness = types.ModuleType("audit_r3_publish_readiness")
    fake_readiness._select_payload = lambda **_kwargs: readiness
    fake_queue_module = types.ModuleType("build_r3_review_queue")
    fake_queue_module.build_queue = lambda **_kwargs: queue
    modules = {
        "django": fake_django,
        "ai_knowledge": fake_ai_knowledge,
        "ai_knowledge.models": fake_models,
        "ai_knowledge.application": fake_application,
        "ai_knowledge.db_router": fake_db_router,
        "audit_r3_publish_readiness": fake_readiness,
        "build_r3_review_queue": fake_queue_module,
    }
    if graph_release is not None:
        fake_graph = types.ModuleType("ai_knowledge.application.graph_release")
        fake_graph.build_graph_release = graph_release
        modules["ai_knowledge.application.graph_release"] = fake_graph
    with patch.dict(sys.modules, modules):
        with patch.object(pipeline, "_local_db_guard", return_value=None):
            yield


class OrchestratorRuntimeCLIRegressions(unittest.TestCase):
    def test_dry_run_writes_only_local_report_and_invokes_no_action(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            root = Path(directory)
            proposal_dir = root / "proposal-input"
            proposal_dir.mkdir()
            output_dir = root / "dry-run"
            action = Mock(side_effect=AssertionError("dry-run invoked an action"))
            with _fake_main_modules(readiness=_readiness(), queue=_queue()):
                with patch.object(pipeline, "_execute_action", action):
                    result = pipeline.main([
                        "--corpus-id", "corpus",
                        "--proposal-dir", str(proposal_dir),
                        "--output-dir", str(output_dir),
                    ])

            self.assertEqual(result, 0)
            report = json.loads((output_dir / "pipeline.json").read_text(encoding="utf-8"))
            self.assertEqual(report["mode"], "dry_run")
            self.assertFalse(report["mutation"]["database_writes_performed"])
            self.assertFalse(report["mutation"]["release_activation_performed"])
            self.assertFalse(report["safety"]["database_writes"])
            action.assert_not_called()

    def test_cli_rejects_combined_apply_publish_with_nonzero_exit(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            completed = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "orchestrate_r3_all_company.py"),
                    "--output-dir",
                    str(Path(directory) / "output"),
                    "--apply",
                    "--publish",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn("separate invocations", completed.stdout + completed.stderr)
            self.assertFalse(any(Path(directory).iterdir()))

    def test_pre_state_mismatch_blocks_before_any_child_command(self):
        action = {
            "action_id": "a1",
            "kind": "role_date_reconciliation",
            "company_tickers": ["AAA"],
            "pre_workflow_state_fingerprints": {"AAA": "stale"},
            "post_workflow_state_fingerprints": {"AAA": "post"},
        }
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            child = Mock(side_effect=AssertionError("stale action reached child command"))
            with patch.object(pipeline, "_execute_action", child), patch.object(
                pipeline, "_local_db_guard", return_value=None
            ):
                with self.assertRaisesRegex(pipeline.PipelineError, "pre-state fingerprint mismatch"):
                    pipeline.execute_reviewed_actions(
                        {"actions": [action]},
                        alias="knowledge",
                        corpus_id="corpus",
                        tenant_key="public",
                        journal=pipeline._journal_for(Path(directory) / "journal.json", corpus_id="corpus", tenant_key="public"),
                        journal_path=Path(directory) / "journal.json",
                        current_states={"AAA": {"workflow_state_fingerprint": "live"}},
                    )
            child.assert_not_called()

    def test_changed_source_or_action_fingerprint_cannot_resume_old_action(self):
        base_company = _company("AAA")
        base_company["source_versions"] = [{"version_id": "v1", "content_sha256": "old"}]
        changed_company = json.loads(json.dumps(base_company).replace("old", "new"))
        self.assertNotEqual(
            pipeline.source_inventory_fingerprint({"corpus_id": "corpus", "tenant_key": "public", "companies": [base_company]}),
            pipeline.source_inventory_fingerprint({"corpus_id": "corpus", "tenant_key": "public", "companies": [changed_company]}),
        )

        action = {"action_id": "a1", "kind": "role_date_reconciliation", "company_tickers": ["AAA"], "reason": "v1"}
        journal = {
            "actions": {
                "a1": {
                    "status": "applied",
                    "action_fingerprint": pipeline.action_fingerprint(action),
                    "post_workflow_state_fingerprints": {"AAA": "live"},
                }
            }
        }
        self.assertFalse(
            pipeline.action_can_resume(
                {**action, "reason": "v2"},
                journal,
                {"AAA": {"workflow_state_fingerprint": "live"}},
            )
        )

    def test_noop_child_result_is_reported_as_noop_without_write(self):
        fake_django_core = types.ModuleType("django.core")
        fake_django_management = types.ModuleType("django.core.management")

        def call_command(*_args, stdout, **_kwargs):
            stdout.write(json.dumps({"applied": 0, "appended_corrections": 0, "db_write_performed": False, "status": "no_op"}))

        fake_django_management.call_command = call_command
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            action = {
                "action_id": "a1",
                "kind": "role_date_reconciliation",
                "resolved_path": str(Path(directory) / "plan.json"),
                "actor_id": "reviewer",
                "reason": "replay",
            }
            with patch.dict(sys.modules, {
                "django.core": fake_django_core,
                "django.core.management": fake_django_management,
            }):
                result = pipeline._execute_action(action, alias="knowledge", corpus_id="corpus", tenant_key="public")
        self.assertEqual(result["status"], "no_op")
        self.assertFalse(result["database_write_performed"])

    def test_replaying_applied_action_calls_child_once_and_preserves_terminal_entry(self):
        action = {
            "action_id": "a1",
            "kind": "role_date_reconciliation",
            "company_tickers": ["AAA"],
            "pre_workflow_state_fingerprints": {"AAA": "live"},
            "post_workflow_state_fingerprints": {"AAA": "live"},
        }
        current_states = {"AAA": {"workflow_state_fingerprint": "live"}}
        child = Mock(return_value={
            "action_id": "a1",
            "kind": "role_date_reconciliation",
            "status": "applied",
            "database_write_performed": True,
        })
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            journal_path = Path(directory) / "journal.json"
            journal = pipeline._journal_for(journal_path, corpus_id="corpus", tenant_key="public")
            with patch.object(pipeline, "_execute_action", child), patch.object(
                pipeline, "_local_db_guard", return_value=None
            ):
                first = pipeline.execute_reviewed_actions(
                    {"actions": [action]},
                    alias="knowledge",
                    corpus_id="corpus",
                    tenant_key="public",
                    journal=journal,
                    journal_path=journal_path,
                    current_states=current_states,
                )
                pipeline._action_post_state_fingerprints(journal, journal_path, [
                    {"ticker": "AAA", "workflow_state_fingerprint": "live"},
                ])
                second = pipeline.execute_reviewed_actions(
                    {"actions": [action]},
                    alias="knowledge",
                    corpus_id="corpus",
                    tenant_key="public",
                    journal=journal,
                    journal_path=journal_path,
                    current_states=current_states,
                )

            self.assertEqual(first[0]["status"], "applied")
            self.assertEqual(second[0]["status"], "skipped_unchanged_live_state")
            self.assertEqual(child.call_count, 1)
            self.assertEqual(journal["actions"]["a1"]["status"], "applied")
            self.assertEqual(journal["actions"]["a1"]["result"]["status"], "applied")

    def test_activation_result_drift_raises_inside_transaction_before_commit(self):
        class QuerySet:
            def __init__(self, rows=()):
                self.rows = list(rows)

            def using(self, _alias):
                return self

            def filter(self, **_kwargs):
                return self

            def select_for_update(self):
                return self

            def order_by(self, *_fields):
                return self

            def __iter__(self):
                return iter(self.rows)

        class Atomic:
            def __init__(self):
                self.exit_args = None

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                self.exit_args = (exc_type, exc_value)
                return False

        class Cursor:
            def __init__(self, statements):
                self.statements = statements

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def execute(self, statement):
                self.statements.append(statement)

            def fetchone(self):
                return ("off",)

        class Connection:
            in_atomic_block = False

            def __init__(self):
                self.statements = []

            def cursor(self):
                return Cursor(self.statements)

        atomic = Atomic()
        fake_transaction = types.SimpleNamespace(atomic=lambda **_kwargs: atomic)
        fake_db = types.ModuleType("django.db")
        fake_db.transaction = fake_transaction
        connection = Connection()
        fake_db.connections = {"knowledge": connection}

        candidate = SimpleNamespace(
            id="candidate-1",
            source_version_id="version-1",
            subject_id="subject-1",
            object_id="object-1",
            reporting_period_end="2024-12-31",
            predicate="board_member",
        )
        fake_models = types.ModuleType("ai_knowledge.models")
        fake_models.AcceptanceStatus = SimpleNamespace(ACCEPTED="accepted")
        fake_models.GraphCompletenessStatus = SimpleNamespace(COMPLETE="complete")
        fake_models.GraphReviewStatus = SimpleNamespace(ACCEPTED="accepted")
        fake_models.KnowledgeRelationCandidate = SimpleNamespace(objects=QuerySet([candidate]))
        fake_models.KnowledgeDocumentVersion = SimpleNamespace(
            Lifecycle=SimpleNamespace(PUBLISHED="published"),
            objects=QuerySet(),
        )
        fake_models.KnowledgeEntity = SimpleNamespace(objects=QuerySet())
        fake_models.KnowledgeRelationSetCoverage = SimpleNamespace(objects=QuerySet())

        class Preview:
            candidate_ids = ["candidate-1"]
            coverage_ids = ["coverage-1"]
            manifest = {
                "selection": {
                    "candidate_ids": ["candidate-1"],
                    "coverage_ids": ["coverage-1"],
                    "tickers": ["AAA"],
                    "source_snapshot": {"source": "exact"},
                }
            }
            manifest_sha256 = "preview-manifest"

        class DriftedActivation(Preview):
            candidate_ids = ["candidate-2"]

        calls = []

        def build_graph_release(**kwargs):
            calls.append(bool(kwargs.get("activate")))
            return Preview() if not kwargs.get("activate") else DriftedActivation()

        fake_graph = types.ModuleType("ai_knowledge.application.graph_release")
        fake_graph.build_graph_release = build_graph_release
        with patch.dict(sys.modules, {
            "django.db": fake_db,
            "ai_knowledge.models": fake_models,
            "ai_knowledge.application.graph_release": fake_graph,
        }):
            with self.assertRaisesRegex(pipeline.PipelineError, "activated release selection differs"):
                pipeline.activate_verified_release(
                    alias="knowledge",
                    release_id="release-1",
                    tenant_key="public",
                    corpus_id="corpus",
                    tickers=["AAA"],
                    expected_preview=Preview(),
                    replace_active=False,
                )

        self.assertEqual(calls, [False, True])
        self.assertEqual(connection.statements, [])
        self.assertIsNotNone(atomic.exit_args)
        self.assertIs(atomic.exit_args[0], pipeline.PipelineError)

    def test_publish_selection_mismatch_returns_failure_and_never_activates(self):
        calls: list[bool] = []

        class Preview:
            manifest = {
                "selection": {
                    "candidate_ids": ["candidate-1"],
                    "coverage_ids": ["coverage-1"],
                    "tickers": ["AAA"],
                    "source_snapshot": {"source": "exact"},
                }
            }
            manifest_sha256 = "preview-manifest"
            candidate_ids = ["candidate-1"]
            coverage_ids = ["coverage-1"]

        def build_graph_release(**kwargs):
            calls.append(bool(kwargs.get("activate")))
            return Preview()

        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            root = Path(directory)
            proposal_dir = root / "proposal-input"
            proposal_dir.mkdir()
            output_dir = root / "publish-preview"
            with _fake_main_modules(
                readiness=_readiness(eligible_first=True),
                queue=_queue(),
                graph_release=build_graph_release,
            ):
                with patch.object(
                    pipeline,
                    "load_reviewed_manifest",
                    return_value={
                        "publish": {
                            "approved": True,
                            "release_id": "release-1",
                            "selection": {"selection_fingerprint": "sha256:wrong"},
                        },
                        "actions": [],
                    },
                ):
                    result = pipeline.main([
                        "--corpus-id", "corpus",
                        "--proposal-dir", str(proposal_dir),
                        "--output-dir", str(output_dir),
                        "--publish",
                        "--confirm-publish",
                        "--reviewed-manifest", str(root / "manifest.json"),
                    ])

            self.assertEqual(result, 1)
            self.assertEqual(calls, [False])
            report = json.loads((output_dir / "pipeline.json").read_text(encoding="utf-8"))
            self.assertEqual(report["mutation"]["release_preview"]["status"], "failed")
            self.assertTrue(report["mutation"]["release_preview"]["activation_deferred"])
            self.assertFalse(report["mutation"]["release_activation_performed"])

    def test_output_collision_is_refused_without_overwrite(self):
        payload = pipeline.build_pipeline_payload(
            readiness=_readiness(),
            queue=_queue(),
            mode="dry_run",
        )
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            output_dir = Path(directory)
            existing = output_dir / "pipeline.json"
            existing.write_text("sentinel\n", encoding="utf-8")
            with self.assertRaisesRegex(pipeline.PipelineError, "refusing to overwrite pipeline output"):
                pipeline._write_outputs(output_dir, payload)
            self.assertEqual(existing.read_text(encoding="utf-8"), "sentinel\n")


if __name__ == "__main__":
    unittest.main()
