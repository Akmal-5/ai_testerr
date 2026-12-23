"""Feature 3: skill map, Readiness Score, Daily Drill, leaderboard among subscriptions."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from app.domain.readiness import ReadinessInput, WeightedReadiness
from app.domain.spaced_repetition import ReviewState, update_review
from app.domain.topics import canonical_label, topic_key
from app.models import TopicMastery
from tests.conftest import assert_error

LONG = "Развёрнутый ответ с определением, примером использования, ограничениями и альтернативами подхода в продакшене."


def test_sm2_interval_grows_on_good_answers_and_resets_on_bad() -> None:
    now = datetime.now(UTC)
    state = ReviewState(mastery=0, ease=2.5, interval_days=0, attempts=0)
    state, _ = update_review(state, 1.0, now)
    assert state.interval_days == 1 and state.mastery == 1.0
    state, _ = update_review(state, 1.0, now)
    assert state.interval_days == 6
    state, _ = update_review(state, 1.0, now)
    assert state.interval_days > 6
    # Was "== 1" before: a forgotten topic now comes back the same day (6 hours), not tomorrow.
    state, _ = update_review(state, 0.0, now)
    assert state.interval_days == 0.25 and state.mastery < 1.0
    state, _ = update_review(state, 1.0, now)
    assert state.interval_days == 1  # relearned: the ladder starts again 1 -> 6 -> ...


def test_sm2_first_attempt_bad_6_hours_good_1_day() -> None:
    now = datetime.now(UTC)
    fresh = ReviewState(mastery=0, ease=2.5, interval_days=0, attempts=0)
    bad, bad_at = update_review(fresh, 0.25, now)
    good, good_at = update_review(fresh, 0.8, now)
    assert bad.interval_days == 0.25 and bad_at == now + timedelta(hours=6)
    assert good.interval_days == 1 and good_at == now + timedelta(days=1)


def test_topic_key_is_stable() -> None:
    assert topic_key("Замыкания", "Python") == topic_key("замыкания.", "Python") == "замыкания"
    assert topic_key("Замыкания в Python", "Python") == "замыкания"
    assert topic_key("  Ёмкость   СПИСКОВ!", None) == "емкость списков"
    assert topic_key("Делегаты в C#", "C#") == "делегаты"
    assert topic_key("Python", "Python") == "python"  # a topic that is only the language name keeps it
    assert topic_key("...", None) == "общее"
    assert canonical_label("замыкания в python", ["ООП", "Замыкания"], "Python") == "Замыкания"
    assert canonical_label("Новая тема", ["ООП"], "Python") == "Новая тема"


def test_readiness_strategy() -> None:
    s = WeightedReadiness()
    assert s.compute(ReadinessInput(0, 0, 0, 0, 0, None)).percent == 0
    strong = s.compute(ReadinessInput(9.5, 9.0, 5, 0.9, 12, 8.5))
    weak = s.compute(ReadinessInput(4, 3, 1, 0.3, 3, None))
    assert strong.percent > 75 > weak.percent and strong.label == "готов"


async def test_skill_map_readiness_and_drill(api, container) -> None:
    user = await api.signup()
    session = (await api.start_quiz(user)).json()
    await api.submit(user, session, answer=lambda i, q: LONG if i % 2 else "мало")
    h = user["h"]
    skills = (await api.client.get("/api/v1/me/skills?language_id=1", headers=h)).json()
    assert len(skills) == 10 and skills[0]["mastery"] <= skills[-1]["mastery"]  # weakest first
    readiness = (await api.client.get("/api/v1/me/readiness?language_id=1&level_id=1", headers=h)).json()
    assert 0 < readiness["percent"] < 100 and readiness["sessions"] == 1 and readiness["weakest_topics"]
    drill = (await api.client.get("/api/v1/drill/today", headers=h)).json()
    assert drill["due_count"] == 0 and drill["next_review_at"]  # everything is scheduled for later
    async with container.uow() as uow:
        await uow.session.execute(update(TopicMastery).values(next_review_at=datetime.now(UTC) - timedelta(hours=1)))
        await uow.commit()
    drill = (await api.client.get("/api/v1/drill/today", headers=h)).json()
    assert drill["due_count"] == 5 and all(t["due"] for t in drill["topics"])
    assert_error(await api.client.get("/api/v1/me/readiness?language_id=9&level_id=1", headers=h), 404)


async def test_interview_updates_skill_map(api) -> None:
    user = await api.signup()
    step = (
        await api.client.post(
            "/api/v1/interviews", json={"language_id": 2, "level_id": 1, "max_turns": 3}, headers=user["h"]
        )
    ).json()
    iid = step["interview_id"]
    await api.client.post(f"/api/v1/interviews/{iid}/answer", json={"answer": LONG}, headers=user["h"])
    await api.client.post(f"/api/v1/interviews/{iid}/finish", headers=user["h"])
    skills = (await api.client.get("/api/v1/me/skills?language_id=2", headers=user["h"])).json()
    assert len(skills) == 1 and skills[0]["attempts"] == 1


async def test_leaderboard_among_followed_users(api) -> None:
    me, friend, stranger = await api.signup("me_user"), await api.signup("friend"), await api.signup("stranger")
    await api.client.post(f"/api/v1/users/{friend['id']}/follow", headers=me["h"])
    for user, answer in ((friend, LONG), (me, "коротко"), (stranger, LONG)):
        session = (await api.start_quiz(user)).json()
        await api.submit(user, session, answer=lambda i, q, a=answer: a)
    board = (await api.client.get("/api/v1/leaderboard?language_id=1", headers=me["h"])).json()
    assert [e["username"] for e in board] == ["friend", "me_user"]  # strangers are not shown
    assert board[0]["rank"] == 1 and board[1]["is_me"] and board[0]["best_score"] > board[1]["best_score"]


async def _skills(api, user, language_id: int = 1) -> list[dict]:
    return (await api.client.get(f"/api/v1/me/skills?language_id={language_id}", headers=user["h"])).json()


def _when(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


async def test_bad_answer_comes_back_in_6_hours_good_one_in_a_day(api, container) -> None:
    user = await api.signup()
    session = (await api.start_quiz(user)).json()
    before = datetime.now(UTC)
    await api.submit(user, session, answer=lambda i, q: LONG if i < 5 else "мало")
    after = datetime.now(UTC)
    by_topic = {s["topic"]: s for s in await _skills(api, user)}
    for i, q in enumerate(session["questions"]):
        when = _when(by_topic[q["topic"]]["next_review_at"])
        delta = timedelta(days=1) if i < 5 else timedelta(hours=6)
        assert before + delta - timedelta(seconds=5) <= when <= after + delta + timedelta(seconds=5), (i, when)
    # 6 hours later the weak topics are due, the strong ones are not
    async with container.uow() as uow:
        for row in await uow.skills.for_user(user["id"], 1):
            row.next_review_at -= timedelta(hours=6, minutes=1)
        await uow.commit()
    drill = (await api.client.get("/api/v1/drill/today?language_id=1", headers=user["h"])).json()
    weak = {q["topic"] for i, q in enumerate(session["questions"]) if i >= 5}
    assert drill["due_count"] == 5 and {t["topic"] for t in drill["topics"]} == weak
    assert drill["weakest"] == []


async def test_drill_offers_weakest_when_nothing_is_due(api) -> None:
    user = await api.signup()
    empty = (await api.client.get("/api/v1/drill/today", headers=user["h"])).json()
    assert empty["due_count"] == 0 and empty["weakest"] == [] and empty["next_review_at"] is None
    session = (await api.start_quiz(user)).json()
    await api.submit(user, session, answer=lambda i, q: LONG if i % 2 else "мало")
    drill = (await api.client.get("/api/v1/drill/today?language_id=1", headers=user["h"])).json()
    assert drill["due_count"] == 0 and drill["topics"] == []
    assert len(drill["weakest"]) == 5 and drill["next_review_at"] and "слаб" in drill["tip"]
    masteries = [t["mastery"] for t in drill["weakest"]]
    assert masteries == sorted(masteries) and masteries[0] == 0


async def test_same_topic_accumulates_attempts_whatever_the_wording(api, fake, container) -> None:
    user = await api.signup()

    def quiz(label: str) -> str:
        qs = [{"text": f"Вопрос {i}: объясните механизм и пример?", "topic": f"тема {i}"} for i in range(1, 10)]
        return json.dumps({"questions": [*qs, {"text": "Как работают замыкания и где они нужны?", "topic": label}]})

    for label in ("Замыкания", "Замыкания в Python", "замыкания."):
        fake.push(quiz(label))
        session = (await api.start_quiz(user)).json()
        assert session["questions"][-1]["topic"] == "Замыкания"  # the user's existing label is reused
        await api.submit(user, session)
    rows = [s for s in await _skills(api, user) if "амыкан" in s["topic"]]
    assert len(rows) == 1 and rows[0]["attempts"] == 3 and rows[0]["topic"] == "Замыкания"


async def test_rows_saved_with_the_old_key_are_reused(api, fake, container) -> None:
    user = await api.signup()
    async with container.uow() as uow:  # how the old code stored "Замыкания в Python"
        uow.session.add(
            TopicMastery(
                user_id=user["id"],
                language_id=1,
                topic_key="замыкания в python",
                topic="Замыкания в Python",
                attempts=1,
                mastery=0.4,
                interval_days=1.0,
            )
        )
        await uow.commit()
    qs = [{"text": f"Вопрос {i}: объясните механизм и пример?", "topic": f"тема {i}"} for i in range(1, 10)]
    fake.push(json.dumps({"questions": [*qs, {"text": "Как устроены замыкания в Python?", "topic": "Замыкания"}]}))
    session = (await api.start_quiz(user)).json()
    await api.submit(user, session)
    async with container.uow() as uow:
        rows = list(
            (
                await uow.session.execute(
                    select(TopicMastery).where(TopicMastery.user_id == user["id"], TopicMastery.topic.ilike("%амыкан%"))
                )
            ).scalars()
        )
    assert len(rows) == 1 and rows[0].attempts == 2 and rows[0].topic_key == "замыкания"


async def test_interview_prefers_due_topics_over_weak_ones(api, fake, container) -> None:
    user = await api.signup()
    session = (await api.start_quiz(user)).json()
    await api.submit(user, session, answer=lambda i, q: "мало" if i < 3 else LONG)
    due_topic = session["questions"][4]["topic"]  # a strong topic, but its review date has come
    async with container.uow() as uow:
        for row in await uow.skills.for_user(user["id"], 1):
            if row.topic == due_topic:
                row.next_review_at = datetime.now(UTC) - timedelta(minutes=1)
        await uow.commit()
    r = await api.client.post("/api/v1/interviews", json={"language_id": 1, "level_id": 1}, headers=user["h"])
    assert r.status_code == 201, r.text
    request = next(q for q in reversed(fake.requests) if q.schema_name == "InterviewOpening")
    prefer = json.loads(
        request.messages[-1].content.split("<weak_topics_to_prefer>")[1].split("</weak_topics_to_prefer>")[0]
    )
    known = json.loads(request.messages[-1].content.split("<known_topics>")[1].split("</known_topics>")[0])
    assert prefer[0] == due_topic and len(prefer) == 3 and len(known) == 10
    assert "weak_topics_to_prefer" in request.messages[0].content  # the prompt now has a rule for it
    await api.client.post(
        f"/api/v1/interviews/{r.json()['interview_id']}/answer", json={"answer": LONG}, headers=user["h"]
    )
    turn = next(q for q in reversed(fake.requests) if q.schema_name == "TurnAssessment")
    data = json.loads(turn.messages[-1].content.split("<interview_data>")[1].split("</interview_data>")[0])
    assert data["known_topics"] and data["weak_topics_to_prefer"][0] == due_topic
