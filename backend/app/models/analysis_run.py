"""AnalysisRun ORM model tracking deterministic evaluation executions."""

import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from sqlalchemy import ForeignKey, Index, Integer, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONBVariant, UTCDateTime


class AnalysisRunStatus(StrEnum):
    """Execution lifecycle for an evaluation run."""

    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class AnalysisMethod(StrEnum):
    """Overall evaluation mode for an analysis run."""

    DETERMINISTIC = "deterministic"
    HYBRID = "hybrid"


class AIExecutionStatus(StrEnum):
    """Execution status of the AI semantic analysis stage."""

    NOT_REQUESTED = "not_requested"
    SKIPPED = "skipped"
    COMPLETED = "completed"
    FAILED = "failed"
    UNAVAILABLE = "unavailable"


class AnalysisRun(Base):
    """Persisted record of a conversation evaluation run and exact policy snapshot."""

    __tablename__ = "analysis_runs"
    __table_args__ = (
        Index(
            "uq_analysis_runs_conv_active_fp",
            "conversation_id",
            "run_fingerprint",
            unique=True,
            postgresql_where=text("status IN ('running', 'completed')"),
            sqlite_where=text("status IN ('running', 'completed')"),
        ),
        Index("ix_analysis_runs_conv_started", "conversation_id", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    run_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    analysis_method: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=AnalysisMethod.DETERMINISTIC.value,
    )
    ai_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=AIExecutionStatus.NOT_REQUESTED.value,
        index=True,
    )
    engine_version: Mapped[str] = mapped_column(String(32), nullable=False)
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    policy_snapshot_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONBVariant, nullable=False)
    rules_evaluated_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    findings_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    deterministic_latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ai_latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_error_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    triggered_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    started_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    findings: Mapped[list["Finding"]] = relationship(  # noqa: F821
        back_populates="analysis_run",
        cascade="all, delete-orphan",
    )
