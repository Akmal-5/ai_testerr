"""Registration, email, login, JWT (B8, H5, H6, H7, H8, T6, T7)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.exceptions import EmailDeliveryError
from tests.conftest import assert_error, auth, last_code, sql

R = "/api/v1/auth"


async def test_full_registration_flow(api, client, outbox) -> None:
    user = await api.signup("dilshod")
    assert user["token_type"] == "bearer" and user["expires_in"] == 30 * 60
    me = (await client.get("/api/v1/users/me", headers=user["h"])).json()
    assert me["username"] == "dilshod" and me["email"] == "dilshod@example.com"
    assert me["progress"] == []  # no empty progress row on registration (B7)
    login = await client.post(f"{R}/login", json={"username": "DILSHOD", "password": "password123"})
    assert login.status_code == 200
    by_email = await client.post(f"{R}/login", json={"username": "dilshod@example.com", "password": "password123"})
    assert by_email.status_code == 200


async def test_code_is_random_and_stored_hashed(api, client, outbox, container) -> None:
    await client.post(f"{R}/register", json={"username": "hashme", "email": "h@example.com", "password": "password123"})
    code = last_code(outbox, "h@example.com")
    rows = await sql(container, "select code_hash from pending_registrations where email='h@example.com'")
    assert len(rows[0][0]) == 64 and code not in rows[0][0]


@pytest.mark.parametrize(
    ("password", "fragment"),
    [("1234567", "не короче 8"), ("Пароль" * 8, "не длиннее 72"), ("x" * 73, "не длиннее 72")],
)
async def test_password_length_in_bytes(client, password, fragment) -> None:
    r = await client.post(
        f"{R}/register", json={"username": "pw_user", "email": "pw@example.com", "password": password}
    )
    err = assert_error(r, 422, "VALIDATION_ERROR")
    assert fragment in err["message"]


async def test_password_exactly_72_bytes_works(api) -> None:
    await api.signup("exact72", password="Ж" * 36)  # 72 bytes


@pytest.mark.parametrize("bad", ["ab", "with space", "кириллица", "x" * 33, "a%b"])
async def test_username_rules(client, bad) -> None:
    r = await client.post(f"{R}/register", json={"username": bad, "email": "u@example.com", "password": "password123"})
    assert_error(r, 422, "VALIDATION_ERROR")


async def test_username_and_email_conflicts_are_409(api, client) -> None:
    await api.signup("taken")
    r = await client.post(
        f"{R}/register", json={"username": "Taken", "email": "new@example.com", "password": "password123"}
    )
    assert_error(r, 409, "CONFLICT")
    r = await client.post(
        f"{R}/register", json={"username": "other", "email": "taken@example.com", "password": "password123"}
    )
    assert_error(r, 409, "CONFLICT")


async def test_username_reserved_between_pending_registrations(client, outbox) -> None:
    """H6: two drafts can no longer hold the same nickname; the second verify cannot crash."""
    r1 = await client.post(
        f"{R}/register", json={"username": "race", "email": "r1@example.com", "password": "password123"}
    )
    r2 = await client.post(
        f"{R}/register", json={"username": "race", "email": "r2@example.com", "password": "password123"}
    )
    assert r1.status_code == 202
    assert_error(r2, 409, "CONFLICT")
    r = await client.post(f"{R}/verify", json={"email": "r1@example.com", "code": last_code(outbox, "r1@example.com")})
    assert r.status_code == 201


async def test_same_email_can_reregister_and_gets_new_code(client, outbox) -> None:
    for _ in range(2):
        await client.post(
            f"{R}/register", json={"username": "again", "email": "again@example.com", "password": "password123"}
        )
    assert len([m for m in outbox if m["to"] == "again@example.com"]) == 2


async def test_wrong_code_attempts_then_lock(client, outbox) -> None:
    await client.post(f"{R}/register", json={"username": "coder", "email": "c@example.com", "password": "password123"})
    good = last_code(outbox, "c@example.com")
    wrong = "000000" if good != "000000" else "111111"
    for left in (4, 3, 2, 1, 0):
        err = assert_error(await client.post(f"{R}/verify", json={"email": "c@example.com", "code": wrong}), 422)
        assert f"осталось попыток: {left}" in err["message"]
    assert_error(await client.post(f"{R}/verify", json={"email": "c@example.com", "code": good}), 429, "RATE_LIMIT")
    await client.post(f"{R}/resend-code", json={"email": "c@example.com"})
    ok = await client.post(f"{R}/verify", json={"email": "c@example.com", "code": last_code(outbox, "c@example.com")})
    assert ok.status_code == 201


async def test_expired_code(client, outbox, container) -> None:
    await client.post(
        f"{R}/register", json={"username": "late", "email": "late@example.com", "password": "password123"}
    )
    async with container.uow() as uow:
        draft = await uow.pending.get_by_email("late@example.com")
        draft.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        await uow.commit()
    r = await client.post(
        f"{R}/verify", json={"email": "late@example.com", "code": last_code(outbox, "late@example.com")}
    )
    assert "истёк" in assert_error(r, 422)["message"]


async def test_verify_without_registration(client) -> None:
    assert_error(await client.post(f"{R}/verify", json={"email": "none@example.com", "code": "123456"}), 422)


async def test_resend_unknown_email_is_404(client) -> None:
    assert_error(await client.post(f"{R}/resend-code", json={"email": "none@example.com"}), 404, "NOT_FOUND")


async def test_email_failure_is_reported_honestly(client, container) -> None:
    class Broken:
        async def send(self, **_: str) -> None:
            raise EmailDeliveryError()

    container.use_email(Broken())
    r = await client.post(
        f"{R}/register", json={"username": "nomail", "email": "nomail@example.com", "password": "password123"}
    )
    err = assert_error(r, 502, "EMAIL_DELIVERY_FAILED")
    assert "details" not in err


async def test_register_rate_limit_per_email(client) -> None:
    codes = []
    for _ in range(6):
        r = await client.post(
            f"{R}/register", json={"username": "spam", "email": "spam@example.com", "password": "password123"}
        )
        codes.append(r.status_code)
    assert codes[:5] == [202] * 5 and codes[5] == 429
    assert "retry-after" in r.headers


async def test_login_errors_do_not_reveal_which_part_is_wrong(api, client) -> None:
    await api.signup("known")
    a = await client.post(f"{R}/login", json={"username": "unknown_user", "password": "password123"})
    b = await client.post(f"{R}/login", json={"username": "known", "password": "wrong-password"})
    ea, eb = assert_error(a, 401), assert_error(b, 401)
    assert ea["message"] == eb["message"] == "Неверный логин или пароль"


async def test_login_lockout_after_failures(api, client) -> None:
    await api.signup("brute")
    statuses = [
        (await client.post(f"{R}/login", json={"username": "brute", "password": f"bad-{i}"})).status_code
        for i in range(6)
    ]
    assert statuses[:5] == [401] * 5 and statuses[5] == 429
    # even the right password is blocked during the lockout
    assert_error(await client.post(f"{R}/login", json={"username": "brute", "password": "password123"}), 429)


async def test_refresh_rotation_and_reuse(api, client) -> None:
    user = await api.signup()
    r = await client.post(f"{R}/refresh", json={"refresh_token": user["refresh_token"]})
    assert r.status_code == 200
    new = r.json()
    assert new["refresh_token"] != user["refresh_token"]
    assert (await client.get("/api/v1/users/me", headers=auth(new["access_token"]))).status_code == 200
    assert_error(await client.post(f"{R}/refresh", json={"refresh_token": user["refresh_token"]}), 401)
    await client.post(f"{R}/logout", json={"refresh_token": new["refresh_token"]})
    assert_error(await client.post(f"{R}/refresh", json={"refresh_token": new["refresh_token"]}), 401)


def _token(container, **claims) -> str:
    s = container.settings
    now = datetime.now(UTC)
    payload = {"type": "access", "iat": now, "exp": now + timedelta(minutes=5), **claims}
    return jwt.encode(payload, s.secret_key.get_secret_value(), algorithm="HS256")


async def test_tokens_are_checked(container, client, api) -> None:
    user = await api.signup()
    me = "/api/v1/users/me"
    assert_error(await client.get(me), 401, "AUTHENTICATION_ERROR")
    assert_error(await client.get(me, headers=auth("garbage")), 401)
    assert_error(await client.get(me, headers=auth(_token(container, sub="999999"))), 401)  # deleted user (H5)
    assert_error(await client.get(me, headers=auth(_token(container))), 401)  # no sub
    assert_error(await client.get(me, headers=auth(_token(container, sub=str(user["id"]), type="refresh"))), 401)
    expired = _token(container, sub=str(user["id"]), exp=datetime.now(UTC) - timedelta(seconds=5))
    assert "истёк" in assert_error(await client.get(me, headers=auth(expired)), 401)["message"]
    forged = jwt.encode(
        {"sub": str(user["id"]), "type": "access", "exp": datetime.now(UTC) + timedelta(minutes=5)},
        "other-secret-0123456789-abcdefghijklmnop",
        algorithm="HS256",
    )
    assert_error(await client.get(me, headers=auth(forged)), 401)
    payload = jwt.decode(user["access_token"], options={"verify_signature": False})
    assert set(payload) == {"sub", "type", "iat", "exp"}  # no username / email inside
