"""Запрет хранения HTTP-ответов без явно указанной политики."""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class PrivateCachePolicy:
    """Добавляет заголовок к ответу без буферизации его тела."""

    def __init__(self, app: ASGIApp) -> None:
        """Сохраняет следующий обработчик ASGI."""
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Помечает ответы по умолчанию как персональные и некешируемые."""

        async def headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).setdefault(
                    "Cache-Control", "private, no-store"
                )
            await send(message)

        await self.app(scope, receive, headers)
