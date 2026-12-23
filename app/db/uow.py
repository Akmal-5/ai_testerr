"""Unit of Work: one transaction, all repositories share it (T3)."""

from __future__ import annotations

from types import TracebackType

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories.interview import InterviewRepository
from app.repositories.progress import ProgressRepository
from app.repositories.quiz import QuizRepository
from app.repositories.reference import ReferenceRepository
from app.repositories.skills import SkillRepository
from app.repositories.subscription import SubscriptionRepository
from app.repositories.user import PendingRegistrationRepository, RefreshTokenRepository, UserRepository


class UnitOfWork:
    session: AsyncSession

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    async def __aenter__(self) -> UnitOfWork:
        self.session = self._factory()
        s = self.session
        self.users = UserRepository(s)
        self.pending = PendingRegistrationRepository(s)
        self.refresh_tokens = RefreshTokenRepository(s)
        self.reference = ReferenceRepository(s)
        self.quizzes = QuizRepository(s)
        self.progress = ProgressRepository(s)
        self.subscriptions = SubscriptionRepository(s)
        self.skills = SkillRepository(s)
        self.interviews = InterviewRepository(s)
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        try:
            if exc_type is not None:
                await self.session.rollback()
        finally:
            await self.session.close()

    async def commit(self) -> None:
        await self.session.commit()

    async def rollback(self) -> None:
        await self.session.rollback()

    async def flush(self) -> None:
        await self.session.flush()

    @property
    def dialect(self) -> str:
        return self.session.bind.dialect.name if self.session.bind else ""
