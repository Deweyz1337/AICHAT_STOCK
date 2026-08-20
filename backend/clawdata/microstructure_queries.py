from dataclasses import dataclass
from typing import Any

from django.db import connection


@dataclass(frozen=True)
class MicrostructureScannerParams:
    date: str | None = None
    flow_bias: str | None = None
    whale_bias: str | None = None
    liquidity_regime: str | None = None
    bigorder_limit: int = 20

    VALID_FLOW_BIAS = frozenset({'strong_buy', 'buy', 'balanced', 'sell', 'strong_sell'})
    VALID_WHALE_BIAS = frozenset({'accumulation', 'neutral', 'distribution'})
    VALID_LIQUIDITY_REGIME = frozenset({'normal', 'volatile', 'imbalanced', 'active'})

    @classmethod
    def from_query(cls, query: dict[str, Any]) -> 'MicrostructureScannerParams':
        flow_bias = _blank_to_none(query.get('flow_bias'))
        if flow_bias and flow_bias not in cls.VALID_FLOW_BIAS:
            raise ValueError(f'flow_bias must be one of: {", ".join(sorted(cls.VALID_FLOW_BIAS))}')
        whale_bias = _blank_to_none(query.get('whale_bias'))
        if whale_bias and whale_bias not in cls.VALID_WHALE_BIAS:
            raise ValueError(f'whale_bias must be one of: {", ".join(sorted(cls.VALID_WHALE_BIAS))}')
        liquidity_regime = _blank_to_none(query.get('liquidity_regime'))
        if liquidity_regime and liquidity_regime not in cls.VALID_LIQUIDITY_REGIME:
            raise ValueError(f'liquidity_regime must be one of: {", ".join(sorted(cls.VALID_LIQUIDITY_REGIME))}')
        return cls(
            date=_blank_to_none(query.get('date')),
            flow_bias=flow_bias,
            whale_bias=whale_bias,
            liquidity_regime=liquidity_regime,
        )


@dataclass(frozen=True)
class FlowBarsParams:
    symbol: str
    date: str | None = None

    @classmethod
    def from_query(cls, query: dict[str, Any]) -> 'FlowBarsParams':
        symbol = _blank_to_none(query.get('symbol'))
        if not symbol:
            raise ValueError('symbol is required')
        return cls(symbol=symbol.upper(), date=_blank_to_none(query.get('date')))


def fetch_microstructure_scanner(params: MicrostructureScannerParams) -> dict[str, Any]:
    """Single consolidated response for the Microstructure tab.

    Returns regime_summary, scanner_rows, bigorder_summary, and bigorder_top
    in one response to minimise round-trips.
    """
    session_date = params.date or _fetch_latest_intraday_date()
    if session_date is None:
        return _empty_scanner_response()

    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")

        # 1. Regime summary
        regime_summary = _fetch_regime_summary(cursor, session_date)

        # 2. Scanner rows (feature_daily JOIN agent_summary)
        scanner_rows = _fetch_scanner_rows(cursor, session_date, params)

        # 3. Big order summary + top orders
        bigorder_summary = _fetch_bigorder_summary(cursor, session_date)
        bigorder_top = _fetch_bigorder_top(cursor, session_date, params.bigorder_limit)

    return {
        'date': _date_to_string(session_date),
        'regime_summary': regime_summary,
        'scanner_rows': scanner_rows,
        'bigorder_summary': bigorder_summary,
        'bigorder_top': bigorder_top,
    }


