from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.model_registry import ModelEvaluation, TranslationModel
from app.repositories.model_repo import ModelEvaluationRepository, TranslationModelRepository
from app.repositories.session_repo import SessionRepository
from app.schemas.model_registry import (
    EvaluationCreate,
    ModelCreate,
    ModelTrainRequest,
    ModelTrainResponse,
    ModelUpdate,
)
from app.services.adapters import ModelTrainerProtocol, default_model_trainer


class ModelService:
    def __init__(
        self,
        db: AsyncSession,
        trainer: ModelTrainerProtocol = default_model_trainer,
    ) -> None:
        self.db = db
        self.model_repo = TranslationModelRepository(db)
        self.eval_repo = ModelEvaluationRepository(db)
        self.session_repo = SessionRepository(db)
        self.trainer = trainer

    async def create_model(self, payload: ModelCreate, *, created_by: UUID) -> TranslationModel:
        if payload.is_active:
            await self.model_repo.deactivate_all_active()

        released_at = datetime.now(UTC) if payload.status == "released" else None
        model = TranslationModel(
            version_tag=payload.version_tag,
            model_kind=payload.model_kind,
            architecture=payload.architecture,
            input_dof_count=payload.input_dof_count,
            artifact_format=payload.artifact_format,
            artifact_uri=payload.artifact_uri,
            artifact_sha256=payload.artifact_sha256,
            latency_budget_ms=payload.latency_budget_ms,
            status=payload.status,
            is_active=payload.is_active,
            training_session_count=payload.training_session_count,
            description=payload.description,
            created_by=created_by,
            released_at=released_at,
        )
        return await self.model_repo.add(model)

    async def update_model(self, model: TranslationModel, payload: ModelUpdate) -> TranslationModel:
        updates = payload.model_dump(exclude_unset=True)
        target_status = updates.get("status", model.status)
        target_active = updates.get("is_active", model.is_active)

        if target_active and target_status != "released":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cannot set is_active=true unless model status is 'released' (BR-I-02).",
            )

        if target_active and not model.is_active:
            await self.model_repo.deactivate_all_active(exclude_id=model.id)

        for field, value in updates.items():
            setattr(model, field, value)

        if model.status == "released" and model.released_at is None:
            model.released_at = datetime.now(UTC)
        if model.status != "released":
            model.is_active = False

        await self.db.flush()
        await self.db.refresh(model)
        return model

    async def trigger_training(
        self, payload: ModelTrainRequest, *, created_by: UUID
    ) -> ModelTrainResponse:
        train_ids = await self.session_repo.list_valid_training_session_ids()
        if not train_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "No valid demonstration sessions assigned to dataset_split='train' "
                    "are available for training (BR-I-01)."
                ),
            )

        artifact = await self.trainer.train_candidate(
            version_tag=payload.version_tag,
            train_session_ids=train_ids,
            architecture=payload.architecture,
        )
        model = TranslationModel(
            version_tag=payload.version_tag,
            model_kind="learned_model",
            architecture=payload.architecture,
            input_dof_count=6,
            artifact_format=artifact.artifact_format,
            artifact_uri=artifact.artifact_uri,
            artifact_sha256=artifact.artifact_sha256,
            latency_budget_ms=payload.latency_budget_ms,
            status="candidate",
            is_active=False,
            training_session_count=len(train_ids),
            description=payload.description
            or f"Candidate trained via {artifact.adapter_name} on {len(train_ids)} valid sessions.",
            created_by=created_by,
        )
        created = await self.model_repo.add(model)
        return ModelTrainResponse(
            model=created,
            training_sessions_used=len(train_ids),
            adapter_name=artifact.adapter_name,
        )

    async def create_evaluation(
        self, payload: EvaluationCreate, *, evaluated_by: UUID
    ) -> ModelEvaluation:
        candidate = await self.model_repo.get_by_id(payload.candidate_model_id)
        baseline = await self.model_repo.get_by_id(payload.baseline_model_id)
        if candidate is None or baseline is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Candidate or baseline translation model not found.",
            )

        passed_gate = payload.candidate_mean_error_deg <= payload.baseline_mean_error_deg
        evaluation = ModelEvaluation(
            candidate_model_id=payload.candidate_model_id,
            baseline_model_id=payload.baseline_model_id,
            evaluated_by=evaluated_by,
            held_out_session_count=payload.held_out_session_count,
            candidate_mean_error_deg=payload.candidate_mean_error_deg,
            baseline_mean_error_deg=payload.baseline_mean_error_deg,
            passed_gate=passed_gate,
            notes=payload.notes,
        )
        created = await self.eval_repo.add(evaluation)

        # Apply BR-I-02 inference to candidate lifecycle if still awaiting gate decision
        if candidate.status == "candidate":
            candidate.status = "approved" if passed_gate else "rejected"
            await self.db.flush()

        return created
