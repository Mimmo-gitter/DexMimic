from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.models.model_registry import ModelEvaluation
from app.models.user import User
from app.repositories.model_repo import ModelEvaluationRepository
from app.schemas.model_registry import (
    AutomatedEvaluationResponse,
    EvaluationCreate,
    EvaluationRead,
    EvaluationRunRequest,
)
from app.services.model_service import ModelService

router = APIRouter(prefix="/evaluations", tags=["Model Evaluations & Release Gate (BR-I-02)"])


@router.get(
    "",
    response_model=list[EvaluationRead],
    summary="List held-out candidate vs. baseline evaluation records",
)
async def list_evaluations(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    candidate_model_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ModelEvaluation]:
    return await ModelEvaluationRepository(db).list_evaluations(
        candidate_model_id=candidate_model_id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/run",
    response_model=AutomatedEvaluationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Execute automated held-out evaluation against numerical baseline & apply BR-I-02",
)
async def run_automated_evaluation(
    payload: EvaluationRunRequest,
    current_user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutomatedEvaluationResponse:
    service = ModelService(db)
    result = await service.run_automated_evaluation(payload, evaluated_by=current_user.id)
    await db.commit()
    return result


@router.post(
    "",
    response_model=EvaluationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Record a held-out evaluation and apply the BR-I-02 release gate",
)
async def create_evaluation(
    payload: EvaluationCreate,
    current_user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ModelEvaluation:
    service = ModelService(db)
    created = await service.create_evaluation(payload, evaluated_by=current_user.id)
    await db.commit()
    return created


@router.get(
    "/{evaluation_id}",
    response_model=EvaluationRead,
    summary="Get a model evaluation record by ID",
)
async def get_evaluation(
    evaluation_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ModelEvaluation:
    evaluation = await ModelEvaluationRepository(db).get_by_id(evaluation_id)
    if evaluation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation not found.")
    return evaluation


@router.delete(
    "/{evaluation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a model evaluation record (researcher or maintainer)",
)
async def delete_evaluation(
    evaluation_id: UUID,
    _user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    repo = ModelEvaluationRepository(db)
    evaluation = await repo.get_by_id(evaluation_id)
    if evaluation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation not found.")
    await repo.delete(evaluation)
    await db.commit()
