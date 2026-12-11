"""Последние внутренние ошибки процесса для System Health.

Хранится только тип исключения, метод, шаблон маршрута и время — без
сообщения исключения, тела запроса, заголовков и параметров.
"""

import logging
from collections import deque
from datetime import UTC, datetime
from time import monotonic

from fastapi import Request
from fastapi.responses import JSONResponse

log = logging.getLogger(__name__)
STARTED = monotonic()
RECENT: deque[dict] = deque(maxlen=50)
TOTAL = {"count": 0}


async def internal_error(request: Request, exc: Exception) -> JSONResponse:
    """500 без подробностей клиенту; в журнал процесса — тип и маршрут."""
    route = request.scope.get("route")
    path = getattr(route, "path", None) or "unmatched"
    RECENT.appendleft(
        {
            "at": datetime.now(UTC).isoformat(),
            "type": type(exc).__name__,
            "method": request.method,
            "route": path,
        }
    )
    TOTAL["count"] += 1
    log.error("unhandled %s on %s %s", type(exc).__name__, request.method, path)
    return JSONResponse({"detail": "Внутренняя ошибка"}, status_code=500)


def uptime() -> int:
    """Секунды с запуска процесса."""
    return int(monotonic() - STARTED)
