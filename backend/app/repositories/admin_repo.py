from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin import (
    AuditLog,
    BackupRecord,
    GdprRequest,
    ManagedCertificate,
    SystemSetting,
)
from app.repositories.base import BaseRepository


class SystemSettingRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_all(self) -> list[SystemSetting]:
        result = await self.db.execute(select(SystemSetting).order_by(SystemSetting.key.asc()))
        return list(result.scalars().all())

    async def get_by_key(self, key: str) -> SystemSetting | None:
        return await self.db.get(SystemSetting, key)

    async def upsert(self, setting: SystemSetting) -> SystemSetting:
        self.db.add(setting)
        await self.db.flush()
        await self.db.refresh(setting)
        return setting


class AuditLogRepository(BaseRepository[AuditLog]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, AuditLog)

    async def list_logs(
        self,
        *,
        action: str | None = None,
        actor_id: UUID | None = None,
        resource_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditLog]:
        stmt = select(AuditLog)
        if action is not None:
            stmt = stmt.where(AuditLog.action == action)
        if actor_id is not None:
            stmt = stmt.where(AuditLog.actor_id == actor_id)
        if resource_type is not None:
            stmt = stmt.where(AuditLog.resource_type == resource_type)
        stmt = stmt.order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())


class BackupRecordRepository(BaseRepository[BackupRecord]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, BackupRecord)

    async def list_all(self, *, limit: int = 50, offset: int = 0) -> list[BackupRecord]:
        stmt = (
            select(BackupRecord)
            .order_by(BackupRecord.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())


class CertificateRepository(BaseRepository[ManagedCertificate]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, ManagedCertificate)

    async def list_all(
        self,
        *,
        cert_type: str | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ManagedCertificate]:
        stmt = select(ManagedCertificate)
        if cert_type is not None:
            stmt = stmt.where(ManagedCertificate.cert_type == cert_type)
        if status is not None:
            stmt = stmt.where(ManagedCertificate.status == status)
        stmt = stmt.order_by(ManagedCertificate.created_at.desc()).limit(limit).offset(offset)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_active_ca(self) -> ManagedCertificate | None:
        stmt = (
            select(ManagedCertificate)
            .where(
                ManagedCertificate.cert_type == "ca",
                ManagedCertificate.status == "active",
            )
            .order_by(ManagedCertificate.created_at.desc())
            .limit(1)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def list_revoked(self) -> list[ManagedCertificate]:
        stmt = (
            select(ManagedCertificate)
            .where(ManagedCertificate.status == "revoked")
            .order_by(ManagedCertificate.revoked_at.asc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())


class GdprRequestRepository(BaseRepository[GdprRequest]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, GdprRequest)

    async def list_by_user(self, user_id: UUID) -> list[GdprRequest]:
        stmt = (
            select(GdprRequest)
            .where(GdprRequest.user_id == user_id)
            .order_by(GdprRequest.created_at.desc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())
