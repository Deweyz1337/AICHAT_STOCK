from __future__ import annotations

from decimal import Decimal

from clawdata.ssi_backfill.adjustments import aggregate_price_adjusting_terms, compute_group_adjustment
from clawdata.ssi_backfill.psycopg_writers import _fetch_grouped_actions, _previous_price_ref, _price_to_vnd, connect


def main() -> None:
    with connect(None) as conn:
        symbols = [
            row[0]
            for row in conn.execute(
                """
                SELECT symbol
                FROM equity_core.stock_profile
                WHERE symbol IS NOT NULL
                  AND btrim(symbol) <> ''
                ORDER BY symbol
                """
            ).fetchall()
        ]
        for symbol in symbols:
            grouped = _fetch_grouped_actions(conn, symbol=symbol, date_from="2000-01-01", date_to="2026-06-06")
            future_cumulative_factor = Decimal("1")
            for exright_date in sorted(grouped.keys(), reverse=True):
                actions = grouped[exright_date]
                terms = aggregate_price_adjusting_terms(actions)
                price_ref = _previous_price_ref(conn, symbol=symbol, exright_date=exright_date)
                if not price_ref or not any(terms.get(key) for key in ("cash_amount_vnd", "stock_ratio", "rights_ratio")):
                    continue
                prev_date, close_price = price_ref
                try:
                    computation = compute_group_adjustment(
                        prev_adjusted_close_vnd=_price_to_vnd(close_price),
                        cash_amount_vnd=terms.get("cash_amount_vnd"),
                        stock_ratio=terms.get("stock_ratio"),
                        rights_ratio=terms.get("rights_ratio"),
                        rights_issue_price_vnd=terms.get("rights_issue_price_vnd"),
                        future_cumulative_factor=future_cumulative_factor,
                    )
                except Exception as exc:
                    print("FACTOR_FAILURE")
                    print(f"symbol={symbol}")
                    print(f"exright_date={exright_date}")
                    print(f"prev_trading_date={prev_date}")
                    print(f"prev_close={close_price}")
                    print(f"future_cumulative_factor={future_cumulative_factor}")
                    print(f"terms={terms}")
                    print(f"error={type(exc).__name__}: {exc}")
                    for action in actions:
                        print(
                            "action="
                            f"id={getattr(action, 'action_id', None)} "
                            f"type={action.action_type} "
                            f"title={action.event_title!r} "
                            f"cash={action.cash_amount_vnd} "
                            f"stock={action.stock_ratio} "
                            f"rights={action.rights_ratio} "
                            f"issue_price={action.rights_issue_price_vnd}"
                        )
                    return
                future_cumulative_factor = computation.cumulative_factor_after_event
    print("NO_FACTOR_FAILURE")


if __name__ == "__main__":
    main()
