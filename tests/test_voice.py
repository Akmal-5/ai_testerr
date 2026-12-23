"""Voice messages: config, transcription (Whisper), natural speech (TTS), limits and text preparation."""

from __future__ import annotations

import httpx
import pytest

from app.core.exceptions import VoiceError
from app.integrations.voice.fake import FakeSTT, FakeTTS
from app.services.voice import is_hallucination, speech_text
from tests.conftest import assert_error, make_settings

P = "/api/v1/voice"


@pytest.fixture
def voice(container):
    stt, tts = FakeSTT(), FakeTTS()
    container.use_voice(stt=stt, tts=tts)
    return stt, tts


async def test_config_is_public(client: httpx.AsyncClient) -> None:
    r = await client.get(f"{P}/config")
    assert r.status_code == 200
    body = r.json()
    assert body["stt_enabled"] is True and body["tts_enabled"] is True
    assert body["tts_languages"] == ["ru", "en"]
    assert body["max_audio_seconds"] == 180


async def test_transcribe_requires_auth(client: httpx.AsyncClient) -> None:
    r = await client.post(f"{P}/transcribe", files={"file": ("a.m4a", b"123", "audio/mp4")})
    assert_error(r, 401, "AUTHENTICATION_ERROR")


async def test_transcribe_returns_text_and_passes_hint(api, voice) -> None:
    stt, _ = voice
    u = await api.signup()
    r = await api.client.post(
        f"{P}/transcribe",
        headers=u["h"],
        files={"file": ("answer.m4a", b"\x00" * 2048, "audio/mp4")},
        data={"language": "ru", "hint": "Что такое GIL?"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["text"].startswith("Это тестовый")
    assert stt.calls[-1] == {"bytes": 2048, "filename": "voice.m4a", "language": "ru"}


async def test_transcribe_rejects_bad_format_and_empty(api, voice) -> None:
    u = await api.signup()
    r = await api.client.post(f"{P}/transcribe", headers=u["h"], files={"file": ("cv.pdf", b"%PDF", "application/pdf")})
    assert_error(r, 422, "VALIDATION_ERROR")
    r = await api.client.post(f"{P}/transcribe", headers=u["h"], files={"file": ("a.m4a", b"", "audio/mp4")})
    assert_error(r, 422, "VALIDATION_ERROR")


async def test_transcribe_filters_whisper_hallucinations(api, voice) -> None:
    stt, _ = voice
    stt.text = "Продолжение следует..."
    u = await api.signup()
    r = await api.client.post(f"{P}/transcribe", headers=u["h"], files={"file": ("a.m4a", b"1" * 100, "audio/mp4")})
    err = assert_error(r, 422, "VALIDATION_ERROR")
    assert "разобрать речь" in err["message"]


async def test_speak_returns_mp3_and_caches(api, voice) -> None:
    _, tts = voice
    u = await api.signup()
    body = {"text": "Что такое **GIL**?\n```python\nprint(1)\n```", "language": "ru", "voice": "male"}
    r1 = await api.client.post(f"{P}/speak", headers=u["h"], json=body)
    assert r1.status_code == 200
    assert r1.headers["content-type"] == "audio/mpeg"
    assert r1.content[:2] == b"\xff\xfb"
    r2 = await api.client.post(f"{P}/speak", headers=u["h"], json=body)
    assert r2.content == r1.content
    assert len(tts.calls) == 1  # second call served from cache
    assert tts.calls[0]["gender"] == "male"
    assert "print" not in tts.calls[0]["text"] and "**" not in tts.calls[0]["text"]


async def test_speak_validation(api, voice) -> None:
    u = await api.signup()
    r = await api.client.post(f"{P}/speak", headers=u["h"], json={"text": "", "language": "ru"})
    assert_error(r, 422, "VALIDATION_ERROR")
    r = await api.client.post(f"{P}/speak", headers=u["h"], json={"text": "hi", "language": "tg"})
    assert_error(r, 422, "VALIDATION_ERROR")


async def test_speak_provider_failure_is_502(api, container) -> None:
    class Broken(FakeTTS):
        async def synthesize(self, text, *, language, gender):  # type: ignore[override]
            raise VoiceError()

    container.use_voice(stt=FakeSTT(), tts=Broken())
    u = await api.signup()
    r = await api.client.post(f"{P}/speak", headers=u["h"], json={"text": "Привет", "language": "ru"})
    assert_error(r, 502, "VOICE_ERROR")


async def test_transcribe_rate_limit(api, voice, container) -> None:
    container.settings.voice_stt_hourly_limit = 2
    u = await api.signup()
    for _ in range(2):
        r = await api.client.post(f"{P}/transcribe", headers=u["h"], files={"file": ("a.ogg", b"1", "audio/ogg")})
        assert r.status_code == 200
    r = await api.client.post(f"{P}/transcribe", headers=u["h"], files={"file": ("a.ogg", b"1", "audio/ogg")})
    assert_error(r, 429, "RATE_LIMIT")
    assert int(r.headers["Retry-After"]) > 0


def test_speech_text_cleans_markup_and_cuts_on_sentence() -> None:
    assert speech_text("- **Первое**\n- `второе`", "ru", 3000) == "Первое второе"
    assert "код" in speech_text("Смотри ```x = 1```", "ru", 3000)
    long = "Короткое предложение. " * 30
    cut = speech_text(long, "ru", 100)
    assert len(cut) <= 100 and cut.endswith(".")


def test_hallucination_detector() -> None:
    assert is_hallucination("Субтитры сделал DimaTorzok")
    assert is_hallucination("  ...  ")
    assert not is_hallucination("GIL мешает потокам выполнять байт-код параллельно")


def test_auto_providers_follow_keys() -> None:
    s = make_settings("sqlite+aiosqlite://")
    assert (s.stt_provider, s.tts_provider) == ("fake", "fake")
    s = make_settings(
        "sqlite+aiosqlite://", llm_provider="openai_compat", llm_model="m", llm_api_key="k", llm_base_url="https://x"
    )
    assert (s.stt_provider, s.tts_provider) == ("openai_compat", "edge")
    s = make_settings("sqlite+aiosqlite://", llm_provider="anthropic", llm_model="m", llm_api_key="k")
    assert s.stt_provider == "none"
