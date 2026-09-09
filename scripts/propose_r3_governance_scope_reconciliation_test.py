"""DB-free tests for the bounded five-group governance reconciliation."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from propose_r3_governance_scope_reconciliation import (  # noqa: E402
    PROSPECTIVE_TARGET_SETS,
    TARGETS,
    candidate_role,
    pending_exclusion_reason,
)


class GovernanceScopeRuleTests(unittest.TestCase):
    def test_targets_are_exactly_the_five_deferred_groups(self):
        self.assertEqual(set(TARGETS), {"CHP", "VID", "SVT", "DLG", "MHC"})

    def test_accounting_roles_are_pending_only_exclusions(self):
        self.assertEqual(
            pending_exclusion_reason("Kế toán trưởng"),
            "literal_role_is_chief_accountant_not_executive",
        )
        self.assertEqual(
            pending_exclusion_reason("Trưởng phòng TC-KT kiêm Phụ trách kế toán"),
            "literal_role_is_finance_accounting_department_head_not_executive",
        )

    def test_board_chair_legal_representative_is_not_inferred_as_executive(self):
        self.assertEqual(
            pending_exclusion_reason("Chủ tịch HĐQT - Đại diện theo pháp luật của Công ty"),
            "literal_role_is_board_chair_legal_representative_not_executive",
        )

    def test_clear_executive_roles_are_not_excluded(self):
        for role in ("Tổng Giám đốc", "Phó Tổng Giám đốc", "Giám đốc đầu tư phát triển"):
            self.assertIsNone(pending_exclusion_reason(role))

    def test_candidate_role_uses_exact_raw_two_cell_row(self):
        class Candidate:
            attributes = {"raw_line": "| Ông Nguyễn Thế Nhật | Kế toán trưởng |"}

        self.assertEqual(candidate_role(Candidate()), "Kế toán trưởng")

    def test_scope_guard_does_not_include_agg_or_tdw_as_targets(self):
        self.assertNotIn("AGG", TARGETS)
        self.assertNotIn("TDW", TARGETS)

    def test_prospective_pdv_target_is_explicit_and_keeps_ktt_out_of_executive_scope(self):
        target = PROSPECTIVE_TARGET_SETS["pdv"]["PDV:2025-12-31"]
        self.assertEqual(target["predicate"], "HAS_EXECUTIVE")
        self.assertEqual(
            pending_exclusion_reason("Kế toán trưởng", target["predicate"]),
            "literal_role_is_chief_accountant_not_executive",
        )

    def test_board_secretary_only_is_excluded_but_secretary_member_is_not(self):
        self.assertEqual(
            pending_exclusion_reason("Thư ký Hội đồng Quản trị", "HAS_BOARD_MEMBER"),
            "literal_role_is_board_secretary_not_board_member",
        )
        self.assertIsNone(
            pending_exclusion_reason("Thư ký kiêm Thành viên HĐQT", "HAS_BOARD_MEMBER")
        )


if __name__ == "__main__":
    unittest.main()
