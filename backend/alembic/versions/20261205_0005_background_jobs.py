"""Phase 6 table: background_job_records for Celery task coordination and recovery.

Revision ID: 20261205_0005
Revises: 20261205_0004
Create Date: 2026-12-05 11:50:00+00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.base import JSONBVariant, UTCDateTime

revision: str = "20261205_0005"
down_revision: Union[str, Sequence[str], None] = "20261205_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "background_job_records",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("celery_task_id", sa.String(length=128), nullable=True),
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("analysis_run_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("job_type", sa.String(length=32), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("enable_ai", sa.Boolean(), nullable=False),
        sa.Column("policy_ids_json", JSONBVariant, nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("next_retry_at", UTCDateTime(), nullable=True),
        sa.Column("triggered_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("enqueued_at", UTCDateTime(), nullable=False),
        sa.Column("started_at", UTCDateTime(), nullable=True),
        sa.Column("completed_at", UTCDateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["analysis_run_id"],
            ["analysis_runs.id"],
            name=op.f("fk_background_job_records_analysis_run_id_analysis_runs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_background_job_records_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["triggered_by"],
            ["users.id"],
            name=op.f("fk_background_job_records_triggered_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_background_job_records")),
        sa.UniqueConstraint("celery_task_id", name=op.f("uq_background_job_records_celery_task_id")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_background_job_records_idempotency_key")),
    )
    op.create_index(op.f("ix_background_job_records_analysis_run_id"), "background_job_records", ["analysis_run_id"], unique=False)
    op.create_index(op.f("ix_background_job_records_celery_task_id"), "background_job_records", ["celery_task_id"], unique=True)
    op.create_index(op.f("ix_background_job_records_conversation_id"), "background_job_records", ["conversation_id"], unique=False)
    op.create_index(op.f("ix_background_job_records_enqueued_at"), "background_job_records", ["enqueued_at"], unique=False)
    op.create_index(op.f("ix_background_job_records_idempotency_key"), "background_job_records", ["idempotency_key"], unique=True)
    op.create_index(op.f("ix_background_job_records_status"), "background_job_records", ["status"], unique=False)
    op.create_index("ix_bg_jobs_conv_enqueued", "background_job_records", ["conversation_id", "enqueued_at"], unique=False)
    op.create_index("ix_bg_jobs_status_enqueued", "background_job_records", ["status", "enqueued_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_bg_jobs_status_enqueued", table_name="background_job_records")
    op.drop_index("ix_bg_jobs_conv_enqueued", table_name="background_job_records")
    op.drop_index(op.f("ix_background_job_records_status"), table_name="background_job_records")
    op.drop_index(op.f("ix_background_job_records_idempotency_key"), table_name="background_job_records")
    op.drop_index(op.f("ix_background_job_records_enqueued_at"), table_name="background_job_records")
    op.drop_index(op.f("ix_background_job_records_conversation_id"), table_name="background_job_records")
    op.drop_index(op.f("ix_background_job_records_celery_task_id"), table_name="background_job_records")
    op.drop_index(op.f("ix_background_job_records_analysis_run_id"), table_name="background_job_records")
    op.drop_table("background_job_records")
