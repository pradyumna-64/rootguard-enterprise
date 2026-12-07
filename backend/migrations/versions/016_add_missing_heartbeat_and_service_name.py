"""add missing heartbeat and service name

Revision ID: 016_add_missing_heartbeat_and_service_name
Revises: 015_unified_intelligence_correlation
Create Date: 2026-11-09

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "016_add_missing_heartbeat_and_service_name"
down_revision: Union[str, None] = "015_unified_intelligence_correlation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add last_heartbeat to telemetry_jobs with server_default=now() and index
    op.add_column(
        "telemetry_jobs",
        sa.Column(
            "last_heartbeat",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "ix_telemetry_jobs_last_heartbeat",
        "telemetry_jobs",
        ["last_heartbeat"],
    )

    # 2. Add service_name to governance_approval_requests (nullable)
    op.add_column(
        "governance_approval_requests",
        sa.Column(
            "service_name",
            sa.String(length=128),
            nullable=True,
        ),
    )


def downgrade() -> None:
    # 1. Revert governance_approval_requests.service_name
    op.drop_column("governance_approval_requests", "service_name")

    # 2. Revert telemetry_jobs.last_heartbeat and its index
    op.drop_index("ix_telemetry_jobs_last_heartbeat", table_name="telemetry_jobs")
    op.drop_column("telemetry_jobs", "last_heartbeat")

