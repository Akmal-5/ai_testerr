"""DTOs for the career features: resume interview, vacancy match (CIS), answer coach."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator

from app.integrations.llm.schemas import AnswerCoaching, OutputLanguage, ResumeAnalysis, VacancyMatch
from app.schemas.common import DTO

EmployerType = Literal["local", "cis_remote", "foreign_remote", "relocation"]
QuestionKind = Literal["technical", "project", "behavioral", "gap", "hr", "salary", "relocation", "english"]


class VacancyMatchIn(DTO):
    """Internal contract: resume_text is extracted from the uploaded PDF, the rest comes from form fields."""

    resume_text: str = Field(min_length=80, max_length=15_000)
    vacancy_text: str = Field(
        min_length=50, max_length=8_000, description="Job description (hh.ru, Telegram, LinkedIn)"
    )
    country: str | None = Field(default=None, max_length=60, examples=["Таджикистан"])
    employer_type: EmployerType = "local"
    output_language: OutputLanguage = "ru"

    @field_validator("resume_text", "vacancy_text")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class AnswerCoachIn(DTO):
    question: str = Field(min_length=5, max_length=800)
    answer: str | None = Field(default=None, max_length=5000)
    skipped: bool = False
    kind: QuestionKind = "technical"
    context: str | None = Field(default=None, max_length=3000, description="Resume or vacancy excerpt (optional)")
    output_language: OutputLanguage = "ru"


class ResumeAnalysisOut(ResumeAnalysis):
    resume_chars: int


class VacancyMatchOut(VacancyMatch):
    pass


class AnswerCoachingOut(AnswerCoaching):
    pass
