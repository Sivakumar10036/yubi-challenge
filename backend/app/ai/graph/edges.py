"""Conditional edge routing functions for the LangGraph analysis workflow."""

from app.ai.graph.state import AnalysisWorkflowState


def route_after_input_validation(state: AnalysisWorkflowState) -> str:
    """Abort cleanly if input validation flagged an error."""
    if state.get("validation_error"):
        return "finalize_results"
    return "preprocess_conversation"


def route_after_ai_decision(state: AnalysisWorkflowState) -> str:
    """Conditional edge avoiding unnecessary LLM invocations."""
    if state.get("should_run_ai"):
        return "semantic_analysis"
    return "persist_results"


def route_after_semantic_analysis(state: AnalysisWorkflowState) -> str:
    """Proceed to output validation only if LLM returned structured output; otherwise fallback to persistence."""
    if state.get("raw_llm_output") is not None:
        return "output_validation"
    return "persist_results"
