"""Транзакции создания и прохождения тестов."""

import random
from datetime import UTC, datetime
from uuid import UUID, uuid5

from sqlalchemy import Select, func, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from interview_app.modules.catalog.models import (
    Chapter,
    Lesson,
    Subject,
    TestOption,
    TestQuestion,
    TestQuestionVersion,
    TheoryConcept,
)
from interview_app.modules.identity.models import User
from interview_app.modules.mistakes.schemas import ReviewFilter
from interview_app.modules.mistakes.service import selection
from interview_app.modules.quiz.models import Attempt, AttemptItem
from interview_app.modules.quiz.schemas import (
    Answer,
    Availability,
    Feedback,
    Option,
    Question,
    Results,
    Start,
    State,
)


class QuizError(Exception):
    """Ожидаемая ошибка операции с попыткой."""

    def __init__(self, status: int, message: str, revision: int | None = None) -> None:
        """Сохраняет публичное описание и актуальную ревизию."""
        super().__init__(message)
        self.status = status
        self.revision = revision


def percent(part: int, total: int) -> float | None:
    """Считает долю с округлением только в момент выдачи."""
    return round(part * 100 / total, 2) if total else None


def state(attempt: Attempt) -> State:
    """Строит сводку без данных проверки ответов."""
    elapsed = (attempt.finished_at or datetime.now(UTC)) - attempt.started_at
    return State.model_validate(
        {
            **{
                key: getattr(attempt, key)
                for key in State.model_fields
                if key not in {"elapsed_seconds", "unanswered", "completion_percent"}
            },
            "elapsed_seconds": max(0, int(elapsed.total_seconds())),
            "unanswered": attempt.total - attempt.answered,
            "completion_percent": percent(attempt.answered, attempt.total),
        }
    )


def shuffled(values: list[str], previous: list[str], count: int) -> list[str]:
    """Перемешивает и гарантирует иной результат при наличии выбора."""
    values = values.copy()
    random.shuffle(values)
    chosen = values[:count]
    if chosen == previous:
        if count > 1:
            chosen[0], chosen[1] = chosen[1], chosen[0]
        elif count == 1 and len(values) > 1:
            chosen[0] = values[1]
    return chosen


def eligible() -> Select:
    """Выбирает текущие задания из опубликованных глав."""
    return (
        select(TestQuestion)
        .join(Lesson, Lesson.id == TestQuestion.lesson_id)
        .join(Chapter, Chapter.id == Lesson.chapter_id)
        .join(TheoryConcept, TheoryConcept.id == TestQuestion.concept_id)
        .where(
            Lesson.id.in_(text("SELECT id FROM published_lessons")),
            TheoryConcept.is_listed,
            TestQuestion.is_available,
        )
    )


async def availability(db: AsyncSession) -> list[Availability]:
    """Возвращает размеры каждого пула, включая пустые предметы."""
    pool = eligible().subquery()
    counts = {
        (sid, extra): count
        for sid, extra, count in await db.execute(
            select(pool.c.subject_id, pool.c.is_extra_practice, func.count()).group_by(
                pool.c.subject_id, pool.c.is_extra_practice
            )
        )
    }
    subjects = list(
        await db.scalars(
            select(Subject.id).where(Subject.is_listed).order_by(Subject.position)
        )
    )
    result = []
    for extra, bank in [(False, "main"), (True, "extra")]:
        for sid in [None, *subjects]:
            size = (
                sum(n for (_, e), n in counts.items() if e == extra)
                if sid is None
                else counts.get((sid, extra), 0)
            )
            result.append(
                Availability(
                    subject_id=sid,
                    bank=bank,
                    available=size,
                    presets=[n for n in (10, 20, 30, 50, 100) if n <= size],
                )
            )
    return result


async def owned(
    db: AsyncSession, uid: UUID, aid: UUID, *, lock: bool = False
) -> Attempt:
    """Ограничивает любую операцию владельцем; при записи блокирует попытку."""
    query = select(Attempt).where(Attempt.id == aid, Attempt.user_id == uid)
    result = await db.scalar(query.with_for_update() if lock else query)
    if result is None:
        raise QuizError(404, "Попытка не найдена")
    return result


