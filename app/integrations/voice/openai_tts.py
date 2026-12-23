"""Text-to-speech through an OpenAI-compatible /audio/speech endpoint (e.g. OpenAI gpt-4o-mini-tts)."""

from __future__ import annotations

import logging

import httpx

from app.core.exceptions import RateLimitError, VoiceError
from app.integrations.voice.base import VoiceGender, VoiceLanguage

logger = logging.getLogger("app.voice")

_INSTRUCTIONS = {
    "ru": "Говори по-русски тепло и спокойно, как дружелюбный наставник на техническом собеседовании. "
    "Естественные паузы, без спешки, без театральности.",
    "en": "Speak warmly and naturally, like a friendly senior engineer mentoring a candidate. Clear, relaxed pace.",
}


class OpenAICompatTTS:
    media_type = "audio/mpeg"

    def __init__(
        self,
        *,
        http: httpx.AsyncClient,
        base_url: str,
        api_key: str,
        model: str,
        voices: dict[str, str],
        timeout: float,
    ) -> None:
        self.name = "openai_compat"
        self._http = http
        self._url = base_url.rstrip("/") + "/audio/speech"
        self._key = api_key
        self._model = model
        self._voices = voices
        self._timeout = timeout

    async def synthesize(self, text: str, *, language: VoiceLanguage, gender: VoiceGender) -> bytes:
        payload = {
            "model": self._model,
            "voice": self._voices[gender],
            "input": text,
            "response_format": "mp3",
            "instructions": _INSTRUCTIONS[language],
        }
        try:
            response = await self._http.post(
                self._url, json=payload, headers={"Authorization": f"Bearer {self._key}"}, timeout=self._timeout
            )
        except httpx.HTTPError as exc:
            logger.warning("tts_transport_error", extra={"reason": type(exc).__name__})
            raise VoiceError() from exc
        if response.status_code == 429:
            raise RateLimitError("Сервис озвучки перегружен, попробуйте через минуту", retry_after=60)
        if response.status_code != 200 or not response.content:
            logger.warning("tts_bad_status", extra={"status": response.status_code, "body": response.text[:300]})
            raise VoiceError()
        return response.content
