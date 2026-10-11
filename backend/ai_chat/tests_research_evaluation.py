"""Pure tests for the offline R4 evaluator and temporary checkpoint guard."""
from __future__ import annotations

import hashlib
import importlib.util
from contextlib import contextmanager
from io import StringIO
import json
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from contextlib import redirect_stderr, redirect_stdout

from ai_chat.application.research.evaluation import (
    EvaluationInputError,
    GOLD_CASE_SCHEMA,
    GOLD_SET_SCHEMA,
    RECORDED_CASE_SCHEMA,
    RECORDED_SET_SCHEMA,
    evaluate_recorded,
    evaluate_recorded_set,
    load_json_strict,
)


ROOT = Path(__file__).resolve().parents[2]


@contextmanager
def _private_workspace_directory():
    root_resolved = ROOT.resolve(strict=False)
    root_info = ROOT.lstat()
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    if (stat.S_ISLNK(root_info.st_mode)
            or getattr(root_info, "st_file_attributes", 0) & reparse_flag
            or not stat.S_ISDIR(root_info.st_mode)):
        raise RuntimeError("repository temp root is not a real directory")

    with tempfile.TemporaryDirectory(dir=ROOT) as temporary:
        path = Path(temporary)
        path_resolved = path.resolve(strict=False)
        if path_resolved.parent != root_resolved:
            raise RuntimeError("temporary test directory escaped the repository root")
        info = path.lstat()
        if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & reparse_flag
                or not stat.S_ISDIR(info.st_mode)):
            raise RuntimeError("temporary test directory is not a real repository child")
        yield path


CHECKPOINT_SCRIPT = ROOT / "scripts" / "check_r4_foundation_checkpoint.py"
spec = importlib.util.spec_from_file_location("r4_foundation_checkpoint_for_test", CHECKPOINT_SCRIPT)
checkpoint = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(checkpoint)
EVALUATOR_SCRIPT = ROOT / "scripts" / "evaluate_r4_recorded.py"
cli_spec = importlib.util.spec_from_file_location("evaluate_r4_recorded_for_test", EVALUATOR_SCRIPT)
evaluator_cli = importlib.util.module_from_spec(cli_spec)
assert cli_spec and cli_spec.loader
cli_spec.loader.exec_module(evaluator_cli)


def _sha(char: str) -> str:
    return char * 64


def _gold(case_id="ssi-ready", *, state="ready", objective="dividends_paid", claims=None, missing=None,
          classification="diagnostic_exposed"):
    if claims is None:
        claims = [{
            "value": "-2075375509000.000000000000",
            "unit": "VND",
            "allowed_evidence": [
                {"evidence_id": "r4-value", "locator": "cell=x|page=20", "source_hash": _sha("a")},
                {"evidence_id": "r4-excerpt", "locator": "cell=x|page=20", "source_hash": _sha("a")},
            ],
        }]
    if missing is None:
        missing = []
    semantics = {
        "dividends_paid": "cash_dividends_and_profit_paid_to_owners",
        "repayments_of_borrowings": "loan_principal_repayments",
        "margin_lending": "carrying_amount",
        "net_revenue": "definition_unresolved",
        "total_assets": "closing_total_assets",
    }[objective]
    return {
        "schema_version": GOLD_CASE_SCHEMA,
        "case_id": case_id,
        "provenance": {
            "classification": classification,
            "label_basis": "accepted_receipt",
            "exposure": "already_exposed",
            "preparation_id": "prep-1",
            "preparation_content_hash": _sha("b"),
            "request_hash": _sha("c"),
            "source_policy_hash": _sha("d"),
            "preparation_expires_at": "2026-10-09T09:37:22.062759Z",
            "receipt_path": "output/r4_surrounding_20261008/real_sources_acceptance.json#case",
            "receipt_sha256": _sha("e"),
        },
        "context": {
            "objective_id": objective,
            "entity_id": "SSI",
            "period_start": "2025-01-01",
            "period_end": "2025-12-31",
            "period_kind": "year",
            "as_of": "2026-10-08",
            "scope": "consolidated",
            "unit": "VND",
            "metric_semantics": semantics,
        },
        "expected": {
            "state": state,
            "required_missing_obligations": missing,
            "claims": claims,
        },
    }


