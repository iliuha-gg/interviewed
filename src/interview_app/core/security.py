"""Защитные ASGI-слои: заголовки, лимит тела и частота изменяющих запросов."""

import hashlib
import logging
from collections import OrderedDict
from time import monotonic

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from interview_app.core.config import get_settings

API_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cross-Origin-Resource-Policy": "same-origin",
}
DOCS = ("/docs", "/redoc", "/openapi.json")


class SecurityHeaders:
    """Заголовки для ответов API; страницы админки задают свои строже."""

    def __init__(self, app: ASGIApp, *, hsts: bool, api: tuple[str, ...] = ()) -> None:
        """HSTS — только в production; ``api`` — префиксы ответов API.

        Если задан ``api``, страницы Mini App (остальные пути) получают свои
        заголовки из core/frontend.py: запрет фреймов сломал бы Telegram Web.
        """
        self.app = app
        self.hsts = hsts
        self.api = api

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Добавляет недостающие заголовки, не трогая уже заданные."""
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        docs = scope["path"].startswith(DOCS)
        page = bool(self.api) and not scope["path"].startswith(self.api)

        async def wrapped(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in API_HEADERS.items():
                    if docs and name == "Content-Security-Policy":
                        continue
                    if page and name != "X-Content-Type-Options":
                        continue
                    headers.setdefault(name, value)
                if self.hsts:
                    headers.setdefault("Strict-Transport-Security", "max-age=31536000")
            await send(message)

        await self.app(scope, receive, wrapped)


class BodyLimit:
    """413 для тел больше лимита: по Content-Length и по фактическому потоку."""

    def __init__(self, app: ASGIApp, *, default: int, admin: int) -> None:
        """Лимиты в байтах: общий и для импорта контента в админке."""
        self.app = app
        self.default = default
        self.admin = admin

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Отклоняет запрос до чтения лишнего тела."""
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        large = path.startswith("/admin") or path.endswith("/control/content/import")
        limit = self.admin if large else self.default
        declared = Headers(scope=scope).get("content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            return await too_large(send)
        seen = 0

        async def counted() -> Message:
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    # FastAPI пропускает HTTPException при чтении тела как есть.
                    raise HTTPException(413, "Слишком большой запрос")
            return message

        await self.app(scope, counted, send)


async def too_large(send: Send) -> None:
    """Короткий ответ 413 без отражения запроса."""
    await JSONResponse({"detail": "Слишком большой запрос"}, 413)(
        {"type": "http"}, _empty, send
    )


async def _empty() -> Message:
    return {"type": "http.request", "body": b""}


def client_ip(scope: Scope) -> str:
    """Адрес клиента: заголовок прокси хостинга (если настроен) или TCP-адрес."""
    name = get_settings().client_ip_header
    if name:
        value = Headers(scope=scope).get(name, "").strip()
        if value and len(value) <= 64:
            return value
    client = scope.get("client")
    return client[0] if client else "unknown"


class WriteLimit:
    """Скользящее окно для POST/PUT/DELETE API на сессию (или адрес) в процессе.

    Один процесс — одно окно: при нескольких процессах лимит умножается,
    и его нужно перенести на общий ingress (см. docs/SECURITY.md).
    """

    def __init__(
        self, app: ASGIApp, *, prefix: str, limit: int, window: float = 60
    ) -> None:
        """Лимит запросов за окно; ключей не больше 20 000, старые вытесняются."""
        self.app = app
        self.prefix = prefix
        self.limit = limit
        self.window = window
        self.hits: OrderedDict[str, list[float]] = OrderedDict()

    def key(self, scope: Scope) -> str:
        """Отпечаток bearer-токена; без него — адрес клиента."""
        auth = Headers(scope=scope).get("authorization", "")
        if auth:
            return hashlib.sha256(auth.encode()).hexdigest()
        return "ip:" + client_ip(scope)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Пропускает чтение и служебные пути, считает изменяющие запросы."""
        path = scope.get("path", "")
        if (
            scope["type"] != "http"
            or scope["method"] in {"GET", "HEAD", "OPTIONS"}
            or not path.startswith(self.prefix)
            or path.startswith(self.prefix + "/telegram/")
        ):
            return await self.app(scope, receive, send)
        now = monotonic()
        key = self.key(scope)
        recent = [t for t in self.hits.pop(key, []) if now - t < self.window]
        if len(recent) >= self.limit:
            self.hits[key] = recent
            retry = str(int(self.window - (now - recent[0])) + 1)
            response = JSONResponse(
                {"detail": "Слишком много запросов, повторите позже"},
                429,
                headers={"Retry-After": retry},
            )
            return await response(scope, receive, send)
        recent.append(now)
        self.hits[key] = recent
        while len(self.hits) > 20000:
            self.hits.popitem(last=False)
        await self.app(scope, receive, send)


async def validation_error(request: Request, exc: Exception) -> JSONResponse:
    """422 без отражения введённых значений (initData, ответы, токены)."""
    errors = exc.errors() if isinstance(exc, RequestValidationError) else []
    detail = [{k: e[k] for k in ("type", "loc", "msg") if k in e} for e in errors]
    return JSONResponse({"detail": detail}, 422)


log = logging.getLogger(__name__)


async def database_unavailable(request: Request, exc: Exception) -> JSONResponse:
    """503 вместо 500 при недоступной базе: клиент повторит запрос сам."""
    log.warning("База недоступна: %s на %s", type(exc).__name__, request.url.path)
    return JSONResponse(
        {"detail": "Сервис временно недоступен"}, 503, headers={"Retry-After": "5"}
    )
