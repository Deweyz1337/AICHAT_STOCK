from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Callable

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from clawdata.ssi_backfill.adjustments import aggregate_price_adjusting_terms, compute_group_adjustment
from clawdata.ssi_backfill.models import NormalizedCorporateAction


@dataclass(frozen=True)
class CorporateActionRow:
    symbol: str
    exright_date: date
    action_type: str
    cash_amount_vnd: Decimal | None
    stock_ratio: Decimal | None
    rights_ratio: Decimal | None
    rights_issue_price_vnd: Decimal | None
    parse_status: str = "parsed"


@dataclass(frozen=True)
class PrereferenceUpdate:
    symbol: str
    ic_prereference_close: Decimal
    source: str
    factor: Decimal
    exright_date: date | None
    audit_notes: str | None = None


class Command(BaseCommand):
    help = "Populate IC prereference close for latest/recent EOD rows."

    def add_arguments(self, parser):
        parser.add_argument("--date", type=date.fromisoformat, default=None)
        parser.add_argument("--lookahead-days", type=int, default=7)
        parser.add_argument("--max-next-session-gap-days", type=int, default=4)
        parser.add_argument("--repair-days", type=int, default=1)
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--write-db", action="store_true")

    def handle(self, *args, **options):
        write_db = bool(options["write_db"])
        dry_run = bool(options["dry_run"])
        if write_db and dry_run:
            raise CommandError("Use either --write-db or --dry-run, not both.")

        with connection.cursor() as cursor:
            latest_date = options["date"] or _resolve_latest_price_date(cursor)
            if latest_date is None:
                raise CommandError("No price_history row with close_price found.")
            target_dates = _target_dates(cursor, latest_date, max(int(options["repair_days"]), 1))

            total_identity = 0
            total_updates = 0
            total_reviews = 0
            for trading_date in target_dates:
                actions = _fetch_future_actions(cursor, trading_date, int(options["lookahead_days"]))
                actions = _filter_next_session_actions(
                    actions,
                    trading_date,
                    max_gap_days=int(options["max_next_session_gap_days"]),
                )
                closes = _fetch_latest_closes(cursor, trading_date, [action.symbol for action in actions])
                updates, reviews = _build_prereference_updates(actions, closes)
                if write_db:
                    total_identity += _reset_identity(cursor, trading_date)
                    total_updates += _write_updates(cursor, trading_date, updates)
                    total_reviews += _write_updates(cursor, trading_date, reviews)
                else:
                    total_identity += _count_identity_rows(cursor, trading_date)
                    total_updates += len(updates)
                    total_reviews += len(reviews)

            self.stdout.write(
                f"ic_prereference_close {'write' if write_db else 'dry-run'}: "
                f"dates={len(target_dates)} identity={total_identity} "
                f"updates={total_updates} needs_review={total_reviews}"
            )


def _resolve_latest_price_date(cursor) -> date | None:
    cursor.execute("""
        SELECT MAX(trading_date)
        FROM market_daily.price_history
        WHERE close_price IS NOT NULL
    """)
    row = cursor.fetchone()
    return row[0] if row else None


def _target_dates(cursor, latest_date: date, repair_days: int) -> list[date]:
    cursor.execute(
        """
        SELECT DISTINCT trading_date
        FROM market_daily.price_history
        WHERE trading_date <= %s
          AND close_price IS NOT NULL
        ORDER BY trading_date DESC
        LIMIT %s
        """,
        [latest_date, repair_days],
    )
    return sorted(row[0] for row in cursor.fetchall())


def _reset_identity(cursor, trading_date: date) -> int:
    cursor.execute(
        """
        UPDATE market_daily.price_history
        SET ic_prereference_close = close_price,
            ic_prereference_close_source = 'identity_close',
            ic_prereference_close_factor = 1.0,
            ic_prereference_close_exright_date = NULL,
            ic_prereference_close_computed_at = NOW()
        WHERE trading_date = %s
          AND close_price IS NOT NULL
        """,
        [trading_date],
    )
    return max(cursor.rowcount or 0, 0)


def _count_identity_rows(cursor, trading_date: date) -> int:
    cursor.execute(
        """
        SELECT COUNT(*)
        FROM market_daily.price_history
        WHERE trading_date = %s
          AND close_price IS NOT NULL
        """,
        [trading_date],
    )
    row = cursor.fetchone()
    return int(row[0] or 0) if row else 0


def _fetch_future_actions(cursor, trading_date: date, lookahead_days: int) -> list[CorporateActionRow]:
    cursor.execute(
        """
        SELECT symbol, exright_date, action_type, cash_amount_vnd, stock_ratio,
               rights_ratio, rights_issue_price_vnd, parse_status
        FROM tradingweb_events.corporate_action_normalized
        WHERE exright_date > %s
          AND exright_date <= %s + (%s || ' days')::interval
          AND is_price_adjusting = TRUE
          AND parse_status = 'parsed'
        ORDER BY symbol, exright_date, action_id
        """,
        [trading_date, trading_date, lookahead_days],
    )
    return [
        CorporateActionRow(
            symbol=str(row[0]).upper(),
            exright_date=row[1],
            action_type=row[2],
            cash_amount_vnd=_decimal_or_none(row[3]),
            stock_ratio=_decimal_or_none(row[4]),
            rights_ratio=_decimal_or_none(row[5]),
            rights_issue_price_vnd=_decimal_or_none(row[6]),
            parse_status=row[7] or "parsed",
        )
        for row in cursor.fetchall()
    ]


