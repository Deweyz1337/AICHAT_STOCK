from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from tradingagents.agents.utils.agent_utils import (
    get_global_news,
    get_instrument_context_from_state,
    get_language_instruction,
    get_macro_indicators,
    get_news,
    get_prediction_markets,
)
from tradingagents.dataflows.config import get_config
from tradingagents.dataflows.vn_news_adapter import get_vn_news


def _news_tools_and_context(state):
    """Prefer the deterministic TradingWeb evidence pack when it is available."""
    config = get_config()
    news_config = config.get("vn_news") or {}
    rows = news_config.get("prefetched_rows") or []
    if rows:
        symbol = state.get("company_of_interest") or ""
        look_back_days = int(news_config.get("max_age_days") or 14)
        return [], get_vn_news(symbol, state["trade_date"], look_back_days)
    return [get_news, get_global_news, get_macro_indicators, get_prediction_markets], ""


def create_news_analyst(llm):
    def news_analyst_node(state):
        current_date = state["trade_date"]
        asset_type = state.get("asset_type", "stock")
        asset_label = "company" if asset_type == "stock" else "asset"
        instrument_context = get_instrument_context_from_state(state)

        tools, prefetched_news_context = _news_tools_and_context(state)

        system_message = (
            f"You are a news researcher for Vietnam equities. Analyze recent news and macro context relevant to trading the {asset_label}. "
            "Prefer prefetched VN news rows (including CLAW corporate events) and the prefetched VN macro/market context pack when present. "
            "Use tools as needed: get_news for ticker-specific items, get_global_news for broader context, "
            "get_prediction_markets for market-implied probabilities. "
            "get_macro_indicators (FRED) is optional only if prefetched VN macro is missing and you need a specific global series — empty FRED is non-fatal. "
            "Do not invent company catalysts that are not in attributed news/events. "
            "If there is no company-specific news, say so and focus on sector/macro implications."
            f"\n\nDeterministic prefetched news evidence:\n{prefetched_news_context}"
            + """ Append a Markdown table of key points at the end."""
            + get_language_instruction()
        )

        prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "You are a helpful AI assistant, collaborating with other assistants."
                    " Use the provided tools to progress towards answering the question."
                    " If you are unable to fully answer, that's OK; another assistant with different tools"
                    " will help where you left off. Execute what you can to make progress."
                    " If you or any other assistant has the FINAL TRANSACTION PROPOSAL: **BUY/HOLD/SELL** or deliverable,"
                    " prefix your response with FINAL TRANSACTION PROPOSAL: **BUY/HOLD/SELL** so the team knows to stop."
                    " You have access to the following tools: {tool_names}."
                    " Today's date is {current_date}; treat it as 'now' for all analysis and tool-call date ranges. {instrument_context}\n"
                    "{system_message}",
                ),
                MessagesPlaceholder(variable_name="messages"),
            ]
        )

        prompt = prompt.partial(system_message=system_message)
        prompt = prompt.partial(tool_names=", ".join([tool.name for tool in tools]))
        prompt = prompt.partial(current_date=current_date)
        prompt = prompt.partial(instrument_context=instrument_context)

        chain = prompt | (llm.bind_tools(tools) if tools else llm)
        result = chain.invoke(state["messages"])

        report = ""

        if len(result.tool_calls) == 0:
            report = result.content

        return {
            "messages": [result],
            "news_report": report,
        }

    return news_analyst_node
