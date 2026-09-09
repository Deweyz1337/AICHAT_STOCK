"""Focused, DB-free tests for the all-company R3 orchestration boundary."""

from __future__ import annotations

import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import orchestrate_r3_all_company as pipeline  # noqa: E402

from orchestrate_r3_all_company import (  # noqa: E402
    EXPECTED_TICKER_COUNT,
    MANIFEST_SCHEMA,
    PipelineError,
    STATUS_ALREADY_PUBLISHED,
    STATUS_ELIGIBLE_UNPUBLISHED,
    STATUS_SOURCE_CONFLICT,
    STATUS_SOURCE_MISSING,
    STATUS_WORKFLOW_PENDING,
    STATUS_RECONCILIATION,
    _checkpoint,
    _journal_for,
    action_can_resume,
    validate_action_preconditions,
    action_fingerprint,
    build_company_states,
    build_pipeline_payload,
    execute_reviewed_actions,
    load_reviewed_manifest,
    sha256_json,
    source_rule_fingerprint,
    verify_action_postconditions,
    load_journal,
)


def company(ticker: str = "AAA", *, blockers=(), readiness=None, eligible=False, active=0):
    return {
        "ticker": ticker,
        "source_versions": [{
            "version_id": "sha256:" + "a" * 64,
            "source_sha256": "a" * 64,
            "content_sha256": "b" * 64,
            "parser_version": "parser/v1",
            "normalizer_version": "normalizer/v1",
            "chunker_version": "chunker/v1",
        }],
        "blocker_codes": list(blockers),
        "source_blockers": [],
        "identity": {"identity_blockers": []},
        "readiness": readiness or {
            "all_company_ready": False,
            "all_source_versions_ready": False,
            "has_some_eligible_relations": False,
            "active_release_relation_count": active,
            "has_some_eligible_relations": eligible,
            "graph_eligible": 3 if eligible else 0,
        },
    }


def readiness(companies):
    return {"schema": "readiness/v1", "corpus_id": "corpus", "tenant_key": "public", "companies": companies}


def queue_for(*cases):
    return {"schema": "queue/v1", "policy_version": "queue/v1", "cases": list(cases)}


