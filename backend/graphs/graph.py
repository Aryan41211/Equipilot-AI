from __future__ import annotations

import uuid
from typing import Literal

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph

from backend.graphs.nodes import (
    merge_results_node,
    parallel_tools_node,
    research_node,
    router_node,
    synthesis_node,
)
from backend.graphs.state import GraphState, _get_timestamp


def route_after_router(state: GraphState) -> Literal["market_data_tool", "news_tool", "__end__"]:
    """Determine the next node after the router based on detected intent and failure state."""
    if state.get("status") == "failed":
        return "__end__"

    intent = state.get("detected_intent", "full_research")
    if intent in ("fundamentals", "full_research"):
        return "market_data_tool"
    return "news_tool"


def route_after_market_data(state: GraphState) -> Literal["merge_results", "news_tool", "__end__"]:
    """Determine the next node after market data fetch."""
    if state.get("status") == "failed":
        return "__end__"

    intent = state.get("detected_intent", "full_research")
    if intent == "fundamentals":
        return "merge_results"
    return "news_tool"


def route_after_news(state: GraphState) -> Literal["sentiment_tool", "merge_results", "__end__"]:
    """Determine the next node after news fetch."""
    if state.get("status") == "failed":
        return "__end__"

    intent = state.get("detected_intent", "full_research")
    if intent in ("news", "sentiment", "full_research"):
        return "sentiment_tool"
    return "merge_results"


def route_after_sentiment(state: GraphState) -> Literal["merge_results", "__end__"]:
    """Determine the next node after sentiment analysis."""
    if state.get("status") == "failed":
        return "__end__"
    return "merge_results"


def create_first_graph(checkpointer=None):
    """
    Create the dynamically routed LangGraph workflow.

    Phase 4:
      START -> router -> parallel_tools -> synthesis -> research -> END

    `parallel_tools_node` runs:
      - market_data + news concurrently
      - sentiment after news (depends on news articles)

    `synthesis_node` runs the LLM-backed SynthesisAgent to generate a
    grounded research report with citations and risk factors. If the LLM
    provider is unavailable, it falls back to a placeholder report and the
    workflow continues without failure.

    Args:
        checkpointer: Optional LangGraph checkpointer for state persistence
            and resume/replay. Defaults to MemorySaver for production
            reproducibility. Pass checkpointer=False to disable (e.g. in
            tests that use non-serializable mock objects).
    """
    workflow = StateGraph(GraphState)

    workflow.add_node("router", router_node)
    workflow.add_node("parallel_tools", parallel_tools_node)
    workflow.add_node("synthesis", synthesis_node)
    workflow.add_node("research", research_node)

    # Legacy tool nodes are executed inside parallel_tools_node; they are not
    # part of the optimized routed graph path, so they must not be registered
    # as standalone nodes to avoid unreachable-node compile failures.
    workflow.add_node("merge_results", merge_results_node)

    workflow.set_entry_point("router")

    workflow.add_conditional_edges(
        "router",
        lambda state: "__end__" if state.get("status") == "failed" else "parallel_tools",
        {
            "parallel_tools": "parallel_tools",
            "__end__": END,
        },
    )

    workflow.add_edge("parallel_tools", "synthesis")
    workflow.add_edge("synthesis", "research")
    workflow.add_edge("research", "merge_results")
    workflow.add_edge("merge_results", END)

    return workflow.compile(
        checkpointer=checkpointer if checkpointer is not None else MemorySaver()
    )


def create_initial_state(user_query: str) -> GraphState:
    """
    Create the initial GraphState for the first graph.
    """
    return GraphState(
        user_query=user_query,
        ticker=None,
        request_id=str(uuid.uuid4()),
        started_at=_get_timestamp(),
        completed_at=None,
        execution_duration_ms=None,
        detected_intent="full_research",
        selected_tools=[],
        skipped_tools=[],
        completed_tools=[],
        failed_tools=[],
        market_data={},
        news={},
        sentiment={},
        report="",
        errors=[],
        execution_metadata={},
        status="pending",
        executed_nodes=[],
    )
