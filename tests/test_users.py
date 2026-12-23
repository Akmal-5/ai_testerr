"""Profiles, privacy, subscriptions, search (T9, B6, H9, H10, M5, M8)."""

from __future__ import annotations

from tests.conftest import assert_error

U = "/api/v1/users"


async def test_public_profile_has_no_email_and_404(api, client) -> None:
    a, b = await api.signup("alice"), await api.signup("bob")
    r = await client.get(f"{U}/{b['id']}", headers=a["h"])
    assert r.status_code == 200
    body = r.json()
    assert "email" not in body and body["username"] == "bob" and body["is_following"] is False
    assert not {"online", "is_online", "last_seen"} & set(body)
    assert_error(await client.get(f"{U}/999999", headers=a["h"]), 404, "NOT_FOUND")
    assert_error(await client.get(f"{U}/abc", headers=a["h"]), 422)


async def test_follow_rules(api, client) -> None:
    a, b = await api.signup(), await api.signup()
    assert_error(await client.post(f"{U}/{a['id']}/follow", headers=a["h"]), 422)
    assert_error(await client.post(f"{U}/999999/follow", headers=a["h"]), 404)
    assert (await client.post(f"{U}/{b['id']}/follow", headers=a["h"])).status_code == 201
    assert_error(await client.post(f"{U}/{b['id']}/follow", headers=a["h"]), 409, "CONFLICT")
    profile = (await client.get(f"{U}/{b['id']}", headers=a["h"])).json()
    assert profile["is_following"] and profile["followers_count"] == 1
    assert (await client.delete(f"{U}/{b['id']}/follow", headers=a["h"])).status_code == 204
    assert_error(await client.delete(f"{U}/{b['id']}/follow", headers=a["h"]), 404)


async def test_lists_are_uniform_and_paginated(api, client) -> None:
    star = await api.signup("star")
    empty = await client.get(f"{U}/{star['id']}/followers", headers=star["h"])
    assert empty.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}
    fans = [await api.signup(f"fan{i}") for i in range(5)]
    for f in fans:
        await client.post(f"{U}/{star['id']}/follow", headers=f["h"])
    page = (await client.get(f"{U}/{star['id']}/followers?limit=2&offset=2", headers=star["h"])).json()
    assert page["total"] == 5 and len(page["items"]) == 2 and set(page["items"][0]) == {"id", "username"}
    following = (await client.get(f"{U}/{fans[0]['id']}/following", headers=star["h"])).json()
    assert following["items"] == [{"id": star["id"], "username": "star"}]
    assert_error(await client.get(f"{U}/999999/followers", headers=star["h"]), 404)
    assert_error(await client.get(f"{U}/{star['id']}/followers?limit=1000", headers=star["h"]), 422)


async def test_search_escapes_wildcards(api, client) -> None:
    me = await api.signup("searcher")
    for name in ("dil_one", "dilnoza", "dilshod", "bob"):
        await api.signup(name)
    names = lambda r: [u["username"] for u in r.json()["items"]]  # noqa: E731
    assert names(await client.get(f"{U}/search", params={"q": "dil"}, headers=me["h"])) == [
        "dil_one",
        "dilnoza",
        "dilshod",
    ]
    assert names(await client.get(f"{U}/search", params={"q": "dil_"}, headers=me["h"])) == [
        "dil_one"
    ]  # "_" is literal
    assert names(await client.get(f"{U}/search", params={"q": "%%"}, headers=me["h"])) == []
    assert names(await client.get(f"{U}/search", params={"q": "se"}, headers=me["h"])) == []  # self excluded
    assert_error(await client.get(f"{U}/search", params={"q": "d"}, headers=me["h"]), 422)
    assert_error(await client.get(f"{U}/search", headers=me["h"]), 422)
    page = (await client.get(f"{U}/search", params={"q": "dil", "limit": 1}, headers=me["h"])).json()
    assert page["total"] == 3 and len(page["items"]) == 1
