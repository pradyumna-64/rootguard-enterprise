"""enterprise slo management and error budget policy engine schema

Revision ID: 014_enterprise_slo_management
Revises: 013_preventive_guardrails_and_post_mortems
Create Date: 2026-08-10

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "014_enterprise_slo_management"
down_revision: Union[str, None] = "013_preventive_guardrails_and_post_mortems"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    # 1. slo_definitions
    op.create_table(
        "slo_definitions",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("organization_id", sa.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("service_id", sa.String(length=64), nullable=True, index=True),
        sa.Column("business_flow_id", sa.String(length=64), nullable=True, index=True),
        sa.Column("slo_name", sa.String(length=128), nullable=False),
        sa.Column("slo_type", sa.String(length=32), nullable=False),
        sa.Column("target_percentage", sa.Float(), nullable=False),
        sa.Column("threshold_value", sa.Float(), nullable=True),
        sa.Column("comparison_operator", sa.String(length=16), nullable=False, server_default="<="),
        sa.Column("evaluation_window_minutes", sa.Integer(), nullable=False, server_default="43200"),
        sa.Column("minimum_sample_count", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="ACTIVE"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "slo_name", name="uq_slo_org_name"),
    )

    # 2. error_budget_evaluations
    op.create_table(
        "error_budget_evaluations",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("organization_id", sa.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("slo_id", sa.String(length=64), sa.ForeignKey("slo_definitions.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("total_events_measured", sa.Integer(), nullable=False),
        sa.Column("bad_events_measured", sa.Integer(), nullable=False),
        sa.Column("allowed_failure_rate", sa.Float(), nullable=False),
        sa.Column("observed_failure_rate", sa.Float(), nullable=False),
        sa.Column("remaining_budget_percentage", sa.Float(), nullable=False),
        sa.Column("burn_rate_short_window", sa.Float(), nullable=False),
        sa.Column("burn_rate_long_window", sa.Float(), nullable=False),
        sa.Column("effective_burn_rate", sa.Float(), nullable=False),
        sa.Column("previous_budget_status", sa.String(length=32), nullable=True),
        sa.Column("budget_status", sa.String(length=32), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 3. reliability_policies
    op.create_table(
        "reliability_policies",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("organization_id", sa.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("slo_id", sa.String(length=64), sa.ForeignKey("slo_definitions.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("policy_name", sa.String(length=128), nullable=False),
        sa.Column("trigger_budget_status", sa.String(length=32), nullable=False),
        sa.Column("action_type", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="PROPOSED"),
        sa.Column("reviewer", sa.String(length=128), nullable=True),
        sa.Column("justification", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("reliability_policies")
    op.drop_table("error_budget_evaluations")
    op.drop_table("slo_definitions")
