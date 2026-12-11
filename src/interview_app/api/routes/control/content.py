"""Content Studio: обёртка над редакционным ядром этапа 6 (modules/admin).

Публикация задания создаёт новую версию; попытки ссылаются на свою версию,
поэтому история результатов и активные сессии не меняются. Код не исполняется:
пример Python проверяется только синтаксическим разбором (ast.parse).
"""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select, text
from sqlalchemy.exc import DataError, IntegrityError

from interview_app.api.routes.control.deps import DB, allow
from interview_app.modules.admin import content as core
from interview_app.modules.admin import reports, transfer
from interview_app.modules.admin.models import Audit, EditorialRecord
from interview_app.modules.catalog.models import SourceQuestion
from interview_app.modules.control.access import Principal
from interview_app.modules.control.audit import record
from interview_app.modules.control.models import AuditRecord

router = APIRouter()
Kind = Literal["subject", "chapter", "lesson", "quiz"]
CREATE = {
    "quiz": "content.questions.create",
    "lesson": "content.lessons.create",
    "chapter": "content.lessons.create",
    "subject": "content.lessons.create",
}
EDIT = {
    "quiz": "content.questions.edit",
    "lesson": "content.lessons.edit",
    "chapter": "content.lessons.edit",
    "subject": "content.lessons.edit",
}


class Save(BaseModel):
    """Действие редактора над документом; ревизия защищает от гонки."""

    model_config = ConfigDict(extra="forbid")
    doc: dict[str, Any]
    action: Literal["draft", "publish", "archive", "unpublish"]
    revision: str = Field(max_length=128)


class Check(BaseModel):
    """Документ для проверки без сохранения."""

    model_config = ConfigDict(extra="forbid")
    doc: dict[str, Any]


class Import(BaseModel):
    """Пакет курса; применение — только с квитанцией пробного прогона."""

    model_config = ConfigDict(extra="forbid")
    bundle: dict[str, Any]
    subject: str = Field("", max_length=96)
    chapter: str = Field("", max_length=96)
    apply: bool = False
    receipt: str = Field("", max_length=128)


def actor(principal: Principal) -> str:
    """Имя автора в журнале редакции этапа 6."""
    return f"telegram:{principal.telegram_id}"


def required(kind: str, action: str, live: dict | None, doc: dict) -> set[str]:
    """Права для действия: создание/правка, концепты, публикация, архив."""
    if action in ("archive", "unpublish"):
        return {"content.archive"}
    needs = {CREATE[kind] if live is None else EDIT[kind]}
    if kind == "lesson":
        old = {c["id"]: c for c in (live or {}).get("concepts", [])}
        for concept in doc.get("concepts") or []:
            if not isinstance(concept, dict):
                continue
            known = old.get(concept.get("id"))
            if known is None:
                needs.add("content.concepts.create")
            elif any(concept.get(k) != v for k, v in known.items()):
                needs.add("content.concepts.edit")
    if action == "publish":
        needs.add("content.publish")
    return needs


@router.get("/control/content/{kind}")
async def catalog(
    kind: Kind,
    db: DB,
    _: Annotated[Principal, allow("content.read")],
    q: Annotated[str, Query(max_length=80)] = "",
    state: Literal["", "published", "draft", "archived", "unpublished"] = "",
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
) -> dict:
    """Опубликованные карточки и черновики редакции, по 25."""
    rows = await reports.catalog(db, kind, q.strip(), state, page)
    return {"items": [dict(r) for r in rows[:25]], "more": len(rows) > 25}


@router.get("/control/content/{kind}/{key}")
async def card(
    kind: Kind, key: str, db: DB, _: Annotated[Principal, allow("content.read")]
) -> dict:
    """Рабочая копия, опубликованная версия и сведения для проверки."""
    rec = await db.get(EditorialRecord, (kind, key))
    live = await core.live(db, kind, key)
    if live is None and (rec is None or rec.draft is None):
        raise HTTPException(404, "Материал не найден")
    source = None
    stats = None
    if kind == "quiz":
        doc = (rec.draft if rec and rec.draft else None) or live or {}
        sq = await db.get(SourceQuestion, doc.get("source_question_id") or 0)
        if sq is not None:
            source = {"id": sq.id, "question": sq.question, "code": sq.source_code}
        stats = dict(
            (
                await db.execute(
                    text("""
                SELECT count(*) AS answered,
                  count(*) FILTER (WHERE i.correct) AS correct,
                  count(DISTINCT i.version) AS versions
                FROM quiz_items i JOIN quiz_attempts a ON a.id = i.attempt_id
                WHERE i.question_id = :key AND i.confirmed_at IS NOT NULL
                  AND (a.mode = 'practice' OR a.status = 'completed')"""),
                    {"key": key},
                )
            )
            .mappings()
            .one()
        )
    return {
        "kind": kind,
        "key": key,
        "doc": (rec.draft if rec and rec.draft else None) or live,
        "live": live,
        "has_draft": bool(rec and rec.draft),
        "state": rec.state if rec else ("published" if live else "draft"),
        "revision": await core.revision(db, kind, key),
        "source": source,
        "stats": stats,
    }