def _recorded(gold):
    context = dict(gold["context"])
    claims = []
    for expected in gold["expected"]["claims"]:
        claims.append({
            "objective_id": context["objective_id"],
            "entity_id": context["entity_id"],
            "period_start": context["period_start"],
            "period_end": context["period_end"],
            "period_kind": context["period_kind"],
            "scope": context["scope"],
            "unit": expected["unit"],
            "value": expected["value"],
            "citations": [dict(ref) for ref in expected["allowed_evidence"]],
        })
    return {
        "schema_version": RECORDED_CASE_SCHEMA,
        "case_id": gold["case_id"],
        "preparation_id": gold["provenance"]["preparation_id"],
        "preparation_content_hash": gold["provenance"]["preparation_content_hash"],
        "context": context,
        "state": gold["expected"]["state"],
        "required_missing_obligations": list(gold["expected"]["required_missing_obligations"]),
        "claims": claims,
    }


class RecordedEvaluationTests(unittest.TestCase):
    def test_exact_structured_match_is_not_a_model_quality_pass(self):
        gold = _gold()
        result = evaluate_recorded(gold, _recorded(gold))
        self.assertEqual(result["comparison_status"], "MATCH")
        self.assertEqual(result["provenance_classification"], "diagnostic_exposed")
        self.assertEqual(result["provenance_assurance"], "self_declared_unverified")
        self.assertEqual(result["model_quality"], "NOT_RUN")
        self.assertEqual(result["independent_holdout_acceptance"], "NOT_RUN")
        self.assertEqual(result["rights_current"], "NOT_RUN")
        self.assertTrue(all(value == "NOT_RUN" for value in result["unsupported_features"].values()))

    def test_empty_case_compares_exact_gaps_without_inventing_a_claim(self):
        roots = ["metric:SSI:net_revenue", "excerpt:SSI:net_revenue"]
        gold = _gold("ssi-empty", state="empty", objective="net_revenue", claims=[], missing=roots)
        result = evaluate_recorded(gold, _recorded(gold))
        self.assertEqual(result["comparison_status"], "MATCH")
        self.assertEqual(result["comparison_metrics"]["required_missing_obligations"], "MATCH")
        self.assertEqual(result["model_quality"], "NOT_RUN")

    def test_value_unit_and_citation_errors_are_reported(self):
        gold = _gold()
        recorded = _recorded(gold)
        recorded["claims"][0]["value"] = "1"
        recorded["claims"][0]["unit"] = "USD"
        recorded["claims"][0]["citations"] = [{
            "evidence_id": "r4-value", "locator": "wrong-page", "source_hash": _sha("a"),
        }]
        result = evaluate_recorded(gold, recorded)
        self.assertEqual(result["comparison_status"], "MISMATCH")
        self.assertEqual(result["comparison_metrics"]["claim_values"], "MISMATCH")
        self.assertEqual(result["comparison_metrics"]["claim_units"], "MISMATCH")
        self.assertEqual(result["comparison_metrics"]["citations"], "MISMATCH")
        self.assertIn("CLAIM_VALUE_MISMATCH", result["diagnostics"])
        self.assertIn("CLAIM_UNIT_MISMATCH", result["diagnostics"])
        self.assertIn("CLAIM_CITATION_NOT_ALLOWED", result["diagnostics"])

    def test_uncited_claim_is_distinguished_from_wrong_citation(self):
        gold = _gold()
        recorded = _recorded(gold)
        recorded["claims"][0]["citations"] = []
        result = evaluate_recorded(gold, recorded)
        self.assertIn("CLAIM_HAS_NO_SOURCE", result["diagnostics"])
        self.assertEqual(result["comparison_metrics"]["citations"], "MISMATCH")

    def test_duplicate_axis_claim_is_reported_as_extra_claim(self):
        gold = _gold()
        recorded = _recorded(gold)
        recorded["claims"].append(dict(recorded["claims"][0]))
        result = evaluate_recorded(gold, recorded)
        self.assertEqual(result["comparison_status"], "MISMATCH")
        self.assertIn("EXTRA_CLAIM", result["diagnostics"])
        self.assertEqual(result["comparison_metrics"]["claim_count"], "MISMATCH")

    def test_wrong_context_and_claim_axes_are_detected(self):
        gold = _gold()
        recorded = _recorded(gold)
        recorded["claims"][0]["period_start"] = "2024-01-01"
        recorded["claims"][0]["period_end"] = "2024-12-31"
        result = evaluate_recorded(gold, recorded)
        self.assertEqual(result["comparison_status"], "MISMATCH")
        self.assertIn("EXTRA_OR_WRONG_AXIS_CLAIM", result["diagnostics"])
        self.assertIn("CLAIM_OMITTED", result["diagnostics"])
        recorded = _recorded(gold)
        recorded["context"]["as_of"] = "2026-10-07"
        result = evaluate_recorded(gold, recorded)
        self.assertIn("CASE_CONTEXT_MISMATCH", result["diagnostics"])

    def test_missing_and_extra_result_cases_are_comparison_mismatches(self):
        gold = _gold()
        gold_set = {"schema_version": GOLD_SET_SCHEMA, "dataset_id": "diag", "cases": [gold]}
        recorded_set = {"schema_version": RECORDED_SET_SCHEMA, "results": []}
        result = evaluate_recorded_set(gold_set, recorded_set)
        self.assertEqual(result["comparison_status"], "MISMATCH")
        self.assertEqual(result["case_results"][0]["diagnostics"], ["RECORDED_CASE_OMITTED"])
        recorded_set["results"] = [_recorded(gold), {**_recorded(gold), "case_id": "extra"}]
        result = evaluate_recorded_set(gold_set, recorded_set)
        self.assertIn("RECORDED_CASE_EXTRA:extra", result["diagnostics"])

    def test_self_declared_holdout_never_turns_quality_on(self):
        gold = _gold(classification="independent_holdout_self_declared")
        result = evaluate_recorded(gold, _recorded(gold))
        self.assertEqual(result["comparison_status"], "MATCH")
        self.assertEqual(result["model_quality"], "NOT_RUN")
        self.assertEqual(result["independent_holdout_acceptance"], "NOT_RUN")
        self.assertEqual(result["provenance_assurance"], "self_declared_unverified")

    def test_unknown_fields_and_inconsistent_gold_fail_as_malformed(self):
        gold = _gold()
        gold["unexpected"] = True
        with self.assertRaises(EvaluationInputError):
            evaluate_recorded(gold, _recorded(_gold()))
        gold = _gold(state="ready", claims=[], missing=[])
        with self.assertRaises(EvaluationInputError):
            evaluate_recorded(gold, _recorded(gold))

    def test_gold_axes_obligations_and_semantics_are_internally_consistent(self):
        malformed = _gold()
        malformed["context"]["period_kind"] = "instant"
        malformed["context"]["period_start"] = "2025-12-31"
        malformed["context"]["period_end"] = "2025-12-31"
        with self.assertRaises(EvaluationInputError):
            evaluate_recorded(malformed, _recorded(_gold()))

        malformed = _gold()
        malformed["context"]["as_of"] = "2025-12-30"
        with self.assertRaises(EvaluationInputError):
            evaluate_recorded(malformed, _recorded(_gold()))

        malformed = _gold("ssi-empty", state="empty", objective="net_revenue", claims=[],
                          missing=["metric:SSI:total_assets", "excerpt:SSI:total_assets"])
        with self.assertRaises(EvaluationInputError):
            evaluate_recorded(malformed, _recorded(malformed))

        malformed = _gold("ssi-partial", state="partial", objective="net_revenue", claims=[],
                          missing=["metric:SSI:net_revenue", "excerpt:SSI:net_revenue"])
        with self.assertRaises(EvaluationInputError):
            evaluate_recorded(malformed, _recorded(malformed))

        malformed = _gold(state="ready", objective="net_revenue", missing=[])
        with self.assertRaises(EvaluationInputError):
            evaluate_recorded(malformed, _recorded(malformed))

    def test_gold_instant_objective_requires_december_close_and_partial_metric_gap_has_no_scalar(self):
        gold = _gold("ssi-margin", objective="margin_lending")
        gold["context"].update({"period_start": "2025-06-30", "period_end": "2025-06-30",
                                "period_kind": "instant"})
        with self.assertRaises(EvaluationInputError):
            evaluate_recorded(gold, _recorded(gold))

        partial = _gold("ssi-partial", state="partial", objective="dividends_paid",
                        missing=["metric:SSI:dividends_paid"])
        with self.assertRaises(EvaluationInputError):
            evaluate_recorded(partial, _recorded(partial))

        partial = _gold("ssi-partial-no-scalar", state="partial", objective="dividends_paid",
                        claims=[], missing=["metric:SSI:dividends_paid"])
        self.assertEqual(evaluate_recorded(partial, _recorded(partial))["comparison_status"], "MATCH")

        partial = _gold("ssi-partial-excerpt-only", state="partial", objective="dividends_paid",
                        claims=[], missing=["excerpt:SSI:dividends_paid"])
        self.assertEqual(evaluate_recorded(partial, _recorded(partial))["comparison_status"], "MATCH")

    def test_recorded_wrong_axes_remain_comparison_mismatches(self):
        gold = _gold()
        recorded = _recorded(gold)
        recorded["context"]["period_start"] = "2024-01-01"
        recorded["context"]["period_end"] = "2024-12-31"
        result = evaluate_recorded(gold, recorded)
        self.assertEqual(result["comparison_status"], "MISMATCH")
        self.assertIn("CASE_CONTEXT_MISMATCH", result["diagnostics"])

    def test_cli_exit_codes_and_bounded_input(self):
        gold = _gold()
        recorded = _recorded(gold)
        gold_set = {"schema_version": GOLD_SET_SCHEMA, "dataset_id": "diag", "cases": [gold]}
        recorded_set = {"schema_version": RECORDED_SET_SCHEMA, "results": [recorded]}
        with _private_workspace_directory() as temp:
            base = Path(temp)
            gold_path = base / "gold.json"
            recorded_path = base / "recorded.json"
            gold_path.write_text(json.dumps(gold_set), encoding="utf-8")
            recorded_path.write_text(json.dumps(recorded_set), encoding="utf-8")
            output, errors = StringIO(), StringIO()
            with redirect_stdout(output), redirect_stderr(errors):
                self.assertEqual(evaluator_cli.main(["--gold", str(gold_path), "--recorded", str(recorded_path)]), 0)
            recorded_set["results"][0]["claims"][0]["value"] = "1"
            recorded_path.write_text(json.dumps(recorded_set), encoding="utf-8")
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                self.assertEqual(evaluator_cli.main(["--gold", str(gold_path), "--recorded", str(recorded_path)]), 2)
            recorded_path.write_text("{" * 4000, encoding="utf-8")
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                self.assertEqual(evaluator_cli.main(["--gold", str(gold_path), "--recorded", str(recorded_path)]), 3)
            recorded_path.write_bytes(b" " * (4 * 1024 * 1024 + 1))
            with self.assertRaises(EvaluationInputError):
                load_json_strict(recorded_path)

    def test_strict_json_rejects_duplicate_keys_and_bad_constants(self):
        with _private_workspace_directory() as temp:
            path = Path(temp) / "input.json"
            path.write_text('{"a":1,"a":2}', encoding="utf-8")
            with self.assertRaises(EvaluationInputError):
                load_json_strict(path)
            path.write_text('{"a":NaN}', encoding="utf-8")
            with self.assertRaises(EvaluationInputError):
                load_json_strict(path)


