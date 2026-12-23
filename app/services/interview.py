"""Adaptive Interview Engine (feature 1).

Every answer goes through one pipeline (Template Method): check state -> assess with the LLM ->
decide the next step (difficulty Strategy) -> persist. The DB transaction is closed while the model works.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from app.core.exceptions import ConflictError, LLMError, NotFoundError, PermissionDeniedError, RateLimitError
from app.core.settings import Settings
from app.db.uow import UnitOfWork
from app.domain.events import EventBus, InterviewFinished, TopicResult
from app.domain.interview_policy import (
    LEVEL_BASE_DIFFICULTY,
    MAX_FOLLOW_UPS_PER_TOPIC,
    POLICIES,
    RUBRIC_AXES,
    InterviewMode,
    InterviewStatus,
    rubric_score,
)
from app.domain.topics import canonical_label
from app.integrations.llm.base import LLMClient, LLMMessage, usage_meter
from app.integrations.llm.prompts import render
from app.integrations.llm.schemas import InterviewOpening, InterviewVerdict, TurnAssessment
from app.models import InterviewSession, InterviewTurn
from app.schemas.common import Page
from app.schemas.interview import (
    InterviewAnswerIn,
    InterviewResultOut,
    InterviewStartIn,
    InterviewStepOut,
    InterviewSummary,
    InterviewVerdictOut,
    TurnFeedback,
    TurnOut,
    TurnResult,
)
from app.services.llm_data import data_block
from app.services.review_topics import load_review_topics

logger = logging.getLogger("app.interview")
# v2: start and turn prompts know the skill map (due / weak topics first, exact labels); verdict unchanged.
PROMPT_FILES = {"interview_start": "v2", "interview_turn": "v2", "interview_verdict": "v1"}


def _now() -> datetime:
    return datetime.now(UTC)


def _follow_ups_in_a_row(turns: list[InterviewTurn]) -> int:
    count = 0
    for turn in reversed(turns):
        if turn.kind != "follow_up":
            break
        count += 1
    return count


class InterviewService:
    def __init__(
        self, uow_factory: Callable[[], UnitOfWork], *, llm: Callable[[], LLMClient], settings: Settings, bus: EventBus
    ) -> None:
        self._uow = uow_factory
        self._llm = llm
        self._settings = settings
        self._bus = bus

    # ---------- helpers ----------

    async def _load_owned(
        self, uow: UnitOfWork, user_id: int, interview_id: int, *, for_update: bool = False
    ) -> InterviewSession:
        interview = await uow.interviews.get(interview_id, for_update=for_update)
        if interview is None:
            raise NotFoundError("Интервью не найдено")
        if interview.user_id != user_id:
            raise PermissionDeniedError("Это не ваше интервью")
        return interview

    @staticmethod
    def _answered(interview: InterviewSession) -> list[InterviewTurn]:
        return [t for t in interview.turns if t.answered_at is not None]

    def _show_feedback(self, interview: InterviewSession) -> bool:
        return interview.mode == InterviewMode.TRAINING.value or interview.status == InterviewStatus.FINISHED.value

    def _result(self, interview: InterviewSession) -> InterviewResultOut:
        show = self._show_feedback(interview)
        turns = [
            TurnResult(
                id=t.id,
                index=t.index,
                kind=t.kind,
                topic=t.topic,
                difficulty=t.difficulty,
                question=t.question,
                parent_turn_id=t.parent_turn_id,
                answer=t.answer,
                skipped=t.skipped,
                rubric=t.rubric if show else None,
                score=t.score if show else None,
                feedback=t.feedback if show else None,
                reference_answer=t.reference_answer if show else None,
            )
            for t in interview.turns
        ]
        return InterviewResultOut(
            interview_id=interview.id,
            status=interview.status,
            language=interview.language.name,
            level=interview.level.name,
            mode=interview.mode,
            policy=interview.policy,
            overall_score=interview.overall_score,
            rubric_avg=interview.rubric_avg,
            turns=turns,
            verdict=InterviewVerdictOut.model_validate(interview.verdict) if interview.verdict else None,
            created_at=interview.created_at,
            finished_at=interview.finished_at,
        )

    @staticmethod
    def _turn_out(turn: InterviewTurn) -> TurnOut:
        return TurnOut(
            id=turn.id,
            index=turn.index,
            kind=turn.kind,
            topic=turn.topic,
            difficulty=turn.difficulty,
            question=turn.question,
        )

    # ---------- start ----------

    async def start(self, user_id: int, data: InterviewStartIn) -> InterviewStepOut:
        now = _now()
        async with self._uow() as uow:
            language = await uow.reference.language(data.language_id)
            level = await uow.reference.level(data.level_id)
            if language is None:
                raise NotFoundError("Язык программирования не найден")
            if level is None:
                raise NotFoundError("Уровень не найден")
            if (
                await uow.interviews.count_created_since(user_id, now - timedelta(days=1))
                >= self._settings.interview_daily_limit
            ):
                raise RateLimitError(f"Дневной лимит интервью ({self._settings.interview_daily_limit}) исчерпан")
            review = await load_review_topics(uow, user_id, language.id, now)
            weak = review.for_interview()  # due topics first, then the weakest
            known = review.known
            difficulty = LEVEL_BASE_DIFFICULTY.get(level.name.lower(), 3)
            interview = InterviewSession(
                user_id=user_id,
                language_id=language.id,
                level_id=level.id,
                mode=data.mode,
                policy=data.policy,
                status=InterviewStatus.EVALUATING.value,
                current_difficulty=difficulty,
                max_turns=data.max_turns or self._settings.interview_default_max_turns,
            )
            uow.interviews.add(interview)
            await uow.commit()
            interview_id, lang_name, level_name = interview.id, language.name, level.name

        try:
            with usage_meter() as meter:
                opening = await self._llm().generate_structured(
                    [
                        LLMMessage(
                            "system",
                            render(
                                "interview_start",
                                PROMPT_FILES["interview_start"],
                                language=lang_name,
                                level=level_name,
                                difficulty=difficulty,
                            ),
                        ),
                        LLMMessage(
                            "user",
                            data_block("avoid_topics", [])
                            + "\n"
                            + data_block("known_topics", known)
                            + "\n"
                            + data_block("weak_topics_to_prefer", weak)
                            + "\nЗадай первый вопрос.",
                        ),
                    ],
                    InterviewOpening,
                    temperature=self._settings.llm_generation_temperature,
                    max_tokens=1500,
                )
        except LLMError:
            async with self._uow() as uow:
                interview = await uow.interviews.get(interview_id, for_update=True)
                if interview is not None:
                    interview.status = InterviewStatus.EXPIRED.value
                    await uow.commit()
            raise

        async with self._uow() as uow:
            interview = await self._load_owned(uow, user_id, interview_id, for_update=True)
            turn = InterviewTurn(
                session_id=interview.id,
                index=1,
                kind="main",
                topic=canonical_label(opening.topic, [*weak, *known], lang_name),
                difficulty=difficulty,
                question=opening.question,
            )
            uow.session.add(turn)
            interview.status = InterviewStatus.AWAITING_ANSWER.value
            interview.tokens_used += meter.total_tokens
            await uow.commit()
            return InterviewStepOut(
                interview_id=interview.id,
                status=interview.status,
                mode=interview.mode,
                turns_used=0,
                max_turns=interview.max_turns,
                feedback=None,
                next_question=self._turn_out(turn),
                finished=False,
                result=None,
            )

    # ---------- answer (Template Method pipeline) ----------

    async def answer(self, user_id: int, interview_id: int, data: InterviewAnswerIn) -> InterviewStepOut:
        text = (data.answer or "").strip()
        skipped = data.skipped or not text
        # 1. check state and store the answer
        async with self._uow() as uow:
            interview = await self._load_owned(uow, user_id, interview_id, for_update=True)
            if interview.status != InterviewStatus.AWAITING_ANSWER.value:
                raise ConflictError(
                    "Интервью сейчас не ждёт ответа"
                    if interview.status != InterviewStatus.FINISHED.value
                    else "Интервью уже завершено"
                )
            current = interview.turns[-1]
            current.answer, current.skipped = (None if skipped else text), skipped
            interview.status = InterviewStatus.EVALUATING.value
            await uow.commit()
            answered = len(interview.turns)
            turns_left = interview.max_turns - answered
            over_budget = interview.tokens_used >= self._settings.interview_token_budget
            follow_ups_left = MAX_FOLLOW_UPS_PER_TOPIC - _follow_ups_in_a_row(interview.turns)
            transcript = [
                {
                    "n": t.index,
                    "kind": t.kind,
                    "topic": t.topic,
                    "question": t.question,
                    "answer": (t.answer or "")[:1500],
                    "skipped": t.skipped,
                    "score": t.score,
                }
                for t in interview.turns[:-1]
            ]
            payload = {
                "covered_topics": sorted({t.topic for t in interview.turns}),
                "transcript": transcript,
                "latest_answer": {
                    "topic": current.topic,
                    "question": current.question,
                    "answer": current.answer or "",
                    "skipped": skipped,
                },
                "turns_left": 0 if over_budget else turns_left,
                "follow_ups_left": max(0, follow_ups_left),
            }
            review = await load_review_topics(uow, user_id, interview.language_id, _now())
            covered = {t.topic for t in interview.turns}
            payload["known_topics"] = review.known
            payload["weak_topics_to_prefer"] = [t for t in review.for_interview(5) if t not in covered]
            ctx = {
                "language": interview.language.name,
                "level": interview.level.name,
                "difficulty": interview.current_difficulty,
                "policy": interview.policy,
                "mode": interview.mode,
            }

        # 2. assess with the LLM (no transaction open)
        try:
            with usage_meter() as meter:
                assessment = await self._llm().generate_structured(
                    [
                        LLMMessage(
                            "system",
                            render(
                                "interview_turn",
                                PROMPT_FILES["interview_turn"],
                                language=ctx["language"],
                                level=ctx["level"],
                                difficulty=ctx["difficulty"],
                            ),
                        ),
                        LLMMessage(
                            "user",
                            data_block("interview_data", payload) + "\nОцени последний ответ и реши, что дальше.",
                        ),
                    ],
                    TurnAssessment,
                    temperature=self._settings.llm_evaluation_temperature,
                    max_tokens=3000,
                )
                score = 0.0 if skipped else rubric_score(assessment.rubric.model_dump())
                rubric = {a: 0 for a in RUBRIC_AXES} if skipped else assessment.rubric.model_dump()
                finish = payload["turns_left"] <= 0 or assessment.next_action == "finish"
                verdict = None
                if finish:
                    verdict = await self._verdict(
                        ctx, [*transcript, {**payload["latest_answer"], "score": score, "rubric": rubric}]
                    )
        except LLMError:
            async with self._uow() as uow:
                interview = await uow.interviews.get(interview_id, for_update=True)
                if interview is not None and interview.status == InterviewStatus.EVALUATING.value:
                    interview.status = InterviewStatus.AWAITING_ANSWER.value
                    await uow.commit()
            raise

        # 3. decide the next step and persist
        async with self._uow() as uow:
            interview = await self._load_owned(uow, user_id, interview_id, for_update=True)
            current = interview.turns[-1]
            current.rubric, current.score = rubric, score
            current.feedback = "Ответ пропущен — 0 баллов." if skipped else assessment.feedback
            current.reference_answer = assessment.reference_answer
            current.answered_at = _now()
            interview.tokens_used += meter.total_tokens
            interview.current_difficulty = POLICIES[interview.policy].next_difficulty(
                interview.current_difficulty, score
            )
            feedback = TurnFeedback(
                turn_id=current.id,
                rubric=rubric,
                score=score,
                feedback=current.feedback,
                reference_answer=current.reference_answer,
            )
            next_turn = None
            if finish:
                await self._finalize(uow, interview, verdict)
            else:
                is_follow_up = assessment.next_action == "follow_up" and follow_ups_left > 0
                next_turn = InterviewTurn(
                    session_id=interview.id,
                    index=current.index + 1,
                    parent_turn_id=current.id if is_follow_up else None,
                    kind="follow_up" if is_follow_up else "main",
                    topic=current.topic
                    if is_follow_up
                    else canonical_label(
                        assessment.next_topic or current.topic,
                        [*payload["weak_topics_to_prefer"], *payload["known_topics"]],
                        ctx["language"],
                    ),
                    difficulty=interview.current_difficulty,
                    question=(assessment.next_question or "").strip(),
                )
                uow.session.add(next_turn)
                interview.status = InterviewStatus.AWAITING_ANSWER.value
            await uow.commit()
            if finish:
                interview = await self._load_owned(uow, user_id, interview_id)
            return InterviewStepOut(
                interview_id=interview.id,
                status=interview.status,
                mode=interview.mode,
                turns_used=answered,
                max_turns=interview.max_turns,
                feedback=feedback if interview.mode == InterviewMode.TRAINING.value else None,
                next_question=self._turn_out(next_turn) if next_turn else None,
                finished=finish,
                result=self._result(interview) if finish else None,
            )

    async def _verdict(self, ctx: dict, transcript: list[dict]) -> dict:
        try:
            verdict = await self._llm().generate_structured(
                [
                    LLMMessage(
                        "system",
                        render(
                            "interview_verdict",
                            PROMPT_FILES["interview_verdict"],
                            language=ctx["language"],
                            level=ctx["level"],
                        ),
                    ),
                    LLMMessage("user", data_block("interview_data", transcript) + "\nПодведи итог интервью."),
                ],
                InterviewVerdict,
                temperature=self._settings.llm_evaluation_temperature,
                max_tokens=3000,
            )
            return verdict.model_dump()
        except LLMError:
            logger.warning("interview_verdict_fallback")
            weak = [t["topic"] for t in transcript if (t.get("score") or 0) < 0.5][:5]
            return {
                "summary": "Итоговый разбор от ИИ недоступен, ниже — оценки по каждому ответу.",
                "strengths": [],
                "gaps": weak,
                "study_plan": [f"Повторить тему «{w}»" for w in weak],
                "final_statement": "Смотрите оценки по рубрике по каждому вопросу.",
            }

    async def _finalize(self, uow: UnitOfWork, interview: InterviewSession, verdict: dict | None) -> None:
        answered = [t for t in interview.turns if t.answered_at is not None and t.rubric is not None]
        if answered:
            interview.overall_score = round(sum(t.score or 0 for t in answered) / len(answered) * 10, 2)
            interview.rubric_avg = {
                a: round(sum(t.rubric[a] for t in answered) / len(answered), 2) for a in RUBRIC_AXES
            }
        else:
            interview.overall_score, interview.rubric_avg = 0.0, {a: 0.0 for a in RUBRIC_AXES}
        interview.verdict = verdict or {
            "summary": "Интервью завершено без ответов.",
            "strengths": [],
            "gaps": [],
            "study_plan": [],
            "final_statement": "Недостаточно данных для оценки.",
        }
        interview.status = InterviewStatus.FINISHED.value
        interview.finished_at = _now()
        topics = tuple(TopicResult(t.topic, t.score or 0.0) for t in answered)
        await self._bus.publish(
            InterviewFinished(
                interview.user_id,
                interview.id,
                interview.language_id,
                interview.level_id,
                interview.overall_score or 0.0,
                topics,
            ),
            uow,
        )

    # ---------- finish early / read ----------

    async def finish(self, user_id: int, interview_id: int) -> InterviewResultOut:
        async with self._uow() as uow:
            interview = await self._load_owned(uow, user_id, interview_id, for_update=True)
            if interview.status == InterviewStatus.FINISHED.value:
                return self._result(interview)
            if interview.status != InterviewStatus.AWAITING_ANSWER.value:
                raise ConflictError("Дождитесь оценки последнего ответа")
            unanswered = [t for t in interview.turns if t.answered_at is None]
            for t in unanswered:
                interview.turns.remove(t)  # delete-orphan removes the row
            answered = self._answered(interview)
            interview.status = InterviewStatus.EVALUATING.value
            await uow.commit()
            ctx = {"language": interview.language.name, "level": interview.level.name}
            transcript = [
                {
                    "n": t.index,
                    "topic": t.topic,
                    "question": t.question,
                    "answer": (t.answer or "")[:1500],
                    "skipped": t.skipped,
                    "score": t.score,
                    "rubric": t.rubric,
                }
                for t in answered
            ]
        verdict = await self._verdict(ctx, transcript) if transcript else None
        async with self._uow() as uow:
            interview = await self._load_owned(uow, user_id, interview_id, for_update=True)
            await self._finalize(uow, interview, verdict)
            await uow.commit()
            interview = await self._load_owned(uow, user_id, interview_id)
            return self._result(interview)

    async def result(self, user_id: int, interview_id: int) -> InterviewResultOut:
        async with self._uow() as uow:
            return self._result(await self._load_owned(uow, user_id, interview_id))

    async def list(self, user_id: int, *, limit: int, offset: int) -> Page[InterviewSummary]:
        async with self._uow() as uow:
            rows, total = await uow.interviews.list_for_user(user_id, limit=limit, offset=offset)
        items = [
            InterviewSummary(
                interview_id=i.id,
                status=i.status,
                language=i.language.name,
                level=i.level.name,
                mode=i.mode,
                overall_score=i.overall_score,
                created_at=i.created_at,
                finished_at=i.finished_at,
            )
            for i in rows
        ]
        return Page[InterviewSummary](items=items, total=total, limit=limit, offset=offset)
