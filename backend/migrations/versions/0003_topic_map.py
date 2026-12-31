"""topic map

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TABLES = ("course_maps", "topics", "topic_sources", "topic_relationships", "topic_conflicts")


def _set_purposes(*allowed: str) -> None:
    op.drop_constraint(op.f("ck_consents_purpose"), "consents", type_="check")
    values = ", ".join(f"'{value}'" for value in allowed)
    op.create_check_constraint(op.f("ck_consents_purpose"), "consents", f"purpose IN ({values})")


def upgrade() -> None:
    # The tables below refer to this pair of columns, so it comes first.
    op.create_unique_constraint(
        op.f("uq_document_chunks_id_user_id"), "document_chunks", ["id", "user_id"]
    )
    _set_purposes("handwriting_llm", "model_training", "course_llm")
    op.create_table(
        "course_maps",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "queued",
                "processing",
                "ready",
                "failed",
                "rejected",
                "duplicate",
                name="status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column(
            "status_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("error", sa.String(length=300), nullable=True),
        sa.Column("built_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("from_syllabus", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["course_id", "user_id"],
            ["courses.id", "courses.user_id"],
            name=op.f("fk_course_maps_course_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_course_maps_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_course_maps")),
        sa.UniqueConstraint("course_id", name=op.f("uq_course_maps_course_id")),
    )
    op.create_table(
        "topics",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("found_as", sa.String(length=200), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("in_syllabus", sa.Boolean(), nullable=False),
        sa.Column("exam_weight", sa.Double(), nullable=True),
        sa.Column("chunk_id", sa.Uuid(), nullable=True),
        sa.Column("edited", sa.Boolean(), nullable=False),
        sa.Column("removed", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("exam_weight BETWEEN 0 AND 100", name=op.f("ck_topics_weight_range")),
        sa.ForeignKeyConstraint(
            ["chunk_id"],
            ["document_chunks.id"],
            name=op.f("fk_topics_chunk_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["course_id", "user_id"],
            ["courses.id", "courses.user_id"],
            name=op.f("fk_topics_course_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"], ["topics.id"], name=op.f("fk_topics_parent_id"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_topics_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_topics")),
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_topics_id_user_id")),
    )
    op.create_index("ix_topics_course_id", "topics", ["course_id"], unique=False)
    op.create_table(
        "topic_conflicts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("topic_id", sa.Uuid(), nullable=False),
        sa.Column("chunk_a", sa.Uuid(), nullable=False),
        sa.Column("chunk_b", sa.Uuid(), nullable=False),
        sa.Column("quote_a", sa.String(length=600), nullable=False),
        sa.Column("quote_b", sa.String(length=600), nullable=False),
        sa.Column("explanation", sa.String(length=500), nullable=False),
        sa.Column("dismissed", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["chunk_a", "user_id"],
            ["document_chunks.id", "document_chunks.user_id"],
            name=op.f("fk_topic_conflicts_chunk_a_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["chunk_b", "user_id"],
            ["document_chunks.id", "document_chunks.user_id"],
            name=op.f("fk_topic_conflicts_chunk_b_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["topic_id", "user_id"],
            ["topics.id", "topics.user_id"],
            name=op.f("fk_topic_conflicts_topic_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_topic_conflicts_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_topic_conflicts")),
    )
    op.create_index("ix_topic_conflicts_chunk_a", "topic_conflicts", ["chunk_a"], unique=False)
    op.create_index("ix_topic_conflicts_chunk_b", "topic_conflicts", ["chunk_b"], unique=False)
    op.create_index("ix_topic_conflicts_topic_id", "topic_conflicts", ["topic_id"], unique=False)
    op.create_table(
        "topic_relationships",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("from_topic", sa.Uuid(), nullable=False),
        sa.Column("to_topic", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "inferred",
                "confirmed",
                "rejected",
                name="status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("reason", sa.String(length=300), nullable=False),
        sa.Column("chunk_id", sa.Uuid(), nullable=True),
        sa.Column("decided", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "from_topic <> to_topic", name=op.f("ck_topic_relationships_two_topics")
        ),
        sa.ForeignKeyConstraint(
            ["chunk_id"],
            ["document_chunks.id"],
            name=op.f("fk_topic_relationships_chunk_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["from_topic", "user_id"],
            ["topics.id", "topics.user_id"],
            name=op.f("fk_topic_relationships_from_topic_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["to_topic", "user_id"],
            ["topics.id", "topics.user_id"],
            name=op.f("fk_topic_relationships_to_topic_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_topic_relationships_user_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_topic_relationships")),
        sa.UniqueConstraint(
            "from_topic", "to_topic", name=op.f("uq_topic_relationships_from_topic_to_topic")
        ),
    )
    op.create_index(
        "ix_topic_relationships_to_topic", "topic_relationships", ["to_topic"], unique=False
    )
    op.create_table(
        "topic_sources",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("topic_id", sa.Uuid(), nullable=False),
        sa.Column("chunk_id", sa.Uuid(), nullable=False),
        sa.Column("concept", sa.String(length=200), nullable=False),
        sa.Column("quote", sa.String(length=600), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["chunk_id", "user_id"],
            ["document_chunks.id", "document_chunks.user_id"],
            name=op.f("fk_topic_sources_chunk_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["topic_id", "user_id"],
            ["topics.id", "topics.user_id"],
            name=op.f("fk_topic_sources_topic_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_topic_sources_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_topic_sources")),
        sa.UniqueConstraint(
            "topic_id", "chunk_id", name=op.f("uq_topic_sources_topic_id_chunk_id")
        ),
    )
    op.create_index("ix_topic_sources_chunk_id", "topic_sources", ["chunk_id"], unique=False)

    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY owner_only ON {table} "
            "USING (user_id = NULLIF(current_setting('app.user_id', true), '')::uuid)"
        )


def downgrade() -> None:
    op.drop_index("ix_topic_sources_chunk_id", table_name="topic_sources")
    op.drop_table("topic_sources")
    op.drop_index("ix_topic_relationships_to_topic", table_name="topic_relationships")
    op.drop_table("topic_relationships")
    op.drop_index("ix_topic_conflicts_topic_id", table_name="topic_conflicts")
    op.drop_index("ix_topic_conflicts_chunk_b", table_name="topic_conflicts")
    op.drop_index("ix_topic_conflicts_chunk_a", table_name="topic_conflicts")
    op.drop_table("topic_conflicts")
    op.drop_index("ix_topics_course_id", table_name="topics")
    op.drop_table("topics")
    op.drop_table("course_maps")
    op.drop_constraint(op.f("uq_document_chunks_id_user_id"), "document_chunks", type_="unique")
    # NO FORCE lets the owner of the table see every student's rows for this one change.
    op.execute("ALTER TABLE consents NO FORCE ROW LEVEL SECURITY")
    op.execute("DELETE FROM consents WHERE purpose = 'course_llm'")
    op.execute("ALTER TABLE consents FORCE ROW LEVEL SECURITY")
    _set_purposes("handwriting_llm", "model_training")
