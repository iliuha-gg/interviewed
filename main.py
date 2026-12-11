"""Совместимая точка запуска для конфигурации PyCharm."""

import uvicorn


def main() -> None:
    """Запускает локальный ASGI-сервер с автоматической перезагрузкой."""
    uvicorn.run(
        "interview_app.main:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
    )


if __name__ == "__main__":
    main()
