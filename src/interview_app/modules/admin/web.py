"""HTML-интерфейс сотрудников с серверной авторизацией каждой операции."""

import hashlib
import hmac
import json
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import DataError, IntegrityError
from starlette.types import Scope

from interview_app.api.routes.identity import DB
from interview_app.core.config import get_settings
from interview_app.core.security import client_ip
from interview_app.modules.admin import content, reports, security, transfer
from interview_app.modules.admin.models import BrowserSession, EditorialRecord, Staff
from interview_app.modules.identity.models import User, UserSession

ROOT = Path(__file__).parent
ASSETS = (
    "/admin/assets/"
    + hashlib.sha256(
        b"".join(
            p.read_bytes() for p in sorted((ROOT / "static").iterdir()) if p.is_file()
        )
    ).hexdigest()[:16]
)
templates = Jinja2Templates(directory=ROOT / "templates")
router = APIRouter(prefix="/admin", include_in_schema=False)
Page = Annotated[int, Query(ge=1, le=1000000)]
Search = Annotated[str, Query(max_length=120)]
MAX_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class Principal:
    """Проверенная идентичность сотрудника на время HTTP-запроса."""

    login: str
    role: str


class PanelError(Exception):
    """Ожидаемый отказ, который можно показать сотруднику."""

    def __init__(self, message: str, status: int = 400) -> None:
        """Сохраняет безопасный текст и статус."""
        super().__init__(message)
        self.status = status


def render(
    request: Request, template: str, title: str, status: int = 200, **data: Any
) -> Response:
    """Рендерит экранированный шаблон с политикой приватного ответа."""
    token = request.cookies.get(security.COOKIE, "")
    return templates.TemplateResponse(
        request=request,
        name=template + ".html",
        context={
            "title": title,
            "assets": ASSETS,
            "staff": getattr(request.state, "staff", None),
            "permissions": security.ACCESS,
            "csrf": security.csrf(token),
            "labels": content.LABELS,
            **data,
        },
        status_code=status,
        headers={
            "Cache-Control": "private, no-store",
            "Referrer-Policy": "same-origin",
            "X-Frame-Options": "DENY",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": (
                "default-src 'self'; script-src 'self'; style-src 'self'; "
                "img-src 'self' https:; object-src 'none'; base-uri 'none'; "
                "form-action 'self'; frame-ancestors 'none'"
            ),
        },
    )


def cookie(response: Response, name: str, value: str, age: int) -> None:
    """Ограничивает cookie административным пространством и сроком действия."""
    secure = get_settings().env in {"production", "staging"}
    response.set_cookie(
        name,
        value,
        max_age=age,
        httponly=True,
        secure=secure,
        samesite="strict",
        path="/admin",
    )


async def form(request: Request) -> dict[str, str]:
    """Читает ограниченную по размеру URL-encoded форму."""
    if (
        request.headers.get("content-type", "").split(";")[0]
        != "application/x-www-form-urlencoded"
    ):
        raise PanelError("Ожидается HTML-форма", 415)
    origin = request.headers.get("origin")
    if origin and (urlsplit(origin).scheme, urlsplit(origin).netloc) != (
        request.url.scheme,
        request.url.netloc,
    ):
        raise PanelError("Другой источник запроса", 403)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > MAX_BYTES * 3:
            raise PanelError("Файл превышает допустимый размер", 413)
    try:
        values = parse_qs(raw.decode(), keep_blank_values=True, max_num_fields=24)
    except (UnicodeError, ValueError) as exc:
        raise PanelError("Не удалось прочитать форму") from exc
    if any(len(v) != 1 for v in values.values()):
        raise PanelError("Повтор поля формы")
    return {k: v[0] for k, v in values.items()}


