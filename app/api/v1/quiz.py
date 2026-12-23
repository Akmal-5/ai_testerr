from __future__ import annotations

from fastapi import APIRouter, status

from app.core.deps import ContainerDep, CurrentUser, PageParams
from app.schemas.common import Page
from app.schemas.quiz import AnswersIn, HistoryItem, QuizResultOut, QuizSessionOut, QuizStartIn

router = APIRouter(prefix="/quiz", tags=["Quiz"])


@router.post(
    "/sessions",
    status_code=status.HTTP_201_CREATED,
    response_model=QuizSessionOut,
    summary="Начать квиз (10 вопросов от ИИ)",
)
async def start(data: QuizStartIn, user: CurrentUser, c: ContainerDep) -> QuizSessionOut:
    return await c.quiz.start(user.id, data.language_id, data.level_id, topics=data.topics)


@router.post(
    "/sessions/{session_id}/answers",
    response_model=QuizResultOut,
    summary="Отправить ответы (один раз) и получить оценку",
)
async def submit(session_id: int, data: AnswersIn, user: CurrentUser, c: ContainerDep) -> QuizResultOut:
    return await c.quiz.submit(user.id, session_id, data.answers)


@router.get("/sessions/{session_id}", response_model=QuizResultOut, summary="Сессия и её результат")
async def get(session_id: int, user: CurrentUser, c: ContainerDep) -> QuizResultOut:
    return await c.quiz.get(user.id, session_id)


@router.get("/history", response_model=Page[HistoryItem], summary="История оценённых сессий")
async def history(user: CurrentUser, c: ContainerDep, page: PageParams) -> Page[HistoryItem]:
    return await c.quiz.history(user.id, limit=page.limit, offset=page.offset)
