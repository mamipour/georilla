"""phase 2: observe — engine targets, competitors, raw outputs, queries, mentions

Revision ID: e7d2b4a91c35
Revises: c3a9e51f7d20
Create Date: 2026-12-05 18:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e7d2b4a91c35"
down_revision: str | None = "c3a9e51f7d20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())
NOW = sa.text("now()")
EMPTY_LIST = sa.text("'[]'::jsonb")


def upgrade() -> None:
    op.add_column("projects", sa.Column("engine_targets", JSONB, server_default=EMPTY_LIST, nullable=False))
    op.add_column("projects", sa.Column("observe_k", sa.Integer(), server_default=sa.text("5"), nullable=False))
    op.add_column("projects", sa.Column("schedule_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("projects", sa.Column("next_observation_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("projects", sa.Column("daily_run_cap", sa.Integer(), server_default=sa.text("200"), nullable=False))

    op.add_column("runs", sa.Column("engine_target", sa.String(length=60), nullable=True))

    op.create_table(
        "competitors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("aliases", JSONB, server_default=EMPTY_LIST, nullable=False),
        sa.Column("domains", JSONB, server_default=EMPTY_LIST, nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_competitors_project_id"), "competitors", ["project_id"], unique=False)

    op.create_table(
        "run_raw_outputs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("target", sa.String(length=60), nullable=False),
        sa.Column("raw", JSONB, nullable=False),
        sa.Column("extractor_version", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id"),
    )

    op.create_table(
        "run_queries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_run_queries_run_id"), "run_queries", ["run_id"], unique=False)

    op.create_table(
        "run_mentions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("competitor_id", sa.Uuid(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.ForeignKeyConstraint(["competitor_id"], ["competitors.id"]),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_run_mentions_run_id"), "run_mentions", ["run_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_run_mentions_run_id"), table_name="run_mentions")
    op.drop_table("run_mentions")
    op.drop_index(op.f("ix_run_queries_run_id"), table_name="run_queries")
    op.drop_table("run_queries")
    op.drop_table("run_raw_outputs")
    op.drop_index(op.f("ix_competitors_project_id"), table_name="competitors")
    op.drop_table("competitors")
    op.drop_column("runs", "engine_target")
    for column in ("daily_run_cap", "next_observation_at", "schedule_enabled", "observe_k", "engine_targets"):
        op.drop_column("projects", column)
