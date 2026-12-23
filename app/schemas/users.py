from __future__ import annotations

from datetime import datetime

from app.schemas.common import DTO


class UserShort(DTO):
    id: int
    username: str


class ProgressItem(DTO):
    language_id: int
    language: str
    level_id: int
    level: str
    sessions_count: int
    best_score: float
    avg_score: float
    last_score: float


class _ProfileBase(DTO):
    id: int
    username: str
    created_at: datetime
    followers_count: int
    following_count: int
    progress: list[ProgressItem]


class MyProfile(_ProfileBase):
    email: str


class PublicProfile(_ProfileBase):
    """No email here (H9)."""

    is_following: bool
