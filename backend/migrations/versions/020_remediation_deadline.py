"""add verification_deadline_at to remediation_execution_records

Revision ID: 020_remediation_deadline
Revises: 019_api_keys_schema
Create Date: 2026-12-23

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "020_remediation_deadline"
down_revision: Union[str, None] = "019_api_keys_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "remediation_execution_records",
        sa.Column(
            "verification_deadline_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_rem_exec_verification_deadline_at",
        "remediation_execution_records",
        ["verification_deadline_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_rem_exec_verification_deadline_at",
        table_name="remediation_execution_records",
    )
    op.drop_column(
        "remediation_execution_records",
        "verification_deadline_at",
    )
