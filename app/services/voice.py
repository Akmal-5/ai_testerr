"""Voice messages: transcribe the user's spoken answer, voice the assistant's texts with a natural voice."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections import OrderedDict
from collections.abc import Callable

from app.core.exceptions import ValidationAppError
from app.core.rate_limit import SlidingWindowLimiter
from app.core.settings import Settings
from app.integrations.voice.base import SpeechToText, TextToSpeech, VoiceGender, VoiceLanguage
from app.schemas.voice import TranscriptOut, VoiceConfigOut

logger = logging.getLogger("app.voice")

AUDIO_EXTENSIONS = frozenset({"m4a", "mp4", "aac", "mp3", "mpeg", "mpga", "wav", "ogg", "oga", "opus", "webm", "flac"})
_MIME = {
    "m4a": "audio/mp4",
    "mp4": "audio/mp4",
    "aac": "audio/aac",
    "mp3": "audio/mpeg",
    "mpeg": "audio/mpeg",
    "mpga": "audio/mpeg",
    "wav": "audio/wav",
    "ogg": "audio/ogg",
    "oga": "audio/ogg",
    "opus": "audio/ogg",
    "webm": "audio/webm",
    "flac": "audio/flac",
}

# Technical vocabulary steers Whisper towards correct spelling of terms spoken in Russian speech.
_GLOSSARY = (
    "Python, GIL, asyncio, Django, FastAPI, Flask, SQLAlchemy, PostgreSQL, MySQL, Redis, Docker, Kubernetes, "
    "C#, .NET, ASP.NET, LINQ, async/await, PHP, Laravel, Symfony, Composer, REST API, HTTP, JSON, SQL, ORM, "
    "SOLID, ООП, Git, CI/CD, микросервисы."
)

# Phrases Whisper is known to invent on silence or noise (subtitle credits from its training data).
_HALLUCINATIONS = (
    "продолжение следует",
    "субтитры",
    "редактор субтитров",
    "корректор",
    "спасибо за просмотр",
    "подписывайтесь на канал",
    "ставьте лайки",
    "dimatorzok",
    "thank you for watching",
    "thanks for watching",
    "please subscribe",
    "amara.org",
)

_CODE_BLOCK = re.compile(r"```.*?```", re.DOTALL)
_MARKUP = re.compile(r"[`*_#>|]+")
_BULLET = re.compile(r"^\s*(?:[-•]|\d+[.)])\s+", re.MULTILINE)
_SPACES = re.compile(r"\s+")
_SENTENCE_END = re.compile(r"[.!?…](?=\s|$)")


def is_hallucination(text: str) -> bool:
    norm = re.sub(r"[^\w\s.]", " ", text.lower())
    norm = _SPACES.sub(" ", norm).strip(" .")
    if not norm:
        return True
    return any(norm.startswith(p) or norm == p for p in _HALLUCINATIONS) and len(norm) < 120


def speech_text(text: str, language: VoiceLanguage, max_chars: int) -> str:
    """Turn assistant text (may contain markdown and code) into something pleasant to listen to."""
    code_note = " (пример кода смотри на экране) " if language == "ru" else " (see the code example on screen) "
    text = _CODE_BLOCK.sub(code_note, text)
    text = _BULLET.sub("", text)
    text = _MARKUP.sub(" ", text)
    text = _SPACES.sub(" ", text).strip()
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    ends = list(_SENTENCE_END.finditer(cut))
    if ends and ends[-1].end() > max_chars // 2:
        return cut[: ends[-1].end()].strip()
    return cut.rsplit(" ", 1)[0].strip() + "…"


def extension_of(filename: str | None) -> str:
    name = (filename or "").lower()
    return name.rsplit(".", 1)[-1] if "." in name else ""


class VoiceService:
    def __init__(
        self,
        *,
        stt: Callable[[], SpeechToText | None],
        tts: Callable[[], TextToSpeech | None],
        settings: Settings,
        limiter: SlidingWindowLimiter,
    ) -> None:
        self._stt = stt
        self._tts = tts
        self._settings = settings
        self._limiter = limiter
        self._cache: OrderedDict[str, bytes] = OrderedDict()
        self._inflight: dict[str, asyncio.Future[bytes]] = {}

    def config(self) -> VoiceConfigOut:
        s = self._settings
        return VoiceConfigOut(
            stt_enabled=s.stt_provider != "none",
            tts_enabled=s.tts_provider != "none",
            tts_languages=["ru", "en"],
            voices=["female", "male"],
            max_audio_seconds=s.voice_max_audio_seconds,
            max_audio_bytes=s.voice_max_audio_bytes,
            max_tts_chars=s.voice_max_tts_chars,
        )

    async def transcribe(
        self,
        user_id: int,
        audio: bytes,
        *,
        filename: str | None,
        language: str | None,
        hint: str | None,
    ) -> TranscriptOut:
        stt = self._stt()
        if stt is None:
            raise ValidationAppError("Распознавание речи отключено на сервере. Напишите ответ текстом")
        ext = extension_of(filename)
        if ext not in AUDIO_EXTENSIONS:
            raise ValidationAppError("Неподдерживаемый формат аудио. Нужен m4a, mp3, wav, ogg или webm")
        if not audio:
            raise ValidationAppError("Пустая запись. Попробуйте ещё раз")
        if len(audio) > self._settings.voice_max_audio_bytes:
            mb = self._settings.voice_max_audio_bytes // (1024 * 1024)
            raise ValidationAppError(f"Запись слишком длинная: максимум {mb} МБ")
        self._limiter.hit(
            f"voice:stt:{user_id}",
            limit=self._settings.voice_stt_hourly_limit,
            window_seconds=3600,
            message="Слишком много голосовых за час. Попробуйте позже или напишите текстом",
        )
        prompt = _GLOSSARY
        if hint:
            prompt = hint.strip()[:400] + " " + _GLOSSARY
        result = await stt.transcribe(
            audio,
            filename=f"voice.{ext}",
            content_type=_MIME[ext],
            language=language if language in ("ru", "en") else None,
            prompt=prompt,
        )
        text = result.text.strip()
        if not text or is_hallucination(text):
            raise ValidationAppError("Не удалось разобрать речь. Говорите ближе к микрофону и попробуйте ещё раз")
        if len(text) > 5000:
            text = text[:5000]
        return TranscriptOut(text=text, language=result.language, duration_seconds=result.duration_seconds)

    async def speak(
        self, user_id: int, text: str, *, language: VoiceLanguage, gender: VoiceGender
    ) -> tuple[bytes, str]:
        tts = self._tts()
        if tts is None:
            raise ValidationAppError("Озвучка отключена на сервере")
        prepared = speech_text(text, language, self._settings.voice_max_tts_chars)
        if not prepared:
            raise ValidationAppError("Нечего озвучивать")
        key = hashlib.sha256(f"{tts.name}|{language}|{gender}|{prepared}".encode()).hexdigest()
        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return cached, tts.media_type
        pending = self._inflight.get(key)
        if pending is not None:  # same text requested twice at once: synthesize once
            return await asyncio.shield(pending), tts.media_type
        self._limiter.hit(
            f"voice:tts:{user_id}",
            limit=self._settings.voice_tts_hourly_limit,
            window_seconds=3600,
            message="Слишком много озвучек за час, попробуйте позже",
        )
        future: asyncio.Future[bytes] = asyncio.get_running_loop().create_future()
        self._inflight[key] = future
        try:
            audio = await tts.synthesize(prepared, language=language, gender=gender)
        except BaseException as exc:
            future.set_exception(exc)
            future.exception()  # mark as retrieved: nobody else may be waiting
            raise
        finally:
            self._inflight.pop(key, None)
        future.set_result(audio)
        self._cache[key] = audio
        while len(self._cache) > self._settings.voice_tts_cache_items:
            self._cache.popitem(last=False)
        return audio, tts.media_type
