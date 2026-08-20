from typing import Any

from django.db import connection

HOSE_GROUP_CODE = 'VNINDEX'
SECTOR_MARKET_SCOPE = 'HOSE'
FLOW_MARKET_SCOPE = 'ALL'


def fetch_moneyflow_overview(date: str | None = None) -> dict[str, Any]:
    """Single consolidated response for the Money Flow tab.

    Returns summary_kpi, trend, top_foreign, top_proprietary, and confluence
    in one response.
    """
    session_date = date or _fetch_latest_trading_date()
    if session_date is None:
        return _empty_moneyflow_response()

    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")

        summary_kpi = _fetch_summary_kpi(cursor, session_date)
        trend = _fetch_flow_trend(cursor)
        top_foreign_buy = _fetch_top_foreign(cursor, session_date, direction='buy')
        top_foreign_sell = _fetch_top_foreign(cursor, session_date, direction='sell')
        top_proprietary_buy = _fetch_top_proprietary(cursor, session_date, side='BUY')
        top_proprietary_sell = _fetch_top_proprietary(cursor, session_date, side='SELL')
        confluence = _fetch_confluence(cursor, session_date)

    return {
        'date': _date_to_string(session_date),
        'summary_kpi': summary_kpi,
        'trend': trend,
        'top_foreign_buy': top_foreign_buy,
        'top_foreign_sell': top_foreign_sell,
        'top_proprietary_buy': top_proprietary_buy,
        'top_proprietary_sell': top_proprietary_sell,
        'confluence': confluence,
    }


def fetch_moneyflow_dates(limit: int = 30) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute("""
            SELECT DISTINCT e.trading_date
            FROM market_daily.equity_trading_stats e
            JOIN equity_core.stock_profile sp ON sp.symbol = e.symbol
            WHERE sp.com_group_code = %s
            ORDER BY e.trading_date DESC
            LIMIT %s
        """, [HOSE_GROUP_CODE, limit])
        dates = [_date_to_string(row[0]) for row in cursor.fetchall()]

    return {
        'market_scope': SECTOR_MARKET_SCOPE,
        'dates': dates,
        'latest_date': dates[0] if dates else None,
    }


def fetch_sector_moneyflow(date: str | None = None) -> dict[str, Any]:
    session_date = date or _fetch_latest_hose_trading_date()
    if session_date is None:
        return {'date': None, 'market_scope': SECTOR_MARKET_SCOPE, 'rows': []}

    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        cursor.execute("""
            WITH latest_ratios AS (
                SELECT DISTINCT ON (symbol)
                    symbol,
                    market_cap
                FROM equity_ratios.stock_ratios
                WHERE frequency = 'quarter'
                ORDER BY symbol, year DESC, period DESC
            ),
            base AS (
                SELECT
                    e.symbol,
                    e.pct_price_change,
                    e.total_value,
                    e.foreign_buy_value,
                    e.foreign_sell_value,
                    COALESCE(val.market_cap, rat.market_cap, 0) AS market_cap,
                    sp.icb_code_l3,
                    COALESCE(icb.name_vi, i.icb_name, sp.icb_code_l3, 'Unknown') AS industry_name,
                    icb.name_en AS industry_name_en,
                    icb.name_zh_cn AS industry_name_cn,
                    icb.name_zh_tw AS industry_name_tw
                FROM market_daily.equity_trading_stats e
                JOIN equity_core.stock_profile sp ON sp.symbol = e.symbol
                LEFT JOIN market_daily.valuation_snapshot val
                    ON val.symbol = e.symbol AND val.trading_date = e.trading_date
                LEFT JOIN latest_ratios rat ON rat.symbol = e.symbol
                LEFT JOIN equity_core.icb_industry i
                    ON i.icb_code = sp.icb_code_l3 AND i.icb_level = 3
                LEFT JOIN tradingweb_ref.icb_i18n icb
                    ON icb.icb_code = sp.icb_code_l3 AND icb.icb_level = 3
                WHERE e.trading_date = %s
                  AND sp.com_group_code = %s
            )
            SELECT
                icb_code_l3 AS icb_code,
                industry_name,
                MAX(industry_name_en) AS industry_name_en,
                MAX(industry_name_cn) AS industry_name_cn,
                MAX(industry_name_tw) AS industry_name_tw,
                COUNT(*) AS symbol_count,
                SUM(total_value) AS total_value,
                SUM(foreign_buy_value) AS foreign_buy,
                SUM(foreign_sell_value) AS foreign_sell,
                SUM(foreign_buy_value - foreign_sell_value) AS foreign_net,
                SUM(market_cap) AS market_cap,
                SUM(CASE WHEN pct_price_change > 0 THEN total_value ELSE 0 END) AS up_value,
                SUM(CASE WHEN pct_price_change = 0 THEN total_value ELSE 0 END) AS flat_value,
                SUM(CASE WHEN pct_price_change < 0 THEN total_value ELSE 0 END) AS down_value,
                SUM(pct_price_change * market_cap) / NULLIF(SUM(market_cap), 0) AS weighted_pct_change
            FROM base
            GROUP BY icb_code_l3, industry_name
            -- Note: industry_name_en/cn/tw use MAX() since they're constant per icb_code_l3
            ORDER BY total_value DESC NULLS LAST
        """, [session_date, HOSE_GROUP_CODE])
        columns = [col[0] for col in cursor.description]
        rows = [_sector_row(dict(zip(columns, row))) for row in cursor.fetchall()]

    return {
        'date': _date_to_string(session_date),
        'market_scope': SECTOR_MARKET_SCOPE,
        'note': 'Current dataset is limited to HOSE symbols.',
        'rows': rows,
    }


