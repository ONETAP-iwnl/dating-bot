import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TZ, Base, created_at_column


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('user', 'moderator', 'admin')", name="ck_users_role"),)

    # Telegram ID — первичный ключ, автоинкремент не нужен
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    username: Mapped[str | None] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(16), server_default="user", nullable=False)
    is_blocked_bot: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), nullable=False)
    created_at: Mapped[datetime] = created_at_column()
    last_active_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now(), nullable=False)


# Поиск по @username без учёта регистра
Index("ix_users_username_lower", func.lower(User.username))


class Profile(Base):
    __tablename__ = "profiles"
    __table_args__ = (
        CheckConstraint("gender IN ('male', 'female')", name="ck_profiles_gender"),
        CheckConstraint("looking_for IN ('male', 'female', 'any')", name="ck_profiles_looking_for"),
        CheckConstraint(
            "status IN ('draft', 'active', 'paused', 'shadow_banned', 'auto_hidden', 'deleted')",
            name="ck_profiles_status",
        ),
        # Основной фильтр ленты: только активные анкеты
        Index(
            "ix_profiles_feed",
            "gender",
            "looking_for",
            postgresql_where=text("status = 'active'"),
        ),
    )

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    gender: Mapped[str] = mapped_column(String(8), nullable=False)
    looking_for: Mapped[str] = mapped_column(String(8), nullable=False)
    nickname: Mapped[str] = mapped_column(String(32), nullable=False)
    age: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    group_name: Mapped[str] = mapped_column(String(32), nullable=False)
    # group_name в нижнем регистре без лишних пробелов: по нему сравнивают группы
    group_norm: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), server_default="draft", nullable=False)
    needs_review: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), nullable=False)
    views_count: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    # Когда анкету одобрили (модератор или автомодерация). Пока пусто, человек не оценивает
    # других и не виден в ленте
    approved_at: Mapped[datetime | None] = mapped_column(TZ)
    # Круги ленты (app/core/feed_cycle.py): когда человек долистал ленту до конца и когда
    # последний раз сделан «откат» — оценки старше этой даты не прячут анкету из ленты
    feed_exhausted_at: Mapped[datetime | None] = mapped_column(TZ)
    feed_reset_at: Mapped[datetime | None] = mapped_column(TZ)
    gender_changed_at: Mapped[datetime | None] = mapped_column(TZ)
    updated_at: Mapped[datetime] = mapped_column(
        TZ, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Photo(Base):
    __tablename__ = "photos"
    __table_args__ = (
        Index("ix_photos_user_position", "user_id", "position"),
        # Один и тот же файл у пользователя дважды не храним (среди неудалённых)
        Index(
            "uq_photos_user_sha256",
            "user_id",
            "sha256",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    path: Mapped[str] = mapped_column(String(255), nullable=False)
    thumb_path: Mapped[str | None] = mapped_column(String(255))
    tg_file_id: Mapped[str | None] = mapped_column(String(255))
    tg_file_unique_id: Mapped[str | None] = mapped_column(String(64))
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    phash: Mapped[str | None] = mapped_column(String(16))
    bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    height: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    created_at: Mapped[datetime] = created_at_column()
    deleted_at: Mapped[datetime | None] = mapped_column(TZ)
