"""LangGraph StateGraph builder for the RAG conversation workflow.

Compiles a 6-node graph with conditional routing on the decide_mode edge.
"""

from __future__ import annotations

import logging

from langgraph.graph import END, StateGraph

from app.graph.nodes import (
    compose_answer,
    decide_mode,
    finalize_response,
    load_conversation_context,
    persist_turn,
    retrieve_context,
)
from app.graph.state import RAGState

logger = logging.getLogger(__name__)


def build_graph() -> StateGraph:
    """Build and compile the RAG conversation StateGraph.

    Node flow:
        1. load_conversation_context
        2. decide_mode (conditional)
           ├── RAG path: retrieve_context → compose_answer
           └── Chat-only path: compose_answer
        3. compose_answer
        4. persist_turn
        5. finalize_response → END
    """
    workflow = StateGraph(RAGState)

    # Add nodes
    workflow.add_node("load_conversation_context", load_conversation_context)
    workflow.add_node("retrieve_context", retrieve_context)
    workflow.add_node("compose_answer", compose_answer)
    workflow.add_node("persist_turn", persist_turn)
    workflow.add_node("finalize_response", finalize_response)

    # Entry point
    workflow.set_entry_point("load_conversation_context")

    # Conditional edge after load → decide_mode
    workflow.add_conditional_edges(
        "load_conversation_context",
        decide_mode,
        {
            "retrieve_context": "retrieve_context",
            "compose_answer": "compose_answer",
        },
    )

    # After retrieve → compose
    workflow.add_edge("retrieve_context", "compose_answer")

    # After compose → persist
    workflow.add_edge("compose_answer", "persist_turn")

    # After persist → finalize
    workflow.add_edge("persist_turn", "finalize_response")

    # After finalize → END
    workflow.add_edge("finalize_response", END)

    return workflow.compile()


# Singleton instance — compiled once at import time
graph = build_graph()
