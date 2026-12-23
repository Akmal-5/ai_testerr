"""Composition root. Heavy clients (HTTP, LLM, email) are created lazily on first use, never at import (B1)."""

from __future__ import annotations

from datetime import timedelta
from functools import cached_property

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.rate_limit import LoginGuard, SlidingWindowLimiter
from app.core.security import TokenService
from app.core.settings import Settings
from app.db.session import create_engine, create_sessionmaker
from app.db.uow import UnitOfWork
from app.domain.events import EventBus
from app.integrations.email.base import EmailSender
from app.integrations.llm.base import LLMClient
from app.integrations.voice.base import SpeechToText, TextToSpeech
from app.services.auth import AuthService
from app.services.career import CareerService
from app.services.interview import InterviewService
from app.services.progress import register_handlers
from app.services.quiz import QuizService
from app.services.skills import SkillService
from app.services.users import ReferenceService, UserService
from app.services.voice import VoiceService


class Container:
    def __init__(self, settings: Settings, *, engine: AsyncEngine | None = None) -> None:
        self.settings = settings
        self.engine = engine or create_engine(settings.database_url, echo=settings.db_echo)
        self.sessionmaker: async_sessionmaker[AsyncSession] = create_sessionmaker(self.engine)
        self.limiter = SlidingWindowLimiter()
        self.login_guard = LoginGuard(settings.login_max_failures, settings.login_lockout_minutes * 60)
        self.tokens = TokenService(
            settings.secret_key.get_secret_value(),
            settings.jwt_algorithm,
            timedelta(minutes=settings.access_token_ttl_minutes),
        )
        self.bus = EventBus()
        register_handlers(self.bus)
        self._llm_override: LLMClient | None = None
        self._email_override: EmailSender | None = None
        self._stt_override: SpeechToText | None = None
        self._tts_override: TextToSpeech | None = None

    def uow(self) -> UnitOfWork:
        return UnitOfWork(self.sessionmaker)

    @cached_property
    def http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0))

    @cached_property
    def _llm(self) -> LLMClient:
        from app.integrations.llm.factory import build_llm_client

        return build_llm_client(self.settings, self.http)

    def llm(self) -> LLMClient:
        return self._llm_override or self._llm

    def use_llm(self, client: LLMClient) -> None:
        self._llm_override = client

    @cached_property
    def _stt(self) -> SpeechToText | None:
        from app.integrations.voice.factory import build_stt

        return build_stt(self.settings, self.http)

    @cached_property
    def _tts(self) -> TextToSpeech | None:
        from app.integrations.voice.factory import build_tts

        return build_tts(self.settings, self.http)

    def stt(self) -> SpeechToText | None:
        return self._stt_override or self._stt

    def tts(self) -> TextToSpeech | None:
        return self._tts_override or self._tts

    def use_voice(self, *, stt: SpeechToText | None = None, tts: TextToSpeech | None = None) -> None:
        self._stt_override = stt
        self._tts_override = tts

    @cached_property
    def _email(self) -> EmailSender:
        if self.settings.email_provider == "console":
            from app.integrations.email.console import ConsoleEmailSender

            return ConsoleEmailSender()
        from app.integrations.email.brevo import BrevoEmailSender

        s = self.settings
        return BrevoEmailSender(
            http=self.http,
            api_key=s.brevo_api_key.get_secret_value() if s.brevo_api_key else "",
            api_url=s.brevo_api_url,
            sender_name=s.email_sender_name,
            sender_address=s.email_sender_address,
            timeout=s.email_timeout_seconds,
        )

    def email(self) -> EmailSender:
        return self._email_override or self._email

    def use_email(self, sender: EmailSender) -> None:
        self._email_override = sender

    @cached_property
    def auth(self) -> AuthService:
        return AuthService(
            self.uow,
            settings=self.settings,
            tokens=self.tokens,
            email=_LazyEmail(self),
            limiter=self.limiter,
            login_guard=self.login_guard,
        )

    @cached_property
    def users(self) -> UserService:
        return UserService(self.uow)

    @cached_property
    def reference(self) -> ReferenceService:
        return ReferenceService(self.uow)

    @cached_property
    def quiz(self) -> QuizService:
        return QuizService(self.uow, llm=self.llm, settings=self.settings, bus=self.bus)

    @cached_property
    def interviews(self) -> InterviewService:
        return InterviewService(self.uow, llm=self.llm, settings=self.settings, bus=self.bus)

    @cached_property
    def career(self) -> CareerService:
        return CareerService(llm=self.llm, settings=self.settings, limiter=self.limiter)

    @cached_property
    def voice(self) -> VoiceService:
        return VoiceService(stt=self.stt, tts=self.tts, settings=self.settings, limiter=self.limiter)

    @cached_property
    def skills(self) -> SkillService:
        return SkillService(self.uow)

    async def close(self) -> None:
        if "http" in self.__dict__:
            await self.http.aclose()
        await self.engine.dispose()


class _LazyEmail:
    def __init__(self, container: Container) -> None:
        self._c = container

    async def send(self, *, to: str, subject: str, text: str) -> None:
        await self._c.email().send(to=to, subject=subject, text=text)
