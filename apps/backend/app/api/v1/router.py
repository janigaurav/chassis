"""Combined API v1 router."""

from fastapi import APIRouter

from app.api.v1 import aliases, models, runtimes, settings, system

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(system.router)
api_v1_router.include_router(models.router)
api_v1_router.include_router(runtimes.router)
api_v1_router.include_router(aliases.router)
api_v1_router.include_router(settings.router)
