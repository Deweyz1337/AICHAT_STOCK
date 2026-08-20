from __future__ import annotations

from datetime import date
from typing import Any

import requests
from django.db import connection

from .client import SSIBackfillClient, day_end_ts, day_start_ts, format_vn_date


EXPECTED_PRICE_HISTORY_COLUMNS = {
    "symbol",
    "instrument_type",
    "trading_date",
    "open_price",
    "high_price",
    "low_price",
    "close_price",
    "volume",
    "source",
    "data_status",
}


def collect_db_preflight() -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '20s'")
        cursor.execute(
            """
            SELECT current_database(), current_user, inet_server_addr()::text,
                   inet_server_port(), current_setting('search_path')
            """
        )
        db_name, user, addr, port, search_path = cursor.fetchone()
        cursor.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'market_daily'
              AND table_name = 'price_history'
            ORDER BY ordinal_position
            """
        )
        price_columns = [row[0] for row in cursor.fetchall()]
        cursor.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM information_schema.schemata
                WHERE schema_name = 'tradingweb_events'
            )
            """
        )
        events_schema_exists = cursor.fetchone()[0]
        cursor.execute(
            """
            SELECT
                has_table_privilege(current_user, 'market_daily.price_history', 'SELECT'),
                has_table_privilege(current_user, 'market_daily.price_history', 'INSERT'),
                has_table_privilege(current_user, 'market_daily.price_history', 'UPDATE')
            """
        )
        price_select, price_insert, price_update = cursor.fetchone()

    missing_columns = sorted(EXPECTED_PRICE_HISTORY_COLUMNS - set(price_columns))
    return {
        "database": db_name,
        "user": user,
        "server_addr": addr,
        "server_port": port,
        "search_path": search_path,
        "price_history_columns": price_columns,
        "missing_price_history_columns": missing_columns,
        "tradingweb_events_exists": bool(events_schema_exists),
        "price_history_privileges": {
            "select": bool(price_select),
            "insert": bool(price_insert),
            "update": bool(price_update),
        },
    }


def check_ssi_endpoints(symbol: str = "SSI") -> dict[str, Any]:
    today = date.today()
    history_from = date(2024, 9, 19)
    history_to = date(2024, 9, 25)
    ca_from = date(2024, 9, 23)
    ca_to = date(2024, 9, 23)
    headers = SSIBackfillClient.headers()

    history_response = requests.get(
        f"{SSIBackfillClient.BASE_URL}/statistics/charts/history",
        params={
            "resolution": "1D",
            "symbol": symbol.upper(),
            "from": day_start_ts(history_from),
            "to": day_end_ts(history_to),
        },
        headers=headers,
        timeout=20,
    )
    ca_response = requests.get(
        f"{SSIBackfillClient.BASE_URL}/statistics/company/ssmi/corporate-actions",
        params={
            "fromDate": format_vn_date(ca_from),
            "toDate": format_vn_date(ca_to),
            "page": 1,
            "pageSize": 100,
            "symbol": symbol.upper(),
            "eventCode": "DIV,ISS,AIS,TS,AGME,EGME,BOME,KQQY,KQCT,DD",
            "dateType": "ExrightDate",
            "orderBy": "ExrightDate",
            "order": "asc",
            "language": "vn",
        },
        headers=headers,
        timeout=20,
    )

    history_payload = _safe_json(history_response)
    ca_payload = _safe_json(ca_response)
    history_data = history_payload.get("data") if isinstance(history_payload, dict) else {}
    ca_rows = ca_payload.get("data") if isinstance(ca_payload, dict) else []
    return {
        "checked_at": today.isoformat(),
        "history": {
            "status_code": history_response.status_code,
            "array_lengths": {
                key: len(history_data.get(key) or []) if isinstance(history_data, dict) else 0
                for key in ("t", "o", "h", "l", "c", "v")
            },
            "shape_ok": history_response.status_code == 200 and isinstance(history_data, dict) and bool(history_data.get("t")),
        },
        "corporate_actions": {
            "status_code": ca_response.status_code,
            "row_count": len(ca_rows) if isinstance(ca_rows, list) else 0,
            "shape_ok": ca_response.status_code == 200 and isinstance(ca_rows, list),
            "symbol_filtered": (
                isinstance(ca_rows, list)
                and bool(ca_rows)
                and all(str(row.get("symbol", "")).upper() == symbol.upper() for row in ca_rows if isinstance(row, dict))
            ),
        },
    }


def _safe_json(response: requests.Response) -> dict[str, Any]:
    try:
        payload = response.json()
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}