async def start(
    db: AsyncSession,
    uid: UUID,
    body: Start,
    parent: UUID | None = None,
    *,
    review: ReviewFilter | None = None,
) -> Attempt:
    """Закрепляет весь порядок в одной транзакции с ключом повторной доставки."""
    await db.execute(select(User.id).where(User.id == uid).with_for_update())
    review_config = (
        review.model_dump(mode="json", exclude_defaults=True) if review else None
    )
    comparable = (
        Attempt.user_id == uid,
        Attempt.mode == body.mode,
        Attempt.bank == body.bank,
        Attempt.subject_id == body.subject_id,
        Attempt.requested_count == body.count,
        Attempt.review_config == review_config,
    )
    existing = await db.scalar(
        select(Attempt).where(
            Attempt.user_id == uid, Attempt.request_key == body.request_key
        )
    )
    if existing:
        if (
            existing.mode,
            existing.bank,
            existing.subject_id,
            existing.requested_count,
            existing.retake_of,
            existing.review_config,
        ) != (body.mode, body.bank, body.subject_id, body.count, parent, review_config):
            raise QuizError(409, "Ключ уже использован с другой конфигурацией")
        return existing
    query = eligible().where(TestQuestion.is_extra_practice == (body.bank == "extra"))
    if body.subject_id is not None:
        if await db.get(Subject, body.subject_id) is None:
            raise QuizError(404, "Предмет не найден")
        if review is None:
            query = query.where(TestQuestion.subject_id == body.subject_id)
    if review is not None:
        if review.from_attempt is not None:
            source = await owned(db, uid, review.from_attempt)
            require_completed(source)
            if source.bank != body.bank:
                raise QuizError(422, "Выбран другой банк вопросов")
        criteria = text(selection(review, body.subject_id)).bindparams(
            uid=uid, bank=body.bank
        )
        if body.subject_id is not None:
            criteria = criteria.bindparams(review_subject=body.subject_id)
        if review.from_attempt is not None:
            criteria = criteria.bindparams(origin=review.from_attempt)
        if review.chapter_id is not None:
            criteria = criteria.bindparams(review_chapter=review.chapter_id)
        query = query.where(TestQuestion.id.in_(criteria))
    pool = query.add_columns(Lesson.chapter_id.label("chapter_id")).subquery()
    # Один снимок PostgreSQL фиксирует версии и варианты даже во время импорта.
    rows = await db.execute(
        select(
            pool.c.id,
            pool.c.current_version,
            pool.c.subject_id,
            pool.c.lesson_id,
            pool.c.concept_id,
            pool.c.source_question_id,
            pool.c.chapter_id,
            func.array_agg(TestOption.id).label("options"),
        )
        .join(
            TestOption,
            (TestOption.question_id == pool.c.id)
            & (TestOption.question_version == pool.c.current_version),
        )
        .group_by(
            pool.c.id,
            pool.c.current_version,
            pool.c.subject_id,
            pool.c.lesson_id,
            pool.c.concept_id,
            pool.c.source_question_id,
            pool.c.chapter_id,
        )
    )
    candidates = {row.id: row for row in rows}
    count = body.count or len(candidates)
    if not count or count > len(candidates):
        raise QuizError(422, f"Доступно заданий: {len(candidates)}")
    last = await db.scalar(
        select(Attempt.id)
        .where(*comparable)
        .order_by(Attempt.started_at.desc(), Attempt.id)
        .limit(1)
    )
    previous = (
        dict(
            (
                await db.execute(
                    select(AttemptItem.question_id, AttemptItem.option_order)
                    .where(AttemptItem.attempt_id == last)
                    .order_by(AttemptItem.position)
                )
            ).all()
        )
        if last
        else {}
    )
    order = shuffled(list(candidates), list(previous), count)
    attempt = Attempt(
        user_id=uid,
        request_key=body.request_key,
        retake_of=parent,
        review_config=review_config,
        subject_id=body.subject_id,
        mode=body.mode,
        bank=body.bank,
        requested_count=body.count,
        total=count,
        started_at=datetime.now(UTC),
        included_subjects=sorted({candidates[q].subject_id for q in order}),
    )
    db.add(attempt)
    await db.flush()
    items = []
    for position, qid in enumerate(order, 1):
        row = candidates[qid]
        items.append(
            dict(
                attempt_id=attempt.id,
                position=position,
                question_id=qid,
                version=row.current_version,
                subject_id=row.subject_id,
                lesson_id=row.lesson_id,
                concept_id=row.concept_id,
                chapter_id=row.chapter_id,
                source_question_id=row.source_question_id,
                option_order=shuffled(
                    row.options, previous.get(qid, []), len(row.options)
                ),
            )
        )
    await db.execute(insert(AttemptItem), items)
    await db.commit()
    return attempt


