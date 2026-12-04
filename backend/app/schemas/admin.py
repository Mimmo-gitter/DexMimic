from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

CertType = Literal["ca", "server_tls", "edge_device"]
ExportScope = Literal["all", "sessions", "settings", "hardware"]
ExportFormat = Literal["json", "csv"]


class SystemSettingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    value: str
    value_type: str
    description: str
    updated_by: UUID | None
    updated_at: datetime


class SystemSettingUpdate(BaseModel):
    value: str = Field(..., min_length=1, max_length=256)


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_id: UUID | None
    action: str
    resource_type: str
    resource_id: str | None
    status: str
    ip_address: str | None
    details: str | None
    created_at: datetime


class BackupRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    filename: str
    file_path: str
    size_bytes: int
    sha256_checksum: str
    table_count: int
    total_rows: int
    schema_revision: str
    status: str
    created_by: UUID
    created_at: datetime


class BackupVerifyResponse(BaseModel):
    backup_id: UUID
    filename: str
    valid: bool
    status: str
    expected_sha256: str
    actual_sha256: str | None
    message: str


class BackupRestoreRequest(BaseModel):
    dry_run: bool = True


class BackupRestoreResponse(BaseModel):
    backup_id: UUID
    dry_run: bool
    status: str
    restored_settings_count: int
    snapshot_tables: dict[str, int]


class TableStat(BaseModel):
    table_name: str
    row_count: int
    total_bytes: int


class SystemDiagnosticsResponse(BaseModel):
    postgres_version: str
    timescaledb_version: str | None
    hypertable_name: str
    hypertable_chunks: int
    active_model_version: str | None
    backup_count: int
    active_certificates_count: int
    tables: list[TableStat]


class ImportDataRequest(BaseModel):
    dry_run: bool = True
    settings: dict[str, str] = Field(default_factory=dict)
    gloves: list[dict[str, Any]] = Field(default_factory=list)
    hands: list[dict[str, Any]] = Field(default_factory=list)


class ImportDataResponse(BaseModel):
    dry_run: bool
    settings_upserted: int
    gloves_created: int
    hands_created: int
    skipped_existing: int


class CertificateIssueRequest(BaseModel):
    common_name: str = Field(..., min_length=2, max_length=128)
    cert_type: Literal["server_tls", "edge_device"] = "edge_device"
    device_code: str | None = Field(default=None, max_length=64)
    san_dns: list[str] = Field(default_factory=list)
    valid_days: int = Field(default=365, ge=1, le=3650)


class CertificateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    serial_number: str
    common_name: str
    cert_type: str
    device_code: str | None
    subject_dn: str
    issuer_dn: str
    fingerprint_sha256: str
    not_before: datetime
    not_after: datetime
    status: str
    revoked_at: datetime | None
    revocation_reason: str | None
    pem_certificate: str
    issued_by: UUID
    created_at: datetime


class CertificateIssueResponse(BaseModel):
    certificate: CertificateRead
    private_key_pem: str


class CertificateVerifyResponse(BaseModel):
    certificate_id: UUID
    serial_number: str
    common_name: str
    signature_valid: bool
    within_validity_window: bool
    not_revoked: bool
    overall_valid: bool
    status: str


class CertificateRotateRequest(BaseModel):
    valid_days: int = Field(default=365, ge=1, le=3650)


class CertificateRevokeRequest(BaseModel):
    reason: str = Field(default="key_compromise", min_length=2, max_length=128)


class GdprConsentRequest(BaseModel):
    granted: bool = True
    policy_version: str | None = None


class GdprRequestRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    request_type: str
    status: str
    policy_version: str | None
    details: str | None
    requested_by: UUID
    created_at: datetime


class GdprAnonymizeResponse(BaseModel):
    user_id: UUID
    anonymized_email: str
    anonymized_at: datetime
    preserved_sessions_count: int
    preserved_calibrations_count: int
    message: str
