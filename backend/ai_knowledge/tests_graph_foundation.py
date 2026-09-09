from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from django.test import SimpleTestCase
from jsonschema import Draft202012Validator, FormatChecker

from ai_knowledge.application.graph_staging import (
    HAS_ASSOCIATE,
    HAS_BOARD_MEMBER,
    HAS_EXECUTIVE,
    HAS_SUBSIDIARY,
    authority_ref,
    extract_relation_rows,
    graph_candidate_eligibility,
    identity_warning_codes,
)


ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts" / "ai_knowledge" / "v1"


class GraphContractTests(SimpleTestCase):
    schema_names = (
        "graph_entity.schema.json",
        "graph_entity_mention.schema.json",
        "graph_relation_candidate.schema.json",
        "graph_relation.schema.json",
        "graph_evidence.schema.json",
        "graph_traversal_request.schema.json",
        "graph_traversal_trace.schema.json",
        "graph_release_manifest.schema.json",
        "graph_gate_review.schema.json",
        "graph_pilot_manifest.schema.json",
    )

    def test_all_graph_contracts_are_valid_draft_2020_12_schemas(self):
        for name in self.schema_names:
            with self.subTest(name=name):
                schema = json.loads((CONTRACTS / name).read_text(encoding="utf-8"))
                Draft202012Validator.check_schema(schema)

    def test_graph_evidence_example_is_typed_and_valid(self):
        schema = json.loads((CONTRACTS / "graph_evidence.schema.json").read_text(encoding="utf-8"))
        payload = {
            "schema": "ai-chat-graph-evidence/v1",
            "evidence_id": str(uuid4()),
            "relation_id": str(uuid4()),
            "release_id": "graph-release-staged-v1",
            "document_version_id": "sha256:" + "a" * 64,
            "chunk_id": "chunk-001",
            "page_start": 12,
            "page_end": 12,
            "source_locator": "Hội đồng quản trị",
            "evidence_sha256": "b" * 64,
            "access_policy_snapshot": {"policy": "local-review-only"},
            "authorization_decision": "allowed",
            "revocation_ref": "",
        }
        Draft202012Validator(schema, format_checker=FormatChecker()).validate(payload)

    def test_traversal_contract_rejects_multi_hop_request(self):
        schema = json.loads((CONTRACTS / "graph_traversal_request.schema.json").read_text(encoding="utf-8"))
        payload = {
            "schema": "ai-knowledge-graph-traversal-request/v1",
            "tenant_key": "public",
            "corpus_id": "corpus-v1",
            "subject_id": str(uuid4()),
            "predicate": HAS_SUBSIDIARY,
            "as_of": "2025-12-31",
            "max_depth": 2,
            "max_edges": 20,
        }
        errors = list(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(payload))
        self.assertTrue(errors)


