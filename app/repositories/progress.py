from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import Level, ProgrammingLanguage, UserProgress
from app.repositories.base import Repository


class ProgressRepository(Repository):
    async def get_for_update(self, user_id: int, language_id: int, level_id: int) -> UserProgress | None:
        stmt = select(UserProgress).where(
            UserProgress.user_id == user_id,
            UserProgress.language_id == language_id,
            UserProgress.level_id == level_id,
        )
        if self.dialect in ("postgresql", "mysql", "mariadb"):
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get(self, user_id: int, language_id: int, level_id: int) -> UserProgress | None:
        stmt = select(UserProgress).where(
            UserProgress.user_id == user_id,
            UserProgress.language_id == language_id,
            UserProgress.level_id == level_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_or_create(self, user_id: int, language_id: int, level_id: int) -> UserProgress:
        """Race-safe upsert: insert inside a savepoint, on unique violation read the winner's row."""
        row = await self.get_for_update(user_id, language_id, level_id)
        if row is not None:
            return row
        try:
            async with self.session.begin_nested():
                row = UserProgress(user_id=user_id, language_id=language_id, level_id=level_id)
                self.session.add(row)
        except IntegrityError:
            row = await self.get_for_update(user_id, language_id, level_id)
            assert row is not None
        return row

    async def list_for_user(self, user_id: int) -> list[tuple[UserProgress, str, str]]:
        stmt = (
            select(UserProgress, ProgrammingLanguage.name, Level.name)
            .join(ProgrammingLanguage, ProgrammingLanguage.id == UserProgress.language_id)
            .join(Level, Level.id == UserProgress.level_id)
            .where(UserProgress.user_id == user_id)
            .order_by(ProgrammingLanguage.id, Level.rank)
        )
        return [(p, lang, lvl) for p, lang, lvl in (await self.session.execute(stmt)).all()]

    async def best_by_users(self, user_ids: list[int], language_id: int) -> dict[int, float]:
        stmt = select(UserProgress.user_id, UserProgress.best_score).where(
            UserProgress.user_id.in_(user_ids), UserProgress.language_id == language_id
        )
        result: dict[int, float] = {}
        for uid, best in (await self.session.execute(stmt)).all():
            result[uid] = max(result.get(uid, 0.0), best)
        return result
