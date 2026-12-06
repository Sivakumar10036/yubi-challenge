"""Compiled LangGraph StateGraph orchestrating hybrid compliance analysis."""

from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.ai.config import AIConfig
from app.ai.graph.edges import (
    route_after_ai_decision,
    route_after_input_validation,
    route_after_semantic_analysis,
)
from app.ai.graph.nodes import WorkflowNodes
from app.ai.graph.state import AnalysisWorkflowState
from app.rules.engine import DeterministicRuleEngine


def build_analysis_workflow(
    *,
    db: Session,
    ai_config: AIConfig,
    chat_model: BaseChatModel | None = None,
    deterministic_engine: DeterministicRuleEngine | None = None,
):
    """Compile the 10-node LangGraph StateGraph for conversation analysis."""
    nodes = WorkflowNodes(
        db=db,
        ai_config=ai_config,
        chat_model=chat_model,
        deterministic_engine=deterministic_engine,
    )

    graph = StateGraph(AnalysisWorkflowState)
    graph.add_node("input_validation", nodes.input_validation)
    graph.add_node("preprocess_conversation", nodes.preprocess_conversation)
    graph.add_node("load_policies", nodes.load_policies)
    graph.add_node("deterministic_evaluation", nodes.deterministic_evaluation)
    graph.add_node("ai_decision", nodes.ai_decision)
    graph.add_node("semantic_analysis", nodes.semantic_analysis)
    graph.add_node("output_validation", nodes.output_validation)
    graph.add_node("evidence_verification", nodes.evidence_verification)
    graph.add_node("persist_results", nodes.persist_results)
    graph.add_node("finalize_results", nodes.finalize_results)

    graph.add_edge(START, "input_validation")
    graph.add_conditional_edges(
        "input_validation",
        route_after_input_validation,
        {
            "preprocess_conversation": "preprocess_conversation",
            "finalize_results": "finalize_results",
        },
    )
    graph.add_edge("preprocess_conversation", "load_policies")
    graph.add_edge("load_policies", "deterministic_evaluation")
    graph.add_edge("deterministic_evaluation", "ai_decision")
    graph.add_conditional_edges(
        "ai_decision",
        route_after_ai_decision,
        {
            "semantic_analysis": "semantic_analysis",
            "persist_results": "persist_results",
        },
    )
    graph.add_conditional_edges(
        "semantic_analysis",
        route_after_semantic_analysis,
        {
            "output_validation": "output_validation",
            "persist_results": "persist_results",
        },
    )
    graph.add_edge("output_validation", "evidence_verification")
    graph.add_edge("evidence_verification", "persist_results")
    graph.add_edge("persist_results", "finalize_results")
    graph.add_edge("finalize_results", END)

    return graph.compile()
