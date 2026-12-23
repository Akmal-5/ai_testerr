"""In-process event bus (Observer). "Quiz finished" / "interview finished" fan out to independent handlers."""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar

logger = logging.getLogger("app.events")


@dataclass(frozen=True)
class TopicResult:
    topic: str
    score: float  # 0..1


@dataclass(frozen=True)
class QuizCompleted:
    user_id: int
    session_id: int
    language_id: int
    level_id: int
    total_score: float  # 0..10
    topics: tuple[TopicResult, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class InterviewFinished:
    user_id: int
    interview_id: int
    language_id: int
    level_id: int
    overall_score: float  # 0..10
    topics: tuple[TopicResult, ...] = field(default_factory=tuple)


E = TypeVar("E")
Handler = Callable[[Any, Any], Awaitable[None]]  # (event, uow)


class EventBus:
    """Handlers run inside the caller's Unit of Work so the result and its side effects commit atomically."""

    def __init__(self) -> None:
        self._handlers: dict[type, list[Handler]] = defaultdict(list)

    def subscribe(self, event_type: type[E], handler: Handler) -> None:
        self._handlers[event_type].append(handler)

    async def publish(self, event: object, uow: Any) -> None:
        for handler in self._handlers[type(event)]:
            logger.info("event", extra={"event": type(event).__name__, "handler": getattr(handler, "__name__", "?")})
            await handler(event, uow)
