"""review cards

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def _owned(column: str, table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column, "user_id"],
        [f"{table}.id", f"{table}.user_id"],
        name=op.f(f"fk_card_states_{column}_user_id"),
        ondelete="CASCADE",
    )


def upgrade() -> None:
    op.create_table(
        "card_states",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=True),
        sa.Column("topic_id", sa.Uuid(), nullable=True),
        sa.Column("chunk_id", sa.Uuid(), nullable=True),
        sa.Column("step", sa.Integer(), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(question_id IS NULL) = (topic_id IS NOT NULL AND chunk_id IS NOT NULL)",
            name=op.f("ck_card_states_one_kind"),
        ),
        _owned("course_id", "courses"),
        _owned("question_id", "questions"),
        _owned("topic_id", "topics"),
        _owned("chunk_id", "document_chunks"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_card_states_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_card_states")),
        sa.UniqueConstraint("question_id", name=op.f("uq_card_states_question_id")),
        sa.UniqueConstraint("topic_id", "chunk_id", name=op.f("uq_card_states_topic_id_chunk_id")),
    )
    op.create_index("ix_card_states_course_id", "card_states", ["course_id"])
    op.create_index("ix_card_states_chunk_id", "card_states", ["chunk_id"])
    op.execute("ALTER TABLE card_states ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE card_states FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY owner_only ON card_states "
        "USING (user_id = NULLIF(current_setting('app.user_id', true), '')::uuid)"
    )


def downgrade() -> None:
    op.drop_table("card_states")