def _fetch_latest_closes(cursor, trading_date: date, symbols: list[str]) -> dict[str, Decimal]:
    if not symbols:
        return {}
    cursor.execute(
        """
        SELECT symbol, close_price
        FROM market_daily.price_history
        WHERE trading_date = %s
          AND symbol = ANY(%s)
          AND close_price IS NOT NULL
        """,
        [trading_date, sorted(set(symbols))],
    )
    return {str(row[0]).upper(): Decimal(str(row[1])) for row in cursor.fetchall()}


def _nearest_action_groups(actions: list[CorporateActionRow]) -> dict[tuple[str, date], list[CorporateActionRow]]:
    nearest_by_symbol: dict[str, date] = {}
    for action in actions:
        current = nearest_by_symbol.get(action.symbol)
        if current is None or action.exright_date < current:
            nearest_by_symbol[action.symbol] = action.exright_date

    groups: dict[tuple[str, date], list[CorporateActionRow]] = {}
    for action in actions:
        if nearest_by_symbol.get(action.symbol) == action.exright_date:
            groups.setdefault((action.symbol, action.exright_date), []).append(action)
    return groups


def _filter_next_session_actions(
    actions: list[CorporateActionRow],
    trading_date: date,
    *,
    max_gap_days: int,
) -> list[CorporateActionRow]:
    max_gap_days = max(max_gap_days, 1)
    return [
        action
        for action in actions
        if 0 < (action.exright_date - trading_date).days <= max_gap_days
    ]


def _build_prereference_updates(
    actions: list[CorporateActionRow],
    latest_closes: dict[str, Decimal],
    *,
    compute_adjustment_fn: Callable = compute_group_adjustment,
) -> tuple[list[PrereferenceUpdate], list[PrereferenceUpdate]]:
    updates: list[PrereferenceUpdate] = []
    reviews: list[PrereferenceUpdate] = []
    for (symbol, exright_date), grouped in _nearest_action_groups(actions).items():
        close_price = latest_closes.get(symbol)
        if close_price is None:
            continue
        normalized = [_to_normalized_action(action) for action in grouped]
        terms = aggregate_price_adjusting_terms(normalized)
        try:
            computation = compute_adjustment_fn(
                prev_adjusted_close_vnd=_price_to_vnd(close_price),
                cash_amount_vnd=terms.get("cash_amount_vnd"),
                stock_ratio=terms.get("stock_ratio"),
                rights_ratio=terms.get("rights_ratio"),
                rights_issue_price_vnd=terms.get("rights_issue_price_vnd"),
                future_cumulative_factor=Decimal("1"),
            )
            factor = Decimal(str(computation.single_event_factor))
        except Exception as exc:
            reviews.append(
                PrereferenceUpdate(
                    symbol=symbol,
                    ic_prereference_close=close_price,
                    source="needs_review",
                    factor=Decimal("1"),
                    exright_date=exright_date,
                    audit_notes=f"{type(exc).__name__}: {exc}",
                )
            )
            continue
        updates.append(
            PrereferenceUpdate(
                symbol=symbol,
                ic_prereference_close=close_price * factor,
                source="next_exdate_ca_preref",
                factor=factor,
                exright_date=exright_date,
            )
        )
    return updates, reviews


def _write_updates(cursor, trading_date: date, updates: list[PrereferenceUpdate]) -> int:
    count = 0
    for update in updates:
        cursor.execute(
            """
            UPDATE market_daily.price_history
            SET ic_prereference_close = %s,
                ic_prereference_close_source = %s,
                ic_prereference_close_factor = %s,
                ic_prereference_close_exright_date = %s,
                ic_prereference_close_computed_at = NOW()
            WHERE trading_date = %s
              AND symbol = %s
              AND close_price IS NOT NULL
            """,
            [
                float(update.ic_prereference_close),
                update.source,
                float(update.factor),
                update.exright_date,
                trading_date,
                update.symbol,
            ],
        )
        count += max(cursor.rowcount or 0, 0)
    return count


def _to_normalized_action(action: CorporateActionRow) -> NormalizedCorporateAction:
    return NormalizedCorporateAction(
        canonical_event_key=f"{action.symbol}:{action.exright_date}:{action.action_type}",
        symbol=action.symbol,
        action_type=action.action_type,
        source="ssi",
        parser_version="ic_prereference_v1",
        exright_date=action.exright_date,
        cash_amount_vnd=action.cash_amount_vnd,
        stock_ratio=action.stock_ratio,
        rights_ratio=action.rights_ratio,
        rights_issue_price_vnd=action.rights_issue_price_vnd,
        is_price_adjusting=True,
        parse_status=action.parse_status,
    )


def _price_to_vnd(close_price: Decimal) -> Decimal:
    return close_price * Decimal("1000") if close_price < Decimal("1000") else close_price


def _decimal_or_none(value) -> Decimal | None:
    return None if value is None else Decimal(str(value))
