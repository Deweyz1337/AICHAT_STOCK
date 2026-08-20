"""
Big Snapshot — consolidated backend module.

Single entry point ``fetch_big_snapshot(params)`` assembles the full payload
from the CLAW PostgreSQL database.  Macro heatmap section is excluded (Phase 2).
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from django.db import connection


# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------

def _safe_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _safe_int(v: Any) -> int | None:
    if v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _yoy(cur: float | None, prev: float | None) -> float | None:
    if cur is None or prev is None or abs(prev) < 1:
        return None
    return cur / prev - 1


# ---------------------------------------------------------------------------
# Task 2 — Index Returns + Liquidity
# ---------------------------------------------------------------------------

def _compute_index_returns(history: list[tuple[date, float]]) -> dict[str, Any]:
    """Compute monthly, YTD, and prior-year returns from a closing-value series."""
    history = sorted(history)
    if not history:
        return {'monthly': {}, 'ytd': None, 'year_2025': None}
    by_month: dict[tuple[int, int], tuple[date, float]] = {}
    for d, v in history:
        by_month[(d.year, d.month)] = (d, v)
    last_d, last_v = history[-1]
    monthly: dict[str, float | None] = {}
    for m in range(1, last_d.month + 1):
        end = by_month.get((last_d.year, m))
        prev = by_month.get((last_d.year - 1, 12)) if m == 1 else by_month.get((last_d.year, m - 1))
        if end and prev and prev[1]:
            monthly[f"{m:02d}/{last_d.year}"] = end[1] / prev[1] - 1
    py = by_month.get((last_d.year - 1, 12))
    ytd = last_v / py[1] - 1 if py and py[1] else None
    end_2025 = by_month.get((2025, 12))
    end_2024 = by_month.get((2024, 12))
    year_2025 = end_2025[1] / end_2024[1] - 1 if end_2025 and end_2024 and end_2024[1] else None
    return {'monthly': monthly, 'ytd': ytd, 'year_2025': year_2025}


def _compute_liquidity_snapshot(
    history: list[tuple[date, float]], foreign_net: float | None,
) -> dict[str, Any]:
    """Aggregate liquidity stats from a daily total-value series."""
    history = sorted(history)
    if not history:
        return {
            'latest_value': None, 'ma20': None, 'ma60': None, 'vs_ma20': None,
            'foreign_net': foreign_net, 'history': [],
        }
    vals = [v for _, v in history]
    ma20 = sum(vals[-20:]) / min(20, len(vals)) if vals else None
    ma60 = sum(vals[-60:]) / min(60, len(vals)) if vals else None
    latest = vals[-1]
    return {
        'latest_value': latest,
        'ma20': ma20,
        'ma60': ma60,
        'vs_ma20': latest / ma20 - 1 if ma20 else None,
        'foreign_net': foreign_net,
        'history': [{'date': d.isoformat(), 'value': v} for d, v in history[-60:]],
    }


INDEX_LABELS = {
    'VNINDEX': 'VN INDEX', 'VN30': 'VN 30', 'VN100': 'VN 100',
    'VNDIAMOND': 'VN DIAMOND',
    'VNFIN': 'VN FINANCIAL', 'VNFINLEAD': 'VN FIN LEAD', 'VNFINSELECT': 'VN FIN SELECT',
    'VNCOND': 'VN CONSUMER DISC.', 'VNCONS': 'VN CONSUMER STAPLES',
    'VNIND': 'VN INDUSTRIAL', 'VNMAT': 'VN MATERIAL', 'VNENE': 'VN ENERGY',
    'VNHEAL': 'VN HEALTH CARE', 'VNIT': 'VN IT',
    'VNREAL': 'VN REAL ESTATE', 'VNUTI': 'VN UTILITIES',
    'HNXIndex': 'HNX INDEX', 'HNX30': 'HNX 30',
}


def _fetch_index_returns_and_liquidity(
    cur, latest_trading_date: date,
) -> tuple[list[dict], dict[str, Any]]:
    """Fetch index returns from real index closing values in price_history."""
    index_codes = list(INDEX_LABELS.keys())

    # Read real index closing values directly from price_history
    cur.execute(
        """
        SELECT symbol, trading_date, close_price
        FROM market_daily.price_history
        WHERE instrument_type = 'index'
          AND symbol = ANY(%s)
          AND trading_date >= %s
        ORDER BY symbol, trading_date
        """,
        [index_codes, date(latest_trading_date.year - 2, 1, 1)],
    )
    series_by_code: dict[str, list[tuple[date, float]]] = {}
    for sym, td, close in cur.fetchall():
        if close is not None:
            series_by_code.setdefault(sym, []).append((td, float(close)))

    indexes = []
    for code in index_codes:
        series = series_by_code.get(code, [])
        ret = _compute_index_returns(series)
        latest_val = series[-1][1] if series else None
        prev_val = series[-2][1] if len(series) >= 2 else None
        change_1d = latest_val / prev_val - 1 if latest_val and prev_val and prev_val > 0 else None
        indexes.append({
            'code': code, 'label': INDEX_LABELS.get(code, code),
            'latest_value': latest_val, 'change_1d': change_1d,
            **ret,
        })

    # --- Liquidity: VNINDEX daily total_value over last 60 trading days ---
    cur.execute(
        """
        SELECT ets.trading_date, SUM(ets.total_value) AS total_value
        FROM market_daily.equity_trading_stats ets
        JOIN equity_core.stock_profile sp ON sp.symbol = ets.symbol
        WHERE sp.com_group_code = 'VNINDEX'
          AND ets.trading_date BETWEEN %s AND %s
        GROUP BY ets.trading_date
        ORDER BY ets.trading_date
        """,
        [latest_trading_date - timedelta(days=120), latest_trading_date],
    )
    liq_history = [
        (d, float(v) if v is not None else 0.0)
        for d, v in cur.fetchall()
    ]

    cur.execute(
        """
        SELECT SUM(COALESCE(foreign_buy_value, 0) - COALESCE(foreign_sell_value, 0))
        FROM market_daily.equity_trading_stats ets
        JOIN equity_core.stock_profile sp ON sp.symbol = ets.symbol
        WHERE sp.com_group_code = 'VNINDEX' AND ets.trading_date = %s
        """,
        [latest_trading_date],
    )
    row = cur.fetchone()
    foreign_net = float(row[0]) if row and row[0] is not None else None
    liquidity = _compute_liquidity_snapshot(liq_history, foreign_net)
    return indexes, liquidity


# ---------------------------------------------------------------------------
# Task 3 — Valuation P/E + P/B
# ---------------------------------------------------------------------------

def _valuation_band(points: list[tuple[Any, float]]) -> dict[str, Any]:
    """Compute mean + SD bands from a series of (date, value) tuples."""
    values = [v for _, v in points if v is not None]
    if not values:
        return {
            'values': [], 'average': None,
            'plus_one_sd': None, 'plus_two_sd': None,
            'minus_one_sd': None, 'minus_two_sd': None,
        }
    avg = statistics.fmean(values)
    sd = statistics.pstdev(values) if len(values) > 1 else 0.0
    return {
        'values': [
            {'date': d.isoformat() if d else None, 'value': v}
            for d, v in points if v is not None
        ],
        'average': avg,
        'plus_one_sd': avg + sd,
        'plus_two_sd': avg + 2 * sd,
        'minus_one_sd': avg - sd,
        'minus_two_sd': avg - 2 * sd,
    }


def _fetch_valuation_pe_pb(cur, latest_trading_date: date) -> dict[str, Any]:
    cur.execute(
        """
        WITH ranked AS (
            SELECT sr.year, sr.period, sr.symbol,
                   sr.pe, sr.pb, sr.market_cap,
                   make_date(sr.year, sr.period * 3, 1) AS qdate
            FROM equity_ratios.stock_ratios sr
            JOIN equity_core.stock_profile sp ON sp.symbol = sr.symbol
            WHERE sr.frequency = 'quarter'
              AND sp.com_group_code = 'VNINDEX'
              AND sr.year >= %s
              AND sr.pe BETWEEN 0 AND 200
              AND sr.pb BETWEEN 0 AND 20
        )
        SELECT qdate,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY pe) AS pe_med,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY pb) AS pb_med
        FROM ranked
        GROUP BY qdate
        ORDER BY qdate
        """,
        [latest_trading_date.year - 5],
    )
    pe_points: list[tuple[date, float]] = []
    pb_points: list[tuple[date, float]] = []
    for d, pe, pb in cur.fetchall():
        if pe is not None:
            pe_points.append((d, float(pe)))
        if pb is not None:
            pb_points.append((d, float(pb)))
    return {'pe': _valuation_band(pe_points), 'pb': _valuation_band(pb_points)}


# ---------------------------------------------------------------------------
# Task 4 — Q1 Earnings Pulse + VN30 Earnings
# ---------------------------------------------------------------------------

def _summarize_q1_earnings(rows: list[dict]) -> dict[str, Any]:
    """Aggregate Q1 earnings data by sector with top performers."""
    if not rows:
        return {
            'reported_count': 0, 'total_revenue': 0, 'total_net_income': 0,
            'revenue_yoy': None, 'profit_yoy': None,
            'positive_count': 0, 'negative_count': 0, 'loss_count': 0,
            'turnaround_count': 0, 'profit_to_loss_count': 0,
            'sectors': [], 'top_pos': [], 'top_neg': [],
        }
    for r in rows:
        r['profit_yoy'] = _yoy(r.get('net_income'), r.get('net_income_prev'))
        r['revenue_yoy'] = _yoy(r.get('revenue'), r.get('revenue_prev'))

    total_rev = sum(r.get('revenue') or 0 for r in rows)
    total_rev_prev = sum(r.get('revenue_prev') or 0 for r in rows)
    total_ni = sum(r.get('net_income') or 0 for r in rows)
    total_prev = sum(r.get('net_income_prev') or 0 for r in rows)

    sector_map: dict[str, list[dict]] = {}
    for r in rows:
        sector_map.setdefault(r.get('sector') or 'N/A', []).append(r)
    sectors = []
    for name, items in sector_map.items():
        ni = sum(x.get('net_income') or 0 for x in items)
        prev = sum(x.get('net_income_prev') or 0 for x in items)
        pos = sum(1 for x in items if (x.get('profit_yoy') or -999) > 0)
        # Take i18n names from the first item in the group
        first = items[0] if items else {}
        sectors.append({
            'sector': name,
            'sector_en': first.get('sector_en', name),
            'sector_cn': first.get('sector_cn', name),
            'sector_tw': first.get('sector_tw', name),
            'count': len(items), 'net_income': ni,
            'profit_yoy': _yoy(ni, prev),
            'positive_ratio': pos / len(items) if items else None,
        })
    sectors.sort(key=lambda x: abs(x['net_income'] or 0), reverse=True)

    ranked = [r for r in rows if r['profit_yoy'] is not None and abs(r.get('net_income_prev') or 0) > 5e9]
    top_pos = sorted(ranked, key=lambda x: x['profit_yoy'], reverse=True)[:10]
    top_neg = sorted(ranked, key=lambda x: x['profit_yoy'])[:10]

    def _clean(r: dict) -> dict:
        return {
            'symbol': r.get('symbol'), 'name': r.get('name'),
            'profit_yoy': r.get('profit_yoy'), 'net_income': r.get('net_income'),
            'revenue': r.get('revenue'),
        }

    return {
        'reported_count': len(rows),
        'total_revenue': total_rev,
        'revenue_yoy': _yoy(total_rev, total_rev_prev),
        'total_net_income': total_ni,
        'profit_yoy': _yoy(total_ni, total_prev),
        'positive_count': sum(1 for r in rows if (r['profit_yoy'] or -999) > 0),
        'negative_count': sum(1 for r in rows if (r['profit_yoy'] or 999) < 0),
        'loss_count': sum(1 for r in rows if (r.get('net_income') or 0) < 0),
        'turnaround_count': sum(
            1 for r in rows
            if (r.get('net_income') or 0) > 0 and (r.get('net_income_prev') or 0) < 0
        ),
        'profit_to_loss_count': sum(
            1 for r in rows
            if (r.get('net_income') or 0) < 0 and (r.get('net_income_prev') or 0) > 0
        ),
        'sectors': sectors[:12],
        'top_pos': [_clean(r) for r in top_pos],
        'top_neg': [_clean(r) for r in top_neg],
    }


def _fetch_q1_earnings(cur, year: int) -> dict[str, Any]:
    cur.execute(
        """
        WITH cur AS (
            SELECT sr.symbol, sr.revenue, sr.net_income,
                   sp.organ_short_name AS name,
                   ii.name_vi AS sector, ii.name_en AS sector_en,
                   ii.name_zh_cn AS sector_cn, ii.name_zh_tw AS sector_tw
            FROM equity_ratios.stock_ratios sr
            LEFT JOIN equity_core.stock_profile sp USING(symbol)
            LEFT JOIN tradingweb_ref.icb_i18n ii
              ON sp.icb_code_l3 = ii.icb_code AND ii.icb_level = 3 AND ii.is_active
            WHERE sr.frequency = 'quarter' AND sr.year = %s AND sr.period = 1
        ),
        prev AS (
            SELECT symbol, revenue AS revenue_prev, net_income AS net_income_prev
            FROM equity_ratios.stock_ratios
            WHERE frequency = 'quarter' AND year = %s AND period = 1
        )
        SELECT cur.symbol, cur.name, cur.sector,
               cur.sector_en, cur.sector_cn, cur.sector_tw,
               cur.revenue, cur.net_income,
               prev.revenue_prev, prev.net_income_prev
        FROM cur LEFT JOIN prev USING(symbol)
        WHERE cur.net_income IS NOT NULL
        """,
        [year, year - 1],
    )
    cols = ['symbol', 'name', 'sector', 'sector_en', 'sector_cn', 'sector_tw',
            'revenue', 'net_income', 'revenue_prev', 'net_income_prev']
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    return _summarize_q1_earnings(rows)


def _fetch_vn30_earnings(cur, year: int) -> list[dict]:
    cur.execute(
        """
        WITH cur AS (
            SELECT sr.symbol, sr.revenue, sr.net_income, sr.market_cap,
                   sp.organ_short_name AS name
            FROM equity_ratios.stock_ratios sr
            JOIN equity_core.stock_profile sp ON sp.symbol = sr.symbol
            WHERE sr.frequency='quarter' AND sr.year=%s AND sr.period=1
              AND sp.com_group_code = 'VNINDEX'
              AND sp.symbol IN (
                  SELECT unnest(%s::text[])
              )
        ),
        prev AS (
            SELECT symbol, revenue AS revenue_prev, net_income AS net_income_prev
            FROM equity_ratios.stock_ratios
            WHERE frequency='quarter' AND year=%s AND period=1
        )
        SELECT cur.symbol, cur.name, cur.revenue, cur.net_income,
               prev.revenue_prev, prev.net_income_prev, cur.market_cap
        FROM cur LEFT JOIN prev USING(symbol)
        ORDER BY cur.net_income DESC NULLS LAST
        """,
        [year, _get_vn30_symbols(), year - 1],
    )
    cols = ['symbol', 'name', 'revenue', 'net_income', 'revenue_prev', 'net_income_prev', 'market_cap']
    out = []
    for r in cur.fetchall():
        d = dict(zip(cols, r))
        d['profit_yoy'] = _yoy(d['net_income'], d['net_income_prev'])
        d['revenue_yoy'] = _yoy(d['revenue'], d['revenue_prev'])
        out.append(d)
    return out


def _get_vn30_symbols() -> list[str]:
    from clawdata.index_groups import STATIC_INDEX_GROUP_SYMBOLS
    return list(STATIC_INDEX_GROUP_SYMBOLS.get('VN30', []))


# ---------------------------------------------------------------------------
# Task 5 — Top-10 Market Cap + ICB L3 Sectors + Sector Details
# ---------------------------------------------------------------------------

# Sector-specific metric candidates (from build_report.py)
BANK_METRICS = [
    ('NIM', 'nim', 'pct'), ('CASA', 'casa', 'pct'),
    ('COF', 'cost_of_fund', 'pct'), ('LDR', 'loan_deposit', 'pct'),
    ('NPL', 'npl_ratio', 'pct'), ('Coverage', 'coverage_ratio', 'pct'),
    ('CIR', 'cost_to_income', 'pct'), ('Credit Gr.', 'credit_growth', 'pct'),
    ('Deposit Gr.', 'deposit_growth', 'pct'), ('NII Gr.', 'nii_growth', 'pct'),
]
REAL_ESTATE_METRICS = [
    ('Gross Margin', 'gross_margin', 'pct'), ('Net Margin', 'net_margin', 'pct'),
    ('ROE', 'roe', 'pct'), ('D/E', 'debt_equity', 'ratio'),
    ('Rev. Gr.', 'revenue_growth', 'pct'), ('Current Ratio', 'current_ratio', 'ratio'),
]
ASSET_LIGHT_METRICS = [
    ('Gross Margin', 'gross_margin', 'pct'), ('Net Margin', 'net_margin', 'pct'),
    ('EBIT Margin', 'ebit_margin', 'pct'), ('ROE', 'roe', 'pct'),
    ('ROIC', 'roic', 'pct'), ('D/E', 'debt_equity', 'ratio'),
    ('Rev. Gr.', 'revenue_growth', 'pct'), ('EV/EBITDA', 'ev_ebitda', 'ratio'),
    ('Asset Turn.', 'asset_turnover', 'ratio'),
]
SECTOR_METRIC_CANDIDATES: dict[str, list[tuple[str, str, str]]] = {
    '8350': BANK_METRICS,     # Banks
    '8630': REAL_ESTATE_METRICS,  # Real Estate
}


def _icb_metric_band(
    rows: list[dict], col: str, clip: tuple[float, float] | None = None,
) -> dict[str, Any]:
    """Compute current/min/max for a metric over yearly rows."""
    rows = sorted(rows, key=lambda r: r.get('year') or 0)
    vals: list[float] = []
    for r in rows:
        v = _safe_float(r.get(col))
        if v is None:
            continue
        if clip and not (clip[0] < v <= clip[1]):
            continue
        vals.append(v)
    return {
        'current': vals[-1] if vals else None,
        'min': min(vals) if vals else None,
        'max': max(vals) if vals else None,
        'count': len(vals),
    }


def _choose_sector_metrics(
    icb_code: str, coverage: dict[str, dict],
) -> list[tuple[str, str, str]]:
    candidates = SECTOR_METRIC_CANDIDATES.get(icb_code, ASSET_LIGHT_METRICS)
    out = []
    for label, col, kind in candidates:
        if (coverage.get(col, {}).get('count') or 0) >= 3:
            out.append((label, col, kind))
        if len(out) >= 6:
            break
    return out


def _sector_period_refs(latest_trading_date: date) -> dict[str, date]:
    return {
        'change_1w': latest_trading_date - timedelta(days=10),
        'change_1m': latest_trading_date - timedelta(days=35),
        'change_6m': latest_trading_date - timedelta(days=185),
        'change_ytd': date(latest_trading_date.year - 1, 12, 15),
        'change_1y': latest_trading_date - timedelta(days=370),
        'change_2y': latest_trading_date - timedelta(days=735),
        'change_5y': latest_trading_date - timedelta(days=1830),
    }


def _ratio_to_outstanding(value: Any, outstanding: Any) -> float | None:
    value_float = _safe_float(value)
    outstanding_float = _safe_float(outstanding)
    if value_float is None or not outstanding_float:
        return None
    return value_float / outstanding_float


def _build_sector_detail_company(
    c: dict,
    sector_mcap: float,
    chosen_metrics: list[tuple[str, str, str]],
    ranges: dict,
) -> dict:
    mcap = _safe_float(c.get('market_cap'))
    metrics_data = {}
    for _, col, _ in chosen_metrics:
        metrics_data[col] = _safe_float(c.get(col))
    return {
        'symbol': c['symbol'], 'name': c.get('name'),
        'market_cap': mcap,
        'sector_weight': mcap / sector_mcap if mcap and sector_mcap else None,
        'price': _safe_float(c.get('price')),
        'price_low_1y': _safe_float(c.get('price_low_1y')),
        'price_high_1y': _safe_float(c.get('price_high_1y')),
        'pe': _safe_float(c.get('pe')), 'pb': _safe_float(c.get('pb')),
        'pe_range': ranges.get('pe_range', {'min': None, 'max': None}),
        'pb_range': ranges.get('pb_range', {'min': None, 'max': None}),
        'foreign_room_pct': _ratio_to_outstanding(
            c.get('foreign_room'), c.get('outstanding_shares'),
        ),
        'free_float_pct': _ratio_to_outstanding(
            c.get('free_float'), c.get('outstanding_shares'),
        ),
        'metrics': metrics_data,
    }


def _fetch_top10_market_cap(cur, latest_trading_date: date) -> list[dict]:
    cur.execute(
        """
        WITH lq AS (
            SELECT DISTINCT ON (symbol) symbol, pe, pb
            FROM equity_ratios.stock_ratios
            WHERE frequency = 'quarter'
            ORDER BY symbol, year DESC, period DESC
        ),
        py AS (
            SELECT symbol,
                   max(high_price) AS high_1y,
                   min(low_price) AS low_1y
            FROM market_daily.price_history
            WHERE trading_date BETWEEN %s AND %s
            GROUP BY symbol
        )
        SELECT vs.symbol, sp.organ_short_name AS name, vs.market_cap,
               lq.pe, lq.pb,
               ph.close_price AS price, py.low_1y, py.high_1y,
               vs.foreign_room, vs.outstanding_shares, vs.free_float
        FROM market_daily.valuation_snapshot vs
        JOIN equity_core.stock_profile sp USING(symbol)
        LEFT JOIN lq USING(symbol)
        LEFT JOIN py USING(symbol)
        LEFT JOIN market_daily.price_history ph
          ON ph.symbol = vs.symbol AND ph.trading_date = vs.trading_date
        WHERE vs.trading_date = %s
          AND vs.market_cap IS NOT NULL
        ORDER BY vs.market_cap DESC
        LIMIT 10
        """,
        [latest_trading_date - timedelta(days=400), latest_trading_date, latest_trading_date],
    )
    cols = [
        'symbol', 'name', 'market_cap', 'pe', 'pb', 'price',
        'price_low_1y', 'price_high_1y',
        'foreign_room', 'outstanding_shares', 'free_float',
    ]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    # total market cap for weights
    cur.execute(
        "SELECT SUM(market_cap) FROM market_daily.valuation_snapshot WHERE trading_date = %s",
        [latest_trading_date],
    )
    total = _safe_float(cur.fetchone()[0]) or 0
    out = []
    for i, r in enumerate(rows, 1):
        room_pct = None
        if r['foreign_room'] is not None and r['outstanding_shares']:
            room_pct = float(r['foreign_room']) / float(r['outstanding_shares'])
        ff_pct = None
        if r['free_float'] is not None and r['outstanding_shares']:
            ff_pct = float(r['free_float']) / float(r['outstanding_shares'])
        out.append({
            'rank': i,
            'symbol': r['symbol'], 'name': r['name'],
            'market_cap': _safe_float(r['market_cap']),
            'pe': _safe_float(r['pe']), 'pb': _safe_float(r['pb']),
            'price': _safe_float(r['price']),
            'price_low_1y': _safe_float(r['price_low_1y']),
            'price_high_1y': _safe_float(r['price_high_1y']),
            'foreign_room_pct': room_pct, 'free_float_pct': ff_pct,
            'sector_weight': float(r['market_cap']) / total if r['market_cap'] and total else None,
        })

    # --- Add PE/PB 5Y range (min/max over last 5 years of quarterly ratios) ---
    top10_symbols = [r['symbol'] for r in out]
    if top10_symbols:
        cur.execute(
            """
            SELECT symbol, MIN(pe), MAX(pe), MIN(pb), MAX(pb)
            FROM equity_ratios.stock_ratios
            WHERE symbol = ANY(%s)
              AND frequency = 'quarter'
              AND year >= %s
              AND pe > 0 AND pe < 200
              AND pb > 0 AND pb < 50
            GROUP BY symbol
            """,
            [top10_symbols, latest_trading_date.year - 5],
        )
        pe_pb_ranges: dict[str, dict] = {}
        for sym, pe_min, pe_max, pb_min, pb_max in cur.fetchall():
            pe_pb_ranges[sym] = {
                'pe_range': {'min': _safe_float(pe_min), 'max': _safe_float(pe_max)},
                'pb_range': {'min': _safe_float(pb_min), 'max': _safe_float(pb_max)},
            }
        for r in out:
            rng = pe_pb_ranges.get(r['symbol'], {})
            r['pe_range'] = rng.get('pe_range', {'min': None, 'max': None})
            r['pb_range'] = rng.get('pb_range', {'min': None, 'max': None})

    return out


def _fetch_icb_l3_sectors(cur, latest_trading_date: date) -> list[dict]:
    """Fetch ICB Level-3 sector summary with change periods and valuation."""
    cur.execute(
        """
        WITH latest AS (
            SELECT sp.icb_code_l3 AS icb_code,
                   ii.name_vi AS icb_name, ii.name_en AS icb_name_en,
                   ii.name_zh_cn AS icb_name_cn, ii.name_zh_tw AS icb_name_tw,
                   SUM(vs.market_cap) AS market_cap,
                   AVG(ets.pct_price_change) AS change_1d,
                   COUNT(*) AS stock_count
            FROM equity_core.stock_profile sp
            JOIN tradingweb_ref.icb_i18n ii
              ON ii.icb_code = sp.icb_code_l3 AND ii.icb_level = 3 AND ii.is_active
            LEFT JOIN market_daily.valuation_snapshot vs
              ON vs.symbol = sp.symbol AND vs.trading_date = %s
            LEFT JOIN market_daily.equity_trading_stats ets
              ON ets.symbol = sp.symbol AND ets.trading_date = %s
            GROUP BY sp.icb_code_l3, ii.name_vi, ii.name_en, ii.name_zh_cn, ii.name_zh_tw
            HAVING SUM(vs.market_cap) IS NOT NULL
        ),
        total_cap AS (
            SELECT SUM(market_cap) AS total FROM latest
        )
        SELECT l.icb_code, l.icb_name, l.icb_name_en, l.icb_name_cn, l.icb_name_tw,
               l.market_cap,
               l.market_cap / NULLIF(tc.total, 0) AS weight,
               l.change_1d, l.stock_count
        FROM latest l, total_cap tc
        ORDER BY l.market_cap DESC
        """,
        [latest_trading_date, latest_trading_date],
    )
    cols = ['icb_code', 'icb_name', 'icb_name_en', 'icb_name_cn', 'icb_name_tw',
            'market_cap', 'weight', 'change_1d', 'stock_count']
    sectors = [dict(zip(cols, r)) for r in cur.fetchall()]

    # Add valuation bands from icb_ratios (5-year window)
    icb_codes = [s['icb_code'] for s in sectors]
    if icb_codes:
        cur.execute(
            """
            SELECT icb_code, year, pe, pb, roe, roa
            FROM equity_ratios.icb_ratios
            WHERE icb_code = ANY(%s) AND frequency = 'annual' AND year >= %s
            ORDER BY icb_code, year
            """,
            [icb_codes, latest_trading_date.year - 5],
        )
        icb_ratio_rows: dict[str, list[dict]] = {}
        for code, yr, pe, pb, roe, roa in cur.fetchall():
            icb_ratio_rows.setdefault(code, []).append({
                'year': yr, 'pe': pe, 'pb': pb, 'roe': roe, 'roa': roa,
            })
        for s in sectors:
            ratio_rows = icb_ratio_rows.get(s['icb_code'], [])
            s['pe'] = _icb_metric_band(ratio_rows, 'pe', clip=(0, 200))
            s['pb'] = _icb_metric_band(ratio_rows, 'pb', clip=(0, 20))
            s['roe'] = _icb_metric_band(ratio_rows, 'roe')
            s['roa'] = _icb_metric_band(ratio_rows, 'roa')
    else:
        for s in sectors:
            s['pe'] = s['pb'] = s['roe'] = s['roa'] = {
                'current': None, 'min': None, 'max': None, 'count': 0,
            }

    # Convert Decimal types
    for s in sectors:
        for key in ('market_cap', 'weight', 'change_1d'):
            s[key] = _safe_float(s[key])
        s['stock_count'] = _safe_int(s['stock_count'])

    # --- Sector-level foreign net flow ---
    if icb_codes:
        cur.execute(
            """
            SELECT sp.icb_code_l3 AS icb_code,
                   SUM(COALESCE(ets.foreign_buy_value, 0) - COALESCE(ets.foreign_sell_value, 0)) AS foreign_net
            FROM market_daily.equity_trading_stats ets
            JOIN equity_core.stock_profile sp USING(symbol)
            WHERE ets.trading_date = %s AND sp.icb_code_l3 = ANY(%s)
            GROUP BY sp.icb_code_l3
            """,
            [latest_trading_date, icb_codes],
        )
        flow_by_icb: dict[str, float] = {}
        for code, fn in cur.fetchall():
            flow_by_icb[code] = _safe_float(fn) or 0
        for s in sectors:
            s['foreign_net'] = flow_by_icb.get(s['icb_code'])
    else:
        for s in sectors:
            s['foreign_net'] = None

    # --- Consolidated: multi-period sector changes + sparkline (single query) ---
    if icb_codes:
        period_defs = _sector_period_refs(latest_trading_date)
        all_ref_dates = list(period_defs.values())
        earliest_ref = min(all_ref_dates)

        # Single query: fetch sector total mcap for all relevant dates
        # (last 20 trading days for sparkline + reference dates for period changes)
        cur.execute(
            """
            WITH ref_dates AS (
                SELECT DISTINCT ON (ref) ref, trading_date
                FROM (SELECT unnest(%s::date[]) AS ref) refs
                CROSS JOIN LATERAL (
                    SELECT DISTINCT trading_date
                    FROM market_daily.valuation_snapshot
                    WHERE trading_date <= ref
                    ORDER BY trading_date DESC LIMIT 1
                ) td
            ),
            sparkline_dates AS (
                SELECT DISTINCT trading_date
                FROM market_daily.valuation_snapshot
                WHERE trading_date <= %s
                ORDER BY trading_date DESC LIMIT 20
            ),
            all_dates AS (
                SELECT trading_date FROM ref_dates
                UNION SELECT trading_date FROM sparkline_dates
                UNION SELECT %s::date
            )
            SELECT sp.icb_code_l3 AS icb_code, vs.trading_date,
                   SUM(vs.market_cap) AS total_mcap
            FROM equity_core.stock_profile sp
            JOIN market_daily.valuation_snapshot vs
              ON vs.symbol = sp.symbol
            WHERE sp.icb_code_l3 = ANY(%s)
              AND vs.trading_date IN (SELECT trading_date FROM all_dates)
            GROUP BY sp.icb_code_l3, vs.trading_date
            ORDER BY sp.icb_code_l3, vs.trading_date
            """,
            [all_ref_dates, latest_trading_date, latest_trading_date, icb_codes],
        )

        # Build full time-series per sector
        sector_ts: dict[str, list[tuple[date, float]]] = {}
        for code, td, mcap in cur.fetchall():
            if mcap is not None:
                sector_ts.setdefault(code, []).append((td, float(mcap)))

        # Resolve reference dates -> actual closest trading dates
        cur.execute(
            """
            SELECT DISTINCT ON (ref) ref, trading_date
            FROM (SELECT unnest(%s::date[]) AS ref) refs
            CROSS JOIN LATERAL (
                SELECT DISTINCT trading_date
                FROM market_daily.valuation_snapshot
                WHERE trading_date <= ref
                ORDER BY trading_date DESC LIMIT 1
            ) td
            """,
            [all_ref_dates],
        )
        ref_to_actual: dict[date, date] = {}
        for ref, actual in cur.fetchall():
            ref_to_actual[ref] = actual

        for s in sectors:
            code = s['icb_code']
            ts = sector_ts.get(code, [])
            ts_lookup = {d: v for d, v in ts}
            mcap_now = ts_lookup.get(latest_trading_date)

            # Multi-period changes
            for period_key, ref_date in period_defs.items():
                actual_date = ref_to_actual.get(ref_date)
                mcap_ref = ts_lookup.get(actual_date) if actual_date else None
                if mcap_now and mcap_ref and mcap_ref > 0:
                    s[period_key] = mcap_now / mcap_ref - 1
                else:
                    s[period_key] = None

            # Sparkline (last 20 values, normalized 0-1)
            recent = sorted(ts)[-20:] if ts else []
            raw = [v for _, v in recent]
            if len(raw) >= 2:
                lo, hi = min(raw), max(raw)
                rng = hi - lo if hi > lo else 1
                s['sparkline'] = [round((v - lo) / rng, 3) for v in raw]
            else:
                s['sparkline'] = []
    else:
        for s in sectors:
            for k in _sector_period_refs(latest_trading_date):
                s[k] = None
            s['sparkline'] = []

    return sectors


def _fetch_sector_details(
    cur, latest_trading_date: date, sectors: list[dict],
) -> list[dict]:
    """For each ICB L3 sector, fetch per-company details with sector metrics."""
    if not sectors:
        return []

    icb_codes = [s['icb_code'] for s in sectors]
    # Fetch company-level data for all sectors in one query
    cur.execute(
        """
        WITH lq AS (
            SELECT DISTINCT ON (symbol) symbol, pe, pb, roe, roa,
                   gross_margin, net_margin, ebit_margin, debt_equity,
                   revenue_growth, ev_ebitda, current_ratio, asset_turnover,
                   nim, casa, cost_to_income, loan_deposit, npl_ratio, credit_growth
            FROM equity_ratios.stock_ratios
            WHERE frequency = 'quarter'
            ORDER BY symbol, year DESC, period DESC
        ),
        py AS (
            SELECT symbol,
                   max(high_price) AS price_high_1y,
                   min(low_price) AS price_low_1y
            FROM market_daily.price_history
            WHERE trading_date BETWEEN %s AND %s
            GROUP BY symbol
        )
        SELECT sp.symbol, sp.organ_short_name AS name, sp.icb_code_l3 AS icb_code,
               vs.market_cap, ph.close_price AS price, lq.pe, lq.pb,
               py.price_low_1y, py.price_high_1y,
               vs.free_float, vs.outstanding_shares, vs.foreign_room,
               lq.roe, lq.roa, lq.gross_margin, lq.net_margin, lq.ebit_margin,
               lq.debt_equity, lq.revenue_growth, lq.ev_ebitda, lq.current_ratio,
               lq.asset_turnover, lq.nim, lq.casa, lq.cost_to_income,
               lq.loan_deposit, lq.npl_ratio, lq.credit_growth
        FROM equity_core.stock_profile sp
        LEFT JOIN market_daily.valuation_snapshot vs
          ON vs.symbol = sp.symbol AND vs.trading_date = %s
        LEFT JOIN market_daily.price_history ph
          ON ph.symbol = sp.symbol AND ph.trading_date = %s
        LEFT JOIN lq ON lq.symbol = sp.symbol
        LEFT JOIN py ON py.symbol = sp.symbol
        WHERE sp.icb_code_l3 = ANY(%s)
        ORDER BY vs.market_cap DESC NULLS LAST
        """,
        [
            latest_trading_date - timedelta(days=400), latest_trading_date,
            latest_trading_date, latest_trading_date, icb_codes,
        ],
    )
    cols = [c[0] for c in cur.description]
    company_rows = [dict(zip(cols, r)) for r in cur.fetchall()]

    # Fetch 5Y PE/PB ranges for all companies in these sectors
    all_symbols = [r['symbol'] for r in company_rows]
    pe_pb_ranges: dict[str, dict] = {}
    if all_symbols:
        cur.execute(
            """
            SELECT symbol, MIN(pe), MAX(pe), MIN(pb), MAX(pb)
            FROM equity_ratios.stock_ratios
            WHERE symbol = ANY(%s)
              AND frequency = 'quarter'
              AND year >= %s
              AND pe > 0 AND pe < 200
              AND pb > 0 AND pb < 50
            GROUP BY symbol
            """,
            [all_symbols, latest_trading_date.year - 5],
        )
        for sym, pe_min, pe_max, pb_min, pb_max in cur.fetchall():
            pe_pb_ranges[sym] = {
                'pe_range': {'min': _safe_float(pe_min), 'max': _safe_float(pe_max)},
                'pb_range': {'min': _safe_float(pb_min), 'max': _safe_float(pb_max)},
            }

    # Group by ICB code
    by_icb: dict[str, list[dict]] = {}
    for r in company_rows:
        by_icb.setdefault(r['icb_code'], []).append(r)

    # Build sector detail blocks
    total_mcap_all = sum(_safe_float(r.get('market_cap')) or 0 for r in company_rows)
    details = []
    for s in sectors:
        code = s['icb_code']
        companies = by_icb.get(code, [])
        if not companies:
            continue

        # Determine which metrics have enough coverage
        metric_cols = set()
        for cands in [BANK_METRICS, REAL_ESTATE_METRICS, ASSET_LIGHT_METRICS]:
            for _, col, _ in cands:
                metric_cols.add(col)
        coverage: dict[str, dict] = {}
        for col in metric_cols:
            cnt = sum(1 for c in companies if _safe_float(c.get(col)) is not None)
            coverage[col] = {'count': cnt}
        chosen_metrics = _choose_sector_metrics(code, coverage)

        sector_mcap = sum(_safe_float(c.get('market_cap')) or 0 for c in companies)
        comp_out = []
        for c in companies[:30]:  # limit to top 30 per sector
            comp_out.append(_build_sector_detail_company(
                c,
                sector_mcap,
                chosen_metrics,
                pe_pb_ranges.get(c['symbol'], {}),
            ))

        # Compute benchmark (sector median) for valuation + chosen metrics
        def _median(vals: list[float]) -> float | None:
            clean = [v for v in vals if v is not None]
            return statistics.median(clean) if clean else None

        benchmark_metrics = {}
        for _, col, _ in chosen_metrics:
            vals = [_safe_float(c.get(col)) for c in companies if _safe_float(c.get(col)) is not None]
            benchmark_metrics[col] = _median(vals)

        benchmark = {
            'pe': _median([_safe_float(c.get('pe')) for c in companies if _safe_float(c.get('pe'))]),
            'pb': _median([_safe_float(c.get('pb')) for c in companies if _safe_float(c.get('pb'))]),
            'metrics': benchmark_metrics,
        }

        details.append({
            'icb_code': code,
            'title': s['icb_name'],
            'title_en': s.get('icb_name_en', s['icb_name']),
            'title_cn': s.get('icb_name_cn', s['icb_name']),
            'title_tw': s.get('icb_name_tw', s['icb_name']),
            'metrics': [{'label': lbl, 'col': col, 'kind': kind} for lbl, col, kind in chosen_metrics],
            'companies': comp_out,
            'benchmark': benchmark,
        })

    return details


# ---------------------------------------------------------------------------
# Task 6 — Market Watch Panels
# ---------------------------------------------------------------------------

def _compute_index_impact(
    rows: list[dict], top_n: int = 10,
) -> dict[str, Any]:
    total_cap = sum(_safe_float(r.get('market_cap')) or 0 for r in rows) or 1
    enriched = []
    for r in rows:
        cap = _safe_float(r.get('market_cap')) or 0
        chg = _safe_float(r.get('pct_price_change')) or 0
        enriched.append({
            'symbol': r.get('symbol'),
            'impact': (cap / total_cap) * chg,
            'pct_price_change': chg,
        })
    up = sorted([e for e in enriched if e['impact'] > 0], key=lambda x: x['impact'], reverse=True)[:top_n]
    down = sorted([e for e in enriched if e['impact'] < 0], key=lambda x: x['impact'])[:top_n]
    return {'top_up': up, 'top_down': down}


def _compute_breadth_ema200(history: list[dict]) -> dict[str, Any]:
    """Compute % of stocks above their 200-day EMA, per trading day."""
    by_symbol: dict[str, list[tuple[date, float]]] = {}
    for r in history:
        by_symbol.setdefault(r['symbol'], []).append(
            (r['trading_date'], float(r['close_price'])),
        )
    daily: dict[date, list[bool]] = {}
    for sym, points in by_symbol.items():
        points.sort()
        if len(points) < 200:
            continue
        ema = None
        alpha = 2 / 201
        for d, c in points:
            ema = c if ema is None else ema + alpha * (c - ema)
            daily.setdefault(d, []).append(c > ema)
    out_history = []
    for d in sorted(daily.keys()):
        flags = daily[d]
        out_history.append({
            'date': d.isoformat(),
            'count': sum(1 for f in flags if f),
            'total': len(flags),
            'percent': sum(1 for f in flags if f) / len(flags) if flags else None,
        })
    return {'history': out_history[-60:]}


def _compute_sector_allocation(rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        out.append({
            'icb_code': r['icb_code'], 'icb_name': r['icb_name'],
            'icb_change_percent': _safe_float(r.get('pct_price_change')),
            'total_value': _safe_float(r.get('total_value')),
            'count': r.get('count'), 'count_pos': r.get('count_pos'),
            'count_neg': r.get('count_neg'), 'count_flat': r.get('count_flat'),
        })
    out.sort(key=lambda r: r['icb_change_percent'] or -999, reverse=True)
    return out


def _fetch_market_watch(cur, latest_trading_date: date) -> dict[str, Any]:
    # --- Index Impact ---
    cur.execute(
        """
        SELECT ets.symbol, ets.pct_price_change, vs.market_cap
        FROM market_daily.equity_trading_stats ets
        JOIN equity_core.stock_profile sp ON sp.symbol = ets.symbol
        LEFT JOIN market_daily.valuation_snapshot vs
          ON vs.symbol = ets.symbol AND vs.trading_date = ets.trading_date
        WHERE ets.trading_date = %s
          AND sp.com_group_code = 'VNINDEX'
        """,
        [latest_trading_date],
    )
    impact_rows = [
        {'symbol': s, 'pct_price_change': p, 'market_cap': mc}
        for s, p, mc in cur.fetchall()
    ]

    # --- Foreign 6-month monthly bars ---
    six_months_ago = date(
        latest_trading_date.year,
        max(1, latest_trading_date.month - 5), 1,
    )
    cur.execute(
        """
        SELECT date_trunc('month', trading_date)::date AS m,
               SUM(foreign_buy_value) AS buy_v, SUM(foreign_sell_value) AS sell_v
        FROM market_daily.equity_trading_stats
        WHERE trading_date BETWEEN %s AND %s
        GROUP BY m ORDER BY m
        """,
        [six_months_ago, latest_trading_date],
    )
    foreign_history = [
        {'date': m.isoformat(), 'buy_value': _safe_float(bv), 'sell_value': _safe_float(sv)}
        for m, bv, sv in cur.fetchall()
    ]

    # YTD top net foreign buy/sell
    ytd_start = date(latest_trading_date.year, 1, 1)
    cur.execute(
        """
        SELECT symbol, SUM(foreign_buy_value - foreign_sell_value) AS net
        FROM market_daily.equity_trading_stats
        WHERE trading_date BETWEEN %s AND %s
        GROUP BY symbol ORDER BY net DESC NULLS LAST LIMIT 10
        """,
        [ytd_start, latest_trading_date],
    )
    top_net_buy = [{'symbol': s, 'net': float(n)} for s, n in cur.fetchall() if n is not None]
    cur.execute(
        """
        SELECT symbol, SUM(foreign_buy_value - foreign_sell_value) AS net
        FROM market_daily.equity_trading_stats
        WHERE trading_date BETWEEN %s AND %s
        GROUP BY symbol ORDER BY net ASC NULLS LAST LIMIT 10
        """,
        [ytd_start, latest_trading_date],
    )
    top_net_sell = [{'symbol': s, 'net': float(n)} for s, n in cur.fetchall() if n is not None]

    # --- Proprietary monthly bars ---
    cur.execute(
        """
        SELECT date_trunc('month', trading_date)::date AS m,
               SUM(total_buy_value) AS buy_v, SUM(total_sell_value) AS sell_v
        FROM market_daily.proprietary_trading_daily
        WHERE trading_date BETWEEN %s AND %s
          AND market = 'ALL'
        GROUP BY m ORDER BY m
        """,
        [six_months_ago, latest_trading_date],
    )
    prop_history = [
        {'date': m.isoformat(), 'buy_value': _safe_float(bv), 'sell_value': _safe_float(sv)}
        for m, bv, sv in cur.fetchall()
    ]

    # Proprietary top buy/sell for latest date
    cur.execute(
        """
        SELECT symbol, total_value FROM market_daily.proprietary_trading_top_daily
        WHERE trading_date = %s AND exchange = 'ALL' AND side = 'BUY'
        ORDER BY rank LIMIT 10
        """,
        [latest_trading_date],
    )
    top_prop_buy = [{'symbol': s, 'value': float(v)} for s, v in cur.fetchall() if v is not None]
    cur.execute(
        """
        SELECT symbol, total_value FROM market_daily.proprietary_trading_top_daily
        WHERE trading_date = %s AND exchange = 'ALL' AND side = 'SELL'
        ORDER BY rank LIMIT 10
        """,
        [latest_trading_date],
    )
    top_prop_sell = [{'symbol': s, 'value': float(v)} for s, v in cur.fetchall() if v is not None]

    # --- Sector Allocation ---
    cur.execute(
        """
        SELECT ii.icb_code, ii.icb_name,
               AVG(ets.pct_price_change) AS pct_change,
               SUM(ets.total_value) AS total_value,
               COUNT(*) AS cnt,
               SUM(CASE WHEN ets.pct_price_change > 0 THEN 1 ELSE 0 END) AS pos,
               SUM(CASE WHEN ets.pct_price_change < 0 THEN 1 ELSE 0 END) AS neg,
               SUM(CASE WHEN ets.pct_price_change = 0 THEN 1 ELSE 0 END) AS flat
        FROM market_daily.equity_trading_stats ets
        JOIN equity_core.stock_profile sp ON sp.symbol = ets.symbol
        JOIN equity_core.icb_industry ii ON ii.icb_code = sp.icb_code_l3 AND ii.icb_level = 3
        WHERE ets.trading_date = %s
        GROUP BY ii.icb_code, ii.icb_name
        """,
        [latest_trading_date],
    )
    alloc_rows = [
        {
            'icb_code': c, 'icb_name': n, 'pct_price_change': p,
            'total_value': tv, 'count': cnt,
            'count_pos': pos, 'count_neg': neg, 'count_flat': flat,
        }
        for c, n, p, tv, cnt, pos, neg, flat in cur.fetchall()
    ]

    # --- Breadth EMA200 ---
    cur.execute(
        """
        SELECT ph.symbol, ph.trading_date, ph.close_price
        FROM market_daily.price_history ph
        JOIN equity_core.stock_profile sp ON sp.symbol = ph.symbol
        WHERE sp.com_group_code = 'VNINDEX'
          AND ph.trading_date BETWEEN %s AND %s
        """,
        [latest_trading_date - timedelta(days=420), latest_trading_date],
    )
    breadth_rows = [
        {'symbol': s, 'trading_date': d, 'close_price': c}
        for s, d, c in cur.fetchall()
    ]

    return {
        'index_impact': _compute_index_impact(impact_rows),
        'foreign': {
            'history': foreign_history,
            'top_net_buy': top_net_buy, 'top_net_sell': top_net_sell,
        },
        'proprietary': {
            'history': prop_history,
            'top_net_buy': top_prop_buy, 'top_net_sell': top_prop_sell,
        },
        'sector_allocation': _compute_sector_allocation(alloc_rows),
        'breadth_ema200': _compute_breadth_ema200(breadth_rows),
    }


# ---------------------------------------------------------------------------
# Task 7 — Entry Point
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BigSnapshotParams:
    date: date | None = None
    lang: str = 'vi'

    @classmethod
    def from_query(cls, query: dict[str, Any]) -> 'BigSnapshotParams':
        raw = (query.get('date') or '').strip()
        d = None
        if raw:
            try:
                d = date.fromisoformat(raw)
            except ValueError:
                d = None
        lang = (query.get('lang') or 'vi').strip().lower()
        if lang not in ('vi', 'en', 'cn', 'tw'):
            lang = 'vi'
        return cls(date=d, lang=lang)


def _resolve_latest_trading_date(cur) -> date | None:
    cur.execute("SELECT MAX(trading_date) FROM market_daily.equity_trading_stats")
    row = cur.fetchone()
    return row[0] if row and row[0] else None


def _resolve_latest_quarter(cur) -> tuple[int, int] | None:
    cur.execute(
        """
        SELECT year, period
        FROM equity_ratios.stock_ratios
        WHERE frequency='quarter'
        GROUP BY year, period
        ORDER BY year DESC, period DESC LIMIT 1
        """
    )
    row = cur.fetchone()
    return (int(row[0]), int(row[1])) if row else None


def fetch_big_snapshot(params: BigSnapshotParams) -> dict[str, Any]:
    """Assemble the full Big Snapshot payload from the CLAW database."""
    with connection.cursor() as cur:
        cur.execute("SET statement_timeout TO '60s'")
        latest = params.date or _resolve_latest_trading_date(cur)
        if latest is None:
            return {'trading_date': None, 'error': 'no trading data available'}

        quarter = _resolve_latest_quarter(cur)

        indexes, liquidity = _fetch_index_returns_and_liquidity(cur, latest)
        valuation = _fetch_valuation_pe_pb(cur, latest)
        earnings_q1 = _fetch_q1_earnings(cur, quarter[0]) if quarter else {}
        vn30_earnings = _fetch_vn30_earnings(cur, quarter[0]) if quarter else []
        top10 = _fetch_top10_market_cap(cur, latest)
        sectors = _fetch_icb_l3_sectors(cur, latest)
        sector_details = _fetch_sector_details(cur, latest, sectors)
        market_watch = _fetch_market_watch(cur, latest)

    return {
        'trading_date': latest.isoformat(),
        'latest_quarter': {'year': quarter[0], 'period': quarter[1]} if quarter else None,
        'macro': None,  # excluded — Phase 2
        'index_returns': {'indexes': indexes},
        'liquidity': liquidity,
        'valuation': valuation,
        'earnings_q1': earnings_q1,
        'vn30_earnings': vn30_earnings,
        'top10_market_cap': top10,
        'icb_l3_sectors': sectors,
        'sector_details': sector_details,
        'market_watch': market_watch,
    }
