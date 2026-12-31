"""assistant and assessment

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TABLES = (
    "assessments",
    "conversations",
    "questions",
    "assessment_items",
    "messages",
    "message_citations",
    "student_answers",
    "grade_reviews",
)


def upgrade() -> None:
    op.create_table(
        "assessments",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column(
            "mode",
            sa.Enum(
                "quiz",
                "diagnostic",
                "mock",
                name="mode",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column(
            "stage",
            sa.Enum(
                "preparing",
                "ready",
                "in_progress",
                "marking",
                "finished",
                "failed",
                name="stage",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column(
            "stage_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("note", sa.String(length=300), nullable=True),
        sa.Column(
            "level",
            sa.Enum(
                "easy",
                "medium",
                "difficult",
                name="level",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=True,
        ),
        sa.Column("types", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("topic_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("question_count", sa.Integer(), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("minutes BETWEEN 5 AND 240", name=op.f("ck_assessments_minutes_range")),
        sa.ForeignKeyConstraint(
            ["course_id", "user_id"],
            ["courses.id", "courses.user_id"],
            name=op.f("fk_assessments_course_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_assessments_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assessments")),
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_assessments_id_user_id")),
    )
    op.create_index("ix_assessments_course_id", "assessments", ["course_id"], unique=False)
    op.create_table(
        "conversations",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("topic_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column(
            "depth",
            sa.Enum(
                "simple",
                "standard",
                "advanced",
                name="depth",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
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
            name=op.f("fk_conversations_course_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["topic_id"], ["topics.id"], name=op.f("fk_conversations_topic_id"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_conversations_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_conversations_id_user_id")),
    )
    op.create_index("ix_conversations_course_id", "conversations", ["course_id"], unique=False)
    op.create_table(
        "questions",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("topic_id", sa.Uuid(), nullable=False),
        sa.Column(
            "type",
            sa.Enum(
                "mcq",
                "true_false",
                "blank",
                "short",
                "long",
                "scenario",
                "programming",
                name="type",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column(
            "level",
            sa.Enum(
                "easy",
                "medium",
                "difficult",
                name="level",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("options", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("misconceptions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("answer_key", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("rubric", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("max_marks", sa.Integer(), nullable=False),
        sa.Column("material_id", sa.Uuid(), nullable=True),
        sa.Column("page_no", sa.Integer(), nullable=False),
        sa.Column("page_label", sa.String(length=120), nullable=False),
        sa.Column("quote", sa.String(length=600), nullable=False),
        sa.Column("llm_model", sa.String(length=80), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("max_marks BETWEEN 1 AND 20", name=op.f("ck_questions_max_marks_range")),
        sa.ForeignKeyConstraint(
            ["course_id", "user_id"],
            ["courses.id", "courses.user_id"],
            name=op.f("fk_questions_course_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["material_id"],
            ["course_materials.id"],
            name=op.f("fk_questions_material_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["topic_id", "user_id"],
            ["topics.id", "topics.user_id"],
            name=op.f("fk_questions_topic_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_questions_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_questions")),
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_questions_id_user_id")),
    )
    op.create_index("ix_questions_course_id", "questions", ["course_id"], unique=False)
    op.create_index("ix_questions_material_id", "questions", ["material_id"], unique=False)
    op.create_index("ix_questions_topic_id", "questions", ["topic_id"], unique=False)
    op.create_table(
        "assessment_items",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("assessment_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["assessment_id", "user_id"],
            ["assessments.id", "assessments.user_id"],
            name=op.f("fk_assessment_items_assessment_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["question_id", "user_id"],
            ["questions.id", "questions.user_id"],
            name=op.f("fk_assessment_items_question_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_assessment_items_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assessment_items")),
        sa.UniqueConstraint(
            "assessment_id", "position", name=op.f("uq_assessment_items_assessment_id_position")
        ),
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_assessment_items_id_user_id")),
        sa.UniqueConstraint("question_id", name=op.f("uq_assessment_items_question_id")),
    )
    op.create_table(
        "messages",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column(
            "speaker",
            sa.Enum(
                "student",
                "assistant",
                name="speaker",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("paragraphs", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("general", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id", "user_id"],
            ["conversations.id", "conversations.user_id"],
            name=op.f("fk_messages_conversation_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_messages_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_messages")),
        sa.UniqueConstraint(
            "conversation_id", "position", name=op.f("uq_messages_conversation_id_position")
        ),
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_messages_id_user_id")),
    )
    op.create_table(
        "message_citations",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("paragraph", sa.Integer(), nullable=False),
        sa.Column("material_id", sa.Uuid(), nullable=False),
        sa.Column("page_no", sa.Integer(), nullable=False),
        sa.Column("page_label", sa.String(length=120), nullable=False),
        sa.Column("quote", sa.String(length=600), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["material_id", "user_id"],
            ["course_materials.id", "course_materials.user_id"],
            name=op.f("fk_message_citations_material_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["message_id", "user_id"],
            ["messages.id", "messages.user_id"],
            name=op.f("fk_message_citations_message_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_message_citations_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_message_citations")),
    )
    op.create_index(
        "ix_message_citations_material_id", "message_citations", ["material_id"], unique=False
    )
    op.create_index(
        "ix_message_citations_message_id", "message_citations", ["message_id"], unique=False
    )
    op.create_table(
        "student_answers",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "answered_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("response_ms", sa.Integer(), nullable=False),
        sa.Column("marks", sa.Double(), nullable=True),
        sa.Column(
            "marked_by",
            sa.Enum(
                "key",
                "ai",
                "empty",
                name="marked_by",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=True,
        ),
        sa.Column(
            "confidence",
            sa.Enum(
                "high",
                "medium",
                "low",
                name="confidence",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=True,
        ),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("misconception", sa.String(length=300), nullable=True),
        sa.Column("points", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(marks IS NULL) = (marked_by IS NULL)",
            name=op.f("ck_student_answers_marks_with_marker"),
        ),
        sa.CheckConstraint("marks >= 0", name=op.f("ck_student_answers_marks_not_negative")),
        sa.ForeignKeyConstraint(
            ["item_id", "user_id"],
            ["assessment_items.id", "assessment_items.user_id"],
            name=op.f("fk_student_answers_item_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_student_answers_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_student_answers")),
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_student_answers_id_user_id")),
        sa.UniqueConstraint("item_id", name=op.f("uq_student_answers_item_id")),
    )
    op.create_index(
        "ix_student_answers_user_answered",
        "student_answers",
        ["user_id", "answered_at"],
        unique=False,
    )
    op.create_table(
        "grade_reviews",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("answer_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(length=1000), nullable=False),
        sa.Column("old_marks", sa.Double(), nullable=False),
        sa.Column("new_marks", sa.Double(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["answer_id", "user_id"],
            ["student_answers.id", "student_answers.user_id"],
            name=op.f("fk_grade_reviews_answer_id_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_grade_reviews_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_grade_reviews")),
        sa.UniqueConstraint("answer_id", name=op.f("uq_grade_reviews_answer_id")),
    )

    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY owner_only ON {table} "
            "USING (user_id = NULLIF(current_setting('app.user_id', true), '')::uuid)"
        )

    # Questions and answers are now sent as well, so students are asked for permission again.
    op.execute("ALTER TABLE consents NO FORCE ROW LEVEL SECURITY")
    op.execute(
        "UPDATE consents SET withdrawn_at = now() "
        "WHERE purpose = 'course_llm' AND withdrawn_at IS NULL"
    )
    op.execute("ALTER TABLE consents FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("grade_reviews")
    op.drop_index("ix_student_answers_user_answered", table_name="student_answers")
    op.drop_table("student_answers")
    op.drop_index("ix_message_citations_message_id", table_name="message_citations")
    op.drop_index("ix_message_citations_material_id", table_name="message_citations")
    op.drop_table("message_citations")
    op.drop_table("messages")
    op.drop_table("assessment_items")
    op.drop_index("ix_questions_topic_id", table_name="questions")
    op.drop_index("ix_questions_material_id", table_name="questions")
    op.drop_index("ix_questions_course_id", table_name="questions")
    op.drop_table("questions")
    op.drop_index("ix_conversations_course_id", table_name="conversations")
    op.drop_table("conversations")
    op.drop_index("ix_assessments_course_id", table_name="assessments")
    op.drop_table("assessments")
