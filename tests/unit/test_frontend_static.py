"""Раздача собранного Mini App backend-процессом (production, один origin)."""

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from interview_app.core.config import get_settings
from interview_app.main import create_app


@pytest.fixture
async def http(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # noqa: ANN201
    """Приложение с каталогом статики во временной папке."""
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><div id=root></div>")
    (tmp_path / "assets" / "app-abc123.js").write_text("console.log(1)")
    (tmp_path.parent / "secret.txt").write_text("outside")
    monkeypatch.setattr(get_settings(), "static_dir", tmp_path)
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


async def test_spa_fallback_and_headers(http: AsyncClient) -> None:
    page = await http.get("/control/admins")
    assert page.status_code == 200 and "root" in page.text
    assert page.headers["Cache-Control"] == "no-cache"
    assert (
        "frame-ancestors https://web.telegram.org"
        in page.headers["Content-Security-Policy"]
    )
    assert "X-Frame-Options" not in page.headers
    head = await http.head("/")
    assert (
        head.status_code == 200
        and "frame-ancestors" in head.headers["Content-Security-Policy"]
    )
    asset = await http.get("/assets/app-abc123.js")
    assert "immutable" in asset.headers["Cache-Control"]
    assert (await http.get("/assets/missing.js")).status_code == 404


async def test_api_keeps_strict_headers_and_traversal_is_blocked(
    http: AsyncClient,
) -> None:
    api = await http.get("/api/v1/unknown")
    assert api.status_code == 404 and api.headers["X-Frame-Options"] == "DENY"
    assert api.headers["Content-Security-Policy"].startswith("default-src 'none'")
    for path in ("/..%2fsecret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt"):
        reply = await http.get(path)
        assert "outside" not in reply.text, path
