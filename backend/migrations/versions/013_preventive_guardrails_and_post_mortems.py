"""preventive guardrails and post mortem reports schema

Revision ID: 013_preventive_guardrails_and_post_mortems
Revises: 012_audit_hash_chain
Create Date: 2026-08-10

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "013_preventive_guardrails_and_post_mortems"
down_revision: Union[str, None] = "012_audit_hash_chain"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    # 1. post_mortem_reports
    op.create_table(
        "post_mortem_reports",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("organization_id", sa.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("incident_id", sa.String(length=64), sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, unique=True, index=True),
        sa.Column("mttd_seconds", sa.Float(), nullable=False),
        sa.Column("mttr_seconds", sa.Float(), nullable=False),
        sa.Column("mttv_seconds", sa.Float(), nullable=False),
        sa.Column("remediation_duration_seconds", sa.Float(), nullable=False),
        sa.Column("governance_latency_seconds", sa.Float(), nullable=False),
        sa.Column("executive_summary", sa.Text(), nullable=False),
        sa.Column("root_cause_retrospective", sa.Text(), nullable=False),
        sa.Column("timeline_json", sa.JSON(), nullable=False),
        sa.Column("report_integrity_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 2. preventive_guardrails
    op.create_table(
        "preventive_guardrails",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("organization_id", sa.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("source_incident_id", sa.String(length=64), sa.ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("service_id", sa.String(length=64), nullable=True, index=True),
        sa.Column("business_flow_id", sa.String(length=64), nullable=True, index=True),
        sa.Column("rule_signature", sa.String(length=64), nullable=False, index=True),
        sa.Column("guardrail_name", sa.String(length=128), nullable=False),
        sa.Column("metric_name", sa.String(length=128), nullable=False),
        sa.Column("comparison_operator", sa.String(length=16), nullable=False),
        sa.Column("threshold_value", sa.Float(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("expected_prevention_benefit", sa.Text(), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=False),
        sa.Column("risk_level", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="PROPOSED"),
        sa.Column("occurrence_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("reviewer", sa.String(length=128), nullable=True),
        sa.Column("justification", sa.Text(), nullable=True),
        sa.Column("governance_request_id", sa.String(length=64), sa.ForeignKey("governance_approval_requests.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "rule_signature", name="uq_pgr_org_signature"),
    )

    # 3. guardrail_evaluations
    op.create_table(
        "guardrail_evaluations",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("organization_id", sa.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("guardrail_id", sa.String(length=64), sa.ForeignKey("preventive_guardrails.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("telemetry_source_id", sa.String(length=64), nullable=True),
        sa.Column("evaluation_mode", sa.String(length=32), nullable=False, server_default="SIMULATED_ADVISORY"),
        sa.Column("eval_result", sa.String(length=32), nullable=False),
        sa.Column("metric_value_observed", sa.Float(), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("guardrail_evaluations")
    op.drop_table("preventive_guardrails")
    op.drop_table("post_mortem_reports")
