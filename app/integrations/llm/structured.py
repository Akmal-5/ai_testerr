"""StructuredLLMClient: transport + parser + validation retries with an error hint (T2)."""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from typing import TypeVar

from pydantic import BaseModel

from app.core.exceptions import LLMInvalidResponseError
from app.integrations.llm.base import LLMMessage, LLMRequest, LLMTransport, record_usage
from app.integrations.llm.parser import ResponseParseError, ResponseParser

T = TypeVar("T", bound=BaseModel)
logger = logging.getLogger("app.llm")


class StructuredLLMClient:
    def __init__(
        self, transport: LLMTransport, *, invalid_retries: int = 2, parser: ResponseParser | None = None
    ) -> None:
        self.transport = transport
        self.invalid_retries = invalid_retries
        self.parser = parser or ResponseParser()

    async def generate_structured(
        self, messages: Sequence[LLMMessage], schema: type[T], *, temperature: float, max_tokens: int
    ) -> T:
        json_schema = schema.model_json_schema()
        history = list(messages)
        last_error = ""
        for attempt in range(self.invalid_retries + 1):
            raw = await self.transport.complete(
                LLMRequest(history, schema.__name__, json_schema, temperature, max_tokens)
            )
            record_usage(raw)  # every call counts towards the session budget, including invalid replies
            try:
                return self.parser.parse(raw.text, schema)
            except ResponseParseError as exc:
                last_error = str(exc)
                logger.warning(
                    "llm_invalid_response",
                    extra={
                        "schema": schema.__name__,
                        "attempt": attempt + 1,
                        "error": last_error,
                        "truncated": raw.truncated,
                    },
                )
                hint = (
                    "Your previous reply was rejected by the validator: "
                    f"{last_error}. "
                    + ("It was cut off by the length limit, so be more concise. " if raw.truncated else "")
                    + "Reply again with ONLY one JSON object that matches this JSON Schema, "
                    "no markdown, no text before or after:\n" + json.dumps(json_schema, ensure_ascii=False)
                )
                history = [*messages, LLMMessage("assistant", (raw.text or "")[:4000]), LLMMessage("user", hint)]
        raise LLMInvalidResponseError(details={"schema": schema.__name__, "reason": last_error[:300]})
