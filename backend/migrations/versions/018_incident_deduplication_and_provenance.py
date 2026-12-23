"""database enforced incident deduplication and metric provenance

Revision ID: 018_incident_deduplication_and_provenance
Revises: 017_schema_backed_demo_tenant_isolation
Create Date: 2026-11-21

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "018_incident_deduplication_and_provenance"
down_revision: Union[str, None] = "017_schema_backed_demo_tenant_isolation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add metric provenance column with safe server_default 'UNKNOWN'
    op.add_column(
        "incidents",
        sa.Column(
            "error_rate_provenance",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'UNKNOWN'"),
        ),
    )

    # 2. Add deduplication enforcement marker with server_default false
    # This guarantees zero mutation of existing historical duplicate rows
    op.add_column(
        "incidents",
        sa.Column(
            "dedup_enforced",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )

    # 3. Create partial unique index on active incidents for newly enforced rows
    op.create_index(
        "uq_active_incident_per_service",
        "incidents",
        ["organization_id", "service_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('OPEN', 'ACKNOWLEDGED', 'INVESTIGATING') AND dedup_enforced = true"),
        sqlite_where=sa.text("status IN ('OPEN', 'ACKNOWLEDGED', 'INVESTIGATING') AND dedup_enforced = 1"),
    )


def downgrade() -> None:
    op.drop_index("uq_active_incident_per_service", table_name="incidents")
    op.drop_column("incidents", "dedup_enforced")
    op.drop_column("incidents", "error_rate_provenance")
