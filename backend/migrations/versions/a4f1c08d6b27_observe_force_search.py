"""observe: per-project forced search

Revision ID: a4f1c08d6b27
Revises: e7d2b4a91c35
Create Date: 2026-12-05 19:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a4f1c08d6b27"
down_revision: str | None = "e7d2b4a91c35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("observe_force_search", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("projects", "observe_force_search")
