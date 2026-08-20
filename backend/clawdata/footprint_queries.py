from dataclasses import dataclass
from datetime import date as date_cls
from functools import reduce
from math import gcd
from typing import Any, Literal

from django.db import connection


FootprintMode = Literal['1d', '15m']
VALID_INTERVALS = frozenset({5, 10, 15, 30})
MAX_SESSIONS = 10


@dataclass(frozen=True)
class FootprintParams:
    symbol: str
    date: str | None = None
    mode: FootprintMode = '1d'
    interval_minutes: int = 15
    sessions: int = 7

    @classmethod
    def from_query(cls, query: dict[str, Any]) -> 'FootprintParams':
        symbol = _blank_to_none(query.get('symbol'))
        if symbol is None:
            raise ValueError('symbol is required')

        mode = _blank_to_none(query.get('mode')) or '1d'
        if mode not in ('1d', '15m'):
            raise ValueError("mode must be '1d' or '15m'")

        interval_value = query.get('interval', 15)
        interval_minutes = _parse_int(interval_value, 'interval')
        if interval_minutes not in VALID_INTERVALS:
            raise ValueError('interval must be one of 5, 10, 15, or 30')

        date_value = _parse_date(_blank_to_none(query.get('date')))
        default_sessions = 3 if mode == '15m' else 7
        sessions = _parse_int(query.get('sessions', default_sessions), 'sessions')
        if sessions < 1 or sessions > MAX_SESSIONS:
            raise ValueError(f'sessions must be between 1 and {MAX_SESSIONS}')

        return cls(
            symbol=symbol.upper(),
            date=date_value,
            mode=mode,
            interval_minutes=interval_minutes,
            sessions=sessions,
        )


def detect_price_step(prices: list[Any]) -> int | None:
    normalized_values = set()
    for price in prices:
        parsed = _parse_optional_price(price)
        if parsed is not None:
            normalized_values.add(parsed)
    normalized = sorted(normalized_values)
    if len(normalized) < 2:
        return None

    diffs = [
        right - left
        for left, right in zip(normalized, normalized[1:])
        if right - left > 0
    ]
    if not diffs:
        return None

    return max(1, reduce(gcd, diffs))


def calculate_value_area(
    profile: list[dict[str, Any]],
    coverage: float = 0.7,
) -> dict[str, Any]:
    if not profile:
        return {'poc_price': None, 'vah': None, 'val': None}

    rows = sorted(profile, key=lambda row: row['price'])
    total_volume = sum(float(row.get('total') or 0) for row in rows)
    if total_volume <= 0:
        first_price = rows[0]['price']
        return {'poc_price': first_price, 'vah': first_price, 'val': first_price}

    poc_index = max(
        range(len(rows)),
        key=lambda index: float(rows[index].get('total') or 0),
    )
    poc_price = rows[poc_index]['price']
    included_volume = float(rows[poc_index].get('total') or 0)
    target_volume = total_volume * coverage
    left = right = poc_index

    while included_volume < target_volume and (left > 0 or right < len(rows) - 1):
        left_volume = float(rows[left - 1].get('total') or 0) if left > 0 else None
        right_volume = float(rows[right + 1].get('total') or 0) if right < len(rows) - 1 else None

        if right_volume is None or (left_volume is not None and left_volume >= right_volume):
            left -= 1
            included_volume += float(rows[left].get('total') or 0)
        else:
            right += 1
            included_volume += float(rows[right].get('total') or 0)

    return {
        'poc_price': poc_price,
        'vah': rows[right]['price'],
        'val': rows[left]['price'],
    }


def fetch_footprint(params: FootprintParams) -> dict[str, Any]:
    session_dates = _fetch_session_dates(params.symbol, params.date, params.sessions)
    if not session_dates:
        return _empty_response(params, None, None)

    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        if params.mode == '1d':
            bars, all_prices = _fetch_daily_bars(cursor, params.symbol, session_dates)
        else:
            bars, all_prices = _fetch_interval_bars(
                cursor,
                params.symbol,
                session_dates,
                params.interval_minutes,
            )

    price_step = detect_price_step(all_prices)
    return {
        'symbol': params.symbol,
        'date': _date_to_string(session_dates[-1]),
        'mode': params.mode,
        'interval_minutes': params.interval_minutes,
        'sessions': params.sessions,
        'session_dates': [_date_to_string(session_date) for session_date in session_dates],
        'price_step': price_step,
        'bars': bars,
        'session_profile': _build_session_profile(bars),
    }


def _fetch_latest_date(symbol: str) -> Any:
    dates = _fetch_session_dates(symbol, None, 1)
    return dates[0] if dates else None


