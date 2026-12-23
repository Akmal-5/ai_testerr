from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.models import InterviewSession
from app.repositories.base import Repository


class InterviewRepository(Repository):
    def add(self, interview: InterviewSession) -> None:
        self.session.add(interview)

    async def get(self, interview_id: int, *, for_update: bool = False) -> InterviewSession | None:
        stmt = (
            select(InterviewSession)
            .where(InterviewSession.id == interview_id)
            .options(
                selectinload(InterviewSession.turns),
                selectinload(InterviewSession.language),
                selectinload(InterviewSession.level),
            )
        )
        if for_update and self.dialect == "postgresql":
            stmt = stmt.with_for_update(of=InterviewSession)
        elif for_update and self.dialect in ("mysql", "mariadb"):
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def count_created_since(self, user_id: int, since: datetime) -> int:
        stmt = (
            select(func.count())
            .select_from(InterviewSession)
            .where(InterviewSession.user_id == user_id, InterviewSession.created_at >= since)
        )
        return int(await self.session.scalar(stmt) or 0)

    async def list_for_user(self, user_id: int, *, limit: int, offset: int) -> tuple[list[InterviewSession], int]:
        cond = InterviewSession.user_id == user_id
        total = await self.session.scalar(select(func.count()).select_from(InterviewSession).where(cond))
        stmt = (
            select(InterviewSession)
            .where(cond)
            .options(selectinload(InterviewSession.language), selectinload(InterviewSession.level))
            .order_by(InterviewSession.created_at.desc(), InterviewSession.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self.session.execute(stmt)).scalars()), int(total or 0)
