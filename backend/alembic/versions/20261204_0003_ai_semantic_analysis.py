"""Phase 4 schema extensions for AI semantic analysis tracking on analysis_runs and findings.

Revision ID: 20261204_0003
Revises: 20261204_0002
Create Date: 2026-12-04 23:20:00+00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261204_0003"
down_revision: Union[str, Sequence[str], None] = "20261204_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "analysis_runs",
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "analysis_runs",
        sa.Column(
            "analysis_method",
            sa.String(length=32),
            nullable=False,
            server_default="deterministic",
        ),
    )
    op.add_column(
        "analysis_runs",
        sa.Column(
            "ai_status",
            sa.String(length=32),
            nullable=False,
            server_default="not_requested",
        ),
    )
    op.add_column(
        "analysis_runs",
        sa.Column("model_name", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "analysis_runs",
        sa.Column("prompt_version", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "analysis_runs",
        sa.Column("ai_latency_ms", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "analysis_runs",
        sa.Column("ai_summary", sa.Text(), nullable=True),
    )
    op.add_column(
        "analysis_runs",
        sa.Column("ai_error_details", sa.Text(), nullable=True),
    )
    op.create_index(
        op.f("ix_analysis_runs_ai_status"),
        "analysis_runs",
        ["ai_status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_analysis_runs_idempotency_key"),
        "analysis_runs",
        ["idempotency_key"],
        unique=True,
    )

    op.add_column(
        "findings",
        sa.Column("uncertainty_reason", sa.Text(), nullable=True),
    )
    op.add_column(
        "findings",
        sa.Column("recommended_review_action", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "findings",
        sa.Column("prompt_version", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "findings",
        sa.Column("model_name", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "findings",
        sa.Column(
            "reconciled_with_deterministic",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    with op.batch_alter_table("findings") as batch_op:
        batch_op.drop_column("reconciled_with_deterministic")
        batch_op.drop_column("model_name")
        batch_op.drop_column("prompt_version")
        batch_op.drop_column("recommended_review_action")
        batch_op.drop_column("uncertainty_reason")

    op.drop_index(op.f("ix_analysis_runs_idempotency_key"), table_name="analysis_runs")
    op.drop_index(op.f("ix_analysis_runs_ai_status"), table_name="analysis_runs")
    with op.batch_alter_table("analysis_runs") as batch_op:
        batch_op.drop_column("ai_error_details")
        batch_op.drop_column("ai_summary")
        batch_op.drop_column("ai_latency_ms")
        batch_op.drop_column("prompt_version")
        batch_op.drop_column("model_name")
        batch_op.drop_column("ai_status")
        batch_op.drop_column("analysis_method")
        batch_op.drop_column("idempotency_key")
