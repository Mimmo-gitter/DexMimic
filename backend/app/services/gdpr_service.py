"""GDPR compliance service: Art. 7 consent, Art. 15/20 data export, Art. 17 anonymization."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_password
from app.models.admin import AuditLog, GdprRequest
from app.models.calibration import CalibrationProfile
from app.models.session import DemonstrationSession, EpisodeSummary
from app.models.user import User
from app.repositories.admin_repo import GdprRequestRepository
from app.repositories.user_repo import UserRepository
from app.schemas.admin import GdprAnonymizeResponse


class GdprService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.user_repo = UserRepository(db)
        self.gdpr_repo = GdprRequestRepository(db)

    async def record_consent(
        self,
        *,
        user: User,
        granted: bool,
        policy_version: str | None,
        actor_id: UUID,
    ) -> GdprRequest:
        ver = policy_version or settings.gdpr_policy_version
        now = datetime.now(UTC)
        if granted:
            user.gdpr_consent_at = now
            user.gdpr_consent_version = ver
            req_type = "consent_grant"
            details = f"GDPR Art. 7 consent granted for policy v{ver}."
        else:
            user.gdpr_consent_at = None
            user.gdpr_consent_version = None
            req_type = "consent_withdraw"
            details = f"GDPR Art. 7 consent withdrawn (policy v{ver})."

        req = GdprRequest(
            user_id=user.id,
            request_type=req_type,
            status="completed",
            policy_version=ver,
            details=details,
            requested_by=actor_id,
        )
        created = await self.gdpr_repo.add(req)
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                action=f"gdpr.{req_type}",
                resource_type="user",
                resource_id=str(user.id),
                status="success",
                details=details,
            )
        )
        await self.db.flush()
        return created

    async def export_personal_data(
        self,
        *,
        target_user_id: UUID,
        actor_id: UUID,
    ) -> dict[str, Any]:
        user = await self.user_repo.get_by_id(target_user_id)
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

        calibrations = (
            (
                await self.db.execute(
                    select(CalibrationProfile).where(CalibrationProfile.operator_id == user.id)
                )
            )
            .scalars()
            .all()
        )
        sessions = (
            (
                await self.db.execute(
                    select(DemonstrationSession).where(DemonstrationSession.operator_id == user.id)
                )
            )
            .scalars()
            .all()
        )
        summaries = (
            (
                await self.db.execute(
                    select(EpisodeSummary).where(EpisodeSummary.generated_by == user.id)
                )
            )
            .scalars()
            .all()
        )
        gdpr_history = await self.gdpr_repo.list_by_user(user.id)

        req = GdprRequest(
            user_id=user.id,
            request_type="data_export",
            status="completed",
            policy_version=settings.gdpr_policy_version,
            details="GDPR Art. 15/20 subject access & data portability export generated.",
            requested_by=actor_id,
        )
        await self.gdpr_repo.add(req)
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                action="gdpr.data_export",
                resource_type="user",
                resource_id=str(user.id),
                status="success",
                details="Compiled personal data portability bundle.",
            )
        )
        await self.db.flush()

        return {
            "gdpr_article": "Art. 15 & Art. 20 (Right of Access & Data Portability)",
            "exported_at": datetime.now(UTC).isoformat(),
            "subject": {
                "id": str(user.id),
                "email": user.email,
                "full_name": user.full_name,
                "role": user.role.name,
                "is_active": user.is_active,
                "preferred_locale": user.preferred_locale,
                "preferred_timezone": user.preferred_timezone,
                "preferred_unit_system": user.preferred_unit_system,
                "gdpr_consent_at": user.gdpr_consent_at.isoformat()
                if user.gdpr_consent_at
                else None,
                "gdpr_consent_version": user.gdpr_consent_version,
                "anonymized_at": user.anonymized_at.isoformat() if user.anonymized_at else None,
                "created_at": user.created_at.isoformat(),
            },
            "calibration_profiles": [
                {
                    "id": str(c.id),
                    "profile_name": c.profile_name,
                    "calibration_version": c.calibration_version,
                    "calibrated_at": c.calibrated_at.isoformat(),
                }
                for c in calibrations
            ],
            "demonstration_sessions": [
                {
                    "id": str(s.id),
                    "title": s.title,
                    "status": s.status,
                    "dataset_split": s.dataset_split,
                    "started_at": s.started_at.isoformat(),
                    "ended_at": s.ended_at.isoformat(),
                }
                for s in sessions
            ],
            "generated_episode_summaries": [
                {
                    "id": str(sm.id),
                    "session_id": str(sm.session_id),
                    "generated_at": sm.generated_at.isoformat(),
                }
                for sm in summaries
            ],
            "gdpr_request_history": [
                {
                    "id": str(g.id),
                    "request_type": g.request_type,
                    "status": g.status,
                    "created_at": g.created_at.isoformat(),
                }
                for g in gdpr_history
            ],
        }

    async def anonymize_user(
        self,
        *,
        target_user_id: UUID,
        actor_id: UUID,
    ) -> GdprAnonymizeResponse:
        user = await self.user_repo.get_by_id(target_user_id)
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
        if user.anonymized_at is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="User PII has already been anonymized.",
            )

        now = datetime.now(UTC)
        digest = hashlib.sha256(f"{user.id}:{secrets.token_hex(16)}".encode()).hexdigest()[:16]
        anonymized_email = f"erased-{digest}@anonymized.local"

        user.email = anonymized_email
        user.full_name = "Anonymized User"
        user.password_hash = hash_password(secrets.token_urlsafe(32))
        user.is_active = False
        user.gdpr_consent_at = None
        user.gdpr_consent_version = None
        user.anonymized_at = now

        # Scrub free-text operator notes while preserving non-PII sensor/servo telemetry
        calibrations = (
            (
                await self.db.execute(
                    select(CalibrationProfile).where(CalibrationProfile.operator_id == user.id)
                )
            )
            .scalars()
            .all()
        )
        for c in calibrations:
            c.notes = None

        sessions = (
            (
                await self.db.execute(
                    select(DemonstrationSession).where(DemonstrationSession.operator_id == user.id)
                )
            )
            .scalars()
            .all()
        )
        for s in sessions:
            s.notes = None

        await self.gdpr_repo.add(
            GdprRequest(
                user_id=user.id,
                request_type="erasure_anonymize",
                status="completed",
                policy_version=settings.gdpr_policy_version,
                details=(
                    "GDPR Art. 17 PII pseudonymization completed; "
                    "non-PII robotics telemetry retained."
                ),
                requested_by=actor_id,
            )
        )
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                action="gdpr.erasure_anonymize",
                resource_type="user",
                resource_id=str(user.id),
                status="success",
                details=f"anonymized_email={anonymized_email}",
            )
        )
        await self.db.flush()

        preserved_sessions = int(
            (
                await self.db.execute(
                    select(func.count(DemonstrationSession.id)).where(
                        DemonstrationSession.operator_id == user.id
                    )
                )
            ).scalar_one()
        )
        preserved_cals = int(
            (
                await self.db.execute(
                    select(func.count(CalibrationProfile.id)).where(
                        CalibrationProfile.operator_id == user.id
                    )
                )
            ).scalar_one()
        )
        return GdprAnonymizeResponse(
            user_id=user.id,
            anonymized_email=anonymized_email,
            anonymized_at=now,
            preserved_sessions_count=preserved_sessions,
            preserved_calibrations_count=preserved_cals,
            message="User PII erased via cryptographic pseudonymization (GDPR Art. 17).",
        )
