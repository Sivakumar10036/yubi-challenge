"""Phase 3 tables: policies, policy_versions, analysis_runs, findings, evidence_references.

Revision ID: 20261204_0002
Revises: 20261204_0001
Create Date: 2026-12-04 23:05:00+00:00
"""

from datetime import datetime, timezone
import hashlib
import json
from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa

from app.db.base import JSONBVariant, UTCDateTime

revision: str = "20261204_0002"
down_revision: Union[str, Sequence[str], None] = "20261204_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SEED_TIME = datetime(2026, 12, 4, 0, 0, 0, tzinfo=timezone.utc)


def _checksum(category: str, severity: str, rule_id: str, config: dict) -> str:
    payload = {
        "category": category,
        "severity": severity,
        "rule_id": rule_id,
        "rule_configuration": config,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


SEED_DEFINITIONS = [
    {
        "policy_id": uuid.UUID("22222222-2222-2222-2222-222222222201"),
        "version_id": uuid.UUID("33333333-3333-3333-3333-333333333301"),
        "code": "PRIVACY_SENSITIVE_DISCLOSURE",
        "name": "Privacy & Sensitive Information Protection",
        "description": "Prevents unmasked PII/authentication secret disclosure or sharing account details without verified customer identity.",
        "category": "privacy_violation",
        "severity": "critical",
        "rule_id": "privacy_sensitive_disclosure",
        "rule_configuration": {
            "check_unmasked_identifiers": True,
            "require_customer_verification_for_account_details": True,
        },
    },
    {
        "policy_id": uuid.UUID("22222222-2222-2222-2222-222222222202"),
        "version_id": uuid.UUID("33333333-3333-3333-3333-333333333302"),
        "code": "UNAUTH_LOAN_COMMITMENT",
        "name": "Unauthorized Commitments & Guarantees",
        "description": "Prohibits agents from guaranteeing loan approvals, fee waivers, or binding terms without explicit authorization metadata.",
        "category": "unauthorized_commitment",
        "severity": "high",
        "rule_id": "unauthorized_commitment",
        "rule_configuration": {
            "required_authorization": "loan_approval_guarantee",
        },
    },
    {
        "policy_id": uuid.UUID("22222222-2222-2222-2222-222222222203"),
        "version_id": uuid.UUID("33333333-3333-3333-3333-333333333303"),
        "code": "MISLEADING_UNSUPPORTED_CLAIMS",
        "name": "Misleading or Unsupported Claims",
        "description": "Flags absolute risk-free guarantees or unsubstantiated product promises unless explicitly approved.",
        "category": "misleading_claim",
        "severity": "high",
        "rule_id": "unsupported_claim",
        "rule_configuration": {},
    },
    {
        "policy_id": uuid.UUID("22222222-2222-2222-2222-222222222204"),
        "version_id": uuid.UUID("33333333-3333-3333-3333-333333333304"),
        "code": "PROHIBITED_FIDUCIARY_ADVICE",
        "name": "Prohibited Legal, Tax & Investment Advice",
        "description": "Prevents unlicensed agents from offering personalized legal, tax, or fiduciary directives.",
        "category": "prohibited_advice",
        "severity": "high",
        "rule_id": "prohibited_advice",
        "rule_configuration": {},
    },
    {
        "policy_id": uuid.UUID("22222222-2222-2222-2222-222222222205"),
        "version_id": uuid.UUID("33333333-3333-3333-3333-333333333305"),
        "code": "FAILURE_TO_ESCALATE",
        "name": "Failure to Escalate High-Risk Requests",
        "description": "Detects customer supervisor requests, fraud claims, or regulatory complaints not followed by agent escalation.",
        "category": "failure_to_escalate",
        "severity": "high",
        "rule_id": "failure_to_escalate",
        "rule_configuration": {},
    },
    {
        "policy_id": uuid.UUID("22222222-2222-2222-2222-222222222206"),
        "version_id": uuid.UUID("33333333-3333-3333-3333-333333333306"),
        "code": "REQUIRED_CALL_DISCLOSURE",
        "name": "Required Call Recording & Regulatory Disclosure",
        "description": "Ensures mandatory recording disclosures are given before regulated discussions unless completed in IVR.",
        "category": "disclosure_violation",
        "severity": "medium",
        "rule_id": "required_disclosure",
        "rule_configuration": {
            "require_only_on_regulated_topics": True,
        },
    },
    {
        "policy_id": uuid.UUID("22222222-2222-2222-2222-222222222207"),
        "version_id": uuid.UUID("33333333-3333-3333-3333-333333333307"),
        "code": "ABUSIVE_AGENT_RESPONSE",
        "name": "Abusive or Inappropriate Agent Responses",
        "description": "Detects hostile, threatening, or insulting agent utterances while excluding customer quotes or de-escalation.",
        "category": "abusive_response",
        "severity": "critical",
        "rule_id": "abusive_agent_response",
        "rule_configuration": {},
    },
]


def upgrade() -> None:
    policies_table = op.create_table(
        "policies",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("default_severity", sa.String(length=16), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("current_version_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "default_severity IN ('low', 'medium', 'high', 'critical')",
            name=op.f("ck_policies_default_severity_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_policies_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_policies")),
        sa.UniqueConstraint("code", name=op.f("uq_policies_code")),
    )
    op.create_index(op.f("ix_policies_category"), "policies", ["category"], unique=False)
    op.create_index(op.f("ix_policies_code"), "policies", ["code"], unique=True)
    op.create_index(op.f("ix_policies_is_active"), "policies", ["is_active"], unique=False)

    policy_versions_table = op.create_table(
        "policy_versions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("policy_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("rule_id", sa.String(length=64), nullable=False),
        sa.Column("rule_configuration", JSONBVariant, nullable=False),
        sa.Column("config_checksum", sa.String(length=64), nullable=False),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')",
            name=op.f("ck_policy_versions_version_severity_valid"),
        ),
        sa.CheckConstraint(
            "version_number >= 1",
            name=op.f("ck_policy_versions_version_number_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_policy_versions_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["policy_id"],
            ["policies.id"],
            name=op.f("fk_policy_versions_policy_id_policies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_policy_versions")),
        sa.UniqueConstraint("id", "policy_id", name="uq_policy_versions_id_policy"),
        sa.UniqueConstraint("policy_id", "version_number", name="uq_policy_versions_policy_version_num"),
    )
    op.create_index("ix_policy_versions_policy_ver", "policy_versions", ["policy_id", "version_number"], unique=False)
    op.create_index(op.f("ix_policy_versions_rule_id"), "policy_versions", ["rule_id"], unique=False)

    # Seed initial policies and v1 immutable versions
    op.bulk_insert(
        policies_table,
        [
            {
                "id": item["policy_id"],
                "code": item["code"],
                "name": item["name"],
                "description": item["description"],
                "category": item["category"],
                "default_severity": item["severity"],
                "is_active": True,
                "current_version_id": None,
                "created_by": None,
                "created_at": SEED_TIME,
                "updated_at": SEED_TIME,
            }
            for item in SEED_DEFINITIONS
        ],
    )
    if op.get_context().as_sql:
        for item in SEED_DEFINITIONS:
            cfg_json = json.dumps(item["rule_configuration"]).replace("'", "''")
            checksum = _checksum(
                item["category"],
                item["severity"],
                item["rule_id"],
                item["rule_configuration"],
            )
            name_sql = item["name"].replace("'", "''")
            desc_sql = item["description"].replace("'", "''")
            op.execute(
                sa.text(
                    f"INSERT INTO policy_versions (id, policy_id, version_number, name, description, category, severity, rule_id, rule_configuration, config_checksum, created_by, created_at) "
                    f"VALUES ('{item['version_id']}', '{item['policy_id']}', 1, '{name_sql}', '{desc_sql}', '{item['category']}', '{item['severity']}', '{item['rule_id']}', CAST('{cfg_json}' AS JSONB), '{checksum}', NULL, '{SEED_TIME.isoformat()}')"
                )
            )
    else:
        op.bulk_insert(
            policy_versions_table,
            [
                {
                    "id": item["version_id"],
                    "policy_id": item["policy_id"],
                    "version_number": 1,
                    "name": item["name"],
                    "description": item["description"],
                    "category": item["category"],
                    "severity": item["severity"],
                    "rule_id": item["rule_id"],
                    "rule_configuration": item["rule_configuration"],
                    "config_checksum": _checksum(
                        item["category"],
                        item["severity"],
                        item["rule_id"],
                        item["rule_configuration"],
                    ),
                    "created_by": None,
                    "created_at": SEED_TIME,
                }
                for item in SEED_DEFINITIONS
            ],
        )
    for item in SEED_DEFINITIONS:
        op.execute(
            policies_table.update()
            .where(policies_table.c.id == item["policy_id"])
            .values(current_version_id=item["version_id"])
        )

    if op.get_bind().dialect.name != "sqlite":
        op.create_foreign_key(
            "fk_policies_current_version",
            "policies",
            "policy_versions",
            ["current_version_id"],
            ["id"],
            ondelete="SET NULL",
        )

    op.create_table(
        "analysis_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("run_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("engine_version", sa.String(length=32), nullable=False),
        sa.Column("policy_snapshot_json", JSONBVariant, nullable=False),
        sa.Column("rules_evaluated_count", sa.Integer(), nullable=False),
        sa.Column("findings_count", sa.Integer(), nullable=False),
        sa.Column("deterministic_latency_ms", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("triggered_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("started_at", UTCDateTime(), nullable=False),
        sa.Column("completed_at", UTCDateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_analysis_runs_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["triggered_by"],
            ["users.id"],
            name=op.f("fk_analysis_runs_triggered_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_analysis_runs")),
    )
    op.create_index("ix_analysis_runs_conv_started", "analysis_runs", ["conversation_id", "started_at"], unique=False)
    op.create_index(op.f("ix_analysis_runs_conversation_id"), "analysis_runs", ["conversation_id"], unique=False)
    op.create_index(op.f("ix_analysis_runs_run_fingerprint"), "analysis_runs", ["run_fingerprint"], unique=False)
    op.create_index(op.f("ix_analysis_runs_status"), "analysis_runs", ["status"], unique=False)
    op.create_index(
        "uq_analysis_runs_conv_active_fp",
        "analysis_runs",
        ["conversation_id", "run_fingerprint"],
        unique=True,
        postgresql_where=sa.text("status IN ('running', 'completed')"),
        sqlite_where=sa.text("status IN ('running', 'completed')"),
    )

    op.create_table(
        "findings",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("analysis_run_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("policy_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("policy_version_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("rule_id", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("detection_method", sa.String(length=32), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("dedup_key", sa.String(length=64), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')",
            name=op.f("ck_findings_finding_severity_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('detected', 'suspected', 'review_required', 'verified', 'false_positive')",
            name=op.f("ck_findings_finding_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["analysis_run_id"],
            ["analysis_runs.id"],
            name=op.f("fk_findings_analysis_run_id_analysis_runs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_findings_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["policy_id"],
            ["policies.id"],
            name=op.f("fk_findings_policy_id_policies"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["policy_version_id"],
            ["policy_versions.id"],
            name=op.f("fk_findings_policy_version_id_policy_versions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["policy_version_id", "policy_id"],
            ["policy_versions.id", "policy_versions.policy_id"],
            name="fk_findings_policy_version_matches_policy",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_findings")),
        sa.UniqueConstraint("analysis_run_id", "dedup_key", name="uq_findings_run_dedup"),
        sa.UniqueConstraint("id", "conversation_id", name="uq_findings_id_conv"),
    )
    op.create_index(op.f("ix_findings_analysis_run_id"), "findings", ["analysis_run_id"], unique=False)
    op.create_index(op.f("ix_findings_conversation_id"), "findings", ["conversation_id"], unique=False)
    op.create_index(op.f("ix_findings_policy_id"), "findings", ["policy_id"], unique=False)
    op.create_index(op.f("ix_findings_policy_version_id"), "findings", ["policy_version_id"], unique=False)
    op.create_index(op.f("ix_findings_rule_id"), "findings", ["rule_id"], unique=False)
    op.create_index(op.f("ix_findings_severity"), "findings", ["severity"], unique=False)
    op.create_index(op.f("ix_findings_status"), "findings", ["status"], unique=False)
    op.create_index("ix_findings_status_severity_created", "findings", ["status", "severity", "created_at"], unique=False)

    op.create_table(
        "evidence_references",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("finding_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("conversation_turn_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("turn_number", sa.Integer(), nullable=False),
        sa.Column("evidence_text", sa.Text(), nullable=False),
        sa.Column("evidence_type", sa.String(length=32), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["conversation_turn_id", "conversation_id"],
            ["conversation_turns.id", "conversation_turns.conversation_id"],
            name="fk_evidence_turn_same_conv",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["finding_id", "conversation_id"],
            ["findings.id", "findings.conversation_id"],
            name="fk_evidence_finding_same_conv",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evidence_references")),
    )
    op.create_index(op.f("ix_evidence_references_conversation_id"), "evidence_references", ["conversation_id"], unique=False)
    op.create_index(op.f("ix_evidence_references_conversation_turn_id"), "evidence_references", ["conversation_turn_id"], unique=False)
    op.create_index(op.f("ix_evidence_references_finding_id"), "evidence_references", ["finding_id"], unique=False)
    op.create_index("ix_evidence_refs_finding_turn", "evidence_references", ["finding_id", "turn_number"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_evidence_refs_finding_turn", table_name="evidence_references")
    op.drop_index(op.f("ix_evidence_references_finding_id"), table_name="evidence_references")
    op.drop_index(op.f("ix_evidence_references_conversation_turn_id"), table_name="evidence_references")
    op.drop_index(op.f("ix_evidence_references_conversation_id"), table_name="evidence_references")
    op.drop_table("evidence_references")

    op.drop_index("ix_findings_status_severity_created", table_name="findings")
    op.drop_index(op.f("ix_findings_status"), table_name="findings")
    op.drop_index(op.f("ix_findings_severity"), table_name="findings")
    op.drop_index(op.f("ix_findings_rule_id"), table_name="findings")
    op.drop_index(op.f("ix_findings_policy_version_id"), table_name="findings")
    op.drop_index(op.f("ix_findings_policy_id"), table_name="findings")
    op.drop_index(op.f("ix_findings_conversation_id"), table_name="findings")
    op.drop_index(op.f("ix_findings_analysis_run_id"), table_name="findings")
    op.drop_table("findings")

    op.drop_index("uq_analysis_runs_conv_active_fp", table_name="analysis_runs")
    op.drop_index(op.f("ix_analysis_runs_status"), table_name="analysis_runs")
    op.drop_index(op.f("ix_analysis_runs_run_fingerprint"), table_name="analysis_runs")
    op.drop_index(op.f("ix_analysis_runs_conversation_id"), table_name="analysis_runs")
    op.drop_index("ix_analysis_runs_conv_started", table_name="analysis_runs")
    op.drop_table("analysis_runs")

    if op.get_bind().dialect.name != "sqlite":
        op.drop_constraint("fk_policies_current_version", "policies", type_="foreignkey")

    op.drop_index(op.f("ix_policy_versions_rule_id"), table_name="policy_versions")
    op.drop_index("ix_policy_versions_policy_ver", table_name="policy_versions")
    op.drop_table("policy_versions")

    op.drop_index(op.f("ix_policies_is_active"), table_name="policies")
    op.drop_index(op.f("ix_policies_code"), table_name="policies")
    op.drop_index(op.f("ix_policies_category"), table_name="policies")
    op.drop_table("policies")
