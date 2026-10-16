"""Focused tests for G2-only role-obligation splitting."""

from datetime import date

from django.test import SimpleTestCase, override_settings
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.application.routing import ObligationCompiler
from ai_chat.domain.contracts import TurnRequest
from ai_chat.infrastructure.g2_test_snapshot_repository import (
    G2TestSnapshotRelationshipRepository,
    _business_code,
)


_POSITIVE = "Theo bảng VSH tại ngày 31/12/2025, ai là Tổng giám đốc và ai là kế toán trưởng?"


class G2MultiRoleObligationTests(SimpleTestCase):
    def _compile(self, text, tickers=("VSH",), *, enabled=True, known_as_of=None):
        request = TurnRequest(
            text=text,
            idempotency_key="g2-multi-role-test",
            ticker=tickers[0] if len(tickers) == 1 else None,
            known_as_of=known_as_of,
            context={"requested_tickers": tickers},
        )
        with override_settings(AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED=enabled):
            raw = ObligationCompiler().compile(request, tickers=tickers)
            normalized = normalize_obligations(request, raw)
        return raw, normalized

    def test_dated_same_issuer_pair_becomes_two_singleton_obligations(self):
        raw, normalized = self._compile(_POSITIVE)
        self.assertEqual(len(raw), 2)
        self.assertEqual(
            [item.relation_predicates for item in raw],
            [("HAS_EXECUTIVE",), ("HAS_CHIEF_ACCOUNTANT",)],
        )
        self.assertEqual([_business_code(item) for item in raw], ["QT02", "QT05"])
        self.assertEqual([item.entities for item in raw], [("VSH",), ("VSH",)])
        self.assertEqual([item.operation for item in raw], ["lookup", "lookup"])
        self.assertEqual(len(normalized), 2)
        self.assertEqual([item.relation_predicates for item in normalized], [
            ("HAS_EXECUTIVE",), ("HAS_CHIEF_ACCOUNTANT",),
        ])
        self.assertEqual(
            [item.requirements.qualitative_concept for item in normalized],
            ["executive_management", "chief_accountants"],
        )
        self.assertTrue(all(item.requirements is not None for item in normalized))

    def test_flag_off_preserves_the_existing_non_split_behavior(self):
        raw, _ = self._compile(_POSITIVE, enabled=False)
        self.assertEqual(len(raw), 1)
        self.assertEqual(raw[0].relation_predicates, ("HAS_EXECUTIVE",))

    def test_each_solo_role_keeps_the_existing_single_obligation(self):
        for text, predicate in (
            ("Theo bảng VSH tại ngày 31/12/2025, ai là Tổng giám đốc?", "HAS_EXECUTIVE"),
            ("Theo bảng VSH tại ngày 31/12/2025, ai là kế toán trưởng?", "HAS_CHIEF_ACCOUNTANT"),
        ):
            with self.subTest(predicate=predicate):
                raw, _ = self._compile(text)
                self.assertEqual(len(raw), 1)
                self.assertEqual(raw[0].relation_predicates, (predicate,))

    def test_solo_chief_accountant_uses_native_claim_concept(self):
        _, normalized = self._compile(
            "Theo bảng VSH, ai là kế toán trưởng tại ngày 31/12/2025?"
        )
        self.assertEqual(len(normalized), 1)
        self.assertEqual(normalized[0].requirements.qualitative_concept, "chief_accountants")

    def test_other_or_ambiguous_scopes_do_not_split(self):
        cases = (
            (_POSITIVE.replace("31/12/2025", "31/12/2025 và 30/11/2025"), ("VSH",)),
            (_POSITIVE, ("VSH", "FPT")),
            ("Có bao nhiêu người là Tổng giám đốc và kế toán trưởng của VSH tại ngày 31/12/2025?", ("VSH",)),
            ("Ai là Tổng giám đốc và ai là kế toán trưởng hiện tại của VSH tại ngày 31/12/2025?", ("VSH",)),
            ("Ai là Tổng giám đốc và ai là kế toán trưởng của VSH theo thông tin được biết đến ngày 31/12/2025?", ("VSH",)),
            ("Ai là Tổng giám đốc và ai là kế toán trưởng của VSH?", ("VSH",)),
        )
        for text, tickers in cases:
            with self.subTest(text=text):
                raw, _ = self._compile(text, tickers=tickers)
                self.assertEqual(len(raw), 1)
                self.assertEqual(set(raw[0].relation_predicates), {"HAS_EXECUTIVE", "HAS_CHIEF_ACCOUNTANT"})

    def test_split_shape_does_not_make_an_unseeded_issuer_supported(self):
        raw, _ = self._compile(_POSITIVE.replace("VSH", "TCB"), tickers=("TCB",))
        self.assertEqual([_business_code(item) for item in raw], ["QT02", "QT05"])
        self.assertTrue(all(not G2TestSnapshotRelationshipRepository._supported(item, "TCB") for item in raw))


