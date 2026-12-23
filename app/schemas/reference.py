from __future__ import annotations

from app.schemas.common import DTO


class LanguageOut(DTO):
    id: int
    name: str


class LevelOut(DTO):
    id: int
    name: str
