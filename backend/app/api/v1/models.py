from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.models.model_registry import TranslationModel
from app.models.user import User
from app.repositories.model_repo import TranslationModelRepository
from app.schemas.model_registry import (
    ModelCreate,
    ModelKind,
    ModelRead,
    ModelRollbackRequest,
    ModelStatus,
    ModelTrainRequest,
    ModelTrainResponse,
    ModelUpdate,
    OfflinePredictRequest,
    OfflinePredictResponse,
)
from app.services.model_service import ModelService

router = APIRouter(prefix="/models", tags=["Translation Models (MF-3, MF-4, MF-8)"])


@router.get(
    "/active",
    response_model=ModelRead,
    summary="Fetch the currently active released model manifest (for Lab 4 edge runtime sync)",
)
async def get_active_model(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TranslationModel:
    active = await TranslationModelRepository(db).get_active()
    if active is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active released translation model is currently configured.",
        )
    return active


@router.post(
    "/train",
    response_model=ModelTrainResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Train candidate ML model over valid training sessions with k-fold CV (MF-8)",
)
async def train_candidate_model(
    payload: ModelTrainRequest,
    current_user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ModelTrainResponse:
    service = ModelService(db)
    response = await service.trigger_training(payload, created_by=current_user.id)
    await db.commit()
    return response


@router.post(
    "/rollback",
    response_model=ModelRead,
    summary="Roll back active edge translator to a previous released model or numerical baseline",
)
async def rollback_active_model(
    payload: ModelRollbackRequest,
    current_user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TranslationModel:
    service = ModelService(db)
    activated = await service.rollback_active_model(
        target_model_id=payload.target_model_id,
        actor_id=current_user.id,
    )
    await db.commit()
    return activated


@router.get(
    "",
    response_model=list[ModelRead],
    summary="List all registered translation models (numerical baseline and learned versions)",
)
async def list_models(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    model_status: ModelStatus | None = Query(default=None, alias="status"),
    model_kind: ModelKind | None = None,
    is_active: bool | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[TranslationModel]:
    return await TranslationModelRepository(db).list_models(
        status=model_status,
        model_kind=model_kind,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=ModelRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a numerical baseline or learned translation model version",
)
async def create_model(
    payload: ModelCreate,
    current_user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TranslationModel:
    service = ModelService(db)
    created = await service.create_model(payload, created_by=current_user.id)
    await db.commit()
    return created


@router.get(
    "/{model_id}",
    response_model=ModelRead,
    summary="Get a translation model version by ID",
)
async def get_model(
    model_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TranslationModel:
    model = await TranslationModelRepository(db).get_by_id(model_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Translation model not found.",
        )
    return model


@router.patch(
    "/{model_id}",
    response_model=ModelRead,
    summary="Update model lifecycle status or promote a released model to active (BR-I-02)",
)
async def update_model(
    model_id: UUID,
    payload: ModelUpdate,
    current_user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TranslationModel:
    repo = TranslationModelRepository(db)
    model = await repo.get_by_id(model_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Translation model not found.",
        )
    service = ModelService(db)
    updated = await service.update_model(model, payload, actor_id=current_user.id)
    await db.commit()
    return updated


@router.get(
    "/{model_id}/artifact",
    summary="Download SHA-256 verified model weights artifact for Lab 4 edge sync",
)
async def download_model_artifact(
    model_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    model = await TranslationModelRepository(db).get_by_id(model_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Translation model not found.",
        )
    raw_bytes, filename, sha256_hex = ModelService(db).get_verified_artifact_bytes(model)
    return Response(
        content=raw_bytes,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Artifact-SHA256": sha256_hex,
        },
    )


@router.post(
    "/{model_id}/predict-offline",
    response_model=OfflinePredictResponse,
    summary="Run read-only offline comparison of model vs. numerical baseline (BR-C-01)",
)
async def predict_offline(
    model_id: UUID,
    payload: OfflinePredictRequest,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> OfflinePredictResponse:
    model = await TranslationModelRepository(db).get_by_id(model_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Translation model not found.",
        )
    return await ModelService(db).predict_offline(model, payload)


@router.delete(
    "/{model_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an unreferenced translation model version",
)
async def delete_model(
    model_id: UUID,
    _user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    repo = TranslationModelRepository(db)
    model = await repo.get_by_id(model_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Translation model not found.",
        )
    await repo.delete(model)
    await db.commit()
