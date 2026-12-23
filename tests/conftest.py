"""Fixtures: app on SQLite (default) or PostgreSQL (TEST_DATABASE_URL), FakeLLMClient, console email."""

from __future__ import annotations

import os
import re
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy import text

import app.models  # noqa: F401
from app.core.container import Container
from app.core.settings import Settings
from app.db.base import Base
from app.db.session import create_engine
from app.integrations.email.console import ConsoleEmailSender
from app.integrations.llm.fake import FakeLLMClient
from app.main import create_app
from app.models import Level, ProgrammingLanguage

TEST_DB = os.getenv("TEST_DATABASE_URL")


def make_settings(database_url: str, **overrides: object) -> Settings:
    base = dict(
        database_url=database_url,
        secret_key="test-secret-key-0123456789-abcdefghijkl",
        environment="test",
        log_json=False,
        log_level="WARNING",
        cors_origins=["http://localhost:5500"],
        llm_provider="fake",
        email_provider="console",
        llm_backoff_base_seconds=0.0,
    )
    base.update(overrides)
    return Settings(_env_file=None, **base)  # type: ignore[arg-type,call-arg]


@pytest.fixture
async def db_url(tmp_path) -> AsyncIterator[str]:
    if TEST_DB:
        yield TEST_DB
    else:
        yield f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"


@pytest.fixture
async def container(db_url: str) -> AsyncIterator[Container]:
    settings = make_settings(db_url)
    engine = create_engine(db_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    c = Container(settings, engine=engine)
    async with c.uow() as uow:
        uow.session.add_all([ProgrammingLanguage(name=n) for n in ("Python", "C#", "PHP")])
        uow.session.add_all([Level(name=n, rank=r) for n, r in (("Junior", 1), ("Middle", 2), ("Senior", 3))])
        await uow.commit()
    c.use_llm(FakeLLMClient())
    c.use_email(ConsoleEmailSender())
    yield c
    if TEST_DB:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
    await c.close()


@pytest.fixture
def fake(container: Container):
    """The FakeTransport behind the container's LLM client; push() raw replies or exceptions."""
    return container.llm().transport


@pytest.fixture
def outbox(container: Container) -> list[dict[str, str]]:
    return container.email().outbox


@pytest.fixture
async def client(container: Container) -> AsyncIterator[httpx.AsyncClient]:
    application = create_app(container.settings, container)
    application.state.container = container
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def last_code(outbox: list[dict[str, str]], email: str) -> str:
    message = [m for m in outbox if m["to"] == email][-1]
    return re.search(r"\b(\d{6})\b", message["text"]).group(1)


class Api:
    def __init__(self, client: httpx.AsyncClient, outbox: list[dict[str, str]]) -> None:
        self.client = client
        self.outbox = outbox

    async def signup(self, username: str | None = None, password: str = "password123") -> dict:
        username = username or "u_" + uuid.uuid4().hex[:8]
        email = f"{username}@example.com"
        r = await self.client.post(
            "/api/v1/auth/register", json={"username": username, "email": email, "password": password}
        )
        assert r.status_code == 202, r.text
        r = await self.client.post("/api/v1/auth/verify", json={"email": email, "code": last_code(self.outbox, email)})
        assert r.status_code == 201, r.text
        tokens = r.json()
        me = await self.client.get("/api/v1/users/me", headers=auth(tokens["access_token"]))
        return {
            "username": username,
            "email": email,
            "password": password,
            "id": me.json()["id"],
            **tokens,
            "h": auth(tokens["access_token"]),
        }

    async def start_quiz(self, user: dict, language_id: int = 1, level_id: int = 1) -> httpx.Response:
        return await self.client.post(
            "/api/v1/quiz/sessions", json={"language_id": language_id, "level_id": level_id}, headers=user["h"]
        )

    async def submit(
        self,
        user: dict,
        session: dict,
        answer=lambda i, q: (
            "Подробный ответ по существу: определение, пример применения и ограничения подхода в реальном проекте."
        ),
        skipped=lambda i, q: False,
    ) -> httpx.Response:
        answers = [
            {"question_id": q["id"], "answer": answer(i, q), "skipped": skipped(i, q)}
            for i, q in enumerate(session["questions"])
        ]
        return await self.client.post(
            f"/api/v1/quiz/sessions/{session['session_id']}/answers", json={"answers": answers}, headers=user["h"]
        )


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def api(client: httpx.AsyncClient, outbox: list[dict[str, str]]) -> Api:
    return Api(client, outbox)


def assert_error(response: httpx.Response, status: int, code: str | None = None) -> dict:
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"error"}, body
    err = body["error"]
    assert err["code"] and err["message"] and err["request_id"], err
    if code:
        assert err["code"] == code, err
    return err


async def sql(container: Container, query: str, **params: object) -> list:
    async with container.uow() as uow:
        return list((await uow.session.execute(text(query), params)).all())
