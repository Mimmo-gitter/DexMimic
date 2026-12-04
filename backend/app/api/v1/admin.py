from pathlib import Path
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.core.i18n import UnitSystem, negotiate_locale
from app.models.admin import AuditLog, BackupRecord, ManagedCertificate, SystemSetting
from app.models.user import User
from app.repositories.admin_repo import (
    AuditLogRepository,
    BackupRecordRepository,
    CertificateRepository,
)
from app.schemas.admin import (
    AuditLogRead,
    BackupRecordRead,
    BackupRestoreRequest,
    BackupRestoreResponse,
    BackupVerifyResponse,
    CertificateIssueRequest,
    CertificateIssueResponse,
    CertificateRead,
    CertificateRevokeRequest,
    CertificateRotateRequest,
    CertificateVerifyResponse,
    ExportFormat,
    ExportScope,
    GdprAnonymizeResponse,
    ImportDataRequest,
    ImportDataResponse,
    SystemDiagnosticsResponse,
    SystemSettingRead,
    SystemSettingUpdate,
)
from app.services.admin_service import AdminService
from app.services.certificate_service import CertificateService
from app.services.gdpr_service import GdprService

router = APIRouter(prefix="/admin", tags=["System Administration, Backup, PKI & GDPR (Maintainer)"])


# --- Runtime System Settings ---


