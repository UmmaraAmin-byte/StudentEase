"""assignments, written into the student's own template

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

TABLES = ("assignment_templates", "assignments", "assignment_parts", "assignment_sources")


def _owned(table: str, column: str, parent: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column, "user_id"],
        [f"{parent}.id", f"{parent}.user_id"],
        name=op.f(f"fk_{table}_{column}_user_id"),
        ondelete="CASCADE",
    )


def _table(name: str, *columns: sa.schema.SchemaItem) -> None:
    op.create_table(
        name,
        sa.Column("user_id", sa.Uuid(), nullable=False),
        *columns,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f(f"fk_{name}_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{name}")),
    )
    op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY owner_only ON {name} "
        "USING (user_id = NULLIF(current_setting('app.user_id', true), '')::uuid)"
    )


def _json(name: str) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(name, postgresql.JSONB(), nullable=False)


def _now(name: str) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    _table(
        "assignment_templates",
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("start", sa.Integer(), nullable=False),
        _json("choices"),
        _json("details"),
        _json("sections"),
        sa.Column("with_questions", sa.Boolean(), nullable=False),
        sa.Column("with_references", sa.Boolean(), nullable=False),
        _now("chosen_at"),
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_assignment_templates_id_user_id")),
    )
    op.create_index("ix_assignment_templates_user_id", "assignment_templates", ["user_id"])
    _table(
        "assignments",
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("template_id", sa.Uuid(), nullable=True),
        sa.Column("material_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("number", sa.String(20), nullable=False),
        sa.Column("teacher", sa.String(120), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("brief", sa.Text(), nullable=False),
        sa.Column("wish", sa.String(500), nullable=False),
        sa.Column("stage", sa.String(20), nullable=False),
        _now("stage_at"),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("handed_in_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "stage IN ('preparing', 'ready', 'failed')", name=op.f("ck_assignments_stage")
        ),
        _owned("assignments", "course_id", "courses"),
        sa.ForeignKeyConstraint(
            ["template_id"],
            ["assignment_templates.id"],
            name=op.f("fk_assignments_template_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["material_id"],
            ["course_materials.id"],
            name=op.f("fk_assignments_material_id"),
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_assignments_id_user_id")),
    )
    op.create_index("ix_assignments_course_id", "assignments", ["course_id"])
    op.create_index("ix_assignments_template_id", "assignments", ["template_id"])
    op.create_index("ix_assignments_material_id", "assignments", ["material_id"])
    _table(
        "assignment_parts",
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("heading", sa.String(120), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("marks", sa.Float(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("drafted", sa.Text(), nullable=True),
        sa.Column("before", sa.Text(), nullable=True),
        _json("viva"),
        _owned("assignment_parts", "assignment_id", "assignments"),
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_assignment_parts_id_user_id")),
        sa.UniqueConstraint(
            "assignment_id", "position", name=op.f("uq_assignment_parts_assignment_id_position")
        ),
    )
    _table(
        "assignment_sources",
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("material_id", sa.Uuid(), nullable=False),
        sa.Column("page_no", sa.Integer(), nullable=False),
        sa.Column("page_label", sa.String(120), nullable=False),
        sa.Column("quote", sa.String(600), nullable=False),
        _owned("assignment_sources", "assignment_id", "assignments"),
        _owned("assignment_sources", "material_id", "course_materials"),
        sa.UniqueConstraint(
            "assignment_id", "number", name=op.f("uq_assignment_sources_assignment_id_number")
        ),
    )
    op.create_index("ix_assignment_sources_material_id", "assignment_sources", ["material_id"])


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
