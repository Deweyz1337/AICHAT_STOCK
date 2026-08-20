from tradingagents.dataflows.config import get_config, reset_config, set_config


def test_reset_config_drops_previous_nested_vendor_override():
    reset_config()
    set_config({"data_vendors": {"core_stock_apis": "claw"}})

    assert get_config()["data_vendors"]["core_stock_apis"] == "claw"

    reset_config()

    assert get_config()["data_vendors"]["core_stock_apis"] == "yfinance"


def test_reset_config_isolates_consecutive_customer_runs():
    reset_config(
        {
            "output_language": "Vietnamese",
            "tenant_key": "user:1",
            "ticker": "VNM",
            "data_vendors": {"core_stock_apis": "claw"},
        }
    )

    reset_config(
        {
            "output_language": "English",
            "tenant_key": "user:2",
            "ticker": "FPT",
            "data_vendors": {"core_stock_apis": "yfinance"},
        }
    )
    config = get_config()

    assert config["output_language"] == "English"
    assert config["ticker"] == "FPT"
    assert config["tenant_key"] == "user:2"
    assert "VNM" not in str(config)
    assert "user:1" not in str(config)
