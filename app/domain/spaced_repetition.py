"""SM-2 style review scheduling for the skill map (feature 3)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

# A weak answer brings the topic back the same day instead of tomorrow.
RELEARN_INTERVAL_DAYS = 0.25  # 6 hours
FIRST_INTERVAL_DAYS = 1.0
SECOND_INTERVAL_DAYS = 6.0


@dataclass
class ReviewState:
    mastery: float
    ease: float
    interval_days: float
    attempts: int


def update_review(state: ReviewState, score: float, now: datetime) -> tuple[ReviewState, datetime]:
    """score is 0..1. Mastery is an exponential moving average; the interval grows only on good answers.

    quality < 3 (score < 0.6): back in 6 hours. Good answers: 1 day -> 6 days -> interval * ease.
    """
    score = min(1.0, max(0.0, score))
    alpha = 0.5 if state.attempts == 0 else 0.35
    mastery = score if state.attempts == 0 else (1 - alpha) * state.mastery + alpha * score
    quality = score * 5  # SM-2 quality 0..5
    ease = max(1.3, state.ease + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02)))
    if quality < 3:
        interval = RELEARN_INTERVAL_DAYS
    elif state.interval_days < FIRST_INTERVAL_DAYS:
        interval = FIRST_INTERVAL_DAYS
    elif state.interval_days < SECOND_INTERVAL_DAYS:
        interval = SECOND_INTERVAL_DAYS
    else:
        interval = round(state.interval_days * ease, 1)
    new_state = ReviewState(
        mastery=round(mastery, 3), ease=round(ease, 3), interval_days=interval, attempts=state.attempts + 1
    )
    return new_state, now + timedelta(days=interval)
