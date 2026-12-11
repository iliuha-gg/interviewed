"""Проверки экзамена и тренировок через API с настоящей PostgreSQL."""

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from interview_app.core.config import get_settings
from interview_app.db.session import get_session
from interview_app.main import create_app
from interview_app.modules.catalog.importer import import_content, import_test_questions
from interview_app.modules.catalog.models import (
    TestOption as Choice,
)
from interview_app.modules.catalog.models import (
    TestQuestion as BankItem,
)
from interview_app.modules.catalog.models import (
    TestQuestionVersion as Version,
)
from interview_app.modules.identity.models import User
from interview_app.modules.quiz import service
from interview_app.modules.quiz.models import AttemptItem
from interview_app.modules.quiz.schemas import Start

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2] / "source_materials/source_materials"
BASE = "quiz/attempts"
type Backend = tuple[AsyncClient, async_sessionmaker[AsyncSession]]


@pytest.fixture
async def backend(
    migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Backend]:
    engine = create_async_engine(migrated_database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def session() -> AsyncIterator[AsyncSession]:
        async with factory() as db:
            yield db

    monkeypatch.setattr(get_settings(), "dev_auth", True)
    app = create_app()
    app.dependency_overrides[get_session] = session
    try:
        async with factory.begin() as db:
            await import_content(db, ROOT)
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test/api/v1/"
        ) as client:
            yield client, factory
    finally:
        await engine.dispose()


async def login(client: AsyncClient, account: int) -> dict[str, str]:
    token = (await client.post("auth/dev/login", json={"account": account})).json()[
        "access_token"
    ]
    return {"Authorization": "Bearer " + token}


async def test_exam_lifecycle(backend: Backend) -> None:
    client, factory = backend
    first, second, other = (
        await login(client, 71),
        await login(client, 71),
        await login(client, 72),
    )
    assert (await client.get(BASE)).status_code == 401
    config = dict(request_key=str(uuid4()), mode="exam", count=20)
    creates = await asyncio.gather(
        *(client.post(BASE, json=config, headers=h) for h in (first, second))
    )
    aid = creates[0].json()["id"]
    assert creates[1].json()["id"] == aid
    path = BASE + "/" + aid

    async def get(suffix: str, headers: dict[str, str] = first) -> Response:
        return await client.get(path + suffix, headers=headers)

    assert (await get("", other)).status_code == 404
    assert (
        await client.post(BASE, json={**config, "count": 2}, headers=first)
    ).status_code == 409
    assert (
        await client.put(
            path + "/position", headers=first, json={"position": 2, "revision": 0}
        )
    ).status_code == 200
    assert (await get("", second)).json()["position"] == 2
    assert (
        await client.put(
            path + "/position", headers=second, json={"position": 1, "revision": 1}
        )
    ).status_code == 200
    revision = 2
    for pos in range(1, 13):
        suffix = f"/questions/{pos}"
        q = (await get(suffix)).json()
        assert "feedback" not in q
        assert (await get(suffix, second)).json() == q
        async with factory() as db:
            item = await db.get(AttemptItem, (UUID(aid), pos))
            version = await db.get(Version, (item.question_id, item.version))
            valid = service.public_ids(item)[version.correct_option_id]
        selected = (
            str(valid)
            if pos <= 9
            else next(o["id"] for o in q["options"] if o["id"] != str(valid))
        )
        body = dict(revision=revision, question_id=q["question_id"], option_id=selected)
        url = path + suffix + "/answer"
        if pos == 1:
            assert (
                await client.put(
                    url, headers=first, json={**body, "option_id": str(uuid4())}
                )
            ).status_code == 422
            assert (await client.put(url, headers=other, json=body)).status_code == 404
            replies = await asyncio.gather(
                *(client.put(url, headers=h, json=body) for h in (first, second))
            )
            assert all(r.status_code == 200 for r in replies)
        reply = await client.put(url, headers=first, json=body)
        assert reply.status_code == 200 and "feedback" not in reply.json()["question"]
        revision += 1
        assert reply.json()["attempt"]["revision"] == revision
        if pos == 1:
            conflict = next(o["id"] for o in q["options"] if o["id"] != selected)
            assert (
                await client.put(
                    url, headers=second, json={**body, "option_id": conflict}
                )
            ).status_code == 409
    for suffix in ["/results", "/review"]:
        assert (await get(suffix)).status_code == 409
    for payload in [
        (await get("")).text,
        str((await client.get("dashboard", headers=first)).json()["resumable_quiz"]),
        (await client.get(BASE, headers=first)).text,
    ]:
        assert all(
            word not in payload
            for word in ("correct", "accuracy", "final_score", "explanation")
        )
    assert (
        await client.post(
            path + "/complete", headers=first, json={"revision": revision}
        )
    ).status_code == 409
    finish = {"early": True, "revision": revision}
    done = await client.post(path + "/complete", headers=first, json=finish)
    assert done.status_code == 200
    assert (
        await client.post(path + "/complete", headers=second, json=finish)
    ).json() == done.json()
    result = (await get("/results")).json()
    assert [
        result[k]
        for k in ("correct", "incorrect", "accuracy_percent", "final_score_percent")
    ] == [9, 3, 75, 45]
    assert (
        result["attempt"]["completion_percent"] == 60
        and result["attempt"]["unanswered"] == 8
    )
    review = (await get("/review?offset=10&limit=3")).json()
    assert [q["position"] for q in review] == [11, 12, 13]
    assert (
        review[2]["selected_option_id"] is None
        and review[2]["feedback"]["correct_option_id"]
    )
    assert (
        await client.put(
            path + "/position",
            headers=first,
            json={"position": 2, "revision": revision + 1},
        )
    ).status_code == 409


