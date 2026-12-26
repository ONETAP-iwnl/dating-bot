"""Feed cycles, seen incoming ratings, support tickets, broadcasts.

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column("profiles", sa.Column("feed_exhausted_at", TZ, nullable=True))
    op.add_column("profiles", sa.Column("feed_reset_at", TZ, nullable=True))
    op.add_column("interactions", sa.Column("seen_at", TZ, nullable=True))

    op.create_table(
        "tickets",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String(8), server_default="open", nullable=False),
        sa.Column("subject", sa.String(80), nullable=False),
        sa.Column("created_at", TZ, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", TZ, server_default=sa.func.now(), nullable=False),
        sa.Column("closed_at", TZ, nullable=True),
        sa.Column("closed_by", sa.BigInteger(), nullable=True),
        sa.CheckConstraint("status IN ('open', 'answered', 'closed')", name="ck_tickets_status"),
    )
    op.create_index("ix_tickets_status_updated", "tickets", ["status", "updated_at"])
    op.create_index("ix_tickets_user_status", "tickets", ["user_id", "status"])

    op.create_table(
        "ticket_messages",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "ticket_id",
            sa.BigInteger(),
            sa.ForeignKey("tickets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sender_id", sa.BigInteger(), nullable=False),
        sa.Column("is_staff", sa.Boolean(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", TZ, server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_ticket_messages_ticket", "ticket_messages", ["ticket_id", "id"])

    op.create_table(
        "broadcasts",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("admin_id", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("total", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", TZ, server_default=sa.func.now(), nullable=False),
    )

    # Первый откат делаем сразу при обновлении: все уже оценённые анкеты снова доступны,
    # а активным пользователям уходит уведомление «анкеты снова доступны» (его рассылает воркер).
    op.execute("UPDATE profiles SET feed_reset_at = now() WHERE status <> 'draft'")
    op.execute(
        """
        INSERT INTO outbox (user_id, type, payload)
        SELECT p.user_id, 'feed_refresh', '{}'::jsonb
        FROM profiles p
        JOIN users u ON u.id = p.user_id
        WHERE p.status = 'active'
          AND p.approved_at IS NOT NULL
          AND p.age > 0
          AND u.is_blocked_bot = false
        """
    )


def downgrade() -> None:
    op.drop_table("broadcasts")
    op.drop_index("ix_ticket_messages_ticket", table_name="ticket_messages")
    op.drop_table("ticket_messages")
    op.drop_index("ix_tickets_user_status", table_name="tickets")
    op.drop_index("ix_tickets_status_updated", table_name="tickets")
    op.drop_table("tickets")
    op.drop_column("interactions", "seen_at")
    op.drop_column("profiles", "feed_reset_at")
    op.drop_column("profiles", "feed_exhausted_at")
