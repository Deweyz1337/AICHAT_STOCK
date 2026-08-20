TRADINGWEB_TO_TRADINGAGENTS_LANGUAGE = {
    "vi": "Vietnamese",
    "en": "English",
    "cn": "Simplified Chinese",
    "tw": "Traditional Chinese",
}


def tradingagents_language_for_user(user) -> str:
    return TRADINGWEB_TO_TRADINGAGENTS_LANGUAGE.get(
        getattr(user, "preferred_language", "vi"),
        "Vietnamese",
    )
