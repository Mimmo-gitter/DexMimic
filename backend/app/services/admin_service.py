"""Admin service layer: settings, audit logs, backups, export/import, and diagnostics."""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.i18n import SupportedLocale, UnitSystem, convert_measurement, translate
from app.models.admin import AuditLog, BackupRecord, ManagedCertificate, SystemSetting
from app.models.calibration import CalibrationChannelParam, CalibrationProfile
from app.models.hardware import DofChannel, GloveDevice, HandDevice
from app.models.model_registry import ModelEvaluation, TranslationModel
from app.models.session import (
    DemonstrationSession,
    EpisodeSummary,
    SessionEvent,
    TelemetrySample,
)
from app.models.user import Role
from app.repositories.admin_repo import (
    AuditLogRepository,
    BackupRecordRepository,
    SystemSettingRepository,
)
from app.schemas.admin import (
    BackupRestoreResponse,
    BackupVerifyResponse,
    ExportFormat,
    ExportScope,
    ImportDataRequest,
    ImportDataResponse,
    SystemDiagnosticsResponse,
    TableStat,
)

BACKUP_EXPORT_MODELS = (
    ("roles", Role),
    ("dof_channels", DofChannel),
    ("system_settings", SystemSetting),
    ("glove_devices", GloveDevice),
    ("hand_devices", HandDevice),
    ("calibration_profiles", CalibrationProfile),
    ("calibration_channel_params", CalibrationChannelParam),
    ("translation_models", TranslationModel),
    ("demonstration_sessions", DemonstrationSession),
    ("session_events", SessionEvent),
    ("model_evaluations", ModelEvaluation),
    ("episode_summaries", EpisodeSummary),
)


def _json_default(obj: Any) -> Any:
    if isinstance(obj, UUID):
        return str(obj)
    if isinstance(obj, datetime | date):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _serialize_model_row(row: Any) -> dict[str, Any]:
    return {col.name: getattr(row, col.name) for col in row.__table__.columns}


def _validate_setting_value(raw_value: str, value_type: str) -> str:
    if value_type == "float":
        float(raw_value)
        return raw_value
    if value_type == "int":
        int(raw_value)
        return raw_value
    if value_type == "bool":
        low = raw_value.strip().lower()
        if low not in {"true", "false", "1", "0"}:
            raise ValueError("Boolean setting must be 'true' or 'false'.")
        return "true" if low in {"true", "1"} else "false"
    return raw_value


