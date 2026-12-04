from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.i18n import UnitSystem, negotiate_locale
from app.models.user import User
from app.schemas.analytics import (
    GloveDriftTrendResponse,
    SessionKinematicsResponse,
    SessionTimeseriesResponse,
    SystemOverviewResponse,
)
from app.services.analytics_service import (
    compute_glove_drift_trend,
    compute_session_kinematics,
    compute_system_overview,
    get_downsampled_timeseries,
)

router = APIRouter(prefix="/analytics", tags=["Analytics & Diagnostics (MF-2, MF-9)"])


@router.get(
    "/overview",
    response_model=SystemOverviewResponse,
    summary="System-wide demonstration catalogue, safety event, and active model summary",
)
async def get_system_overview(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SystemOverviewResponse:
    return await compute_system_overview(db)


@router.get(
    "/gloves/{glove_id}/drift-trend",
    response_model=GloveDriftTrendResponse,
    summary="Compute OLS longitudinal flex-resistance drift trend & health verdict (MF-2)",
)
async def get_glove_drift_trend(
    glove_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    lang: str | None = Query(default=None),
    accept_language: Annotated[str | None, Header()] = None,
) -> GloveDriftTrendResponse:
    locale = negotiate_locale(
        lang_param=lang,
        accept_language=accept_language,
        user_preferred_locale=current_user.preferred_locale,
    )
    return await compute_glove_drift_trend(db, glove_id=glove_id, locale=locale)


@router.get(
    "/sessions/{session_id}/kinematics",
    response_model=SessionKinematicsResponse,
    summary="Compute per-DoF kinematics, correlation, phase lag, safety margins & quality score",
)
async def get_session_kinematics(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    units: UnitSystem | None = Query(default=None),
) -> SessionKinematicsResponse:
    unit_system: UnitSystem = units or (
        "imperial" if current_user.preferred_unit_system == "imperial" else "metric"
    )
    return await compute_session_kinematics(db, session_id=session_id, unit_system=unit_system)


@router.get(
    "/sessions/{session_id}/timeseries",
    response_model=SessionTimeseriesResponse,
    summary="Fetch TimescaleDB time_bucket downsampled trajectory for MF-9 dashboard graphs",
)
async def get_session_timeseries(
    session_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    bucket_ms: int = Query(default=200, ge=20, le=60000),
    channel_id: int | None = Query(default=None, ge=1, le=8),
) -> SessionTimeseriesResponse:
    return await get_downsampled_timeseries(
        db, session_id=session_id, bucket_ms=bucket_ms, channel_id=channel_id
    )
