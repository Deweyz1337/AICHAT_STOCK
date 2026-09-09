"""DB-free rules for the bounded issuer-context audit."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from audit_r3_issuer_context_front_body import (  # noqa: E402
    TICKERS,
    classify_identifier_context,
    context_conflicts,
    extract_issuer_context_codes,
)


class IssuerContextAuditTests(unittest.TestCase):
    def test_scans_issuer_context_but_not_investment_or_subsidiary_numbers(self):
        rows = extract_issuer_context_codes(
            "M.S.D.N: 5900288590\n"
            "Giấy phép đầu tư số 5900999999.\n"
            "Công ty con có MST 5900888888.\n"
            "GCNDKDN: 5900288566."
        )
        self.assertEqual([row["codes"] for row in rows], [["5900288590"], ["5900288566"]])

    def test_excludes_dependent_branch_registration_from_issuer_context(self):
        rows = extract_issuer_context_codes(
            "Công ty Cổ phần Thủy điện Miền Nam theo GCNĐKDN số 4103002486.\n"
            "Chi nhánh phụ thuộc của Công ty có GCNĐKDN số 0303416670-001."
        )
        self.assertEqual([row["codes"] for row in rows], [["4103002486"]])

    def test_excludes_other_limited_company_registration_from_issuer_context(self):
        self.assertEqual(
            extract_issuer_context_codes("M.S.D.N: 0300811802 - C.T.T.N.H.H"),
            [],
        )

    def test_front_body_multiple_codes_without_bridge_remain_unresolved(self):
        rows = [
            {"chunk_id": "front", "chunk_content_sha256": "a" * 64, "location": "front", "line_number": 1, "raw_line": "MST: 5900288590", "codes": ["5900288590"], "bridge_terms_present": False},
            {"chunk_id": "body", "chunk_content_sha256": "b" * 64, "location": "body", "line_number": 2, "raw_line": "GCNDKDN: 5900288566", "codes": ["5900288566"], "bridge_terms_present": False},
        ]
        self.assertEqual(
            classify_identifier_context("5900288590", rows),
            "unresolved_issuer_context_conflict",
        )
        self.assertEqual(len(context_conflicts(rows)), 1)

    def test_explicit_same_context_bridge_is_distinguished_without_clearing_arbitrary_codes(self):
        rows = [{
            "chunk_id": "body",
            "chunk_content_sha256": "a" * 64,
            "location": "body",
            "line_number": 1,
            "raw_line": "Thay đổi MST từ 0103025268 sang 0101376672.",
            "codes": ["0103025268", "0101376672"],
            "bridge_terms_present": True,
        }]
        self.assertEqual(
            classify_identifier_context("0101376672", rows),
            "explicit_historical_identifier_bridge",
        )

    def test_arbitrary_numbers_and_person_identity_are_out_of_scope(self):
        self.assertEqual(extract_issuer_context_codes("Ông Bùi Quang Minh sinh năm 1980."), [])
        self.assertNotIn("merge", str(context_conflicts([])).casefold())

    def test_quickscope_contains_requested_dated_roster_sources_but_not_tdw(self):
        self.assertEqual(
            TICKERS,
            ("CHP", "DLG", "SVT", "GHC", "GEG", "OGC", "ORS", "PC1", "SHP", "TIX2", "TMS", "TNI", "VFG", "VNG"),
        )
        self.assertNotIn("TDW", TICKERS)


if __name__ == "__main__":
    unittest.main()
