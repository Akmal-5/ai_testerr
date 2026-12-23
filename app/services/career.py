"""Career use cases: resume -> personalized interview, vacancy match for CIS candidates, answer coaching.

Stateless on purpose: resumes are personal data, so nothing is stored; the text only goes to the LLM provider.
"""

from __future__ import annotations

import io
import logging
from collections.abc import Callable

from app.core.exceptions import ValidationAppError
from app.core.rate_limit import SlidingWindowLimiter
from app.core.settings import Settings
from app.integrations.llm.base import LLMClient, LLMMessage
from app.integrations.llm.prompts import render
from app.integrations.llm.schemas import AnswerCoaching, ResumeAnalysis, VacancyMatch
from app.schemas.career import (
    AnswerCoachIn,
    AnswerCoachingOut,
    ResumeAnalysisOut,
    VacancyMatchIn,
    VacancyMatchOut,
)
from app.services.llm_data import data_block

logger = logging.getLogger("app.career")
PROMPT_VERSION = "v1"
MAX_PDF_BYTES = 5 * 1024 * 1024
MAX_PDF_PAGES = 10
MAX_RESUME_CHARS = 15_000
MIN_RESUME_CHARS = 80


def extract_pdf_text(data: bytes) -> str:
    """Text of a PDF resume. Scanned (image-only) PDFs have no text layer and are rejected with a clear message."""
    if len(data) > MAX_PDF_BYTES:
        raise ValidationAppError("PDF слишком большой (максимум 5 МБ)")
    if not data.startswith(b"%PDF"):
        raise ValidationAppError("Файл не похож на PDF")
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ValidationAppError("PDF защищён паролем")
        parts = [(page.extract_text() or "") for page in reader.pages[:MAX_PDF_PAGES]]
    except ValidationAppError:
        raise
    except Exception as exc:  # corrupted file: pypdf raises many different types
        logger.warning("pdf_read_failed", extra={"error": str(exc)[:200]})
        raise ValidationAppError("Не удалось прочитать PDF") from exc
    text = "\n".join(parts).strip()
    letters = sum(ch.isalpha() for ch in text)
    if len(text) < MIN_RESUME_CHARS or letters < MIN_RESUME_CHARS * 0.6:
        raise ValidationAppError(
            "В PDF не найден текст (возможно, это скан). Загрузите PDF с текстом или вставьте текст резюме"
        )
    return text[:MAX_RESUME_CHARS]


class CareerService:
    def __init__(self, *, llm: Callable[[], LLMClient], settings: Settings, limiter: SlidingWindowLimiter) -> None:
        self._llm = llm
        self._settings = settings
        self._limiter = limiter

    def _limit(self, user_id: int, bucket: str, limit: int) -> None:
        self._limiter.hit(
            f"career:{bucket}:{user_id}",
            limit=limit,
            window_seconds=3600,
            message=f"Лимит запросов в час ({limit}) исчерпан, попробуйте позже",
        )

    async def analyze_resume(
        self, user_id: int, resume_text: str, target_role: str | None, output_language: str
    ) -> ResumeAnalysisOut:
        self._limit(user_id, "ai", self._settings.career_hourly_limit)
        result = await self._llm().generate_structured(
            [
                LLMMessage("system", render("resume_analyze", PROMPT_VERSION)),
                LLMMessage(
                    "user",
                    data_block("resume", resume_text)
                    + "\n"
                    + data_block(
                        "preferences",
                        {"target_role": target_role, "output_language": output_language},
                    ),
                ),
            ],
            ResumeAnalysis,
            temperature=self._settings.llm_generation_temperature,
            max_tokens=self._settings.career_max_tokens,
        )
        return ResumeAnalysisOut(**result.model_dump(), resume_chars=len(resume_text))

    async def match_vacancy(self, user_id: int, data: VacancyMatchIn) -> VacancyMatchOut:
        self._limit(user_id, "ai", self._settings.career_hourly_limit)
        result = await self._llm().generate_structured(
            [
                LLMMessage("system", render("vacancy_match", PROMPT_VERSION)),
                LLMMessage(
                    "user",
                    data_block("resume", data.resume_text)
                    + "\n"
                    + data_block("vacancy", data.vacancy_text)
                    + "\n"
                    + data_block(
                        "preferences",
                        {
                            "country": data.country,
                            "employer_type": data.employer_type,
                            "output_language": data.output_language,
                        },
                    ),
                ),
            ],
            VacancyMatch,
            temperature=0.5,
            max_tokens=self._settings.career_max_tokens,
        )
        return VacancyMatchOut(**result.model_dump())

    async def coach_answer(self, user_id: int, data: AnswerCoachIn) -> AnswerCoachingOut:
        self._limit(user_id, "coach", self._settings.career_hourly_limit * 3)
        result = await self._llm().generate_structured(
            [
                LLMMessage("system", render("answer_coach", PROMPT_VERSION)),
                LLMMessage(
                    "user",
                    data_block(
                        "coaching_data",
                        {
                            "question": data.question,
                            "answer": None if data.skipped else data.answer,
                            "skipped": data.skipped,
                            "kind": data.kind,
                            "context": data.context,
                            "output_language": data.output_language,
                        },
                    ),
                ),
            ],
            AnswerCoaching,
            temperature=self._settings.llm_evaluation_temperature,
            max_tokens=self._settings.career_max_tokens,
        )
        if data.skipped or not (data.answer or "").strip():
            result.score = 0.0
        return AnswerCoachingOut(**result.model_dump())
