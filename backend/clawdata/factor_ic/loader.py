"""
Data loader: reads Postgres openclaw DB → panel DataFrames for factor engine.

Pattern follows moneyflow_queries.py: uses django.db.connection + raw SQL.
Reads from market_daily.price_history, market_daily.valuation_snapshot,
market_daily.equity_trading_stats, equity_core.stock_profile.
"""
from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd
from django.db import connection

logger = logging.getLogger(__name__)

# VN100 universe — 100 symbols on HOSE (com_group_code='VNINDEX' filtered by
# index membership). For v1, we use the current VN100 composition.
# This is loaded dynamically from the DB.


def load_universe(
    index_code: str = 'VN100',
    fallback_group: str = 'VNINDEX',
) -> list[str]:
    """Load universe symbols from DB.

    Priority:
      1. market_daily.index_components table (dynamic, if populated)
      2. STATIC_INDEX_GROUP_SYMBOLS from index_groups.py (curated list)
      3. stock_profile com_group_code (all stocks on exchange)
    """
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")

        # 1. Try index_components table (dynamic)
        try:
            cursor.execute("""
                SELECT DISTINCT symbol
                FROM market_daily.index_components
                WHERE index_code = %s
                ORDER BY symbol
            """, [index_code])
            symbols = [row[0] for row in cursor.fetchall()]
            if symbols:
                logger.info("Loaded %d symbols from index_components (%s)", len(symbols), index_code)
                return symbols
        except Exception:
            logger.debug("index_components table not available, falling back")

        # 2. Try static index group mapping (curated VN30/VN100/etc.)
        try:
            from clawdata.index_groups import STATIC_INDEX_GROUP_SYMBOLS
            static_symbols = list(STATIC_INDEX_GROUP_SYMBOLS.get(index_code, []))
            if static_symbols:
                logger.info("Loaded %d symbols from STATIC_INDEX_GROUP_SYMBOLS (%s)", len(static_symbols), index_code)
                return sorted(static_symbols)
        except ImportError:
            logger.debug("index_groups module not available, falling back")

        # 3. Final fallback: all HOSE stocks from stock_profile
        cursor.execute("""
            SELECT symbol
            FROM equity_core.stock_profile
            WHERE com_group_code = %s
            ORDER BY symbol
        """, [fallback_group])
        symbols = [row[0] for row in cursor.fetchall()]
        logger.info("Loaded %d symbols from stock_profile (%s)", len(symbols), fallback_group)
        return symbols


