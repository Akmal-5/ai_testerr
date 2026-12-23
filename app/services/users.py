"""Profiles and subscriptions (T9, B6, H9, H10, M5, M8)."""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy.exc import IntegrityError

from app.core.exceptions import ConflictError, NotFoundError, ValidationAppError
from app.db.uow import UnitOfWork
from app.models import User
from app.schemas.common import Page
from app.schemas.reference import LanguageOut, LevelOut
from app.schemas.users import MyProfile, ProgressItem, PublicProfile, UserShort


class UserService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow = uow_factory

    async def _profile_parts(self, uow: UnitOfWork, user: User) -> dict:
        followers, following = await uow.users.follow_counts(user.id)
        progress = [
            ProgressItem(
                language_id=p.language_id,
                language=lang,
                level_id=p.level_id,
                level=lvl,
                sessions_count=p.sessions_count,
                best_score=round(p.best_score, 2),
                avg_score=round(p.avg_score, 2),
                last_score=round(p.last_score, 2),
            )
            for p, lang, lvl in await uow.progress.list_for_user(user.id)
        ]
        return {
            "id": user.id,
            "username": user.username,
            "created_at": user.created_at,
            "followers_count": followers,
            "following_count": following,
            "progress": progress,
        }

    async def my_profile(self, user_id: int) -> MyProfile:
        async with self._uow() as uow:
            user = await uow.users.get(user_id)
            if user is None:
                raise NotFoundError("Пользователь не найден")
            return MyProfile(email=user.email, **await self._profile_parts(uow, user))

    async def public_profile(self, viewer_id: int, user_id: int) -> PublicProfile:
        async with self._uow() as uow:
            user = await uow.users.get(user_id)
            if user is None:
                raise NotFoundError("Пользователь не найден")
            is_following = await uow.subscriptions.exists(viewer_id, user_id)
            return PublicProfile(is_following=is_following, **await self._profile_parts(uow, user))

    async def search(self, viewer_id: int, query: str, *, limit: int, offset: int) -> Page[UserShort]:
        query = query.strip()
        if len(query) < 2:
            raise ValidationAppError("Введите минимум 2 символа")
        async with self._uow() as uow:
            users, total = await uow.users.search(query, exclude_id=viewer_id, limit=limit, offset=offset)
        return Page[UserShort](
            items=[UserShort.model_validate(u) for u in users], total=total, limit=limit, offset=offset
        )

    async def follow(self, follower_id: int, target_id: int) -> None:
        if follower_id == target_id:
            raise ValidationAppError("Нельзя подписаться на себя")
        async with self._uow() as uow:
            if await uow.users.get(target_id) is None:
                raise NotFoundError("Пользователь не найден")
            if await uow.subscriptions.exists(follower_id, target_id):
                raise ConflictError("Вы уже подписаны на этого пользователя")
            uow.subscriptions.add(follower_id, target_id)
            try:
                await uow.commit()
            except IntegrityError as exc:  # concurrent duplicate (H10)
                raise ConflictError("Вы уже подписаны на этого пользователя") from exc

    async def unfollow(self, follower_id: int, target_id: int) -> None:
        async with self._uow() as uow:
            if not await uow.subscriptions.remove(follower_id, target_id):
                raise NotFoundError("Вы не подписаны на этого пользователя")
            await uow.commit()

    async def followers(self, user_id: int, *, limit: int, offset: int) -> Page[UserShort]:
        async with self._uow() as uow:
            if await uow.users.get(user_id) is None:
                raise NotFoundError("Пользователь не найден")
            users, total = await uow.subscriptions.followers(user_id, limit=limit, offset=offset)
        return Page[UserShort](
            items=[UserShort.model_validate(u) for u in users], total=total, limit=limit, offset=offset
        )

    async def following(self, user_id: int, *, limit: int, offset: int) -> Page[UserShort]:
        async with self._uow() as uow:
            if await uow.users.get(user_id) is None:
                raise NotFoundError("Пользователь не найден")
            users, total = await uow.subscriptions.following(user_id, limit=limit, offset=offset)
        return Page[UserShort](
            items=[UserShort.model_validate(u) for u in users], total=total, limit=limit, offset=offset
        )


class ReferenceService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow = uow_factory

    async def languages(self) -> list[LanguageOut]:
        async with self._uow() as uow:
            return [LanguageOut.model_validate(x) for x in await uow.reference.languages()]

    async def levels(self) -> list[LevelOut]:
        async with self._uow() as uow:
            return [LevelOut.model_validate(x) for x in await uow.reference.levels()]
