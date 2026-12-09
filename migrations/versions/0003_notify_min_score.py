"""Уведомлять об оценках от 6 баллов (было от 1).

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Меняем только значение по умолчанию, которое никто не правил руками
    op.execute("UPDATE settings SET value = '6'::jsonb WHERE key = 'NOTIFY_MIN_SCORE' AND value = '1'::jsonb")


def downgrade() -> None:
    op.execute("UPDATE settings SET value = '1'::jsonb WHERE key = 'NOTIFY_MIN_SCORE' AND value = '6'::jsonb")