def load_panel(
    symbols: list[str],
    start_date: str | date | None = None,
    end_date: str | date | None = None,
) -> dict[str, pd.DataFrame]:
    """Load all input panels from Postgres.

    Returns dict keyed by input name:
      close, open, high, low, volume, amount, pe, pb, market_cap

    Each value is a DataFrame with index=trading_date, columns=symbol.

    Unit conventions (after load):
      - close, open, high, low: nghìn VND (kVND) — DB stores ÷1000
      - volume: shares (raw)
      - amount: **normalized to kVND** here (DB stores VND gốc)
        → so that VWAP = amount/volume matches price scale
      - pe, pb: ratio (raw)
      - market_cap: VND gốc (raw, not used in factor expressions)
    """
    if not symbols:
        return {}

    sym_list = list(symbols)
    date_clause = ""
    params: list[Any] = [sym_list]

    if start_date:
        date_clause += " AND ph.trading_date >= %s"
        params.append(start_date)
    if end_date:
        date_clause += " AND ph.trading_date <= %s"
        params.append(end_date)

    # 1) OHLCV from price_history (adjusted prices)
    logger.info("Loading OHLCV for %d symbols...", len(symbols))
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '120s'")
        cursor.execute(f"""
            SELECT
                ph.symbol,
                ph.trading_date,
                ph.open_price,
                COALESCE(ph.ic_prereference_close, ph.close_price) AS close_price,
                ph.high_price,
                ph.low_price,
                ph.volume
            FROM market_daily.price_history ph
            WHERE ph.symbol = ANY(%s)
            {date_clause}
            ORDER BY ph.trading_date, ph.symbol
        """, params)

        columns = ['symbol', 'trading_date', 'open', 'close', 'high', 'low', 'volume']
        rows = cursor.fetchall()

    if not rows:
        logger.warning("No OHLCV data found")
        return {}

    df_ohlcv = pd.DataFrame(rows, columns=columns)
    df_ohlcv['trading_date'] = pd.to_datetime(df_ohlcv['trading_date'])

    for col in ['open', 'close', 'high', 'low', 'volume']:
        df_ohlcv[col] = pd.to_numeric(df_ohlcv[col], errors='coerce')

    logger.info("OHLCV: %d rows, %s → %s",
                len(df_ohlcv),
                df_ohlcv['trading_date'].min().date(),
                df_ohlcv['trading_date'].max().date())

    # Pivot to panels
    panels = {}
    for col in ['open', 'close', 'high', 'low', 'volume']:
        panels[col] = df_ohlcv.pivot(
            index='trading_date', columns='symbol', values=col
        ).sort_index()

    # 2) Valuation from valuation_snapshot
    val_params: list[Any] = [sym_list]
    val_date_clause = ""
    if start_date:
        val_date_clause += " AND vs.trading_date >= %s"
        val_params.append(start_date)
    if end_date:
        val_date_clause += " AND vs.trading_date <= %s"
        val_params.append(end_date)

    logger.info("Loading valuation data...")
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '120s'")
        cursor.execute(f"""
            SELECT
                vs.symbol,
                vs.trading_date,
                vs.pe_ttm,
                vs.pb,
                vs.market_cap
            FROM market_daily.valuation_snapshot vs
            WHERE vs.symbol = ANY(%s)
            {val_date_clause}
            ORDER BY vs.trading_date, vs.symbol
        """, val_params)

        rows = cursor.fetchall()

    if rows:
        df_val = pd.DataFrame(rows, columns=['symbol', 'trading_date', 'pe', 'pb', 'market_cap'])
        df_val['trading_date'] = pd.to_datetime(df_val['trading_date'])
        for col in ['pe', 'pb', 'market_cap']:
            df_val[col] = pd.to_numeric(df_val[col], errors='coerce')

        logger.info("Valuation: %d rows, %s → %s",
                    len(df_val),
                    df_val['trading_date'].min().date(),
                    df_val['trading_date'].max().date())

        for col in ['pe', 'pb', 'market_cap']:
            panels[col] = df_val.pivot(
                index='trading_date', columns='symbol', values=col
            ).sort_index()
    else:
        logger.warning("No valuation data found")

    # 3) Amount from equity_trading_stats (for vwap)
    amt_params: list[Any] = [sym_list]
    amt_date_clause = ""
    if start_date:
        amt_date_clause += " AND ets.trading_date >= %s"
        amt_params.append(start_date)
    if end_date:
        amt_date_clause += " AND ets.trading_date <= %s"
        amt_params.append(end_date)

    logger.info("Loading trading stats (amount)...")
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '120s'")
        cursor.execute(f"""
            SELECT
                ets.symbol,
                ets.trading_date,
                ets.total_match_value
            FROM market_daily.equity_trading_stats ets
            WHERE ets.symbol = ANY(%s)
            {amt_date_clause}
            ORDER BY ets.trading_date, ets.symbol
        """, amt_params)

        rows = cursor.fetchall()

    if rows:
        df_amt = pd.DataFrame(rows, columns=['symbol', 'trading_date', 'amount'])
        df_amt['trading_date'] = pd.to_datetime(df_amt['trading_date'])
        df_amt['amount'] = pd.to_numeric(df_amt['amount'], errors='coerce')

        logger.info("Amount: %d rows, %s → %s",
                    len(df_amt),
                    df_amt['trading_date'].min().date(),
                    df_amt['trading_date'].max().date())

        panels['amount'] = df_amt.pivot(
            index='trading_date', columns='symbol', values='amount'
        ).sort_index()

        # CRITICAL: total_match_value is in VND but prices are in kVND (÷1000).
        # We use total_match_value (not total_value) because price_history.volume
        # is match-only — both sides must be consistent for VWAP = amount/volume.
        # Normalize amount to kVND so VWAP ≈ close_price.
        panels['amount'] = panels['amount'] / 1000.0
        logger.info("Amount normalized: VND → kVND (÷1000)")
    else:
        logger.warning("No amount data found — vwap factors will be skipped")

    # Align all panels to the same date index (union)
    all_dates = panels['close'].index
    for key in panels:
        if key == 'close':
            continue
        panels[key] = panels[key].reindex(index=all_dates, columns=panels['close'].columns)

    logger.info(
        "Panel ready: %d dates × %d symbols, inputs=%s",
        len(all_dates), len(panels['close'].columns), sorted(panels.keys()),
    )

    return panels


def load_industry_map(symbols: list[str]) -> dict[str, str]:
    """Load ICB L3 industry mapping for symbols.

    Returns dict[symbol -> icb_code_l3].
    """
    if not symbols:
        return {}

    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        cursor.execute("""
            SELECT symbol, icb_code_l3
            FROM equity_core.stock_profile
            WHERE symbol = ANY(%s)
        """, [list(symbols)])

        return {row[0]: (row[1] or 'UNK') for row in cursor.fetchall()}
