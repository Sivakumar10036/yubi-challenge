"""Initial Phase 2 foundation tables: roles, users, conversations, conversation_turns.

Revision ID: 20261204_0001
Revises:
Create Date: 2026-12-04 21:40:00+00:00
"""

from datetime import datetime, timezone
from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa

from app.db.base import JSONBVariant, UTCDateTime

revision: str = "20261204_0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEFAULT_ROLES = [
    {
        "id": uuid.UUID("11111111-1111-1111-1111-111111111101"),
        "name": "admin",
        "description": "Platform administrator with user, policy, ingestion, and review access.",
        "created_at": datetime(2026, 12, 4, 0, 0, 0, tzinfo=timezone.utc),
    },
    {
        "id": uuid.UUID("11111111-1111-1111-1111-111111111102"),
        "name": "auditor",
        "description": "Compliance auditor who can ingest conversations and inspect findings/analytics.",
        "created_at": datetime(2026, 12, 4, 0, 0, 0, tzinfo=timezone.utc),
    },
    {
        "id": uuid.UUID("11111111-1111-1111-1111-111111111103"),
        "name": "reviewer",
        "description": "Human reviewer who inspects escalated findings and records verification decisions.",
        "created_at": datetime(2026, 12, 4, 0, 0, 0, tzinfo=timezone.utc),
    },
]


def upgrade() -> None:
    roles_table = op.create_table(
        "roles",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_roles")),
        sa.UniqueConstraint("name", name=op.f("uq_roles_name")),
    )
    op.create_index(op.f("ix_roles_name"), "roles", ["name"], unique=True)

    op.bulk_insert(roles_table, DEFAULT_ROLES)

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("role_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["roles.id"],
            name=op.f("fk_users_role_id_roles"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=True)
    op.create_index(op.f("ix_users_role_id"), "users", ["role_id"], unique=False)

    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("external_conversation_id", sa.String(length=128), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("source_system", sa.String(length=64), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("raw_payload", JSONBVariant, nullable=False),
        sa.Column("metadata_json", JSONBVariant, nullable=False),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("received_at", UTCDateTime(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_conversations_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
        sa.UniqueConstraint(
            "external_conversation_id",
            name=op.f("uq_conversations_external_conversation_id"),
        ),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_conversations_idempotency_key")),
    )
    op.create_index(
        op.f("ix_conversations_created_by"), "conversations", ["created_by"], unique=False
    )
    op.create_index(
        op.f("ix_conversations_external_conversation_id"),
        "conversations",
        ["external_conversation_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_conversations_fingerprint"), "conversations", ["fingerprint"], unique=False
    )
    op.create_index(
        op.f("ix_conversations_idempotency_key"),
        "conversations",
        ["idempotency_key"],
        unique=True,
    )
    op.create_index(
        op.f("ix_conversations_received_at"), "conversations", ["received_at"], unique=False
    )
    op.create_index(op.f("ix_conversations_status"), "conversations", ["status"], unique=False)
    op.create_index(
        "ix_conversations_status_received_at",
        "conversations",
        ["status", "received_at"],
        unique=False,
    )

    op.create_table(
        "conversation_turns",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("turn_number", sa.Integer(), nullable=False),
        sa.Column("speaker", sa.String(length=32), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("timestamp", UTCDateTime(), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "speaker IN ('customer', 'agent', 'system')",
            name=op.f("ck_conversation_turns_speaker_valid"),
        ),
        sa.CheckConstraint(
            "turn_number >= 1",
            name=op.f("ck_conversation_turns_turn_number_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_conversation_turns_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversation_turns")),
        sa.UniqueConstraint(
            "conversation_id",
            "turn_number",
            name="uq_conversation_turns_conv_turn_num",
        ),
        sa.UniqueConstraint(
            "id",
            "conversation_id",
            name="uq_conversation_turns_id_conv",
        ),
    )
    op.create_index(
        "ix_conversation_turns_conv_turn",
        "conversation_turns",
        ["conversation_id", "turn_number"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_conversation_turns_conv_turn", table_name="conversation_turns")
    op.drop_table("conversation_turns")

    op.drop_index("ix_conversations_status_received_at", table_name="conversations")
    op.drop_index(op.f("ix_conversations_status"), table_name="conversations")
    op.drop_index(op.f("ix_conversations_received_at"), table_name="conversations")
    op.drop_index(op.f("ix_conversations_idempotency_key"), table_name="conversations")
    op.drop_index(op.f("ix_conversations_fingerprint"), table_name="conversations")
    op.drop_index(op.f("ix_conversations_external_conversation_id"), table_name="conversations")
    op.drop_index(op.f("ix_conversations_created_by"), table_name="conversations")
    op.drop_table("conversations")

    op.drop_index(op.f("ix_users_role_id"), table_name="users")
    op.drop_index(op.f("ix_users_email"), table_name="users")
    op.drop_table("users")

    op.drop_index(op.f("ix_roles_name"), table_name="roles")
    op.drop_table("roles")