class DeterministicGraphStagingTests(SimpleTestCase):
    def test_investment_movement_labels_are_not_organization_names(self):
        from ai_knowledge.application.graph_staging import _looks_organization_name
        for label in ("Tại ngày 31 tháng 12 năm 2024", "Lãi từ công ty liên kết",
                      "Số dư đầu năm", "Lỗ từ công ty liên kết",
                      "Tăng do thay đổi phương pháp hợp nhất tại FTEL",
                      "Phần lợi nhuận của Tập đoàn trong kết quả kinh doanh của công ty liên kết",
                      "Cổ tức nhận được",
                      "Tăng/(giảm) khác",
                      "Thoái vốn đầu tư vào công ty liên kết trong năm"):
            with self.subTest(label=label):
                self.assertFalse(_looks_organization_name(label))
        self.assertTrue(_looks_organization_name("Công ty TNHH Mai Thiên Thanh"))
        self.assertTrue(_looks_organization_name("PVD-Expro"))

    def test_fpt_associate_movement_rows_do_not_leak_as_organizations(self):
        content = """
### (c) Đầu tư góp vốn vào công ty liên kết
| | 2026 | 2025 |
|---|---|---|
| **Số dư đầu kỳ** | 10 | 10 |
| Công ty TNHH Mai Thiên Thanh | 13.539.921.717 | 11.300.521.640 |
| Tăng do thay đổi phương pháp hợp nhất tại FTEL | 5.157.899.799.701 | 5.157.899.799.701 |
| Phần lợi nhuận của Tập đoàn trong kết quả kinh doanh của công ty liên kết | 666.841.270.147 | 658.024.835.314 |
| Cổ tức nhận được | (903.988.870) | (171.133.791.000) |
| Tăng/(giảm) khác | 530.646.770 | 684.341.652.231 |
| **Số dư cuối kỳ** | 9.410.217.695.173 | 3.581.128.517.425 |
"""
        rows = extract_relation_rows(content)
        self.assertEqual([row.object_name for row in rows], ["Công ty TNHH Mai Thiên Thanh"])


    def test_fixed_allowlist_extracts_four_relation_families(self):
        content = """
## Hội đồng quản trị
| Họ và tên | Chức vụ |
|---|---|
| Trương Gia Bình | Chủ tịch HĐQT |

## Ban Tổng Giám đốc
| Họ và tên | Chức vụ |
|---|---|
| Nguyễn Văn Khoa | Tổng Giám đốc |

## Công ty con
| Tên công ty | Tỷ lệ sở hữu |
|---|---|
| Công ty TNHH Hệ thống Thông tin FPT | 100% |

## Công ty liên kết
| Tên công ty | Tỷ lệ sở hữu |
|---|---|
| Công ty Cổ phần Synnex FPT | 48% |
"""
        rows = extract_relation_rows(content)
        self.assertEqual(
            {row.predicate for row in rows},
            {HAS_BOARD_MEMBER, HAS_EXECUTIVE, HAS_SUBSIDIARY, HAS_ASSOCIATE},
        )
        self.assertEqual(rows[0].object_name, "Trương Gia Bình")
        subsidiary = next(row for row in rows if row.predicate == HAS_SUBSIDIARY)
        self.assertEqual(subsidiary.attributes["ownership_percent_text"], "100")

    def test_prose_outside_an_allowlisted_heading_does_not_create_candidate(self):
        self.assertEqual(extract_relation_rows("Ông A là Chủ tịch Hội đồng quản trị."), ())

    def test_company_information_matrix_extracts_board_and_executives(self):
        content = """
## THÔNG TIN VỀ DOANH NGHIỆP
| **Hội đồng Quản trị** | Ông Trương Gia Bình | Chủ tịch |
| | Ông Bùi Quang Ngọc | Phó chủ tịch |
| | Ông Đỗ Cao Bảo | Ủy viên |
| **Ban Tổng Giám đốc** | Ông Nguyễn Văn Khoa | Tổng Giám đốc |
| | Ông Nguyễn Thế Phương | Phó Tổng Giám đốc |
| **Ban Kiểm soát** | Ông Nguyễn Việt Thắng | Trưởng ban |
"""
        rows = extract_relation_rows(content)
        self.assertEqual(
            [(row.predicate, row.object_name) for row in rows],
            [
                (HAS_BOARD_MEMBER, "Ông Trương Gia Bình"),
                (HAS_BOARD_MEMBER, "Ông Bùi Quang Ngọc"),
                (HAS_BOARD_MEMBER, "Ông Đỗ Cao Bảo"),
                (HAS_EXECUTIVE, "Ông Nguyễn Văn Khoa"),
                (HAS_EXECUTIVE, "Ông Nguyễn Thế Phương"),
            ],
        )

    def test_mixed_governing_body_remuneration_does_not_assert_board_membership(self):
        content = """
### Thù lao Hội đồng quản trị, Ban Tổng Giám đốc và Ban Kiểm soát
| | Quý 1/2026 VND | Quý 1/2025 VND |
|---|---:|---:|
| **Tổng thu nhập của Hội đồng quản trị, Ban Tổng Giám đốc và Ban kiểm soát** | 162.572.389 | 140.000.000 |
| Ông Nguyễn Văn A | 20.000.000 | 10.000.000 |
| Bà Nguyễn Thị B | 30.000.000 | 15.000.000 |
| Ông Nguyễn Văn C | 40.000.000 | 20.000.000 |
| Bà Nguyễn Thị D | 50.000.000 | 25.000.000 |
| Ông Nguyễn Văn E | 12.572.389 | 6.000.000 |
| Ông Nguyễn Văn F | 10.000.000 | 5.000.000 |
"""
        self.assertEqual(extract_relation_rows(content), ())

    def test_mixed_parent_heading_allows_explicit_board_and_executive_subheadings(self):
        content = """
### HỘI ĐỒNG QUẢN TRỊ, BAN TỔNG GIÁM ĐỐC VÀ BAN KIỂM SOÁT
**Hội đồng Quản trị**
* Bà Nguyễn A - Chủ tịch
**Ban Tổng Giám đốc**
* Ông Nguyễn B - Tổng Giám đốc
"""
        rows = extract_relation_rows(content)
        self.assertEqual(
            [(row.predicate, row.object_name) for row in rows],
            [(HAS_BOARD_MEMBER, "Bà Nguyễn A"), (HAS_EXECUTIVE, "Ông Nguyễn B")],
        )

    def test_standalone_executive_heading_without_space_after_hashes_is_supported(self):
        rows = extract_relation_rows(
            "### Ban Kiểm soát\n"
            "####4.3 Tổng Giám đốc\n"
            "| Bà Tang, Shu-Chuan | Tổng Giám đốc | 03/04/2023 |\n"
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].predicate, HAS_EXECUTIVE)
        self.assertEqual(rows[0].object_name, "Bà Tang, Shu-Chuan")
        self.assertEqual(rows[0].attributes["role"], "Tổng Giám đốc")

    def test_mixed_remuneration_person_row_with_numeric_role_is_skipped(self):
        content = """
### Thù lao Hội đồng quản trị, Ban Tổng Giám đốc và Ban Kiểm soát
| | Quý 1/2026 VND | Quý 1/2025 VND |
|---|---:|---:|
| Bà Tang, Shu Chuan (Tổng Giám đốc) | 180000000 | 170000000 |
"""
        self.assertEqual(extract_relation_rows(content), ())

    def test_two_cell_board_matrix_splits_inline_html_roster_and_keeps_temporal_role(self):
        content = """
### THÔNG TIN VỀ DOANH NGHIỆP
| **Hội đồng Quản trị** | Bà Nguyễn A - Chủ tịch (từ ngày 01/03/2025)<br>Ông Trần B - Thành viên |
"""
        rows = extract_relation_rows(content)
        self.assertEqual(
            [(row.predicate, row.object_name, row.attributes["role"]) for row in rows],
            [
                (HAS_BOARD_MEMBER, "Bà Nguyễn A", "Chủ tịch (từ ngày 01/03/2025)"),
                (HAS_BOARD_MEMBER, "Ông Trần B", "Thành viên"),
            ],
        )
        self.assertEqual(rows[0].attributes["valid_from"], "2025-03-01")

    def test_honorific_column_is_joined_only_under_governed_person_sections(self):
        content = """
#### Hội đồng Quản trị
| Bà | Cao Thị Ngọc Dung | Chủ tịch | Bổ nhiệm ngày 03/03/2025 |
#### Ban Tổng Giám đốc
| Ông | Nguyễn Văn Mẫu | Tổng Giám đốc | Miễn nhiệm ngày 08/05/2026 |
"""
        rows = extract_relation_rows(content)
        self.assertEqual(
            [(row.predicate, row.object_name) for row in rows],
            [
                (HAS_BOARD_MEMBER, "Bà Cao Thị Ngọc Dung"),
                (HAS_EXECUTIVE, "Ông Nguyễn Văn Mẫu"),
            ],
        )
        self.assertEqual(rows[0].attributes["valid_from"], "2025-03-03")
        self.assertEqual(rows[1].attributes["valid_to"], "2026-05-08")

    def test_audit_committee_two_cell_matrix_does_not_merge_into_board(self):
        content = """
#### Hội đồng Quản trị
| **Ban Kiểm soát** | Bà Kiểm Toán - Trưởng ban<br>Ông Kiểm Soát - Thành viên |
"""
        self.assertEqual(extract_relation_rows(content), ())

    def test_blank_person_row_continuation_merges_appointment_and_removal_dates(self):
        content = """
#### Hội đồng Quản trị
| | | |
| --- | --- | --- |
| Ông Đào Hữu Duy Anh | Phó Chủ tịch HĐQT | Bổ nhiệm ngày 03/03/2025 |
| | | Miễn nhiệm ngày 08/05/2026 |
"""
        rows = extract_relation_rows(content)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].object_name, "Ông Đào Hữu Duy Anh")
        self.assertEqual(rows[0].attributes["valid_from"], "2025-03-03")
        self.assertEqual(rows[0].attributes["valid_to"], "2026-05-08")
        self.assertIn("Miễn nhiệm ngày 08/05/2026", rows[0].attributes["temporal_text"])

    def test_blank_person_date_after_unrelated_text_does_not_attach_to_previous_row(self):
        content = """
#### Hội đồng Quản trị
| | | |
| --- | --- | --- |
| Ông Đào Hữu Duy Anh | Phó Chủ tịch HĐQT | Bổ nhiệm ngày 03/03/2025 |
Một đoạn văn bản không liên quan nằm giữa các dòng của bảng.
| | | Miễn nhiệm ngày 08/05/2026 |
"""
        rows = extract_relation_rows(content)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].object_name, "Ông Đào Hữu Duy Anh")
        self.assertEqual(rows[0].attributes["valid_from"], "2025-03-03")
        self.assertNotIn("valid_to", rows[0].attributes)

    def test_legacy_matrix_with_implicit_blank_first_cell_keeps_roster_scope(self):
        content = """
Hội đồng Quản trị | Ông Trương Gia Bình | Chủ tịch
--- | --- | ---
| Ông Bùi Quang Ngọc | Phó chủ tịch
| Ông Đỗ Cao Bảo | Ủy viên

Ban Tổng Giám đốc | Ông Nguyễn Văn Khoa | Tổng Giám đốc
--- | --- | ---
| Ông Nguyễn Thế Phương | Phó Tổng Giám đốc
"""
        rows = extract_relation_rows(content)
        self.assertEqual(
            [(row.predicate, row.object_name) for row in rows],
            [
                (HAS_BOARD_MEMBER, "Ông Trương Gia Bình"),
                (HAS_BOARD_MEMBER, "Ông Bùi Quang Ngọc"),
                (HAS_BOARD_MEMBER, "Ông Đỗ Cao Bảo"),
                (HAS_EXECUTIVE, "Ông Nguyễn Văn Khoa"),
                (HAS_EXECUTIVE, "Ông Nguyễn Thế Phương"),
            ],
        )

    def test_html_break_matrix_is_split_into_aligned_person_relations(self):
        content = """
## THÔNG TIN VỀ DOANH NGHIỆP
| Hội đồng Quản trị | Bà Nguyễn A<br>Ông Trần B | Chủ tịch<br>Thành viên |
| Ban Tổng Giám đốc | Ông Lê C<br>Bà Phạm D | Tổng Giám đốc<br>Phó Tổng Giám đốc |
"""
        rows = extract_relation_rows(content)
        self.assertEqual(
            [(row.predicate, row.object_name, row.attributes["role"]) for row in rows],
            [
                (HAS_BOARD_MEMBER, "Bà Nguyễn A", "Chủ tịch"),
                (HAS_BOARD_MEMBER, "Ông Trần B", "Thành viên"),
                (HAS_EXECUTIVE, "Ông Lê C", "Tổng Giám đốc"),
                (HAS_EXECUTIVE, "Bà Phạm D", "Phó Tổng Giám đốc"),
            ],
        )

    def test_html_break_matrix_with_mismatched_columns_fails_closed(self):
        content = """
## THÔNG TIN VỀ DOANH NGHIỆP
| Hội đồng Quản trị | Bà Nguyễn A<br>Ông Trần B | Chủ tịch |
"""
        self.assertEqual(extract_relation_rows(content), ())

    def test_html_break_single_person_keeps_temporal_role_continuation(self):
        for html_break in ("<br>", "<br/>", "<BR />"):
            with self.subTest(html_break=html_break):
                rows = extract_relation_rows(
                    "| Ban Tổng Giám đốc | Ông Lê C | Phó Tổng Giám đốc"
                    + html_break + "(từ ngày 01/03/2026) |"
                )
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0].object_name, "Ông Lê C")
                self.assertEqual(rows[0].attributes["valid_from"], "2026-03-01")
                self.assertIn("(từ ngày 01/03/2026)", rows[0].attributes["role"])

    def test_html_break_single_name_multiple_roles_remains_ambiguous(self):
        self.assertEqual(extract_relation_rows(
            "| Ban Tổng Giám đốc | Ông Lê C | Tổng Giám đốc<br>Phó Tổng Giám đốc |"
        ), ())

    def test_standard_table_keeps_abbreviated_role_and_appointment_date(self):
        rows = extract_relation_rows(
            "## Ban Tổng Giám đốc\n| Họ và tên | Chức vụ |\n|---|---|\n"
            "| Ông Lê C | Phó TGĐ<br>(từ ngày 01/03/2026) |"
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].predicate, HAS_EXECUTIVE)
        self.assertEqual(rows[0].attributes["valid_from"], "2026-03-01")
        self.assertEqual(rows[0].attributes["role"], "Phó TGĐ (từ ngày 01/03/2026)")

    def test_title_case_bold_headings_change_person_relation_scope(self):
        content = """
### HỘI ĐỒNG QUẢN TRỊ VÀ BAN TỔNG GIÁM ĐỐC
**Hội đồng Quản trị**
* Bà Nguyễn A - Chủ tịch
**Ban Tổng Giám đốc**
* Ông Trần B - Tổng Giám đốc
"""
        rows = extract_relation_rows(content)
        self.assertEqual(
            [(row.predicate, row.object_name) for row in rows],
            [
                (HAS_BOARD_MEMBER, "Bà Nguyễn A"),
                (HAS_EXECUTIVE, "Ông Trần B"),
            ],
        )

    def test_derived_authority_is_stable_under_case_and_diacritics(self):
        self.assertEqual(
            authority_ref("person", "Trương Gia Bình"),
            authority_ref("person", "truong gia binh"),
        )

    def test_page_headers_do_not_break_organization_table_continuations(self):
        content = """
## Công ty con
| Tên công ty | Tỷ lệ sở hữu |
|---|---|
| Công ty Một | 100% |
TẬP ĐOÀN MẪU
BÁO CÁO TÀI CHÍNH HỢP NHẤT
| Công ty Hai | 90% |
"""
        rows = extract_relation_rows(content)
        self.assertEqual([row.object_name for row in rows], ["Công ty Một", "Công ty Hai"])

    def test_bold_structure_heading_and_relation_groups_are_supported(self):
        content = """
**CẤU TRÚC DOANH NGHIỆP**
| **Công ty con trực tiếp** | |
| Tên | Tỷ lệ sở hữu |
|---|---|
| Công ty Con | 100% |
| **Công ty liên doanh** | |
| Tên | Tỷ lệ sở hữu |
|---|---|
| Công ty Liên doanh Mẫu | 45% |
"""
        rows = extract_relation_rows(content)
        self.assertEqual(
            [(row.predicate, row.object_name, row.attributes.get("relation_scope")) for row in rows],
            [
                (HAS_SUBSIDIARY, "Công ty Con", "direct"),
                (HAS_ASSOCIATE, "Công ty Liên doanh Mẫu", None),
            ],
        )

    def test_accounting_values_are_not_organization_names_and_footnotes_are_removed(self):
        content = """
## Công ty liên kết
| Tên công ty | Giá trị |
|---|---|
| Công ty REE Digital *(i)* | 100 |
| (1.234.567) | 200 |
"""
        rows = extract_relation_rows(content)
        self.assertEqual([row.object_name for row in rows], ["Công ty REE Digital"])

    def test_blank_first_column_financial_associate_table_extracts_only_company_rows(self):
        content = """
#### (c) Đầu tư góp vốn vào công ty liên kết
| | 2024 | 2023 |
|---|---|---|
| | Giá trị ghi sổ VND | Giá trị ghi sổ VND |
| Công ty TNHH Mai Thiên Thanh | 13.539.921.717 | 11.300.521.640 |
| | Giá trị VND |
|---|---|
| Tại ngày 31 tháng 12 năm 2023 | 11.300.521.640 |
| Lãi từ công ty liên kết | 2.000.000.000 |
| Thoái vốn đầu tư vào công ty liên kết trong năm | (1.000.000.000) |
"""
        rows = extract_relation_rows(content)
        self.assertEqual(
            [(row.predicate, row.object_name) for row in rows],
            [(HAS_ASSOCIATE, "Công ty TNHH Mai Thiên Thanh")],
        )

    def test_blank_first_column_financial_movement_labels_fail_closed(self):
        for year, label in (
            ("2024", "Phần chia lỗ trong công ty liên kết"),
            ("2025", "Phần chia lãi/(lỗ) trong công ty liên kết"),
        ):
            with self.subTest(year=year):
                content = f"""
#### (c) Đầu tư góp vốn vào công ty liên kết
| | {year} | {int(year) - 1} |
|---|---|---|
| | Giá trị ghi sổ VND | Giá trị ghi sổ VND |
| {label} | 1.000.000.000 | 2.000.000.000 |
"""
                self.assertEqual(extract_relation_rows(content), ())

    def test_named_organization_header_keeps_abbreviated_company_names(self):
        rows = extract_relation_rows(
            "## Công ty liên kết\n"
            "| Tên công ty | Tỷ lệ sở hữu |\n|---|---|\n"
            "| PVD-Expro | 45% |\n"
        )
        self.assertEqual([row.object_name for row in rows], ["PVD-Expro"])

    def test_written_vietnamese_dates_are_extracted_from_roles(self):
        content = """
## Hội đồng quản trị
| Họ và tên | Chức vụ | Thời gian |
|---|---|---|
| Ông A Nguyễn | Thành viên HĐQT | Bổ nhiệm ngày 2 tháng 4 năm 2025 |
"""
        rows = extract_relation_rows(content)
        self.assertEqual(rows[0].attributes["valid_from"], "2025-04-02")

    def test_former_role_parenthetical_end_does_not_end_current_executive_role(self):
        qualifier = "Bổ nhiệm ngày 17 tháng 10 năm 2024 (Phó Tổng Giám đốc đến ngày 16 tháng 10 năm 2024)"
        rows = extract_relation_rows(
            "## Ban Điều hành\n"
            f"| Ông Nguyễn Trần Mạnh Trung | Tổng Giám đốc | {qualifier} | 1.910 | 1.789 |\n"
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].attributes["valid_from"], "2024-10-17")
        self.assertNotIn("valid_to", rows[0].attributes)
        self.assertIn(qualifier, rows[0].attributes["temporal_text"])

    def test_ctg_bullet_former_role_end_does_not_end_current_executive_role(self):
        role = "Tổng Giám đốc (từ ngày 17 tháng 10 năm 2024) và Phó Tổng Giám đốc (đến ngày 16 tháng 10 năm 2024)"
        rows = extract_relation_rows(
            "## Ban Điều hành\n"
            f"- Ông Nguyễn Trần Mạnh Trung - {role}\n"
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].attributes["valid_from"], "2024-10-17")
        self.assertNotIn("valid_to", rows[0].attributes)
        self.assertEqual(rows[0].attributes["role"], role)

    def test_same_role_parenthetical_end_remains_a_current_role_bound(self):
        qualifier = "Bổ nhiệm ngày 17 tháng 10 năm 2024 (Tổng Giám đốc đến ngày 31 tháng 12 năm 2025)"
        rows = extract_relation_rows(
            "## Ban Điều hành\n"
            f"| Ông Nguyễn Trần Mạnh Trung | Tổng Giám đốc | {qualifier} |\n"
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].attributes["valid_from"], "2024-10-17")
        self.assertEqual(rows[0].attributes["valid_to"], "2025-12-31")
        self.assertIn(qualifier, rows[0].attributes["temporal_text"])

    def test_appointment_then_resignation_request_is_not_a_confirmed_end(self):
        rows = extract_relation_rows(
            "## Hội đồng Quản trị\n"
            "| Họ và tên | Chức vụ | Thời gian |\n"
            "| Ông Nguyễn Văn B | Thành viên | "
            "Bổ nhiệm ngày 22 tháng 04 năm 2022<br>(Đã có đơn xin từ nhiệm ngày 12/06/2025) |\n"
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].attributes["valid_from"], "2022-04-22")
        self.assertNotIn("valid_to", rows[0].attributes)
        self.assertIn("Đã có đơn xin từ nhiệm ngày 12/06/2025", rows[0].attributes["temporal_text"])

    def test_resignation_request_without_parenthesis_is_not_a_confirmed_end(self):
        rows = extract_relation_rows(
            "## Hội đồng Quản trị\n"
            "| Họ và tên | Chức vụ | Thời gian |\n"
            "| Ông Nguyễn Văn B | Thành viên | "
            "Đã có đơn xin từ nhiệm ngày 12/06/2025 |\n"
        )
        self.assertEqual(len(rows), 1)
        self.assertNotIn("valid_to", rows[0].attributes)

    def test_reversed_appointment_and_departure_clauses_bind_to_right_dates(self):
        rows = extract_relation_rows(
            "## Hội đồng Quản trị\n"
            "| Họ và tên | Chức vụ | Thời gian |\n"
            "| Bà Nguyễn Thị C | Thành viên | "
            "Miễn nhiệm ngày 16/01/2025<br>Bổ nhiệm từ ngày 17/06/2024 |\n"
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].attributes["valid_from"], "2024-06-17")
        self.assertEqual(rows[0].attributes["valid_to"], "2025-01-16")

    def test_identity_warning_is_graph_only_and_deterministic(self):
        warnings = identity_warning_codes(
            {"company_name": "FPT", "tax_code": "0123456789"},
            {"0123456789", "0101243150"},
        )
        self.assertEqual(warnings, ("placeholder_tax_code", "inconsistent_tax_code"))

    def test_candidate_stays_ineligible_until_identity_time_and_rights_pass(self):
        eligible, reason = graph_candidate_eligibility(
            subject_review_status="accepted",
            object_review_status="accepted",
            source_lifecycle="published",
            source_answer_acceptance="accepted",
            source_active=True,
            known_as_of=None,
            access_policy_key="rights-approved-public",
        )
        self.assertFalse(eligible)
        self.assertEqual(reason, "missing_known_as_of")
        eligible, reason = graph_candidate_eligibility(
            subject_review_status="accepted",
            object_review_status="accepted",
            source_lifecycle="published",
            source_answer_acceptance="accepted",
            source_active=True,
            known_as_of=datetime(2025, 4, 1, tzinfo=timezone.utc),
            access_policy_key="rights-approved-public",
        )
        self.assertTrue(eligible)
        self.assertEqual(reason, "")
