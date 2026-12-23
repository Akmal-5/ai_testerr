"""Speech-to-text through any OpenAI-compatible /audio/transcriptions endpoint (Groq Whisper by default)."""

from __future__ import annotations

import logging

import httpx

from app.core.exceptions import RateLimitError, VoiceError
from app.integrations.voice.base import Transcript

logger = logging.getLogger("app.voice")


class OpenAICompatSTT:
    def __init__(self, *, http: httpx.AsyncClient, base_url: str, api_key: str, model: str, timeout: float) -> None:
        self.name = "openai_compat"
        self._http = http
        self._url = base_url.rstrip("/") + "/audio/transcriptions"
        self._key = api_key
        self._model = model
        self._timeout = timeout

    async def transcribe(
        self, audio: bytes, *, filename: str, content_type: str, language: str | None, prompt: str | None
    ) -> Transcript:
        data: dict[str, str] = {"model": self._model, "response_format": "verbose_json", "temperature": "0"}
        if language:
            data["language"] = language
        if prompt:
            data["prompt"] = prompt
        try:
            response = await self._http.post(
                self._url,
                data=data,
                files={"file": (filename, audio, content_type)},
                headers={"Authorization": f"Bearer {self._key}"},
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            logger.warning("stt_transport_error", extra={"reason": type(exc).__name__})
            raise VoiceError() from exc
        if response.status_code == 429:
            raise RateLimitError("Сервис распознавания речи перегружен, попробуйте через минуту", retry_after=60)
        if response.status_code != 200:
            logger.warning("stt_bad_status", extra={"status": response.status_code, "body": response.text[:300]})
            raise VoiceError()
        body = response.json()
        duration = body.get("duration")
        return Transcript(
            text=str(body.get("text") or "").strip(),
            language=body.get("language"),
            duration_seconds=float(duration) if duration is not None else None,
        )
