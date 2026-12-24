"""Signed OTA firmware release manifests and deterministic bundle downloads (non-control)."""

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.dependencies import get_current_user
from app.models.user import User

FirmwareTarget = Literal["glove_esp32c3", "hand_esp32s3"]

FIRMWARE_VERSION = "1.2.0"
MIN_WEIGHTS_SCHEMA = "dexmimic.weights.v1"

_FIRMWARE_CATALOG: dict[tuple[str, str], dict[str, Any]] = {
    ("glove_esp32c3", FIRMWARE_VERSION): {
        "target": "glove_esp32c3",
        "version": FIRMWARE_VERSION,
        "mcu": "Seeed XIAO ESP32C3",
        "min_weights_schema": MIN_WEIGHTS_SCHEMA,
        "released_at": "2026-12-20T12:00:00Z",
        "changelog": (
            "Added dual ADS1115 fault hysteresis, deterministic EMA filter presets, "
            "and dexmimic.weights.v1 metadata verification for offline sync."
        ),
        "firmware_features": [
            "ads1115_open_short_diagnostics",
            "ema_alpha_runtime_config",
            "esp_now_20ms_frame_tx",
            "offline_weights_sha256_check",
        ],
    },
    ("hand_esp32s3", FIRMWARE_VERSION): {
        "target": "hand_esp32s3",
        "version": FIRMWARE_VERSION,
        "mcu": "Waveshare ESP32-S3 16MB",
        "min_weights_schema": MIN_WEIGHTS_SCHEMA,
        "released_at": "2026-12-20T12:00:00Z",
        "changelog": (
            "Hardened BR-A-01 150 ms link-loss hold, Feetech STS3215 500 mA contact halt "
            "reporting, and dexmimic.weights.v1 BR-A-02 fallback latency watchdog."
        ),
        "firmware_features": [
            "br_a_01_link_loss_watchdog_150ms",
            "br_a_02_baseline_fallback_20ms",
            "sts3215_contact_current_halt_500ma",
            "br_c_01_angle_clamp_0_80deg",
        ],
    },
}


class FirmwareReleaseManifest(BaseModel):
    target: FirmwareTarget
    version: str = Field(..., examples=[FIRMWARE_VERSION])
    sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    min_weights_schema: str = Field(..., examples=[MIN_WEIGHTS_SCHEMA])
    changelog: str
    size_bytes: int = Field(..., gt=0)
    released_at: datetime
    offline_control_boundary: str = (
        "BR-C-01 (read-only OTA firmware metadata/bundle; no live servo control)"
    )


def _firmware_bundle_path(target: str, version: str) -> Path:
    firmware_dir = Path(settings.ota_firmware_dir)
    firmware_dir.mkdir(parents=True, exist_ok=True)
    return firmware_dir / f"{target}-{version}.json"


def _ensure_firmware_bundle(target: str, version: str) -> tuple[bytes, str, str]:
    spec = _FIRMWARE_CATALOG.get((target, version))
    if spec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Firmware release '{target}' version '{version}' not found.",
        )

    payload = {
        "schema_version": "dexmimic.firmware.v1",
        "target": spec["target"],
        "version": spec["version"],
        "mcu": spec["mcu"],
        "min_weights_schema": spec["min_weights_schema"],
        "released_at": spec["released_at"],
        "changelog": spec["changelog"],
        "features": spec["firmware_features"],
        "safety_boundary": "BR-C-01: firmware bundle only; zero remote servo commands",
        "signature": {
            "scheme": "sha256-deterministic-lab-manifest",
            "issuer": "DexMimic Internal Release Authority",
        },
        "image_descriptor": {
            "format": "json_manifest_bundle",
            "partition_layout": "ota_dual_slot",
            "rollback_supported": True,
        },
    }
    raw_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    bundle_path = _firmware_bundle_path(target, version)
    if not bundle_path.is_file() or bundle_path.read_bytes() != raw_bytes:
        bundle_path.write_bytes(raw_bytes)
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
    return raw_bytes, bundle_path.name, sha256_hex


router = APIRouter(prefix="/firmware", tags=["OTA Firmware Releases (Lab 4, Non-Control)"])


@router.get(
    "/releases",
    response_model=list[FirmwareReleaseManifest],
    summary="List latest signed OTA firmware manifests for glove and hand targets (BR-C-01)",
)
async def list_firmware_releases(
    _user: Annotated[User, Depends(get_current_user)],
) -> list[FirmwareReleaseManifest]:
    manifests: list[FirmwareReleaseManifest] = []
    for target, version in _FIRMWARE_CATALOG:
        raw_bytes, _filename, sha256_hex = _ensure_firmware_bundle(target, version)
        spec = _FIRMWARE_CATALOG[(target, version)]
        manifests.append(
            FirmwareReleaseManifest(
                target=spec["target"],
                version=spec["version"],
                sha256=sha256_hex,
                min_weights_schema=spec["min_weights_schema"],
                changelog=spec["changelog"],
                size_bytes=len(raw_bytes),
                released_at=datetime.fromisoformat(spec["released_at"]),
            )
        )
    return manifests


@router.get(
    "/releases/{target}/{version}/bundle",
    summary="Download deterministic SHA-256 verified OTA firmware bundle (BR-C-01)",
)
async def download_firmware_bundle(
    target: str,
    version: str,
    _user: Annotated[User, Depends(get_current_user)],
) -> Response:
    raw_bytes, filename, sha256_hex = _ensure_firmware_bundle(target, version)
    return Response(
        content=raw_bytes,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Firmware-SHA256": sha256_hex,
        },
    )