def fetch_sector_moneyflow_detail(date: str | None, icb_code: str | None) -> dict[str, Any]:
    session_date = date or _fetch_latest_hose_trading_date()
    if session_date is None or not icb_code:
        return {
            'date': _date_to_string(session_date),
            'market_scope': SECTOR_MARKET_SCOPE,
            'icb_code': icb_code,
            'rows': [],
        }

    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        cursor.execute("""
            SELECT
                e.symbol,
                COALESCE(ci.name_vi, sp.organ_short_name, sp.organ_name, e.symbol) AS company_name,
                ci.name_en AS company_name_en,
                ci.name_zh_cn AS company_name_cn,
                ci.name_zh_tw AS company_name_tw,
                e.pct_price_change,
                e.total_volume,
                e.total_value,
                e.foreign_buy_value AS foreign_buy,
                e.foreign_sell_value AS foreign_sell,
                e.foreign_buy_value - e.foreign_sell_value AS foreign_net
            FROM market_daily.equity_trading_stats e
            JOIN equity_core.stock_profile sp ON sp.symbol = e.symbol
            LEFT JOIN tradingweb_ref.company_i18n ci ON ci.ticker = e.symbol
            WHERE e.trading_date = %s
              AND sp.com_group_code = %s
              AND sp.icb_code_l3 = %s
            ORDER BY ABS(e.foreign_buy_value - e.foreign_sell_value) DESC NULLS LAST,
                     e.total_value DESC NULLS LAST
        """, [session_date, HOSE_GROUP_CODE, icb_code])
        columns = [col[0] for col in cursor.description]
        rows = [_stock_flow_row(dict(zip(columns, row))) for row in cursor.fetchall()]

    return {
        'date': _date_to_string(session_date),
        'market_scope': SECTOR_MARKET_SCOPE,
        'icb_code': icb_code,
        'rows': rows,
    }


def fetch_foreign_moneyflow(date: str | None = None, limit: int = 10) -> dict[str, Any]:
    session_date = date or _fetch_latest_trading_date()
    if session_date is None:
        return _empty_top_flow_response(FLOW_MARKET_SCOPE)

    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        summary = _fetch_foreign_hose_summary(cursor, session_date)
        top_buy = _fetch_foreign_hose_top(cursor, session_date, direction='buy', limit=limit)
        top_sell = _fetch_foreign_hose_top(cursor, session_date, direction='sell', limit=limit)

    return {
        'date': _date_to_string(session_date),
        'market_scope': FLOW_MARKET_SCOPE,
        'summary': summary,
        'top_buy': top_buy,
        'top_sell': top_sell,
    }


