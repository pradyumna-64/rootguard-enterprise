"""unified intelligence correlation and composite reliability snapshots schema

Revision ID: 015_unified_intelligence_correlation
Revises: 014_enterprise_slo_management
Create Date: 2026-08-10

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "015_unified_intelligence_correlation"
down_revision: Union[str, None] = "014_enterprise_slo_management"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    # 1. reliability_score_snapshots
    op.create_table(
        "reliability_score_snapshots",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("organization_id", sa.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("composite_score", sa.Float(), nullable=False),
        sa.Column("healthy_slo_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("at_risk_slo_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("breaching_slo_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("exhausted_slo_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("active_incident_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pending_governance_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("active_guardrail_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 2. cross_domain_correlations
    op.create_table(
        "cross_domain_correlations",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("organization_id", sa.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("slo_id", sa.String(length=64), sa.ForeignKey("slo_definitions.id", ondelete="CASCADE"), nullable=True, index=True),
        sa.Column("incident_id", sa.String(length=64), sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=True, index=True),
        sa.Column("guardrail_id", sa.String(length=64), sa.ForeignKey("preventive_guardrails.id", ondelete="CASCADE"), nullable=True, index=True),
        sa.Column("correlation_type", sa.String(length=64), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "slo_id", "incident_id", "guardrail_id", "correlation_type", name="uq_cdc_org_slo_inc_gr"),
    )


def downgrade():
    op.drop_table("cross_domain_correlations")
    op.drop_table("reliability_score_snapshots")
