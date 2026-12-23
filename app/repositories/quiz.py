from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import selectinload

from app.domain.quiz_state import QuizStatus
from app.models import QuizQuestion, QuizSession
from app.repositories.base import Repository


class QuizRepository(Repository):
    def add(self, quiz: QuizSession) -> None:
        self.session.add(quiz)

    async def get(
        self, session_id: int, *, with_questions: bool = True, for_update: bool = False
    ) -> QuizSession | None:
        stmt = (
            select(QuizSession)
            .where(QuizSession.id == session_id)
            .options(selectinload(QuizSession.language), selectinload(QuizSession.level))
        )
        if with_questions:
            stmt = stmt.options(selectinload(QuizSession.questions))
        if for_update and self.dialect == "postgresql":
            stmt = stmt.with_for_update(of=QuizSession)
        elif for_update and self.dialect in ("mysql", "mariadb"):
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def count_created_since(self, user_id: int, since: datetime) -> int:
        stmt = (
            select(func.count())
            .select_from(QuizSession)
            .where(QuizSession.user_id == user_id, QuizSession.created_at >= since)
        )
        return int(await self.session.scalar(stmt) or 0)

    async def recent_question_texts(self, user_id: int, language_id: int, level_id: int, limit: int) -> list[str]:
        stmt = (
            select(QuizQuestion.text)
            .join(QuizSession, QuizSession.id == QuizQuestion.session_id)
            .where(
                QuizSession.user_id == user_id,
                QuizSession.language_id == language_id,
                QuizSession.level_id == level_id,
            )
            .order_by(QuizSession.created_at.desc(), QuizQuestion.position)
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).scalars())

    async def history(self, user_id: int, *, limit: int, offset: int) -> tuple[list[QuizSession], int]:
        cond = (QuizSession.user_id == user_id, QuizSession.status == QuizStatus.EVALUATED.value)
        total = await self.session.scalar(select(func.count()).select_from(QuizSession).where(*cond))
        stmt = (
            select(QuizSession)
            .where(*cond)
            .options(selectinload(QuizSession.language), selectinload(QuizSession.level))
            .order_by(QuizSession.evaluated_at.desc(), QuizSession.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self.session.execute(stmt)).scalars()), int(total or 0)

    async def expire_stale(self, user_id: int, older_than: datetime) -> int:
        stmt = (
            update(QuizSession)
            .where(
                QuizSession.user_id == user_id,
                QuizSession.status.in_([QuizStatus.CREATED.value, QuizStatus.IN_PROGRESS.value]),
                QuizSession.created_at < older_than,
            )
            .values(status=QuizStatus.EXPIRED.value)
        )
        return (await self.session.execute(stmt)).rowcount or 0
