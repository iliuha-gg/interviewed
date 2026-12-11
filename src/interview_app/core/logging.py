"""Журналирование: текст для разработки, JSON-строки для production.

Каждая запись получает ``request_id`` текущего запроса. Токены, initData,
cookie и тела запросов не пишутся нигде; журнал запросов содержит только
метод, шаблон маршрута, статус и длительность.
"""

import json
import logging
import re
from contextvars import ContextVar
from logging.config import dictConfig
from time import perf_counter
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

request_id: ContextVar[str] = ContextVar("request_id", default="-")
INCOMING = re.compile(r"^[A-Za-z0-9-]{8,64}$")
log = logging.getLogger("interview_app.request")


class RequestId(logging.Filter):
    """Добавляет идентификатор запроса в каждую запись."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Не отбрасывает записи."""
        record.request_id = request_id.get()
        return True


class JsonFormatter(logging.Formatter):
    """Одна строка JSON на запись."""

    def format(self, record: logging.LogRecord) -> str:
        """Время, уровень, источник, сообщение и дополнительные поля."""
        data = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        for key in ("method", "route", "status", "duration_ms"):
            if hasattr(record, key):
                data[key] = getattr(record, key)
        if record.exc_info:
            data["exception"] = record.exc_info[0].__name__
        return json.dumps(data, ensure_ascii=False)


def configure_logging(level: str, fmt: str = "text") -> None:
    """Консольный журнал без секретов."""
    dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "filters": {"request_id": {"()": RequestId}},
            "formatters": {
                "text": {
                    "format": "%(asctime)s %(levelname)s %(name)s "
                    "[%(request_id)s] %(message)s",
                    "datefmt": "%Y-%m-%dT%H:%M:%S%z",
                },
                "json": {"()": JsonFormatter},
            },
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "formatter": fmt,
                    "filters": ["request_id"],
                }
            },
            "root": {"handlers": ["console"], "level": level},
            "loggers": {
                "uvicorn.access": {
                    "handlers": ["console"],
                    "level": level,
                    "propagate": False,
                }
            },
        }
    )
    logging.captureWarnings(True)


class RequestLog:
    """Идентификатор запроса (X-Request-ID) и одна строка журнала на запрос."""

    def __init__(self, app: ASGIApp) -> None:
        """Оборачивает приложение."""
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Берёт корректный входящий ID или создаёт новый."""
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        incoming = (
            dict(scope.get("headers") or []).get(b"x-request-id", b"").decode("latin-1")
        )
        rid = incoming if INCOMING.fullmatch(incoming) else uuid4().hex
        token = request_id.set(rid)
        started = perf_counter()
        status = 500

        async def wrapped(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = rid
            await send(message)

        try:
            await self.app(scope, receive, wrapped)
        finally:
            route = getattr(scope.get("route"), "path", None) or "unmatched"
            if not route.startswith(("/health", "/assets")):
                log.info(
                    "%s %s %s",
                    scope["method"],
                    route,
                    status,
                    extra={
                        "method": scope["method"],
                        "route": route,
                        "status": status,
                        "duration_ms": round((perf_counter() - started) * 1000, 1),
                    },
                )
            request_id.reset(token)
