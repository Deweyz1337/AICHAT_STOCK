from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Iterable

from django.db import connection


def parse_symbol_list(value: str | None) -> list[str]:
    if not value:
        return []
    return sorted({item.strip().upper() for item in value.split(",") if item.strip()})


def read_symbols_file(path: str | None) -> list[str]:
    if not path:
        return []
    text = Path(path).read_text(encoding="utf-8")
    return sorted({line.strip().upper() for line in text.splitlines() if line.strip() and not line.startswith("#")})


def fetch_all_equity_symbols(limit: int | None = None) -> list[str]:
    sql = """
        SELECT symbol
        FROM equity_core.stock_profile
        WHERE symbol IS NOT NULL
          AND btrim(symbol) <> ''
        ORDER BY symbol
    """
    if limit:
        sql += " LIMIT %s"
        params: list[int] = [limit]
    else:
        params = []
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        cursor.execute(sql, params)
        return [row[0].upper() for row in cursor.fetchall()]


def resolve_symbols(symbols: str | None, symbols_file: str | None = None, all_limit: int | None = None) -> list[str]:
    if symbols and symbols.strip().lower() == "all":
        return fetch_all_equity_symbols(limit=all_limit)
    resolved = parse_symbol_list(symbols)
    resolved.extend(read_symbols_file(symbols_file))
    return sorted(set(resolved))


def yearly_windows(from_date: date, to_date: date) -> Iterable[tuple[date, date]]:
    year = from_date.year
    while year <= to_date.year:
        start = max(from_date, date(year, 1, 1))
        end = min(to_date, date(year, 12, 31))
        if start <= end:
            yield start, end
        year += 1
