from __future__ import annotations

from datetime import date
from pathlib import Path
import sys
from types import SimpleNamespace
import importlib.util
import hashlib
from unittest import TestCase

from django.test import SimpleTestCase

from ai_knowledge.application.graph_staging import extract_relation_rows, organization_source_scope

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


class CompanyScopeParserTests(SimpleTestCase):
    def test_explicit_company_and_branch_labels_do_not_mix(self):
        content = """
## CÔNG TY CỔ PHẦN VÀ CÔNG TY CON
Thông tin về công ty con như sau:
| Tên công ty con | Tỷ lệ sở hữu |
|---|---|
| Công ty TNHH Hải Yến | 66,67% |
Thông tin về các chi nhánh như sau:
| 1 | Chi nhánh Công ty A | Hà Nội |
"""
        rows = extract_relation_rows(content)
        self.assertEqual(
            [(row.predicate, row.object_name) for row in rows],
            [("HAS_SUBSIDIARY", "Công ty TNHH Hải Yến")],
        )

    def test_single_star_associate_label_changes_scope(self):
        content = """
*Danh sách các công ty liên doanh, liên kết:*
| Tên công ty liên kết | Tỷ lệ lợi ích |
|---|---|
| Công ty Cổ phần TBD Lào Cai | 23,40% |
"""
        rows = extract_relation_rows(content)
        self.assertEqual([(row.predicate, row.object_name) for row in rows], [("HAS_ASSOCIATE", "Công ty Cổ phần TBD Lào Cai")])

    def test_narrative_company_link_mention_does_not_reclassify_unrelated_table(self):
        content = """
Phần lợi nhuận từ công ty liên kết được trình bày trong thuyết minh.
## Bảng khác
| Tên công ty | Tỷ lệ sở hữu |
|---|---|
| Công ty Cổ phần Không Phải Quan Hệ | 10% |
"""
        self.assertEqual(extract_relation_rows(content), ())
        self.assertIsNone(
            organization_source_scope(
                content=content,
                raw_line="| Công ty Cổ phần Không Phải Quan Hệ | 10% |",
                candidate_name="Công ty Cổ phần Không Phải Quan Hệ",
            )
        )

    def test_scope_requires_one_exact_raw_line(self):
        content = """
*Danh sách các công ty liên kết:*
| Tên công ty liên kết | Tỷ lệ lợi ích |
|---|---|
| Công ty A | 20% |
| Công ty A | 20% |
"""
        self.assertIsNone(
            organization_source_scope(
                content=content,
                raw_line="| Công ty A | 20% |",
                candidate_name="Công ty A",
            )
        )


class CompanyScopeReconciliationTests(TestCase):
    def test_reconciliation_only_actions_pending_wrong_rows_and_projects_correct_count(self):
        module_path = REPO_ROOT / "scripts" / "propose_r3_company_scope_reconciliation.py"
        spec = importlib.util.spec_from_file_location("company_scope_reconciliation_test_module", module_path)
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        build_reconciliation_actions = module.build_reconciliation_actions

        chunk = SimpleNamespace(
            chunk_id="chunk-company",
            ordinal=1,
            section_path="",
            content="""
## CÔNG TY CỔ PHẦN VÀ CÔNG TY CON
Thông tin về công ty con như sau:
| Tên công ty con | Tỷ lệ sở hữu |
|---|---|
| Công ty TNHH Hải Yến | 66,67% |
Thông tin về các chi nhánh như sau:
| 1 | Chi nhánh Công ty A | Hà Nội |
""",
            content_sha256="",
        )
        chunk.content_sha256 = hashlib.sha256(chunk.content.encode("utf-8")).hexdigest()
        true_candidate = SimpleNamespace(
            id="candidate-true",
            predicate="HAS_SUBSIDIARY",
            object=SimpleNamespace(canonical_name="Công ty TNHH Hải Yến"),
            source_chunk=chunk,
            source_chunk_id="chunk-company",
            attributes={"raw_line": "| Công ty TNHH Hải Yến | 66,67% |"},
            review_status="pending",
            graph_eligible=False,
        )
        wrong_pending = SimpleNamespace(
            id="candidate-branch",
            predicate="HAS_SUBSIDIARY",
            object=SimpleNamespace(canonical_name="Chi nhánh Công ty A"),
            source_chunk=chunk,
            source_chunk_id="chunk-company",
            attributes={"raw_line": "| 1 | Chi nhánh Công ty A | Hà Nội |"},
            review_status="pending",
            graph_eligible=False,
        )
        wrong_accepted = SimpleNamespace(
            id="candidate-protected",
            predicate="HAS_SUBSIDIARY",
            object=SimpleNamespace(canonical_name="Chi nhánh Công ty B"),
            source_chunk=chunk,
            source_chunk_id="chunk-company",
            attributes={"raw_line": "| 1 | Chi nhánh Công ty A | Hà Nội |"},
            review_status="accepted",
            graph_eligible=True,
        )
        version = SimpleNamespace(
            version_id="version-1",
            document=SimpleNamespace(ticker="VFG", corpus_id="corpus", period_end=date(2026, 3, 31)),
            source_metadata={"company_name": "VFG"},
        )
        coverage = SimpleNamespace(
            id="coverage-1",
            predicate="HAS_SUBSIDIARY",
            extracted_cardinality=3,
            expected_cardinality=None,
            completeness_status="partial",
            review_status="pending",
        )

        plan = build_reconciliation_actions(
            version=version,
            candidates=[true_candidate, wrong_pending, wrong_accepted],
            coverage=coverage,
            chunks=[chunk],
            output_dir=__import__("pathlib").Path("output/test-company-scope"),
        )
        self.assertEqual(plan["source_projection"]["HAS_SUBSIDIARY"]["count"], 1)
        self.assertEqual([item["candidate_id"] for item in plan["actions"]["candidate_rejections"]], ["candidate-branch"])
        self.assertEqual([item["candidate_id"] for item in plan["protected_historical_or_terminal_rows"]], ["candidate-protected"])
        self.assertEqual(
            [item["candidate_id"] for item in plan["audited_exclusions"]],
            ["candidate-branch", "candidate-protected"],
        )
        self.assertTrue(plan["membership_audit"]["remaining_matches_projected_source"])
        self.assertFalse(plan["safe_to_apply_by_operator"])
        self.assertEqual(plan["actions"]["coverage_reject_before_restage"]["coverage_id"], "coverage-1")
        self.assertFalse(plan["apply_performed"])
