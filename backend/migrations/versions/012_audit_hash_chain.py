"""audit log hash chain and legacy isolation

Revision ID: 012_audit_hash_chain
Revises: 011_remediation_execution
Create Date: 2026-08-10

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "012_audit_hash_chain"
down_revision: Union[str, None] = "011_remediation_execution"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    op.add_column(
        "governance_audit_logs",
        sa.Column("previous_hmac_signature", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "governance_audit_logs",
        sa.Column("is_legacy", sa.Boolean(), nullable=False, server_default="true"),
    )
    op.add_column(
        "governance_audit_logs",
        sa.Column("chain_sequence", sa.Integer(), nullable=True),
    )

    op.create_unique_constraint(
        "uq_gov_audit_org_seq",
        "governance_audit_logs",
        ["organization_id", "chain_sequence"],
    )
    op.create_index(
        "ix_gov_audit_org_seq",
        "governance_audit_logs",
        ["organization_id", "chain_sequence"],
    )


def downgrade():
    op.drop_index("ix_gov_audit_org_seq", table_name="governance_audit_logs")
    op.drop_constraint("uq_gov_audit_org_seq", "governance_audit_logs", type_="unique")
    op.drop_column("governance_audit_logs", "chain_sequence")
    op.drop_column("governance_audit_logs", "is_legacy")
    op.drop_column("governance_audit_logs", "previous_hmac_signature")
