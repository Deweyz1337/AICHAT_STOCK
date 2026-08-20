from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from clawdata.management.commands.update_ic_prereference_close import (
    CorporateActionRow,
    _build_prereference_updates,
    _filter_next_session_actions,
    _nearest_action_groups,
)


class UpdateICPrereferenceCloseTests(SimpleTestCase):
    def test_filter_next_session_actions_keeps_only_near_future_exdates(self):
        actions = [
            _action("AAA", date(2026, 7, 1), cash_amount_vnd=Decimal("500")),
            _action("BBB", date(2026, 7, 7), cash_amount_vnd=Decimal("500")),
        ]

        filtered = _filter_next_session_actions(actions, date(2026, 6, 30), max_gap_days=4)

        self.assertEqual([action.symbol for action in filtered], ["AAA"])

    def test_nearest_action_groups_keep_only_nearest_exdate_per_symbol(self):
        actions = [
            _action("AAA", date(2026, 7, 2), cash_amount_vnd=Decimal("500")),
            _action("AAA", date(2026, 7, 1), cash_amount_vnd=Decimal("300")),
            _action("AAA", date(2026, 7, 1), stock_ratio=Decimal("0.1")),
            _action("BBB", date(2026, 7, 3), stock_ratio=Decimal("0.2")),
        ]

        groups = _nearest_action_groups(actions)

        self.assertEqual(sorted(groups), [("AAA", date(2026, 7, 1)), ("BBB", date(2026, 7, 3))])
        self.assertEqual(len(groups[("AAA", date(2026, 7, 1))]), 2)

    def test_identity_behavior_has_no_updates_when_no_future_actions(self):
        updates, reviews = _build_prereference_updates([], {"AAA": Decimal("100")})

        self.assertEqual(updates, [])
        self.assertEqual(reviews, [])

    def test_next_exdate_behavior_applies_single_event_factor(self):
        def compute_adjustment(**kwargs):
            return SimpleNamespace(single_event_factor=Decimal("0.95"))

        updates, reviews = _build_prereference_updates(
            [_action("AAA", date(2026, 7, 1), cash_amount_vnd=Decimal("500"))],
            {"AAA": Decimal("100")},
            compute_adjustment_fn=compute_adjustment,
        )

        self.assertEqual(reviews, [])
        self.assertEqual(len(updates), 1)
        update = updates[0]
        self.assertEqual(update.symbol, "AAA")
        self.assertEqual(update.ic_prereference_close, Decimal("95.00"))
        self.assertEqual(update.source, "next_exdate_ca_preref")
        self.assertEqual(update.factor, Decimal("0.95"))
        self.assertEqual(update.exright_date, date(2026, 7, 1))

    def test_safe_failure_marks_review_without_bogus_price(self):
        def compute_adjustment(**kwargs):
            raise ValueError("bad factor")

        updates, reviews = _build_prereference_updates(
            [_action("AAA", date(2026, 7, 1), rights_ratio=Decimal("0.1"))],
            {"AAA": Decimal("100")},
            compute_adjustment_fn=compute_adjustment,
        )

        self.assertEqual(updates, [])
        self.assertEqual(len(reviews), 1)
        review = reviews[0]
        self.assertEqual(review.symbol, "AAA")
        self.assertEqual(review.source, "needs_review")
        self.assertEqual(review.ic_prereference_close, Decimal("100"))


def _action(
    symbol: str,
    exright_date: date,
    *,
    cash_amount_vnd: Decimal | None = None,
    stock_ratio: Decimal | None = None,
    rights_ratio: Decimal | None = None,
) -> CorporateActionRow:
    return CorporateActionRow(
        symbol=symbol,
        exright_date=exright_date,
        action_type="cash_dividend" if cash_amount_vnd is not None else "stock_dividend",
        cash_amount_vnd=cash_amount_vnd,
        stock_ratio=stock_ratio,
        rights_ratio=rights_ratio,
        rights_issue_price_vnd=None,
        parse_status="parsed",
    )
