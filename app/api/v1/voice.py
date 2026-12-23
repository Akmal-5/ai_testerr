from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import Response

from app.core.deps import ContainerDep, CurrentUser
from app.schemas.voice import SpeakIn, TranscriptOut, VoiceConfigOut

router = APIRouter(prefix="/voice", tags=["Voice messages"])


@router.get("/config", response_model=VoiceConfigOut, summary="Что из голоса включено на сервере")
async def config(c: ContainerDep) -> VoiceConfigOut:
    return c.voice.config()


@router.post("/transcribe", response_model=TranscriptOut, summary="Голосовое сообщение → текст (Whisper)")
async def transcribe(
    user: CurrentUser,
    c: ContainerDep,
    file: Annotated[UploadFile, File(description="Запись: m4a, mp3, wav, ogg или webm, до 10 МБ")],
    language: Annotated[Literal["ru", "en", "auto"], Form()] = "auto",
    hint: Annotated[str | None, Form(max_length=1000, description="Текст вопроса: помогает распознать термины")] = None,
) -> TranscriptOut:
    audio = await file.read(c.settings.voice_max_audio_bytes + 1)
    return await c.voice.transcribe(user.id, audio, filename=file.filename, language=language, hint=hint)


@router.post(
    "/speak",
    response_class=Response,
    summary="Текст → естественная речь (MP3)",
    responses={200: {"content": {"audio/mpeg": {}}, "description": "MP3"}},
)
async def speak(data: SpeakIn, user: CurrentUser, c: ContainerDep) -> Response:
    audio, media_type = await c.voice.speak(user.id, data.text, language=data.language, gender=data.voice)
    return Response(content=audio, media_type=media_type, headers={"Cache-Control": "private, max-age=86400"})