def _fetch_session_dates(symbol: str, anchor_date: str | None, limit: int) -> list[Any]:
    clauses = ['symbol = %s']
    params: list[Any] = [symbol]
    if anchor_date:
        clauses.append('session_date <= %s')
        params.append(anchor_date)
    where = ' AND '.join(clauses)

    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute(
            f"""
            SELECT session_date
            FROM (
                SELECT DISTINCT session_date
                FROM public.intraday_raw_ledata
                WHERE {where}
                ORDER BY session_date DESC
                LIMIT %s
            ) recent
            ORDER BY session_date ASC
            """,
            [*params, limit],
        )
        rows = cursor.fetchall()
    return [row[0] for row in rows]


def _fetch_interval_bars(
    cursor,
    symbol: str,
    session_dates: list[Any],
    interval_minutes: int,
) -> tuple[list[dict[str, Any]], list[Any]]:
    if not session_dates:
        return [], []
    cursor.execute(
        """
        WITH ticks AS (
            SELECT
                trunc_time,
                ingest_sequence,
                trunc_time AT TIME ZONE 'Asia/Ho_Chi_Minh' AS local_time,
                date_trunc('hour', trunc_time AT TIME ZONE 'Asia/Ho_Chi_Minh')
                    + (
                        floor(
                            extract(minute FROM trunc_time AT TIME ZONE 'Asia/Ho_Chi_Minh')
                            / %s
                        ) * %s
                    ) * interval '1 minute' AS local_bar_time,
                match_price::numeric AS match_price,
                match_vol::numeric AS match_vol,
                match_type
            FROM public.intraday_raw_ledata
            WHERE symbol = %s
              AND session_date = ANY(%s)
              AND match_price IS NOT NULL
              AND match_vol IS NOT NULL
        ),
        bar_ohlc AS (
            SELECT
                local_bar_time,
                (array_agg(match_price ORDER BY trunc_time ASC, ingest_sequence ASC NULLS LAST))[1] AS open_price,
                max(match_price) AS high_price,
                min(match_price) AS low_price,
                (array_agg(match_price ORDER BY trunc_time DESC, ingest_sequence DESC NULLS LAST))[1] AS close_price
            FROM ticks
            GROUP BY local_bar_time
        ),
        cells AS (
            SELECT
                local_bar_time,
                match_price AS price,
                sum(CASE WHEN match_type = 'b' THEN match_vol ELSE 0 END) AS buy_volume,
                sum(CASE WHEN match_type = 's' THEN match_vol ELSE 0 END) AS sell_volume,
                sum(match_vol) AS total_volume
            FROM ticks
            GROUP BY local_bar_time, match_price
        )
        SELECT
            cells.local_bar_time,
            bar_ohlc.open_price,
            bar_ohlc.high_price,
            bar_ohlc.low_price,
            bar_ohlc.close_price,
            cells.price,
            cells.buy_volume,
            cells.sell_volume,
            cells.total_volume
        FROM cells
        JOIN bar_ohlc ON bar_ohlc.local_bar_time = cells.local_bar_time
        ORDER BY cells.local_bar_time ASC, cells.price ASC
        """,
        [interval_minutes, interval_minutes, symbol, session_dates],
    )
    return _rows_to_bars(_cursor_dicts(cursor))


def _fetch_daily_bars(
    cursor,
    symbol: str,
    session_dates: list[Any],
) -> tuple[list[dict[str, Any]], list[Any]]:
    if not session_dates:
        return [], []
    cursor.execute(
        """
        WITH ticks AS (
            SELECT
                session_date,
                trunc_time,
                ingest_sequence,
                match_price::numeric AS match_price,
                match_vol::numeric AS match_vol,
                match_type
            FROM public.intraday_raw_ledata
            WHERE symbol = %s
              AND session_date = ANY(%s)
              AND match_price IS NOT NULL
              AND match_vol IS NOT NULL
        ),
        bar_ohlc AS (
            SELECT
                session_date::timestamp AS local_bar_time,
                (array_agg(match_price ORDER BY trunc_time ASC, ingest_sequence ASC NULLS LAST))[1] AS open_price,
                max(match_price) AS high_price,
                min(match_price) AS low_price,
                (array_agg(match_price ORDER BY trunc_time DESC, ingest_sequence DESC NULLS LAST))[1] AS close_price
            FROM ticks
            GROUP BY session_date
        ),
        cells AS (
            SELECT
                session_date,
                match_price AS price,
                sum(CASE WHEN match_type = 'b' THEN match_vol ELSE 0 END) AS buy_volume,
                sum(CASE WHEN match_type = 's' THEN match_vol ELSE 0 END) AS sell_volume,
                sum(match_vol) AS total_volume
            FROM ticks
            GROUP BY session_date, match_price
        )
        SELECT
            bar_ohlc.local_bar_time,
            bar_ohlc.open_price,
            bar_ohlc.high_price,
            bar_ohlc.low_price,
            bar_ohlc.close_price,
            cells.price,
            cells.buy_volume,
            cells.sell_volume,
            cells.total_volume
        FROM cells
        JOIN bar_ohlc ON bar_ohlc.local_bar_time = cells.session_date::timestamp
        ORDER BY bar_ohlc.local_bar_time ASC, cells.price ASC
        """,
        [symbol, session_dates],
    )
    return _rows_to_bars(_cursor_dicts(cursor))


