"""LLM abstractions (T1). Provider adapters implement LLMTransport; services depend only on LLMClient."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, TypeVar

from pydantic import BaseModel

Role = Literal["system", "user", "assistant"]
T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class LLMMessage:
    role: Role
    content: str


@dataclass(frozen=True)
class LLMRequest:
    messages: Sequence[LLMMessage]
    schema_name: str
    json_schema: dict[str, Any]
    temperature: float
    max_tokens: int


@dataclass(frozen=True)
class LLMRawResponse:
    text: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    truncated: bool = False


class LLMTransport(Protocol):
    """One provider call: messages in, raw text out. Raises LLMError (retryable or not)."""

    name: str

    async def complete(self, request: LLMRequest) -> LLMRawResponse: ...


class LLMClient(Protocol):
    async def generate_structured(
        self, messages: Sequence[LLMMessage], schema: type[T], *, temperature: float, max_tokens: int
    ) -> T: ...


@dataclass
class UsageMeter:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    providers: list[str] = field(default_factory=list)

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


_meter: ContextVar[UsageMeter | None] = ContextVar("llm_usage_meter", default=None)


@contextmanager
def usage_meter() -> Iterator[UsageMeter]:
    meter = UsageMeter()
    token = _meter.set(meter)
    try:
        yield meter
    finally:
        _meter.reset(token)


def record_usage(response: LLMRawResponse) -> None:
    meter = _meter.get()
    if meter is not None:
        meter.calls += 1
        meter.input_tokens += response.input_tokens
        meter.output_tokens += response.output_tokens
        meter.providers.append(f"{response.provider}:{response.model}")
