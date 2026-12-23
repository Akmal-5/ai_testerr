from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.core.deps import ContainerDep, client_ip
from app.schemas.auth import LoginIn, RefreshIn, RegisterIn, RegisterOut, ResendIn, TokenPair, VerifyIn
from app.schemas.common import MessageOut

router = APIRouter(prefix="/auth", tags=["Auth"])
IP = Annotated[str, Depends(client_ip)]


@router.post(
    "/register", status_code=status.HTTP_202_ACCEPTED, response_model=RegisterOut, summary="Регистрация: код на email"
)
async def register(data: RegisterIn, c: ContainerDep, ip: IP) -> RegisterOut:
    return await c.auth.register(data, client_ip=ip)


@router.post("/resend-code", response_model=RegisterOut, summary="Отправить код ещё раз")
async def resend_code(data: ResendIn, c: ContainerDep) -> RegisterOut:
    return await c.auth.resend_code(data.email)


@router.post(
    "/verify", status_code=status.HTTP_201_CREATED, response_model=TokenPair, summary="Подтвердить email и войти"
)
async def verify(data: VerifyIn, c: ContainerDep) -> TokenPair:
    return await c.auth.verify(data)


@router.post("/login", response_model=TokenPair, summary="Вход по нику или email")
async def login(data: LoginIn, c: ContainerDep, ip: IP) -> TokenPair:
    return await c.auth.login(data, client_ip=ip)


@router.post("/refresh", response_model=TokenPair, summary="Новая пара токенов по refresh (ротация)")
async def refresh(data: RefreshIn, c: ContainerDep) -> TokenPair:
    return await c.auth.refresh(data.refresh_token)


@router.post("/logout", response_model=MessageOut, summary="Отозвать refresh-токен")
async def logout(data: RefreshIn, c: ContainerDep) -> MessageOut:
    await c.auth.logout(data.refresh_token)
    return MessageOut(message="Вы вышли")
