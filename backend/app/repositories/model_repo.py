from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.model_registry import ModelEvaluation, TranslationModel
from app.repositories.base import BaseRepository


class TranslationModelRepository(BaseRepository[TranslationModel]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, TranslationModel)

    async def get_by_version_tag(self, version_tag: str) -> TranslationModel | None:
        result = await self.db.execute(
            select(TranslationModel).where(TranslationModel.version_tag == version_tag)
        )
        return result.scalar_one_or_none()

    async def get_active(self) -> TranslationModel | None:
        result = await self.db.execute(
            select(TranslationModel).where(TranslationModel.is_active.is_(True))
        )
        return result.scalar_one_or_none()

    async def list_models(
        self,
        *,
        status: str | None = None,
        model_kind: str | None = None,
        is_active: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[TranslationModel]:
        stmt = select(TranslationModel)
        if status is not None:
            stmt = stmt.where(TranslationModel.status == status)
        if model_kind is not None:
            stmt = stmt.where(TranslationModel.model_kind == model_kind)
        if is_active is not None:
            stmt = stmt.where(TranslationModel.is_active.is_(is_active))
        stmt = stmt.order_by(TranslationModel.created_at.desc()).limit(limit).offset(offset)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def deactivate_all_active(self, *, exclude_id: UUID | None = None) -> None:
        stmt = update(TranslationModel).where(TranslationModel.is_active.is_(True))
        if exclude_id is not None:
            stmt = stmt.where(TranslationModel.id != exclude_id)
        await self.db.execute(stmt.values(is_active=False))
        await self.db.flush()

    async def activate_released(self, model: TranslationModel) -> TranslationModel:
        await self.deactivate_all_active(exclude_id=model.id)
        model.status = "released"
        if model.released_at is None:
            model.released_at = datetime.now(UTC)
        model.is_active = True
        await self.db.flush()
        await self.db.refresh(model)
        return model


class ModelEvaluationRepository(BaseRepository[ModelEvaluation]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, ModelEvaluation)

    async def list_evaluations(
        self,
        *,
        candidate_model_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ModelEvaluation]:
        stmt = select(ModelEvaluation)
        if candidate_model_id is not None:
            stmt = stmt.where(ModelEvaluation.candidate_model_id == candidate_model_id)
        stmt = stmt.order_by(ModelEvaluation.evaluated_at.desc()).limit(limit).offset(offset)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())
