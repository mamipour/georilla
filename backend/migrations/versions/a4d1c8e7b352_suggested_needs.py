"""suggested needs: a need a model proposed for a question, kept apart until a person accepts it

Revision ID: a4d1c8e7b352
Revises: f2c7a9d4b618
Create Date: 2026-12-14 12:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a4d1c8e7b352"
down_revision: str | None = "f2c7a9d4b618"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("questions", sa.Column("suggested_need_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_question_suggested_need", "questions", "needs", ["suggested_need_id"], ["id"])


def downgrade() -> None:
    op.drop_constraint("fk_question_suggested_need", "questions", type_="foreignkey")
    op.drop_column("questions", "suggested_need_id")
