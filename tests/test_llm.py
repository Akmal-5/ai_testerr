"""T2/T1: parser, structured client retries, transports, retry/fallback decorators."""

from __future__ import annotations

import json

import httpx
import pytest

from app.core.exceptions import LLMError, LLMInvalidResponseError
from app.integrations.llm.anthropic import AnthropicTransport
from app.integrations.llm.base import LLMMessage, LLMRequest, usage_meter
from app.integrations.llm.decorators import FallbackTransport, LoggingTransport, RetryingTransport
from app.integrations.llm.fake import FakeLLMClient, FakeTransport, auto_respond
from app.integrations.llm.openai_compat import OpenAICompatTransport
from app.integrations.llm.parser import ResponseParseError, ResponseParser, extract_json
from app.integrations.llm.schemas import GeneratedQuiz, QuizEvaluation, TurnAssessment
from app.integrations.llm.structured import StructuredLLMClient

QUIZ = {"questions": [{"text": f"Вопрос номер {i}: объясните тему?", "topic": f"тема {i}"} for i in range(10)]}
MSG = [LLMMessage("system", "s"), LLMMessage("user", "u")]


def _req() -> LLMRequest:
    return LLMRequest(MSG, "GeneratedQuiz", GeneratedQuiz.model_json_schema(), 0.1, 100)


# ---------- parser ----------


def test_extract_json_from_markdown_fence() -> None:
    assert extract_json("```json\n" + json.dumps(QUIZ) + "\n```") == QUIZ


def test_extract_json_with_text_around() -> None:
    text = "Конечно! Вот вопросы:\n" + json.dumps(QUIZ, ensure_ascii=False) + "\nУдачи на собеседовании {не JSON}"
    assert extract_json(text) == QUIZ


def test_extract_json_braces_inside_strings() -> None:
    assert extract_json('prefix {"a": "x } y { z", "b": {"c": 1}} suffix') == {"a": "x } y { z", "b": {"c": 1}}


@pytest.mark.parametrize("text", ["", "   ", "no json here", "```json\n```"])
def test_extract_json_fails_cleanly(text: str) -> None:
    with pytest.raises(ResponseParseError):
        extract_json(text)


def test_nine_questions_rejected() -> None:
    with pytest.raises(ResponseParseError, match="questions"):
        ResponseParser().parse(json.dumps({"questions": QUIZ["questions"][:9]}), GeneratedQuiz)


def test_duplicate_questions_rejected() -> None:
    dup = {"questions": [*QUIZ["questions"][:9], QUIZ["questions"][0]]}
    with pytest.raises(ResponseParseError, match="unique"):
        ResponseParser().parse(json.dumps(dup), GeneratedQuiz)


def test_evaluation_requires_every_question_and_score_range() -> None:
    good = json.loads(
        auto_respond(
            LLMRequest(
                [
                    LLMMessage(
                        "user", "<candidate_answers>[" + ",".join(['{"answer":"x"}'] * 10) + "]</candidate_answers>"
                    )
                ],
                "QuizEvaluation",
                {},
                0,
                1,
            )
        )
    )
    ResponseParser().parse(json.dumps(good), QuizEvaluation)
    bad = json.loads(json.dumps(good))
    bad["items"][0]["score"] = 7
    with pytest.raises(ResponseParseError, match="score"):
        ResponseParser().parse(json.dumps(bad), QuizEvaluation)
    bad = json.loads(json.dumps(good))
    bad["items"][1]["n"] = 1
    with pytest.raises(ResponseParseError):
        ResponseParser().parse(json.dumps(bad), QuizEvaluation)


def test_turn_assessment_needs_question_unless_finish() -> None:
    base = {
        "rubric": {"correctness": 3, "depth": 2, "tradeoffs": 1, "clarity": 3},
        "feedback": "ok",
        "reference_answer": "ref",
    }
    ResponseParser().parse(json.dumps({**base, "next_action": "finish"}), TurnAssessment)
    with pytest.raises(ResponseParseError):
        ResponseParser().parse(json.dumps({**base, "next_action": "follow_up"}), TurnAssessment)


# ---------- structured client ----------


async def test_structured_retries_with_validation_hint_then_succeeds() -> None:
    client = FakeLLMClient(["```json\n" + json.dumps({"questions": QUIZ["questions"][:9]}) + "\n```", json.dumps(QUIZ)])
    result = await client.generate_structured(MSG, GeneratedQuiz, temperature=0.5, max_tokens=100)
    assert len(result.questions) == 10
    second = client.transport.requests[1]
    assert "rejected by the validator" in second.messages[-1].content
    assert second.messages[-2].role == "assistant"


