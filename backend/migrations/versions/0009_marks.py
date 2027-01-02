"""marks, grades, and practice for each kind of graded work

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

TYPES = ("mcq", "true_false", "blank", "short", "long", "scenario", "programming")
PAPERS = (
    "quiz", "assignment", "midterm", "final", "lab_assignment", "lab_midterm", "lab_final",
)  # fmt: skip


def _own_table(name: str, *columns: sa.schema.SchemaItem) -> None:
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


def _question_types(*types: str) -> None:
    op.drop_constraint(op.f("ck_questions_type"), "questions", type_="check")
    op.create_check_constraint(op.f("ck_questions_type"), "questions", sa.column("type").in_(types))


def upgrade() -> None:
    _own_table(
        "grading_rules",
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("bands", postgresql.JSONB(), nullable=False),
        sa.Column("rounds", sa.Boolean(), nullable=False),
        sa.Column("passes_apart", sa.Boolean(), nullable=False),
        sa.Column("parts", postgresql.JSONB(), nullable=False),
        sa.Column("earlier", postgresql.JSONB(), nullable=False),
        sa.Column("degree_credits", sa.Integer(), nullable=True),
        sa.Column("target_cgpa", sa.Float(), nullable=True),
        sa.UniqueConstraint("user_id", name=op.f("uq_grading_rules_user_id")),
    )
    _own_table(
        "course_marks",
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("theory_credits", sa.Integer(), nullable=False),
        sa.Column("lab_credits", sa.Integer(), nullable=False),
        sa.Column("lab_share", sa.Float(), nullable=False),
        sa.Column("parts", postgresql.JSONB(), nullable=False),
        sa.Column("target", sa.String(3), nullable=True),
        sa.Column("final_grade", sa.String(3), nullable=True),
        sa.ForeignKeyConstraint(
            ["course_id", "user_id"],
            ["courses.id", "courses.user_id"],
            name=op.f("fk_course_marks_course_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("course_id", name=op.f("uq_course_marks_course_id")),
        sa.CheckConstraint(
            "lab_share BETWEEN 0 AND 100", name=op.f("ck_course_marks_lab_share_range")
        ),
    )
    op.add_column("assessments", sa.Column("paper", sa.String(20), nullable=True))
    op.create_check_constraint(
        op.f("ck_assessments_paper"), "assessments", sa.column("paper").in_(PAPERS)
    )
    _question_types(*TYPES, "project")


def downgrade() -> None:
    op.execute("DELETE FROM questions WHERE type = 'project'")
    _question_types(*TYPES)
    op.drop_column("assessments", "paper")
    op.drop_table("course_marks")
    op.drop_table("grading_rules")
