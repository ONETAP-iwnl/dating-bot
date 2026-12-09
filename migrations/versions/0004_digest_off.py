"""Дайджест оценок выключен по умолчанию: уведомление приходит сразу.

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Меняем только значение по умолчанию, которое никто не правил руками
    op.execute("UPDATE settings SET value = '0'::jsonb WHERE key = 'DIGEST_INTERVAL_MIN' AND value = '10'::jsonb")


def downgrade() -> None:
    op.execute("UPDATE settings SET value = '10'::jsonb WHERE key = 'DIGEST_INTERVAL_MIN' AND value = '0'::jsonb")
