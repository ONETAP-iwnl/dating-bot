"""Add profile event logs.

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "profile_logs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("event", sa.String(length=32), nullable=False),
        sa.Column("result", sa.String(length=32), nullable=False),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_profile_logs_user_id", "profile_logs", ["user_id"])
    op.create_index("ix_profile_logs_created", "profile_logs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_profile_logs_created", table_name="profile_logs")
    op.drop_index("ix_profile_logs_user_id", table_name="profile_logs")
    op.drop_table("profile_logs")