def fetch_proprietary_moneyflow(date: str | None = None, limit: int = 10) -> dict[str, Any]:
    session_date = date or _fetch_latest_proprietary_trading_date()
    if session_date is None:
        return _empty_top_flow_response(FLOW_MARKET_SCOPE)

    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        cursor.execute("""
            SELECT total_buy_value, total_sell_value, net_value,
                   total_buy_volume, total_sell_volume, net_volume
            FROM market_daily.proprietary_trading_daily
            WHERE trading_date = %s AND market = %s
            LIMIT 1
        """, [session_date, FLOW_MARKET_SCOPE])
        row = cursor.fetchone()
        summary = {
            'total_buy': _number_to_float(row[0]) if row else None,
            'total_sell': _number_to_float(row[1]) if row else None,
            'net': _number_to_float(row[2]) if row else None,
            'total_buy_volume': _number_to_float(row[3]) if row else None,
            'total_sell_volume': _number_to_float(row[4]) if row else None,
            'net_volume': _number_to_float(row[5]) if row else None,
        }
        top_buy = _fetch_proprietary_top(cursor, session_date, side='BUY', limit=limit)
        top_sell = _fetch_proprietary_top(cursor, session_date, side='SELL', limit=limit)

    return {
        'date': _date_to_string(session_date),
        'market_scope': FLOW_MARKET_SCOPE,
        'note': 'Proprietary stock rows use source-provided top lists, not full symbol-level coverage.',
        'summary': summary,
        'top_buy': top_buy,
        'top_sell': top_sell,
    }


# ---------------------------------------------------------------------------
# Internal fetchers
# ---------------------------------------------------------------------------

def _fetch_latest_trading_date() -> Any:
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute('SELECT max(trading_date) FROM market_daily.equity_trading_stats')
        row = cursor.fetchone()
    return row[0] if row else None


def _fetch_latest_hose_trading_date() -> Any:
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute("""
            SELECT MAX(e.trading_date)
            FROM market_daily.equity_trading_stats e
            JOIN equity_core.stock_profile sp ON sp.symbol = e.symbol
            WHERE sp.com_group_code = %s
        """, [HOSE_GROUP_CODE])
        row = cursor.fetchone()
    return row[0] if row else None


def _fetch_latest_proprietary_trading_date() -> Any:
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute("""
            SELECT MAX(trading_date)
            FROM market_daily.proprietary_trading_daily
            WHERE market = %s
        """, [FLOW_MARKET_SCOPE])
        row = cursor.fetchone()
    return row[0] if row else None


def _fetch_summary_kpi(cursor, session_date) -> dict[str, Any]:
    # Foreign aggregate
    cursor.execute("""
        SELECT
            SUM(foreign_buy_value) as total_foreign_buy,
            SUM(foreign_sell_value) as total_foreign_sell,
            SUM(foreign_buy_value - foreign_sell_value) as foreign_net,
            COUNT(CASE WHEN foreign_buy_value > foreign_sell_value THEN 1 END) as net_buy_count,
            COUNT(*) as total_stocks
        FROM market_daily.equity_trading_stats
        WHERE trading_date = %s
    """, [session_date])
    row = cursor.fetchone()
    foreign = {
        'total_buy': _number_to_float(row[0]),
        'total_sell': _number_to_float(row[1]),
        'net': _number_to_float(row[2]),
        'net_buy_count': row[3],
        'total_stocks': row[4],
    }

    # Proprietary aggregate
    cursor.execute("""
        SELECT net_value, total_buy_value, total_sell_value
        FROM market_daily.proprietary_trading_daily
        WHERE trading_date = %s AND market = 'ALL'
        LIMIT 1
    """, [session_date])
    prop_row = cursor.fetchone()
    proprietary = {
        'net': _number_to_float(prop_row[0]) if prop_row else None,
        'total_buy': _number_to_float(prop_row[1]) if prop_row else None,
        'total_sell': _number_to_float(prop_row[2]) if prop_row else None,
    }

    # Wolf aggregate (from bigorder if same date has intraday data)
    cursor.execute("""
        SELECT
            SUM(CASE WHEN trade_type = 'wolf' AND match_type = 'b' THEN total_value ELSE 0 END) as wolf_buy,
            SUM(CASE WHEN trade_type = 'wolf' AND match_type = 's' THEN total_value ELSE 0 END) as wolf_sell
        FROM public.intraday_raw_bigorder
        WHERE session_date = %s
    """, [session_date])
    wolf_row = cursor.fetchone()
    wolf = {
        'buy': _number_to_float(wolf_row[0]) if wolf_row else None,
        'sell': _number_to_float(wolf_row[1]) if wolf_row else None,
        'net': _number_to_float((wolf_row[0] or 0) - (wolf_row[1] or 0)) if wolf_row else None,
    }

    return {
        'foreign': foreign,
        'proprietary': proprietary,
        'wolf': wolf,
    }


