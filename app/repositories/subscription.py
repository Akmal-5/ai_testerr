from __future__ import annotations

from sqlalchemy import delete, func, select

from app.models import Subscription, User
from app.repositories.base import Repository


class SubscriptionRepository(Repository):
    async def exists(self, follower_id: int, following_id: int) -> bool:
        stmt = select(Subscription.id).where(
            Subscription.follower_id == follower_id, Subscription.following_id == following_id
        )
        return (await self.session.execute(stmt)).first() is not None

    def add(self, follower_id: int, following_id: int) -> Subscription:
        sub = Subscription(follower_id=follower_id, following_id=following_id)
        self.session.add(sub)
        return sub

    async def remove(self, follower_id: int, following_id: int) -> bool:
        result = await self.session.execute(
            delete(Subscription).where(
                Subscription.follower_id == follower_id, Subscription.following_id == following_id
            )
        )
        return bool(result.rowcount)

    async def followers(self, user_id: int, *, limit: int, offset: int) -> tuple[list[User], int]:
        cond = Subscription.following_id == user_id
        total = await self.session.scalar(select(func.count()).select_from(Subscription).where(cond))
        stmt = (
            select(User)
            .join(Subscription, Subscription.follower_id == User.id)
            .where(cond)
            .order_by(Subscription.created_at.desc(), User.id)
            .limit(limit)
            .offset(offset)
        )
        return list((await self.session.execute(stmt)).scalars()), int(total or 0)

    async def following(self, user_id: int, *, limit: int, offset: int) -> tuple[list[User], int]:
        cond = Subscription.follower_id == user_id
        total = await self.session.scalar(select(func.count()).select_from(Subscription).where(cond))
        stmt = (
            select(User)
            .join(Subscription, Subscription.following_id == User.id)
            .where(cond)
            .order_by(Subscription.created_at.desc(), User.id)
            .limit(limit)
            .offset(offset)
        )
        return list((await self.session.execute(stmt)).scalars()), int(total or 0)

    async def following_ids(self, user_id: int) -> list[int]:
        stmt = select(Subscription.following_id).where(Subscription.follower_id == user_id)
        return list((await self.session.execute(stmt)).scalars())
