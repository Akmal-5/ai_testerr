"""State machine for QuizSession (T5, State pattern)."""

from __future__ import annotations

from enum import StrEnum

from app.core.exceptions import ConflictError


class QuizStatus(StrEnum):
    CREATED = "CREATED"  # row exists, questions are being generated
    IN_PROGRESS = "IN_PROGRESS"  # questions issued, waiting for answers
    EVALUATING = "EVALUATING"  # answers accepted once, LLM is grading (blocks parallel resubmits)
    EVALUATED = "EVALUATED"  # final
    EXPIRED = "EXPIRED"  # final: not answered in time
    FAILED = "FAILED"  # final: generation failed


_TRANSITIONS: dict[QuizStatus, frozenset[QuizStatus]] = {
    QuizStatus.CREATED: frozenset({QuizStatus.IN_PROGRESS, QuizStatus.FAILED, QuizStatus.EXPIRED}),
    QuizStatus.IN_PROGRESS: frozenset({QuizStatus.EVALUATING, QuizStatus.EXPIRED}),
    QuizStatus.EVALUATING: frozenset({QuizStatus.EVALUATED, QuizStatus.IN_PROGRESS}),  # back on LLM failure
    QuizStatus.EVALUATED: frozenset(),
    QuizStatus.EXPIRED: frozenset(),
    QuizStatus.FAILED: frozenset(),
}

_CONFLICT_MESSAGES = {
    QuizStatus.EVALUATED: "Ответы на эту сессию уже приняты и оценены",
    QuizStatus.EVALUATING: "Ответы уже приняты, идёт оценка",
    QuizStatus.EXPIRED: "Время сессии истекло, начните новый квиз",
    QuizStatus.FAILED: "Сессия не была создана, начните новый квиз",
    QuizStatus.CREATED: "Вопросы ещё генерируются",
}


class QuizStateMachine:
    def __init__(self, status: str) -> None:
        self.status = QuizStatus(status)

    def can(self, target: QuizStatus) -> bool:
        return target in _TRANSITIONS[self.status]

    def transition(self, target: QuizStatus) -> QuizStatus:
        if not self.can(target):
            raise ConflictError(_CONFLICT_MESSAGES.get(self.status, f"Недопустимый переход {self.status} → {target}"))
        self.status = target
        return target
