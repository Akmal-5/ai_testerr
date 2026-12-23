"""Pydantic contracts for what the model must return (T2). Validation failures trigger a retry with a hint."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

QUIZ_SIZE = 10


def _norm(text: str) -> str:
    return re.sub(r"[\W_]+", " ", text.lower()).strip()


class GeneratedQuestion(BaseModel):
    text: str = Field(min_length=10, max_length=800, description="Question text in Russian")
    topic: str = Field(min_length=2, max_length=120, description="Short topic name, e.g. 'asyncio'")

    @field_validator("text", "topic")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()


class GeneratedQuiz(BaseModel):
    questions: list[GeneratedQuestion] = Field(min_length=QUIZ_SIZE, max_length=QUIZ_SIZE)

    @model_validator(mode="after")
    def _unique(self) -> GeneratedQuiz:
        seen = {_norm(q.text) for q in self.questions}
        if len(seen) != len(self.questions):
            raise ValueError("questions must be unique")
        return self


class Verdict(BaseModel):
    summary: str = Field(min_length=1, max_length=2000)
    gaps: list[str] = Field(default_factory=list, max_length=10)
    study_plan: list[str] = Field(default_factory=list, max_length=10)
    final_statement: str = Field(min_length=1, max_length=1000)


class QuestionEvaluation(BaseModel):
    n: int = Field(ge=1, le=QUIZ_SIZE, description="Question number from the input, 1..10")
    score: float = Field(ge=0, le=1, description="0 = wrong/empty, 1 = complete and correct; steps of 0.25")
    comment: str = Field(min_length=1, max_length=1500)
    topic: str = Field(min_length=1, max_length=120)
    reference_answer: str = Field(min_length=1, max_length=2500)


class QuizEvaluation(BaseModel):
    items: list[QuestionEvaluation] = Field(min_length=QUIZ_SIZE, max_length=QUIZ_SIZE)
    verdict: Verdict

    @model_validator(mode="after")
    def _cover_all(self) -> QuizEvaluation:
        if sorted(i.n for i in self.items) != list(range(1, QUIZ_SIZE + 1)):
            raise ValueError("items must contain each n from 1 to 10 exactly once")
        return self


# --- adaptive interview (feature 1) ---


class InterviewOpening(BaseModel):
    topic: str = Field(min_length=2, max_length=120)
    question: str = Field(min_length=10, max_length=800)


class Rubric(BaseModel):
    correctness: int = Field(ge=0, le=5)
    depth: int = Field(ge=0, le=5)
    tradeoffs: int = Field(ge=0, le=5)
    clarity: int = Field(ge=0, le=5)


class TurnAssessment(BaseModel):
    rubric: Rubric
    feedback: str = Field(min_length=1, max_length=1500)
    reference_answer: str = Field(min_length=1, max_length=2500)
    next_action: Literal["follow_up", "new_topic", "finish"]
    next_topic: str | None = Field(default=None, max_length=120)
    next_question: str | None = Field(default=None, max_length=800)

    @model_validator(mode="after")
    def _question_needed(self) -> TurnAssessment:
        if self.next_action != "finish" and not (self.next_question and len(self.next_question.strip()) >= 10):
            raise ValueError("next_question is required unless next_action is 'finish'")
        if self.next_action == "new_topic" and not self.next_topic:
            raise ValueError("next_topic is required for 'new_topic'")
        return self


class InterviewVerdict(BaseModel):
    summary: str = Field(min_length=1, max_length=2000)
    strengths: list[str] = Field(default_factory=list, max_length=8)
    gaps: list[str] = Field(default_factory=list, max_length=8)
    study_plan: list[str] = Field(default_factory=list, max_length=8)
    final_statement: str = Field(min_length=1, max_length=1000)


# --- career features: resume interview, vacancy match, answer coach ---

OutputLanguage = Literal["ru", "en", "tg"]


class CareerQuestion(BaseModel):
    text: str = Field(min_length=10, max_length=600, description="Interview question in the output language")
    topic: str = Field(min_length=2, max_length=80)
    kind: Literal["technical", "project", "behavioral", "gap", "hr", "salary", "relocation", "english"] = "technical"
    source: str = Field(max_length=300, description="Which resume/vacancy detail triggered this question")
    difficulty: int = Field(default=3, ge=1, le=5)


class WeakSpot(BaseModel):
    issue: str = Field(min_length=3, max_length=300)
    why_it_matters: str = Field(max_length=400)
    fix: str = Field(max_length=400)


class ResumeAnalysis(BaseModel):
    candidate_summary: str = Field(min_length=10, max_length=800)
    detected_level: Literal["junior", "middle", "senior"]
    skills: list[str] = Field(default_factory=list, max_length=25)
    strengths: list[str] = Field(default_factory=list, max_length=8)
    weak_spots: list[WeakSpot] = Field(default_factory=list, max_length=6)
    questions: list[CareerQuestion] = Field(min_length=8, max_length=12)


class Risk(BaseModel):
    risk: str = Field(min_length=3, max_length=300)
    how_hr_will_ask: str = Field(max_length=300)
    how_to_answer: str = Field(max_length=500)


class SalaryAdvice(BaseModel):
    strategy: str = Field(max_length=700)
    phrases: list[str] = Field(default_factory=list, max_length=6)
    pitfalls: list[str] = Field(default_factory=list, max_length=6)


class VacancyMatch(BaseModel):
    match_score: int = Field(ge=0, le=100)
    verdict: str = Field(min_length=5, max_length=600)
    matched_skills: list[str] = Field(default_factory=list, max_length=20)
    missing_skills: list[str] = Field(default_factory=list, max_length=15)
    quick_wins: list[str] = Field(
        default_factory=list, max_length=6, description="What to learn/add before the interview"
    )
    risks: list[Risk] = Field(default_factory=list, max_length=6)
    questions: list[CareerQuestion] = Field(min_length=8, max_length=14)
    english_pitch: str = Field(max_length=1200, description="60-second self-introduction in English")
    cover_letter: str = Field(max_length=2000)
    salary: SalaryAdvice
    cis_tips: list[str] = Field(default_factory=list, max_length=6)


class AnswerCoaching(BaseModel):
    score: float = Field(ge=0, le=10)
    verdict: str = Field(min_length=3, max_length=400)
    strengths: list[str] = Field(default_factory=list, max_length=5)
    improvements: list[str] = Field(default_factory=list, max_length=6)
    improved_answer: str = Field(max_length=2000)
    improved_answer_en: str = Field(default="", max_length=2000)
