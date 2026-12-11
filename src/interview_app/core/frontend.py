"""Раздача собранного Mini App тем же процессом: один origin, без CORS.

Включается ``APP_STATIC_DIR`` (каталог ``frontend/dist``). Файлы с хешем в имени
кэшируются надолго, ``index.html`` — никогда. Неизвестные пути без расширения
возвращают ``index.html`` (маршруты React Router). Пути API, админки и health
сюда не попадают: они зарегистрированы раньше.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

# Telegram: SDK с telegram.org, Mini App во фрейме web.telegram.org.
CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self' https://telegram.org",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: https:",
        "font-src 'self' data:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors https://web.telegram.org https://*.telegram.org",
    ]
)
HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


def install(app: FastAPI, root: Path, reserved: tuple[str, ...]) -> None:
    """Добавляет последний маршрут-перехватчик для статики и SPA."""
    root = root.resolve()
    index = root / "index.html"
    if not index.is_file():
        raise RuntimeError(f"APP_STATIC_DIR без index.html: {root}")

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def frontend(path: str, request: Request) -> FileResponse:
        if request.url.path.startswith(reserved):
            raise HTTPException(404, "Not Found")
        target = (root / path).resolve()
        if path and target.is_file() and target.is_relative_to(root):
            immutable = path.startswith("assets/")
            return FileResponse(
                target,
                headers={
                    **HEADERS,
                    "Cache-Control": "public, max-age=31536000, immutable"
                    if immutable
                    else "public, max-age=3600",
                },
            )
        if Path(path).suffix:
            raise HTTPException(404, "Not Found")
        return FileResponse(index, headers={**HEADERS, "Cache-Control": "no-cache"})
