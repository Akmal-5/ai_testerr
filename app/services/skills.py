"""Skill map, Readiness Score, Daily Drill and leaderboard among subscriptions (feature 3)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import func, select

from app.core.exceptions import NotFoundError
from app.db.uow import UnitOfWork
from app.domain.interview_policy import InterviewStatus
from app.domain.readiness import ReadinessInput, ReadinessStrategy, WeightedReadiness
from app.models import InterviewSession, TopicMastery, User
from app.schemas.skills import DrillOut, LeaderboardEntry, ReadinessOut, SkillOut


def _skill_out(row: TopicMastery, now: datetime) -> SkillOut:
    return SkillOut(
        language_id=row.language_id,
        topic=row.topic,
        mastery=round(row.mastery * 100),
        attempts=row.attempts,
        last_score=row.last_score,
        next_review_at=row.next_review_at,
        due=row.next_review_at <= now,
    )


class SkillService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork], strategy: ReadinessStrategy | None = None) -> None:
        self._uow = uow_factory
        self._strategy = strategy or WeightedReadiness()

    async def skills(self, user_id: int, language_id: int | None) -> list[SkillOut]:
        now = datetime.now(UTC)
        async with self._uow() as uow:
            return [_skill_out(r, now) for r in await uow.skills.for_user(user_id, language_id)]

    async def readiness(self, user_id: int, language_id: int, level_id: int) -> ReadinessOut:
        async with self._uow() as uow:
            language = await uow.reference.language(language_id)
            level = await uow.reference.level(level_id)
            if language is None or level is None:
                raise NotFoundError("Язык или уровень не найден")
            progress = await uow.progress.get(user_id, language_id, level_id)
            skills = await uow.skills.for_user(user_id, language_id)
            interview_avg = await uow.session.scalar(
                select(func.avg(InterviewSession.overall_score)).where(
                    InterviewSession.user_id == user_id,
                    InterviewSession.language_id == language_id,
                    InterviewSession.level_id == level_id,
                    InterviewSession.status == InterviewStatus.FINISHED.value,
                )
            )
        data = ReadinessInput(
            best_score=progress.best_score if progress else 0.0,
            avg_score=progress.avg_score if progress else 0.0,
            sessions=progress.sessions_count if progress else 0,
            mastery_avg=(sum(s.mastery for s in skills) / len(skills)) if skills else 0.0,
            topics_known=len(skills),
            interview_avg=float(interview_avg) if interview_avg is not None else None,
        )
        result = self._strategy.compute(data)
        return ReadinessOut(
            language_id=language.id,
            language=language.name,
            level_id=level.id,
            level=level.name,
            percent=result.percent,
            label=result.label,
            components=result.components,
            best_score=round(data.best_score, 2),
            avg_score=round(data.avg_score, 2),
            sessions=data.sessions,
            topics_known=data.topics_known,
            weakest_topics=[s.topic for s in skills[:5]],
        )

    async def drill_today(self, user_id: int, language_id: int | None, limit: int = 5) -> DrillOut:
        now = datetime.now(UTC)
        async with self._uow() as uow:
            due = await uow.skills.due(user_id, now, limit, language_id)
            upcoming = None
            weakest: list[TopicMastery] = []
            if not due:
                rows = await uow.skills.for_user(user_id, language_id)  # weakest first
                upcoming = min((r.next_review_at for r in rows), default=None)
                weakest = rows[:limit]
        if due:
            tip = "Повторите эти темы: короткий квиз по ним обновит карту навыков."
        elif weakest:
            tip = "Сейчас повторять нечего. Можно подтянуть самые слабые темы, не дожидаясь срока."
        else:
            tip = "Повторять пока нечего. Пройдите квиз, чтобы карта навыков пополнилась."
        return DrillOut(
            due_count=len(due),
            topics=[_skill_out(r, now) for r in due],
            next_review_at=upcoming,
            tip=tip,
            weakest=[_skill_out(r, now) for r in weakest],
        )

    async def leaderboard(self, user_id: int, language_id: int, limit: int = 20) -> list[LeaderboardEntry]:
        async with self._uow() as uow:
            if await uow.reference.language(language_id) is None:
                raise NotFoundError("Язык программирования не найден")
            ids = [user_id, *await uow.subscriptions.following_ids(user_id)]
            users = {
                u.id: u.username for u in (await uow.session.execute(select(User).where(User.id.in_(ids)))).scalars()
            }
            best = await uow.progress.best_by_users(ids, language_id)
            mastery = await uow.skills.avg_mastery_by_users(ids, language_id)
        rows = sorted(
            ids,
            key=lambda uid: (-best.get(uid, 0.0), -mastery.get(uid, (0.0, 0))[0], users.get(uid, "")),
        )[:limit]
        return [
            LeaderboardEntry(
                rank=i,
                user_id=uid,
                username=users.get(uid, "?"),
                best_score=round(best.get(uid, 0.0), 2),
                mastery=round(mastery.get(uid, (0.0, 0))[0] * 100),
                is_me=uid == user_id,
            )
            for i, uid in enumerate(rows, 1)
        ]
