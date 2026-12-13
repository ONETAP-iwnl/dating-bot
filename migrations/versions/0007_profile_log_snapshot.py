"""Store full profile snapshot in profile logs.

Revision ID: 0007
Revises: 0006
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("profile_logs", sa.Column("snapshot", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("profile_logs", "snapshot")