def _rows_to_bars(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    all_prices = []

    for row in rows:
        time_key = _date_to_string(row.get('local_bar_time'))
        if time_key is None:
            continue

        bar = grouped.setdefault(
            time_key,
            {
                'time': time_key,
                'open': _number_to_float(row.get('open_price')),
                'high': _number_to_float(row.get('high_price')),
                'low': _number_to_float(row.get('low_price')),
                'close': _number_to_float(row.get('close_price')),
                'buy_volume': 0.0,
                'sell_volume': 0.0,
                'total_volume': 0.0,
                'delta': 0.0,
                'poc_price': None,
                'cells': [],
            },
        )

        price = _number_to_float(row.get('price'))
        if price is None:
            continue
        all_prices.append(price)

        cell = _cell_payload(
            price,
            row.get('buy_volume'),
            row.get('sell_volume'),
            row.get('total_volume'),
        )
        bar['cells'].append(cell)
        bar['buy_volume'] += cell['buy']
        bar['sell_volume'] += cell['sell']
        bar['total_volume'] += cell['total']

    bars = []
    for bar in grouped.values():
        bar['cells'].sort(key=lambda cell: cell['price'])
        bar['delta'] = bar['buy_volume'] - bar['sell_volume']
        if bar['cells']:
            bar['poc_price'] = max(bar['cells'], key=lambda cell: cell['total'])['price']
        bars.append(bar)

    bars.sort(key=lambda bar: bar['time'])
    return bars, all_prices


def _build_session_profile(bars: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not bars:
        return None

    by_price: dict[float, dict[str, float]] = {}
    for bar in bars:
        for cell in bar.get('cells') or []:
            price = _number_to_float(cell.get('price'))
            if price is None:
                continue
            bucket = by_price.setdefault(price, {'buy': 0.0, 'sell': 0.0, 'total': 0.0})
            bucket['buy'] += _number_to_float(cell.get('buy')) or 0.0
            bucket['sell'] += _number_to_float(cell.get('sell')) or 0.0
            bucket['total'] += _number_to_float(cell.get('total')) or 0.0

    profile = [
        _cell_payload(price, values['buy'], values['sell'], values['total'])
        for price, values in sorted(by_price.items())
    ]
    if not profile:
        return None

    buy_volume = sum(cell['buy'] for cell in profile)
    sell_volume = sum(cell['sell'] for cell in profile)
    total_volume = sum(cell['total'] for cell in profile)
    value_area = calculate_value_area(profile)
    return {
        'poc_price': value_area['poc_price'],
        'vah': value_area['vah'],
        'val': value_area['val'],
        'buy_volume': buy_volume,
        'sell_volume': sell_volume,
        'total_volume': total_volume,
        'delta': buy_volume - sell_volume,
        'profile': profile,
    }


def _cell_payload(price: Any, buy: Any, sell: Any, total: Any) -> dict[str, Any]:
    buy_value = _number_to_float(buy) or 0.0
    sell_value = _number_to_float(sell) or 0.0
    total_value = _number_to_float(total)
    if total_value is None:
        total_value = buy_value + sell_value
    return {
        'price': _number_to_float(price),
        'buy': buy_value,
        'sell': sell_value,
        'total': total_value,
        'delta': buy_value - sell_value,
        'imbalance': _imbalance(buy_value, sell_value),
    }


def _imbalance(buy: Any, sell: Any, ratio: float = 2.5) -> str:
    buy_value = _number_to_float(buy) or 0.0
    sell_value = _number_to_float(sell) or 0.0
    if buy_value <= 0 and sell_value <= 0:
        return 'neutral'
    if buy_value > 0 and (sell_value == 0 or buy_value >= sell_value * ratio):
        return 'buy'
    if sell_value > 0 and (buy_value == 0 or sell_value >= buy_value * ratio):
        return 'sell'
    return 'neutral'


def _empty_response(
    params: FootprintParams,
    session_date: Any,
    price_step: int | None,
) -> dict[str, Any]:
    return {
        'symbol': params.symbol,
        'date': _date_to_string(session_date),
        'mode': params.mode,
        'interval_minutes': params.interval_minutes,
        'sessions': params.sessions,
        'session_dates': [],
        'price_step': price_step,
        'bars': [],
        'session_profile': None,
    }


def _cursor_dicts(cursor) -> list[dict[str, Any]]:
    columns = [col[0] for col in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def _blank_to_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _parse_int(value: Any, field: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f'{field} must be an integer')


def _parse_date(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return date_cls.fromisoformat(value).isoformat()
    except ValueError:
        raise ValueError('date must use YYYY-MM-DD format')


def _parse_optional_price(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def _date_to_string(value: Any) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, 'isoformat') else str(value)


def _number_to_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)