def parse(value: str) -> dict:
    """Отвергает дубли ключей и JSON, не являющийся объектом."""

    def unique(pairs: list) -> dict:
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError("Повтор ключа JSON")
            result[k] = v
        return result

    if len(value.encode()) > MAX_BYTES:
        raise ValueError("Максимальный размер JSON — 8 МиБ")

    def reject_number(_: str) -> None:
        raise ValueError("Число выходит за пределы формата JSON")

    obj = json.loads(value, object_pairs_hook=unique, parse_constant=reject_number)
    if not isinstance(obj, dict):
        raise ValueError("Ожидается объект JSON")
    return obj


def permission(area: str) -> Callable[[Request, DB], Awaitable[Principal]]:
    """Создаёт серверную проверку роли, сессии и POST-токена."""

    async def check(request: Request, db: DB) -> Principal:
        token = request.cookies.get(security.COOKIE, "")
        staff = (
            await db.scalar(
                select(Staff)
                .join(BrowserSession)
                .where(
                    BrowserSession.digest == security.digest(token),
                    BrowserSession.expires_at > func.now(),
                    Staff.active,
                )
            )
            if token
            else None
        )
        if not staff:
            raise PanelError("Требуется вход", 401)
        principal = Principal(staff.login, staff.role)
        request.state.staff = principal
        if area and area not in security.ACCESS.get(staff.role, set()):
            raise PanelError("Недостаточно прав", 403)
        if request.method == "POST":
            values = await form(request)
            if not secrets.compare_digest(
                values.get("csrf", "").encode(), security.csrf(token).encode()
            ):
                raise PanelError("Форма устарела. Обновите страницу", 403)
            request.state.form = values
        return principal

    return check


Member = Annotated[Principal, Depends(permission(""))]
Editor = Annotated[Principal, Depends(permission("content"))]
Support = Annotated[Principal, Depends(permission("users"))]
Owner = Annotated[Principal, Depends(permission("staff"))]
Auditor = Annotated[Principal, Depends(permission("audit"))]


def goto(path: str) -> RedirectResponse:
    """Завершает POST переходом на GET."""
    return RedirectResponse("/admin" + path, status_code=303)


@router.get("/login")
async def login_page(request: Request) -> Response:
    """Выдаёт одноразовую форму входа."""
    nonce = secrets.token_urlsafe(32)
    response = render(request, "login", "Вход", nonce=nonce)
    cookie(response, security.NONCE, nonce, 600)
    return response


@router.post("/login")
async def login(request: Request, db: DB) -> Response:
    """Обменивает реквизиты и CSRF входа на cookie-сессию."""
    f = await form(request)
    nonce = request.cookies.get(security.NONCE)
    if not nonce or not hmac.compare_digest(nonce.encode(), f.get("csrf", "").encode()):
        raise PanelError("Обновите форму входа", 403)
    name = f.get("login", "").strip().lower()
    password = f.get("password", "")
    if len(name) > 64 or len(password) > 256:
        raise PanelError("Некорректные реквизиты", 401)
    token, status = await security.login(db, name, password, client_ip(request.scope))
    if not token:
        return render(
            request,
            "login",
            "Вход",
            status,
            nonce=nonce,
            error="Попробуйте позднее" if status == 429 else "Проверьте логин и пароль",
        )
    response = goto("")
    cookie(response, security.COOKIE, token, 8 * 3600)
    cookie(response, security.NONCE, "", 0)
    return response


@router.post("/logout")
async def logout(request: Request, db: DB, staff: Member) -> Response:
    """Отзывает только текущую сессию сотрудника."""
    await db.execute(
        delete(BrowserSession).where(
            BrowserSession.digest == security.digest(request.cookies[security.COOKIE])
        )
    )
    security.audit(db, staff.login, "logout", "admin", "Выход из панели")
    await db.commit()
    result = goto("/login")
    cookie(result, security.COOKIE, "", 0)
    return result


@router.get("")
@router.get("/")
async def home(request: Request, db: DB, staff: Member) -> Response:
    """Показывает реальные показатели учебного сервиса."""
    return render(
        request,
        "home",
        "Обзор",
        **await reports.dashboard(db),
        events=(await reports.events(db, 1, 5))[:5]
        if "audit" in security.ACCESS[staff.role]
        else [],
    )


