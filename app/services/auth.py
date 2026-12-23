"""Registration by email code, login, refresh rotation (T6, T7, B8, H5-H8)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    RateLimitError,
    ValidationAppError,
)
from app.core.rate_limit import LoginGuard, SlidingWindowLimiter
from app.core.security import (
    TokenService,
    codes_equal,
    generate_code,
    hash_password,
    hash_secret,
    new_refresh_token,
    verify_password,
)
from app.core.settings import Settings
from app.db.uow import UnitOfWork
from app.integrations.email.base import EmailSender
from app.models import PendingRegistration, RefreshToken, User
from app.schemas.auth import LoginIn, RegisterIn, RegisterOut, TokenPair, VerifyIn

logger = logging.getLogger("app.auth")


def _now() -> datetime:
    return datetime.now(UTC)


class AuthService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        *,
        settings: Settings,
        tokens: TokenService,
        email: EmailSender,
        limiter: SlidingWindowLimiter,
        login_guard: LoginGuard,
    ) -> None:
        self._uow = uow_factory
        self._settings = settings
        self._tokens = tokens
        self._email = email
        self._limiter = limiter
        self._guard = login_guard
        self._key = settings.secret_key.get_secret_value()

    # ---------- registration ----------

    async def register(self, data: RegisterIn, *, client_ip: str) -> RegisterOut:
        self._limiter.hit(
            f"register:{client_ip}",
            limit=self._settings.register_per_ip_per_hour,
            window_seconds=3600,
            message="Слишком много регистраций с этого адреса, попробуйте позже",
        )
        self._limiter.hit(
            f"code:{data.email}",
            limit=self._settings.resend_per_email_per_hour,
            window_seconds=3600,
            message="Слишком много писем на этот адрес, попробуйте позже",
        )
        password_hash = await hash_password(data.password)
        code = generate_code()
        ttl = timedelta(minutes=self._settings.verification_code_ttl_minutes)
        async with self._uow() as uow:
            now = _now()
            await uow.pending.delete_expired(now)
            if await uow.users.username_taken(data.username):
                raise ConflictError("Этот ник уже занят")
            if await uow.users.email_taken(data.email):
                raise ConflictError("Этот email уже зарегистрирован")
            holder = await uow.pending.get_by_username(data.username)
            if holder is not None and holder.email != data.email:
                raise ConflictError("Этот ник уже занят")  # reserved by another pending registration (H6)
            draft = await uow.pending.get_by_email(data.email)
            if draft is None:
                draft = PendingRegistration(
                    email=data.email,
                    username=data.username,
                    password_hash=password_hash,
                    code_hash="",
                    expires_at=now + ttl,
                )
                uow.pending.add(draft)
            draft.username = data.username
            draft.password_hash = password_hash
            draft.code_hash = hash_secret(code, self._key)
            draft.attempts = 0
            draft.expires_at = now + ttl
            try:
                await uow.commit()
            except IntegrityError as exc:
                raise ConflictError("Этот ник или email уже заняты") from exc
        await self._send_code(data.email, code)
        return RegisterOut(message="Код подтверждения отправлен на email", expires_in=int(ttl.total_seconds()))

    async def resend_code(self, email: str) -> RegisterOut:
        self._limiter.hit(
            f"code:{email}",
            limit=self._settings.resend_per_email_per_hour,
            window_seconds=3600,
            message="Слишком много писем на этот адрес, попробуйте позже",
        )
        code = generate_code()
        ttl = timedelta(minutes=self._settings.verification_code_ttl_minutes)
        async with self._uow() as uow:
            draft = await uow.pending.get_by_email(email)
            if draft is None:
                raise NotFoundError("Регистрация с этим email не найдена или истекла, зарегистрируйтесь заново")
            draft.code_hash = hash_secret(code, self._key)
            draft.attempts = 0
            draft.expires_at = _now() + ttl
            await uow.commit()
        await self._send_code(email, code)
        return RegisterOut(message="Новый код отправлен на email", expires_in=int(ttl.total_seconds()))

    async def _send_code(self, email: str, code: str) -> None:
        minutes = self._settings.verification_code_ttl_minutes
        await self._email.send(
            to=email,
            subject="Код подтверждения AI Interview Prep",
            text=(
                f"Ваш код подтверждения: {code}\n\nКод действителен {minutes} минут. "
                "Если вы не регистрировались, просто проигнорируйте письмо."
            ),
        )

    async def verify(self, data: VerifyIn) -> TokenPair:
        async with self._uow() as uow:
            draft = await uow.pending.get_by_email(data.email)
            if draft is None:
                raise ValidationAppError("Сначала зарегистрируйтесь и запросите код")
            if draft.expires_at < _now():
                await uow.pending.delete(draft)
                await uow.commit()
                raise ValidationAppError("Код истёк, зарегистрируйтесь заново")
            if draft.attempts >= self._settings.verification_max_attempts:
                raise RateLimitError("Слишком много неверных попыток, запросите новый код")
            if not codes_equal(draft.code_hash, hash_secret(data.code, self._key)):
                draft.attempts += 1
                await uow.commit()
                left = self._settings.verification_max_attempts - draft.attempts
                raise ValidationAppError(f"Неверный код, осталось попыток: {max(left, 0)}")
            user = User(username=draft.username, email=draft.email, password_hash=draft.password_hash)
            uow.users.add(user)
            await uow.pending.delete(draft)
            try:
                await uow.flush()
            except IntegrityError as exc:
                raise ConflictError("Этот ник или email уже заняты") from exc
            pair = self._issue(uow, user.id)
            await uow.commit()
        logger.info("user_registered", extra={"user_id": user.id})
        return pair

    # ---------- login / tokens ----------

    async def login(self, data: LoginIn, *, client_ip: str) -> TokenPair:
        key = f"{data.username.strip().lower()}|{client_ip}"
        self._guard.check(key)
        self._limiter.hit(f"login-ip:{client_ip}", limit=60, window_seconds=60)
        async with self._uow() as uow:
            user = await uow.users.get_by_login(data.username)
            ok = await verify_password(data.password, user.password_hash if user else None)
            if not ok or user is None:
                self._guard.failed(key)
                raise AuthenticationError("Неверный логин или пароль")  # same message for both cases (H8)
            self._guard.succeeded(key)
            pair = self._issue(uow, user.id)
            await uow.commit()
        return pair

    async def refresh(self, refresh_token: str) -> TokenPair:
        token_hash = hash_secret(refresh_token, self._key)
        async with self._uow() as uow:
            row = await uow.refresh_tokens.get_by_hash(token_hash, for_update=True)
            now = _now()
            if row is None or row.expires_at < now:
                raise AuthenticationError("Сессия истекла, войдите заново")
            if row.revoked_at is not None:
                raise AuthenticationError("Refresh-токен уже использован, войдите заново")
            if await uow.users.get(row.user_id) is None:
                raise AuthenticationError("Пользователь не найден")
            row.revoked_at = now
            pair = self._issue(uow, row.user_id)
            await uow.commit()
        return pair

    async def logout(self, refresh_token: str) -> None:
        async with self._uow() as uow:
            row = await uow.refresh_tokens.get_by_hash(hash_secret(refresh_token, self._key))
            if row is not None and row.revoked_at is None:
                row.revoked_at = _now()
                await uow.commit()

    def _issue(self, uow: UnitOfWork, user_id: int) -> TokenPair:
        raw = new_refresh_token()
        uow.refresh_tokens.add(
            RefreshToken(
                user_id=user_id,
                token_hash=hash_secret(raw, self._key),
                expires_at=_now() + timedelta(days=self._settings.refresh_token_ttl_days),
            )
        )
        return TokenPair(
            access_token=self._tokens.create_access(user_id),
            refresh_token=raw,
            expires_in=self._tokens.access_ttl_seconds,
        )

    async def current_user(self, access_token: str) -> User:
        user_id = self._tokens.decode_access(access_token)
        async with self._uow() as uow:
            user = await uow.users.get(user_id)
        if user is None:
            raise AuthenticationError("Пользователь не найден")  # token of a deleted user (H5)
        return user

    async def cleanup(self) -> tuple[int, int]:
        async with self._uow() as uow:
            now = _now()
            drafts = await uow.pending.delete_expired(now)
            tokens = await uow.refresh_tokens.delete_expired(now)
            await uow.commit()
        return drafts, tokens
