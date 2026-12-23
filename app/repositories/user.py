from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, func, or_, select

from app.models import PendingRegistration, RefreshToken, Subscription, User
from app.repositories.base import Repository, escape_like


class UserRepository(Repository):
    async def get(self, user_id: int) -> User | None:
        return await self.session.get(User, user_id)

    async def get_by_login(self, login: str) -> User | None:
        login = login.strip()
        stmt = select(User).where(
            or_(func.lower(User.username) == login.lower(), func.lower(User.email) == login.lower())
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def username_taken(self, username: str) -> bool:
        stmt = select(User.id).where(func.lower(User.username) == username.lower())
        return (await self.session.execute(stmt)).first() is not None

    async def email_taken(self, email: str) -> bool:
        stmt = select(User.id).where(func.lower(User.email) == email.lower())
        return (await self.session.execute(stmt)).first() is not None

    def add(self, user: User) -> None:
        self.session.add(user)

    async def search(self, prefix: str, *, exclude_id: int, limit: int, offset: int) -> tuple[list[User], int]:
        cond = (User.username.ilike(escape_like(prefix) + "%", escape="\\"), User.id != exclude_id)
        total = await self.session.scalar(select(func.count()).select_from(User).where(*cond))
        rows = await self.session.execute(select(User).where(*cond).order_by(User.username).limit(limit).offset(offset))
        return list(rows.scalars()), int(total or 0)

    async def follow_counts(self, user_id: int) -> tuple[int, int]:
        followers = await self.session.scalar(
            select(func.count()).select_from(Subscription).where(Subscription.following_id == user_id)
        )
        following = await self.session.scalar(
            select(func.count()).select_from(Subscription).where(Subscription.follower_id == user_id)
        )
        return int(followers or 0), int(following or 0)


class PendingRegistrationRepository(Repository):
    async def get_by_email(self, email: str) -> PendingRegistration | None:
        stmt = select(PendingRegistration).where(func.lower(PendingRegistration.email) == email.lower())
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_username(self, username: str) -> PendingRegistration | None:
        stmt = select(PendingRegistration).where(func.lower(PendingRegistration.username) == username.lower())
        return (await self.session.execute(stmt)).scalar_one_or_none()

    def add(self, draft: PendingRegistration) -> None:
        self.session.add(draft)

    async def delete(self, draft: PendingRegistration) -> None:
        await self.session.delete(draft)

    async def delete_expired(self, now: datetime) -> int:
        result = await self.session.execute(delete(PendingRegistration).where(PendingRegistration.expires_at < now))
        return result.rowcount or 0


class RefreshTokenRepository(Repository):
    def add(self, token: RefreshToken) -> None:
        self.session.add(token)

    async def get_by_hash(self, token_hash: str, *, for_update: bool = False) -> RefreshToken | None:
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        if for_update and self.dialect in ("postgresql", "mysql", "mariadb"):
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def delete_expired(self, now: datetime) -> int:
        result = await self.session.execute(delete(RefreshToken).where(RefreshToken.expires_at < now))
        return result.rowcount or 0
