"""phase 3: discover — offerings, needs, candidate questions, mined searches

Revision ID: b7e3d91a4c52
Revises: a4f1c08d6b27
Create Date: 2026-12-05 21:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "b7e3d91a4c52"
down_revision: str | None = "a4f1c08d6b27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())
NOW = sa.text("now()")
EMPTY_LIST = sa.text("'[]'::jsonb")


def upgrade() -> None:
    op.create_table(
        "offerings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("terms", JSONB, server_default=EMPTY_LIST, nullable=False),
        sa.Column("page_urls", JSONB, server_default=EMPTY_LIST, nullable=False),
        sa.Column("origin", sa.String(length=20), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_offerings_project_id"), "offerings", ["project_id"], unique=False)

    op.create_table(
        "needs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("offering_id", sa.Uuid(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("origin", sa.String(length=20), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.ForeignKeyConstraint(["offering_id"], ["offerings.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_needs_project_id"), "needs", ["project_id"], unique=False)
    op.create_index(op.f("ix_needs_offering_id"), "needs", ["offering_id"], unique=False)

    # Every new column is nullable and nothing is computed here: embeddings and directness
    # are filled in the first time Discover looks at a project.
    op.add_column("questions", sa.Column("need_id", sa.Uuid(), nullable=True))
    op.add_column("questions", sa.Column("parent_question_id", sa.Uuid(), nullable=True))
    op.add_column("questions", sa.Column("directness", sa.String(length=20), nullable=True))
    op.add_column("questions", sa.Column("embedding", Vector(384), nullable=True))
    op.add_column("questions", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f("ix_questions_need_id"), "questions", ["need_id"], unique=False)
    op.create_foreign_key("fk_questions_need_id", "questions", "needs", ["need_id"], ["id"])
    op.create_foreign_key("fk_questions_parent_question_id", "questions", "questions", ["parent_question_id"], ["id"])

    op.add_column("run_queries", sa.Column("question_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_run_queries_question_id"), "run_queries", ["question_id"], unique=False)
    op.create_foreign_key("fk_run_queries_question_id", "run_queries", "questions", ["question_id"], ["id"])

    op.add_column("jobs", sa.Column("project_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_jobs_project_id"), "jobs", ["project_id"], unique=False)
    op.create_foreign_key("fk_jobs_project_id", "jobs", "projects", ["project_id"], ["id"])


def downgrade() -> None:
    op.drop_constraint("fk_jobs_project_id", "jobs", type_="foreignkey")
    op.drop_index(op.f("ix_jobs_project_id"), table_name="jobs")
    op.drop_column("jobs", "project_id")

    op.drop_constraint("fk_run_queries_question_id", "run_queries", type_="foreignkey")
    op.drop_index(op.f("ix_run_queries_question_id"), table_name="run_queries")
    op.drop_column("run_queries", "question_id")

    op.drop_constraint("fk_questions_parent_question_id", "questions", type_="foreignkey")
    op.drop_constraint("fk_questions_need_id", "questions", type_="foreignkey")
    op.drop_index(op.f("ix_questions_need_id"), table_name="questions")
    for column in ("reviewed_at", "embedding", "directness", "parent_question_id", "need_id"):
        op.drop_column("questions", column)

    op.drop_index(op.f("ix_needs_offering_id"), table_name="needs")
    op.drop_index(op.f("ix_needs_project_id"), table_name="needs")
    op.drop_table("needs")
    op.drop_index(op.f("ix_offerings_project_id"), table_name="offerings")
    op.drop_table("offerings")
