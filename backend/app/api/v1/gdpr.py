from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.admin import GdprRequest
from app.models.user import User
from app.schemas.admin import GdprAnonymizeResponse, GdprConsentRequest, GdprRequestRead
from app.services.gdpr_service import GdprService

router = APIRouter(prefix="/gdpr", tags=["GDPR Data Protection & Privacy"])


@router.post(
    "/consent",
    response_model=GdprRequestRead,
    status_code=status.HTTP_201_CREATED,
    summary="Grant or withdraw GDPR Art. 7 personal data processing consent",
)
async def record_my_consent(
    payload: GdprConsentRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GdprRequest:
    req = await GdprService(db).record_consent(
        user=current_user,
        granted=payload.granted,
        policy_version=payload.policy_version,
        actor_id=current_user.id,
    )
    await db.commit()
    return req


@router.get(
    "/my-data",
    summary="Export authenticated user's personal data archive (GDPR Art. 15 & Art. 20)",
)
async def export_my_personal_data(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    bundle = await GdprService(db).export_personal_data(
        target_user_id=current_user.id,
        actor_id=current_user.id,
    )
    await db.commit()
    return bundle


@router.post(
    "/erase-me",
    response_model=GdprAnonymizeResponse,
    summary="Anonymize authenticated user's PII (GDPR Art. 17) while retaining robotics telemetry",
)
async def erase_my_personal_data(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GdprAnonymizeResponse:
    res = await GdprService(db).anonymize_user(
        target_user_id=current_user.id,
        actor_id=current_user.id,
    )
    await db.commit()
    return res
