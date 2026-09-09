"""Focused, DB-free tests for candidate reconciliation rules."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from audit_r3_candidate_reconciliation import (  # noqa: E402
    POLICY_VERSION,
    classify_source_variant_case,
    exact_variant_hits,
    normalize_source_name,
    reconciliation_fingerprint,
    safe_actions_for_case,
    source_name_from_raw_line,
)


class CandidateReconciliationRuleTests(unittest.TestCase):
    def test_exact_variant_matching_does_not_treat_ban_tuan_thu_as_person_name(self):
        self.assertEqual(exact_variant_hits("Ban Tổng Giám đốc tuân thủ quy định", ("Tuân", "Tuấn")), {"Tuân"})

    def test_source_name_preserves_literal_diacritics(self):
        self.assertEqual(source_name_from_raw_line("| Ông Nguyễn Văn Tuấn | Tổng Giám đốc |"), "Nguyễn Văn Tuấn")
        self.assertEqual(normalize_source_name("Ông Nguyễn Văn Tuân"), "Nguyễn Văn Tuân")
        self.assertNotEqual(normalize_source_name("Ông Nguyễn Văn Tuân"), normalize_source_name("Ông Nguyễn Văn Tuấn"))

    def test_cross_period_spelling_is_not_canonical_entity_rename(self):
        records = [
            {"object_id": "e", "source_version_id": "v1", "source_chunk_id": "c1", "raw_line": "| Ông Nguyễn Văn Tuân | Thành viên |", "source_content": "| Ông Nguyễn Văn Tuân | Thành viên |", "source_chunk_sha256": ""},
            {"object_id": "e", "source_version_id": "v2", "source_chunk_id": "c2", "raw_line": "| Ông Nguyễn Văn Tuấn | Thành viên |", "source_content": "| Ông Nguyễn Văn Tuấn | Thành viên |", "source_chunk_sha256": ""},
        ]
        self.assertEqual(
            classify_source_variant_case(records, source_literal_variants={"Tuân", "Tuấn"}),
            "cross_period_source_spelling_disagreement",
        )

    def test_same_source_two_literals_is_possible_merge(self):
        records = [
            {"object_id": "e", "source_version_id": "v1", "source_chunk_id": "c1", "raw_line": "| Ông Nguyễn Văn Tuân | Thành viên |", "source_content": "| Ông Nguyễn Văn Tuân | Thành viên |", "source_chunk_sha256": ""},
            {"object_id": "e", "source_version_id": "v1", "source_chunk_id": "c1", "raw_line": "| Ông Nguyễn Văn Tuấn | Tổng Giám đốc |", "source_content": "| Ông Nguyễn Văn Tuấn | Tổng Giám đốc |", "source_chunk_sha256": ""},
        ]
        self.assertEqual(
            classify_source_variant_case(records, source_literal_variants={"Tuân", "Tuấn"}),
            "incorrect_entity_merge",
        )

    def test_missing_raw_line_is_stale_and_action_is_review_only(self):
        record = {"object_id": "e", "source_version_id": "v1", "source_chunk_id": "c1", "raw_line": "| Ông A |", "source_content": "other", "source_chunk_sha256": ""}
        self.assertEqual(classify_source_variant_case([record]), "rawextraction_stale")
        actions = safe_actions_for_case({"classification": "rawextraction_stale", "candidate_ids": ["c"]})
        self.assertEqual(actions[0]["action"], "stale_candidate_review")
        self.assertIsNotNone(actions[0]["command"])

    def test_fingerprint_includes_policy_version(self):
        row = {"candidate_id": "c", "object_id": "e", "predicate": "HAS_EXECUTIVE", "source_version_id": "v", "source_chunk_id": "ch"}
        self.assertNotEqual(reconciliation_fingerprint(row, policy_version=POLICY_VERSION), reconciliation_fingerprint(row, policy_version="changed"))

    def test_actions_never_offer_canonical_entity_overwrite_or_approval(self):
        actions = safe_actions_for_case({"classification": "cross_period_source_spelling_disagreement", "candidate_ids": ["c"]})
        encoded = str(actions).casefold()
        self.assertNotIn("canonical_name", encoded)
        self.assertNotIn(" decision': 'accepted", encoded)
        self.assertNotIn("approve", encoded)


if __name__ == "__main__":
    unittest.main()
