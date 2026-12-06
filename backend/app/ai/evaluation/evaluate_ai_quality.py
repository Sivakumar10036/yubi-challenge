"""Reproducible evaluation script measuring deterministic vs AI semantic metrics."""

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import time
from typing import Any

from alembic import command
from alembic.config import Config
from langchain_core.language_models.chat_models import BaseChatModel
from sqlalchemy.orm import sessionmaker

from app.ai.config import AIConfig
from app.ai.llm_provider import LLMInvalidOutputError, LLMProviderError, LLMTimeoutError
from app.ai.services.semantic_analysis_service import SemanticAnalysisService
from app.core.config import get_settings
from app.db.session import create_db_engine
from app.models.conversation import Conversation, ConversationStatus
from app.models.conversation_turn import ConversationTurn
from app.models.finding import DetectionMethod
from app.services.conversation_service import compute_conversation_fingerprint
from app.schemas.conversation import ConversationCreateRequest


@dataclass
class ClassificationMetrics:
    total_cases: int
    true_positives: int
    false_positives: int
    true_negatives: int
    false_negatives: int
    precision: float
    recall: float
    f1_score: float
    false_positive_rate: float
    false_negative_rate: float


def compute_metrics(labels: list[bool], preds: list[bool]) -> ClassificationMetrics:
    tp = sum(1 for y, p in zip(labels, preds) if y and p)
    fp = sum(1 for y, p in zip(labels, preds) if not y and p)
    tn = sum(1 for y, p in zip(labels, preds) if not y and not p)
    fn = sum(1 for y, p in zip(labels, preds) if y and not p)

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0
    fnr = fn / (fn + tp) if (fn + tp) > 0 else 0.0

    return ClassificationMetrics(
        total_cases=len(labels),
        true_positives=tp,
        false_positives=fp,
        true_negatives=tn,
        false_negatives=fn,
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1_score=round(f1, 4),
        false_positive_rate=round(fpr, 4),
        false_negative_rate=round(fnr, 4),
    )


def run_evaluation(
    *,
    dataset_path: Path,
    chat_model: BaseChatModel | None = None,
    ai_config: AIConfig | None = None,
) -> dict[str, Any]:
    """Execute evaluation dataset against isolated Alembic DB and measure real metrics."""
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    cases = dataset["cases"]

    backend_dir = Path(__file__).resolve().parents[3]
    temp_db = backend_dir / "eval_tmp.db"
    if temp_db.exists():
        temp_db.unlink()

    db_url = f"sqlite:///{temp_db.as_posix()}"
    os.environ["APP_ENV"] = "test"
    os.environ["JWT_SECRET_KEY"] = "eval-only-secret-key-minimum-32-chars-123456"
    os.environ["DATABASE_URL"] = db_url
    get_settings.cache_clear()

    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(alembic_cfg, "head")

    engine = create_db_engine(db_url)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)

    cfg = ai_config or AIConfig(
        provider="custom_injected" if chat_model is not None else get_settings().LLM_PROVIDER,
        model_name=getattr(chat_model, "model_name", None) or get_settings().LLM_MODEL,
        api_key=get_settings().LLM_API_KEY,
        base_url=get_settings().LLM_BASE_URL,
        temperature=0.0,
        timeout_seconds=20.0,
        max_retries=1,
        min_confidence_threshold=0.70,
        prompt_version=get_settings().AI_PROMPT_VERSION,
    )

    labels: list[bool] = []
    det_preds: list[bool] = []
    ai_preds: list[bool] = []
    hybrid_preds: list[bool] = []
    ai_latencies: list[int] = []
    invalid_outputs = 0
    provider_failures = 0

    session = SessionLocal()
    try:
        service = SemanticAnalysisService(session, ai_config=cfg, chat_model=chat_model)

        for case in cases:
            req = ConversationCreateRequest(
                external_conversation_id=case["id"],
                metadata=case.get("metadata", {}),
                turns=case["turns"],
            )
            conv = Conversation(
                external_conversation_id=case["id"],
                source_system="eval_dataset",
                fingerprint=compute_conversation_fingerprint(req),
                status=ConversationStatus.RECEIVED_UNSCHEDULED.value,
                raw_payload=case,
                metadata_json=case.get("metadata", {}),
            )
            for t in case["turns"]:
                conv.turns.append(
                    ConversationTurn(
                        turn_number=t["turn_number"],
                        speaker=t["speaker"],
                        text=t["text"],
                    )
                )
            session.add(conv)
            session.commit()
            session.refresh(conv)

            res = service.analyze_conversation(conv.id, enable_ai=True)
            labels.append(bool(case["expected_violation"]))

            has_det = res.deterministic_findings_count > 0
            has_ai = res.ai_findings_count > 0
            det_preds.append(has_det)
            ai_preds.append(has_ai)
            hybrid_preds.append(has_det or has_ai)

            if res.ai_status in ("completed", "failed"):
                ai_latencies.append(res.ai_latency_ms)
            if res.ai_error_details and "LLM_INVALID_OUTPUT" in res.ai_error_details:
                invalid_outputs += 1
            if res.ai_status in ("failed", "unavailable"):
                provider_failures += 1

        total = len(cases)
        return {
            "dataset_version": dataset["dataset_version"],
            "seed": dataset["seed"],
            "dataset_size": total,
            "model_name": cfg.model_name,
            "provider": cfg.provider,
            "prompt_version": cfg.prompt_version,
            "deterministic_metrics": asdict(compute_metrics(labels, det_preds)),
            "ai_semantic_only_metrics": asdict(compute_metrics(labels, ai_preds)),
            "hybrid_combined_metrics": asdict(compute_metrics(labels, hybrid_preds)),
            "invalid_structured_output_rate": round(invalid_outputs / total, 4) if total else 0.0,
            "provider_failure_rate": round(provider_failures / total, 4) if total else 0.0,
            "avg_ai_latency_ms": round(sum(ai_latencies) / len(ai_latencies), 2) if ai_latencies else 0.0,
        }
    finally:
        session.close()
        engine.dispose()
        if temp_db.exists():
            temp_db.unlink()
        get_settings.cache_clear()


if __name__ == "__main__":
    root_dataset = Path(__file__).resolve().parents[4] / "datasets" / "ai_eval_dataset_v1.json"
    summary = run_evaluation(dataset_path=root_dataset)
    print(json.dumps(summary, indent=2))
