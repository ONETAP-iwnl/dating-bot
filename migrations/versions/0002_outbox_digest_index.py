"""Уникальный индекс: у пользователя не больше одного ожидающего дайджеста

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-09

Нужен, чтобы быстрые оценки склеивались в одно уведомление «Тебе поставили N оценок»:
вставка дайджеста при конфликте увеличивает счётчик в уже существующей строке.
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "uq_outbox_pending_digest",
        "outbox",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("type = 'digest' AND status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index("uq_outbox_pending_digest", table_name="outbox")