class AdminService:
    def __init__(self, db: AsyncSession, backups_dir: Path | None = None) -> None:
        self.db = db
        self.backups_dir = backups_dir or Path(settings.backups_dir)
        self.setting_repo = SystemSettingRepository(db)
        self.audit_repo = AuditLogRepository(db)
        self.backup_repo = BackupRecordRepository(db)

    async def record_audit(
        self,
        *,
        actor_id: UUID | None,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        audit_status: str = "success",
        ip_address: str | None = None,
        details: str | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            actor_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            status=audit_status,
            ip_address=ip_address,
            details=details,
        )
        return await self.audit_repo.add(entry)

    async def list_settings(self) -> list[SystemSetting]:
        return await self.setting_repo.list_all()

    async def update_setting(
        self,
        *,
        key: str,
        value: str,
        actor_id: UUID,
    ) -> SystemSetting:
        setting = await self.setting_repo.get_by_key(key)
        if setting is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"System setting '{key}' not found.",
            )
        try:
            normalized = _validate_setting_value(value, setting.value_type)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid value '{value}' for setting '{key}' ({setting.value_type}): {exc}",
            ) from exc

        if key == "default_locale" and normalized not in {"uk-UA", "en-US"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="default_locale must be 'uk-UA' or 'en-US'.",
            )
        if key == "default_unit_system" and normalized not in {"metric", "imperial"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="default_unit_system must be 'metric' or 'imperial'.",
            )

        old_val = setting.value
        setting.value = normalized
        setting.updated_by = actor_id
        await self.db.flush()
        await self.db.refresh(setting)
        await self.record_audit(
            actor_id=actor_id,
            action="admin.setting_update",
            resource_type="system_setting",
            resource_id=key,
            details=f"{old_val} -> {normalized}",
        )
        return setting

    async def create_backup(self, *, actor_id: UUID) -> BackupRecord:
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        now = datetime.now(UTC)
        filename = f"dexmimic_backup_{now.strftime('%Y%m%dT%H%M%SZ')}_{now.microsecond:06d}.json.gz"
        file_path = self.backups_dir / filename

        snapshot_tables: dict[str, list[dict[str, Any]]] = {}
        total_rows = 0
        for table_name, model_cls in BACKUP_EXPORT_MODELS:
            rows = (await self.db.execute(select(model_cls))).scalars().all()
            serialized = [_serialize_model_row(r) for r in rows]
            snapshot_tables[table_name] = serialized
            total_rows += len(serialized)

        # Include telemetry count & latest 5000 samples for bounded portable snapshot
        telem_rows = (
            (
                await self.db.execute(
                    select(TelemetrySample).order_by(TelemetrySample.recorded_at.desc()).limit(5000)
                )
            )
            .scalars()
            .all()
        )
        snapshot_tables["telemetry_samples"] = [_serialize_model_row(r) for r in telem_rows]
        total_rows += len(telem_rows)

        rev = (
            await self.db.execute(text("SELECT version_num FROM alembic_version LIMIT 1"))
        ).scalar_one_or_none() or "0002_lab3_admin_i18n_gdpr"

        bundle = {
            "manifest": {
                "service": settings.app_name,
                "version": settings.app_version,
                "schema_revision": rev,
                "created_at": now.isoformat(),
                "table_count": len(snapshot_tables),
                "total_rows": total_rows,
            },
            "tables": snapshot_tables,
        }
        raw_json = json.dumps(bundle, default=_json_default, ensure_ascii=False).encode("utf-8")
        gz_bytes = gzip.compress(raw_json, mtime=0)
        file_path.write_bytes(gz_bytes)
        sha256_hex = hashlib.sha256(gz_bytes).hexdigest()

        record = BackupRecord(
            filename=filename,
            file_path=str(file_path),
            size_bytes=len(gz_bytes),
            sha256_checksum=sha256_hex,
            table_count=len(snapshot_tables),
            total_rows=total_rows,
            schema_revision=str(rev),
            status="created",
            created_by=actor_id,
        )
        created = await self.backup_repo.add(record)
        await self.record_audit(
            actor_id=actor_id,
            action="admin.backup_create",
            resource_type="backup_record",
            resource_id=str(created.id),
            details=f"file={filename}, rows={total_rows}, sha256={sha256_hex[:16]}...",
        )
        return created

    async def verify_backup(
        self,
        *,
        backup_id: UUID,
        actor_id: UUID,
        locale: SupportedLocale = "uk-UA",
    ) -> BackupVerifyResponse:
        record = await self.backup_repo.get_by_id(backup_id)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Backup record not found."
            )

        path = Path(record.file_path)
        if not path.is_file():
            record.status = "corrupted"
            await self.db.flush()
            return BackupVerifyResponse(
                backup_id=record.id,
                filename=record.filename,
                valid=False,
                status=record.status,
                expected_sha256=record.sha256_checksum,
                actual_sha256=None,
                message=translate("backup.corrupted", locale),
            )

        gz_bytes = path.read_bytes()
        actual_sha = hashlib.sha256(gz_bytes).hexdigest()
        valid = actual_sha == record.sha256_checksum
        if valid:
            try:
                parsed = json.loads(gzip.decompress(gz_bytes).decode("utf-8"))
                valid = "manifest" in parsed and "tables" in parsed
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                valid = False

        record.status = "verified" if valid else "corrupted"
        await self.db.flush()
        await self.record_audit(
            actor_id=actor_id,
            action="admin.backup_verify",
            resource_type="backup_record",
            resource_id=str(record.id),
            audit_status="success" if valid else "failure",
            details=f"valid={valid}, sha256={actual_sha[:16]}...",
        )
        return BackupVerifyResponse(
            backup_id=record.id,
            filename=record.filename,
            valid=valid,
            status=record.status,
            expected_sha256=record.sha256_checksum,
            actual_sha256=actual_sha,
            message=translate("backup.verified" if valid else "backup.corrupted", locale),
        )

    async def restore_backup(
        self,
        *,
        backup_id: UUID,
        dry_run: bool,
        actor_id: UUID,
    ) -> BackupRestoreResponse:
        verify_res = await self.verify_backup(backup_id=backup_id, actor_id=actor_id)
        if not verify_res.valid:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot restore from missing or corrupted backup archive.",
            )

        record = await self.backup_repo.get_by_id(backup_id)
        assert record is not None
        bundle = json.loads(gzip.decompress(Path(record.file_path).read_bytes()).decode("utf-8"))
        tables: dict[str, list[dict[str, Any]]] = bundle.get("tables", {})
        table_counts = {k: len(v) for k, v in tables.items()}

        restored_settings = 0
        if not dry_run:
            for item in tables.get("system_settings", []):
                existing = await self.setting_repo.get_by_key(item["key"])
                if existing is not None:
                    existing.value = str(item["value"])
                    existing.updated_by = actor_id
                else:
                    self.db.add(
                        SystemSetting(
                            key=str(item["key"]),
                            value=str(item["value"]),
                            value_type=str(item["value_type"]),
                            description=str(item["description"]),
                            updated_by=actor_id,
                        )
                    )
                restored_settings += 1
            record.status = "restored"
            await self.db.flush()
            await self.record_audit(
                actor_id=actor_id,
                action="admin.backup_restore",
                resource_type="backup_record",
                resource_id=str(record.id),
                details=f"restored_settings={restored_settings}",
            )

        return BackupRestoreResponse(
            backup_id=record.id,
            dry_run=dry_run,
            status=record.status,
            restored_settings_count=restored_settings
            if not dry_run
            else table_counts.get("system_settings", 0),
            snapshot_tables=table_counts,
        )

    async def delete_backup(self, *, backup_id: UUID, actor_id: UUID) -> None:
        record = await self.backup_repo.get_by_id(backup_id)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Backup record not found."
            )
        path = Path(record.file_path)
        if path.is_file():
            path.unlink()
        await self.backup_repo.delete(record)
        await self.record_audit(
            actor_id=actor_id,
            action="admin.backup_delete",
            resource_type="backup_record",
            resource_id=str(backup_id),
            details=f"deleted={record.filename}",
        )

    async def export_data(
        self,
        *,
        scope: ExportScope,
        fmt: ExportFormat,
        exclude_failed: bool,
        unit_system: UnitSystem,
        actor_id: UUID,
    ) -> tuple[bytes, str, str]:
        data: dict[str, Any] = {
            "exported_at": datetime.now(UTC).isoformat(),
            "unit_system": unit_system,
            "exclude_failed": exclude_failed,
        }

        if scope in ("all", "settings"):
            settings_rows = await self.setting_repo.list_all()
            data["settings"] = [_serialize_model_row(s) for s in settings_rows]

        if scope in ("all", "hardware"):
            gloves = (await self.db.execute(select(GloveDevice))).scalars().all()
            hands = (await self.db.execute(select(HandDevice))).scalars().all()
            data["gloves"] = [_serialize_model_row(g) for g in gloves]
            data["hands"] = []
            for h in hands:
                row = _serialize_model_row(h)
                ang_val, ang_unit = convert_measurement(
                    float(h.max_angle_deg), "angle_deg", unit_system
                )
                spd_val, spd_unit = convert_measurement(
                    float(h.max_speed_deg_s), "angular_speed_deg_s", unit_system
                )
                row["max_angle_converted"] = f"{ang_val} {ang_unit}"
                row["max_speed_converted"] = f"{spd_val} {spd_unit}"
                data["hands"].append(row)

        if scope in ("all", "sessions"):
            stmt = select(DemonstrationSession).order_by(DemonstrationSession.started_at.desc())
            if exclude_failed:
                stmt = stmt.where(DemonstrationSession.status == "valid")
            sessions = (await self.db.execute(stmt)).scalars().all()
            data["sessions"] = [_serialize_model_row(s) for s in sessions]

        await self.record_audit(
            actor_id=actor_id,
            action="admin.data_export",
            resource_type="export",
            details=(
                f"scope={scope}, fmt={fmt}, exclude_failed={exclude_failed}, units={unit_system}"
            ),
        )

        if fmt == "csv":
            buf = io.StringIO()
            if scope == "settings":
                rows_to_write = data.get("settings", [])
            elif scope == "hardware":
                rows_to_write = data.get("hands", [])
            else:
                rows_to_write = data.get("sessions", [])

            if rows_to_write:
                writer = csv.DictWriter(buf, fieldnames=list(rows_to_write[0].keys()))
                writer.writeheader()
                for r in rows_to_write:
                    writer.writerow(
                        {
                            k: _json_default(v)
                            if isinstance(v, (UUID, datetime, date, Decimal))
                            else v
                            for k, v in r.items()
                        }
                    )
            else:
                buf.write("empty\n")
            return (
                buf.getvalue().encode("utf-8"),
                "text/csv; charset=utf-8",
                f"dexmimic_{scope}.csv",
            )

        raw = json.dumps(data, default=_json_default, indent=2, ensure_ascii=False).encode("utf-8")
        return raw, "application/json; charset=utf-8", f"dexmimic_{scope}.json"

    async def import_data(
        self,
        *,
        payload: ImportDataRequest,
        actor_id: UUID,
    ) -> ImportDataResponse:
        settings_upserted = 0
        gloves_created = 0
        hands_created = 0
        skipped_existing = 0

        for key, val in payload.settings.items():
            existing = await self.setting_repo.get_by_key(key)
            if existing is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Unknown system setting key '{key}' in import payload.",
                )
            try:
                normalized = _validate_setting_value(str(val), existing.value_type)
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Invalid value for '{key}': {exc}",
                ) from exc
            if not payload.dry_run:
                existing.value = normalized
                existing.updated_by = actor_id
            settings_upserted += 1

        for g in payload.gloves:
            code = str(g["device_code"])
            found = (
                await self.db.execute(select(GloveDevice).where(GloveDevice.device_code == code))
            ).scalar_one_or_none()
            if found is not None:
                skipped_existing += 1
                continue
            if not payload.dry_run:
                self.db.add(
                    GloveDevice(
                        device_code=code,
                        name=str(g["name"]),
                        mcu_model=str(g.get("mcu_model", "Seeed XIAO ESP32C3")),
                        hand_side=str(g.get("hand_side", "right")),
                        registered_by=actor_id,
                    )
                )
            gloves_created += 1

        for h in payload.hands:
            code = str(h["device_code"])
            found = (
                await self.db.execute(select(HandDevice).where(HandDevice.device_code == code))
            ).scalar_one_or_none()
            if found is not None:
                skipped_existing += 1
                continue
            if not payload.dry_run:
                self.db.add(
                    HandDevice(
                        device_code=code,
                        name=str(h["name"]),
                        servo_brand=str(h.get("servo_brand", "feetech")),
                        servo_model=str(h.get("servo_model", "STS3215")),
                        registered_by=actor_id,
                    )
                )
            hands_created += 1

        if not payload.dry_run:
            await self.db.flush()
            await self.record_audit(
                actor_id=actor_id,
                action="admin.data_import",
                resource_type="import",
                details=(
                    f"settings={settings_upserted}, gloves={gloves_created}, "
                    f"hands={hands_created}, skipped={skipped_existing}"
                ),
            )

        return ImportDataResponse(
            dry_run=payload.dry_run,
            settings_upserted=settings_upserted,
            gloves_created=gloves_created,
            hands_created=hands_created,
            skipped_existing=skipped_existing,
        )

    async def get_diagnostics(self) -> SystemDiagnosticsResponse:
        pg_ver = str((await self.db.execute(text("SHOW server_version"))).scalar_one())
        ts_ver = (
            await self.db.execute(
                text("SELECT extversion FROM pg_extension WHERE extname = 'timescaledb'")
            )
        ).scalar_one_or_none()
        chunk_cnt = int(
            (
                await self.db.execute(
                    text(
                        "SELECT COALESCE(num_chunks, 0) FROM timescaledb_information.hypertables "
                        "WHERE hypertable_name = 'telemetry_samples'"
                    )
                )
            ).scalar_one_or_none()
            or 0
        )

        active_model = (
            await self.db.execute(
                select(TranslationModel.version_tag).where(TranslationModel.is_active.is_(True))
            )
        ).scalar_one_or_none()
        backup_count = int(
            (await self.db.execute(select(func.count(BackupRecord.id)))).scalar_one()
        )
        active_certs = int(
            (
                await self.db.execute(
                    select(func.count(ManagedCertificate.id)).where(
                        ManagedCertificate.status == "active"
                    )
                )
            ).scalar_one()
        )

        rel_rows = (
            (
                await self.db.execute(
                    text(
                        """
                    SELECT
                        c.relname AS table_name,
                        pg_total_relation_size(c.oid) AS total_bytes
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
                    ORDER BY c.relname ASC
                    """
                    )
                )
            )
            .mappings()
            .all()
        )

        table_stats: list[TableStat] = []
        for r in rel_rows:
            tname = str(r["table_name"])
            cnt = int((await self.db.execute(text(f'SELECT COUNT(*) FROM "{tname}"'))).scalar_one())
            table_stats.append(
                TableStat(
                    table_name=tname,
                    row_count=cnt,
                    total_bytes=int(r["total_bytes"]),
                )
            )

        return SystemDiagnosticsResponse(
            postgres_version=pg_ver,
            timescaledb_version=str(ts_ver) if ts_ver is not None else None,
            hypertable_name="telemetry_samples",
            hypertable_chunks=chunk_cnt,
            active_model_version=active_model,
            backup_count=backup_count,
            active_certificates_count=active_certs,
            tables=table_stats,
        )
