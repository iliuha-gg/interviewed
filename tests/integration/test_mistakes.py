"""Полный цикл личного повторения на зафиксированных версиях."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from analytics_fixtures import ROOT, Case, attempt, get, pool
from httpx import Response
from sqlalchemy import text

from interview_app.modules.catalog.importer import import_test_questions
from interview_app.modules.quiz.models import AttemptItem
from interview_app.modules.quiz.service import public_ids

pytestmark = pytest.mark.integration


async def test_personal_reviews(case: Case, tmp_path: Path) -> None:
    client, db, _ = case
    questions = (await pool(db))[:3]
    first, second, skipped = questions
    qid = first["question_id"]

    async def start(**config: object) -> Response:
        return await client.post(
            "mistakes/reviews", json={"request_key": str(uuid4()), **config}
        )

    empty = await get(client, "mistakes/overview")
    assert empty["active"] == 0 and empty["resolution_percent"] is None
    assert (await start()).status_code == 422
    origin = await attempt(case, questions, 0, answered=2)
    assert (await get(client, "mistakes/overview"))["subjects"][0]["active"] == 2
    assert (await client.get("mistakes/" + skipped["question_id"])).status_code == 404
    assert await get(client, "mistakes", subject_id="sql") == []
    assert (
        len(await get(client, "mistakes", chapter_id=first["chapter_id"], limit=1)) == 1
    )
    assert (await start(frequent=True)).status_code == 422
    await attempt(case, [first], 0)
    assert (await get(client, "mistakes/overview"))["frequently_missed"][0][
        "incorrect"
    ] == 2
    raw = json.loads((ROOT / "tests/python.json").read_text())
    item = next(q for q in raw["questions"] if q["id"] == qid)
    item.update(version=2, prompt="Проверка актуальной версии")
    f = tmp_path / "test.json"
    f.write_text(json.dumps(raw))
    await import_test_questions(db, tmp_path, {"id": "python", "test_file": f.name})
    await db.commit()
    key = str(uuid4())
    config = dict(
        request_key=key,
        chapter_id=first["chapter_id"],
        subject_id="python",
        frequent=True,
        count=1,
    )
    response = await start(**config)
    assert response.status_code == 200, response.text
    state = response.json()
    path = "quiz/attempts/" + state["id"]
    assert state["is_review"] and state["total"] == 1
    assert (await get(client, path + "/questions/1"))["prompt"] == item["prompt"]
    record = await db.get(AttemptItem, (UUID(state["id"]), 1))
    ids = public_ids(record)
    login = await client.post("auth/dev/login", json={"account": 85})
    client.headers["Authorization"] = "Bearer " + login.json()["access_token"]
    body = dict(
        revision=0, question_id=qid, option_id=str(ids[first["correct_option_id"]])
    )
    for _ in range(2):
        ans = await client.put(path + "/questions/1/answer", json=body)
        assert ans.json()["question"]["feedback"]["is_correct"]
        assert ans.json()["question"]["feedback"]["theory_url"].endswith(
            "#" + first["concept_id"]
        )
    detail = await get(client, "mistakes/" + qid)
    assert (detail["correct"], detail["incorrect"], detail["status"]) == (
        1,
        2,
        "resolved",
    )
    assert (await start(**config)).json()["id"] == state["id"]
    assert (await start(**{**config, "frequent": False})).status_code == 409
    assert (await start(frequent=True)).status_code == 422
    assert (
        await client.post(path + "/complete", json={"revision": 1})
    ).status_code == 200
    assert (
        len(await get(client, "statistics/attempts", attempt_type="mistake_review"))
        == 1
    )
    assert (await get(client, "statistics/overview"))["comparable_scores"][
        "latest"
    ] == 0
    assert (await get(client, "mistakes/overview"))["recently_resolved"][0][
        "question_id"
    ] == qid
    assert (await start(from_attempt=str(origin))).json()["total"] == 2
    old = (await get(client, "quiz/attempts/" + str(origin) + "/review"))[0]
    assert old["prompt"] != item["prompt"] and not old["feedback"]["is_correct"]
    await attempt(case, [first], 0, when=datetime.now(UTC) + timedelta(seconds=1))
    assert (await get(client, "mistakes/" + qid))["status"] == "active"
    await db.execute(
        text("UPDATE test_questions SET is_available=false WHERE id=:q"), {"q": qid}
    )
    await db.commit()
    assert not (await get(client, "mistakes/" + qid))["available"]
    assert (await start(count=2)).status_code == 422
    assert (await start()).json()["total"] == 1
    assert (await get(client, path + "/review"))[0]["prompt"] == item["prompt"]
    extra = (await pool(db, True))[:1]
    await attempt(case, extra, 0, bank="extra")
    assert len(await get(client, "mistakes", bank="extra")) == 1
    assert (await start(bank="extra")).json()["total"] == 1
    user = await client.post("auth/dev/login", json={"account": 86})
    client.headers["Authorization"] = "Bearer " + user.json()["access_token"]
    assert await get(client, "mistakes") == []
    assert (await start(from_attempt=str(origin))).status_code == 404
    assert (await client.get("mistakes/" + second["question_id"])).status_code == 404
    assert (await client.get(path)).status_code == 404


async def test_delayed_exam_order(case: Case) -> None:
    client, db, _ = case
    first = (await pool(db))[:1]
    now = datetime.now(UTC)
    await attempt(case, first, 0, when=now - timedelta(days=3))
    pending = await attempt(
        case, first, 0, status="active", mode="exam", when=now - timedelta(days=2)
    )
    await attempt(case, first, 1, when=now - timedelta(days=1))
    await attempt(case, first, 0, status="abandoned", mode="exam", when=now)
    qid = first[0]["question_id"]
    before = await get(client, "mistakes/" + qid)
    assert before["status"] == "resolved" and before["incorrect"] == 1
    assert (await get(client, "dashboard"))["mistakes"]["active"] == 0
    result = await client.post(
        "mistakes/reviews",
        json={"from_attempt": str(pending), "request_key": str(uuid4())},
    )
    assert result.status_code == 409
    assert (
        await client.post(
            "quiz/attempts/" + str(pending) + "/complete", json={"revision": 0}
        )
    ).status_code == 200
    after = await get(client, "mistakes/" + qid)
    assert after["status"] == "resolved" and after["incorrect"] == 2
    assert after["resolved_at"] == before["resolved_at"]
    a = await attempt(case, first, 0, when=now)
    b = await attempt(case, first, 1, when=now)
    assert (await get(client, "mistakes/" + qid))["status"] == (
        "resolved" if b > a else "active"
    )


async def test_private_responses(case: Case) -> None:
    client, _, _ = case
    for path in (
        "users/me",
        "dashboard",
        "progress",
        "statistics/overview",
        "mistakes",
        "mistakes/overview",
        "quiz/configurations",
        "quiz/attempts",
    ):
        response = await client.get(path, headers={"If-None-Match": "*"})
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
        assert "etag" not in response.headers
    login = await client.post("auth/dev/login", json={"account": 85})
    assert "no-store" in login.headers["cache-control"]
    del client.headers["Authorization"]
    assert (await client.get("mistakes")).headers[
        "cache-control"
    ] == "private, no-store"