class FoundationCheckpointTests(unittest.TestCase):
    def _temporary_checkpoint(self, root):
        (root / "backend").mkdir(parents=True)
        (root / "output" / "foundation").mkdir(parents=True)
        owned = root / "backend" / "owned.py"
        owned.write_text("owned before", encoding="utf-8")
        protected = root / "output" / "foundation" / "protected.txt"
        protected.write_text("protected baseline", encoding="utf-8")
        secret = root / ".env"
        secret.write_text("test-only secret content", encoding="utf-8")
        database = root / "output" / "foundation" / "test.sqlite3"
        database.write_bytes(b"test-only database bytes")
        digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
        manifest = {
            "schema_version": "r4-foundation-checkpoint/v1",
            "root": str(root),
            "ownership": {"test_owner": ["backend/owned.py"]},
            "files": [{"path": "backend/owned.py", "before": digest(owned)}],
            "protected_before": {
                "backend/owned.py": digest(owned),
                "output/foundation/protected.txt": digest(protected),
                ".env": digest(secret),
                "output/foundation/test.sqlite3": digest(database),
            },
        }
        manifest_path = "output/foundation/checkpoint.json"
        (root / manifest_path).write_text(json.dumps(manifest), encoding="utf-8")
        return manifest_path, "output/foundation/postimage_report.json", secret, database, protected

    def test_record_verify_is_bounded_and_verify_writes_nothing(self):
        with _private_workspace_directory() as temp:
            root = Path(temp)
            manifest, report, secret, database, protected = self._temporary_checkpoint(root)
            result = checkpoint.record(root, manifest, report)
            report_path = root / report
            data = report_path.read_text(encoding="utf-8")
            self.assertEqual(result["guard_status_at_record"], "CLEAN")
            self.assertEqual(result["inventory_counts"], {
                "owned_paths": 1,
                "protected_before_paths": 4,
                "effective_protected_paths": 3,
                "authorized_owned_overlap_paths": 1,
            })
            owned_before = hashlib.sha256((root / "backend" / "owned.py").read_bytes()).hexdigest()
            self.assertEqual(result["authorized_owned_overlap"], {
                "backend/owned.py": {
                    "owners": ["test_owner"],
                    "owned_before": owned_before,
                    "protected_before": owned_before,
                },
            })
            self.assertNotIn("backend/owned.py", result["protected_postimages"])
            self.assertNotIn("test-only secret content", data)
            self.assertNotIn("test-only database bytes", data)
            before = report_path.stat().st_mtime_ns
            verified = checkpoint.verify(root, manifest, report)
            self.assertEqual(verified["comparison_status"], "CLEAN")
            self.assertEqual(report_path.stat().st_mtime_ns, before)
            with self.assertRaises(checkpoint.CheckpointError):
                checkpoint.record(root, manifest, report)

        with _private_workspace_directory() as temp:
            root = Path(temp)
            manifest, report, _, _, _ = self._temporary_checkpoint(root)
            manifest_path = root / manifest
            value = json.loads(manifest_path.read_text(encoding="utf-8"))
            value["protected_before"]["backend/owned.py"] = "0" * 64
            manifest_path.write_text(json.dumps(value), encoding="utf-8")
            with self.assertRaisesRegex(checkpoint.CheckpointError,
                                        "owned/protected overlap preimage differs"):
                checkpoint.record(root, manifest, report)

    def test_protected_change_is_reported_without_any_rollback(self):
        with _private_workspace_directory() as temp:
            root = Path(temp)
            manifest, report, _, _, protected = self._temporary_checkpoint(root)
            checkpoint.record(root, manifest, report)
            protected.write_text("changed later", encoding="utf-8")
            verified = checkpoint.verify(root, manifest, report)
            self.assertEqual(verified["comparison_status"], "MISMATCH")
            self.assertIn("output/foundation/protected.txt", verified["protected_diff_since_record"])
            self.assertNotIn("backend/owned.py", verified["protected_diff_since_record"])
            self.assertFalse(verified["rollback_available"])

    def test_checkpoint_paths_must_stay_inside_root(self):
        with _private_workspace_directory() as temp:
            with self.assertRaises(checkpoint.CheckpointError):
                checkpoint.safe_path(Path(temp), "../outside.txt")
            with self.assertRaises(checkpoint.CheckpointError):
                checkpoint.safe_path(Path(temp), "inside//alias.txt")

    def test_checkpoint_rejects_mocked_windows_reparse_point(self):
        with _private_workspace_directory() as temp:
            root = Path(temp)
            target = root / "suspect.txt"
            target.write_text("target", encoding="utf-8")
            original_lstat = Path.lstat

            def mocked_lstat(path):
                result = original_lstat(path)
                if path == target:
                    return SimpleNamespace(st_mode=result.st_mode,
                                           st_file_attributes=getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
                return result

            with patch.object(Path, "lstat", mocked_lstat):
                with self.assertRaises(checkpoint.CheckpointError):
                    checkpoint.safe_path(root, "suspect.txt")


if __name__ == "__main__":
    unittest.main()
