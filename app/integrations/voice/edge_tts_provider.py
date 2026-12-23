"""Natural neural voices from Microsoft Edge Read Aloud (free, no key). Returns MP3."""

from __future__ import annotations

import logging

from app.core.exceptions import VoiceError
from app.integrations.voice.base import VoiceGender, VoiceLanguage

logger = logging.getLogger("app.voice")


class EdgeTTS:
    media_type = "audio/mpeg"

    def __init__(self, *, voices: dict[tuple[str, str], str], rate: str, proxy: str | None, timeout: float) -> None:
        self.name = "edge"
        self._voices = voices
        self._rate = rate
        self._proxy = proxy or None
        self._timeout = int(timeout)

    async def synthesize(self, text: str, *, language: VoiceLanguage, gender: VoiceGender) -> bytes:
        import edge_tts  # imported lazily: heavy dependency, not needed in tests

        voice = self._voices[(language, gender)]
        communicate = edge_tts.Communicate(
            text,
            voice,
            rate=self._rate,
            proxy=self._proxy,
            connect_timeout=10,
            receive_timeout=self._timeout,
        )
        chunks: list[bytes] = []
        try:
            async for chunk in communicate.stream():
                if chunk.get("type") == "audio" and chunk.get("data"):
                    chunks.append(chunk["data"])
        except Exception as exc:  # edge_tts raises aiohttp and its own errors
            logger.warning("tts_edge_failed", extra={"reason": type(exc).__name__, "error_message": str(exc)[:200]})
            raise VoiceError() from exc
        audio = b"".join(chunks)
        if not audio:
            raise VoiceError()
        return audio
