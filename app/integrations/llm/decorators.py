"""Decorators around LLMTransport: retry with backoff, logging/usage, fallback (T1, Decorator pattern)."""

from __future__ import annotations

import asyncio
import logging
import random
import time

from app.core.exceptions import LLMError
from app.integrations.llm.base import LLMRawResponse, LLMRequest, LLMTransport

logger = logging.getLogger("app.llm")


class RetryingTransport:
    """Retries only retryable failures: 429, 5xx, timeouts, network errors."""

    def __init__(
        self, inner: LLMTransport, *, max_retries: int = 3, backoff_base: float = 1.0, sleep=asyncio.sleep
    ) -> None:
        self.inner = inner
        self.name = inner.name
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self._sleep = sleep

    async def complete(self, request: LLMRequest) -> LLMRawResponse:
        attempt = 0
        while True:
            try:
                return await self.inner.complete(request)
            except LLMError as exc:
                if not exc.retryable or attempt >= self.max_retries:
                    raise
                delay = self.backoff_base * (2**attempt) + random.uniform(0, self.backoff_base / 2)
                logger.warning(
                    "llm_retry",
                    extra={
                        "provider": self.name,
                        "attempt": attempt + 1,
                        "delay": round(delay, 2),
                        "status": exc.status,
                    },
                )
                await self._sleep(delay)
                attempt += 1


class LoggingTransport:
    def __init__(self, inner: LLMTransport) -> None:
        self.inner = inner
        self.name = inner.name

    async def complete(self, request: LLMRequest) -> LLMRawResponse:
        started = time.perf_counter()
        try:
            response = await self.inner.complete(request)
        except LLMError as exc:
            logger.error(
                "llm_call_failed",
                extra={
                    "provider": self.name,
                    "schema": request.schema_name,
                    "latency_ms": round((time.perf_counter() - started) * 1000),
                    "status": exc.status,
                },
            )
            raise
        logger.info(
            "llm_call",
            extra={
                "provider": response.provider,
                "model": response.model,
                "schema": request.schema_name,
                "latency_ms": round((time.perf_counter() - started) * 1000),
                "input_tokens": response.input_tokens,
                "output_tokens": response.output_tokens,
                "truncated": response.truncated,
            },
        )
        return response


class FallbackTransport:
    def __init__(self, primary: LLMTransport, fallback: LLMTransport) -> None:
        self.primary = primary
        self.fallback = fallback
        self.name = f"{primary.name}->{fallback.name}"

    async def complete(self, request: LLMRequest) -> LLMRawResponse:
        try:
            return await self.primary.complete(request)
        except LLMError as exc:
            logger.warning(
                "llm_fallback", extra={"from": self.primary.name, "to": self.fallback.name, "reason": exc.code}
            )
            return await self.fallback.complete(request)