@router.get(
    "/settings",
    response_model=list[SystemSettingRead],
    summary="List dynamic runtime configuration settings (maintainer only)",
)
async def list_system_settings(
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[SystemSetting]:
    return await AdminService(db).list_settings()


@router.patch(
    "/settings/{key}",
    response_model=SystemSettingRead,
    summary="Update a typed runtime setting and record audit log (maintainer only)",
)
async def update_system_setting(
    key: str,
    payload: SystemSettingUpdate,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SystemSetting:
    updated = await AdminService(db).update_setting(
        key=key,
        value=payload.value,
        actor_id=maintainer.id,
    )
    await db.commit()
    return updated


# --- Audit Logs & Diagnostics ---


@router.get(
    "/audit-logs",
    response_model=list[AuditLogRead],
    summary="Browse immutable administrative and security audit trail (maintainer only)",
)
async def list_audit_logs(
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    action: str | None = None,
    actor_id: UUID | None = None,
    resource_type: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[AuditLog]:
    return await AuditLogRepository(db).list_logs(
        action=action,
        actor_id=actor_id,
        resource_type=resource_type,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/diagnostics",
    response_model=SystemDiagnosticsResponse,
    summary="Inspect PostgreSQL, TimescaleDB hypertable chunks, row counts, and storage stats",
)
async def get_system_diagnostics(
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SystemDiagnosticsResponse:
    return await AdminService(db).get_diagnostics()


# --- Compressed Backups, Verification & Restore ---


@router.post(
    "/backups",
    response_model=BackupRecordRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create compressed SHA-256 verified snapshot of system configuration and data",
)
async def create_backup(
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BackupRecord:
    record = await AdminService(db).create_backup(actor_id=maintainer.id)
    await db.commit()
    return record


@router.get(
    "/backups",
    response_model=list[BackupRecordRead],
    summary="List registered backup snapshots (maintainer only)",
)
async def list_backups(
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[BackupRecord]:
    return await BackupRecordRepository(db).list_all(limit=limit, offset=offset)


@router.get(
    "/backups/{backup_id}/download",
    summary="Download compressed .json.gz backup snapshot (maintainer only)",
)
async def download_backup(
    backup_id: UUID,
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    record = await BackupRecordRepository(db).get_by_id(backup_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Backup record not found."
        )
    path = Path(record.file_path)
    if not path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Backup archive file missing on disk."
        )
    return Response(
        content=path.read_bytes(),
        media_type="application/gzip",
        headers={
            "Content-Disposition": f'attachment; filename="{record.filename}"',
            "X-Backup-SHA256": record.sha256_checksum,
        },
    )


@router.post(
    "/backups/{backup_id}/verify",
    response_model=BackupVerifyResponse,
    summary="Verify backup archive integrity against stored SHA-256 checksum",
)
async def verify_backup(
    backup_id: UUID,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    lang: str | None = Query(default=None),
    accept_language: Annotated[str | None, Header()] = None,
) -> BackupVerifyResponse:
    locale = negotiate_locale(
        lang_param=lang,
        accept_language=accept_language,
        user_preferred_locale=maintainer.preferred_locale,
    )
    res = await AdminService(db).verify_backup(
        backup_id=backup_id, actor_id=maintainer.id, locale=locale
    )
    await db.commit()
    return res


@router.post(
    "/backups/{backup_id}/restore",
    response_model=BackupRestoreResponse,
    summary="Dry-run or execute transactional configuration restore from verified backup",
)
async def restore_backup(
    backup_id: UUID,
    payload: BackupRestoreRequest,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BackupRestoreResponse:
    res = await AdminService(db).restore_backup(
        backup_id=backup_id,
        dry_run=payload.dry_run,
        actor_id=maintainer.id,
    )
    await db.commit()
    return res


@router.delete(
    "/backups/{backup_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a backup archive and its registry record",
)
async def delete_backup(
    backup_id: UUID,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    await AdminService(db).delete_backup(backup_id=backup_id, actor_id=maintainer.id)
    await db.commit()


# --- Data & Settings Export / Import ---


@router.get(
    "/export",
    summary="Export sessions, hardware, or settings as UTF-8 JSON or CSV",
)
async def export_system_data(
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    scope: ExportScope = Query(default="all"),
    fmt: ExportFormat = Query(default="json"),
    exclude_failed: bool = Query(default=True),
    units: UnitSystem | None = Query(default=None),
) -> Response:
    unit_system: UnitSystem = units or (
        "imperial" if maintainer.preferred_unit_system == "imperial" else "metric"
    )
    raw, media_type, filename = await AdminService(db).export_data(
        scope=scope,
        fmt=fmt,
        exclude_failed=exclude_failed,
        unit_system=unit_system,
        actor_id=maintainer.id,
    )
    await db.commit()
    return Response(
        content=raw,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/import",
    response_model=ImportDataResponse,
    summary="Validate and idempotently import settings and hardware records (supports dry_run)",
)
async def import_system_data(
    payload: ImportDataRequest,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ImportDataResponse:
    res = await AdminService(db).import_data(payload=payload, actor_id=maintainer.id)
    await db.commit()
    return res


# --- X.509 PKI Certificate Management ---


@router.get(
    "/certificates",
    response_model=list[CertificateRead],
    summary="List managed X.509 CA, TLS, and ESP32 edge device certificates",
)
async def list_certificates(
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    cert_type: str | None = None,
    cert_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ManagedCertificate]:
    return await CertificateRepository(db).list_all(
        cert_type=cert_type, status=cert_status, limit=limit, offset=offset
    )


@router.post(
    "/certificates/issue",
    response_model=CertificateIssueResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Issue an X.509 v3 certificate signed by DexMimic Internal Root CA",
)
async def issue_certificate(
    payload: CertificateIssueRequest,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CertificateIssueResponse:
    cert, key_pem = await CertificateService(db).issue_certificate(
        common_name=payload.common_name,
        cert_type=payload.cert_type,
        valid_days=payload.valid_days,
        san_dns=payload.san_dns,
        device_code=payload.device_code,
        actor_id=maintainer.id,
    )
    await db.commit()
    return CertificateIssueResponse(certificate=cert, private_key_pem=key_pem)


@router.get(
    "/certificates/crl",
    summary="Download signed X.509 Certificate Revocation List (PEM)",
)
async def download_crl(
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    crl_pem = await CertificateService(db).generate_crl_pem(actor_id=maintainer.id)
    await db.commit()
    return Response(
        content=crl_pem.encode("utf-8"),
        media_type="application/pkix-crl",
        headers={"Content-Disposition": 'attachment; filename="dexmimic_ca.crl.pem"'},
    )


@router.get(
    "/certificates/{cert_id}/verify",
    response_model=CertificateVerifyResponse,
    summary="Cryptographically verify X.509 certificate signature, validity window, and revocation",
)
async def verify_certificate(
    cert_id: UUID,
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CertificateVerifyResponse:
    return await CertificateService(db).verify_certificate(cert_id=cert_id)


@router.post(
    "/certificates/{cert_id}/rotate",
    response_model=CertificateIssueResponse,
    summary="Rotate an active leaf certificate and mark the previous serial rotated",
)
async def rotate_certificate(
    cert_id: UUID,
    payload: CertificateRotateRequest,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CertificateIssueResponse:
    cert, key_pem = await CertificateService(db).rotate_certificate(
        cert_id=cert_id,
        valid_days=payload.valid_days,
        actor_id=maintainer.id,
    )
    await db.commit()
    return CertificateIssueResponse(certificate=cert, private_key_pem=key_pem)


@router.post(
    "/certificates/{cert_id}/revoke",
    response_model=CertificateRead,
    summary="Revoke a certificate and include it in the signed X.509 CRL",
)
async def revoke_certificate(
    cert_id: UUID,
    payload: CertificateRevokeRequest,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ManagedCertificate:
    revoked = await CertificateService(db).revoke_certificate(
        cert_id=cert_id,
        reason=payload.reason,
        actor_id=maintainer.id,
    )
    await db.commit()
    return revoked


# --- Maintainer GDPR Administration ---


@router.get(
    "/gdpr/users/{user_id}/export",
    summary="Export complete GDPR Art. 15/20 personal data package for a user (maintainer only)",
)
async def admin_gdpr_export_user(
    user_id: UUID,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    bundle = await GdprService(db).export_personal_data(
        target_user_id=user_id, actor_id=maintainer.id
    )
    await db.commit()
    return bundle


@router.post(
    "/gdpr/users/{user_id}/anonymize",
    response_model=GdprAnonymizeResponse,
    summary="Anonymize user PII under GDPR Art. 17 while preserving robotics telemetry",
)
async def admin_gdpr_anonymize_user(
    user_id: UUID,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GdprAnonymizeResponse:
    res = await GdprService(db).anonymize_user(target_user_id=user_id, actor_id=maintainer.id)
    await db.commit()
    return res