@router.post("/control/content/{kind}/check")
async def check(
    kind: Kind, body: Check, _: Annotated[Principal, allow("content.read")]
) -> dict:
    """Проверка формы и синтаксиса без записи и без исполнения кода."""
    try:
        core.clean(kind, body.doc)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)[:600]}
    return {"ok": True, "error": None}


@router.post("/control/content/{kind}/{key}")
async def save(
    kind: Kind,
    key: str,
    body: Save,
    db: DB,
    principal: Annotated[Principal, allow("content.read")],
) -> dict:
    """Черновик, публикация, снятие или архив с аудитом в той же транзакции."""
    ident = body.doc.get("id") if key == "new" else key
    if not isinstance(ident, str) or ident == "new":
        raise HTTPException(422, "Укажите стабильный ID")
    live = await core.live(db, kind, ident)
    if key == "new" and (live or await db.get(EditorialRecord, (kind, ident))):
        raise HTTPException(409, "Такой ID уже существует")
    needs = required(kind, body.action, live, body.doc)
    if not principal.can(*needs):
        missing = ", ".join(sorted(p for p in needs if not principal.can(p)))
        raise HTTPException(403, f"Недостаточно прав: {missing}")
    try:
        await core.save(
            db, actor(principal), kind, ident, body.doc, body.action, body.revision
        )
        if body.action != "draft":
            await core.validate_publication(db)
    except (ValueError, DataError, IntegrityError) as exc:
        await db.rollback()
        message = (
            str(exc) if isinstance(exc, ValueError) else "Конфликт ID или привязки"
        )
        raise HTTPException(409, message[:600]) from exc
    changed = sorted(
        k for k in body.doc if live is None or body.doc.get(k) != live.get(k)
    )
    record(
        db,
        principal.telegram_id,
        principal.role,
        f"content.{body.action}",
        f"content/{kind}/{ident}",
        before={"existed": live is not None},
        after={"fields": changed[:40]},
    )
    await db.commit()
    return {"key": ident, "revision": await core.revision(db, kind, ident)}


@router.get("/control/content/{kind}/{key}/history")
async def history(
    kind: Kind,
    key: str,
    db: DB,
    _: Annotated[Principal, allow("content.history.read")],
) -> list[dict]:
    """Журнал Mini App и панели этапа 6 по одной карточке."""
    mine = await db.scalars(
        select(AuditRecord)
        .where(AuditRecord.target == f"content/{kind}/{key}")
        .order_by(AuditRecord.id.desc())
        .limit(50)
    )
    panel = await db.scalars(
        select(Audit)
        .where(or_(Audit.entity == f"{kind}/{key}"))
        .order_by(Audit.id.desc())
        .limit(50)
    )
    items = [
        {
            "at": a.at,
            "who": f"ID {a.actor}",
            "action": a.action,
            "detail": ", ".join((a.after or {}).get("fields", [])),
        }
        for a in mine
    ] + [
        {"at": a.at, "who": a.actor, "action": a.action, "detail": a.summary}
        for a in panel
    ]
    return sorted(items, key=lambda i: i["at"], reverse=True)[:60]


@router.get("/control/content-export")
async def export(
    db: DB,
    principal: Annotated[Principal, allow("content.export")],
    subject: Annotated[str, Query(max_length=96)] = "",
    chapter: Annotated[str, Query(max_length=96)] = "",
) -> dict:
    """Согласованный снимок курса без личных данных."""
    await core.lock(db)
    bundle = await transfer.export(db, subject, chapter)
    record(
        db,
        principal.telegram_id,
        principal.role,
        "content.export",
        f"content/{subject or '*'}/{chapter or '*'}",
    )
    await db.commit()
    return bundle


@router.post("/control/content/import")
async def import_bundle(
    body: Import,
    db: DB,
    principal: Annotated[Principal, allow("content.import")],
) -> dict:
    """Пробный прогон всегда; запись — только с квитанцией того же плана."""
    try:
        result = await transfer.apply_bundle(
            db,
            actor(principal),
            body.bundle,
            body.subject,
            body.chapter,
            body.apply,
            body.receipt,
        )
    except (ValueError, DataError, IntegrityError) as exc:
        await db.rollback()
        message = (
            str(exc) if isinstance(exc, ValueError) else "Конфликт ID или привязки"
        )
        raise HTTPException(409, message[:600]) from exc
    if body.apply:
        record(
            db,
            principal.telegram_id,
            principal.role,
            "content.import",
            f"content/{body.subject or '*'}/{body.chapter or '*'}",
        )
        await db.commit()
    else:
        await db.rollback()
    return result
