"""Builds voice providers from settings."""

from __future__ import annotations

import httpx

from app.core.settings import Settings
from app.integrations.voice.base import SpeechToText, TextToSpeech

DEFAULT_STT_BASE_URL = "https://api.groq.com/openai/v1"


def build_stt(settings: Settings, http: httpx.AsyncClient) -> SpeechToText | None:
    provider = settings.stt_provider
    if provider == "none":
        return None
    if provider == "fake":
        from app.integrations.voice.fake import FakeSTT

        return FakeSTT()
    from app.integrations.voice.openai_stt import OpenAICompatSTT

    key = settings.voice_stt_api_key or settings.llm_api_key
    return OpenAICompatSTT(
        http=http,
        base_url=settings.voice_stt_base_url or settings.llm_base_url or DEFAULT_STT_BASE_URL,
        api_key=key.get_secret_value() if key else "",
        model=settings.voice_stt_model,
        timeout=settings.voice_timeout_seconds,
    )


def build_tts(settings: Settings, http: httpx.AsyncClient) -> TextToSpeech | None:
    provider = settings.tts_provider
    if provider == "none":
        return None
    if provider == "fake":
        from app.integrations.voice.fake import FakeTTS

        return FakeTTS()
    if provider == "openai_compat":
        from app.integrations.voice.openai_tts import OpenAICompatTTS

        return OpenAICompatTTS(
            http=http,
            base_url=settings.voice_tts_base_url,
            api_key=settings.voice_tts_api_key.get_secret_value() if settings.voice_tts_api_key else "",
            model=settings.voice_tts_model,
            voices={"female": settings.voice_tts_voice_female, "male": settings.voice_tts_voice_male},
            timeout=settings.voice_timeout_seconds,
        )
    from app.integrations.voice.edge_tts_provider import EdgeTTS

    return EdgeTTS(
        voices={
            ("ru", "female"): settings.voice_edge_ru_female,
            ("ru", "male"): settings.voice_edge_ru_male,
            ("en", "female"): settings.voice_edge_en_female,
            ("en", "male"): settings.voice_edge_en_male,
        },
        rate=settings.voice_edge_rate,
        proxy=settings.voice_edge_proxy or None,
        timeout=settings.voice_timeout_seconds,
    )
