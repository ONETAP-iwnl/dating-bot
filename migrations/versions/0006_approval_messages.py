"""Approval gate, message attached to a rating, staff messages.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    # Одобрение анкеты. Все уже созданные анкеты считаем одобренными, чтобы никого не заблокировать.
    op.add_column("profiles", sa.Column("approved_at", TZ, nullable=True))
    op.execute("UPDATE profiles SET approved_at = now() WHERE status <> 'draft'")

    # Сообщение, которое человек прикрепил к оценке («💌 Написать»)
    op.add_column("interactions", sa.Column("message", sa.Text(), nullable=True))

    # Сообщения модератора или админа пользователю (в одну сторону)
    op.create_table(
        "staff_messages",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("sender_id", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", TZ, server_default=sa.func.now(), nullable=False),
        sa.Column("read_at", TZ, nullable=True),
    )
    op.create_index("ix_staff_messages_user", "staff_messages", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_staff_messages_user", table_name="staff_messages")
    op.drop_table("staff_messages")
    op.drop_column("interactions", "message")
    op.drop_column("profiles", "approved_at")