def fetch_flow_bars(params: FlowBarsParams) -> dict[str, Any]:
    """On-demand 15-min bar data for a single symbol drill-down."""
    session_date = params.date or _fetch_latest_intraday_date()
    if session_date is None:
        return {'date': None, 'symbol': params.symbol, 'bars': []}

    sql = """
        SELECT bar_start, bar_size, ofi, buy_vol, sell_vol,
               buy_sell_ratio, vwap, trade_count,
               whale_score, vpin, kyle_lambda, realized_vol,
               flow_bias, coverage_ratio
        FROM public.intraday_feature_bar
        WHERE symbol = %s AND session_date = %s
        ORDER BY bar_start
    """
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute(sql, [params.symbol, session_date])
        columns = [col[0] for col in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    return {
        'date': _date_to_string(session_date),
        'symbol': params.symbol,
        'bars': [_adapt_bar_row(row) for row in rows],
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _fetch_latest_intraday_date() -> Any:
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute('SELECT max(session_date) FROM public.intraday_feature_daily')
        row = cursor.fetchone()
    return row[0] if row else None


def _fetch_regime_summary(cursor, session_date) -> dict[str, Any]:
    cursor.execute("""
        SELECT
            market_state, flow_bias, liquidity_regime,
            COUNT(*) as count
        FROM public.intraday_agent_summary_daily
        WHERE session_date = %s
        GROUP BY market_state, flow_bias, liquidity_regime
    """, [session_date])
    columns = [col[0] for col in cursor.description]
    raw_rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    market_state_counts: dict[str, int] = {}
    flow_bias_counts: dict[str, int] = {}
    liquidity_counts: dict[str, int] = {}

    for r in raw_rows:
        cnt = r['count']
        ms = r['market_state'] or 'unknown'
        fb = r['flow_bias'] or 'unknown'
        lr = r['liquidity_regime'] or 'unknown'
        market_state_counts[ms] = market_state_counts.get(ms, 0) + cnt
        flow_bias_counts[fb] = flow_bias_counts.get(fb, 0) + cnt
        liquidity_counts[lr] = liquidity_counts.get(lr, 0) + cnt

    return {
        'market_state': market_state_counts,
        'flow_bias': flow_bias_counts,
        'liquidity_regime': liquidity_counts,
    }


def _fetch_scanner_rows(cursor, session_date, params: MicrostructureScannerParams) -> list[dict]:
    clauses = ['f.session_date = %s']
    sql_params: list[Any] = [session_date]

    if params.flow_bias:
        clauses.append('a.flow_bias = %s')
        sql_params.append(params.flow_bias)
    if params.whale_bias:
        clauses.append('a.whale_bias = %s')
        sql_params.append(params.whale_bias)
    if params.liquidity_regime:
        clauses.append('a.liquidity_regime = %s')
        sql_params.append(params.liquidity_regime)

    where = ' AND '.join(clauses)

    sql = f"""
        SELECT
            f.symbol,
            f.ofi, f.buy_vol, f.sell_vol, f.buy_sell_ratio,
            f.vwap, f.trade_count, f.trade_intensity,
            f.large_order_share, f.whale_pressure,
            f.vpin, f.kyle_lambda, f.amihud,
            f.realized_vol, f.efficiency_ratio,
            f.morning_ofi, f.afternoon_ofi, f.last_30m_ofi, f.atc_ofi,
            f.coverage_ratio,
            a.market_state, a.flow_bias, a.whale_bias,
            a.liquidity_regime, a.risk_flags
        FROM public.intraday_feature_daily f
        JOIN public.intraday_agent_summary_daily a
            ON f.symbol = a.symbol AND f.session_date = a.session_date
        WHERE {where}
        ORDER BY ABS(f.ofi) DESC
    """
    cursor.execute(sql, sql_params)
    columns = [col[0] for col in cursor.description]
    rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    return [_adapt_scanner_row(r) for r in rows]


def _fetch_bigorder_summary(cursor, session_date) -> list[dict]:
    cursor.execute("""
        SELECT trade_type, match_type, COUNT(*) as count, SUM(total_value) as total_value
        FROM public.intraday_raw_bigorder
        WHERE session_date = %s
        GROUP BY trade_type, match_type
        ORDER BY trade_type, match_type
    """, [session_date])
    columns = [col[0] for col in cursor.description]
    return [
        {
            'trade_type': r['trade_type'],
            'side': r['match_type'],
            'count': r['count'],
            'total_value': _number_to_float(r['total_value']),
        }
        for r in (dict(zip(columns, row)) for row in cursor.fetchall())
    ]


def _fetch_bigorder_top(cursor, session_date, limit: int) -> list[dict]:
    cursor.execute("""
        SELECT symbol, trunc_time, match_price, match_vol, match_type,
               trade_type, total_value
        FROM public.intraday_raw_bigorder
        WHERE session_date = %s
        ORDER BY total_value DESC
        LIMIT %s
    """, [session_date, limit])
    columns = [col[0] for col in cursor.description]
    return [
        {
            'symbol': r['symbol'],
            'time': _date_to_string(r['trunc_time']),
            'price': _number_to_float(r['match_price']),
            'volume': _number_to_float(r['match_vol']),
            'side': r['match_type'],
            'trade_type': r['trade_type'],
            'value': _number_to_float(r['total_value']),
        }
        for r in (dict(zip(columns, row)) for row in cursor.fetchall())
    ]


def _adapt_scanner_row(row: dict) -> dict:
    return {
        'symbol': row.get('symbol'),
        'ofi': _number_to_float(row.get('ofi')),
        'buy_vol': _number_to_float(row.get('buy_vol')),
        'sell_vol': _number_to_float(row.get('sell_vol')),
        'buy_sell_ratio': _number_to_float(row.get('buy_sell_ratio')),
        'vwap': _number_to_float(row.get('vwap')),
        'trade_count': _number_to_int(row.get('trade_count')),
        'trade_intensity': _number_to_float(row.get('trade_intensity')),
        'large_order_share': _number_to_float(row.get('large_order_share')),
        'whale_pressure': _number_to_float(row.get('whale_pressure')),
        'vpin': _number_to_float(row.get('vpin')),
        'kyle_lambda': _number_to_float(row.get('kyle_lambda')),
        'amihud': _number_to_float(row.get('amihud')),
        'realized_vol': _number_to_float(row.get('realized_vol')),
        'efficiency_ratio': _number_to_float(row.get('efficiency_ratio')),
        'morning_ofi': _number_to_float(row.get('morning_ofi')),
        'afternoon_ofi': _number_to_float(row.get('afternoon_ofi')),
        'last_30m_ofi': _number_to_float(row.get('last_30m_ofi')),
        'atc_ofi': _number_to_float(row.get('atc_ofi')),
        'coverage_ratio': _number_to_float(row.get('coverage_ratio')),
        'market_state': row.get('market_state'),
        'flow_bias': row.get('flow_bias'),
        'whale_bias': row.get('whale_bias'),
        'liquidity_regime': row.get('liquidity_regime'),
        'risk_flags': row.get('risk_flags') or [],
    }


def _adapt_bar_row(row: dict) -> dict:
    return {
        'bar_start': _date_to_string(row.get('bar_start')),
        'bar_size': row.get('bar_size'),
        'ofi': _number_to_float(row.get('ofi')),
        'buy_vol': _number_to_float(row.get('buy_vol')),
        'sell_vol': _number_to_float(row.get('sell_vol')),
        'buy_sell_ratio': _number_to_float(row.get('buy_sell_ratio')),
        'vwap': _number_to_float(row.get('vwap')),
        'trade_count': _number_to_int(row.get('trade_count')),
        'whale_score': _number_to_float(row.get('whale_score')),
        'vpin': _number_to_float(row.get('vpin')),
        'kyle_lambda': _number_to_float(row.get('kyle_lambda')),
        'realized_vol': _number_to_float(row.get('realized_vol')),
        'flow_bias': row.get('flow_bias'),
        'coverage_ratio': _number_to_float(row.get('coverage_ratio')),
    }


def _empty_scanner_response() -> dict[str, Any]:
    return {
        'date': None,
        'regime_summary': {'market_state': {}, 'flow_bias': {}, 'liquidity_regime': {}},
        'scanner_rows': [],
        'bigorder_summary': [],
        'bigorder_top': [],
    }


# ---------------------------------------------------------------------------
# Shared utilities (mirrored from intraday_queries.py)
# ---------------------------------------------------------------------------

def _blank_to_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _date_to_string(value: Any) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, 'isoformat') else str(value)


def _number_to_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)


def _number_to_int(value: Any) -> int | None:
    if value is None:
        return None
    return int(float(value))
