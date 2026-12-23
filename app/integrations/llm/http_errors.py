from __future__ import annotations

import httpx

from app.core.exceptions import LLMError


def error_from_status(provider: str, response: httpx.Response) -> LLMError:
    status = response.status_code
    retryable = status == 429 or status >= 500
    snippet = response.text[:300].replace("\n", " ")
    err = LLMError(retryable=retryable, status=status)
    err.details = {"provider": provider, "status": status, "body": snippet}
    return err


def error_from_exception(provider: str, exc: Exception) -> LLMError:
    err = LLMError(retryable=isinstance(exc, (httpx.TimeoutException, httpx.TransportError)))
    err.details = {"provider": provider, "reason": type(exc).__name__}
    return err
