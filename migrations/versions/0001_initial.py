"""Начальная схема: все таблицы из раздела 9 ТЗ

Revision ID: 0001
Revises:
Create Date: 2026-12-08
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
NOW = sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("username", sa.String(64)),
        sa.Column("role", sa.String(16), server_default="user", nullable=False),
        sa.Column("is_blocked_bot", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", TZ, server_default=NOW, nullable=False),
        sa.Column("last_active_at", TZ, server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("role IN ('user', 'moderator', 'admin')", name="ck_users_role"),
    )
    op.create_index("ix_users_username_lower", "users", [sa.text("lower(username)")])

    op.create_table(
        "profiles",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("gender", sa.String(8), nullable=False),
        sa.Column("looking_for", sa.String(8), nullable=False),
        sa.Column("nickname", sa.String(32), nullable=False),
        sa.Column("age", sa.SmallInteger(), nullable=False),
        sa.Column("group_name", sa.String(32), nullable=False),
        sa.Column("group_norm", sa.String(32), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("status", sa.String(16), server_default="draft", nullable=False),
        sa.Column("needs_review", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("views_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("gender_changed_at", TZ),
        sa.Column("updated_at", TZ, server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("user_id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.CheckConstraint("gender IN ('male', 'female')", name="ck_profiles_gender"),
        sa.CheckConstraint(
            "looking_for IN ('male', 'female', 'any')", name="ck_profiles_looking_for"
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'paused', 'shadow_banned', 'auto_hidden', 'deleted')",
            name="ck_profiles_status",
        ),
    )
    op.create_index("ix_profiles_group_norm", "profiles", ["group_norm"])
    op.create_index(
        "ix_profiles_feed",
        "profiles",
        ["gender", "looking_for"],
        postgresql_where=sa.text("status = 'active'"),
    )

    op.create_table(
        "photos",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("path", sa.String(255), nullable=False),
        sa.Column("thumb_path", sa.String(255)),
        sa.Column("tg_file_id", sa.String(255)),
        sa.Column("tg_file_unique_id", sa.String(64)),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("phash", sa.String(16)),
        sa.Column("bytes", sa.Integer(), nullable=False),
        sa.Column("width", sa.SmallInteger(), nullable=False),
        sa.Column("height", sa.SmallInteger(), nullable=False),
        sa.Column("created_at", TZ, server_default=NOW, nullable=False),
        sa.Column("deleted_at", TZ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_photos_user_position", "photos", ["user_id", "position"])
    op.create_index(
        "uq_photos_user_sha256",
        "photos",
        ["user_id", "sha256"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    op.create_table(
        "interactions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("viewer_id", sa.BigInteger(), nullable=False),
        sa.Column("target_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("score", sa.SmallInteger()),
        sa.Column("muted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("delivered_at", TZ),
        sa.Column("created_at", TZ, server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["viewer_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("viewer_id", "target_id", name="uq_interactions_pair"),
        sa.CheckConstraint("kind IN ('rate', 'skip')", name="ck_interactions_kind"),
        sa.CheckConstraint("score BETWEEN 1 AND 10", name="ck_interactions_score_range"),
        sa.CheckConstraint(
            "(kind = 'rate' AND score IS NOT NULL) OR (kind = 'skip' AND score IS NULL)",
            name="ck_interactions_kind_score",
        ),
        sa.CheckConstraint("viewer_id <> target_id", name="ck_interactions_not_self"),
    )
    op.create_index("ix_interactions_target_created", "interactions", ["target_id", "created_at"])
    op.create_index("ix_interactions_viewer_created", "interactions", ["viewer_id", "created_at"])

    op.create_table(
        "matches",
        sa.Column("user_a", sa.BigInteger(), nullable=False),
        sa.Column("user_b", sa.BigInteger(), nullable=False),
        sa.Column("created_at", TZ, server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("user_a", "user_b"),
        sa.ForeignKeyConstraint(["user_a"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_b"], ["users.id"], ondelete="CASCADE"),
        sa.CheckConstraint("user_a < user_b", name="ck_matches_order"),
    )

    op.create_table(
        "complaints",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("reporter_id", sa.BigInteger(), nullable=False),
        sa.Column("target_id", sa.BigInteger(), nullable=False),
        sa.Column("reason", sa.String(16), nullable=False),
        sa.Column("comment", sa.String(300)),
        sa.Column("status", sa.String(16), server_default="new", nullable=False),
        sa.Column("assigned_to", sa.BigInteger()),
        sa.Column("assigned_until", TZ),
        sa.Column("decided_by", sa.BigInteger()),
        sa.Column("decision_comment", sa.Text()),
        sa.Column("created_at", TZ, server_default=NOW, nullable=False),
        sa.Column("decided_at", TZ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["reporter_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["target_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["assigned_to"], ["users.id"]),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"]),
        sa.CheckConstraint(
            "status IN ('new', 'in_progress', 'resolved_banned', 'dismissed')",
            name="ck_complaints_status",
        ),
        sa.CheckConstraint(
            "reason IN ('spam', 'fake', 'abuse', 'minor', 'other')", name="ck_complaints_reason"
        ),
    )
    op.create_index(
        "uq_complaints_open",
        "complaints",
        ["reporter_id", "target_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('new', 'in_progress')"),
    )
    op.create_index("ix_complaints_status_created", "complaints", ["status", "created_at"])
    op.create_index("ix_complaints_target", "complaints", ["target_id"])

    op.create_table(
        "moderation_actions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("actor_id", sa.BigInteger(), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("target_id", sa.BigInteger()),
        sa.Column("complaint_id", sa.BigInteger()),
        sa.Column("comment", sa.Text()),
        sa.Column("created_at", TZ, server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["target_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"]),
    )
    op.create_index(
        "ix_moderation_actions_target_created", "moderation_actions", ["target_id", "created_at"]
    )

    # Журнал неизменяем: запрещаем UPDATE и DELETE на уровне БД (раздел 9 ТЗ)
    op.execute(
        """
        CREATE FUNCTION moderation_actions_immutable() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'moderation_actions is append-only';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER moderation_actions_no_change
        BEFORE UPDATE OR DELETE ON moderation_actions
        FOR EACH ROW EXECUTE FUNCTION moderation_actions_immutable()
        """
    )

    op.create_table(
        "settings",
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("updated_by", sa.BigInteger()),
        sa.Column("updated_at", TZ, server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )

    op.create_table(
        "user_activity",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("actions", sa.Integer(), server_default="1", nullable=False),
        sa.PrimaryKeyConstraint("user_id", "date"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )

    op.create_table(
        "daily_stats",
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("metrics", postgresql.JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("date"),
    )

    op.create_table(
        "outbox",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(8), server_default="pending", nullable=False),
        sa.Column("attempts", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("send_after", TZ, server_default=NOW, nullable=False),
        sa.Column("created_at", TZ, server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_outbox_status_send_after", "outbox", ["status", "send_after"])


def downgrade() -> None:
    op.drop_table("outbox")
    op.drop_table("daily_stats")
    op.drop_table("user_activity")
    op.drop_table("settings")
    op.execute("DROP TRIGGER IF EXISTS moderation_actions_no_change ON moderation_actions")
    op.drop_table("moderation_actions")
    op.execute("DROP FUNCTION IF EXISTS moderation_actions_immutable()")
    op.drop_table("complaints")
    op.drop_table("matches")
    op.drop_table("interactions")
    op.drop_table("photos")
    op.drop_table("profiles")
    op.drop_table("users")
