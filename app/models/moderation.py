from datetime import datetime

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Identity, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TZ, Base, created_at_column


class Complaint(Base):
    __tablename__ = "complaints"
    __table_args__ = (
        CheckConstraint(
            "status IN ('new', 'in_progress', 'resolved_banned', 'dismissed')",
            name="ck_complaints_status",
        ),
        CheckConstraint(
            "reason IN ('spam', 'fake', 'abuse', 'minor', 'other')", name="ck_complaints_reason"
        ),
        # Одна открытая жалоба от одного человека на одну анкету
        Index(
            "uq_complaints_open",
            "reporter_id",
            "target_id",
            unique=True,
            postgresql_where=text("status IN ('new', 'in_progress')"),
        ),
        Index("ix_complaints_status_created", "status", "created_at"),
        Index("ix_complaints_target", "target_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    reporter_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    target_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(16), nullable=False)
    comment: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(16), server_default="new", nullable=False)
    # Закрепление за модератором на 15 минут (раздел 6.2 ТЗ)
    assigned_to: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    assigned_until: Mapped[datetime | None] = mapped_column(TZ)
    decided_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    decision_comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
    decided_at: Mapped[datetime | None] = mapped_column(TZ)


class ModerationAction(Base):
    """Журнал действий модераторов и админов. Только добавление, без правок и удалений."""

    __tablename__ = "moderation_actions"
    __table_args__ = (Index("ix_moderation_actions_target_created", "target_id", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    actor_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    # shadow_ban, shadow_unban, approve, dismiss_complaint, add_moderator, remove_moderator,
    # change_setting и т.д.
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    target_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    complaint_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("complaints.id"))
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class StaffMessage(Base):
    """Сообщение модератора или админа пользователю. Ответить на него нельзя."""

    __tablename__ = "staff_messages"
    __table_args__ = (Index("ix_staff_messages_user", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    sender_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = created_at_column()
    read_at: Mapped[datetime | None] = mapped_column(TZ)


class ProfileLog(Base):
    """История создания/изменения анкет и результатов автомодерации."""

    __tablename__ = "profile_logs"
    __table_args__ = (Index("ix_profile_logs_created", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    event: Mapped[str] = mapped_column(String(32), nullable=False)
    result: Mapped[str] = mapped_column(String(32), nullable=False)
    details: Mapped[str | None] = mapped_column(Text)
    snapshot: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created_at_column()
