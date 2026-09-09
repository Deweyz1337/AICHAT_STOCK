"""Focused, DB-free tests for the bounded R3 source-review proposer."""

from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace


SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from propose_r3_source_reviews import (  # noqa: E402
    disclosure_matches,
    end_of_day_vietnam,
    inspect_roster_table,
    _make_plan,
    _plan_filename,
    _contiguous_disclosure_context,
    _source_identity_blockers,
    _registration_identifiers,
    _source_temporal,
    normalize_identity_name,
    period_context_ok,
    publication_date_sanity,
    _date_bearing_person_rows_verified,
    _relation_group_review,
    _assert_fresh_output_dir,
)


class ProposalRuleTests(unittest.TestCase):
    def test_wrong_report_period_abs2025_first_page_says_semiannual2026(self):
        content = (
            "ABS2025\n"
            "BÁO CÁO TÀI CHÍNH BÁN NIÊN NĂM 2026\n"
            "Thông tin này đã được công bố vào ngày 30/08/2026."
        )
        ok, reason = period_context_ok(content, date(2025, 12, 31), "annual_audited_financial_statement")
        self.assertFalse(ok)
        self.assertEqual(reason, "source_report_period_conflicts_with_annual")

    def test_wrong_actual_period_wins_over_comparative_exact_date(self):
        content = (
            "BÁO CÁO TÀI CHÍNH BÁN NIÊN NĂM 2026; số liệu so sánh ngày 31/12/2025."
        )
        ok, reason = period_context_ok(content, date(2025, 12, 31), "annual_audited_financial_statement")
        self.assertFalse(ok)
        self.assertEqual(reason, "source_report_period_conflicts_with_annual")

    def test_unrelated_six_month_appointment_date_does_not_conflict_with_annual_report(self):
        content = (
            "BÁO CÁO TÀI CHÍNH NĂM 2025\n"
            "Người được ủy quyền ký báo cáo theo giấy ủy quyền ngày 8 tháng 6 năm 2024."
        )
        ok, reason = period_context_ok(content, date(2025, 12, 31), "annual_audited_financial_statement")
        self.assertTrue(ok)
        self.assertEqual(reason, "annual_period_label_in_source")

    def test_roman_quarter_context_is_accepted(self):
        ok, reason = period_context_ok(
            "BÁO CÁO TÀI CHÍNH QUÝ I NĂM 2026",
            date(2026, 3, 31),
            "quarterly_financial_statement",
        )
        self.assertTrue(ok)
        self.assertEqual(reason, "quarter_period_label_in_source")

    def test_expanded_vietnamese_disclosure_date_is_explicit_proof(self):
        matches = disclosure_matches(
            "Thông tin này đã được công bố trên trang công ty vào ngày 07 tháng 03 năm 2025."
        )
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0][0], date(2025, 3, 7))

    def test_disclosure_date_accepts_spaces_around_slashes_and_attachment_phrase(self):
        matches = disclosure_matches(
            "Thông tin này và tài liệu kèm theo đã được công bố trên website "
            "của Công ty vào ngày 17 / 04/ 2026."
        )
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0][0], date(2026, 4, 17))

    def test_signature_date_is_still_not_an_explicit_disclosure(self):
        self.assertEqual(
            disclosure_matches("Thông tin này được ký ngày 29 / 04/ 2026."),
            [],
        )

    def test_period_context_uses_nearby_disclosure_pages_not_distant_annual_body(self):
        chunks = [
            SimpleNamespace(ordinal=0, chunk_id="a", content="BÁO CÁO TÀI CHÍNH NĂM 2025"),
            SimpleNamespace(ordinal=1, chunk_id="b", content="Thông tin này đã được công bố vào ngày 30/03/2026."),
            SimpleNamespace(ordinal=2, chunk_id="c", content="Tài liệu đính kèm."),
            SimpleNamespace(ordinal=3, chunk_id="d", content="QUÝ I NĂM 2025"),
        ]
        context = _contiguous_disclosure_context(chunks, chunks[1], radius=1)
        ok, reason = period_context_ok(context, date(2025, 12, 31), "annual_audited_financial_statement")
        self.assertTrue(ok)
        self.assertNotIn("QUÝ I", context)
        self.assertEqual(reason, "annual_period_label_in_source")

    def test_disclosure_context_stops_at_first_ordinal_gap(self):
        chunks = [
            SimpleNamespace(ordinal=0, chunk_id="a", content="issuer page"),
            SimpleNamespace(ordinal=2, chunk_id="b", content="disclosure page"),
            SimpleNamespace(ordinal=4, chunk_id="c", content="must not be reached"),
        ]
        context = _contiguous_disclosure_context(chunks, chunks[1], radius=2)
        self.assertEqual(context, "disclosure page")

    def test_disclosure_context_rejects_mixed_version_neighbors(self):
        chunks = [
            SimpleNamespace(version_id="v2", ordinal=0, chunk_id="a", content="wrong version"),
            SimpleNamespace(version_id="v1", ordinal=1, chunk_id="b", content="disclosure page"),
            SimpleNamespace(version_id="v1", ordinal=2, chunk_id="c", content="same version"),
        ]
        context = _contiguous_disclosure_context(chunks, chunks[1], radius=1)
        self.assertNotIn("wrong version", context)
        self.assertIn("same version", context)

    def test_disclosure_context_stops_at_unrelated_section_heading(self):
        chunks = [
            SimpleNamespace(ordinal=0, chunk_id="a", content="issuer page"),
            SimpleNamespace(ordinal=1, chunk_id="b", content="disclosure page"),
            SimpleNamespace(ordinal=2, chunk_id="c", content="## BAN TỔNG GIÁM ĐỐC\nseparate section"),
            SimpleNamespace(ordinal=3, chunk_id="d", content="distant body"),
        ]
        context = _contiguous_disclosure_context(chunks, chunks[1], radius=2)
        self.assertNotIn("separate section", context)
        self.assertNotIn("distant body", context)

    def test_issuer_cp_and_hoa_alias_requires_source_identifier_corroboration(self):
        version = SimpleNamespace(
            source_metadata={
                "company_name": "Công ty Cổ phần Hòa Bình",
                "ticker": "HBA",
                "tax_code": "0101234567",
            },
            document=SimpleNamespace(ticker="HBA"),
        )
        context = (
            "CTCP Hoà Bình\nMST: 0101234567\nMã CK: HBA\n"
            "Thông tin này đã được công bố vào ngày 30/03/2026."
        )
        blockers = _source_identity_blockers(version, {"0101234567"}, context)
        self.assertNotIn("issuer_name_not_found_in_disclosure", blockers)
        self.assertNotIn("ticker_not_explicit_in_disclosure", blockers)
        uncorroborated = _source_identity_blockers(
            version,
            {"0101234567"},
            "CTCP Hoà Bình. Thông tin này đã được công bố vào ngày 30/03/2026.",
        )
        self.assertIn("issuer_name_not_found_in_disclosure", uncorroborated)

    def test_source_registration_identifier_conflict_blocks_without_explicit_bridge(self):
        version = SimpleNamespace(
            source_metadata={"company_name": "Công ty Cổ phần Issuer", "ticker": "ABC", "tax_code": "1111111111"},
            document=SimpleNamespace(ticker="ABC"),
        )
        blockers = _source_identity_blockers(
            version,
            {"1111111111"},
            "Công ty Cổ phần Issuer; mã chứng khoán ABC; MSDN: 1111111111",
            source_content="Công ty Cổ phần Issuer\nGCNĐKDN số 2222222222",
        )
        self.assertIn("source_registration_identifier_conflict", blockers)

    def test_matching_registration_identifier_ignores_investment_and_other_company_numbers(self):
        version = SimpleNamespace(
            source_metadata={"company_name": "Công ty Cổ phần Issuer", "ticker": "ABC", "tax_code": "1111111111"},
            document=SimpleNamespace(ticker="ABC"),
        )
        blockers = _source_identity_blockers(
            version,
            {"1111111111"},
            "Công ty Cổ phần Issuer; mã chứng khoán ABC; MSDN: 1111111111",
            source_content=(
                "Công ty Cổ phần Issuer\nGCNĐKDN số 1111111111\n"
                "Giấy phép đầu tư số 9999999999\n\n"
                "### Công ty khác\nGCNĐKDN số 3333333333"
            ),
        )
        self.assertNotIn("source_registration_identifier_conflict", blockers)
        self.assertEqual(_registration_identifiers("Giấy phép đầu tư số 9999999999"), set())

    def test_explicit_registration_change_bridge_is_not_an_unresolved_conflict(self):
        version = SimpleNamespace(
            source_metadata={"company_name": "Công ty Cổ phần Issuer", "ticker": "ABC", "tax_code": "1111111111"},
            document=SimpleNamespace(ticker="ABC"),
        )
        blockers = _source_identity_blockers(
            version,
            {"1111111111"},
            "Công ty Cổ phần Issuer; mã chứng khoán ABC; MSDN: 1111111111",
            source_content=(
                "Công ty Cổ phần Issuer\n"
                "GCNĐKDN số 1111111111 thay đổi điều chỉnh sang số 2222222222"
            ),
        )
        self.assertNotIn("source_registration_identifier_conflict", blockers)


    def test_aat_mixed_roster_heading_is_blocked(self):
        content = """## HỘI ĐỒNG QUẢN TRỊ, BAN ĐIỀU HÀNH VÀ BAN KIỂM SOÁT
| Họ và tên | Chức vụ |
| --- | --- |
| Ông A | Chủ tịch |
| Bà B | Tổng Giám đốc |
"""
        result = inspect_roster_table(content, "HAS_BOARD_MEMBER")
        self.assertFalse(result.ok)
        self.assertIn("mixed_body_heading", result.blockers)

    def test_combined_executive_and_chief_accountant_heading_is_blocked(self):
        content = """## BAN GIÁM ĐỐC VÀ KẾ TOÁN TRƯỞNG
| Họ và tên | Chức vụ |
| --- | --- |
| Ông A | Giám đốc |
| Ông B | Kế toán trưởng |
## Ghi chú
"""
        result = inspect_roster_table(content, "HAS_EXECUTIVE")
        self.assertFalse(result.ok)
        self.assertIn("combined_executive_accounting_heading", result.blockers)

    def test_ban_dieu_hanh_heading_remains_valid_without_accounting_family(self):
        content = """## BAN ĐIỀU HÀNH
| Họ và tên | Chức vụ |
| --- | --- |
| Ông A | Giám đốc |
## Ghi chú
"""
        result = inspect_roster_table(content, "HAS_EXECUTIVE")
        self.assertTrue(result.ok)


    def test_metrics_table_is_not_a_roster(self):
        content = """## Chỉ tiêu tài chính
| Chỉ tiêu | Năm nay | Năm trước |
| --- | ---: | ---: |
| Doanh thu | 10 | 9 |
| Lợi nhuận | 2 | 1 |
"""
        result = inspect_roster_table(content, "HAS_EXECUTIVE")
        self.assertFalse(result.ok)
        self.assertIn("dedicated_single_roster_table_required", result.blockers)


    def test_missing_disclosure_date_is_not_replaced_by_metadata_or_signature_date(self):
        content = (
            "CÔNG TY CỔ PHẦN ABS; mã chứng khoán ABS; năm 2025.\n"
            "Đại diện ký tên ngày 01/04/2026.\n"
            "created_at: 2026-04-02T00:00:00Z"
        )
        self.assertEqual(disclosure_matches(content), [])


    def test_strict_blank_header_person_roster_is_allowed_only_for_honorific_two_cell_rows(self):
        content = """**HỘI ĐỒNG QUẢN TRỊ**
| | |
| --- | --- |
| Ông Nguyễn Văn A | Chủ tịch |
| Bà Trần Thị B | Thành viên |
**BAN ĐIỀU HÀNH**
"""
        result = inspect_roster_table(content, "HAS_BOARD_MEMBER")
        self.assertTrue(result.ok)
        self.assertEqual([row.normalized_name for row in result.rows], [
            "nguyễn văn a",
            "trần thị b",
        ])

    def test_identity_normalization_preserves_diacritics_after_honorific(self):
        self.assertEqual(normalize_identity_name("Ông  Tuân"), "tuân")
        self.assertNotEqual(normalize_identity_name("Ông Tuân"), normalize_identity_name("Ông Tuấn"))

    def test_accent_collapsed_roster_collision_is_blocked(self):
        content = """## BAN ĐIỀU HÀNH
| Họ và tên | Chức vụ |
| --- | --- |
| Ông Tuân | Giám đốc |
| Ông Tuấn | Phó Giám đốc |
## HỘI ĐỒNG QUẢN TRỊ
"""
        result = inspect_roster_table(content, "HAS_EXECUTIVE")
        self.assertFalse(result.ok)
        self.assertIn("accent_collapsed_identity_collision", result.blockers)


    def test_blank_header_person_roster_rejects_non_honorific_rows(self):
        content = """## BAN ĐIỀU HÀNH
| | |
| --- | --- |
| Nguyen Van A | Tổng Giám đốc |
"""
        result = inspect_roster_table(content, "HAS_EXECUTIVE")
        self.assertFalse(result.ok)
        self.assertIn("blank_header_person_name_not_honorific", result.blockers)


    def test_date_bearing_person_rows_are_fail_closed(self):
        content = """## BAN ĐIỀU HÀNH
| Họ và tên | Chức vụ |
| --- | --- |
| Ông Nguyễn Văn A | Tổng Giám đốc từ ngày 01/01/2025 |
"""
        result = inspect_roster_table(content, "HAS_EXECUTIVE")
        self.assertFalse(result.ok)
        self.assertIn("date_bearing_person_blocked", result.blockers)

    def test_date_bearing_person_row_is_allowed_when_parser_bounds_match_candidate(self):
        content = """## HỘI ĐỒNG QUẢN TRỊ
| Họ và tên | Chức vụ |
| --- | --- |
| Ông Nguyễn Thanh Tùng | Thành viên (miễn nhiệm ngày 25/04/2024) |
## BAN ĐIỀU HÀNH
"""
        raw_line = "| Ông Nguyễn Thanh Tùng | Thành viên (miễn nhiệm ngày 25/04/2024) |"
        candidate = SimpleNamespace(
            id="candidate-1",
            valid_from=None,
            valid_to=date(2024, 4, 25),
            object=SimpleNamespace(canonical_name="Nguyễn Thanh Tùng"),
            attributes={"raw_line": raw_line, "role": "Thành viên (miễn nhiệm ngày 25/04/2024)"},
        )
        inspection = inspect_roster_table(content, "HAS_BOARD_MEMBER", chunk_id="c")
        self.assertIn("date_bearing_person_blocked", inspection.blockers)
        self.assertTrue(
            _date_bearing_person_rows_verified(
                content=content,
                predicate="HAS_BOARD_MEMBER",
                candidates=[candidate],
                inspection=inspection,
            )
        )

    def test_date_bearing_person_row_rejects_mismatched_stored_bound(self):
        content = """## HỘI ĐỒNG QUẢN TRỊ
| Họ và tên | Chức vụ |
| --- | --- |
| Ông Nguyễn Thanh Tùng | Thành viên (miễn nhiệm ngày 25/04/2024) |
## BAN ĐIỀU HÀNH
"""
        candidate = SimpleNamespace(
            id="candidate-1",
            valid_from=None,
            valid_to=date(2024, 4, 26),
            object=SimpleNamespace(canonical_name="Nguyễn Thanh Tùng"),
            attributes={
                "raw_line": "| Ông Nguyễn Thanh Tùng | Thành viên (miễn nhiệm ngày 25/04/2024) |",
                "role": "Thành viên (miễn nhiệm ngày 25/04/2024)",
            },
        )
        inspection = inspect_roster_table(content, "HAS_BOARD_MEMBER", chunk_id="c")
        self.assertFalse(
            _date_bearing_person_rows_verified(
                content=content,
                predicate="HAS_BOARD_MEMBER",
                candidates=[candidate],
                inspection=inspection,
            )
        )

    def test_stored_bound_without_literal_date_still_requires_exact_parser_bounds_and_role(self):
        content = """## HỘI ĐỒNG QUẢN TRỊ
| Họ và tên | Chức vụ |
| --- | --- |
| Ông Nguyễn Thanh Tùng | Thành viên |
## BAN ĐIỀU HÀNH
"""
        candidate = SimpleNamespace(
            id="candidate-1",
            valid_from=None,
            valid_to=date(2024, 4, 25),
            object=SimpleNamespace(canonical_name="Nguyễn Thanh Tùng"),
            attributes={"raw_line": "| Ông Nguyễn Thanh Tùng | Thành viên |", "role": "Sai vai trò"},
        )
        inspection = inspect_roster_table(content, "HAS_BOARD_MEMBER", chunk_id="c")
        self.assertFalse(
            _date_bearing_person_rows_verified(
                content=content,
                predicate="HAS_BOARD_MEMBER",
                candidates=[candidate],
                inspection=inspection,
            )
        )

    def test_malformed_stored_bound_is_not_treated_as_missing(self):
        content = """## HỘI ĐỒNG QUẢN TRỊ
| Họ và tên | Chức vụ |
| --- | --- |
| Ông Nguyễn Thanh Tùng | Thành viên |
## BAN ĐIỀU HÀNH
"""
        candidate = SimpleNamespace(
            id="candidate-1",
            valid_from=None,
            valid_to="not-a-date",
            object=SimpleNamespace(canonical_name="Nguyễn Thanh Tùng"),
            attributes={"raw_line": "| Ông Nguyễn Thanh Tùng | Thành viên |", "role": "Thành viên"},
        )
        inspection = inspect_roster_table(content, "HAS_BOARD_MEMBER", chunk_id="c")
        self.assertFalse(
            _date_bearing_person_rows_verified(
                content=content,
                predicate="HAS_BOARD_MEMBER",
                candidates=[candidate],
                inspection=inspection,
            )
        )

    def test_relation_review_emits_draftable_set_after_exact_dated_row_check(self):
        content = """BÁO CÁO TÀI CHÍNH NĂM 2024
**Hội đồng Quản trị**
| Họ và tên | Chức vụ |
| --- | --- |
| Ông Nguyễn Thanh Tùng | Thành viên độc lập (miễn nhiệm ngày 25 tháng 4 năm 2024) |
**Ban Tổng Giám đốc**
"""
        import hashlib

        chunk = SimpleNamespace(
            chunk_id="c" * 64,
            content=content,
            content_sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        )
        subject = SimpleNamespace(id="issuer-1", entity_type="issuer", review_status="pending", canonical_name="Issuer")
        obj = SimpleNamespace(entity_type="person", review_status="pending", canonical_name="Nguyễn Thanh Tùng")
        version = SimpleNamespace(
            version_id="sha256:" + "v" * 64,
            source_metadata={"company_name": "Issuer"},
            document=SimpleNamespace(report_type="annual_audited_financial_statement"),
        )
        candidate = SimpleNamespace(
            id="candidate-1",
            review_status="pending",
            predicate="HAS_BOARD_MEMBER",
            subject=subject,
            object=obj,
            source_version=SimpleNamespace(version_id=version.version_id),
            source_chunk=chunk,
            valid_from=None,
            valid_to=date(2024, 4, 25),
            attributes={
                "raw_line": "| Ông Nguyễn Thanh Tùng | Thành viên độc lập (miễn nhiệm ngày 25 tháng 4 năm 2024) |",
                "role": "Thành viên độc lập (miễn nhiệm ngày 25 tháng 4 năm 2024)",
            },
        )
        coverage = SimpleNamespace(
            subject=subject,
            predicate="HAS_BOARD_MEMBER",
            reporting_period_end=date(2024, 12, 31),
            extracted_cardinality=1,
            expected_cardinality=1,
        )
        relation_set, blockers = _relation_group_review(
            version=version,
            predicate="HAS_BOARD_MEMBER",
            period_end=date(2024, 12, 31),
            candidates=[candidate],
            chunks_by_id={chunk.chunk_id: chunk},
            coverage_by_key={("issuer-1", "HAS_BOARD_MEMBER", date(2024, 12, 31)): [coverage]},
        )
        self.assertEqual(blockers, [])
        self.assertIsNotNone(relation_set)

    def test_resignation_application_date_does_not_prove_effective_valid_to(self):
        content = """## HỘI ĐỒNG QUẢN TRỊ
| Họ và tên | Chức vụ |
| --- | --- |
| Ông Nguyễn Thanh Tùng | Đã nộp đơn từ nhiệm ngày 24/03/2025 |
## BAN ĐIỀU HÀNH
"""
        candidate = SimpleNamespace(
            id="candidate-1",
            valid_from=None,
            valid_to=date(2025, 3, 24),
            object=SimpleNamespace(canonical_name="Nguyễn Thanh Tùng"),
            attributes={
                "raw_line": "| Ông Nguyễn Thanh Tùng | Đã nộp đơn từ nhiệm ngày 24/03/2025 |",
                "role": "Đã nộp đơn từ nhiệm ngày 24/03/2025",
            },
        )
        inspection = inspect_roster_table(content, "HAS_BOARD_MEMBER", chunk_id="c")
        self.assertFalse(
            _date_bearing_person_rows_verified(
                content=content,
                predicate="HAS_BOARD_MEMBER",
                candidates=[candidate],
                inspection=inspection,
            )
        )

    def test_dismissal_from_date_does_not_prove_appointment_start(self):
        content = """## HỘI ĐỒNG QUẢN TRỊ
| Họ và tên | Chức vụ |
| --- | --- |
| Ông Nguyễn Thanh Tùng | Miễn nhiệm từ ngày 08/01/2024 |
## BAN ĐIỀU HÀNH
"""
        candidate = SimpleNamespace(
            id="candidate-1",
            valid_from=date(2024, 1, 8),
            valid_to=date(2024, 1, 8),
            object=SimpleNamespace(canonical_name="Nguyễn Thanh Tùng"),
            attributes={
                "raw_line": "| Ông Nguyễn Thanh Tùng | Miễn nhiệm từ ngày 08/01/2024 |",
                "role": "Miễn nhiệm từ ngày 08/01/2024",
            },
        )
        inspection = inspect_roster_table(content, "HAS_BOARD_MEMBER", chunk_id="c")
        self.assertFalse(
            _date_bearing_person_rows_verified(
                content=content,
                predicate="HAS_BOARD_MEMBER",
                candidates=[candidate],
                inspection=inspection,
            )
        )

    def test_truncated_roster_with_page_continuation_has_no_closing_boundary(self):
        content = """## HỘI ĐỒNG QUẢN TRỊ
| Họ và tên | Chức vụ |
| --- | --- |
| Ông Nguyễn Văn A | Chủ tịch |
<!-- page: 2; source: page_002.png -->
| Bà Trần Thị B | Thành viên |
"""
        result = inspect_roster_table(content, "HAS_BOARD_MEMBER")
        self.assertFalse(result.ok)
        self.assertIn("roster_closing_boundary_missing", result.blockers)

    def test_bmc_ancestor_remuneration_context_blocks_child_board_roster(self):
        content = """## THU NHẬP CỦA CÁC THÀNH VIÊN QUẢN LÝ CHỦ CHỐT QUÝ 1 NĂM 2026
### HỘI ĐỒNG QUẢN TRỊ
| Họ và tên | Chức vụ | ĐVT | Thù lao | Tiền lương |
| --- | --- | --- | ---: | ---: |
| Ông Nguyễn Văn A | Chủ tịch | VNĐ | 1 | 2 |
### BAN ĐIỀU HÀNH
"""
        result = inspect_roster_table(content, "HAS_BOARD_MEMBER")
        self.assertFalse(result.ok)
        self.assertIn("ancestor_remuneration_or_movement_context", result.blockers)
        self.assertIn("monetary_or_remuneration_column_header", result.blockers)


    def test_aware_vietnam_end_of_day(self):
        value = end_of_day_vietnam(date(2026, 3, 31))
        self.assertEqual(value.isoformat(), "2026-03-31T23:59:59.999999+07:00")
        self.assertIsNotNone(value.tzinfo)

    def test_publication_date_must_be_after_report_end_and_not_in_future(self):
        self.assertEqual(
            publication_date_sanity(date(2025, 12, 30), date(2025, 12, 31), today=date(2026, 9, 9)),
            (False, "disclosure_date_before_report_end"),
        )
        self.assertEqual(
            publication_date_sanity(date(2026, 9, 10), date(2025, 12, 31), today=date(2026, 9, 9)),
            (False, "disclosure_date_in_future"),
        )

    def test_temporal_gate_keeps_publication_sanity_blocker_when_period_is_valid(self):
        content = "BÁO CÁO TÀI CHÍNH NĂM 2025\nThông tin này đã được công bố vào ngày 30/12/2025."
        chunk = SimpleNamespace(version_id=1, ordinal=0, chunk_id="a", content=content)
        version = SimpleNamespace(
            document=SimpleNamespace(period_end=date(2025, 12, 31), report_type="annual_audited_financial_statement"),
        )
        _chunk, _published, blockers, _sentence, _context = _source_temporal(version, [chunk])
        self.assertIn("disclosure_date_before_report_end", blockers)

    def test_proposer_has_no_db_write_or_external_ai_path(self):
        source = (SCRIPTS / "propose_r3_source_reviews.py").read_text(encoding="utf-8")
        for forbidden in ("call_command", "requests", "openai", ".save(", ".create("):
            self.assertNotIn(forbidden, source)
        self.assertIn("SET TRANSACTION READ ONLY", source)

    def test_output_root_refuses_existing_audit_history(self):
        import tempfile

        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "prior-run"
            output.mkdir()
            (output / "readiness.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                _assert_fresh_output_dir(output)

    def test_emitted_plan_is_exact_review_plan_schema(self):
        content = "Thông tin này đã được công bố trên trang công ty vào ngày 31/03/2026."
        disclosure = SimpleNamespace(
            chunk_id="c" * 64,
            content=content,
            content_sha256="a" * 64,
        )
        document = SimpleNamespace(
            tenant_key="public",
            corpus_id="test-corpus",
            ticker="ASP",
            period_end=date(2026, 3, 31),
            report_type="quarterly_financial_statement",
        )
        version = SimpleNamespace(version_id="sha256:" + "b" * 64, document=document)
        plan = _make_plan(
            version=version,
            disclosure_chunk=disclosure,
            published_date=date(2026, 3, 31),
            relation_sets=[
                {
                    "predicate": "HAS_BOARD_MEMBER",
                    "reporting_period_end": "2026-03-31",
                    "chunk_id": "c" * 64,
                    "expected_cardinality": 1,
                    "relation_reason": "chunk:c; names=Ông A; literal_rows=1; candidates=1",
                    "completeness_reason": "chunk:c; names=Ông A; literal_rows=1; candidates=1",
                }
            ],
            issuer_name="Công ty ASP",
        )
        import json
        from jsonschema import Draft202012Validator, FormatChecker

        schema = json.loads(
            (Path(__file__).resolve().parents[1] / "contracts/ai_knowledge/v1/graph_review_plan.schema.json").read_text(encoding="utf-8")
        )
        errors = list(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(plan))
        self.assertEqual(errors, [])
        self.assertEqual(_plan_filename(plan), "ASP_" + "b" * 64 + ".json")
        self.assertEqual(plan["sources"][0]["official_url"], "urn:local-md:chunk:" + "c" * 64)


if __name__ == "__main__":
    unittest.main()
