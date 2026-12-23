from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.core.deps import ContainerDep, CurrentUser, PageParams
from app.schemas.common import MessageOut, Page
from app.schemas.users import MyProfile, PublicProfile, UserShort

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=MyProfile, summary="Мой профиль (с email)")
async def me(user: CurrentUser, c: ContainerDep) -> MyProfile:
    return await c.users.my_profile(user.id)


@router.get("/search", response_model=Page[UserShort], summary="Поиск по началу ника")
async def search(
    user: CurrentUser,
    c: ContainerDep,
    page: PageParams,
    q: Annotated[str, Query(min_length=2, max_length=32)],
) -> Page[UserShort]:
    return await c.users.search(user.id, q, limit=page.limit, offset=page.offset)


@router.get("/{user_id}", response_model=PublicProfile, summary="Публичный профиль (без email)")
async def profile(user_id: int, user: CurrentUser, c: ContainerDep) -> PublicProfile:
    return await c.users.public_profile(user.id, user_id)


@router.post("/{user_id}/follow", status_code=status.HTTP_201_CREATED, response_model=MessageOut, summary="Подписаться")
async def follow(user_id: int, user: CurrentUser, c: ContainerDep) -> MessageOut:
    await c.users.follow(user.id, user_id)
    return MessageOut(message="Вы подписались")


@router.delete(
    "/{user_id}/follow", status_code=status.HTTP_204_NO_CONTENT, response_class=Response, summary="Отписаться"
)
async def unfollow(user_id: int, user: CurrentUser, c: ContainerDep) -> Response:
    await c.users.unfollow(user.id, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{user_id}/followers", response_model=Page[UserShort], summary="Подписчики")
async def followers(user_id: int, user: CurrentUser, c: ContainerDep, page: PageParams) -> Page[UserShort]:
    return await c.users.followers(user_id, limit=page.limit, offset=page.offset)


@router.get("/{user_id}/following", response_model=Page[UserShort], summary="Подписки")
async def following(user_id: int, user: CurrentUser, c: ContainerDep, page: PageParams) -> Page[UserShort]:
    return await c.users.following(user_id, limit=page.limit, offset=page.offset)
