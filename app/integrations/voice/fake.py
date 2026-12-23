"""Deterministic voice providers for tests and for running without keys (LLM_PROVIDER=fake)."""

from __future__ import annotations

from app.integrations.voice.base import Transcript, VoiceGender, VoiceLanguage

# One silent MPEG-1 Layer III frame (128 kbps, 44.1 kHz): a valid, playable MP3.
_SILENT_FRAME = bytes.fromhex("fffb9064") + bytes(413)


class FakeSTT:
    name = "fake"

    def __init__(self, text: str = "Это тестовый голосовой ответ: список изменяемый, а кортеж нет.") -> None:
        self.text = text
        self.calls: list[dict] = []

    async def transcribe(
        self, audio: bytes, *, filename: str, content_type: str, language: str | None, prompt: str | None
    ) -> Transcript:
        self.calls.append({"bytes": len(audio), "filename": filename, "language": language})
        return Transcript(text=self.text, language=language or "ru", duration_seconds=3.0)


class FakeTTS:
    name = "fake"
    media_type = "audio/mpeg"

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def synthesize(self, text: str, *, language: VoiceLanguage, gender: VoiceGender) -> bytes:
        self.calls.append({"text": text, "language": language, "gender": gender})
        return _SILENT_FRAME * 20
