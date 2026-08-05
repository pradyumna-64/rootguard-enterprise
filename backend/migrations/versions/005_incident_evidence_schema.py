"""incident evidence schema

Revision ID: 005_incident_evidence_schema
Revises: 004_sync_business_flow_services
Create Date: 2026-08-05

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "005_incident_evidence_schema"
down_revision: Union[str, None] = "004_sync_business_flow_services"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    op.create_table(
        "incident_evidence",
        sa.Column("evidence_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("incident_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("evidence_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("parent_evidence_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("incident_evidence.evidence_id"), nullable=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("environment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("business_flow_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("service_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("evidence_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("integrity_hash", sa.String(length=64), nullable=False),
        sa.Column("telemetry_events", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("trace_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("log_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("metrics_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("service_health_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("impact_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("business_risk_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("topology_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("related_services", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("related_business_capabilities", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("collection_status", sa.String(length=30), nullable=False, server_default="COMPLETE"),
        sa.Column("provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_index("idx_evidence_incident_id", "incident_evidence", ["incident_id"])
    op.create_index("idx_evidence_service_id", "incident_evidence", ["service_id"])
    op.create_index("idx_evidence_flow_id", "incident_evidence", ["business_flow_id"])
    op.create_index("idx_evidence_org_id", "incident_evidence", ["organization_id"])
    op.create_index("idx_evidence_created_at", "incident_evidence", [sa.text("created_at DESC")])
    op.create_index("idx_evidence_integrity", "incident_evidence", ["integrity_hash"])


def downgrade():
    op.drop_index("idx_evidence_integrity", table_name="incident_evidence")
    op.drop_index("idx_evidence_created_at", table_name="incident_evidence")
    op.drop_index("idx_evidence_org_id", table_name="incident_evidence")
    op.drop_index("idx_evidence_flow_id", table_name="incident_evidence")
    op.drop_index("idx_evidence_service_id", table_name="incident_evidence")
    op.drop_index("idx_evidence_incident_id", table_name="incident_evidence")
    op.drop_table("incident_evidence")
