"""Interview engine rules (feature 1): difficulty policies (Strategy) and the turn decision rules."""

from __future__ import annotations

from enum import StrEnum
from typing import Protocol

RUBRIC_AXES = ("correctness", "depth", "tradeoffs", "clarity")
MAX_FOLLOW_UPS_PER_TOPIC = 2


class InterviewStatus(StrEnum):
    AWAITING_ANSWER = "AWAITING_ANSWER"
    EVALUATING = "EVALUATING"
    FINISHED = "FINISHED"
    EXPIRED = "EXPIRED"


class InterviewMode(StrEnum):
    TRAINING = "training"  # feedback after every answer
    EXAM = "exam"  # feedback only at the end


def rubric_score(rubric: dict[str, int]) -> float:
    """0..1 from four 0..5 axes."""
    return round(sum(rubric.get(a, 0) for a in RUBRIC_AXES) / (5 * len(RUBRIC_AXES)), 3)


class DifficultyPolicy(Protocol):
    name: str

    def next_difficulty(self, current: int, last_score: float) -> int: ...


class AdaptivePolicy:
    name = "adaptive"

    def next_difficulty(self, current: int, last_score: float) -> int:
        if last_score >= 0.75:
            return min(5, current + 1)
        if last_score < 0.4:
            return max(1, current - 1)
        return current


class SteadyPolicy:
    name = "steady"

    def next_difficulty(self, current: int, last_score: float) -> int:
        return current


POLICIES: dict[str, DifficultyPolicy] = {p.name: p for p in (AdaptivePolicy(), SteadyPolicy())}

LEVEL_BASE_DIFFICULTY = {"junior": 2, "middle": 3, "senior": 4}