async def listing(
    db: AsyncSession, uid: UUID, status: str | None, offset: int, limit: int
) -> list[State]:
    """Возвращает страницу попыток без загрузки заданий."""
    query = select(Attempt).where(Attempt.user_id == uid)
    if status:
        query = query.where(Attempt.status == status)
    return [
        state(a)
        for a in await db.scalars(
            query.order_by(Attempt.started_at.desc(), Attempt.id)
            .offset(offset)
            .limit(limit)
        )
    ]


def check_change(a: Attempt, revision: int) -> None:
    """Проверяет возможность изменения после захвата блокировки."""
    if a.status != "active" or a.revision != revision:
        raise QuizError(409, "Обновите состояние попытки", a.revision)


def require_completed(a: Attempt) -> None:
    """Разрешает разбор только после сдачи."""
    if a.status != "completed":
        raise QuizError(409, "Разбор доступен после сдачи", a.revision)


def public_ids(item: AttemptItem) -> dict[str, UUID]:
    """Связывает внутренние ID с нейтральными ID назначенных вариантов."""
    return {
        key: uuid5(item.attempt_id, f"{item.position}/{index}")
        for index, key in enumerate(item.option_order)
    }


async def questions(
    db: AsyncSession, a: Attempt, position: int, limit: int
) -> list[Question]:
    """Загружает только запрошенные позиции и варианты их исторических версий."""
    v = TestQuestionVersion
    query = (
        select(AttemptItem, v)
        .join(
            v,
            (v.question_id == AttemptItem.question_id)
            & (v.version == AttemptItem.version),
        )
        .options(selectinload(v.options))
        .where(AttemptItem.attempt_id == a.id, AttemptItem.position >= position)
        .order_by(AttemptItem.position)
        .limit(limit)
    )
    result = []
    for item, version in await db.execute(query):
        ids = public_ids(item)
        options = {option.id: option for option in version.options}
        feedback = None
        if a.status == "completed" or (
            a.mode == "practice" and item.selected is not None
        ):
            feedback = Feedback(
                correct_option_id=ids[version.correct_option_id],
                is_correct=item.correct,
                explanations={
                    ids[key]: options[key].explanation for key in item.option_order
                },
                subject_id=item.subject_id,
                lesson_id=item.lesson_id,
                concept_id=item.concept_id,
            )
        result.append(
            Question(
                position=item.position,
                question_id=item.question_id,
                prompt=version.prompt,
                code=version.code,
                options=[
                    Option(id=ids[key], text=options[key].text)
                    for key in item.option_order
                ],
                selected_option_id=ids.get(item.selected),
                feedback=feedback,
            )
        )
    return result


async def answer(db: AsyncSession, a: Attempt, position: int, body: Answer) -> None:
    """Однократно подтверждает выбор под блокировкой попытки."""
    item = await db.get(AttemptItem, (a.id, position))
    if not item:
        raise QuizError(404, "Позиция не найдена")
    ids = public_ids(item)
    selected = next((k for k, v in ids.items() if v == body.option_id), None)
    if selected is None or item.question_id != body.question_id:
        raise QuizError(422, "Выбор не принадлежит назначенному заданию")
    if item.selected == selected:
        return
    check_change(a, body.revision)
    if item.selected is not None:
        raise QuizError(409, "Ответ уже подтверждён", a.revision)
    version = await db.get(TestQuestionVersion, (item.question_id, item.version))
    item.selected = selected
    item.correct = selected == version.correct_option_id
    item.confirmed_at = datetime.now(UTC)
    a.answered += 1
    a.revision += 1
    await db.commit()


async def finish(
    db: AsyncSession, a: Attempt, target: str, revision: int, early: bool = False
) -> None:
    """Фиксирует окончательный статус и время ровно один раз."""
    if a.status == target:
        return
    check_change(a, revision)
    if target == "completed" and a.answered < a.total and not early:
        raise QuizError(409, "Подтвердите досрочную сдачу", a.revision)
    a.status = target
    a.finished_at = datetime.now(UTC)
    a.revision += 1
    await db.commit()


async def results(db: AsyncSession, a: Attempt) -> Results:
    """Считает итог по подтверждённым ответам завершённой попытки."""
    require_completed(a)
    correct = await db.scalar(
        select(func.count())
        .select_from(AttemptItem)
        .where(AttemptItem.attempt_id == a.id, AttemptItem.correct.is_(True))
    )
    return Results(
        attempt=state(a),
        correct=correct,
        incorrect=a.answered - correct,
        accuracy_percent=percent(correct, a.answered),
        final_score_percent=percent(correct, a.total),
    )
