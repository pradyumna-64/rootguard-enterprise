"""tenant isolation hardening

Revision ID: 010_tenant_isolation_hardening
Revises: 009_telemetry_jobs
Create Date: 2026-08-09

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "010_tenant_isolation_hardening"
down_revision: Union[str, None] = "009_telemetry_jobs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    # 1. Add organization_id as nullable=True to governance tables (incidents already has nullable organization_id column)
    conn = op.get_bind()
    
    # Add organization_id to governance_approval_requests if not present
    op.add_column(
        "governance_approval_requests",
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    # Add organization_id to governance_audit_logs if not present
    op.add_column(
        "governance_audit_logs",
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
    )

    # 2. Execute deterministic backfill SQL
    # A. Backfill incidents from services -> environments -> projects -> organization_id
    conn.execute(sa.text("""
        UPDATE incidents
        SET organization_id = (
            SELECT p.organization_id
            FROM services s
            JOIN environments e ON s.environment_id = e.id
            JOIN projects p ON e.project_id = p.id
            WHERE s.id = incidents.service_id
        )
        WHERE organization_id IS NULL AND service_id IS NOT NULL;
    """))

    # B. Backfill governance_approval_requests from incidents
    conn.execute(sa.text("""
        UPDATE governance_approval_requests
        SET organization_id = (
            SELECT i.organization_id
            FROM incidents i
            WHERE i.id = governance_approval_requests.incident_id
        )
        WHERE organization_id IS NULL AND incident_id IS NOT NULL;
    """))

    # C. Backfill governance_audit_logs from incidents
    conn.execute(sa.text("""
        UPDATE governance_audit_logs
        SET organization_id = (
            SELECT i.organization_id
            FROM incidents i
            WHERE i.id = governance_audit_logs.incident_id
        )
        WHERE organization_id IS NULL AND incident_id IS NOT NULL;
    """))

    # 3. Validate zero NULL rows remain
    res_inc = conn.execute(sa.text("SELECT id FROM incidents WHERE organization_id IS NULL;")).fetchall()
    res_app = conn.execute(sa.text("SELECT id FROM governance_approval_requests WHERE organization_id IS NULL;")).fetchall()
    res_aud = conn.execute(sa.text("SELECT id FROM governance_audit_logs WHERE organization_id IS NULL;")).fetchall()

    unmapped_ids = [r[0] for r in res_inc + res_app + res_aud]
    if unmapped_ids:
        raise RuntimeError(
            f"Migration 010_tenant_isolation_hardening failed: {len(unmapped_ids)} unmapped tenant records found. "
            f"Affected Record IDs: {unmapped_ids}. Deterministic tenant mapping required before NOT NULL enforcement."
        )

    # 4. Create Foreign Keys & Foreign Indexes
    op.create_foreign_key(
        "fk_incidents_organization_id",
        "incidents",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_gov_app_req_organization_id",
        "governance_approval_requests",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_gov_audit_log_organization_id",
        "governance_audit_logs",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.alter_column("incidents", "organization_id", nullable=False)
    op.alter_column("governance_approval_requests", "organization_id", nullable=False)
    op.alter_column("governance_audit_logs", "organization_id", nullable=False)

    op.create_index("ix_incidents_organization_id", "incidents", ["organization_id"])
    op.create_index("ix_gov_app_req_organization_id", "governance_approval_requests", ["organization_id"])
    op.create_index("ix_gov_audit_log_organization_id", "governance_audit_logs", ["organization_id"])


def downgrade():
    op.drop_index("ix_gov_audit_log_organization_id", table_name="governance_audit_logs")
    op.drop_index("ix_gov_app_req_organization_id", table_name="governance_approval_requests")
    op.drop_index("ix_incidents_organization_id", table_name="incidents")

    op.drop_constraint("fk_gov_audit_log_organization_id", "governance_audit_logs", type_="foreignkey")
    op.drop_constraint("fk_gov_app_req_organization_id", "governance_approval_requests", type_="foreignkey")
    op.drop_constraint("fk_incidents_organization_id", "incidents", type_="foreignkey")

    op.alter_column("governance_audit_logs", "organization_id", nullable=True)
    op.alter_column("governance_approval_requests", "organization_id", nullable=True)
    op.alter_column("incidents", "organization_id", nullable=True)

    op.drop_column("governance_audit_logs", "organization_id")
    op.drop_column("governance_approval_requests", "organization_id")
