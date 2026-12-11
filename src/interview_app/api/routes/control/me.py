"""Роль текущего пользователя и каталог прав для редактора."""

from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel

from interview_app.api.routes.control.deps import Current, Owner
from interview_app.modules.control.permissions import GROUPS, PERMISSIONS, PRESETS

router = APIRouter()


class Access(BaseModel):
    """Только роль и права самого пользователя: без данных владельца."""

    role: Literal["owner", "admin", "user"]
    permissions: list[str]


@router.get("/control/me")
async def me(principal: Current, response: Response) -> Access:
    """Клиент перечитывает при фокусе и после 403, чтобы убрать вкладку."""
    response.headers["Cache-Control"] = "no-store"
    perms = sorted(PERMISSIONS) if principal.role == "owner" else principal.permissions
    return Access(role=principal.role, permissions=sorted(perms))


@router.get("/control/registry")
async def registry(_: Owner) -> dict:
    """Группы, права с зависимостями и встроенные наборы для редактора владельца."""
    return {
        "groups": [{"key": k, "title": v} for k, v in GROUPS.items()],
        "permissions": [
            {
                "key": p.key,
                "group": p.group,
                "title": p.title,
                "description": p.description,
                "requires": list(p.requires),
                "sensitive": p.sensitive,
            }
            for p in PERMISSIONS.values()
        ],
        "presets": [
            {"key": k, "name": name, "permissions": sorted(perms), "builtin": True}
            for k, (name, perms) in PRESETS.items()
        ],
    }