def known(kind: str) -> None:
    """Ограничивает типы сущностей известными редакторами."""
    if kind not in content.MODELS:
        raise PanelError("Раздел не найден", 404)


@router.get("/content/{kind}")
async def catalog(
    request: Request,
    db: DB,
    staff: Editor,
    kind: str,
    q: Search = "",
    state: str = "",
    page: Page = 1,
) -> Response:
    """Показывает постраничный каталог карточек."""
    known(kind)
    rows = await reports.catalog(db, kind, q, state, page)
    return render(
        request,
        "catalog",
        content.LABELS[kind],
        rows=rows[:25],
        more=len(rows) > 25,
        page=page,
        q=q,
        state=state,
        kind=kind,
    )


@router.get("/content/{kind}/{key}")
async def editor(
    request: Request, db: DB, staff: Editor, kind: str, key: str
) -> Response:
    """Открывает рабочую копию или новую карточку."""
    known(kind)
    rec = await db.get(EditorialRecord, (kind, key))
    doc = (rec.draft if rec else None) or await content.live(db, kind, key)
    if not doc and key != "new":
        raise PanelError("Материал не найден", 404)
    return render(
        request,
        "editor",
        (
            "Новая карточка"
            if not doc
            else str(doc.get("title") or doc.get("prompt") or key)
        ),
        doc=doc or {},
        kind=kind,
        key=key,
        version=await content.revision(db, kind, key),
        stage=rec.state if rec else None,
    )


@router.post("/content/{kind}/{key}")
async def edit(
    request: Request, db: DB, staff: Editor, kind: str, key: str
) -> Response:
    """Записывает редакционное действие вместе с аудитом."""
    known(kind)
    f = request.state.form
    try:
        doc = parse(f.get("document", ""))
        ident = doc.get("id", "") if key == "new" else key
        if ident == "new":
            raise ValueError("Выберите другой ID")
        await content.save(
            db,
            staff.login,
            kind,
            ident,
            doc,
            f.get("action", "draft"),
            f.get("revision", ""),
        )
        if f.get("action") != "draft":
            await content.validate_publication(db)
        await db.commit()
    except (ValueError, DataError, IntegrityError) as exc:
        await db.rollback()
        raise PanelError(
            str(exc) if isinstance(exc, ValueError) else "Конфликт ID или привязки", 409
        ) from exc
    return goto(f"/content/{kind}/{ident}?saved=1")


@router.get("/sources")
async def sources(
    request: Request, db: DB, staff: Editor, q: Search = "", page: Page = 1
) -> Response:
    """Ищет исходный номер, текст или предмет и ведёт к связанным редакторам."""
    rows = await reports.source_bank(db, q, page)
    return render(
        request,
        "sources",
        "Исходные вопросы",
        rows=rows[:25],
        q=q,
        page=page,
        more=len(rows) > 25,
    )


@router.get("/users")
async def user_list(
    request: Request,
    db: DB,
    staff: Support,
    q: Search = "",
    state: str = "",
    page: Page = 1,
) -> Response:
    """Отображает профили и персональные агрегаты."""
    rows = await reports.users(db, q, state, page)
    return render(
        request,
        "users",
        "Пользователи",
        rows=rows[:25],
        more=len(rows) > 25,
        page=page,
        q=q,
        state=state,
    )


@router.post("/users/{uid}")
async def user_action(uid: UUID, request: Request, db: DB, staff: Support) -> Response:
    """Меняет состояние пользователя или отзывает все его сессии."""
    user = await db.get(User, uid, with_for_update=True)
    action = request.state.form.get("action")
    if not user or action not in {"block", "unblock", "revoke"}:
        raise PanelError("Пользователь или операция не найдены", 404)
    if action != "revoke":
        user.is_active = action == "unblock"
    if action != "unblock":
        await db.execute(
            update(UserSession)
            .where(UserSession.user_id == uid, UserSession.revoked_at.is_(None))
            .values(revoked_at=func.now())
        )
    security.audit(
        db, staff.login, action, str(uid), "Управление доступом пользователя"
    )
    await db.commit()
    return goto("/users?saved=1")


