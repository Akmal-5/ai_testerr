from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.schemas.common import DTO


class SkillOut(DTO):
    language_id: int
    topic: str
    mastery: int  # percent
    attempts: int
    last_score: float
    next_review_at: datetime
    due: bool


class ReadinessOut(DTO):
    language_id: int
    language: str
    level_id: int
    level: str
    percent: int
    label: str
    components: dict[str, float]
    best_score: float
    avg_score: float
    sessions: int
    topics_known: int
    weakest_topics: list[str]


class DrillOut(DTO):
    due_count: int
    topics: list[SkillOut]
    next_review_at: datetime | None
    tip: str
    # Filled only when nothing is due: the weakest topics, to offer "train the weak ones" instead of an empty screen.
    weakest: list[SkillOut] = Field(default_factory=list)


class LeaderboardEntry(DTO):
    rank: int
    user_id: int
    username: str
    best_score: float
    mastery: int
    is_me: bool
