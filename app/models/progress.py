from __future__ import annotations

from datetime import datetime

from sqlalchemy import Float, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow


class UserProgress(Base):
    """Progress per (user, language, level) (B7). Stores best/average, not an endless points sum (T5)."""

    __tablename__ = "user_progress"
    __table_args__ = (UniqueConstraint("user_id", "language_id", "level_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    language_id: Mapped[int] = mapped_column(ForeignKey("programming_languages.id"))
    level_id: Mapped[int] = mapped_column(ForeignKey("levels.id"))
    sessions_count: Mapped[int] = mapped_column(default=0)
    best_score: Mapped[float] = mapped_column(Float, default=0.0)
    avg_score: Mapped[float] = mapped_column(Float, default=0.0)
    last_score: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
