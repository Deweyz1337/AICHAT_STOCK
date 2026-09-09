"""DB-free tests for bounded multichunk R3 review discovery."""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from datetime import date
from pathlib import Path


SCRIPT = Path(__file__).resolve().parent / "propose_r3_multichunk_reviews.py"
spec = importlib.util.spec_from_file_location("r3_multichunk_reviews", SCRIPT)
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
import sys

sys.modules[spec.name] = module
spec.loader.exec_module(module)


def chunk(chunk_id: str, ordinal: int, content: str) -> module.ChunkLike:
    import hashlib

    return module.ChunkLike(
        chunk_id=chunk_id,
        version_id="sha256:" + "v" * 64,
        ordinal=ordinal,
        page_start=ordinal,
        page_end=ordinal,
        content=content,
        content_sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
    )


def row(
    candidate_id: str,
    chunk_id: str,
    raw_line: str,
    *,
    valid_from: date | None = None,
    valid_to: date | None = None,
    role: str = "Thành viên",
) -> module.RowLike:
    return module.RowLike(
        candidate_id=candidate_id,
        name="Ông Nguyễn Văn A",
        source_chunk_id=chunk_id,
        source_version_id="sha256:" + "v" * 64,
        raw_line=raw_line,
        role=role,
        valid_from=valid_from,
        valid_to=valid_to,
        attributes={"role": role},
    )


