from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import DTO


class InterviewStartIn(DTO):
    language_id: int = Field(gt=0)
    level_id: int = Field(gt=0)
    mode: Literal["training", "exam"] = "training"
    policy: Literal["adaptive", "steady"] = "adaptive"
    max_turns: int | None = Field(default=None, ge=3, le=15)


class InterviewAnswerIn(DTO):
    answer: str | None = Field(default=None, max_length=5000)
    skipped: bool = False


class TurnOut(DTO):
    id: int
    index: int
    kind: str
    topic: str
    difficulty: int
    question: str


class TurnFeedback(DTO):
    turn_id: int
    rubric: dict[str, int]
    score: float
    feedback: str
    reference_answer: str


class TurnResult(TurnOut):
    parent_turn_id: int | None
    answer: str | None
    skipped: bool
    rubric: dict[str, int] | None
    score: float | None
    feedback: str | None
    reference_answer: str | None


class InterviewVerdictOut(DTO):
    summary: str
    strengths: list[str]
    gaps: list[str]
    study_plan: list[str]
    final_statement: str


class InterviewResultOut(DTO):
    interview_id: int
    status: str
    language: str
    level: str
    mode: str
    policy: str
    overall_score: float | None
    max_score: float = 10.0
    rubric_avg: dict[str, float] | None
    turns: list[TurnResult]
    verdict: InterviewVerdictOut | None
    created_at: datetime
    finished_at: datetime | None


class InterviewStepOut(DTO):
    interview_id: int
    status: str
    mode: str
    turns_used: int
    max_turns: int
    feedback: TurnFeedback | None
    next_question: TurnOut | None
    finished: bool
    result: InterviewResultOut | None


class InterviewSummary(DTO):
    interview_id: int
    status: str
    language: str
    level: str
    mode: str
    overall_score: float | None
    created_at: datetime
    finished_at: datetime | None
