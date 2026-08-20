PRICE_LIMITS = {"HOSE": "+/-7%", "HNX": "+/-10%", "UPCOM": "+/-15%"}


def render_vn_market_rules(exchange: str | None = None) -> str:
    exchange_key = (exchange or "HOSE").upper()
    limit = PRICE_LIMITS.get(exchange_key, "HOSE +/-7%, HNX +/-10%, UPCOM +/-15%")
    return "\n".join(
        [
            "## Vietnam market rules",
            "",
            "- Settlement cycle for listed equities is T+2.",
            f"- Daily price limit for {exchange_key} is {limit}.",
            "- Opening and closing auctions use ATO/ATC where applicable.",
            "- Prices and financial statements are in VND unless explicitly labeled otherwise.",
            "- foreign ownership limits and remaining foreign room can affect whether foreign investors can buy.",
            "- Do not recommend same-day round trips in newly purchased listed shares.",
        ]
    )