class OrchestratorRulesTests(unittest.TestCase):
    def test_pending_review_is_not_source_missing(self):
        rows = [company("AAA", blockers=("rights_not_reviewed", "temporal_not_reviewed"))] + [company(f"X{i:03d}") for i in range(EXPECTED_TICKER_COUNT - 1)]
        state = build_company_states(
            readiness(rows),
            queue_for(),
        )[0]
        self.assertEqual(state["status"], STATUS_WORKFLOW_PENDING)
        self.assertEqual(state["evidence_blocker_codes"], [])
        self.assertIn("rights_not_reviewed", state["pending_review_codes"])

    def test_identity_conflict_beats_pending_workflow(self):
        rows = [company("AAA", blockers=("identity_warning:inconsistent_tax_code", "review_required"))] + [company(f"X{i:03d}") for i in range(EXPECTED_TICKER_COUNT - 1)]
        state = build_company_states(
            readiness(rows),
            queue_for(),
        )[0]
        self.assertEqual(state["status"], STATUS_SOURCE_CONFLICT)
        self.assertIn("review_required", state["pending_review_codes"])

    def test_missing_source_and_ready_publication_states_are_distinct(self):
        missing = company("AAA", blockers=("no_candidates",))
        ready_unpublished = company("AAB", readiness={
            "all_company_ready": True, "all_source_versions_ready": True,
            "has_some_eligible_relations": True, "active_release_relation_count": 0,
        })
        ready_published = company("AAC", readiness={
            "all_company_ready": True, "all_source_versions_ready": True,
            "has_some_eligible_relations": True, "active_release_relation_count": 2,
        })
        states = build_company_states(
            readiness([missing, ready_unpublished, ready_published] + [company(f"X{i:03d}") for i in range(EXPECTED_TICKER_COUNT - 3)]),
            queue_for(),
        )
        by_ticker = {item["ticker"]: item["status"] for item in states}
        self.assertEqual(by_ticker["AAA"], STATUS_RECONCILIATION)
        self.assertEqual(by_ticker["AAB"], STATUS_ELIGIBLE_UNPUBLISHED)
        self.assertEqual(by_ticker["AAC"], STATUS_ALREADY_PUBLISHED)

    def test_inventory_requires_all_401_unique_companies(self):
        with self.assertRaisesRegex(PipelineError, "expected 401"):
            build_company_states(readiness([company("AAA")]), queue_for())
        rows = [company(f"X{i:03d}") for i in range(EXPECTED_TICKER_COUNT)]
        rows[-1] = company("X000")
        with self.assertRaisesRegex(PipelineError, "unique"):
            build_company_states(readiness(rows), queue_for())

    def test_failure_isolated_to_one_company(self):
        rows = [company(f"X{i:03d}") for i in range(EXPECTED_TICKER_COUNT)]
        rows[10] = {"ticker": "BAD", "readiness": "malformed"}
        states = build_company_states(readiness(rows), queue_for())
        self.assertEqual(len(states), EXPECTED_TICKER_COUNT)
        by_ticker = {item["ticker"]: item for item in states}
        self.assertEqual(by_ticker["BAD"]["status"], "failed")
        self.assertEqual(by_ticker["X009"]["status"], STATUS_WORKFLOW_PENDING)

    def test_source_rule_fingerprint_ignores_run_paths_and_mutable_state(self):
        base = company()
        case = {
            "case_key": "version|HAS_EXECUTIVE|2025-12-31",
            "policy_version": "queue/v1",
            "source_snapshot": {
                "source_version_id": "sha256:" + "a" * 64,
                "content_sha256": "b" * 64,
                "proposal_files": [{"path": "run-one/x.json", "sha256": "c" * 64}],
                "lifecycle": "published", "is_active": True, "answer_acceptance": "accepted",
            },
            "candidate_snapshot": [{"candidate_id": "1", "review_status": "pending", "graph_eligible": False, "raw_line": "| A | CEO |"}],
        }
        changed_path = json.loads(json.dumps(case).replace("run-one", "run-two"))
        changed_state = json.loads(json.dumps(case).replace('"pending"', '"accepted"').replace('false', 'true'))
        self.assertEqual(source_rule_fingerprint(base, [case]), source_rule_fingerprint(base, [changed_path]))
        self.assertEqual(source_rule_fingerprint(base, [case]), source_rule_fingerprint(base, [changed_state]))
        changed_source = json.loads(json.dumps(case).replace("b" * 64, "d" * 64))
        self.assertNotEqual(source_rule_fingerprint(base, [case]), source_rule_fingerprint(base, [changed_source]))

    def test_resume_skips_only_matching_source_rule_fingerprint(self):
        rows = [company(f"X{i:03d}") for i in range(EXPECTED_TICKER_COUNT)]
        prior = {"companies": [{"ticker": "X000", "source_rule_fingerprint": source_rule_fingerprint(rows[0], [])}]}
        states = build_company_states(readiness(rows), queue_for(), prior)
        self.assertTrue(states[0]["resume"]["skipped_unchanged_source_rule"])
        self.assertFalse(states[1]["resume"]["skipped_unchanged_source_rule"])

    def test_pipeline_never_reports_all_401_ready_from_proposals(self):
        rows = [company(f"X{i:03d}") for i in range(EXPECTED_TICKER_COUNT)]
        payload = build_pipeline_payload(readiness=readiness(rows), queue=queue_for(), mode="dry_run")
        self.assertFalse(payload["summary"]["all_401_ready"])
        self.assertEqual(payload["summary"]["automatic_approvals"], 0)
        self.assertFalse(payload["inputs"]["proposal_inputs_are_approval"])

    def test_publication_axis_survives_incomplete_company_axis(self):
        rows = [company(f"X{i:03d}") for i in range(EXPECTED_TICKER_COUNT)]
        rows[0] = company("FPT", blockers=("identity_warning",), eligible=True, active=21)
        rows[1] = company("DXS", blockers=("review_required",), eligible=True)
        payload = build_pipeline_payload(readiness=readiness(rows), queue=queue_for())
        by_ticker = {state["ticker"]: state for state in payload["companies"]}
        self.assertEqual(by_ticker["FPT"]["status"], STATUS_SOURCE_CONFLICT)
        self.assertEqual(payload["summary"]["candidate_already_published_ticker_count"], 1)
        self.assertEqual(payload["summary"]["candidate_eligible_unpublished_count"], 1)
        self.assertEqual(payload["summary"]["publishable_ticker_count"], 2)
        self.assertEqual(payload["summary"]["all_company_ready_count"], 0)

    def test_no_candidates_is_reconciliation_not_missing_source(self):
        rows = [company("AAA", blockers=("no_candidates",))] + [company(f"X{i:03d}") for i in range(EXPECTED_TICKER_COUNT - 1)]
        state = build_company_states(readiness(rows), queue_for())[0]
        self.assertEqual(state["status"], STATUS_RECONCILIATION)
        self.assertEqual(state["evidence_blocker_codes"], [])

    def test_action_resume_requires_same_fingerprint_and_live_post_state(self):
        action = {"action_id": "a1", "kind": "role_date_reconciliation", "company_tickers": ["AAA"], "sha256": "a" * 64}
        journal = {"actions": {"a1": {"status": "applied", "action_fingerprint": action_fingerprint(action), "post_workflow_state_fingerprints": {"AAA": "state-1"}}}}
        self.assertTrue(action_can_resume(action, journal, {"AAA": {"workflow_state_fingerprint": "state-1"}}))
        self.assertFalse(action_can_resume(action, journal, {"AAA": {"workflow_state_fingerprint": "state-2"}}))
        self.assertFalse(action_can_resume({**action, "sha256": "b" * 64}, journal, {"AAA": {"workflow_state_fingerprint": "state-1"}}))

    def test_reviewed_action_requires_exact_pre_post_scope_and_no_overlap(self):
        base = {"action_id": "a1", "kind": "role_date_reconciliation", "company_tickers": ["AAA"],
                "pre_workflow_state_fingerprints": {"AAA": "before"},
                "post_workflow_state_fingerprints": {"AAA": "after"}}
        validate_action_preconditions({"actions": [base]}, {"AAA": {"workflow_state_fingerprint": "before"}})
        with self.assertRaisesRegex(PipelineError, "pre-state"):
            validate_action_preconditions({"actions": [{**base, "pre_workflow_state_fingerprints": {"AAA": "wrong"}}]}, {"AAA": {"workflow_state_fingerprint": "before"}})
        with self.assertRaisesRegex(PipelineError, "overlapping"):
            validate_action_preconditions({"actions": [base, {**base, "action_id": "a2"}]}, {"AAA": {"workflow_state_fingerprint": "before"}})

    def test_checkpoint_is_durable_and_stage_specific(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            path = Path(directory) / "journal.json"
            journal = _journal_for(path, corpus_id="corpus", tenant_key="public")
            _checkpoint(journal, path, "classification", status="completed", fingerprint=sha256_json({"x": 1}))
            _checkpoint(journal, path, "action:a1", status="running", fingerprint=sha256_json({"a": 1}))
            stored = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(stored["stages"]["classification"]["status"], "completed")
            self.assertEqual(stored["actions"]["a1"]["status"], "running")
            self.assertEqual(stored["actions"]["a1"]["action_fingerprint"], stored["actions"]["a1"]["fingerprint"])
            self.assertEqual(load_journal(path)["schema"], "ai-knowledge-r3-all-company-pipeline-journal/v1")

    def test_approved_post_state_mismatch_marks_action_failed(self):
        action = {"action_id": "a1", "kind": "role_date_reconciliation", "company_tickers": ["AAA"],
                  "post_workflow_state_fingerprints": {"AAA": "approved-post"}}
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            path = Path(directory) / "journal.json"
            journal = _journal_for(path, corpus_id="corpus", tenant_key="public")
            _checkpoint(journal, path, "action:a1", status="applied", fingerprint=action_fingerprint(action), company_tickers=["AAA"])
            results = [{"action_id": "a1", "status": "applied", "database_write_performed": True}]
            failures = verify_action_postconditions(
                {"actions": [action]}, results, journal, path,
                [{"ticker": "AAA", "workflow_state_fingerprint": "actual-post"}],
            )
            self.assertEqual(failures, ["a1"])
            self.assertEqual(results[0]["status"], "failed")
            self.assertEqual(load_journal(path)["actions"]["a1"]["status"], "failed")

    def test_action_journal_replay_preserves_terminal_entry_across_two_replays(self):
        action = {"action_id": "a1", "kind": "role_date_reconciliation", "company_tickers": ["AAA"],
                  "pre_workflow_state_fingerprints": {"AAA": "before"},
                  "post_workflow_state_fingerprints": {"AAA": "after"},
                  "reason": "reviewed"}
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            path = Path(directory) / "journal.json"
            journal = _journal_for(path, corpus_id="corpus", tenant_key="public")
            calls = []
            with patch.object(pipeline, "_local_db_guard", return_value=None), patch("orchestrate_r3_all_company._execute_action", side_effect=lambda *args, **kwargs: calls.append(1) or {"action_id": "a1", "status": "applied", "database_write_performed": True}):
                first = execute_reviewed_actions({"actions": [action]}, alias="knowledge", corpus_id="corpus", tenant_key="public", journal=journal, journal_path=path, current_states={"AAA": {"workflow_state_fingerprint": "before"}})
            verify_action_postconditions({"actions": [action]}, first, journal, path, [{"ticker": "AAA", "workflow_state_fingerprint": "after"}])
            journal = load_journal(path)
            with patch.object(pipeline, "_local_db_guard", return_value=None), patch("orchestrate_r3_all_company._execute_action", side_effect=AssertionError("replay executed child")):
                second = execute_reviewed_actions({"actions": [action]}, alias="knowledge", corpus_id="corpus", tenant_key="public", journal=journal, journal_path=path, current_states={"AAA": {"workflow_state_fingerprint": "after"}})
                journal = load_journal(path)
                third = execute_reviewed_actions({"actions": [action]}, alias="knowledge", corpus_id="corpus", tenant_key="public", journal=journal, journal_path=path, current_states={"AAA": {"workflow_state_fingerprint": "after"}})
            self.assertEqual(len(calls), 1)
            self.assertEqual(second[0]["status"], "skipped_unchanged_live_state")
            self.assertEqual(third[0]["status"], "skipped_unchanged_live_state")
            self.assertEqual(load_journal(path)["actions"]["a1"]["status"], "applied")

    def test_manifest_rejects_unreviewed_or_hash_changed_action(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            root = Path(directory)
            plan = root / "plan.json"
            plan.write_text(json.dumps({"schema": "ai-knowledge-graph-review-plan/v1"}), encoding="utf-8")
            manifest = root / "manifest.json"
            payload = {
                "schema": MANIFEST_SCHEMA, "corpus_id": "corpus", "tenant_key": "public",
                "reviewer_id": "sol", "approval_id": "approval-1",
                "actions": [{"action_id": "a1", "kind": "graph_review_plan", "company_tickers": ["AAA"],
                             "path": str(plan), "sha256": "bad", "artifact_dir": str(root), "artifact_dir_sha256": "bad",
                             "reviewed": True, "approved": True}],
            }
            manifest.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(PipelineError, "hash mismatch"):
                load_reviewed_manifest(manifest, corpus_id="corpus", tenant_key="public")

    def test_no_bai_or_external_service_imports(self):
        source = (ROOT / "scripts" / "orchestrate_r3_all_company.py").read_text(encoding="utf-8").casefold()
        self.assertNotIn("openai", source)
        self.assertNotIn("requests", source)
        self.assertNotIn("http://", source)
        self.assertNotIn("https://", source)


if __name__ == "__main__":
    unittest.main()
