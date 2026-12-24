"""OTA firmware release checker, SHA-256 verifier, and local version updater."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from dexmimic_iot.config_manager import ConfigManager


def _parse_semver(version: str) -> tuple[int, ...]:
    parts: list[int] = []
    for token in version.strip().lstrip("v").split("."):
        try:
            parts.append(int(token))
        except ValueError:
            parts.append(0)
    return tuple(parts)


class OtaManager:
    """Checks backend firmware releases, verifies SHA-256 bundles, and updates local versions."""

    TARGETS: dict[str, str] = {
        "glove_esp32c3": "firmware_version",
        "hand_esp32s3": "hand_firmware_version",
    }

    def __init__(self, config_manager: ConfigManager) -> None:
        self.config_manager = config_manager
        self.firmware_dir: Path = config_manager.data_dir / "firmware"
        self.firmware_dir.mkdir(parents=True, exist_ok=True)
        self.last_check_result: dict[str, Any] | None = None

    async def check_updates(self, sync_client: Any) -> dict[str, Any]:
        """Query `GET /api/v1/firmware/releases` and compare with installed versions."""
        releases: list[dict[str, Any]] = await sync_client.list_firmware_releases()
        cfg = self.config_manager.config
        available: list[dict[str, Any]] = []
        for rel in releases:
            target = str(rel.get("target", ""))
            if target not in self.TARGETS:
                continue
            current_ver = getattr(cfg, self.TARGETS[target])
            candidate_ver = str(rel.get("version", current_ver))
            update_available = _parse_semver(candidate_ver) > _parse_semver(current_ver)
            available.append(
                {
                    **rel,
                    "installed_version": current_ver,
                    "update_available": update_available,
                }
            )
        result = {
            "checked": True,
            "current_glove_version": cfg.firmware_version,
            "current_hand_version": cfg.hand_firmware_version,
            "releases": available,
            "updates_available_count": sum(1 for r in available if r["update_available"]),
        }
        self.last_check_result = result
        return result

    async def apply_update(
        self,
        sync_client: Any,
        *,
        target: str | None = None,
        version: str | None = None,
    ) -> dict[str, Any]:
        """Download bundle(s), verify X-Firmware-SHA256, store locally, and update config."""
        check = await self.check_updates(sync_client)
        to_apply: list[dict[str, Any]] = []
        for rel in check["releases"]:
            if target is not None and rel["target"] != target:
                continue
            if version is not None and rel["version"] != version:
                continue
            if target is not None or rel["update_available"]:
                to_apply.append(rel)

        applied: list[dict[str, Any]] = []
        patch: dict[str, Any] = {}
        for rel in to_apply:
            rel_target = str(rel["target"])
            rel_ver = str(rel["version"])
            bundle_bytes, header_sha = await sync_client.download_firmware_bundle(
                rel_target, rel_ver
            )
            computed_sha = hashlib.sha256(bundle_bytes).hexdigest()
            expected_sha = header_sha or rel.get("sha256")
            if expected_sha and computed_sha.lower() != str(expected_sha).lower():
                raise ValueError(
                    f"OTA SHA-256 verification failed for {rel_target}@{rel_ver}: "
                    f"expected {expected_sha}, got {computed_sha}."
                )
            safe_file = f"{rel_target}-{rel_ver}.bin"
            out_path = self.firmware_dir / safe_file
            out_path.write_bytes(bundle_bytes)
            patch[self.TARGETS[rel_target]] = rel_ver
            applied.append(
                {
                    "target": rel_target,
                    "previous_version": rel["installed_version"],
                    "new_version": rel_ver,
                    "sha256": computed_sha,
                    "size_bytes": len(bundle_bytes),
                    "stored_path": str(out_path),
                    "verified": True,
                }
            )

        if patch:
            updated_cfg = self.config_manager.update(patch)
            # Best-effort report firmware version to backend registry if maintainer-authorized
            await sync_client.try_report_firmware_versions(
                device_code=updated_cfg.device_code,
                hand_device_code=updated_cfg.hand_device_code,
                glove_version=updated_cfg.firmware_version,
                hand_version=updated_cfg.hand_firmware_version,
            )
        else:
            updated_cfg = self.config_manager.config

        return {
            "applied_count": len(applied),
            "applied": applied,
            "current_glove_version": updated_cfg.firmware_version,
            "current_hand_version": updated_cfg.hand_firmware_version,
        }
