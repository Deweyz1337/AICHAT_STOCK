from unittest.mock import patch

from tradingagents.dataflows.claw_adapter import (
    get_claw_balance_sheet,
    get_claw_cashflow,
    get_claw_income_statement,
)
from tradingagents.dataflows.config import reset_config
from tradingagents.dataflows.vn_market_rules import render_vn_market_rules
from tradingagents.dataflows.vn_news_adapter import get_vn_news


def test_financial_statement_rendering_includes_vnd_unit_and_statement_type():
    rows = [
        {
            "ticker": "VNM",
            "report_type": "CDKT",
            "year": 2026,
            "period": "Q2",
            "unit": "million VND",
            "values": [
                {
                    "field_code": "bsa1",
                    "label": "Total assets",
                    "value": 1000000,
                    "unit": "million VND",
                }
            ],
        }
    ]
    with patch(
        "tradingagents.dataflows.claw_adapter.get_ai_financial_statements_for_adapter",
        return_value=rows,
    ):
        output = get_claw_balance_sheet("VNM", curr_date="2026-07-07")

    assert "CDKT" in output
    assert "million VND" in output
    assert "bsa1" in output


def test_cashflow_and_income_statement_use_vn_statement_codes():
    with patch(
        "tradingagents.dataflows.claw_adapter.get_ai_financial_statements_for_adapter",
        return_value=[{"report_type": "LCTT", "year": 2026, "period": "Q2", "values": []}],
    ):
        assert "LCTT" in get_claw_cashflow("VNM", curr_date="2026-07-07")

    with patch(
        "tradingagents.dataflows.claw_adapter.get_ai_financial_statements_for_adapter",
        return_value=[{"report_type": "KQKD", "year": 2026, "period": "Q2", "values": []}],
    ):
        assert "KQKD" in get_claw_income_statement("VNM", curr_date="2026-07-07")


def test_news_rendering_uses_prefetched_rows_from_tradingweb():
    reset_config(
        {
            "vn_news": {
                "prefetched_rows": [
                    {
                        "title": "Vinamilk VNM announces quarterly update",
                        "source": "CafeF",
                        "url": "https://cafef.vn/vnm-update.htm",
                        "published_at": "2026-07-06T09:00:00+00:00",
                        "summary": "Company update",
                        "language": "vi",
                    }
                ]
            }
        }
    )
    output = get_vn_news("VNM", "2026-07-07", look_back_days=14, company_name="Vinamilk")

    assert "Vinamilk VNM announces quarterly update" in output
    assert "https://cafef.vn/vnm-update.htm" in output
    assert "2026-07-06" in output


def test_vn_market_rules_render_price_limits_and_settlement():
    output = render_vn_market_rules("HOSE")

    assert "T+2" in output
    assert "+/-7%" in output
    assert "foreign ownership" in output