def _fetch_flow_trend(cursor) -> list[dict]:
    cursor.execute("""
        SELECT
            e.trading_date,
            SUM(e.foreign_buy_value - e.foreign_sell_value) as foreign_net,
            p.net_value as proprietary_net,
            ph.close_price as vn_index
        FROM market_daily.equity_trading_stats e
        LEFT JOIN market_daily.proprietary_trading_daily p
            ON p.trading_date = e.trading_date AND p.market = 'ALL'
        LEFT JOIN market_daily.price_history ph
            ON ph.trading_date = e.trading_date AND ph.symbol = 'VNINDEX'
        GROUP BY e.trading_date, p.net_value, ph.close_price
        ORDER BY e.trading_date
    """)
    columns = [col[0] for col in cursor.description]
    return [
        {
            'date': _date_to_string(r['trading_date']),
            'foreign_net': _number_to_float(r['foreign_net']),
            'proprietary_net': _number_to_float(r['proprietary_net']),
            'vn_index': _number_to_float(r['vn_index']),
        }
        for r in (dict(zip(columns, row)) for row in cursor.fetchall())
    ]


def _fetch_top_foreign(cursor, session_date, direction: str, limit: int = 10) -> list[dict]:
    order = 'DESC' if direction == 'buy' else 'ASC'
    cursor.execute(f"""
        SELECT symbol, foreign_buy_value, foreign_sell_value,
               (foreign_buy_value - foreign_sell_value) as net,
               price_change, pct_price_change,
               total_volume, total_value
        FROM market_daily.equity_trading_stats
        WHERE trading_date = %s
        ORDER BY (foreign_buy_value - foreign_sell_value) {order}
        LIMIT %s
    """, [session_date, limit])
    columns = [col[0] for col in cursor.description]
    return [
        {
            'symbol': r['symbol'],
            'foreign_buy': _number_to_float(r['foreign_buy_value']),
            'foreign_sell': _number_to_float(r['foreign_sell_value']),
            'net': _number_to_float(r['net']),
            'price_change': _number_to_float(r['price_change']),
            'pct_change': _number_to_float(r['pct_price_change']),
            'total_volume': _number_to_float(r['total_volume']),
            'total_value': _number_to_float(r['total_value']),
        }
        for r in (dict(zip(columns, row)) for row in cursor.fetchall())
    ]


def _fetch_top_proprietary(cursor, session_date, side: str, limit: int = 10) -> list[dict]:
    cursor.execute("""
        SELECT symbol, rank, total_value, total_volume,
               match_price, ref_price
        FROM market_daily.proprietary_trading_top_daily
        WHERE trading_date = %s AND side = %s AND exchange = 'ALL'
        ORDER BY rank
        LIMIT %s
    """, [session_date, side, limit])
    columns = [col[0] for col in cursor.description]
    return [
        {
            'symbol': r['symbol'],
            'rank': r['rank'],
            'value': _number_to_float(r['total_value']),
            'volume': _number_to_float(r['total_volume']),
            'match_price': _number_to_float(r['match_price']),
            'ref_price': _number_to_float(r['ref_price']),
        }
        for r in (dict(zip(columns, row)) for row in cursor.fetchall())
    ]


def _fetch_foreign_hose_summary(cursor, session_date) -> dict[str, Any]:
    cursor.execute("""
        SELECT
            SUM(e.foreign_buy_value) AS total_buy,
            SUM(e.foreign_sell_value) AS total_sell,
            SUM(e.foreign_buy_value - e.foreign_sell_value) AS net,
            SUM(e.foreign_buy_volume) AS total_buy_volume,
            SUM(e.foreign_sell_volume) AS total_sell_volume,
            SUM(e.foreign_buy_volume - e.foreign_sell_volume) AS net_volume,
            COUNT(CASE WHEN e.foreign_buy_value > e.foreign_sell_value THEN 1 END) AS net_buy_count,
            COUNT(*) AS total_stocks
        FROM market_daily.equity_trading_stats e
        WHERE e.trading_date = %s
    """, [session_date])
    row = cursor.fetchone()
    return {
        'total_buy': _number_to_float(row[0]) if row else None,
        'total_sell': _number_to_float(row[1]) if row else None,
        'net': _number_to_float(row[2]) if row else None,
        'total_buy_volume': _number_to_float(row[3]) if row else None,
        'total_sell_volume': _number_to_float(row[4]) if row else None,
        'net_volume': _number_to_float(row[5]) if row else None,
        'net_buy_count': row[6] if row else 0,
        'total_stocks': row[7] if row else 0,
    }


