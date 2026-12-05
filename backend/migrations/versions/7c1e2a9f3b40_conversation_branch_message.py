"""conversation_branch_message

Revision ID: 7c1e2a9f3b40
Revises: 4b0d5c8d2ce9
Create Date: 2026-11-03 00:05:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '7c1e2a9f3b40'
down_revision: Union[str, None] = '4b0d5c8d2ce9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('conversations', sa.Column('branch_message_id', sa.Uuid(), nullable=True))
    op.create_index(op.f('ix_conversations_branch_message_id'), 'conversations', ['branch_message_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_conversations_branch_message_id'), table_name='conversations')
    op.drop_column('conversations', 'branch_message_id')