class MultichunkProofTests(unittest.TestCase):
    def test_ordered_adjacent_chunks_matching_headers_and_semantic_closing(self):
        first = chunk(
            "a" * 64,
            10,
            "## HỘI ĐỒNG QUẢN TRỊ\n| Họ và tên | Chức vụ |\n| --- | --- |\n| Ông Nguyễn Văn A | Thành viên |\n",
        )
        second = chunk(
            "b" * 64,
            11,
            "## HỘI ĐỒNG QUẢN TRỊ\n| Họ và tên | Chức vụ |\n| --- | --- |\n| Bà Trần Thị B | Thành viên |\n## BAN TỔNG GIÁM ĐỐC\n",
        )
        result = module.prove_ordered_adjacent_roster(
            predicate=module.HAS_BOARD_MEMBER,
            candidate_rows=[row("1", first.chunk_id, "| Ông Nguyễn Văn A | Thành viên |"), row("2", second.chunk_id, "| Bà Trần Thị B | Thành viên |")],
            chunks=[first, second],
        )
        self.assertTrue(result["ordered_adjacent"])
        self.assertTrue(result["matching_headers"])
        self.assertTrue(result["semantic_closing"]["found"])
        self.assertNotIn("roster_closing_boundary_missing", result["blockers"])

    def test_nonadjacent_chunks_are_not_proof(self):
        one = chunk("a" * 64, 1, "## BAN ĐIỀU HÀNH\n| Họ và tên | Chức vụ |\n| --- | --- |\n| Ông A | Giám đốc |\n")
        three = chunk("c" * 64, 3, "## BAN ĐIỀU HÀNH\n| Họ và tên | Chức vụ |\n| --- | --- |\n| Ông B | Phó Giám đốc |\n")
        result = module.prove_ordered_adjacent_roster(
            predicate=module.HAS_EXECUTIVE,
            candidate_rows=[row("1", one.chunk_id, "| Ông A | Giám đốc |", role="Giám đốc"), row("2", three.chunk_id, "| Ông B | Phó Giám đốc |", role="Phó Giám đốc")],
            chunks=[one, three],
        )
        self.assertIn("ordered_adjacent_chunks_required", result["blockers"])

    def test_same_heading_next_chunk_is_not_assumed_continuation(self):
        first = chunk(
            "a" * 64,
            1,
            "## BAN ĐIỀU HÀNH\n| | |\n| --- | --- |\n| Ông A | Giám đốc |\n",
        )
        next_section = chunk(
            "b" * 64,
            2,
            "## BAN ĐIỀU HÀNH\n| | |\n| --- | --- |\n| Ông B | Phó Giám đốc |\n",
        )
        result = module.prove_ordered_adjacent_roster(
            predicate=module.HAS_EXECUTIVE,
            candidate_rows=[row("1", first.chunk_id, "| Ông A | Giám đốc |", role="Giám đốc")],
            chunks=[first, next_section],
        )
        self.assertNotIn("adjacent_matching_roster_chunk_has_unrepresented_rows", result["blockers"])
        self.assertIn("roster_closing_boundary_missing", result["blockers"])

    def test_board_exec_mixing_and_remuneration_are_blocked(self):
        mixed = chunk(
            "a" * 64,
            1,
            "## HỘI ĐỒNG QUẢN TRỊ VÀ BAN ĐIỀU HÀNH\n| Họ và tên | Chức vụ | Thù lao |\n| --- | --- | --- |\n| Ông A | Chủ tịch | 10 |\n## BAN TỔNG GIÁM ĐỐC\n",
        )
        result = module.prove_ordered_adjacent_roster(
            predicate=module.HAS_BOARD_MEMBER,
            candidate_rows=[row("1", mixed.chunk_id, "| Ông A | Chủ tịch | 10 |", role="Chủ tịch")],
            chunks=[mixed],
        )
        self.assertIn("remuneration_or_movement_context", result["blockers"])
        self.assertIn("board_exec_mixing_in_same_table_heading", result["blockers"])

    def test_date_bearing_row_is_parsed_and_compared_to_stored_bounds(self):
        matching = row(
            "1",
            "a" * 64,
            "| Ông A | Tổng Giám đốc từ ngày 01/01/2025 đến ngày 31/12/2025 |",
            valid_from=date(2025, 1, 1),
            valid_to=date(2025, 12, 31),
            role="Tổng Giám đốc từ ngày 01/01/2025 đến ngày 31/12/2025",
        )
        result = module.compare_candidate_temporal_bounds(matching)
        self.assertTrue(result["date_bearing"])
        self.assertEqual(result["parsed_dates"], ["2025-01-01", "2025-12-31"])
        self.assertNotIn("candidate_valid_from_mismatch", result["blockers"])
        self.assertNotIn("candidate_valid_to_mismatch", result["blockers"])
        mismatch = module.compare_candidate_temporal_bounds(
            row(
                "2",
                "a" * 64,
                matching.raw_line,
                valid_from=date(2024, 1, 1),
                valid_to=None,
                role=matching.role,
            )
        )
        self.assertIn("candidate_valid_from_mismatch", mismatch["blockers"])
        self.assertIn("candidate_valid_to_mismatch", mismatch["blockers"])

    def test_plan_schema_assessment_records_multi_chunk_support_and_temporal_boundary(self):
        assessment = module.review_plan_assessment(multi_chunk=True, date_bearing=True)
        self.assertTrue(assessment["supports_multiple_chunk_relation_set"])
        self.assertFalse(assessment["supports_per_row_temporal_assertions"])
        self.assertFalse(assessment["applyable_plan_emitted"])
        self.assertEqual(len(assessment["code_fix_needed"]), 1)

    def test_source_row_evidence_keeps_chunk_id_without_raw_source_payload(self):
        value = module._row_payload(row("1", "a" * 64, "| Ông A | Thành viên |"), {"date_bearing": False, "blockers": []})
        self.assertEqual(value["source_chunk_id"], "a" * 64)
        self.assertNotIn("raw_line", value)
        self.assertIn("source_row_sha256", value)

    def test_verified_multichunk_group_builds_schema_valid_draft_with_closing_evidence(self):
        item = {
            "ticker": "TST",
            "issuer": "Test issuer",
            "version_id": "sha256:" + "1" * 64,
            "source_uri": "urn:sha256:" + "s" * 64,
            "predicate": module.HAS_BOARD_MEMBER,
            "period_end": "2025-12-31",
            "candidate_count": 2,
            "candidate_rows": [
                {"candidate_name": "Ông A", "source_chunk_id": "a" * 64},
                {"candidate_name": "Bà B", "source_chunk_id": "b" * 64},
            ],
            "blockers": ["roster_not_closed_in_single_chunk"],
            "disclosure": {"unique_date": True, "dates": ["2026-03-31"]},
            "proof": {
                "candidate_source_chunk_ids": ["a" * 64, "b" * 64],
                "same_version": True,
                "ordered_adjacent": True,
                "matching_heading_family": True,
                "matching_headers": True,
                "semantic_closing": {"found": True, "chunk_id": "c" * 64},
            },
        }
        plan = module.build_draft_plan(item, corpus_id="test-corpus")
        module.validate_draft_plan_schema(plan)
        relation_set = plan["sources"][0]["relation_sets"][0]
        self.assertEqual(relation_set["chunk_ids"], ["a" * 64, "b" * 64, "c" * 64])
        self.assertNotIn("chunk_id", relation_set)
        self.assertIn("Ông A@" + "a" * 64, relation_set["relation_reason"])

    def test_subsidiary_scope_rejects_branch_or_representative_unit_names(self):
        self.assertEqual(
            module.candidate_scope_blockers(
                predicate=module.HAS_SUBSIDIARY,
                candidate_name="Chi nhánh Công ty Cổ phần Khử trùng Việt Nam tại Đà Nẵng",
            ),
            ["subsidiary_branch_or_representative_mix"],
        )
        self.assertEqual(
            module.candidate_scope_blockers(
                predicate=module.HAS_SUBSIDIARY,
                candidate_name="Công ty Cổ phần Khử trùng Việt Nam",
            ),
            [],
        )

    def test_company_table_scope_rejects_associate_row_under_subsidiary_group(self):
        content = (
            "## Cấu trúc doanh nghiệp\n"
            "| Tên công ty | Tỷ lệ sở hữu |\n| --- | --- |\n"
            "| Công ty con trực tiếp | 66.67% |\n"
            "## Công ty liên kết\n"
            "| Tên công ty | Tỷ lệ sở hữu |\n| --- | --- |\n"
            "| Công ty Cổ phần TBD Lào Cai | 23.4% |\n"
        )
        families = module._source_row_scope_families(
            content,
            candidate_name="Công ty Cổ phần TBD Lào Cai",
            raw_line="| Công ty Cổ phần TBD Lào Cai | 23.4% |",
        )
        self.assertIn("associate", families)
        self.assertIn(
            "subsidiary_associate_scope_mix",
            module.candidate_scope_blockers(
                predicate=module.HAS_SUBSIDIARY,
                candidate_name="Công ty Cổ phần TBD Lào Cai",
                source_heading_families=families,
            ),
        )

    def test_output_root_refuses_existing_history(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "prior"
            path.mkdir()
            (path / "summary.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                module._assert_fresh_output_dir(path)

    def test_script_is_read_only_and_has_no_external_or_apply_path(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("SET TRANSACTION READ ONLY", source)
        for forbidden in (".save(", ".create(", "call_command", "requests", "openai", "--apply"):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