async def test_configurations_and_retakes(backend: Backend) -> None:
    client, factory = backend
    h = await login(client, 73)
    counts = (await client.get("quiz/configurations", headers=h)).json()
    assert all(
        row["presets"] == [n for n in (10, 20, 30, 50, 100) if n <= row["available"]]
        for row in counts
    )
    assert any(row["available"] >= 100 for row in counts)

    async def create(**fields: object) -> Response:
        return await client.post(
            BASE,
            headers=h,
            json={"mode": "practice", "request_key": str(uuid4()), **fields},
        )

    for config, total in [
        ({}, 800),
        ({"subject_id": "python"}, 125),
        ({"count": 10}, 10),
        ({"subject_id": "python", "count": 1}, 1),
        ({"bank": "extra"}, 60),
    ]:
        a = (await create(**config)).json()
        assert a["total"] == total
        path = BASE + "/" + a["id"]
        key = {"request_key": str(uuid4())}
        b = (await client.post(path + "/retake", headers=h, json=key)).json()
        assert b["id"] != a["id"] and b["total"] == total
        async with factory() as db:
            orders = []
            for attempt in (a, b):
                rows = await db.execute(
                    select(AttemptItem.question_id, AttemptItem.option_order)
                    .where(AttemptItem.attempt_id == UUID(attempt["id"]))
                    .order_by(AttemptItem.position)
                )
                orders.append(dict(rows.all()))
            before, after = orders
            assert list(before) != list(after)
            assert all(before[q] != after[q] for q in before.keys() & after.keys())
        assert (await client.get(path, headers=h)).json()["status"] == "active"
        if total == 1 or total == 60:
            q = (await client.get(path + "/questions/1", headers=h)).json()
            assert (q["question_id"].startswith("bank-")) == (total == 1)
            rev = (
                await client.put(
                    path + "/questions/1/answer",
                    headers=h,
                    json={
                        "revision": 0,
                        "question_id": q["question_id"],
                        "option_id": q["options"][0]["id"],
                    },
                )
            ).json()
            assert (
                rev["question"]["feedback"]["explanations"]
                and rev["question"]["feedback"]["concept_id"]
            )
            if total == 1:
                assert (
                    await client.post(
                        path + "/complete", headers=h, json={"revision": 1}
                    )
                ).status_code == 200
        abandoned = BASE + "/" + b["id"]
        assert (
            await client.post(abandoned + "/abandon", headers=h, json={"revision": 0})
        ).status_code == 200
        assert (await client.get(abandoned + "/results", headers=h)).status_code == 409
    assert (await create(subject_id="unknown")).status_code == 404
    for params in ({"subject_id": "cloud", "count": 17}, {"count": 801}, {"count": 0}):
        assert (await create(**params)).status_code == 422


