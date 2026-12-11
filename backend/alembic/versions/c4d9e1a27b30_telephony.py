"""telephony: phone numbers and call sessions

Revision ID: c4d9e1a27b30
Revises: f9b663507dfc
Create Date: 2026-12-11 15:20:00.000000

"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'c4d9e1a27b30'
down_revision: str | None = 'f9b663507dfc'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'phone_numbers',
        sa.Column('business_id', sa.Uuid(), nullable=False),
        sa.Column('number', sa.String(length=32), nullable=False),
        sa.Column('label', sa.String(length=100), nullable=True),
        sa.Column('provider', sa.String(length=32), nullable=False),
        sa.Column('allow_inbound', sa.Boolean(), nullable=False),
        sa.Column('allow_outbound', sa.Boolean(), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_phone_numbers_business_id'), 'phone_numbers', ['business_id'], unique=False)
    op.create_index(op.f('ix_phone_numbers_number'), 'phone_numbers', ['number'], unique=True)

    op.create_table(
        'call_sessions',
        sa.Column('business_id', sa.Uuid(), nullable=False),
        sa.Column('phone_number_id', sa.Uuid(), nullable=True),
        sa.Column('conversation_id', sa.Uuid(), nullable=True),
        sa.Column('direction', sa.Enum('INBOUND', 'OUTBOUND', name='calldirection', native_enum=False, length=16), nullable=False),
        sa.Column('status', sa.Enum('RINGING', 'ACTIVE', 'ENDED', 'FAILED', name='callstatus', native_enum=False, length=16), nullable=False),
        sa.Column('provider', sa.String(length=32), nullable=False),
        sa.Column('provider_call_id', sa.String(length=128), nullable=True),
        sa.Column('from_number', sa.String(length=32), nullable=True),
        sa.Column('to_number', sa.String(length=32), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['phone_number_id'], ['phone_numbers.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_call_sessions_business_id'), 'call_sessions', ['business_id'], unique=False)
    op.create_index(op.f('ix_call_sessions_phone_number_id'), 'call_sessions', ['phone_number_id'], unique=False)
    op.create_index(op.f('ix_call_sessions_conversation_id'), 'call_sessions', ['conversation_id'], unique=False)
    op.create_index(op.f('ix_call_sessions_provider_call_id'), 'call_sessions', ['provider_call_id'], unique=False)
    op.create_index('ix_call_sessions_business_started', 'call_sessions', ['business_id', 'started_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_call_sessions_business_started', table_name='call_sessions')
    op.drop_index(op.f('ix_call_sessions_provider_call_id'), table_name='call_sessions')
    op.drop_index(op.f('ix_call_sessions_conversation_id'), table_name='call_sessions')
    op.drop_index(op.f('ix_call_sessions_phone_number_id'), table_name='call_sessions')
    op.drop_index(op.f('ix_call_sessions_business_id'), table_name='call_sessions')
    op.drop_table('call_sessions')
    op.drop_index(op.f('ix_phone_numbers_number'), table_name='phone_numbers')
    op.drop_index(op.f('ix_phone_numbers_business_id'), table_name='phone_numbers')
    op.drop_table('phone_numbers')
