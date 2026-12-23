from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.core.deps import ContainerDep, CurrentUser
from app.core.exceptions import ValidationAppError
from app.integrations.llm.schemas import OutputLanguage
from app.schemas.career import (
    AnswerCoachIn,
    AnswerCoachingOut,
    EmployerType,
    ResumeAnalysisOut,
    VacancyMatchIn,
    VacancyMatchOut,
)
from app.services.career import MAX_PDF_BYTES, extract_pdf_text

router = APIRouter(tags=["Career (resume & vacancy)"])

PdfFile = Annotated[UploadFile, File(description="Резюме в PDF с текстовым слоем, до 5 МБ")]


async def _read_pdf(file: UploadFile) -> str:
    if not (file.filename or "").lower().endswith(".pdf"):
        raise ValidationAppError("Поддерживается только файл PDF")
    raw = await file.read(MAX_PDF_BYTES + 1)
    return await run_in_threadpool(extract_pdf_text, raw)


@router.post(
    "/resume/analyze-file",
    response_model=ResumeAnalysisOut,
    summary="Резюме (PDF) → разбор и 10 персональных вопросов",
)
async def analyze_resume_file(
    user: CurrentUser,
    c: ContainerDep,
    file: PdfFile,
    target_role: Annotated[str | None, Form(max_length=100, description="Желаемая должность (необязательно)")] = None,
    output_language: Annotated[OutputLanguage, Form()] = "ru",
) -> ResumeAnalysisOut:
    text = await _read_pdf(file)
    return await c.career.analyze_resume(user.id, text, (target_role or "").strip() or None, output_language)


@router.post(
    "/vacancy/match",
    response_model=VacancyMatchOut,
    summary="Резюме (PDF) + вакансия → match, риски, HR-вопросы, English pitch, письмо, торг о ЗП",
)
async def match_vacancy(
    user: CurrentUser,
    c: ContainerDep,
    file: PdfFile,
    vacancy_text: Annotated[str, Form(min_length=50, max_length=8000, description="Текст вакансии")],
    country: Annotated[str | None, Form(max_length=60, description="Страна (необязательно)")] = None,
    employer_type: Annotated[
        EmployerType, Form(description="local / cis_remote / foreign_remote / relocation")
    ] = "local",
    output_language: Annotated[OutputLanguage, Form()] = "ru",
) -> VacancyMatchOut:
    resume_text = await _read_pdf(file)
    try:
        data = VacancyMatchIn(
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            country=(country or "").strip() or None,
            employer_type=employer_type,
            output_language=output_language,
        )
    except ValidationError as exc:
        raise ValidationAppError("Некорректные данные вакансии") from exc
    return await c.career.match_vacancy(user.id, data)


@router.post(
    "/coach/answer",
    response_model=AnswerCoachingOut,
    summary="Ответ на любой вопрос (из резюме или вакансии) → оценка и усиленный ответ",
)
async def coach_answer(data: AnswerCoachIn, user: CurrentUser, c: ContainerDep) -> AnswerCoachingOut:
    return await c.career.coach_answer(user.id, data)
