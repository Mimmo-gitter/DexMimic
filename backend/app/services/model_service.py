from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import numpy as np
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin import AuditLog
from app.models.hardware import DofChannel
from app.models.model_registry import ModelEvaluation, TranslationModel
from app.models.session import DemonstrationSession
from app.repositories.model_repo import ModelEvaluationRepository, TranslationModelRepository
from app.repositories.session_repo import SessionRepository
from app.schemas.model_registry import (
    AutomatedEvaluationResponse,
    ChannelComparisonMetric,
    EvaluationCreate,
    EvaluationRunRequest,
    ModelCreate,
    ModelTrainRequest,
    ModelTrainResponse,
    ModelUpdate,
    OfflinePredictRequest,
    OfflinePredictResponse,
    OfflinePredictResultFrame,
)
from app.services.adapters import ModelTrainerProtocol
from app.services.ml.baseline import NumericalBaselineTranslator
from app.services.ml.trainer import (
    TelemetryMLModelTrainer,
    load_and_verify_artifact,
    load_synchronized_6dof_frames,
    predict_with_artifact,
    resolve_artifact_path,
)


class ModelService:
    def __init__(
        self,
        db: AsyncSession,
        trainer: ModelTrainerProtocol | None = None,
        artifacts_dir: Path | None = None,
    ) -> None:
        self.db = db
        self.model_repo = TranslationModelRepository(db)
        self.eval_repo = ModelEvaluationRepository(db)
        self.session_repo = SessionRepository(db)
        self.artifacts_dir = artifacts_dir
        self.trainer: ModelTrainerProtocol = trainer or TelemetryMLModelTrainer(
            db, artifacts_dir=artifacts_dir
        )

    async def _log_audit(
        self,
        *,
        actor_id: UUID | None,
        action: str,
        resource_id: str | None,
        details: str,
    ) -> None:
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                action=action,
                resource_type="translation_model",
                resource_id=resource_id,
                status="success",
                details=details,
            )
        )
        await self.db.flush()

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

    async def update_model(
        self,
        model: TranslationModel,
        payload: ModelUpdate,
        *,
        actor_id: UUID | None = None,
    ) -> TranslationModel:
        updates = payload.model_dump(exclude_unset=True)
        target_status = updates.get("status", model.status)
        target_active = updates.get("is_active", model.is_active)

        if target_active and target_status != "released":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cannot set is_active=true unless model status is 'released' (BR-I-02).",
            )

        if (
            model.status == "rejected"
            and model.model_kind == "learned_model"
            and target_status == "released"
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cannot release a candidate model rejected by the BR-I-02 evaluation gate.",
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
        if actor_id is not None:
            await self._log_audit(
                actor_id=actor_id,
                action="model.update",
                resource_id=str(model.id),
                details=(
                    f"version={model.version_tag}, status={model.status}, active={model.is_active}"
                ),
            )
        return model

    async def trigger_training(
        self, payload: ModelTrainRequest, *, created_by: UUID
    ) -> ModelTrainResponse:
        if await self.model_repo.get_by_version_tag(payload.version_tag) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Translation model version_tag '{payload.version_tag}' already exists.",
            )

        train_ids = await self.session_repo.list_valid_training_session_ids()
        if not train_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "No valid demonstration sessions assigned to dataset_split='train' "
                    "are available for training (BR-I-01)."
                ),
            )

        try:
            artifact = await self.trainer.train_candidate(
                version_tag=payload.version_tag,
                train_session_ids=train_ids,
                architecture=payload.architecture,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        desc = payload.description or (
            f"Trained via {artifact.adapter_name} on {len(train_ids)} valid sessions"
            + (
                f" ({artifact.train_frame_count} frames, train MAE={artifact.train_mae_deg} deg, "
                f"lambda={artifact.best_lambda})."
                if artifact.train_frame_count is not None
                else "."
            )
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
            description=desc,
            created_by=created_by,
        )
        created = await self.model_repo.add(model)
        await self._log_audit(
            actor_id=created_by,
            action="model.train",
            resource_id=str(created.id),
            details=(
                f"version={created.version_tag}, arch={created.architecture}, "
                f"sessions={len(train_ids)}, frames={artifact.train_frame_count}, "
                f"lambda={artifact.best_lambda}"
            ),
        )
        return ModelTrainResponse(
            model=created,
            training_sessions_used=len(train_ids),
            adapter_name=artifact.adapter_name,
            train_frame_count=artifact.train_frame_count,
            train_mae_deg=artifact.train_mae_deg,
            train_rmse_deg=artifact.train_rmse_deg,
            train_r2=artifact.train_r2,
            best_lambda=artifact.best_lambda,
            cv_mae_deg=artifact.cv_mae_deg,
            inference_latency_ms=artifact.inference_latency_ms,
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

        if candidate.status == "candidate":
            candidate.status = "approved" if passed_gate else "rejected"
            await self.db.flush()

        await self._log_audit(
            actor_id=evaluated_by,
            action="model.evaluate",
            resource_id=str(candidate.id),
            details=(
                f"cand={payload.candidate_mean_error_deg}, "
                f"base={payload.baseline_mean_error_deg}, passed={passed_gate}"
            ),
        )
        return created

    async def run_automated_evaluation(
        self,
        payload: EvaluationRunRequest,
        *,
        evaluated_by: UUID,
    ) -> AutomatedEvaluationResponse:
        candidate = await self.model_repo.get_by_id(payload.candidate_model_id)
        if candidate is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Candidate translation model not found.",
            )

        if payload.baseline_model_id is not None:
            baseline = await self.model_repo.get_by_id(payload.baseline_model_id)
        else:
            stmt_base = (
                select(TranslationModel)
                .where(TranslationModel.model_kind == "numerical_baseline")
                .order_by(TranslationModel.created_at.desc())
                .limit(1)
            )
            baseline = (await self.db.execute(stmt_base)).scalar_one_or_none()

        if baseline is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Numerical baseline model not found.",
            )
        if candidate.id == baseline.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="candidate_model_id and baseline_model_id must be distinct.",
            )
        if not candidate.artifact_uri:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Candidate model has no artifact_uri for automated evaluation.",
            )

        try:
            artifact = load_and_verify_artifact(
                candidate.artifact_uri,
                candidate.artifact_sha256,
                artifacts_dir=self.artifacts_dir,
            )
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc

        held_out_stmt = select(DemonstrationSession.id).where(
            DemonstrationSession.status == "valid",
            DemonstrationSession.dataset_split == "held_out",
        )
        held_out_ids = list((await self.db.execute(held_out_stmt)).scalars().all())
        if not held_out_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No valid demonstration sessions assigned to dataset_split='held_out'.",
            )

        poses, y_true, session_groups = await load_synchronized_6dof_frames(self.db, held_out_ids)
        if len(poses) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Held-out sessions contain zero complete 6-DoF synchronized frames.",
            )

        y_cand = predict_with_artifact(artifact, poses, session_groups)
        y_base = NumericalBaselineTranslator().predict_angles(poses)

        cand_abs = np.abs(y_true - y_cand)
        base_abs = np.abs(y_true - y_base)

        cand_mean = float(np.mean(cand_abs))
        base_mean = float(np.mean(base_abs))
        cand_rmse = float(np.sqrt(np.mean((y_true - y_cand) ** 2)))
        base_rmse = float(np.sqrt(np.mean((y_true - y_base) ** 2)))
        cand_p95 = float(np.percentile(cand_abs, 95))
        base_p95 = float(np.percentile(base_abs, 95))

        frame_diff = np.mean(base_abs, axis=1) - np.mean(cand_abs, axis=1)
        std_diff = float(np.std(frame_diff, ddof=1)) if len(frame_diff) > 1 else 0.0
        t_stat = (
            float(np.mean(frame_diff) / (std_diff / np.sqrt(len(frame_diff))))
            if std_diff > 1e-9
            else 0.0
        )

        # Round to DB Numeric(6, 3) BEFORE computing passed_gate so br_i_02 check constraint matches
        cand_dec = Decimal(f"{cand_mean:.3f}")
        base_dec = Decimal(f"{base_mean:.3f}")
        passed_gate = cand_dec <= base_dec

        evaluation = ModelEvaluation(
            candidate_model_id=candidate.id,
            baseline_model_id=baseline.id,
            evaluated_by=evaluated_by,
            held_out_session_count=len(held_out_ids),
            candidate_mean_error_deg=cand_dec,
            baseline_mean_error_deg=base_dec,
            passed_gate=passed_gate,
            notes=payload.notes
            or (
                f"Automated held-out eval over {len(held_out_ids)} sessions "
                f"({len(poses)} frames): cand={cand_dec} deg vs base={base_dec} deg."
            ),
        )
        created = await self.eval_repo.add(evaluation)
        if candidate.status == "candidate":
            candidate.status = "approved" if passed_gate else "rejected"
            await self.db.flush()

        # Build per-channel metrics using dof_channels lookup
        ch_rows = (
            (
                await self.db.execute(
                    select(DofChannel)
                    .where(DofChannel.id.between(1, 6))
                    .order_by(DofChannel.id.asc())
                )
            )
            .scalars()
            .all()
        )
        ch_codes = {ch.id: ch.code for ch in ch_rows}

        per_channel: list[ChannelComparisonMetric] = []
        for idx in range(6):
            cid = idx + 1
            c_err = cand_abs[:, idx]
            b_err = base_abs[:, idx]
            per_channel.append(
                ChannelComparisonMetric(
                    channel_id=cid,
                    channel_code=ch_codes.get(cid, f"dof_{cid}"),
                    candidate_mae_deg=round(float(np.mean(c_err)), 4),
                    baseline_mae_deg=round(float(np.mean(b_err)), 4),
                    candidate_rmse_deg=round(float(np.sqrt(np.mean(c_err**2))), 4),
                    baseline_rmse_deg=round(float(np.sqrt(np.mean(b_err**2))), 4),
                    candidate_p95_deg=round(float(np.percentile(c_err, 95)), 4),
                    baseline_p95_deg=round(float(np.percentile(b_err, 95)), 4),
                )
            )

        await self._log_audit(
            actor_id=evaluated_by,
            action="model.evaluate_auto",
            resource_id=str(candidate.id),
            details=(
                f"held_out_sessions={len(held_out_ids)}, frames={len(poses)}, "
                f"cand_mae={cand_dec}, base_mae={base_dec}, passed={passed_gate}"
            ),
        )
        return AutomatedEvaluationResponse(
            evaluation=created,
            candidate_status=candidate.status,
            held_out_frame_count=int(len(poses)),
            candidate_rmse_deg=round(cand_rmse, 4),
            baseline_rmse_deg=round(base_rmse, 4),
            candidate_p95_deg=round(cand_p95, 4),
            baseline_p95_deg=round(base_p95, 4),
            improvement_deg=round(base_mean - cand_mean, 4),
            paired_t_stat=round(t_stat, 4),
            per_channel=per_channel,
        )

    async def rollback_active_model(
        self,
        *,
        target_model_id: UUID | None,
        actor_id: UUID,
    ) -> TranslationModel:
        current_active = await self.model_repo.get_active()
        target: TranslationModel | None = None

        if target_model_id is not None:
            target = await self.model_repo.get_by_id(target_model_id)
            if target is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Target rollback model not found.",
                )
            if target.status != "released":
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Rollback target must already have status 'released' (BR-I-02).",
                )
        else:
            stmt = select(TranslationModel).where(TranslationModel.status == "released")
            if current_active is not None:
                stmt = stmt.where(TranslationModel.id != current_active.id)
            stmt = stmt.order_by(
                (TranslationModel.model_kind == "learned_model").desc(),
                TranslationModel.released_at.desc(),
            ).limit(1)
            target = (await self.db.execute(stmt)).scalar_one_or_none()
            if target is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="No previous released or baseline model available for rollback.",
                )

        activated = await self.model_repo.activate_released(target)
        await self._log_audit(
            actor_id=actor_id,
            action="model.rollback",
            resource_id=str(activated.id),
            details=(
                f"rolled_back_from={current_active.version_tag if current_active else 'none'} "
                f"to={activated.version_tag}"
            ),
        )
        return activated

    async def predict_offline(
        self,
        model: TranslationModel,
        payload: OfflinePredictRequest,
    ) -> OfflinePredictResponse:
        poses = np.asarray([f.glove_calibrated_norm for f in payload.frames], dtype=np.float64)
        baseline_preds = NumericalBaselineTranslator().predict_angles(poses)

        if model.model_kind == "numerical_baseline" or not model.artifact_uri:
            cand_preds = baseline_preds
        else:
            try:
                artifact = load_and_verify_artifact(
                    model.artifact_uri,
                    model.artifact_sha256,
                    artifacts_dir=self.artifacts_dir,
                )
            except (FileNotFoundError, ValueError) as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=str(exc),
                ) from exc
            cand_preds = predict_with_artifact(artifact, poses)

        results: list[OfflinePredictResultFrame] = []
        for idx in range(len(poses)):
            c_list = [round(float(v), 2) for v in cand_preds[idx]]
            b_list = [round(float(v), 2) for v in baseline_preds[idx]]
            d_list = [round(c - b, 2) for c, b in zip(c_list, b_list, strict=True)]
            results.append(
                OfflinePredictResultFrame(
                    frame_index=idx,
                    candidate_angles_deg=c_list,
                    baseline_angles_deg=b_list,
                    delta_deg=d_list,
                )
            )
        return OfflinePredictResponse(
            model_id=model.id,
            version_tag=model.version_tag,
            predictions=results,
        )

    def get_verified_artifact_bytes(self, model: TranslationModel) -> tuple[bytes, str, str]:
        if not model.artifact_uri:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="This model has no downloadable external artifact (builtin baseline).",
            )
        try:
            load_and_verify_artifact(
                model.artifact_uri,
                model.artifact_sha256,
                artifacts_dir=self.artifacts_dir,
            )
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(exc),
            ) from exc
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc

        path = resolve_artifact_path(model.artifact_uri, self.artifacts_dir)
        raw = path.read_bytes()
        return raw, path.name, model.artifact_sha256 or ""
