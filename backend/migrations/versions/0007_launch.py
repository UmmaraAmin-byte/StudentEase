"""email links, terms, payments and closed accounts

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

NEW_IN_USERS = ("email_confirmed_at", "terms_accepted_at", "paid_until", "closed_at")


def _record() -> tuple[sa.Column, sa.Column]:
    return (
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )


def _choice(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=20)


def upgrade() -> None:
    for name in NEW_IN_USERS:
        op.add_column("users", sa.Column(name, sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("terms_version", sa.String(length=20), nullable=True))
    op.add_column(
        "consents",
        sa.Column("free_key", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.create_table(
        "email_links",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", _choice("purpose", "confirm", "reset"), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        *_record(),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_email_links_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_links")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_email_links_token_hash")),
    )
    op.create_index(op.f("ix_email_links_user_id"), "email_links", ["user_id"])
    op.create_table(
        "payments",
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("tracker", sa.String(length=80), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("days", sa.Integer(), nullable=False),
        sa.Column("environment", sa.String(length=20), nullable=False),
        sa.Column("status", _choice("status", "started", "paid"), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        *_record(),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_payments_user_id"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payments")),
        sa.UniqueConstraint("tracker", name=op.f("uq_payments_tracker")),
    )
    op.create_index(op.f("ix_payments_user_id"), "payments", ["user_id"])


def downgrade() -> None:
    op.drop_table("payments")
    op.drop_table("email_links")
    op.drop_column("consents", "free_key")
    op.drop_column("users", "terms_version")
    for name in NEW_IN_USERS:
        op.drop_column("users", name)
