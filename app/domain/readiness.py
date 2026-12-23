"""Readiness Score strategies (feature 3, Strategy pattern)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ReadinessInput:
    best_score: float  # 0..10 best quiz at this level
    avg_score: float  # 0..10
    sessions: int
    mastery_avg: float  # 0..1 across known topics
    topics_known: int
    interview_avg: float | None  # 0..10 adaptive interviews at this level


@dataclass(frozen=True)
class Readiness:
    percent: int
    label: str
    components: dict[str, float]


class ReadinessStrategy(Protocol):
    def compute(self, data: ReadinessInput) -> Readiness: ...


class WeightedReadiness:
    """Average results weigh more than the best one; few sessions and narrow topic coverage are penalised."""

    TARGET_TOPICS = 12

    def compute(self, data: ReadinessInput) -> Readiness:
        if data.sessions == 0 and data.topics_known == 0 and data.interview_avg is None:
            return Readiness(0, "нет данных", {})
        quiz = (0.65 * data.avg_score + 0.35 * data.best_score) / 10
        coverage = min(1.0, data.topics_known / self.TARGET_TOPICS)
        mastery = data.mastery_avg * (0.5 + 0.5 * coverage)
        interview = (data.interview_avg / 10) if data.interview_avg is not None else None
        parts = {"quiz": round(quiz, 3), "mastery": round(mastery, 3)}
        if interview is not None:
            parts["interview"] = round(interview, 3)
            value = 0.4 * quiz + 0.3 * mastery + 0.3 * interview
        else:
            value = 0.55 * quiz + 0.45 * mastery
        confidence = min(1.0, (data.sessions + (1 if interview is not None else 0)) / 3)
        value *= 0.7 + 0.3 * confidence
        percent = round(max(0.0, min(1.0, value)) * 100)
        label = "готов" if percent >= 75 else "почти готов" if percent >= 55 else "нужна подготовка"
        return Readiness(percent, label, parts)
