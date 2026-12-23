"""Passwords, JWT (PyJWT), verification codes (T6, B8, H5, H6, H8)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import AuthenticationError

PASSWORD_MIN_BYTES = 8
PASSWORD_MAX_BYTES = 72  # bcrypt 5.x raises ValueError above 72 bytes

# Pre-computed hash so that "unknown user" costs the same time as "wrong password" (H8: no user enumeration by timing)
_DUMMY_HASH = bcrypt.hashpw(b"dummy-password-for-timing", bcrypt.gensalt()).decode()


def password_error(password: str) -> str | None:
    size = len(password.encode("utf-8"))
    if size < PASSWORD_MIN_BYTES:
        return f"Пароль должен быть не короче {PASSWORD_MIN_BYTES} байт"
    if size > PASSWORD_MAX_BYTES:
        return f"Пароль должен быть не длиннее {PASSWORD_MAX_BYTES} байт (кириллица занимает 2 байта на символ)"
    return None


async def hash_password(password: str) -> str:
    return (await run_in_threadpool(bcrypt.hashpw, password.encode("utf-8"), bcrypt.gensalt())).decode()


async def verify_password(password: str, password_hash: str | None) -> bool:
    data = password.encode("utf-8")
    if len(data) > PASSWORD_MAX_BYTES:
        data = data[:PASSWORD_MAX_BYTES]
    target = (password_hash or _DUMMY_HASH).encode()
    ok = await run_in_threadpool(bcrypt.checkpw, data, target)
    return ok and password_hash is not None


def generate_code(digits: int = 6) -> str:
    return "".join(str(secrets.randbelow(10)) for _ in range(digits))


def hash_secret(value: str, key: str) -> str:
    return hmac.new(key.encode(), value.encode(), hashlib.sha256).hexdigest()


def codes_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


class TokenService:
    def __init__(self, secret: str, algorithm: str, access_ttl: timedelta) -> None:
        self._secret = secret
        self._algorithm = algorithm
        self._ttl = access_ttl

    @property
    def access_ttl_seconds(self) -> int:
        return int(self._ttl.total_seconds())

    def create_access(self, user_id: int) -> str:
        now = datetime.now(UTC)
        payload = {"sub": str(user_id), "type": "access", "iat": now, "exp": now + self._ttl}
        return jwt.encode(payload, self._secret, algorithm=self._algorithm)

    def decode_access(self, token: str) -> int:
        try:
            payload = jwt.decode(
                token, self._secret, algorithms=[self._algorithm], options={"require": ["exp", "sub", "type"]}
            )
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationError("Срок действия токена истёк") from exc
        except jwt.PyJWTError as exc:
            raise AuthenticationError("Недействительный токен") from exc
        if payload.get("type") != "access":
            raise AuthenticationError("Недействительный токен")
        try:
            return int(payload["sub"])
        except (TypeError, ValueError) as exc:
            raise AuthenticationError("Недействительный токен") from exc
