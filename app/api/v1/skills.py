from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from app.core.deps import ContainerDep, CurrentUser
from app.schemas.skills import DrillOut, LeaderboardEntry, ReadinessOut, SkillOut

router = APIRouter(tags=["Skills"])
LangQ = Annotated[int | None, Query(gt=0)]


@router.get("/me/skills", response_model=list[SkillOut], summary="Карта навыков: темы от слабых к сильным")
async def skills(user: CurrentUser, c: ContainerDep, language_id: LangQ = None) -> list[SkillOut]:
    return await c.skills.skills(user.id, language_id)


@router.get("/me/readiness", response_model=ReadinessOut, summary="Readiness Score для языка и уровня")
async def readiness(
    user: CurrentUser, c: ContainerDep, language_id: Annotated[int, Query(gt=0)], level_id: Annotated[int, Query(gt=0)]
) -> ReadinessOut:
    return await c.skills.readiness(user.id, language_id, level_id)


@router.get("/drill/today", response_model=DrillOut, summary="Темы на повторение сегодня")
async def drill(user: CurrentUser, c: ContainerDep, language_id: LangQ = None) -> DrillOut:
    return await c.skills.drill_today(user.id, language_id)


@router.get("/leaderboard", response_model=list[LeaderboardEntry], summary="Лидерборд: я и мои подписки")
async def leaderboard(
    user: CurrentUser, c: ContainerDep, language_id: Annotated[int, Query(gt=0)]
) -> list[LeaderboardEntry]:
    return await c.skills.leaderboard(user.id, language_id)
