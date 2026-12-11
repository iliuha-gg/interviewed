"""Персональная статистика авторизованного пользователя."""

from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime

from interview_app.api.routes.identity import DB, Identity
from interview_app.modules.analytics import activity, queries, schemas, service
from interview_app.modules.quiz.schemas import Bank, Mode, Status

router = APIRouter(prefix="/statistics", tags=["Персональная статистика"])
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
Score = Annotated[float | None, Query(ge=0, le=100)]


def timezone(tz: str = "UTC") -> ZoneInfo:
    """Принимает имя часового пояса из базы IANA."""
    try:
        return ZoneInfo(tz)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise HTTPException(422, "Неизвестный часовой пояс") from exc


Zone = Annotated[ZoneInfo, Depends(timezone)]


@router.get("/overview", response_model=schemas.Overview)
async def overview(db: DB, identity: Identity, bank: Bank = "main") -> dict[str, Any]:
    """Прогресс чтения, охват, длительность и взвешенная точность выбранного банка."""
    return (await service.reports(db, identity[0].id, bank))["overall"]


@router.get("/subjects", response_model=list[schemas.Report])
async def subjects(
    db: DB, identity: Identity, bank: Bank = "main"
) -> list[dict[str, Any]]:
    """Сравнивает все предметы, включая предметы без активности."""
    scopes = await service.reports(db, identity[0].id, bank)
    return [r for key, r in scopes.items() if key.startswith("subject:")]


@router.get("/chapters", response_model=list[schemas.Report])
async def chapters(
    db: DB, identity: Identity, bank: Bank = "main"
) -> list[dict[str, Any]]:
    """Возвращает показатели каждой главы по фактическому составу попыток."""
    scopes = await service.reports(db, identity[0].id, bank)
    return [r for key, r in scopes.items() if key.startswith("chapter:")]


@router.get("/questions", response_model=list[schemas.Performance])
async def questions(
    db: DB,
    identity: Identity,
    bank: Bank = "main",
    source_question_id: int | None = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> list[dict[str, Any]]:
    """Показывает историю ответов по стабильным исходным номерам."""
    sql = queries.QUESTIONS
    if source_question_id is not None:
        sql += " WHERE q.id=:qid"
    return await queries.rows(
        db,
        sql + " ORDER BY q.id LIMIT :limit OFFSET :offset",
        identity[0].id,
        bank,
        qid=source_question_id,
        limit=limit,
        offset=offset,
    )


@router.get("/attempts", response_model=list[schemas.HistoryItem])
async def attempts(
    db: DB,
    identity: Identity,
    bank: Bank | None = None,
    subject_id: str | None = None,
    mode: Mode | None = None,
    status: Status | None = None,
    attempt_type: Literal[
        "full_course",
        "full_subject",
        "custom_subject",
        "custom_mixed",
        "extra",
        "mistake_review",
    ]
    | None = None,
    since: AwareDatetime | None = None,
    until: AwareDatetime | None = None,
    min_score: Score = None,
    max_score: Score = None,
    sort: Literal["date", "score", "duration"] = "date",
    descending: bool = True,
    limit: Limit = 25,
    offset: Offset = 0,
) -> list[dict[str, Any]]:
    """Возвращает страницу истории по времени старта в интервале [since, until)."""
    if (since and until and since >= until) or (
        min_score is not None and max_score is not None and min_score > max_score
    ):
        raise HTTPException(422, "Некорректные границы диапазона")
    return await service.history(
        db,
        identity[0].id,
        bank,
        subject_id=subject_id,
        mode=mode,
        status=status,
        attempt_type=attempt_type,
        since=since,
        until=until,
        min_score=min_score,
        max_score=max_score,
        sort=sort,
        descending=descending,
        limit=limit,
        offset=offset,
    )


@router.get("/activity", response_model=list[schemas.Point])
@router.get("/trends", response_model=list[schemas.Point])
async def series(
    db: DB,
    identity: Identity,
    zone: Zone,
    period: activity.Period = "7d",
    bucket: activity.Bucket = "day",
    bank: Bank = "main",
) -> list[dict[str, Any]]:
    """Календарные суммы активности, точность, распределение и накопленный охват."""
    return await activity.timeline(db, identity[0].id, bank, zone, period, bucket)


@router.get("/streaks", response_model=schemas.Streak)
async def streaks(db: DB, identity: Identity, zone: Zone) -> dict[str, Any]:
    """Текущая и максимальная серии по локальным дням."""
    return await activity.streak(db, identity[0].id, zone)


@router.get("/topics", response_model=schemas.Recommendations)
async def recommendations(
    db: DB, identity: Identity, bank: Bank = "main"
) -> dict[str, Any]:
    """Возвращает слабые и сильные темы с достаточным объёмом наблюдений."""
    return service.topics(await service.reports(db, identity[0].id, bank))
