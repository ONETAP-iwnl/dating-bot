from datetime import date as date_type
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Date, ForeignKey, Identity, Index, Integer, SmallInteger, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TZ, Base, created_at_column


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    updated_by: Mapped[int | None] = mapped_column(BigInteger)
    updated_at: Mapped[datetime] = mapped_column(
        TZ, server_default=text("now()"), onupdate=text("now()"), nullable=False
    )


class UserActivity(Base):
    """Активность по дням: основа для DAU, WAU, MAU."""

    __tablename__ = "user_activity"

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    date: Mapped[date_type] = mapped_column(Date, primary_key=True)
    actions: Mapped[int] = mapped_column(Integer, server_default="1", nullable=False)


class DailyStat(Base):
    """Суточные срезы статистики, пишутся ночной задачей воркера."""

    __tablename__ = "daily_stats"

    date: Mapped[date_type] = mapped_column(Date, primary_key=True)
    metrics: Mapped[Any] = mapped_column(JSONB, nullable=False)


class Outbox(Base):
    """Исходящие сообщения. Ставятся в той же транзакции, что и оценка (раздел 9 ТЗ)."""

    __tablename__ = "outbox"
    __table_args__ = (
        Index("ix_outbox_status_send_after", "status", "send_after"),
        # Один ожидающий дайджест на пользователя (миграция 0002)
        Index(
            "uq_outbox_pending_digest",
            "user_id",
            unique=True,
            postgresql_where=text("type = 'digest' AND status = 'pending'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    payload: Mapped[Any] = mapped_column(JSONB, nullable=False)
    # pending, sent, failed
    status: Mapped[str] = mapped_column(String(8), server_default="pending", nullable=False)
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default="0", nullable=False)
    send_after: Mapped[datetime] = mapped_column(TZ, server_default=text("now()"), nullable=False)
    created_at: Mapped[datetime] = created_at_column()
