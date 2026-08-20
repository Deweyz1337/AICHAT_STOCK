from unittest.mock import patch

import pandas as pd

from tradingagents.dataflows.config import reset_config
from tradingagents.dataflows.market_data_validator import build_verified_market_snapshot
from tradingagents.graph.trading_graph import TradingAgentsGraph


def test_verified_snapshot_uses_claw_loader_when_configured():
    reset_config({"data_vendors": {"technical_indicators": "claw"}})
    df = pd.DataFrame(
        [
            {"Date": pd.Timestamp("2026-07-06"), "Open": 10, "High": 11, "Low": 9, "Close": 10, "Volume": 1000},
            {"Date": pd.Timestamp("2026-07-07"), "Open": 11, "High": 12, "Low": 10, "Close": 11, "Volume": 2000},
        ]
    )

    with patch("tradingagents.dataflows.market_data_validator.load_ohlcv_from_claw", return_value=df) as loader:
        output = build_verified_market_snapshot("VNM", "2026-07-07", look_back_days=2)

    loader.assert_called_once()
    assert "Verified market data snapshot for VNM" in output


def test_vn_fetch_returns_uses_claw_not_yfinance():
    graph = TradingAgentsGraph.__new__(TradingAgentsGraph)
    graph.config = {"market": "VN", "benchmark_ticker": "VNINDEX"}
    prices = pd.DataFrame(
        [
            {"Date": pd.Timestamp("2026-07-01"), "Close": 100},
            {"Date": pd.Timestamp("2026-07-02"), "Close": 105},
        ]
    )
    benchmark = pd.DataFrame(
        [
            {"Date": pd.Timestamp("2026-07-01"), "Close": 1000},
            {"Date": pd.Timestamp("2026-07-02"), "Close": 1010},
        ]
    )

    with patch("tradingagents.graph.trading_graph.load_ohlcv_from_claw", side_effect=[prices, benchmark]):
        raw, alpha, days = graph._fetch_returns("VNM", "2026-07-01", holding_days=1, benchmark="VNINDEX")

    assert round(raw, 4) == 0.05
    assert round(alpha, 4) == 0.04
    assert days == 1


def test_vn_instrument_context_includes_market_rules():
    graph = TradingAgentsGraph.__new__(TradingAgentsGraph)
    graph.config = {
        "market": "VN",
        "market_rules": {"settlement_cycle": "T+2", "currency": "VND"},
    }

    with patch(
        "tradingagents.graph.trading_graph.resolve_instrument_identity",
        return_value={"company_name": "Vinamilk"},
    ):
        context = graph.resolve_instrument_context("VNM", "stock")

    assert "T+2" in context
    assert "VND" in context
