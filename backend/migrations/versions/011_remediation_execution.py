"""remediation execution records

Revision ID: 011_remediation_execution
Revises: 010_tenant_isolation_hardening
Create Date: 2026-08-10

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "011_remediation_execution"
down_revision: Union[str, None] = "010_tenant_isolation_hardening"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    op.create_table(
        "remediation_execution_records",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("incident_id", sa.String(length=64), nullable=False),
        sa.Column("remediation_plan_id", sa.String(length=64), nullable=False),
        sa.Column("governance_request_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="PENDING"),
        sa.Column("current_step", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_steps", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("step_details", sa.JSON(), nullable=True),
        sa.Column("execution_logs", sa.Text(), nullable=True),
        sa.Column("health_verification_status", sa.String(length=32), nullable=True),
        sa.Column("health_score_post", sa.Float(), nullable=True),
        sa.Column("verification_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_heartbeat", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_retries", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_rem_exec_org_id", ondelete="CASCADE"),
    )

    op.create_index("ix_rem_exec_organization_id", "remediation_execution_records", ["organization_id"])
    op.create_index("ix_rem_exec_incident_id", "remediation_execution_records", ["incident_id"])
    op.create_index("ix_rem_exec_remediation_plan_id", "remediation_execution_records", ["remediation_plan_id"])
    op.create_index("ix_rem_exec_governance_request_id", "remediation_execution_records", ["governance_request_id"])
    op.create_index("ix_rem_exec_status", "remediation_execution_records", ["status"])


def downgrade():
    op.drop_index("ix_rem_exec_status", table_name="remediation_execution_records")
    op.drop_index("ix_rem_exec_governance_request_id", table_name="remediation_execution_records")
    op.drop_index("ix_rem_exec_remediation_plan_id", table_name="remediation_execution_records")
    op.drop_index("ix_rem_exec_incident_id", table_name="remediation_execution_records")
    op.drop_index("ix_rem_exec_organization_id", table_name="remediation_execution_records")
    op.drop_table("remediation_execution_records")
