"""Маршруты Gode Mode и делегированного администрирования."""

from fastapi import APIRouter

from interview_app.api.routes.control import (
    admins,
    analytics,
    broadcasts,
    content,
    dashboard,
    feedback,
    me,
    people,
    platform,
    public,
)

router = APIRouter(tags=["Управление"])
router.include_router(me.router)
router.include_router(admins.router)
router.include_router(public.router)
router.include_router(dashboard.router)
router.include_router(people.router)
router.include_router(content.router)
router.include_router(feedback.router)
router.include_router(analytics.router)
router.include_router(broadcasts.router)
router.include_router(platform.router)
