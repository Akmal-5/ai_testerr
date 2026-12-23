from __future__ import annotations

from sqlalchemy import select

from app.models import Level, ProgrammingLanguage
from app.repositories.base import Repository


class ReferenceRepository(Repository):
    async def languages(self) -> list[ProgrammingLanguage]:
        return list(
            (await self.session.execute(select(ProgrammingLanguage).order_by(ProgrammingLanguage.id))).scalars()
        )

    async def levels(self) -> list[Level]:
        return list((await self.session.execute(select(Level).order_by(Level.rank, Level.id))).scalars())

    async def language(self, language_id: int) -> ProgrammingLanguage | None:
        return await self.session.get(ProgrammingLanguage, language_id)

    async def level(self, level_id: int) -> Level | None:
        return await self.session.get(Level, level_id)
