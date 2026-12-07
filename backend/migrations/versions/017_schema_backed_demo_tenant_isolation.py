"""schema backed demo tenant isolation

Revision ID: 017_schema_backed_demo_tenant_isolation
Revises: 016_add_missing_heartbeat_and_service_name
Create Date: 2026-11-12

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "017_schema_backed_demo_tenant_isolation"
down_revision: Union[str, None] = "016_add_missing_heartbeat_and_service_name"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add is_demo column with server_default=false and nullable=False
    op.add_column(
        "organizations",
        sa.Column(
            "is_demo",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    # 2. Safely backfill any existing rows to false
    op.execute("UPDATE organizations SET is_demo = false WHERE is_demo IS NULL")


def downgrade() -> None:
    op.drop_column("organizations", "is_demo")

