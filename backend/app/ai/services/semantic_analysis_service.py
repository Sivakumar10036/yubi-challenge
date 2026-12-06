"""Application service executing the LangGraph analysis workflow and querying analysis runs."""

from uuid import UUID

from langchain_core.language_models.chat_models import BaseChatModel
from sqlalchemy.orm import Session

from app.ai.config import AIConfig, get_ai_config
from app.ai.graph.workflow import build_analysis_workflow
from app.core.exceptions import ResourceNotFoundError
from app.models.analysis_run import AnalysisRun
from app.models.finding import DetectionMethod
from app.repositories.analysis_run_repository import AnalysisRunRepository
from app.repositories.conversation_repository import ConversationRepository
from app.rules.engine import DeterministicRuleEngine
from app.schemas.analysis import AnalysisRunSummaryResponse
from app.schemas.finding import FindingRead


def _build_analysis_response(
    *,
    run: AnalysisRun,
    external_conversation_id: str,
    idempotent_replay: bool,
    ai_decision_reason: str | None = None,
) -> AnalysisRunSummaryResponse:
    ordered_findings = sorted(
        run.findings,
        key=lambda f: (f.detection_method, str(f.policy_id), f.rule_id, str(f.id)),
    )
    det_findings = [
        FindingRead.from_orm_finding(f)
        for f in ordered_findings
        if f.detection_method == DetectionMethod.DETERMINISTIC.value
    ]
    ai_findings = [
        FindingRead.from_orm_finding(f)
        for f in ordered_findings
        if f.detection_method == DetectionMethod.AI_SEMANTIC.value
    ]
    return AnalysisRunSummaryResponse(
        analysis_run_id=run.id,
        conversation_id=run.conversation_id,
        external_conversation_id=external_conversation_id,
        status=run.status,
        analysis_method=run.analysis_method,
        ai_status=run.ai_status,
        engine_version=run.engine_version,
        model_name=run.model_name,
        prompt_version=run.prompt_version,
        run_fingerprint=run.run_fingerprint,
        idempotent_replay=idempotent_replay,
        rules_evaluated_count=run.rules_evaluated_count,
        findings_count=run.findings_count,
        deterministic_findings_count=len(det_findings),
        ai_findings_count=len(ai_findings),
        deterministic_latency_ms=run.deterministic_latency_ms,
        ai_latency_ms=run.ai_latency_ms,
        ai_summary=run.ai_summary,
        ai_error_details=run.ai_error_details,
        ai_decision_reason=ai_decision_reason,
        policy_snapshot=list(run.policy_snapshot_json or []),
        started_at=run.started_at,
        completed_at=run.completed_at,
        deterministic_findings=det_findings,
        ai_findings=ai_findings,
    )


class SemanticAnalysisService:
    """Service layer entry point for LangGraph hybrid analysis and run queries."""

    def __init__(
        self,
        db: Session,
        *,
        ai_config: AIConfig | None = None,
        chat_model: BaseChatModel | None = None,
        deterministic_engine: DeterministicRuleEngine | None = None,
    ) -> None:
        self.db = db
        self.ai_config = ai_config or get_ai_config()
        self.chat_model = chat_model
        self.deterministic_engine = deterministic_engine or DeterministicRuleEngine()
        self.runs = AnalysisRunRepository(db)
        self.conversations = ConversationRepository(db)

    def analyze_conversation(
        self,
        conversation_id: UUID,
        *,
        policy_ids: list[UUID] | None = None,
        enable_ai: bool = True,
        actor_user_id: UUID | None = None,
        idempotency_key: str | None = None,
    ) -> AnalysisRunSummaryResponse:
        cleaned_key = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None
        compiled_graph = build_analysis_workflow(
            db=self.db,
            ai_config=self.ai_config,
            chat_model=self.chat_model,
            deterministic_engine=self.deterministic_engine,
        )
        result_state = compiled_graph.invoke(
            {
                "conversation_id": conversation_id,
                "policy_ids": policy_ids,
                "enable_ai": enable_ai,
                "actor_user_id": actor_user_id,
                "idempotency_key": cleaned_key,
            }
        )
        final = result_state["final_response"]
        return _build_analysis_response(
            run=final["run"],
            external_conversation_id=final["external_conversation_id"],
            idempotent_replay=final["idempotent_replay"],
            ai_decision_reason=final.get("ai_decision_reason"),
        )

    def get_analysis_run(self, analysis_run_id: UUID) -> AnalysisRunSummaryResponse:
        run = self.runs.get_by_id_with_findings(analysis_run_id)
        if run is None:
            raise ResourceNotFoundError(
                f"Analysis run '{analysis_run_id}' was not found.",
                code="ANALYSIS_RUN_NOT_FOUND",
            )
        conv = self.conversations.get_by_id(run.conversation_id)
        ext_id = conv.external_conversation_id if conv is not None else ""
        return _build_analysis_response(
            run=run,
            external_conversation_id=ext_id,
            idempotent_replay=False,
        )
