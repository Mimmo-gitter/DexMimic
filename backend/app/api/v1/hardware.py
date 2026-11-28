from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.models.hardware import DofChannel, GloveDevice, HandDevice
from app.models.user import User
from app.repositories.hardware_repo import DofChannelRepository, GloveRepository, HandRepository
from app.schemas.hardware import (
    DofChannelRead,
    DofChannelUpdate,
    GloveCreate,
    GloveRead,
    GloveUpdate,
    HandCreate,
    HandRead,
    HandUpdate,
)

router = APIRouter(tags=["Hardware Registry & DoF Channels"])


# --- Sensor Glove Devices (Seeed XIAO ESP32C3 + dual ADS1115) ---


@router.get("/gloves", response_model=list[GloveRead], summary="List registered sensor gloves")
async def list_gloves(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[GloveDevice]:
    return await GloveRepository(db).list_all(limit=limit, offset=offset)


@router.post(
    "/gloves",
    response_model=GloveRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new wearable sensor glove (maintainer only)",
)
async def create_glove(
    payload: GloveCreate,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GloveDevice:
    repo = GloveRepository(db)
    glove = GloveDevice(**payload.model_dump(), registered_by=maintainer.id)
    created = await repo.add(glove)
    await db.commit()
    return created


@router.get("/gloves/{glove_id}", response_model=GloveRead, summary="Get a sensor glove by ID")
async def get_glove(
    glove_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GloveDevice:
    glove = await GloveRepository(db).get_by_id(glove_id)
    if glove is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Glove device not found.")
    return glove


@router.patch(
    "/gloves/{glove_id}",
    response_model=GloveRead,
    summary="Update sensor glove electrical/firmware specs (maintainer only)",
)
async def update_glove(
    glove_id: UUID,
    payload: GloveUpdate,
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GloveDevice:
    repo = GloveRepository(db)
    glove = await repo.get_by_id(glove_id)
    if glove is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Glove device not found.")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(glove, field, value)
    await db.commit()
    await db.refresh(glove)
    return glove


@router.delete(
    "/gloves/{glove_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a registered sensor glove (maintainer only)",
)
async def delete_glove(
    glove_id: UUID,
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    repo = GloveRepository(db)
    glove = await repo.get_by_id(glove_id)
    if glove is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Glove device not found.")
    await repo.delete(glove)
    await db.commit()


# --- Robotic Hand Devices (Waveshare ESP32-S3 + 6 smart servos) ---


@router.get("/hands", response_model=list[HandRead], summary="List registered robotic hands")
async def list_hands(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[HandDevice]:
    return await HandRepository(db).list_all(limit=limit, offset=offset)


@router.post(
    "/hands",
    response_model=HandRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new robotic hand controller (maintainer only)",
)
async def create_hand(
    payload: HandCreate,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> HandDevice:
    repo = HandRepository(db)
    hand = HandDevice(**payload.model_dump(), registered_by=maintainer.id)
    created = await repo.add(hand)
    await db.commit()
    return created


@router.get("/hands/{hand_id}", response_model=HandRead, summary="Get a robotic hand by ID")
async def get_hand(
    hand_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> HandDevice:
    hand = await HandRepository(db).get_by_id(hand_id)
    if hand is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hand device not found.")
    return hand


@router.patch(
    "/hands/{hand_id}",
    response_model=HandRead,
    summary="Update robotic hand metadata & safety limit mirror (maintainer only)",
)
async def update_hand(
    hand_id: UUID,
    payload: HandUpdate,
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> HandDevice:
    repo = HandRepository(db)
    hand = await repo.get_by_id(hand_id)
    if hand is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hand device not found.")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(hand, field, value)
    await db.commit()
    await db.refresh(hand)
    return hand


@router.delete(
    "/hands/{hand_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a registered robotic hand (maintainer only)",
)
async def delete_hand(
    hand_id: UUID,
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    repo = HandRepository(db)
    hand = await repo.get_by_id(hand_id)
    if hand is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hand device not found.")
    await repo.delete(hand)
    await db.commit()


# --- DoF Channels (6 active + 2 spare ADS1115 channels) ---


@router.get(
    "/dof-channels",
    response_model=list[DofChannelRead],
    summary="List DoF-to-ADS1115 hardware channel assignments",
)
async def list_dof_channels(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    active_only: bool = Query(default=False),
) -> list[DofChannel]:
    return await DofChannelRepository(db).list_all(active_only=active_only)


@router.get(
    "/dof-channels/{channel_id}",
    response_model=DofChannelRead,
    summary="Get a single DoF channel definition",
)
async def get_dof_channel(
    channel_id: int,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DofChannel:
    channel = await DofChannelRepository(db).get_by_id(channel_id)
    if channel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="DoF channel not found.")
    return channel


@router.patch(
    "/dof-channels/{channel_id}",
    response_model=DofChannelRead,
    summary="Update DoF channel label or toggle spare channel active status (maintainer only)",
)
async def update_dof_channel(
    channel_id: int,
    payload: DofChannelUpdate,
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DofChannel:
    repo = DofChannelRepository(db)
    channel = await repo.get_by_id(channel_id)
    if channel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="DoF channel not found.")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(channel, field, value)
    await db.commit()
    await db.refresh(channel)
    return channel
