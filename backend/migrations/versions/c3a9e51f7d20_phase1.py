"""phase 1: questions, experiments, citations, run bookkeeping

Revision ID: c3a9e51f7d20
Revises: 7c1e2a9f3b40
Create Date: 2026-12-05 12:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c3a9e51f7d20"
down_revision: str | None = "7c1e2a9f3b40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())
NOW = sa.text("now()")
EMPTY_LIST = sa.text("'[]'::jsonb")


def upgrade() -> None:
    # ── projects, worlds, conversations ──────────────────────────────────────
    op.add_column("projects", sa.Column("aliases", JSONB, server_default=EMPTY_LIST, nullable=False))
    op.add_column("projects", sa.Column("extra_domains", JSONB, server_default=EMPTY_LIST, nullable=False))

    op.add_column("worlds", sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    # The oldest live world of each project becomes its default.
    op.execute(
        """
        UPDATE worlds SET is_default = true WHERE id IN (
            SELECT DISTINCT ON (project_id) id FROM worlds
            WHERE archived_at IS NULL ORDER BY project_id, created_at, id
        )
        """
    )
    op.create_index(
        "uq_world_default", "worlds", ["project_id"], unique=True, postgresql_where=sa.text("is_default"),
    )

    op.add_column(
        "conversations",
        sa.Column("kind", sa.String(length=20), server_default=sa.text("'explore'"), nullable=False),
    )

    # ── questions, experiments ───────────────────────────────────────────────
    op.create_table(
        "questions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("origin", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("tags", JSONB, server_default=EMPTY_LIST, nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_questions_project_id"), "questions", ["project_id"], unique=False)

    op.create_table(
        "experiments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("hypothesis", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("stop_reason", sa.Text(), nullable=True),
        sa.Column("baseline_world_id", sa.Uuid(), nullable=False),
        sa.Column("treatment_world_id", sa.Uuid(), nullable=False),
        sa.Column("question_ids", JSONB, nullable=False),
        sa.Column("target_pages", JSONB, server_default=EMPTY_LIST, nullable=False),
        sa.Column("n", sa.Integer(), nullable=False),
        sa.Column("model", sa.String(length=80), nullable=False),
        sa.Column("effort", sa.String(length=20), nullable=False),
        sa.Column("rule_ids", JSONB, nullable=True),
        sa.Column("result", JSONB, nullable=True),
        sa.Column("verdict", sa.String(length=20), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["baseline_world_id"], ["worlds.id"]),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.ForeignKeyConstraint(["treatment_world_id"], ["worlds.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_experiments_project_id"), "experiments", ["project_id"], unique=False)

    op.create_table(
        "experiment_search_pins",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("experiment_id", sa.Uuid(), nullable=False),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("results", JSONB, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.ForeignKeyConstraint(["experiment_id"], ["experiments.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("experiment_id", "query", name="uq_experiment_search_pin"),
    )
    op.create_index(
        op.f("ix_experiment_search_pins_experiment_id"), "experiment_search_pins", ["experiment_id"], unique=False,
    )

    # ── runs ─────────────────────────────────────────────────────────────────
    op.add_column("runs", sa.Column("cost", sa.Numeric(12, 6), nullable=True))
    op.add_column("runs", sa.Column("question_id", sa.Uuid(), nullable=True))
    op.add_column("runs", sa.Column("experiment_id", sa.Uuid(), nullable=True))
    op.add_column("runs", sa.Column("condition", sa.String(length=20), nullable=True))
    op.add_column("runs", sa.Column("repetition", sa.Integer(), nullable=True))
    op.add_column("runs", sa.Column("citation_registry", JSONB, nullable=True))
    op.add_column("runs", sa.Column("metrics", JSONB, nullable=True))
    op.add_column("runs", sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f("ix_runs_question_id"), "runs", ["question_id"], unique=False)
    op.create_index(op.f("ix_runs_experiment_id"), "runs", ["experiment_id"], unique=False)
    op.create_foreign_key(op.f("runs_question_id_fkey"), "runs", "questions", ["question_id"], ["id"])
    op.create_foreign_key(op.f("runs_experiment_id_fkey"), "runs", "experiments", ["experiment_id"], ["id"])

    # ── observations, citations ──────────────────────────────────────────────
    op.add_column("source_observations", sa.Column("citation_number", sa.Integer(), nullable=True))
    op.add_column("source_observations", sa.Column("domain_class", sa.String(length=20), nullable=True))
    op.add_column("source_observations", sa.Column("retrieved_by", sa.Text(), nullable=True))

    op.create_table(
        "run_citations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("citation_number", sa.Integer(), nullable=False),
        sa.Column("sentence_index", sa.Integer(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_run_citations_run_id"), "run_citations", ["run_id"], unique=False)

    # ── page snapshots and patch outputs ─────────────────────────────────────
    op.add_column("snapshots", sa.Column("experiment_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_snapshots_experiment_id"), "snapshots", ["experiment_id"], unique=False)
    op.create_foreign_key(
        op.f("snapshots_experiment_id_fkey"), "snapshots", "experiments", ["experiment_id"], ["id"],
    )
    op.drop_constraint("uq_snapshot_url", "snapshots", type_="unique")
    op.create_index(
        "uq_snapshot_project_url", "snapshots", ["project_id", "normalized_url"], unique=True,
        postgresql_where=sa.text("experiment_id IS NULL"),
    )
    op.create_index(
        "uq_snapshot_experiment_url", "snapshots", ["experiment_id", "normalized_url"], unique=True,
        postgresql_where=sa.text("experiment_id IS NOT NULL"),
    )

    op.create_table(
        "page_patch_outputs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patch_id", sa.Uuid(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.ForeignKeyConstraint(["patch_id"], ["page_patches.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("patch_id", "content_hash", name="uq_page_patch_output"),
    )
    op.create_index(op.f("ix_page_patch_outputs_patch_id"), "page_patch_outputs", ["patch_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_page_patch_outputs_patch_id"), table_name="page_patch_outputs")
    op.drop_table("page_patch_outputs")

    op.drop_index("uq_snapshot_experiment_url", table_name="snapshots")
    op.drop_index("uq_snapshot_project_url", table_name="snapshots")
    op.execute("DELETE FROM snapshots WHERE experiment_id IS NOT NULL")
    op.create_unique_constraint("uq_snapshot_url", "snapshots", ["project_id", "normalized_url"])
    op.drop_constraint(op.f("snapshots_experiment_id_fkey"), "snapshots", type_="foreignkey")
    op.drop_index(op.f("ix_snapshots_experiment_id"), table_name="snapshots")
    op.drop_column("snapshots", "experiment_id")

    op.drop_index(op.f("ix_run_citations_run_id"), table_name="run_citations")
    op.drop_table("run_citations")
    op.drop_column("source_observations", "retrieved_by")
    op.drop_column("source_observations", "domain_class")
    op.drop_column("source_observations", "citation_number")

    op.drop_constraint(op.f("runs_experiment_id_fkey"), "runs", type_="foreignkey")
    op.drop_constraint(op.f("runs_question_id_fkey"), "runs", type_="foreignkey")
    op.drop_index(op.f("ix_runs_experiment_id"), table_name="runs")
    op.drop_index(op.f("ix_runs_question_id"), table_name="runs")
    for column in ("heartbeat_at", "metrics", "citation_registry", "repetition", "condition", "experiment_id", "question_id", "cost"):
        op.drop_column("runs", column)

    op.drop_index(op.f("ix_experiment_search_pins_experiment_id"), table_name="experiment_search_pins")
    op.drop_table("experiment_search_pins")
    op.drop_index(op.f("ix_experiments_project_id"), table_name="experiments")
    op.drop_table("experiments")
    op.drop_index(op.f("ix_questions_project_id"), table_name="questions")
    op.drop_table("questions")

    op.drop_column("conversations", "kind")
    op.drop_index("uq_world_default", table_name="worlds")
    op.drop_column("worlds", "is_default")
    op.drop_column("projects", "extra_domains")
    op.drop_column("projects", "aliases")
