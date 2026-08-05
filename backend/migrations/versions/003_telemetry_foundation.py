"""Telemetry Foundation Schema

Revision ID: 003_telemetry_foundation
Revises: 002_project_management_schema
Create Date: 2026-08-04 16:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '003_telemetry_foundation'
down_revision: Union[str, None] = '002_project_management_schema'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Telemetry Sources Table
    op.create_table(
        'telemetry_sources',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('source_type', sa.String(length=50), nullable=False, server_default='CUSTOM_WEBHOOK'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('config_json', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_telemetry_sources_organization_id'), 'telemetry_sources', ['organization_id'], unique=False)

    # 2. Telemetry Events Table
    op.create_table(
        'telemetry_events',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('source_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('service_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('business_flow_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('event_type', sa.String(length=50), nullable=False),
        sa.Column('metric_name', sa.String(length=255), nullable=True),
        sa.Column('metric_value', sa.Float(), nullable=True),
        sa.Column('unit', sa.String(length=50), nullable=True),
        sa.Column('latency_ms', sa.Float(), nullable=True),
        sa.Column('error_count', sa.Integer(), nullable=True),
        sa.Column('request_count', sa.Integer(), nullable=True),
        sa.Column('status_code', sa.Integer(), nullable=True),
        sa.Column('trace_id', sa.String(length=255), nullable=True),
        sa.Column('span_id', sa.String(length=255), nullable=True),
        sa.Column('payload_json', sa.JSON(), nullable=True),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['source_id'], ['telemetry_sources.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['service_id'], ['services.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['business_flow_id'], ['business_flows.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_telemetry_events_organization_id'), 'telemetry_events', ['organization_id'], unique=False)
    op.create_index(op.f('ix_telemetry_events_source_id'), 'telemetry_events', ['source_id'], unique=False)
    op.create_index(op.f('ix_telemetry_events_service_id'), 'telemetry_events', ['service_id'], unique=False)
    op.create_index(op.f('ix_telemetry_events_business_flow_id'), 'telemetry_events', ['business_flow_id'], unique=False)
    op.create_index(op.f('ix_telemetry_events_event_type'), 'telemetry_events', ['event_type'], unique=False)
    op.create_index(op.f('ix_telemetry_events_trace_id'), 'telemetry_events', ['trace_id'], unique=False)
    op.create_index(op.f('ix_telemetry_events_timestamp'), 'telemetry_events', ['timestamp'], unique=False)

    # 3. Dead Letter Telemetry Table
    op.create_table(
        'dead_letter_telemetry',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('source_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('raw_payload_json', sa.JSON(), nullable=False),
        sa.Column('rejection_reason', sa.String(length=512), nullable=False),
        sa.Column('validation_rule_code', sa.String(length=100), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['source_id'], ['telemetry_sources.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_dead_letter_telemetry_organization_id'), 'dead_letter_telemetry', ['organization_id'], unique=False)
    op.create_index(op.f('ix_dead_letter_telemetry_source_id'), 'dead_letter_telemetry', ['source_id'], unique=False)
    op.create_index(op.f('ix_dead_letter_telemetry_validation_rule_code'), 'dead_letter_telemetry', ['validation_rule_code'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_dead_letter_telemetry_validation_rule_code'), table_name='dead_letter_telemetry')
    op.drop_index(op.f('ix_dead_letter_telemetry_source_id'), table_name='dead_letter_telemetry')
    op.drop_index(op.f('ix_dead_letter_telemetry_organization_id'), table_name='dead_letter_telemetry')
    op.drop_table('dead_letter_telemetry')

    op.drop_index(op.f('ix_telemetry_events_timestamp'), table_name='telemetry_events')
    op.drop_index(op.f('ix_telemetry_events_trace_id'), table_name='telemetry_events')
    op.drop_index(op.f('ix_telemetry_events_event_type'), table_name='telemetry_events')
    op.drop_index(op.f('ix_telemetry_events_business_flow_id'), table_name='telemetry_events')
    op.drop_index(op.f('ix_telemetry_events_service_id'), table_name='telemetry_events')
    op.drop_index(op.f('ix_telemetry_events_source_id'), table_name='telemetry_events')
    op.drop_index(op.f('ix_telemetry_events_organization_id'), table_name='telemetry_events')
    op.drop_table('telemetry_events')

    op.drop_index(op.f('ix_telemetry_sources_organization_id'), table_name='telemetry_sources')
    op.drop_table('telemetry_sources')
