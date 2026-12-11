"""Сборка маршрутов первой версии API."""

from fastapi import APIRouter, Depends

from interview_app.api.routes.analytics import router as analytics_router
from interview_app.api.routes.bot import router as bot_router
from interview_app.api.routes.catalog import router as catalog_router
from interview_app.api.routes.control import router as control_router
from interview_app.api.routes.gate import catalog_gate, learner
from interview_app.api.routes.identity import router as identity_router
from interview_app.api.routes.learning import router as learning_router
from interview_app.api.routes.mistakes import router as mistakes_router
from interview_app.api.routes.quiz import router as quiz_router

api_router = APIRouter()
api_router.include_router(catalog_router, dependencies=[Depends(catalog_gate)])
api_router.include_router(identity_router)
api_router.include_router(learning_router, dependencies=[Depends(learner)])
api_router.include_router(quiz_router, dependencies=[Depends(learner)])
api_router.include_router(analytics_router, dependencies=[Depends(learner)])
api_router.include_router(mistakes_router, dependencies=[Depends(learner)])
api_router.include_router(bot_router)
api_router.include_router(control_router)
