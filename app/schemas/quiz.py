from __future__ import annotations

from datetime import datetime

from pydantic import Field, field_validator, model_validator

from app.schemas.common import DTO

MAX_FOCUS_TOPICS = 5


class QuizStartIn(DTO):
    language_id: int = Field(gt=0)
    level_id: int = Field(gt=0)
    topics: list[str] | None = Field(
        default=None,
        max_length=MAX_FOCUS_TOPICS,
        description=(
            "Необязательно: квиз-повторение. Все 10 вопросов будут только по этим темам (до 5, каждая до 120 символов)."
        ),
        examples=[["Замыкания", "Декораторы"]],
    )

    @field_validator("topics")
    @classmethod
    def _topics(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned: list[str] = []
        for raw in value:
            topic = " ".join(raw.split())
            if not topic:
                raise ValueError("тема не может быть пустой")
            if len(topic) > 120:
                raise ValueError("тема длиннее 120 символов")
            if topic.lower() not in (t.lower() for t in cleaned):
                cleaned.append(topic)
        return cleaned or None


class QuestionOut(DTO):
    id: int
    position: int
    text: str
    topic: str


class QuizSessionOut(DTO):
    session_id: int
    status: str
    language: str
    level: str
    created_at: datetime
    questions: list[QuestionOut]


class AnswerIn(DTO):
    question_id: int
    answer: str | None = Field(default=None, max_length=5000)
    skipped: bool = False

    @model_validator(mode="after")
    def _normalize(self) -> AnswerIn:
        """M10: explicit skipped flag; an empty answer is a skip, never a magic default phrase."""
        text = (self.answer or "").strip()
        if self.skipped or not text:
            self.answer, self.skipped = None, True
        else:
            self.answer = text
        return self


class AnswersIn(DTO):
    answers: list[AnswerIn] = Field(min_length=1, max_length=50)


class VerdictOut(DTO):
    summary: str
    gaps: list[str]
    study_plan: list[str]
    final_statement: str


class QuizItemResult(DTO):
    question_id: int
    position: int
    question: str
    topic: str
    answer: str | None
    skipped: bool
    score: float | None
    comment: str | None
    reference_answer: str | None


class QuizResultOut(DTO):
    session_id: int
    status: str
    language: str
    level: str
    total_score: float | None
    max_score: float = 10.0
    items: list[QuizItemResult]
    verdict: VerdictOut | None
    created_at: datetime
    evaluated_at: datetime | None


class HistoryItem(DTO):
    session_id: int
    language: str
    level: str
    total_score: float
    status: str
    created_at: datetime
    evaluated_at: datetime
