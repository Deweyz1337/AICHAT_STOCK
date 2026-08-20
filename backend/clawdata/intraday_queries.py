from dataclasses import dataclass
from typing import Any

from django.db import connection


MAX_INTRADAY_STATISTICS_LIMIT = 100


@dataclass(frozen=True)
class IntradayStatisticsParams:
    limit: int = 100
    offset: int = 0
    date: str | None = None

    @classmethod
    def from_query(cls, query: dict[str, Any]) -> 'IntradayStatisticsParams':
        limit = _parse_int(query.get('limit', 100), 'limit')
        offset = _parse_int(query.get('offset', 0), 'offset')
        if limit < 1 or limit > MAX_INTRADAY_STATISTICS_LIMIT:
            raise ValueError(f'limit must be between 1 and {MAX_INTRADAY_STATISTICS_LIMIT}')
        if offset < 0:
            raise ValueError('offset must be greater than or equal to 0')
        return cls(limit=limit, offset=offset, date=_blank_to_none(query.get('date')))


def fetch_intraday_statistics(params: IntradayStatisticsParams) -> dict[str, Any]:
    session_date = params.date or _fetch_latest_session_date()
    if session_date is None:
        return {'count': 0, 'date': None, 'audit_status': 'audit_required', 'results': []}

    count_sql = """
        SELECT count(*)
        FROM public.intraday_feature_daily
        WHERE session_date = %s
    """
    data_sql = """
        SELECT
            symbol,
            session_date,
            as_of,
            is_final,
            feature_version,
            data_phase,
            buy_vol,
            sell_vol,
            ofi,
            vwap,
            trade_count,
            morning_ofi,
            afternoon_ofi,
            last_30m_ofi,
            atc_ofi,
            coverage_ratio,
            warnings,
            updated_at
        FROM public.intraday_feature_daily
        WHERE session_date = %s
        ORDER BY symbol ASC
        LIMIT %s OFFSET %s
    """

    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '20s'")
        cursor.execute(count_sql, [session_date])
        count = cursor.fetchone()[0]
        cursor.execute(data_sql, [session_date, params.limit, params.offset])
        columns = [col[0] for col in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    return {
        'count': count,
        'date': _date_to_string(session_date),
        'audit_status': 'audit_required',
        'results': [_adapt_intraday_row(row) for row in rows],
    }


def _fetch_latest_session_date() -> Any:
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute('SELECT max(session_date) FROM public.intraday_feature_daily')
        row = cursor.fetchone()
    return row[0] if row else None


def _adapt_intraday_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        'symbol': row.get('symbol'),
        'session_date': _date_to_string(row.get('session_date')),
        'as_of': _date_to_string(row.get('as_of')),
        'is_final': row.get('is_final'),
        'feature_version': row.get('feature_version'),
        'data_phase': row.get('data_phase'),
        'buy_vol': _number_to_float(row.get('buy_vol')),
        'sell_vol': _number_to_float(row.get('sell_vol')),
        'ofi': _number_to_float(row.get('ofi')),
        'vwap': _number_to_float(row.get('vwap')),
        'trade_count': _number_to_int(row.get('trade_count')),
        'morning_ofi': _number_to_float(row.get('morning_ofi')),
        'afternoon_ofi': _number_to_float(row.get('afternoon_ofi')),
        'last_30m_ofi': _number_to_float(row.get('last_30m_ofi')),
        'atc_ofi': _number_to_float(row.get('atc_ofi')),
        'coverage_ratio': _number_to_float(row.get('coverage_ratio')),
        'warnings': row.get('warnings'),
        'updated_at': _date_to_string(row.get('updated_at')),
        'source_table': 'public.intraday_feature_daily',
    }


def _parse_int(value: Any, field: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f'{field} must be an integer')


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
