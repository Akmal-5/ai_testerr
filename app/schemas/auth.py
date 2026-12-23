from __future__ import annotations

import re

from pydantic import EmailStr, Field, field_validator

from app.core.security import password_error
from app.schemas.common import DTO

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")


class RegisterIn(DTO):
    username: str = Field(min_length=3, max_length=32, examples=["dilshod"])
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)

    @field_validator("username")
    @classmethod
    def _username(cls, value: str) -> str:
        value = value.strip()
        if not USERNAME_RE.fullmatch(value):
            raise ValueError("ник: 3–32 символа, латиница, цифры, точка, дефис или подчёркивание")
        return value

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("password")
    @classmethod
    def _password(cls, value: str) -> str:
        error = password_error(value)
        if error:
            raise ValueError(error)
        return value


class RegisterOut(DTO):
    message: str
    expires_in: int


class VerifyIn(DTO):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return value.strip().lower()


class ResendIn(DTO):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return value.strip().lower()


class LoginIn(DTO):
    username: str = Field(min_length=1, max_length=254, description="Ник или email")
    password: str = Field(min_length=1, max_length=200)


class RefreshIn(DTO):
    refresh_token: str = Field(min_length=10, max_length=200)


class TokenPair(DTO):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
