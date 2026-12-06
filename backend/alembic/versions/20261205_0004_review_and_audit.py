"""Phase 5 tables and extensions: review_actions, audit_events, and finding review columns.

Revision ID: 20261205_0004
Revises: 20261204_0003
Create Date: 2026-12-05 11:35:00+00:00
"""

from datetime import datetime, timezone
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.base import JSONBVariant, UTCDateTime

revision: str = "20261205_0004"
down_revision: Union[str, Sequence[str], None] = "20261204_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MIGRATION_TS = datetime(2026, 12, 5, 0, 0, 0, tzinfo=timezone.utc)


def upgrade() -> None:
    dialect = op.get_bind().dialect.name

    if dialect == "sqlite":
        # Add columns cleanly; check constraint on findings is recreated via batch_alter_table
        with op.batch_alter_table("findings") as batch_op:
            batch_op.drop_constraint("finding_status_valid", type_="check")
            batch_op.create_check_constraint(
                "finding_status_valid",
                "status IN ('detected', 'suspected', 'review_required', 'under_review', 'verified', 'false_positive', 'dismissed')",
            )
            batch_op.add_column(sa.Column("assigned_reviewer_id", sa.Uuid(as_uuid=True), nullable=True))
            batch_op.add_column(sa.Column("assigned_at", UTCDateTime(), nullable=True))
            batch_op.add_column(sa.Column("review_started_at", UTCDateTime(), nullable=True))
            batch_op.add_column(sa.Column("review_completed_at", UTCDateTime(), nullable=True))
            batch_op.add_column(sa.Column("version_lock", sa.Integer(), nullable=False, server_default="1"))
            batch_op.add_column(
                sa.Column(
                    "updated_at",
                    UTCDateTime(),
                    nullable=False,
                    server_default=sa.text(f"'{MIGRATION_TS.isoformat()}'"),
                )
            )
    else:
        op.drop_constraint(op.f("ck_findings_finding_status_valid"), "findings", type_="check")
        op.create_check_constraint(
            op.f("ck_findings_finding_status_valid"),
            "findings",
            "status IN ('detected', 'suspected', 'review_required', 'under_review', 'verified', 'false_positive', 'dismissed')",
        )
        op.add_column("findings", sa.Column("assigned_reviewer_id", sa.Uuid(as_uuid=True), nullable=True))
        op.add_column("findings", sa.Column("assigned_at", UTCDateTime(), nullable=True))
        op.add_column("findings", sa.Column("review_started_at", UTCDateTime(), nullable=True))
        op.add_column("findings", sa.Column("review_completed_at", UTCDateTime(), nullable=True))
        op.add_column(
            "findings",
            sa.Column("version_lock", sa.Integer(), nullable=False, server_default="1"),
        )
        op.add_column(
            "findings",
            sa.Column(
                "updated_at",
                UTCDateTime(),
                nullable=False,
                server_default=sa.text(f"'{MIGRATION_TS.isoformat()}'"),
            ),
        )
        op.create_foreign_key(
            op.f("fk_findings_assigned_reviewer_id_users"),
            "findings",
            "users",
            ["assigned_reviewer_id"],
            ["id"],
            ondelete="SET NULL",
        )

    op.create_index(
        op.f("ix_findings_assigned_reviewer_id"),
        "findings",
        ["assigned_reviewer_id"],
        unique=False,
    )
    op.create_index("ix_findings_created_at", "findings", ["created_at"], unique=False)
    op.create_index("ix_findings_detection_method", "findings", ["detection_method"], unique=False)

    op.create_table(
        "review_actions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("finding_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("reviewer_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=False),
        sa.Column("new_status", sa.String(length=32), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["finding_id"],
            ["findings.id"],
            name=op.f("fk_review_actions_finding_id_findings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["users.id"],
            name=op.f("fk_review_actions_reviewer_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_actions")),
    )
    op.create_index(op.f("ix_review_actions_created_at"), "review_actions", ["created_at"], unique=False)
    op.create_index(op.f("ix_review_actions_finding_id"), "review_actions", ["finding_id"], unique=False)
    op.create_index("ix_review_actions_finding_created", "review_actions", ["finding_id", "created_at"], unique=False)
    op.create_index(op.f("ix_review_actions_reviewer_id"), "review_actions", ["reviewer_id"], unique=False)
    op.create_index("ix_review_actions_reviewer_created", "review_actions", ["reviewer_id", "created_at"], unique=False)

    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("actor_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("actor_role", sa.String(length=32), nullable=True),
        sa.Column("previous_state", JSONBVariant, nullable=True),
        sa.Column("new_state", JSONBVariant, nullable=True),
        sa.Column("action_details", JSONBVariant, nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("previous_hash", sa.String(length=64), nullable=False),
        sa.Column("event_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
            name=op.f("fk_audit_events_actor_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_events")),
        sa.UniqueConstraint("event_hash", name=op.f("uq_audit_events_event_hash")),
        sa.UniqueConstraint("sequence_number", name=op.f("uq_audit_events_sequence_number")),
    )
    op.create_index(op.f("ix_audit_events_actor_id"), "audit_events", ["actor_id"], unique=False)
    op.create_index("ix_audit_events_entity", "audit_events", ["entity_type", "entity_id", "sequence_number"], unique=False)
    op.create_index(op.f("ix_audit_events_entity_id"), "audit_events", ["entity_id"], unique=False)
    op.create_index(op.f("ix_audit_events_entity_type"), "audit_events", ["entity_type"], unique=False)
    op.create_index(op.f("ix_audit_events_event_type"), "audit_events", ["event_type"], unique=False)
    op.create_index(op.f("ix_audit_events_request_id"), "audit_events", ["request_id"], unique=False)
    op.create_index(op.f("ix_audit_events_sequence_number"), "audit_events", ["sequence_number"], unique=True)
    op.create_index("ix_audit_events_timestamp", "audit_events", ["created_at"], unique=False)

    # Database-level append-only triggers
    if dialect == "postgresql":
        op.execute(
            sa.text(
                """
                CREATE OR REPLACE FUNCTION prevent_audit_event_mutation()
                RETURNS TRIGGER AS $$
                BEGIN
                    RAISE EXCEPTION 'audit_events table is append-only';
                END;
                $$ LANGUAGE plpgsql;
                """
            )
        )
        op.execute(
            sa.text(
                """
                CREATE TRIGGER trg_audit_events_immutable
                BEFORE UPDATE OR DELETE ON audit_events
                FOR EACH ROW
                EXECUTE FUNCTION prevent_audit_event_mutation();
                """
            )
        )
    elif dialect == "sqlite":
        op.execute(
            sa.text(
                """
                CREATE TRIGGER trg_audit_events_no_update
                BEFORE UPDATE ON audit_events
                BEGIN
                    SELECT RAISE(ABORT, 'audit_events table is append-only');
                END;
                """
            )
        )
        op.execute(
            sa.text(
                """
                CREATE TRIGGER trg_audit_events_no_delete
                BEFORE DELETE ON audit_events
                BEGIN
                    SELECT RAISE(ABORT, 'audit_events table is append-only');
                END;
                """
            )
        )


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "postgresql":
        op.execute(sa.text("DROP TRIGGER IF EXISTS trg_audit_events_immutable ON audit_events"))
        op.execute(sa.text("DROP FUNCTION IF EXISTS prevent_audit_event_mutation()"))
    elif dialect == "sqlite":
        op.execute(sa.text("DROP TRIGGER IF EXISTS trg_audit_events_no_update"))
        op.execute(sa.text("DROP TRIGGER IF EXISTS trg_audit_events_no_delete"))

    op.drop_index("ix_audit_events_timestamp", table_name="audit_events")
    op.drop_index(op.f("ix_audit_events_sequence_number"), table_name="audit_events")
    op.drop_index(op.f("ix_audit_events_request_id"), table_name="audit_events")
    op.drop_index(op.f("ix_audit_events_event_type"), table_name="audit_events")
    op.drop_index(op.f("ix_audit_events_entity_type"), table_name="audit_events")
    op.drop_index(op.f("ix_audit_events_entity_id"), table_name="audit_events")
    op.drop_index("ix_audit_events_entity", table_name="audit_events")
    op.drop_index(op.f("ix_audit_events_actor_id"), table_name="audit_events")
    op.drop_table("audit_events")

    op.drop_index("ix_review_actions_reviewer_created", table_name="review_actions")
    op.drop_index(op.f("ix_review_actions_reviewer_id"), table_name="review_actions")
    op.drop_index("ix_review_actions_finding_created", table_name="review_actions")
    op.drop_index(op.f("ix_review_actions_finding_id"), table_name="review_actions")
    op.drop_index(op.f("ix_review_actions_created_at"), table_name="review_actions")
    op.drop_table("review_actions")

    op.drop_index("ix_findings_detection_method", table_name="findings")
    op.drop_index("ix_findings_created_at", table_name="findings")
    op.drop_index(op.f("ix_findings_assigned_reviewer_id"), table_name="findings")

    if dialect == "sqlite":
        with op.batch_alter_table("findings") as batch_op:
            batch_op.drop_column("updated_at")
            batch_op.drop_column("version_lock")
            batch_op.drop_column("review_completed_at")
            batch_op.drop_column("review_started_at")
            batch_op.drop_column("assigned_at")
            batch_op.drop_column("assigned_reviewer_id")
            batch_op.drop_constraint("finding_status_valid", type_="check")
            batch_op.create_check_constraint(
                "finding_status_valid",
                "status IN ('detected', 'suspected', 'review_required', 'verified', 'false_positive')",
            )
    else:
        op.drop_constraint(op.f("fk_findings_assigned_reviewer_id_users"), "findings", type_="foreignkey")
        op.drop_column("findings", "updated_at")
        op.drop_column("findings", "version_lock")
        op.drop_column("findings", "review_completed_at")
        op.drop_column("findings", "review_started_at")
        op.drop_column("findings", "assigned_at")
        op.drop_column("findings", "assigned_reviewer_id")
        op.drop_constraint(op.f("ck_findings_finding_status_valid"), "findings", type_="check")
        op.create_check_constraint(
            op.f("ck_findings_finding_status_valid"),
            "findings",
            "status IN ('detected', 'suspected', 'review_required', 'verified', 'false_positive')",
        )
