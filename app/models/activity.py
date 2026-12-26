from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TZ, Base, created_at_column


class Interaction(Base):
    """Оценка или пропуск. На пару «кто → кого» ровно одна запись (раздел 5.1 ТЗ)."""

    __tablename__ = "interactions"
    __table_args__ = (
        UniqueConstraint("viewer_id", "target_id", name="uq_interactions_pair"),
        CheckConstraint("kind IN ('rate', 'skip')", name="ck_interactions_kind"),
        CheckConstraint("score BETWEEN 1 AND 10", name="ck_interactions_score_range"),
        CheckConstraint(
            "(kind = 'rate' AND score IS NOT NULL) OR (kind = 'skip' AND score IS NULL)",
            name="ck_interactions_kind_score",
        ),
        CheckConstraint("viewer_id <> target_id", name="ck_interactions_not_self"),
        # Входящие оценки адресата
        Index("ix_interactions_target_created", "target_id", "created_at"),
        # Фильтр ленты: что зритель уже оценил или пропустил
        Index("ix_interactions_viewer_created", "viewer_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    viewer_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    target_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    score: Mapped[int | None] = mapped_column(SmallInteger)
    # Оценка поставлена из теневого бана: никому не доставляется (раздел 6.4 ТЗ)
    muted: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), nullable=False)
    # Сообщение, прикреплённое к оценке («💌 Написать»)
    message: Mapped[str | None] = mapped_column(Text)
    delivered_at: Mapped[datetime | None] = mapped_column(TZ)
    # Адресат открыл карточку из «Мне поставили оценки»: в списке она больше не показывается
    seen_at: Mapped[datetime | None] = mapped_column(TZ)
    created_at: Mapped[datetime] = created_at_column()


class Match(Base):
    """Взаимная симпатия. Идентификаторы упорядочены: user_a < user_b."""

    __tablename__ = "matches"
    __table_args__ = (CheckConstraint("user_a < user_b", name="ck_matches_order"),)

    user_a: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    user_b: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = created_at_column()
