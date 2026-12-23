from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Float, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.reference import Level, ProgrammingLanguage
from app.models.types import JSONType


class QuizSession(TimestampMixin, Base):
    __tablename__ = "quiz_sessions"
    __table_args__ = (Index("ix_quiz_sessions_user_status_evaluated", "user_id", "status", "evaluated_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    language_id: Mapped[int] = mapped_column(ForeignKey("programming_languages.id"))
    level_id: Mapped[int] = mapped_column(ForeignKey("levels.id"))
    status: Mapped[str] = mapped_column(String(20), index=True)
    total_score: Mapped[float | None] = mapped_column(Float, default=None)
    verdict: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    prompt_version: Mapped[str] = mapped_column(String(20), default="v1")
    started_at: Mapped[datetime | None] = mapped_column(default=None)
    evaluated_at: Mapped[datetime | None] = mapped_column(default=None)

    language: Mapped[ProgrammingLanguage] = relationship(lazy="raise")
    level: Mapped[Level] = relationship(lazy="raise")
    questions: Mapped[list[QuizQuestion]] = relationship(
        back_populates="session", order_by="QuizQuestion.position", lazy="raise", cascade="all, delete-orphan"
    )


class QuizQuestion(Base):
    __tablename__ = "quiz_questions"
    __table_args__ = (UniqueConstraint("session_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("quiz_sessions.id", ondelete="CASCADE"), index=True)
    position: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
    topic: Mapped[str] = mapped_column(String(120), default="")
    answer: Mapped[str | None] = mapped_column(Text, default=None)
    skipped: Mapped[bool] = mapped_column(default=False)
    score: Mapped[float | None] = mapped_column(Float, default=None)
    comment: Mapped[str | None] = mapped_column(Text, default=None)
    reference_answer: Mapped[str | None] = mapped_column(Text, default=None)

    session: Mapped[QuizSession] = relationship(back_populates="questions", lazy="raise")
