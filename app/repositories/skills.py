from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models import TopicMastery
from app.repositories.base import Repository


class SkillRepository(Repository):
    async def get_or_create(self, user_id: int, language_id: int, topic_key: str, topic: str) -> TopicMastery:
        stmt = select(TopicMastery).where(
            TopicMastery.user_id == user_id,
            TopicMastery.language_id == language_id,
            TopicMastery.topic_key == topic_key,
        )
        row = (await self.session.execute(stmt)).scalar_one_or_none()
        if row is not None:
            return row
        try:
            async with self.session.begin_nested():
                row = TopicMastery(user_id=user_id, language_id=language_id, topic_key=topic_key, topic=topic)
                self.session.add(row)
        except IntegrityError:
            row = (await self.session.execute(stmt)).scalar_one()
        return row

    async def for_user(self, user_id: int, language_id: int | None = None) -> list[TopicMastery]:
        stmt = select(TopicMastery).where(TopicMastery.user_id == user_id)
        if language_id is not None:
            stmt = stmt.where(TopicMastery.language_id == language_id)
        stmt = stmt.order_by(TopicMastery.mastery.asc(), TopicMastery.topic)
        return list((await self.session.execute(stmt)).scalars())

    async def due(self, user_id: int, now: datetime, limit: int, language_id: int | None = None) -> list[TopicMastery]:
        stmt = select(TopicMastery).where(TopicMastery.user_id == user_id, TopicMastery.next_review_at <= now)
        if language_id is not None:
            stmt = stmt.where(TopicMastery.language_id == language_id)
        stmt = stmt.order_by(TopicMastery.mastery.asc(), TopicMastery.next_review_at).limit(limit)
        return list((await self.session.execute(stmt)).scalars())

    async def avg_mastery_by_users(self, user_ids: list[int], language_id: int) -> dict[int, tuple[float, int]]:
        stmt = (
            select(TopicMastery.user_id, func.avg(TopicMastery.mastery), func.count())
            .where(TopicMastery.user_id.in_(user_ids), TopicMastery.language_id == language_id)
            .group_by(TopicMastery.user_id)
        )
        return {uid: (float(avg or 0), int(cnt)) for uid, avg, cnt in (await self.session.execute(stmt)).all()}
