"""phase 4: bridge — need-offering links, graph edges, pathways

Revision ID: c5a8f2d7e913
Revises: b7e3d91a4c52
Create Date: 2026-12-05 23:30:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c5a8f2d7e913"
down_revision: str | None = "b7e3d91a4c52"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())
NOW = sa.text("now()")
EMPTY_LIST = sa.text("'[]'::jsonb")


def upgrade() -> None:
    op.create_table(
        "need_offerings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("need_id", sa.Uuid(), nullable=False),
        sa.Column("offering_id", sa.Uuid(), nullable=False),
        sa.Column("origin", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.ForeignKeyConstraint(["need_id"], ["needs.id"]),
        sa.ForeignKeyConstraint(["offering_id"], ["offerings.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("need_id", "offering_id", name="uq_need_offering"),
    )
    op.create_index(op.f("ix_need_offerings_need_id"), "need_offerings", ["need_id"], unique=False)
    op.create_index(op.f("ix_need_offerings_offering_id"), "need_offerings", ["offering_id"], unique=False)
    # Every Need so far was derived from one Offering, which it names. A Need that a second
    # Offering also led to kept only the first: that second link was never stored.
    op.execute(
        "INSERT INTO need_offerings (id, need_id, offering_id, origin) "
        "SELECT gen_random_uuid(), id, offering_id, 'generated' FROM needs WHERE offering_id IS NOT NULL"
    )

    op.create_table(
        "graph_edges",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("from_kind", sa.String(length=12), nullable=False),
        sa.Column("from_key", sa.Text(), nullable=False),
        sa.Column("to_kind", sa.String(length=12), nullable=False),
        sa.Column("to_key", sa.Text(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=True),
        sa.Column("engine_target", sa.String(length=60), nullable=True),
        sa.Column("simulated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("runs", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("similarity", sa.Float(), nullable=True),
        sa.Column("basis", sa.String(length=20), nullable=True),
        sa.Column("detail", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.ForeignKeyConstraint(["question_id"], ["questions.id"]),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_graph_edges_project_id"), "graph_edges", ["project_id"], unique=False)
    op.create_index(op.f("ix_graph_edges_question_id"), "graph_edges", ["question_id"], unique=False)

    op.create_table(
        "pathways",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("need_id", sa.Uuid(), nullable=False),
        sa.Column("offering_id", sa.Uuid(), nullable=False),
        sa.Column("gap_type", sa.String(length=24), nullable=False),
        sa.Column("relevance", sa.Float(), nullable=False),
        sa.Column("openness", sa.Float(), nullable=True),
        sa.Column("reach", sa.Integer(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("detail", JSONB, nullable=False),
        sa.Column("world_ids", JSONB, server_default=EMPTY_LIST, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.ForeignKeyConstraint(["need_id"], ["needs.id"]),
        sa.ForeignKeyConstraint(["offering_id"], ["offerings.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("need_id", "offering_id", name="uq_pathway_need_offering"),
    )
    op.create_index(op.f("ix_pathways_project_id"), "pathways", ["project_id"], unique=False)
    op.create_index(op.f("ix_pathways_need_id"), "pathways", ["need_id"], unique=False)
    op.create_index(op.f("ix_pathways_offering_id"), "pathways", ["offering_id"], unique=False)

    op.add_column("experiments", sa.Column("pathway_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_experiments_pathway_id"), "experiments", ["pathway_id"], unique=False)
    op.create_foreign_key("fk_experiments_pathway", "experiments", "pathways", ["pathway_id"], ["id"])

    op.add_column("questions", sa.Column("need_basis", sa.String(length=20), nullable=True))
    op.execute("UPDATE questions SET need_basis = 'generated' WHERE need_id IS NOT NULL")

    op.add_column("projects", sa.Column("bridge_built_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("projects", sa.Column("bridge_fingerprint", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("projects", "bridge_fingerprint")
    op.drop_column("projects", "bridge_built_at")
    op.drop_column("questions", "need_basis")
    op.drop_constraint("fk_experiments_pathway", "experiments", type_="foreignkey")
    op.drop_index(op.f("ix_experiments_pathway_id"), table_name="experiments")
    op.drop_column("experiments", "pathway_id")
    op.drop_index(op.f("ix_pathways_offering_id"), table_name="pathways")
    op.drop_index(op.f("ix_pathways_need_id"), table_name="pathways")
    op.drop_index(op.f("ix_pathways_project_id"), table_name="pathways")
    op.drop_table("pathways")
    op.drop_index(op.f("ix_graph_edges_question_id"), table_name="graph_edges")
    op.drop_index(op.f("ix_graph_edges_project_id"), table_name="graph_edges")
    op.drop_table("graph_edges")
    op.drop_index(op.f("ix_need_offerings_offering_id"), table_name="need_offerings")
    op.drop_index(op.f("ix_need_offerings_need_id"), table_name="need_offerings")
    op.drop_table("need_offerings")
