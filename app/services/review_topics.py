"""What the model should know about the user's skill map before it writes questions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.db.uow import UnitOfWork

MAX_KNOWN_TOPICS = 60  # keeps the prompt short; weakest topics come first
MAX_DUE_TOPICS = 5


@dataclass(frozen=True)
class ReviewTopics:
    known: list[str]  # every label the user already has for this language
    due: list[str]  # next_review_at has come, weakest first
    weakest: list[str]  # lowest mastery among the rest

    def for_quiz(self) -> list[str]:
        """Due topics; if nothing is due, the 3 weakest."""
        return self.due[:MAX_DUE_TOPICS] or self.weakest[:3]

    def for_interview(self, limit: int = 3) -> list[str]:
        """Due topics first, then the weakest ones."""
        return [*self.due, *self.weakest][:limit]


async def load_review_topics(uow: UnitOfWork, user_id: int, language_id: int, now: datetime) -> ReviewTopics:
    rows = await uow.skills.for_user(user_id, language_id)  # mastery ascending
    due = [r.topic for r in await uow.skills.due(user_id, now, MAX_DUE_TOPICS, language_id)]
    weakest = [r.topic for r in rows if r.topic not in due][:MAX_DUE_TOPICS]
    return ReviewTopics(known=[r.topic for r in rows][:MAX_KNOWN_TOPICS], due=due, weakest=weakest)
