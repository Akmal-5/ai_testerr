"""Quiz use cases (T5): start, submit once, result, history.

The DB transaction is never open while the LLM is called (M3): read+commit, call the model, then save.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from app.core.exceptions import (
    ConflictError,
    LLMError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    ValidationAppError,
)
from app.core.settings import Settings
from app.db.uow import UnitOfWork
from app.domain.events import EventBus, QuizCompleted, TopicResult
from app.domain.quiz_state import QuizStateMachine, QuizStatus
from app.domain.topics import canonical_label
from app.integrations.llm.base import LLMClient, LLMMessage
from app.integrations.llm.prompts import render
from app.integrations.llm.schemas import QUIZ_SIZE, GeneratedQuiz, QuizEvaluation
from app.models import QuizQuestion, QuizSession
from app.schemas.common import Page
from app.schemas.quiz import (
    AnswerIn,
    HistoryItem,
    QuestionOut,
    QuizItemResult,
    QuizResultOut,
    QuizSessionOut,
    VerdictOut,
)
from app.services.llm_data import data_block
from app.services.review_topics import load_review_topics

logger = logging.getLogger("app.quiz")
# Version of the quiz prompt set, stored on the session. v2: generation knows the skill map
# (known / weak / focus topics); evaluation is unchanged.
PROMPT_VERSION = "v2"
PROMPT_FILES = {"quiz_generate": "v2", "quiz_evaluate": "v1"}


def _now() -> datetime:
    return datetime.now(UTC)


class QuizService:
    def __init__(
        self, uow_factory: Callable[[], UnitOfWork], *, llm: Callable[[], LLMClient], settings: Settings, bus: EventBus
    ) -> None:
        self._uow = uow_factory
        self._llm = llm
        self._settings = settings
        self._bus = bus

    # ---------- start ----------

    async def start(
        self, user_id: int, language_id: int, level_id: int, *, topics: list[str] | None = None
    ) -> QuizSessionOut:
        """topics: optional review quiz, all 10 questions on these topics (labels kept as the user has them)."""
        now = _now()
        async with self._uow() as uow:
            await uow.quizzes.expire_stale(user_id, now - timedelta(minutes=self._settings.quiz_session_ttl_minutes))
            language = await uow.reference.language(language_id)
            level = await uow.reference.level(level_id)
            if language is None:
                raise NotFoundError("Язык программирования не найден")
            if level is None:
                raise NotFoundError("Уровень не найден")
            used = await uow.quizzes.count_created_since(user_id, now - timedelta(days=1))
            if used >= self._settings.quiz_daily_limit:
                raise RateLimitError(
                    f"Дневной лимит квизов ({self._settings.quiz_daily_limit}) исчерпан, попробуйте завтра"
                )
            recent = await uow.quizzes.recent_question_texts(
                user_id, language_id, level_id, self._settings.recent_questions_window
            )
            review = await load_review_topics(uow, user_id, language_id, now)
            focus = [canonical_label(t, review.known, language.name) for t in topics or []]
            prefer = [] if focus else review.for_quiz()
            quiz = QuizSession(
                user_id=user_id,
                language_id=language_id,
                level_id=level_id,
                status=QuizStatus.CREATED.value,
                prompt_version=PROMPT_VERSION,
            )
            uow.quizzes.add(quiz)
            await uow.commit()
            session_id, lang_name, level_name = quiz.id, language.name, level.name

        try:
            generated = await self._llm().generate_structured(
                [
                    LLMMessage(
                        "system",
                        render("quiz_generate", PROMPT_FILES["quiz_generate"], language=lang_name, level=level_name),
                    ),
                    LLMMessage(
                        "user",
                        data_block("recent_questions", recent)
                        + "\n"
                        + data_block("known_topics", review.known)
                        + "\n"
                        + data_block("weak_topics_to_prefer", prefer)
                        + "\n"
                        + data_block("focus_topics", focus)
                        + ("\nЭто квиз-повторение: все вопросы только по темам из <focus_topics>." if focus else "")
                        + f"\nСгенерируй 10 вопросов: {lang_name}, {level_name}.",
                    ),
                ],
                GeneratedQuiz,
                temperature=self._settings.llm_generation_temperature,
                max_tokens=self._settings.llm_generation_max_tokens,
            )
        except LLMError:
            async with self._uow() as uow:
                quiz = await uow.quizzes.get(session_id, with_questions=False, for_update=True)
                if quiz is not None:
                    QuizStateMachine(quiz.status).transition(QuizStatus.FAILED)
                    quiz.status = QuizStatus.FAILED.value
                    await uow.commit()
            raise

        async with self._uow() as uow:
            quiz = await uow.quizzes.get(session_id, with_questions=False, for_update=True)
            assert quiz is not None
            quiz.status = QuizStateMachine(quiz.status).transition(QuizStatus.IN_PROGRESS).value
            quiz.started_at = _now()
            # The model may still reword a known topic: map it back to the user's label so attempts add up.
            labels = [*focus, *review.known]
            for position, q in enumerate(generated.questions, 1):
                topic = canonical_label(q.topic, labels, lang_name)
                uow.session.add(QuizQuestion(session_id=quiz.id, position=position, text=q.text, topic=topic))
            await uow.commit()
            quiz = await uow.quizzes.get(session_id)
            assert quiz is not None
            return QuizSessionOut(
                session_id=quiz.id,
                status=quiz.status,
                language=quiz.language.name,
                level=quiz.level.name,
                created_at=quiz.created_at,
                questions=[QuestionOut.model_validate(q) for q in quiz.questions],
            )

    # ---------- submit ----------

    @staticmethod
    def _validate_answers(quiz: QuizSession, answers: list[AnswerIn]) -> dict[int, AnswerIn]:
        expected = {q.id for q in quiz.questions}
        given = [a.question_id for a in answers]
        duplicates = sorted({i for i in given if given.count(i) > 1})
        foreign = sorted(set(given) - expected)
        missing = sorted(expected - set(given))
        if duplicates or foreign or missing or len(given) != QUIZ_SIZE:
            raise ValidationAppError(
                f"Нужны ответы ровно на {QUIZ_SIZE} вопросов этой сессии",
                details={"missing": missing, "foreign": foreign, "duplicates": duplicates},
            )
        return {a.question_id: a for a in answers}

    async def _load_owned(
        self, uow: UnitOfWork, user_id: int, session_id: int, *, for_update: bool = False
    ) -> QuizSession:
        quiz = await uow.quizzes.get(session_id, for_update=for_update)
        if quiz is None:
            raise NotFoundError("Сессия не найдена")
        if quiz.user_id != user_id:
            raise PermissionDeniedError("Это не ваша сессия")  # IDOR (H1)
        return quiz

    async def submit(self, user_id: int, session_id: int, answers: list[AnswerIn]) -> QuizResultOut:
        async with self._uow() as uow:
            quiz = await self._load_owned(uow, user_id, session_id, for_update=True)
            machine = QuizStateMachine(quiz.status)
            ttl = timedelta(minutes=self._settings.quiz_session_ttl_minutes)
            if machine.status == QuizStatus.IN_PROGRESS and quiz.created_at < _now() - ttl:
                quiz.status = machine.transition(QuizStatus.EXPIRED).value
                await uow.commit()
                raise ConflictError("Время сессии истекло, начните новый квиз")
            if machine.status != QuizStatus.IN_PROGRESS:
                machine.transition(QuizStatus.EVALUATING)  # raises ConflictError with a precise message (H2)
            by_id = self._validate_answers(quiz, answers)
            quiz.status = machine.transition(QuizStatus.EVALUATING).value
            for q in quiz.questions:
                a = by_id[q.id]
                q.answer, q.skipped = a.answer, a.skipped
            await uow.commit()
            lang_name, level_name = quiz.language.name, quiz.level.name
            payload = [
                {"n": q.position, "topic": q.topic, "question": q.text, "answer": q.answer or "", "skipped": q.skipped}
                for q in quiz.questions
            ]

        try:
            evaluation = await self._llm().generate_structured(
                [
                    LLMMessage(
                        "system",
                        render("quiz_evaluate", PROMPT_FILES["quiz_evaluate"], language=lang_name, level=level_name),
                    ),
                    LLMMessage("user", data_block("candidate_answers", payload) + "\nОцени ответы по инструкции."),
                ],
                QuizEvaluation,
                temperature=self._settings.llm_evaluation_temperature,
                max_tokens=self._settings.llm_evaluation_max_tokens,
            )
        except LLMError:
            async with self._uow() as uow:  # let the user retry the same answers later
                quiz = await uow.quizzes.get(session_id, with_questions=False, for_update=True)
                if quiz is not None and quiz.status == QuizStatus.EVALUATING.value:
                    quiz.status = QuizStateMachine(quiz.status).transition(QuizStatus.IN_PROGRESS).value
                    await uow.commit()
            raise

        async with self._uow() as uow:
            quiz = await self._load_owned(uow, user_id, session_id, for_update=True)
            machine = QuizStateMachine(quiz.status)
            by_position = {item.n: item for item in evaluation.items}
            topics: list[TopicResult] = []
            for q in quiz.questions:
                item = by_position[q.position]
                q.score = 0.0 if q.skipped else round(min(1.0, max(0.0, item.score)), 2)  # skipped is always 0
                q.comment = "Ответ пропущен." if q.skipped else item.comment
                q.reference_answer = item.reference_answer
                q.topic = q.topic or item.topic
                topics.append(TopicResult(q.topic or item.topic, q.score))
            total = round(sum(q.score or 0.0 for q in quiz.questions), 2)  # computed by backend, 0..10 (H4)
            quiz.total_score = min(float(QUIZ_SIZE), max(0.0, total))
            quiz.verdict = evaluation.verdict.model_dump()
            quiz.status = machine.transition(QuizStatus.EVALUATED).value
            quiz.evaluated_at = _now()
            await self._bus.publish(
                QuizCompleted(user_id, quiz.id, quiz.language_id, quiz.level_id, quiz.total_score, tuple(topics)), uow
            )
            await uow.commit()
            return self._result(quiz)

    # ---------- read ----------

    @staticmethod
    def _result(quiz: QuizSession) -> QuizResultOut:
        return QuizResultOut(
            session_id=quiz.id,
            status=quiz.status,
            language=quiz.language.name,
            level=quiz.level.name,
            total_score=quiz.total_score,
            items=[
                QuizItemResult(
                    question_id=q.id,
                    position=q.position,
                    question=q.text,
                    topic=q.topic,
                    answer=q.answer,
                    skipped=q.skipped,
                    score=q.score,
                    comment=q.comment,
                    reference_answer=q.reference_answer,
                )
                for q in quiz.questions
            ],
            verdict=VerdictOut.model_validate(quiz.verdict) if quiz.verdict else None,
            created_at=quiz.created_at,
            evaluated_at=quiz.evaluated_at,
        )

    async def get(self, user_id: int, session_id: int) -> QuizResultOut:
        async with self._uow() as uow:
            return self._result(await self._load_owned(uow, user_id, session_id))

    async def history(self, user_id: int, *, limit: int, offset: int) -> Page[HistoryItem]:
        async with self._uow() as uow:
            sessions, total = await uow.quizzes.history(user_id, limit=limit, offset=offset)
        items = [
            HistoryItem(
                session_id=s.id,
                language=s.language.name,
                level=s.level.name,
                total_score=s.total_score or 0.0,
                status=s.status,
                created_at=s.created_at,
                evaluated_at=s.evaluated_at or s.created_at,
            )
            for s in sessions
        ]
        return Page[HistoryItem](items=items, total=total, limit=limit, offset=offset)
