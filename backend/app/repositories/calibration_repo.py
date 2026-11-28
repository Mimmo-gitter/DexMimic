from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.calibration import CalibrationChannelParam, CalibrationProfile
from app.repositories.base import BaseRepository


class CalibrationRepository(BaseRepository[CalibrationProfile]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, CalibrationProfile)

    async def get_by_id(self, entity_id: UUID | int) -> CalibrationProfile | None:
        stmt = (
            select(CalibrationProfile)
            .options(
                selectinload(CalibrationProfile.glove),
                selectinload(CalibrationProfile.channel_params).selectinload(
                    CalibrationChannelParam.channel
                ),
            )
            .where(CalibrationProfile.id == entity_id)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def list_profiles(
        self,
        *,
        operator_id: UUID | None = None,
        glove_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[CalibrationProfile]:
        stmt = select(CalibrationProfile).options(
            selectinload(CalibrationProfile.glove),
            selectinload(CalibrationProfile.channel_params).selectinload(
                CalibrationChannelParam.channel
            ),
        )
        if operator_id is not None:
            stmt = stmt.where(CalibrationProfile.operator_id == operator_id)
        if glove_id is not None:
            stmt = stmt.where(CalibrationProfile.glove_id == glove_id)
        stmt = stmt.order_by(CalibrationProfile.calibrated_at.desc()).limit(limit).offset(offset)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_next_version(self, *, operator_id: UUID, glove_id: UUID) -> int:
        stmt = select(func.coalesce(func.max(CalibrationProfile.calibration_version), 0) + 1).where(
            CalibrationProfile.operator_id == operator_id,
            CalibrationProfile.glove_id == glove_id,
        )
        result = await self.db.execute(stmt)
        return int(result.scalar_one())
