import hashlib
import json
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from ai_knowledge.application.release_validation import (
    validate_typed_table_release,
)


class TypedTableReleaseValidationTests(SimpleTestCase):
    def test_valid_synthetic_bundle_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            release = self._bundle(Path(directory))

            result = validate_typed_table_release(release)

        self.assertTrue(result.valid)
        self.assertEqual(result.failures, ())

    def test_rejects_hash_version_lineage_embedding_and_report_failures(self):
        with tempfile.TemporaryDirectory() as directory:
            release = self._bundle(Path(directory))
            manifest_path = release / "release_manifest.json"
            manifest = json.loads(manifest_path.read_text("utf-8"))
            manifest["source_manifest"]["sha256"] = "0" * 64
            manifest["embedding"]["dimension"] = 768
            manifest_path.write_text(json.dumps(manifest), "utf-8")
            with (release / "typed_tables.jsonl").open("a", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(
                        {
                            "schema_version": "typed-financial-table/v999",
                            "parser_version": "other-parser/v1",
                            "searchable": True,
                            "validation_issues": ["unresolved_unit"],
                        }
                    )
                    + "\n"
                )
            (release / "accepted_claims.jsonl").write_text(
                json.dumps(
                    {
                        "status": "accepted",
                        "source_cell_ids": [],
                        "execution_trace_id": "",
                    }
                )
                + "\n",
                "utf-8",
            )
            (release / "e2e_report.json").unlink()

            result = validate_typed_table_release(release)

        codes = {failure.code for failure in result.failures}
        self.assertIn("source_manifest_hash_mismatch", codes)
        self.assertIn("mixed_typed_table_versions", codes)
        self.assertIn("searchable_table_has_validation_issues", codes)
        self.assertIn("accepted_claim_missing_lineage", codes)
        self.assertIn("embedding_dimension_mismatch", codes)
        self.assertIn("missing_e2e_report", codes)

    def _bundle(self, release: Path) -> Path:
        release.mkdir(exist_ok=True)
        source = release / "source_manifest.txt"
        source.write_text("abc  A.md\n", "utf-8")
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        (release / "typed_tables.jsonl").write_text(
            json.dumps(
                {
                    "schema_version": "typed-financial-table/v2",
                    "parser_version": "canonical-financial-table-parser/v2",
                    "searchable": True,
                    "validation_issues": [],
                }
            )
            + "\n",
            "utf-8",
        )
        (release / "accepted_claims.jsonl").write_text("", "utf-8")
        (release / "benchmark_report.json").write_text(
            json.dumps({"status": "passed"}),
            "utf-8",
        )
        (release / "e2e_report.json").write_text(
            json.dumps({"status": "passed"}),
            "utf-8",
        )
        (release / "embedding_manifest.json").write_text(
            json.dumps(
                {
                    "model_id": "BAAI/bge-m3",
                    "revision": "pinned",
                    "dimension": 1024,
                }
            ),
            "utf-8",
        )
        (release / "release_manifest.json").write_text(
            json.dumps(
                {
                    "schema": "ai-knowledge-typed-table-release/v2",
                    "document_count": 293,
                    "source_manifest": {
                        "path": "source_manifest.txt",
                        "sha256": source_hash,
                    },
                    "typed_table": {
                        "schema_version": "typed-financial-table/v2",
                        "parser_version": (
                            "canonical-financial-table-parser/v2"
                        ),
                    },
                    "embedding": {
                        "included": True,
                        "manifest_path": "embedding_manifest.json",
                        "model_id": "BAAI/bge-m3",
                        "revision": "pinned",
                        "dimension": 1024,
                    },
                    "benchmark_report": "benchmark_report.json",
                    "e2e_report": "e2e_report.json",
                    "accepted_claims": "accepted_claims.jsonl",
                }
            ),
            "utf-8",
        )
        return release
