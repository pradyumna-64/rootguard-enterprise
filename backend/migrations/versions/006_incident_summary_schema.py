"""incident summary schema

Revision ID: 006_incident_summary_schema
Revises: 005_incident_evidence_schema
Create Date: 2026-08-05

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "006_incident_summary_schema"
down_revision: Union[str, None] = "005_incident_evidence_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    op.create_table(
        "incident_summaries",
        sa.Column("summary_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("incident_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("evidence_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("incident_evidence.evidence_id", ondelete="CASCADE"), nullable=False),
        sa.Column("summary_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("template_version", sa.String(length=20), nullable=False, server_default="1.0"),
        sa.Column("executive_summary", sa.Text(), nullable=False),
        sa.Column("technical_summary", sa.Text(), nullable=False),
        sa.Column("timeline_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("primary_service", sa.String(length=255), nullable=False),
        sa.Column("affected_services", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("affected_business_capabilities", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("health_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("impact_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("business_risk_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("topology_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("metrics_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("logs_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("traces_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("severity_summary", sa.String(length=50), nullable=False),
        sa.Column("escalation_summary", sa.String(length=50), nullable=False),
        sa.Column("integrity_verified", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("evidence_integrity_hash", sa.String(length=64), nullable=False),
        sa.Column("hash_verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verified_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("summary_status", sa.String(length=30), nullable=False, server_default="GENERATED"),
        sa.Column("summary_quality", sa.String(length=30), nullable=False, server_default="COMPLETE"),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_index("idx_summaries_incident_id", "incident_summaries", ["incident_id"])
    op.create_index("idx_summaries_evidence_id", "incident_summaries", ["evidence_id"])
    op.create_index("idx_summaries_primary_service", "incident_summaries", ["primary_service"])


def downgrade():
    op.drop_index("idx_summaries_primary_service", table_name="incident_summaries")
    op.drop_index("idx_summaries_evidence_id", table_name="incident_summaries")
    op.drop_index("idx_summaries_incident_id", table_name="incident_summaries")
    op.drop_table("incident_summaries")
