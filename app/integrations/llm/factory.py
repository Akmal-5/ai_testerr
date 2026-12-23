"""Factory + Strategy: build the LLM client from settings. Changing provider = changing .env only (T1)."""

from __future__ import annotations

import httpx

from app.core.settings import Settings
from app.integrations.llm.anthropic import AnthropicTransport
from app.integrations.llm.base import LLMTransport
from app.integrations.llm.decorators import FallbackTransport, LoggingTransport, RetryingTransport
from app.integrations.llm.fake import FakeTransport
from app.integrations.llm.openai_compat import OpenAICompatTransport
from app.integrations.llm.structured import StructuredLLMClient


def build_transport(
    provider: str, *, http: httpx.AsyncClient, model: str, api_key: str, base_url: str, settings: Settings
) -> LLMTransport:
    if provider == "openai_compat":
        return OpenAICompatTransport(
            http=http,
            base_url=base_url,
            api_key=api_key,
            model=model,
            json_mode=settings.llm_json_mode,
            timeout=settings.llm_timeout_seconds,
        )
    if provider == "anthropic":
        return AnthropicTransport(
            http=http, api_key=api_key, model=model, base_url=base_url, timeout=settings.llm_timeout_seconds
        )
    if provider == "fake":
        return FakeTransport()
    raise ValueError(f"Unknown LLM provider: {provider}")


def _decorate(transport: LLMTransport, settings: Settings) -> LLMTransport:
    retrying = RetryingTransport(
        transport, max_retries=settings.llm_max_retries, backoff_base=settings.llm_backoff_base_seconds
    )
    return LoggingTransport(retrying)


def build_llm_client(settings: Settings, http: httpx.AsyncClient) -> StructuredLLMClient:
    key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else ""
    primary = _decorate(
        build_transport(
            settings.llm_provider,
            http=http,
            model=settings.llm_model,
            api_key=key,
            base_url=settings.llm_base_url,
            settings=settings,
        ),
        settings,
    )
    transport: LLMTransport = primary
    if settings.llm_fallback_provider:
        fb_key = settings.llm_fallback_api_key.get_secret_value() if settings.llm_fallback_api_key else ""
        fallback = _decorate(
            build_transport(
                settings.llm_fallback_provider,
                http=http,
                model=settings.llm_fallback_model,
                api_key=fb_key,
                base_url=settings.llm_fallback_base_url,
                settings=settings,
            ),
            settings,
        )
        transport = FallbackTransport(primary, fallback)
    return StructuredLLMClient(transport, invalid_retries=settings.llm_invalid_response_retries)
