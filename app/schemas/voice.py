from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.schemas.common import DTO


class VoiceConfigOut(DTO):
    stt_enabled: bool
    tts_enabled: bool
    tts_languages: list[str]
    voices: list[str]
    max_audio_seconds: int
    max_audio_bytes: int
    max_tts_chars: int


class TranscriptOut(DTO):
    text: str
    language: str | None
    duration_seconds: float | None


class SpeakIn(DTO):
    text: str = Field(min_length=1, max_length=8000)
    language: Literal["ru", "en"] = "ru"
    voice: Literal["female", "male"] = "female"
