from __future__ import annotations

import asyncio
import os

from alembic import context
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.ext.asyncio import create_async_engine

import app.models  # noqa: F401 - registers tables
from app.db.base import Base
from app.db.url import normalize_database_url

config = context.config
target_metadata = Base.metadata


class _DbSettings(BaseSettings):
    """Only DATABASE_URL: migrations must not require LLM / email settings."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
    database_url: str = ""


def _url() -> str:
    url = os.getenv("DATABASE_URL") or _DbSettings().database_url
    if not url:
        raise RuntimeError("DATABASE_URL is not set (environment or .env)")
    return normalize_database_url(url)


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def _do_run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        render_as_batch=connection.dialect.name == "sqlite",
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = create_async_engine(_url())
    async with engine.connect() as connection:
        await connection.run_sync(_do_run)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
