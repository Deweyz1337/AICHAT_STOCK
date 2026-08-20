# TradingAgents/graph/setup.py

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from tradingagents.agents import (
    create_aggressive_debator,
    create_bear_researcher,
    create_bull_researcher,
    create_conservative_debator,
    create_fundamentals_analyst,
    create_market_analyst,
    create_msg_delete,
    create_neutral_debator,
    create_news_analyst,
    create_portfolio_manager,
    create_research_manager,
    create_sentiment_analyst,
    create_trader,
)
from tradingagents.agents.briefing import create_briefing_node
from tradingagents.agents.utils.agent_states import AgentState

from .analyst_execution import build_analyst_execution_plan
from .conditional_logic import ConditionalLogic

# Every target a shared conditional router can return. Each edge driven by the
# router maps all of them, so a fall-through return (e.g. under prompt/i18n/
# refactor drift in the speaker labels) can never hit a missing path_map entry
# and crash LangGraph mid-run (#1088).
DEBATE_PATH_MAP = {
    "Bull Researcher": "Bull Researcher",
    "Bear Researcher": "Bear Researcher",
    "Research Manager": "Research Manager",
}
RISK_ANALYSIS_PATH_MAP = {
    "Aggressive Analyst": "Aggressive Analyst",
    "Conservative Analyst": "Conservative Analyst",
    "Neutral Analyst": "Neutral Analyst",
    "Portfolio Manager": "Portfolio Manager",
}

# Graph topology variants:
# - legacy: analysts → bull/bear → manager → trader → risk → PM (no briefing node)
# - brief_debate: analysts → briefing → bull/bear → manager → trader → risk → PM
# - full: identical topology to brief_debate; depth differs via max_*_rounds / models
# - slim: analysts → briefing → manager → trader → PM (skip bull/bear/risk)
#
# Default when unset/invalid is brief_debate (free reliability path), not legacy.
# full and brief_debate share edges; do not assume "full" adds premium-only nodes.
GRAPH_VARIANTS = frozenset({"legacy", "brief_debate", "full", "slim"})


def normalize_graph_variant(value: str | None) -> str:
    """Normalize graph_variant; empty/invalid → brief_debate (aligned with Django)."""
    import logging

    variant = (value or "").strip().lower()
    if not variant:
        return "brief_debate"
    if variant not in GRAPH_VARIANTS:
        logging.getLogger(__name__).warning(
            "Unknown graph_variant %r; defaulting to brief_debate",
            value,
        )
        return "brief_debate"
    return variant


class GraphSetup:
    """Handles the setup and configuration of the agent graph."""

    def __init__(
        self,
        quick_thinking_llm: Any,
        deep_thinking_llm: Any,
        tool_nodes: dict[str, ToolNode],
        conditional_logic: ConditionalLogic,
    ):
        """Initialize with required components."""
        self.quick_thinking_llm = quick_thinking_llm
        self.deep_thinking_llm = deep_thinking_llm
        self.tool_nodes = tool_nodes
        self.conditional_logic = conditional_logic

    def setup_graph(
        self,
        selected_analysts=("market", "social", "news", "fundamentals"),
        graph_variant: str | None = None,
    ):
        """Set up and compile the agent workflow graph.

        Args:
            selected_analysts: List of analyst types to include.
            graph_variant: Topology mode — ``legacy`` | ``brief_debate`` |
                ``full`` | ``slim``. Default ``None`` normalizes to
                ``brief_debate`` (free-reliability path).
        """
        variant = normalize_graph_variant(graph_variant)
        plan = build_analyst_execution_plan(selected_analysts)

        analyst_factories = {
            "market": lambda: create_market_analyst(self.quick_thinking_llm),
            "social": lambda: create_sentiment_analyst(self.quick_thinking_llm),
            "news": lambda: create_news_analyst(self.quick_thinking_llm),
            "fundamentals": lambda: create_fundamentals_analyst(self.quick_thinking_llm),
        }

        research_manager_node = create_research_manager(self.deep_thinking_llm)
        trader_node = create_trader(self.quick_thinking_llm)
        portfolio_manager_node = create_portfolio_manager(self.deep_thinking_llm)

        workflow = StateGraph(AgentState)

        # Analyst nodes
        for spec in plan.specs:
            workflow.add_node(spec.agent_node, analyst_factories[spec.key]())
            workflow.add_node(spec.clear_node, create_msg_delete())
            workflow.add_node(spec.tool_node, self.tool_nodes[spec.key])

        use_briefing = variant in ("brief_debate", "full", "slim")
        use_debate = variant in ("legacy", "brief_debate", "full")
        use_risk = variant in ("legacy", "brief_debate", "full")

        if use_briefing:
            workflow.add_node("Briefing", create_briefing_node())

        if use_debate:
            workflow.add_node("Bull Researcher", create_bull_researcher(self.quick_thinking_llm))
            workflow.add_node("Bear Researcher", create_bear_researcher(self.quick_thinking_llm))

        workflow.add_node("Research Manager", research_manager_node)
        workflow.add_node("Trader", trader_node)

        if use_risk:
            workflow.add_node("Aggressive Analyst", create_aggressive_debator(self.quick_thinking_llm))
            workflow.add_node("Neutral Analyst", create_neutral_debator(self.quick_thinking_llm))
            workflow.add_node("Conservative Analyst", create_conservative_debator(self.quick_thinking_llm))

        workflow.add_node("Portfolio Manager", portfolio_manager_node)

        # Start with the first analyst
        workflow.add_edge(START, plan.specs[0].agent_node)

        # Connect analysts in sequence
        for i, spec in enumerate(plan.specs):
            current_analyst = spec.agent_node
            current_tools = spec.tool_node
            current_clear = spec.clear_node

            workflow.add_conditional_edges(
                current_analyst,
                getattr(self.conditional_logic, f"should_continue_{spec.key}"),
                [current_tools, current_clear],
            )
            workflow.add_edge(current_tools, current_analyst)

            if i < len(plan.specs) - 1:
                workflow.add_edge(current_clear, plan.specs[i + 1].agent_node)
            else:
                # After last analyst: briefing and/or debate entry
                if use_briefing:
                    workflow.add_edge(current_clear, "Briefing")
                    if use_debate:
                        workflow.add_edge("Briefing", "Bull Researcher")
                    else:
                        # slim: briefing → research manager
                        workflow.add_edge("Briefing", "Research Manager")
                else:
                    # legacy: straight into bull/bear debate
                    workflow.add_edge(current_clear, "Bull Researcher")

        if use_debate:
            for debate_node in ("Bull Researcher", "Bear Researcher"):
                workflow.add_conditional_edges(
                    debate_node,
                    self.conditional_logic.should_continue_debate,
                    DEBATE_PATH_MAP,
                )

        workflow.add_edge("Research Manager", "Trader")

        if use_risk:
            workflow.add_edge("Trader", "Aggressive Analyst")
            for risk_node in ("Aggressive Analyst", "Conservative Analyst", "Neutral Analyst"):
                workflow.add_conditional_edges(
                    risk_node,
                    self.conditional_logic.should_continue_risk_analysis,
                    RISK_ANALYSIS_PATH_MAP,
                )
        else:
            # slim: trader goes straight to portfolio manager
            workflow.add_edge("Trader", "Portfolio Manager")

        workflow.add_edge("Portfolio Manager", END)

        return workflow
