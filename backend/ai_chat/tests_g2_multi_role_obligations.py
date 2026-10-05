"""Focused tests for the G2-only split of one dated, same-issuer two-role ask."""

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
