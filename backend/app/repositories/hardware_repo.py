from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.hardware import DofChannel, GloveDevice, HandDevice
from app.repositories.base import BaseRepository


class GloveRepository(BaseRepository[GloveDevice]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, GloveDevice)

    async def get_by_code(self, device_code: str) -> GloveDevice | None:
        result = await self.db.execute(
            select(GloveDevice).where(GloveDevice.device_code == device_code)
        )
        return result.scalar_one_or_none()

    async def list_all(self, *, limit: int = 100, offset: int = 0) -> list[GloveDevice]:
        stmt = (
            select(GloveDevice).order_by(GloveDevice.created_at.desc()).limit(limit).offset(offset)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())


class HandRepository(BaseRepository[HandDevice]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, HandDevice)

    async def get_by_code(self, device_code: str) -> HandDevice | None:
        result = await self.db.execute(
            select(HandDevice).where(HandDevice.device_code == device_code)
        )
        return result.scalar_one_or_none()

    async def list_all(self, *, limit: int = 100, offset: int = 0) -> list[HandDevice]:
        stmt = select(HandDevice).order_by(HandDevice.created_at.desc()).limit(limit).offset(offset)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())


class DofChannelRepository(BaseRepository[DofChannel]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, DofChannel)

    async def list_all(
        self,
        *,
        active_only: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[DofChannel]:
        stmt = select(DofChannel)
        if active_only:
            stmt = stmt.where(DofChannel.is_active.is_(True))
        stmt = stmt.order_by(DofChannel.id).limit(limit).offset(offset)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())