def _fetch_foreign_hose_top(cursor, session_date, direction: str, limit: int = 10) -> list[dict]:
    order = 'DESC' if direction == 'buy' else 'ASC'
    cursor.execute(f"""
        SELECT
            e.symbol,
            COALESCE(ci.name_vi, sp.organ_short_name, sp.organ_name, e.symbol) AS company_name,
            ci.name_en AS company_name_en,
            ci.name_zh_cn AS company_name_cn,
            ci.name_zh_tw AS company_name_tw,
            e.foreign_buy_value AS buy_value,
            e.foreign_sell_value AS sell_value,
            e.foreign_buy_value - e.foreign_sell_value AS net_value,
            e.foreign_buy_volume AS buy_volume,
            e.foreign_sell_volume AS sell_volume,
            e.foreign_buy_volume - e.foreign_sell_volume AS net_volume,
            e.pct_price_change,
            e.total_value
        FROM market_daily.equity_trading_stats e
        LEFT JOIN equity_core.stock_profile sp ON sp.symbol = e.symbol
        LEFT JOIN tradingweb_ref.company_i18n ci ON ci.ticker = e.symbol
        WHERE e.trading_date = %s
        ORDER BY (e.foreign_buy_value - e.foreign_sell_value) {order} NULLS LAST
        LIMIT %s
    """, [session_date, limit])
    columns = [col[0] for col in cursor.description]
    return [_top_flow_row(dict(zip(columns, row))) for row in cursor.fetchall()]


def _fetch_proprietary_top(cursor, session_date, side: str, limit: int = 10) -> list[dict]:
    cursor.execute("""
        SELECT
            p.symbol,
            COALESCE(ci.name_vi, sp.organ_short_name, sp.organ_name, p.symbol) AS company_name,
            ci.name_en AS company_name_en,
            ci.name_zh_cn AS company_name_cn,
            ci.name_zh_tw AS company_name_tw,
            p.rank,
            p.total_value AS net_value,
            p.total_volume AS net_volume,
            p.match_price,
            p.ref_price
        FROM market_daily.proprietary_trading_top_daily p
        LEFT JOIN equity_core.stock_profile sp ON sp.symbol = p.symbol
        LEFT JOIN tradingweb_ref.company_i18n ci ON ci.ticker = p.symbol
        WHERE p.trading_date = %s
          AND p.exchange = %s
          AND p.side = %s
        ORDER BY p.rank
        LIMIT %s
    """, [session_date, FLOW_MARKET_SCOPE, side, limit])
    columns = [col[0] for col in cursor.description]
    return [_top_flow_row(dict(zip(columns, row))) for row in cursor.fetchall()]


def _fetch_confluence(cursor, session_date) -> list[dict]:
    """Cross-reference foreign, proprietary, and whale bias for confluence."""
    cursor.execute("""
        WITH foreign_flow AS (
            SELECT symbol,
                   (foreign_buy_value - foreign_sell_value) as foreign_net,
                   foreign_buy_value, foreign_sell_value,
                   pct_price_change
            FROM market_daily.equity_trading_stats
            WHERE trading_date = %s
        ),
        prop_buy AS (
            SELECT symbol FROM market_daily.proprietary_trading_top_daily
            WHERE trading_date = %s AND side = 'BUY' AND exchange = 'ALL'
        ),
        prop_sell AS (
            SELECT symbol FROM market_daily.proprietary_trading_top_daily
            WHERE trading_date = %s AND side = 'SELL' AND exchange = 'ALL'
        ),
        whale AS (
            SELECT symbol, whale_bias, flow_bias
            FROM public.intraday_agent_summary_daily
            WHERE session_date = %s
        )
        SELECT
            ff.symbol,
            ff.foreign_net,
            ff.pct_price_change,
            CASE WHEN ff.foreign_net > 0 THEN 1
                 WHEN ff.foreign_net < 0 THEN -1
                 ELSE 0 END as foreign_direction,
            CASE WHEN pb.symbol IS NOT NULL THEN 1
                 WHEN ps.symbol IS NOT NULL THEN -1
                 ELSE 0 END as proprietary_direction,
            CASE WHEN w.whale_bias = 'accumulation' THEN 1
                 WHEN w.whale_bias = 'distribution' THEN -1
                 ELSE 0 END as whale_direction,
            w.whale_bias,
            w.flow_bias
        FROM foreign_flow ff
        LEFT JOIN prop_buy pb ON pb.symbol = ff.symbol
        LEFT JOIN prop_sell ps ON ps.symbol = ff.symbol
        LEFT JOIN whale w ON w.symbol = ff.symbol
    """, [session_date, session_date, session_date, session_date])
    columns = [col[0] for col in cursor.description]
    rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    results = []
    for r in rows:
        fd = r.get('foreign_direction', 0) or 0
        pd = r.get('proprietary_direction', 0) or 0
        wd = r.get('whale_direction', 0) or 0
        confluence_count = fd + pd + wd

        # Only include stocks with confluence >= 2 or <= -2
        if abs(confluence_count) < 2:
            continue

        results.append({
            'symbol': r['symbol'],
            'foreign_net': _number_to_float(r['foreign_net']),
            'pct_change': _number_to_float(r['pct_price_change']),
            'foreign_direction': fd,
            'proprietary_direction': pd,
            'whale_direction': wd,
            'whale_bias': r.get('whale_bias'),
            'flow_bias': r.get('flow_bias'),
            'confluence_count': confluence_count,
        })

    results.sort(key=lambda x: abs(x['confluence_count']), reverse=True)
    return results


