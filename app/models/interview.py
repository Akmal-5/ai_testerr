from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Float, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.reference import Level, ProgrammingLanguage
from app.models.types import JSONType


class InterviewSession(TimestampMixin, Base):
    """Adaptive interview (feature 1): a dialogue of turns with follow-up questions."""

    __tablename__ = "interview_sessions"
    __table_args__ = (Index("ix_interview_sessions_user_status", "user_id", "status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    language_id: Mapped[int] = mapped_column(ForeignKey("programming_languages.id"))
    level_id: Mapped[int] = mapped_column(ForeignKey("levels.id"))
    mode: Mapped[str] = mapped_column(String(20))  # training | exam
    policy: Mapped[str] = mapped_column(String(20))  # adaptive | steady
    status: Mapped[str] = mapped_column(String(20))  # IN_PROGRESS | AWAITING_ANSWER... see domain
    max_turns: Mapped[int]
    tokens_used: Mapped[int] = mapped_column(default=0)
    current_difficulty: Mapped[int] = mapped_column(default=3)
    overall_score: Mapped[float | None] = mapped_column(Float, default=None)
    rubric_avg: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    verdict: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)

    language: Mapped[ProgrammingLanguage] = relationship(lazy="raise")
    level: Mapped[Level] = relationship(lazy="raise")
    turns: Mapped[list[InterviewTurn]] = relationship(
        back_populates="session", order_by="InterviewTurn.index", lazy="raise", cascade="all, delete-orphan"
    )


class InterviewTurn(Base):
    __tablename__ = "interview_turns"
    __table_args__ = (UniqueConstraint("session_id", "index"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("interview_sessions.id", ondelete="CASCADE"), index=True)
    index: Mapped[int]
    parent_turn_id: Mapped[int | None] = mapped_column(ForeignKey("interview_turns.id"), default=None)
    kind: Mapped[str] = mapped_column(String(20))  # main | follow_up
    topic: Mapped[str] = mapped_column(String(120), default="")
    difficulty: Mapped[int] = mapped_column(default=3)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text, default=None)
    skipped: Mapped[bool] = mapped_column(default=False)
    rubric: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    score: Mapped[float | None] = mapped_column(Float, default=None)
    feedback: Mapped[str | None] = mapped_column(Text, default=None)
    reference_answer: Mapped[str | None] = mapped_column(Text, default=None)
    answered_at: Mapped[datetime | None] = mapped_column(default=None)

    session: Mapped[InterviewSession] = relationship(back_populates="turns", lazy="raise")
