"""predictions

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TABLES = ("student_topic_mastery", "mastery_history")


def upgrade() -> None:
    op.create_table(
        "model_versions",
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_versions")),
        sa.UniqueConstraint("fingerprint", name=op.f("uq_model_versions_fingerprint")),
    )
    op.create_table(
        "training_interactions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("student_key", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("topic_key", sa.String(length=16), nullable=False),
        sa.Column("type", sa.String(length=20), nullable=False),
        sa.Column("level", sa.String(length=20), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=False),
        sa.Column("seconds", sa.Double(), nullable=False),
        sa.Column("days_before", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_training_interactions")),
    )
    op.create_index(
        op.f("ix_training_interactions_student_key"),
        "training_interactions",
        ["student_key"],
        unique=False,
    )
    op.create_table(
        "mastery_history",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("topic_id", sa.Uuid(), nullable=False),
        sa.Column("probability", sa.Double(), nullable=False),
        sa.Column("low", sa.Double(), nullable=False),
        sa.Column("high", sa.Double(), nullable=False),
        sa.Column("answers_used", sa.Integer(), nullable=False),
        sa.Column("model_id", sa.Uuid(), nullable=False),
        sa.Column("predicted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["model_id"], ["model_versions.id"], name=op.f("fk_mastery_history_model_id")
        ),
        sa.ForeignKeyConstraint(
            ["topic_id", "user_id"],
            ["topics.id", "topics.user_id"],
            name=op.f("fk_mastery_history_topic_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_mastery_history_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mastery_history")),
    )
    op.create_index(
        "ix_mastery_history_topic_predicted",
        "mastery_history",
        ["topic_id", "predicted_at"],
        unique=False,
    )
    op.create_table(
        "student_topic_mastery",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("topic_id", sa.Uuid(), nullable=False),
        sa.Column("probability", sa.Double(), nullable=False),
        sa.Column("low", sa.Double(), nullable=False),
        sa.Column("high", sa.Double(), nullable=False),
        sa.Column("answers_used", sa.Integer(), nullable=False),
        sa.Column("model_id", sa.Uuid(), nullable=False),
        sa.Column("predicted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "0 <= low AND low <= probability AND probability <= high AND high <= 1",
            name=op.f("ck_student_topic_mastery_in_order"),
        ),
        sa.ForeignKeyConstraint(
            ["model_id"], ["model_versions.id"], name=op.f("fk_student_topic_mastery_model_id")
        ),
        sa.ForeignKeyConstraint(
            ["topic_id", "user_id"],
            ["topics.id", "topics.user_id"],
            name=op.f("fk_student_topic_mastery_topic_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_student_topic_mastery_user_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_student_topic_mastery")),
        sa.UniqueConstraint("topic_id", name=op.f("uq_student_topic_mastery_topic_id")),
    )

    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY owner_only ON {table} "
            "USING (user_id = NULLIF(current_setting('app.user_id', true), '')::uuid)"
        )


def downgrade() -> None:
    op.drop_table("student_topic_mastery")
    op.drop_index("ix_mastery_history_topic_predicted", table_name="mastery_history")
    op.drop_table("mastery_history")
    op.drop_index(op.f("ix_training_interactions_student_key"), table_name="training_interactions")
    op.drop_table("training_interactions")
    op.drop_table("model_versions")
