from typing import Any

from django.db import connection


def fetch_derivatives_overview(date: str | None = None) -> dict[str, Any]:
    """Single consolidated response for the Derivatives tab.

    Returns contract_header, basis_oi time series, contracts list,
    and foreign_flow in one response.
    """
    session_date = date or _fetch_latest_derivative_date()
    if session_date is None:
        return _empty_derivatives_response()

    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")

        # 1. All contracts for the latest date (for header + comparison table)
        contracts = _fetch_contracts(cursor, session_date)
        # Primary contract = highest volume
        contract_header = contracts[0] if contracts else None

        # 2. Basis & OI time series for primary contract
        primary_code = contract_header['contract_code'] if contract_header else None
        basis_oi = _fetch_basis_oi(cursor, primary_code) if primary_code else []

        # 3. Foreign flow for primary contract
        foreign_flow = _fetch_foreign_flow(cursor, primary_code) if primary_code else []

    return {
        'date': _date_to_string(session_date),
        'contract_header': contract_header,
        'contracts': contracts,
        'basis_oi': basis_oi,
        'foreign_flow': foreign_flow,
    }


def fetch_volume_profile(contract_code: str, date: str | None = None) -> dict[str, Any]:
    """On-demand volume profile data for a specific contract and date."""
    session_date = date or _fetch_latest_derivative_date()
    if session_date is None:
        return {'date': None, 'contract_code': contract_code, 'profile': []}

    sql = """
        SELECT price, buy_volume, sell_volume, unknown_volume,
               (buy_volume + sell_volume + COALESCE(unknown_volume, 0)) as total_volume
        FROM market_derivatives.derivative_volume_profile
        WHERE contract_code = %s AND trading_date = %s
        ORDER BY price
    """
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute(sql, [contract_code, session_date])
        columns = [col[0] for col in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    # Compute POC (Point of Control) — price with highest total volume
    poc_price = None
    max_vol = 0
    for r in rows:
        tv = float(r.get('total_volume') or 0)
        if tv > max_vol:
            max_vol = tv
            poc_price = float(r['price'])

    profile = [
        {
            'price': _number_to_float(r['price']),
            'buy_volume': _number_to_float(r['buy_volume']),
            'sell_volume': _number_to_float(r['sell_volume']),
            'total_volume': _number_to_float(r['total_volume']),
        }
        for r in rows
    ]

    return {
        'date': _date_to_string(session_date),
        'contract_code': contract_code,
        'poc_price': poc_price,
        'profile': profile,
    }


def fetch_statistics_dates() -> dict[str, Any]:
    """Return available dates across all data sources for the date picker."""
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")

        cursor.execute("""
            SELECT DISTINCT session_date FROM public.intraday_feature_daily ORDER BY session_date DESC
        """)
        intraday_dates = [_date_to_string(r[0]) for r in cursor.fetchall()]

        cursor.execute("""
            SELECT DISTINCT trading_date FROM market_daily.equity_trading_stats ORDER BY trading_date DESC
        """)
        trading_dates = [_date_to_string(r[0]) for r in cursor.fetchall()]

        cursor.execute("""
            SELECT DISTINCT trading_date FROM market_derivatives.derivative_daily_summary ORDER BY trading_date DESC
        """)
        derivative_dates = [_date_to_string(r[0]) for r in cursor.fetchall()]

    return {
        'intraday': intraday_dates,
        'trading': trading_dates,
        'derivatives': derivative_dates,
    }


# ---------------------------------------------------------------------------
# Internal fetchers
# ---------------------------------------------------------------------------

def _fetch_latest_derivative_date() -> Any:
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute('SELECT max(trading_date) FROM market_derivatives.derivative_daily_summary')
        row = cursor.fetchone()
    return row[0] if row else None


def _fetch_contracts(cursor, session_date) -> list[dict]:
    cursor.execute("""
        SELECT contract_code, close_price, reference_price,
               (close_price - reference_price) as change,
               CASE WHEN reference_price > 0
                    THEN (close_price - reference_price) / reference_price
                    ELSE NULL END as pct_change,
               volume, open_interest,
               foreign_buy_volume, foreign_sell_volume,
               (foreign_buy_volume - foreign_sell_volume) as foreign_net
        FROM market_derivatives.derivative_daily_summary
        WHERE trading_date = %s
        ORDER BY volume DESC
    """, [session_date])
    columns = [col[0] for col in cursor.description]
    return [
        {
            'contract_code': r['contract_code'],
            'close_price': _number_to_float(r['close_price']),
            'reference_price': _number_to_float(r['reference_price']),
            'change': _number_to_float(r['change']),
            'pct_change': _number_to_float(r['pct_change']),
            'volume': _number_to_float(r['volume']),
            'open_interest': _number_to_float(r['open_interest']),
            'foreign_buy': _number_to_float(r['foreign_buy_volume']),
            'foreign_sell': _number_to_float(r['foreign_sell_volume']),
            'foreign_net': _number_to_float(r['foreign_net']),
        }
        for r in (dict(zip(columns, row)) for row in cursor.fetchall())
    ]


def _fetch_basis_oi(cursor, contract_code: str) -> list[dict]:
    cursor.execute("""
        SELECT
            ds.trading_date,
            ds.close_price as futures_close,
            ds.open_interest,
            ds.volume,
            ph.close_price as vn30_spot,
            (ds.close_price - ph.close_price) as basis
        FROM market_derivatives.derivative_daily_summary ds
        LEFT JOIN market_daily.price_history ph
            ON ph.trading_date = ds.trading_date AND ph.symbol = 'VN30'
        WHERE ds.contract_code = %s
        ORDER BY ds.trading_date
    """, [contract_code])
    columns = [col[0] for col in cursor.description]
    return [
        {
            'date': _date_to_string(r['trading_date']),
            'futures_close': _number_to_float(r['futures_close']),
            'vn30_spot': _number_to_float(r['vn30_spot']),
            'basis': _number_to_float(r['basis']),
            'open_interest': _number_to_float(r['open_interest']),
            'volume': _number_to_float(r['volume']),
        }
        for r in (dict(zip(columns, row)) for row in cursor.fetchall())
    ]


def _fetch_foreign_flow(cursor, contract_code: str) -> list[dict]:
    cursor.execute("""
        SELECT trading_date, foreign_buy_volume, foreign_sell_volume,
               (foreign_buy_volume - foreign_sell_volume) as net
        FROM market_derivatives.derivative_daily_summary
        WHERE contract_code = %s
        ORDER BY trading_date
    """, [contract_code])
    columns = [col[0] for col in cursor.description]
    return [
        {
            'date': _date_to_string(r['trading_date']),
            'buy': _number_to_float(r['foreign_buy_volume']),
            'sell': _number_to_float(r['foreign_sell_volume']),
            'net': _number_to_float(r['net']),
        }
        for r in (dict(zip(columns, row)) for row in cursor.fetchall())
    ]


def _empty_derivatives_response() -> dict[str, Any]:
    return {
        'date': None,
        'contract_header': None,
        'contracts': [],
        'basis_oi': [],
        'foreign_flow': [],
    }


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------

def _date_to_string(value: Any) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, 'isoformat') else str(value)


def _number_to_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)
