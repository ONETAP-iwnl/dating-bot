from datetime import datetime

from sqlalchemy import DateTime, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Все даты хранятся как timestamptz в UTC (раздел 9 ТЗ)
TZ = DateTime(timezone=True)


class Base(DeclarativeBase):
    pass


def created_at_column() -> Mapped[datetime]:
    return mapped_column(TZ, server_default=func.now(), nullable=False)
