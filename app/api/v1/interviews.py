from __future__ import annotations

from fastapi import APIRouter, status

from app.core.deps import ContainerDep, CurrentUser, PageParams
from app.schemas.common import Page
from app.schemas.interview import (
    InterviewAnswerIn,
    InterviewResultOut,
    InterviewStartIn,
    InterviewStepOut,
    InterviewSummary,
)

router = APIRouter(prefix="/interviews", tags=["Live interview"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=InterviewStepOut, summary="Начать живое интервью")
async def start(data: InterviewStartIn, user: CurrentUser, c: ContainerDep) -> InterviewStepOut:
    return await c.interviews.start(user.id, data)


@router.post("/{interview_id}/answer", response_model=InterviewStepOut, summary="Ответить и получить следующий вопрос")
async def answer(interview_id: int, data: InterviewAnswerIn, user: CurrentUser, c: ContainerDep) -> InterviewStepOut:
    return await c.interviews.answer(user.id, interview_id, data)


@router.post("/{interview_id}/finish", response_model=InterviewResultOut, summary="Завершить досрочно")
async def finish(interview_id: int, user: CurrentUser, c: ContainerDep) -> InterviewResultOut:
    return await c.interviews.finish(user.id, interview_id)


@router.get("/{interview_id}/result", response_model=InterviewResultOut, summary="Результат и разбор по рубрике")
async def result(interview_id: int, user: CurrentUser, c: ContainerDep) -> InterviewResultOut:
    return await c.interviews.result(user.id, interview_id)


@router.get("", response_model=Page[InterviewSummary], summary="Мои интервью")
async def list_interviews(user: CurrentUser, c: ContainerDep, page: PageParams) -> Page[InterviewSummary]:
    return await c.interviews.list(user.id, limit=page.limit, offset=page.offset)
