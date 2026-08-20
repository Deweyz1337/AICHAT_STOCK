from tradingagents.agents.analysts.news_analyst import _news_tools_and_context
from tradingagents.dataflows.config import reset_config


def test_prefetched_vn_news_is_injected_without_optional_external_tools():
    reset_config(
        {
            "vn_news": {
                "max_age_days": 14,
                "prefetched_rows": [
                    {
                        "title": "SSI đặt kế hoạch lợi nhuận 2026",
                        "source": "AnySearch",
                        "url": "https://example.com/ssi-plan",
                        "published_at": None,
                        "source_quality": "anysearch",
                    }
                ],
            },
            "vn_data_pack": {"model_tier": "low"},
        }
    )

    tools, context = _news_tools_and_context(
        {"company_of_interest": "SSI", "trade_date": "2026-07-10"}
    )

    assert tools == []
    assert "SSI đặt kế hoạch lợi nhuận 2026" in context
    assert "Không rõ ngày" in context


def test_missing_prefetched_news_keeps_fallback_tools():
    reset_config({"vn_news": {"prefetched_rows": []}})

    tools, context = _news_tools_and_context(
        {"company_of_interest": "SSI", "trade_date": "2026-07-10"}
    )

    assert context == ""
    assert [tool.name for tool in tools] == [
        "get_news",
        "get_global_news",
        "get_macro_indicators",
        "get_prediction_markets",
    ]
