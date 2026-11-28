from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.calibration import CalibrationChannelParam, CalibrationProfile
from app.models.user import User
from app.repositories.calibration_repo import CalibrationRepository
from app.repositories.hardware_repo import GloveRepository
from app.schemas.calibration import (
    CalibrationCompareResponse,
    CalibrationCreate,
    CalibrationRead,
    CalibrationUpdate,
)
from app.services.calibration_service import (
    compare_calibration_profiles,
    enrich_calibration_profile,
)

router = APIRouter(prefix="/calibrations", tags=["Calibrations (MF-2)"])


@router.get(
    "/compare",
    response_model=CalibrationCompareResponse,
    summary="Compare two calibration profiles to measure longitudinal sensor drift (MF-2)",
)
async def compare_calibrations(
    base_id: UUID,
    target_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CalibrationCompareResponse:
    repo = CalibrationRepository(db)
    base = await repo.get_by_id(base_id)
    target = await repo.get_by_id(target_id)
    if base is None or target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or both calibration profiles were not found.",
        )
    if base.glove_id != target.glove_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Calibration comparison requires both profiles to belong to the same glove.",
        )
    return compare_calibration_profiles(base, target)


@router.get(
    "",
    response_model=list[CalibrationRead],
    summary="List calibration profiles with optional operator and glove filters",
)
async def list_calibrations(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    operator_id: UUID | None = None,
    glove_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[CalibrationRead]:
    profiles = await CalibrationRepository(db).list_profiles(
        operator_id=operator_id,
        glove_id=glove_id,
        limit=limit,
        offset=offset,
    )
    return [enrich_calibration_profile(p) for p in profiles]


@router.post(
    "",
    response_model=CalibrationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new versioned glove calibration profile",
)
async def create_calibration(
    payload: CalibrationCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CalibrationRead:
    if await GloveRepository(db).get_by_id(payload.glove_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Glove device not found.")

    repo = CalibrationRepository(db)
    next_version = await repo.get_next_version(
        operator_id=current_user.id,
        glove_id=payload.glove_id,
    )
    profile = CalibrationProfile(
        operator_id=current_user.id,
        glove_id=payload.glove_id,
        profile_name=payload.profile_name,
        calibration_version=next_version,
        notes=payload.notes,
        channel_params=[
            CalibrationChannelParam(
                channel_id=ch.channel_id,
                flat_adc_raw=ch.flat_adc_raw,
                bent_adc_raw=ch.bent_adc_raw,
                min_angle_deg=ch.min_angle_deg,
                max_angle_deg=ch.max_angle_deg,
                smoothing_alpha=ch.smoothing_alpha,
            )
            for ch in payload.channels
        ],
    )
    created = await repo.add(profile)
    await db.commit()
    loaded = await repo.get_by_id(created.id)
    assert loaded is not None
    return enrich_calibration_profile(loaded)


@router.get(
    "/{calibration_id}",
    response_model=CalibrationRead,
    summary="Get a calibration profile with computed voltages and resistances",
)
async def get_calibration(
    calibration_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CalibrationRead:
    profile = await CalibrationRepository(db).get_by_id(calibration_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Calibration profile not found.",
        )
    return enrich_calibration_profile(profile)


@router.patch(
    "/{calibration_id}",
    response_model=CalibrationRead,
    summary="Update calibration metadata or per-channel calibration points",
)
async def update_calibration(
    calibration_id: UUID,
    payload: CalibrationUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CalibrationRead:
    repo = CalibrationRepository(db)
    profile = await repo.get_by_id(calibration_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Calibration profile not found.",
        )
    if current_user.role.name != "maintainer" and profile.operator_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the calibration owner or a maintainer may modify this profile.",
        )

    if payload.profile_name is not None:
        profile.profile_name = payload.profile_name
    if payload.notes is not None:
        profile.notes = payload.notes
    if payload.channels is not None:
        profile.channel_params.clear()
        await db.flush()
        for ch in payload.channels:
            profile.channel_params.append(
                CalibrationChannelParam(
                    channel_id=ch.channel_id,
                    flat_adc_raw=ch.flat_adc_raw,
                    bent_adc_raw=ch.bent_adc_raw,
                    min_angle_deg=ch.min_angle_deg,
                    max_angle_deg=ch.max_angle_deg,
                    smoothing_alpha=ch.smoothing_alpha,
                )
            )

    await db.commit()
    refreshed = await repo.get_by_id(calibration_id)
    assert refreshed is not None
    return enrich_calibration_profile(refreshed)


@router.delete(
    "/{calibration_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an unreferenced calibration profile",
)
async def delete_calibration(
    calibration_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    repo = CalibrationRepository(db)
    profile = await repo.get_by_id(calibration_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Calibration profile not found.",
        )
    if current_user.role.name != "maintainer" and profile.operator_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the calibration owner or a maintainer may delete this profile.",
        )
    await repo.delete(profile)
    await db.commit()