async def test_structured_gives_up_with_domain_error() -> None:
    client = FakeLLMClient(["", "garbage", '{"questions": []}'])
    with pytest.raises(LLMInvalidResponseError):
        await client.generate_structured(MSG, GeneratedQuiz, temperature=0.5, max_tokens=100)
    assert len(client.transport.requests) == 3  # 1 + 2 retries


# ---------- decorators ----------


async def test_retry_only_on_retryable_errors() -> None:
    slept: list[float] = []

    async def sleep(d: float) -> None:
        slept.append(d)

    inner = FakeTransport(
        [LLMError(retryable=True, status=429), LLMError(retryable=True, status=503), json.dumps(QUIZ)]
    )
    result = await RetryingTransport(inner, max_retries=3, backoff_base=1.0, sleep=sleep).complete(_req())
    assert json.loads(result.text) == QUIZ
    assert len(slept) == 2 and slept[1] > slept[0]  # exponential backoff

    inner = FakeTransport([LLMError(retryable=False, status=400), json.dumps(QUIZ)])
    with pytest.raises(LLMError):
        await RetryingTransport(inner, max_retries=3, sleep=sleep).complete(_req())
    assert len(inner.requests) == 1


async def test_timeout_is_retried_then_raised() -> None:
    async def sleep(_: float) -> None: ...

    def timeout(_: LLMRequest) -> str:
        raise LLMError(retryable=True)

    inner = FakeTransport([timeout] * 5)
    with pytest.raises(LLMError):
        await RetryingTransport(inner, max_retries=2, sleep=sleep).complete(_req())
    assert len(inner.requests) == 3


async def test_fallback_and_usage_metering() -> None:
    primary = FakeTransport([LLMError(retryable=True, status=500), LLMError(retryable=True, status=500)])
    secondary = FakeTransport(["oops", json.dumps(QUIZ)])
    client = StructuredLLMClient(FallbackTransport(LoggingTransport(primary), LoggingTransport(secondary)))
    with usage_meter() as meter:
        result = await client.generate_structured(MSG, GeneratedQuiz, temperature=0.5, max_tokens=100)
    assert len(result.questions) == 10 and len(secondary.requests) == 2
    assert meter.calls == 2 and meter.total_tokens > 0


# ---------- provider adapters over a mocked HTTP API ----------


async def test_openai_compat_payload_and_parsing() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        seen["auth"] = request.headers["authorization"]
        return httpx.Response(
            200,
            json={
                "model": "m",
                "choices": [{"message": {"content": "```json\n{}\n```"}, "finish_reason": "length"}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 22},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        t = OpenAICompatTransport(http=http, base_url="https://llm.example/v1", api_key="k", model="m")
        raw = await t.complete(_req())
    assert seen["response_format"]["type"] == "json_schema"
    assert seen["auth"] == "Bearer k" and seen["model"] == "m"
    assert raw.input_tokens == 11 and raw.output_tokens == 22 and raw.truncated


@pytest.mark.parametrize(("status", "retryable"), [(429, True), (500, True), (503, True), (400, False), (401, False)])
async def test_openai_compat_error_classification(status: int, retryable: bool) -> None:
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(status, text="err"))) as http:
        t = OpenAICompatTransport(http=http, base_url="https://llm.example/v1", api_key="k", model="m")
        with pytest.raises(LLMError) as info:
            await t.complete(_req())
    assert info.value.retryable is retryable


async def test_openai_compat_network_timeout_is_retryable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        t = OpenAICompatTransport(http=http, base_url="https://llm.example/v1", api_key="k", model="m")
        with pytest.raises(LLMError) as info:
            await t.complete(_req())
    assert info.value.retryable


async def test_anthropic_tool_use_is_returned_as_json() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "model": "claude",
                "stop_reason": "tool_use",
                "usage": {"input_tokens": 5, "output_tokens": 6},
                "content": [{"type": "tool_use", "name": "submit_result", "input": QUIZ}],
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        raw = await AnthropicTransport(http=http, api_key="k", model="claude").complete(_req())
    assert json.loads(raw.text) == QUIZ
    assert seen["tool_choice"] == {"type": "tool", "name": "submit_result"}
    assert seen["system"] == "s" and all(m["role"] != "system" for m in seen["messages"])
