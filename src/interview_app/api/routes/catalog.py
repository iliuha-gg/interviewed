"""Публичный каталог с условной выдачей опубликованных материалов."""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.db.session import get_session
from interview_app.modules.catalog import service
from interview_app.modules.catalog.cache import CatalogCache
from interview_app.modules.catalog.models import CatalogRevision
from interview_app.modules.catalog.schemas import (
    LessonResponse,
    LessonSummary,
    SubjectSummary,
    SubjectTheoryResponse,
)

router = APIRouter(prefix="/catalog", tags=["Каталог"])
DB = Annotated[AsyncSession, Depends(get_session)]
SUBJECTS = TypeAdapter(list[SubjectSummary])
THEORY = TypeAdapter(SubjectTheoryResponse)
LESSON = TypeAdapter(LessonResponse)
CONTENTS = TypeAdapter(list[LessonSummary])


def accepts_gzip(value: str) -> bool:
    """Учитывает явный запрет gzip и разрешение через звёздочку."""
    weights = {}
    for part in value.lower().split(","):
        coding, _, quality = part.strip().partition(";")
        try:
            weights[coding] = (
                float(quality.strip().removeprefix("q=")) if quality else 1
            )
        except ValueError:
            weights[coding] = 0
    return weights.get("gzip", weights.get("*", 0)) > 0


async def public[T](
    request: Request,
    db: AsyncSession,
    adapter: TypeAdapter[T],
    load: Callable[[], Awaitable[T | None]],
) -> Response:
    """Проверяет ревизию из PostgreSQL перед каждым обращением к кешу."""
    cache: CatalogCache = request.app.state.catalog_cache
    revision = select(CatalogRevision.revision).where(CatalogRevision.id == 1)
    path = request.url.path
    key = (await db.scalar(revision), path)
    item = cache.get(key)
    if item is None:
        # Между загрузкой связанных таблиц импорт не может опубликовать новую ревизию.
        key = (await db.scalar(revision.with_for_update(read=True)), path)
        model = await load()
        if model is None:
            raise HTTPException(404, "Материал не найден")
        item = cache.put(key, adapter.dump_json(model))
    headers = {
        "ETag": item.etag,
        "Vary": "Accept-Encoding",
        "Cache-Control": "public, no-cache",
    }
    match = request.headers.get("if-none-match", "")
    if any(
        tag.strip().removeprefix("W/") in ("*", item.etag[2:])
        for tag in match.split(",")
    ):
        return Response(status_code=304, headers=headers)
    body = item.body
    if item.compressed and accepts_gzip(request.headers.get("accept-encoding", "")):
        body = item.compressed
        headers["Content-Encoding"] = "gzip"
    return Response(body, media_type="application/json", headers=headers)


@router.get("/subjects", response_model=list[SubjectSummary])
async def subjects(request: Request, session: DB) -> Response:
    """Возвращает доступность предметов и краткий каталог глав."""
    return await public(
        request, session, SUBJECTS, lambda: service.list_catalog(session)
    )


@router.get("/subjects/{subject_id}/theory", response_model=SubjectTheoryResponse)
async def subject_theory(subject_id: str, request: Request, session: DB) -> Response:
    """Возвращает опубликованную теорию предмета для существующих клиентов."""
    return await public(
        request,
        session,
        THEORY,
        lambda: service.get_subject_theory(session, subject_id),
    )


@router.get("/chapters/{chapter_id}/lessons", response_model=list[LessonSummary])
async def contents(chapter_id: str, request: Request, session: DB) -> Response:
    """Возвращает оглавление опубликованной главы."""
    return await public(
        request, session, CONTENTS, lambda: service.chapter_lessons(session, chapter_id)
    )


@router.get("/lessons/{lesson_id}", response_model=LessonResponse)
async def lesson(lesson_id: str, request: Request, session: DB) -> Response:
    """Отдаёт один опубликованный урок со связанными концептами."""
    return await public(
        request, session, LESSON, lambda: service.get_lesson(session, lesson_id)
    )
