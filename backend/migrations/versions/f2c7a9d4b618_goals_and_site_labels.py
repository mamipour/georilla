"""goals and site labels: injections scoped to a question and shown on both sides, site labels

Revision ID: f2c7a9d4b618
Revises: d9b4e6a1f372
Create Date: 2026-12-13 12:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f2c7a9d4b618"
down_revision: str | None = "d9b4e6a1f372"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOW = sa.text("now()")


def upgrade() -> None:
    op.add_column("query_injections", sa.Column("question_id", sa.Uuid(), nullable=True))
    op.add_column("query_injections", sa.Column("on_both_sides", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.create_foreign_key("fk_query_injection_question", "query_injections", "questions", ["question_id"], ["id"])
    op.create_index(op.f("ix_query_injections_question_id"), "query_injections", ["question_id"], unique=False)

    op.create_table(
        "site_labels",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("host", sa.String(length=255), nullable=False),
        sa.Column("reach", sa.String(length=12), nullable=False),
        sa.Column("source", sa.String(length=12), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "host", name="uq_site_label_host"),
    )
    op.create_index(op.f("ix_site_labels_project_id"), "site_labels", ["project_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_site_labels_project_id"), table_name="site_labels")
    op.drop_table("site_labels")
    op.drop_index(op.f("ix_query_injections_question_id"), table_name="query_injections")
    op.drop_constraint("fk_query_injection_question", "query_injections", type_="foreignkey")
    op.drop_column("query_injections", "on_both_sides")
    op.drop_column("query_injections", "question_id")
