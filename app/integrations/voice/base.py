"""Contracts for voice providers. Services depend only on these protocols."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

VoiceLanguage = Literal["ru", "en"]
VoiceGender = Literal["female", "male"]


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str | None
    duration_seconds: float | None


class SpeechToText(Protocol):
    name: str

    async def transcribe(
        self, audio: bytes, *, filename: str, content_type: str, language: str | None, prompt: str | None
    ) -> Transcript: ...


class TextToSpeech(Protocol):
    name: str
    media_type: str

    async def synthesize(self, text: str, *, language: VoiceLanguage, gender: VoiceGender) -> bytes: ...