def _empty_moneyflow_response() -> dict[str, Any]:
    return {
        'date': None,
        'summary_kpi': {
            'foreign': {'total_buy': None, 'total_sell': None, 'net': None, 'net_buy_count': 0, 'total_stocks': 0},
            'proprietary': {'net': None, 'total_buy': None, 'total_sell': None},
            'wolf': {'buy': None, 'sell': None, 'net': None},
        },
        'trend': [],
        'top_foreign_buy': [],
        'top_foreign_sell': [],
        'top_proprietary_buy': [],
        'top_proprietary_sell': [],
        'confluence': [],
    }


def _empty_top_flow_response(market_scope: str) -> dict[str, Any]:
    return {
        'date': None,
        'market_scope': market_scope,
        'summary': {
            'total_buy': None,
            'total_sell': None,
            'net': None,
            'total_buy_volume': None,
            'total_sell_volume': None,
            'net_volume': None,
            'net_buy_count': 0,
            'total_stocks': 0,
        },
        'top_buy': [],
        'top_sell': [],
    }


# ---------------------------------------------------------------------------
# Utilities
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


def _sector_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        'icb_code': row.get('icb_code'),
        'industry_name': row.get('industry_name'),
        'industry_name_en': row.get('industry_name_en'),
        'industry_name_cn': row.get('industry_name_cn'),
        'industry_name_tw': row.get('industry_name_tw'),
        'symbol_count': row.get('symbol_count') or 0,
        'total_value': _number_to_float(row.get('total_value')),
        'foreign_buy': _number_to_float(row.get('foreign_buy')),
        'foreign_sell': _number_to_float(row.get('foreign_sell')),
        'foreign_net': _number_to_float(row.get('foreign_net')),
        'market_cap': _number_to_float(row.get('market_cap')),
        'up_value': _number_to_float(row.get('up_value')),
        'flat_value': _number_to_float(row.get('flat_value')),
        'down_value': _number_to_float(row.get('down_value')),
        'weighted_pct_change': _number_to_float(row.get('weighted_pct_change')),
    }


def _stock_flow_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        'symbol': row.get('symbol'),
        'company_name': row.get('company_name'),
        'company_name_en': row.get('company_name_en'),
        'company_name_cn': row.get('company_name_cn'),
        'company_name_tw': row.get('company_name_tw'),
        'pct_change': _number_to_float(row.get('pct_price_change')),
        'total_volume': _number_to_float(row.get('total_volume')),
        'total_value': _number_to_float(row.get('total_value')),
        'foreign_buy': _number_to_float(row.get('foreign_buy')),
        'foreign_sell': _number_to_float(row.get('foreign_sell')),
        'foreign_net': _number_to_float(row.get('foreign_net')),
    }


def _top_flow_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        'symbol': row.get('symbol'),
        'company_name': row.get('company_name'),
        'company_name_en': row.get('company_name_en'),
        'company_name_cn': row.get('company_name_cn'),
        'company_name_tw': row.get('company_name_tw'),
        'rank': row.get('rank'),
        'buy_value': _number_to_float(row.get('buy_value')),
        'sell_value': _number_to_float(row.get('sell_value')),
        'net_value': _number_to_float(row.get('net_value')),
        'buy_volume': _number_to_float(row.get('buy_volume')),
        'sell_volume': _number_to_float(row.get('sell_volume')),
        'net_volume': _number_to_float(row.get('net_volume')),
        'pct_change': _number_to_float(row.get('pct_price_change')),
        'total_value': _number_to_float(row.get('total_value')),
        'match_price': _number_to_float(row.get('match_price')),
        'ref_price': _number_to_float(row.get('ref_price')),
    }
