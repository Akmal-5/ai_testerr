from __future__ import annotations

from fastapi import APIRouter

from app.core.deps import ContainerDep
from app.schemas.reference import LanguageOut, LevelOut

router = APIRouter(prefix="/reference", tags=["Reference"])


@router.get("/languages", response_model=list[LanguageOut])
async def languages(c: ContainerDep) -> list[LanguageOut]:
    return await c.reference.languages()


@router.get("/levels", response_model=list[LevelOut])
async def levels(c: ContainerDep) -> list[LevelOut]:
    return await c.reference.levels()
