"""Event handlers for QuizCompleted / InterviewFinished (Observer): progress and skill map."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime

from app.db.uow import UnitOfWork
from app.domain.events import EventBus, InterviewFinished, QuizCompleted, TopicResult
from app.domain.spaced_repetition import ReviewState, update_review
from app.domain.topics import clean_label, topic_key
from app.models import TopicMastery

__all__ = ["register_handlers", "topic_key", "update_progress", "update_skill_map"]


async def update_progress(event: QuizCompleted, uow: UnitOfWork) -> None:
    """Best / average / last per (user, language, level) (B7, T5). No endless points sum."""
    row = await uow.progress.get_or_create(event.user_id, event.language_id, event.level_id)
    n = row.sessions_count
    row.avg_score = round((row.avg_score * n + event.total_score) / (n + 1), 3)
    row.best_score = max(row.best_score, event.total_score)
    row.last_score = event.total_score
    row.sessions_count = n + 1
    row.updated_at = datetime.now(UTC)


async def update_skill_map(event: QuizCompleted | InterviewFinished, uow: UnitOfWork) -> None:
    language = await uow.reference.language(event.language_id)
    lang_name = language.name if language else None
    grouped: dict[str, list[TopicResult]] = defaultdict(list)
    for result in event.topics:
        grouped[topic_key(result.topic, lang_name)].append(result)

    # Rows saved before the key got stricter ("Замыкания в Python") still match "замыкания":
    # look them up by the new key of their stored key and label, exact keys first.
    existing = await uow.skills.for_user(event.user_id, event.language_id)
    exact = {r.topic_key: r for r in existing}
    by_key: dict[str, TopicMastery] = dict(exact)
    for r in existing:
        by_key.setdefault(topic_key(r.topic_key, lang_name), r)
        by_key.setdefault(topic_key(r.topic, lang_name), r)

    now = datetime.now(UTC)
    for key, results in grouped.items():
        score = sum(r.score for r in results) / len(results)
        row = by_key.get(key)
        if row is None:
            row = await uow.skills.get_or_create(event.user_id, event.language_id, key, clean_label(results[0].topic))
            by_key[key] = exact[key] = row
        elif row.topic_key != key and key not in exact:
            exact.pop(row.topic_key, None)
            row.topic_key = key  # move the old row to the new key; history is kept
            exact[key] = row
        state, next_at = update_review(
            ReviewState(mastery=row.mastery, ease=row.ease, interval_days=row.interval_days, attempts=row.attempts),
            score,
            now,
        )
        row.mastery, row.ease, row.interval_days, row.attempts = (
            state.mastery,
            state.ease,
            state.interval_days,
            state.attempts,
        )
        row.last_score = round(score, 3)
        row.next_review_at = next_at
        row.updated_at = now


def register_handlers(bus: EventBus) -> None:
    bus.subscribe(QuizCompleted, update_progress)
    bus.subscribe(QuizCompleted, update_skill_map)
    bus.subscribe(InterviewFinished, update_skill_map)
