"""governance schema

Revision ID: 008_governance_schema
Revises: 007_incidents_schema
Create Date: 2026-08-09

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "008_governance_schema"
down_revision: Union[str, None] = "007_incidents_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    op.create_table(
        "governance_approval_requests",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("incident_id", sa.String(length=64), nullable=False, server_default="INC-9041"),
        sa.Column("remediation_plan_id", sa.String(length=64), nullable=False, server_default="rem-plan-9041"),
        sa.Column("action_title", sa.String(length=255), nullable=False),
        sa.Column("risk_level", sa.String(length=32), nullable=False, server_default="HIGH"),
        sa.Column("sign_off_level", sa.String(length=32), nullable=False, server_default="SRE_MANAGER"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="PENDING_APPROVAL"),
        sa.Column("reviewer", sa.String(length=128), nullable=True),
        sa.Column("justification", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_gov_app_req_incident_id", "governance_approval_requests", ["incident_id"])
    op.create_index("ix_gov_app_req_status", "governance_approval_requests", ["status"])

    op.create_table(
        "governance_audit_logs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("event_type", sa.String(length=64), nullable=False, server_default="POLICY_EVALUATION"),
        sa.Column("incident_id", sa.String(length=64), nullable=True),
        sa.Column("actor", sa.String(length=128), nullable=False, server_default="RootGuard Policy Engine"),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("hmac_signature", sa.String(length=128), nullable=False, server_default="a8f5f167f44f4964e6c998dee827110c"),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_gov_audit_log_event_type", "governance_audit_logs", ["event_type"])
    op.create_index("ix_gov_audit_log_incident_id", "governance_audit_logs", ["incident_id"])


def downgrade():
    op.drop_index("ix_gov_audit_log_incident_id", table_name="governance_audit_logs")
    op.drop_index("ix_gov_audit_log_event_type", table_name="governance_audit_logs")
    op.drop_table("governance_audit_logs")

    op.drop_index("ix_gov_app_req_status", table_name="governance_approval_requests")
    op.drop_index("ix_gov_app_req_incident_id", table_name="governance_approval_requests")
    op.drop_table("governance_approval_requests")
