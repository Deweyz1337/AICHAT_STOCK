from unittest.mock import patch

import pytest

from tradingagents.dataflows.claw_adapter import (
    get_claw_fundamentals,
    get_claw_indicators,
    get_claw_stock_data,
    normalize_claw_ohlcv,
)
from tradingagents.dataflows.errors import NoMarketDataError
from tradingagents.dataflows.interface import route_to_vendor


CLAW_ROWS = [
    {
        "trading_date": "2026-01-02",
        "open": 100,
        "high": 105,
        "low": 99,
        "close": 104,
        "volume": 1000,
    },
    {
        "trading_date": "2026-01-05",
        "open": 104,
        "high": 108,
        "low": 103,
        "close": 107,
        "volume": 1200,
    },
]


def test_normalize_claw_ohlcv_accepts_claw_rows():
    frame = normalize_claw_ohlcv("FPT", CLAW_ROWS)

    assert list(frame.columns) == ["Date", "Open", "High", "Low", "Close", "Volume"]
    assert frame.iloc[-1]["Close"] == 107


def test_normalize_claw_ohlcv_raises_typed_no_data_for_empty_payload():
    with pytest.raises(NoMarketDataError):
        normalize_claw_ohlcv("FPT", [])


def test_get_claw_stock_data_formats_csv_from_ai_services_payload():
    with patch("tradingagents.dataflows.claw_adapter.fetch_ohlcv_for_adapter", return_value=CLAW_ROWS):
        result = get_claw_stock_data("FPT", "2026-01-01", "2026-01-06")

    assert "# Source: TradingWeb CLAW database" in result
    assert "2026-01-05,104,108,103,107,1200" in result


def test_get_claw_indicators_uses_claw_ohlcv_payload():
    rows = []
    for day in range(1, 35):
        rows.append(
            {
                "date": f"2026-01-{day:02d}" if day <= 31 else f"2026-02-{day - 31:02d}",
                "open": day,
                "high": day + 1,
                "low": day - 1,
                "close": day,
                "volume": 1000 + day,
            }
        )

    with patch("tradingagents.dataflows.claw_adapter.fetch_ohlcv_for_adapter", return_value=rows):
        result = get_claw_indicators("FPT", "rsi", "2026-02-03", 2)

    assert "## rsi values from 2026-02-01 to 2026-02-03" in result
    assert "2026-02-03:" in result


def test_get_claw_fundamentals_imports_only_ai_service_boundary():
    services = {
        "company_profile": lambda ticker: {"ticker": ticker, "exchange": "HOSE"},
        "fundamentals": lambda ticker, curr_date: {"roe": 0.2, "as_of": curr_date},
        "financial_statements": lambda *args, **kwargs: [],
        "ohlcv": lambda *args, **kwargs: [],
    }
    with patch("tradingagents.dataflows.claw_adapter._import_claw_services", return_value=services):
        result = get_claw_fundamentals("FPT", "2026-01-05")

    assert '"exchange": "HOSE"' in result
    assert '"roe": 0.2' in result


def test_route_to_vendor_accepts_claw_as_explicit_vendor():
    from tradingagents.dataflows import interface

    original = interface.VENDOR_METHODS["get_stock_data"]["claw"]
    interface.VENDOR_METHODS["get_stock_data"]["claw"] = lambda *args, **kwargs: "claw stock data"
    try:
        with patch(
            "tradingagents.dataflows.interface.get_config",
            return_value={"data_vendors": {"core_stock_apis": "claw"}, "tool_vendors": {}},
        ):
            assert route_to_vendor("get_stock_data", "FPT", "2026-01-01", "2026-01-02") == "claw stock data"
    finally:
        interface.VENDOR_METHODS["get_stock_data"]["claw"] = original