async def test_large_and_pinned_versions(backend: Backend, tmp_path: Path) -> None:
    client, factory = backend
    await login(client, 74)
    # Отдельная внешняя транзакция откатывает всю синтетику, включая commit сервиса.
    async with factory.kw["bind"].connect() as conn:
        tx = await conn.begin()
        try:
            async with AsyncSession(
                conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
            ) as db:
                uid = await db.scalar(select(User.id).where(User.telegram_id == -74))
                ids = [f"fixture-{i}" for i in range(800)]
                await db.execute(
                    insert(BankItem),
                    [
                        dict(
                            id=q,
                            subject_id="python",
                            source_question_id=1,
                            lesson_id="py-types",
                            concept_id="concept-001",
                            current_version=1,
                            is_extra_practice=True,
                        )
                        for q in ids
                    ],
                )
                await db.execute(
                    insert(Version),
                    [
                        dict(
                            question_id=q,
                            version=1,
                            question_type="single_choice",
                            prompt=q,
                            correct_option_id="c",
                            content_hash="0" * 64,
                        )
                        for q in ids
                    ],
                )
                await db.execute(
                    insert(Choice),
                    [
                        dict(
                            question_id=q,
                            question_version=1,
                            id=key,
                            position=i,
                            text=key,
                            explanation=key,
                        )
                        for q in ids
                        for i, key in enumerate("abc")
                    ],
                )
                a = await service.start(
                    db,
                    uid,
                    Start(request_key=uuid4(), count=800, bank="extra", mode="exam"),
                )
                rows = (
                    await db.scalars(
                        select(AttemptItem).where(AttemptItem.attempt_id == a.id)
                    )
                ).all()
                assert len({r.question_id for r in rows}) == 800
                assert all(len(set(r.option_order)) == 3 for r in rows)
                assert len(await service.questions(db, a, 799, 5)) == 2
                single = await service.start(
                    db, uid, Start(request_key=uuid4(), count=1, mode="practice")
                )
                original = (await service.questions(db, single, 1, 1))[0]
                course = json.loads((ROOT / "course.json").read_text())
                for subject in course["subjects"]:
                    tests = json.loads((ROOT / subject["test_file"]).read_text())
                    found = [
                        x for x in tests["questions"] if x["id"] == original.question_id
                    ]
                    if found:
                        item = found[0]
                        break
                item.update(version=2, prompt="Новая версия")
                tmpfile = tmp_path / "test.json"
                tmpfile.write_text(json.dumps(tests))
                await import_test_questions(
                    db, tmp_path, {"id": subject["id"], "test_file": tmpfile.name}
                )
                await db.flush()
                assert (await service.questions(db, single, 1, 1))[0] == original
                await db.execute(
                    update(BankItem)
                    .where(BankItem.id == item["id"])
                    .values(is_available=False)
                )
                await service.finish(db, single, "completed", 0, True)
                old = (await service.questions(db, single, 1, 1))[0]
                assert (
                    old.prompt == original.prompt
                    and old.options == original.options
                    and old.feedback
                )
                assert (await service.results(db, single)).accuracy_percent is None
        finally:
            await tx.rollback()


async def test_review_answers_from_two_devices(backend: Backend) -> None:
    client, factory = backend
    phone = await login(client, 77)
    desktop = await login(client, 77)
    origin = (
        await client.post(
            BASE,
            headers=phone,
            json={"request_key": str(uuid4()), "mode": "practice", "count": 1},
        )
    ).json()

    async def payload(aid: str, correct: bool) -> dict:
        async with factory() as db:
            item = await db.get(AttemptItem, (UUID(aid), 1))
            version = await db.get(Version, (item.question_id, item.version))
            key = next(
                k
                for k in item.option_order
                if (k == version.correct_option_id) == correct
            )
            return dict(
                revision=0,
                question_id=item.question_id,
                option_id=str(service.public_ids(item)[key]),
            )

    first = await payload(origin["id"], False)
    await client.put(
        f"{BASE}/{origin['id']}/questions/1/answer", json=first, headers=phone
    )
    start = {"request_key": str(uuid4())}
    reviews = await asyncio.gather(
        *(
            client.post("mistakes/reviews", json=start, headers=h)
            for h in (phone, desktop)
        )
    )
    aid = reviews[0].json()["id"]
    assert reviews[1].json()["id"] == aid
    right = await payload(aid, True)
    replies = await asyncio.gather(
        *(
            client.put(f"{BASE}/{aid}/questions/1/answer", json=right, headers=h)
            for h in (phone, desktop)
        )
    )
    assert all(r.status_code == 200 for r in replies)
    record = (
        await client.get("mistakes/" + right["question_id"], headers=desktop)
    ).json()
    assert (record["status"], record["correct"], record["incorrect"]) == (
        "resolved",
        1,
        1,
    )
