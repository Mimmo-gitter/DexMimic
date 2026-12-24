from typing import Annotated, Any

from fastapi import Depends, FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import get_db

DESCRIPTION = """
Server-side RESTful Web API for **DexMimic** (*Glove-Controlled Training Robotic Hand*, VNS v1.1).

### Architectural Safety Boundary (`BR-C-01`)
Live 6-DoF glove-to-hand teleoperation, edge translation inference, and servo angle/speed/current
safety limits run strictly **locally and offline** on ESP32-C3 / ESP32-S3 hardware. This REST API
exposes **zero** live motor control endpoints; it serves asynchronous archival, longitudinal
calibration comparison (`MF-2`), replay-error analytics (`BR-COMP-01`, `MF-9`), model versioning
and release gating (`BR-I-02`, `MF-8`), and optional read-only episode summaries (`MF-10`).

### Stakeholder Roles (JWT Bearer RBAC)
- `operator` — Calibrates gloves, uploads sessions, flags failed demonstrations (`BR-I-01`).
- `researcher` — Audits replay errors, curates data, manages models, evaluations, and summaries.
- `maintainer` — Registers ESP32-C3 gloves, ESP32-S3 hands, DoF channels, and manages users.
"""

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=DESCRIPTION.strip(),
    contact={"name": "Dmytro Hontarenko (NURE, PZPI-24-2)"},
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

cors_origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Artifact-SHA256", "X-Firmware-SHA256", "Content-Disposition"],
)


@app.exception_handler(IntegrityError)
async def handle_integrity_error(_request: Request, exc: IntegrityError) -> JSONResponse:
    orig = str(exc.orig) if exc.orig else str(exc)
    if "CheckViolationError" in orig or "violates check constraint" in orig:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": f"Database check constraint violated: {orig}"},
        )
    if "ForeignKeyViolationError" in orig or "violates foreign key constraint" in orig:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": f"Foreign key constraint violation: {orig}"},
        )
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={"detail": f"Database integrity conflict: {orig}"},
    )


@app.get("/health", tags=["System"], summary="Health probe for API, PostgreSQL, and TimescaleDB")
async def health_check(db: Annotated[AsyncSession, Depends(get_db)]) -> dict[str, Any]:
    await db.execute(text("SELECT 1"))
    ts_result = await db.execute(
        text("SELECT extversion FROM pg_extension WHERE extname = 'timescaledb'")
    )
    timescaledb_version = ts_result.scalar_one_or_none()
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "database": "connected",
        "timescaledb_version": timescaledb_version,
        "offline_control_boundary": "BR-C-01 enforced (no live servo control endpoints)",
    }


app.include_router(api_router)