class G2CrossIssuerRoleObligationTests(SimpleTestCase):
    original = (
        "Theo các bảng đã ghi nhận, HĐQT của FPT gồm những ai và "
        "kế toán trưởng của VSH tại ngày 31/12/2025 là ai?"
    )

    def _cross(self, text, *, enabled=True, known_as_of=None):
        request = TurnRequest(
            text=text,
            idempotency_key="g2-cross-issuer-role-test",
            known_as_of=known_as_of,
            context={"requested_tickers": ("FPT", "VSH")},
        )
        with override_settings(AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED=enabled):
            raw = ObligationCompiler().compile(request, tickers=("FPT", "VSH"))
            normalized = normalize_obligations(request, raw)
        return raw, normalized

    def _by_predicate(self, obligations):
        return {item.relation_predicates[0]: item for item in obligations}

    def test_original_cross_issuer_request_keeps_each_role_and_day_in_its_clause(self):
        raw, normalized = self._cross(self.original, known_as_of=date(2026, 10, 5))
        self.assertEqual(len(raw), 2)
        raw_by_role = self._by_predicate(raw)
        board = raw_by_role["HAS_BOARD_MEMBER"]
        chief = raw_by_role["HAS_CHIEF_ACCOUNTANT"]
        self.assertEqual(board.entities, ("FPT",))
        self.assertEqual(chief.entities, ("VSH",))
        self.assertNotIn("31/12/2025", board.query_text)
        self.assertIn("31/12/2025", chief.query_text)

        normalized_by_role = self._by_predicate(normalized)
        board_req = normalized_by_role["HAS_BOARD_MEMBER"].requirements
        chief_req = normalized_by_role["HAS_CHIEF_ACCOUNTANT"].requirements
        self.assertEqual(board_req.qualitative_concept, "board_of_directors")
        self.assertEqual(chief_req.qualitative_concept, "chief_accountants")
        self.assertIsNone(board_req.requested_period)
        self.assertEqual(board_req.requested_periods, ())
        self.assertEqual(chief_req.requested_period, date(2025, 12, 31))
        self.assertEqual(chief_req.requested_periods, (date(2025, 12, 31),))
        self.assertEqual(board_req.knowledge_as_of, date(2026, 10, 5))
        self.assertEqual(chief_req.knowledge_as_of, date(2026, 10, 5))
        self.assertEqual(chief_req.operation, "lookup")
        self.assertTrue(board_req.completeness_required)
        self.assertFalse(chief_req.completeness_required)

    def test_explicit_semicolon_and_reversed_clauses_keep_separate_goals(self):
        examples = (
            "Theo bảng HĐQT trong tài liệu FPT năm 2025, liệt kê các thành viên và vai trò; "
            "theo bảng điều hành VSH tại ngày 31/12/2025, ai là kế toán trưởng?",
            "Theo bảng VSH tại ngày 31/12/2025, ai là kế toán trưởng?; "
            "theo bảng HĐQT của FPT, gồm những ai?",
        )
        for text in examples:
            with self.subTest(text=text):
                raw, normalized = self._cross(text)
                self.assertEqual(len(raw), 2)
                raw_by_role = self._by_predicate(raw)
                self.assertEqual(raw_by_role["HAS_BOARD_MEMBER"].entities, ("FPT",))
                self.assertEqual(raw_by_role["HAS_CHIEF_ACCOUNTANT"].entities, ("VSH",))
                normalized_by_role = self._by_predicate(normalized)
                self.assertIsNone(normalized_by_role["HAS_BOARD_MEMBER"].requirements.requested_period)
                self.assertEqual(
                    normalized_by_role["HAS_CHIEF_ACCOUNTANT"].requirements.requested_period,
                    date(2025, 12, 31),
                )
                self.assertEqual(
                    normalized_by_role["HAS_CHIEF_ACCOUNTANT"].requirements.operation,
                    "lookup",
                )

    def test_global_day_is_not_rewritten_as_an_undated_board_request(self):
        raw, _ = self._cross(
            "Tại ngày 31/12/2025, HĐQT của FPT gồm những ai và "
            "kế toán trưởng của VSH là ai?"
        )
        self.assertFalse(any(item.obligation_id.startswith("relationship-g2-cross-") for item in raw))

        board_dated, _ = self._cross(
            "Theo bảng HĐQT của FPT tại ngày 31/12/2025, gồm những ai và "
            "kế toán trưởng của VSH là ai?"
        )
        self.assertFalse(any(item.obligation_id.startswith("relationship-g2-cross-") for item in board_dated))

        undated, _ = self._cross(
            "Theo bảng HĐQT của FPT gồm những ai và kế toán trưởng của VSH là ai?"
        )
        self.assertFalse(any(item.obligation_id.startswith("relationship-g2-cross-") for item in undated))

    def test_wrong_day_and_current_conflict_are_not_normalized_away(self):
        wrong_day, wrong_normalized = self._cross(
            self.original.replace("31/12/2025", "30/11/2025")
        )
        self.assertEqual(len(wrong_day), 2)
        wrong_by_role = self._by_predicate(wrong_normalized)
        self.assertIsNone(wrong_by_role["HAS_BOARD_MEMBER"].requirements.requested_period)
        self.assertEqual(
            wrong_by_role["HAS_CHIEF_ACCOUNTANT"].requirements.requested_period,
            date(2025, 11, 30),
        )
        current, _ = self._cross(
            self.original.replace("là ai?", "hiện tại là ai?")
        )
        self.assertFalse(any(item.obligation_id.startswith("relationship-g2-cross-") for item in current))

    def test_ambiguous_issuer_clause_and_cutoff_are_not_split(self):
        cases = (
            "Theo bảng FPT và VSH, HĐQT của FPT gồm những ai; "
            "kế toán trưởng của VSH tại ngày 31/12/2025 là ai?",
            "Theo các bảng đã ghi nhận, HĐQT của FPT gồm những ai và "
            "kế toán trưởng của VSH theo thông tin được biết đến ngày 31/12/2025 là ai?",
        )
        for text in cases:
            with self.subTest(text=text):
                raw, _ = self._cross(text)
                self.assertFalse(any(item.obligation_id.startswith("relationship-g2-cross-") for item in raw))

    def test_flag_off_keeps_combined_request_and_unknown_issuer_stays_unsupported(self):
        raw, _ = self._cross(self.original, enabled=False)
        self.assertFalse(any(item.obligation_id.startswith("relationship-g2-cross-") for item in raw))

        unknown_text = self.original.replace("VSH", "XYZ")
        request = TurnRequest(
            text=unknown_text,
            idempotency_key="g2-cross-issuer-unknown-test",
            context={"requested_tickers": ("FPT", "XYZ")},
        )
        with override_settings(AI_CHAT_G2_UI_TEST_SNAPSHOT_ENABLED=True):
            unknown = ObligationCompiler().compile(request, tickers=("FPT", "XYZ"))
        self.assertEqual(len(unknown), 2)
        unknown_chief = self._by_predicate(unknown)["HAS_CHIEF_ACCOUNTANT"]
        self.assertEqual(unknown_chief.entities, ("XYZ",))
        self.assertFalse(G2TestSnapshotRelationshipRepository._supported(unknown_chief, "XYZ"))
