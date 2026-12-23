"""Alembic Migration 009: Add telemetry_jobs table for asynchronous closed-loop processing.

Revision ID: 009_telemetry_jobs
Revises: 008_governance_schema
Create Date: 2026-08-09 14:45:00.000000
"""

import alembic.op as op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "009_telemetry_jobs"
down_revision = "008_governance_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "telemetry_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "event_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("telemetry_events.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="QUEUED"),
        sa.Column("stage", sa.String(length=50), nullable=False, server_default="HEALTH_CHECK"),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_retries", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("incident_id", sa.String(length=255), nullable=True),
        sa.Column("rca_session_id", sa.String(length=255), nullable=True),
        sa.Column("remediation_plan_id", sa.String(length=255), nullable=True),
        sa.Column("governance_request_id", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_telemetry_jobs_organization_id",
        "telemetry_jobs",
        ["organization_id"],
    )
    op.create_index(
        "ix_telemetry_jobs_status",
        "telemetry_jobs",
        ["status"],
    )


def downgrade() -> None:
    op.drop_index("ix_telemetry_jobs_status", table_name="telemetry_jobs")
    op.drop_index("ix_telemetry_jobs_organization_id", table_name="telemetry_jobs")
    op.drop_table("telemetry_jobs")
