from fastapi import APIRouter

from app.api.v1 import (
    admin,
    analytics,
    auth,
    calibrations,
    evaluations,
    firmware,
    gdpr,
    hardware,
    i18n,
    models,
    sessions,
    users,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(hardware.router)
api_router.include_router(calibrations.router)
api_router.include_router(sessions.router)
api_router.include_router(models.router)
api_router.include_router(evaluations.router)
api_router.include_router(firmware.router)
api_router.include_router(analytics.router)
api_router.include_router(i18n.router)
api_router.include_router(admin.router)
api_router.include_router(gdpr.router)
