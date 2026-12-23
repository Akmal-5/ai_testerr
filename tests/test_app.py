"""Infrastructure: settings validation, /health, error format, request id, CORS (T4, T6, M1, M7)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from tests.conftest import assert_error, make_settings


def test_settings_are_validated_on_startup() -> None:
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        make_settings("sqlite+aiosqlite://", secret_key="short")
    with pytest.raises(ValidationError, match="CORS"):
        make_settings("sqlite+aiosqlite://", cors_origins=["*"])
    with pytest.raises(ValidationError, match="LLM_API_KEY"):
        make_settings("sqlite+aiosqlite://", llm_provider="openai_compat", llm_model="m", llm_base_url="https://x")
    with pytest.raises(ValidationError, match="BREVO"):
        make_settings("sqlite+aiosqlite://", email_provider="brevo")
    s = make_settings(
        "sqlite+aiosqlite://",
        llm_provider="openai_compat",
        llm_model="m",
        llm_api_key="k",
        llm_base_url="https://x",
        cors_origins="http://a.test, http://b.test",
    )
    assert s.cors_origins == ["http://a.test", "http://b.test"]


def test_no_llm_model_names_in_code() -> None:
    from pathlib import Path

    code = "\n".join(p.read_text(encoding="utf-8") for p in Path("app").rglob("*.py"))
    for name in ("llama", "gpt-oss", "claude-", "gemini", "qwen"):
        assert name not in code.lower(), name


async def test_health(client) -> None:
    r = await client.get("/health")
    assert r.status_code == 200 and r.json()["db"] == "ok"


async def test_error_format_and_request_id(client) -> None:
    r = await client.get("/api/v1/nope", headers={"X-Request-ID": "abc-123"})
    err = assert_error(r, 404)
    assert err["request_id"] == "abc-123" and r.headers["x-request-id"] == "abc-123"
    r = await client.post("/api/v1/auth/login", json={"username": "x"})
    assert_error(r, 422, "VALIDATION_ERROR")
    r = await client.post("/api/v1/auth/login", content=b"{bad json", headers={"content-type": "application/json"})
    assert_error(r, 422)
    r = await client.get("/api/v1/auth/login")
    assert_error(r, 405)


async def test_unhandled_exception_is_hidden(client, container, monkeypatch) -> None:
    async def boom(*_a, **_k):
        raise RuntimeError("secret internals")

    monkeypatch.setattr(container.reference, "languages", boom)
    from httpx import ASGITransport, AsyncClient

    from app.main import create_app

    application = create_app(container.settings, container)
    application.state.container = container
    async with AsyncClient(
        transport=ASGITransport(app=application, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        r = await c.get("/api/v1/reference/languages")
    assert_error(r, 500, "INTERNAL_ERROR")
    assert "secret" not in r.text


async def test_cors_whitelist(client) -> None:
    ok = await client.options(
        "/api/v1/auth/login", headers={"Origin": "http://localhost:5500", "Access-Control-Request-Method": "POST"}
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5500"
    bad = await client.options(
        "/api/v1/auth/login", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"}
    )
    assert "access-control-allow-origin" not in bad.headers


async def test_reference(client) -> None:
    assert (await client.get("/api/v1/reference/languages")).json() == [
        {"id": 1, "name": "Python"},
        {"id": 2, "name": "C#"},
        {"id": 3, "name": "PHP"},
    ]
    assert [lvl["name"] for lvl in (await client.get("/api/v1/reference/levels")).json()] == [
        "Junior",
        "Middle",
        "Senior",
    ]