@router.get("/staff")
async def staff_list(
    request: Request, db: DB, staff: Owner, page: Page = 1
) -> Response:
    """Выводит учётные записи сотрудников без хешей паролей."""
    rows = list(
        await db.scalars(
            select(Staff).order_by(Staff.login).limit(26).offset((page - 1) * 25)
        )
    )
    return render(
        request, "staff", "Сотрудники", rows=rows[:25], page=page, more=len(rows) > 25
    )


@router.post("/staff/{name}")
async def staff_action(name: str, request: Request, db: DB, staff: Owner) -> Response:
    """Приостанавливает или восстанавливает доступ сотрудника."""
    action = request.state.form.get("action")
    if action not in {"block", "unblock"}:
        raise PanelError("Неизвестная операция")
    try:
        await security.set_staff_active(db, staff.login, name, action == "unblock")
    except ValueError as exc:
        raise PanelError(str(exc), 409) from exc
    await db.commit()
    return goto("/staff?saved=1")


@router.get("/audit")
async def journal(request: Request, db: DB, staff: Auditor, page: Page = 1) -> Response:
    """Показывает журнал административных действий."""
    rows = await reports.events(db, page)
    return render(
        request,
        "audit",
        "Журнал действий",
        rows=rows[:25],
        page=page,
        more=len(rows) > 25,
    )


@router.get("/transfer")
async def exchange(request: Request, staff: Editor) -> Response:
    """Открывает формы обмена учебными материалами."""
    return render(request, "transfer", "Импорт и экспорт")


@router.get("/export")
async def download(
    request: Request, db: DB, staff: Editor, subject: Search = "", chapter: Search = ""
) -> Response:
    """Экспортирует согласованный снимок выбранной области без личных данных."""
    await content.lock(db)
    bundle = await transfer.export(db, subject, chapter)
    return JSONResponse(
        bundle,
        headers={
            "Content-Disposition": 'attachment; filename="course.json"',
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/import")
async def upload(request: Request, db: DB, staff: Editor) -> Response:
    """Возвращает результат пробного или подтверждённого импорта."""
    f = request.state.form
    try:
        run = f.get("action") == "apply"
        result = await transfer.apply_bundle(
            db,
            staff.login,
            parse(f.get("document", "")),
            f.get("subject", ""),
            f.get("chapter", ""),
            run,
            f.get("receipt", ""),
        )
        if run:
            await db.commit()
        else:
            await db.rollback()
        return JSONResponse(result)
    except (
        ValueError,
        DataError,
        IntegrityError,
        KeyError,
        TypeError,
        AttributeError,
    ) as exc:
        await db.rollback()
        return JSONResponse(
            {
                "error": str(exc)
                if isinstance(exc, ValueError)
                else "Некорректная структура или конфликт связей"
            },
            status_code=409,
        )


class PanelAssets(StaticFiles):
    """Разрешает длительное кеширование ресурсов по адресу с отпечатком."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        """Выставляет политику только при успешном чтении ресурса."""
        response = await super().get_response(path, scope)
        if response.status_code in {200, 304}:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def install(app: FastAPI) -> None:
    """Подключает локальные ресурсы и маршруты административной панели."""
    app.mount(ASSETS, PanelAssets(directory=ROOT / "static"), name="admin-assets")
    app.include_router(router)

    @app.exception_handler(PanelError)
    async def panel_error(request: Request, exc: PanelError) -> Response:
        if exc.status == 401 and request.method == "GET":
            return goto("/login")
        return render(
            request, "error", "Операция не выполнена", exc.status, error=str(exc)
        )
