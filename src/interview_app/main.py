"""Фабрика ASGI-приложения Telegram Interview App."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.middleware.trustedhost import TrustedHostMiddleware

from interview_app.api.router import api_router
from interview_app.api.routes.health import router as health_router
from interview_app.core.config import get_settings
from interview_app.core.errors import internal_error
from interview_app.core.frontend import install as install_frontend
from interview_app.core.http_cache import PrivateCachePolicy
from interview_app.core.logging import RequestLog, configure_logging
from interview_app.core.security import (
    BodyLimit,
    SecurityHeaders,
    WriteLimit,
    database_unavailable,
    validation_error,
)
from interview_app.modules.admin.web import install as install_admin
from interview_app.modules.catalog.cache import CatalogCache
from interview_app.modules.control import broadcast
from interview_app.modules.quiz.service import QuizError

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Отправитель рассылок (если включён); при остановке закрывает пул."""
    from interview_app.db.session import async_session_factory, engine

    settings = get_settings()
    log.info(
        "startup version=%s env=%s owner=%s bot=%s webapp=%s worker=%s static=%s",
        settings.version,
        settings.env,
        settings.owner_telegram_id is not None,
        settings.bot_token is not None,
        settings.webapp_url is not None,
        settings.broadcast_worker,
        settings.static_dir is not None,
    )
    if settings.env == "production" and settings.owner_telegram_id is None:
        log.warning("APP_OWNER_TELEGRAM_ID is not set: Gode Mode is unavailable")
    worker = None
    if get_settings().broadcast_worker:
        worker = asyncio.create_task(broadcast.run(async_session_factory))
    yield
    if worker is not None:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker
    await engine.dispose()
    log.info("shutdown complete")


def create_app() -> FastAPI:
    """Создаёт FastAPI-приложение без неявных обращений к базе при импорте."""
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    application = FastAPI(
        title=settings.name,
        debug=settings.debug,
        version="0.1.0",
        docs_url="/docs" if settings.env != "production" else None,
        redoc_url="/redoc" if settings.env != "production" else None,
        lifespan=lifespan,
    )
    application.state.catalog_cache = CatalogCache()

    application.add_middleware(PrivateCachePolicy)
    application.include_router(health_router)

    @application.exception_handler(QuizError)
    async def quiz_error(request: Request, error: QuizError) -> JSONResponse:
        """Возвращает публичную причину отказа и ревизию для восстановления."""
        payload: dict[str, str | int] = {"detail": str(error)}
        if error.revision is not None:
            payload["revision"] = error.revision
        return JSONResponse(status_code=error.status, content=payload)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Authorization", "Content-Type", "If-None-Match"],
        expose_headers=["ETag"],
    )
    application.include_router(api_router, prefix=settings.api_prefix)
    install_admin(application)
    application.add_exception_handler(RequestValidationError, validation_error)
    application.add_exception_handler(Exception, internal_error)
    for failure in (OSError, OperationalError, InterfaceError, PoolTimeout):
        application.add_exception_handler(failure, database_unavailable)
    # Порядок: последний добавленный слой выполняется первым.
    application.add_middleware(
        WriteLimit, prefix=settings.api_prefix, limit=settings.write_rate_limit
    )
    application.add_middleware(
        BodyLimit, default=settings.max_body_bytes, admin=32 * 1024 * 1024
    )
    reserved = (settings.api_prefix, "/admin", "/health", "/docs", "/redoc", "/openapi")
    if settings.static_dir is not None:
        install_frontend(application, settings.static_dir, reserved)
    application.add_middleware(
        SecurityHeaders,
        hsts=settings.env == "production",
        api=reserved if settings.static_dir is not None else (),
    )
    application.add_middleware(
        TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts
    )
    application.add_middleware(RequestLog)
    return application


app = create_app()
