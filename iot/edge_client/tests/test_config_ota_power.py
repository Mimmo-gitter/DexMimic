"""Tests for persistent ConfigManager, SC-4 LiPo power budget, and OTA SHA-256 verification."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from dexmimic_iot.config_manager import ConfigManager
from dexmimic_iot.glove_node import estimate_battery_runtime
from dexmimic_iot.ota_manager import OtaManager


def test_config_persistence_reboot_and_factory_reset(tmp_path: Path) -> None:
    mgr = ConfigManager(tmp_path)
    assert mgr.config.device_code == "GLOVE-XIAO-01"
    assert mgr.config.hand_device_code == "HAND-S3-01"
    assert mgr.config.boot_count == 1

    mgr.update({"wifi_ssid": "Lab-5G", "ema_alpha": 0.30, "power_mode": "option_b_lipo"})
    with pytest.raises(ValueError, match="immutable"):
        mgr.update({"device_code": "HACKED-01"})

    # Persistence across fresh manager instance
    reloaded = ConfigManager(tmp_path)
    assert reloaded.config.wifi_ssid == "Lab-5G"
    assert reloaded.config.ema_alpha == 0.30
    assert reloaded.config.power_mode == "option_b_lipo"

    reloaded.reboot()
    assert reloaded.config.boot_count == 2

    reset_cfg = reloaded.factory_reset()
    assert reset_cfg.device_code == "GLOVE-XIAO-01"
    assert reset_cfg.hand_device_code == "HAND-S3-01"
    assert reset_cfg.wifi_ssid == "DexMimic-Lab-WiFi"
    assert reset_cfg.ema_alpha == 0.22
    assert reset_cfg.boot_count == 3


def test_sc4_lipo_power_budget_10_to_15_hours() -> None:
    est = estimate_battery_runtime(
        power_mode="option_b_lipo", lipo_capacity_mah=650, tx_interval_ms=20
    )
    assert 10.0 <= est.estimated_runtime_hours <= 15.0
    assert est.sc4_compliant is True
    assert est.avg_current_ma > 0


class _FakeOtaSyncClient:
    def __init__(self, bundle: bytes, header_sha: str | None = None) -> None:
        self.bundle = bundle
        self.header_sha = (
            header_sha if header_sha is not None else hashlib.sha256(bundle).hexdigest()
        )
        self.reported: tuple[str, str] | None = None

    async def list_firmware_releases(self) -> list[dict[str, object]]:
        sha = hashlib.sha256(self.bundle).hexdigest()
        return [
            {
                "target": "glove_esp32c3",
                "version": "1.2.0",
                "sha256": sha,
                "min_weights_schema": "dexmimic.weights.v1",
                "size_bytes": len(self.bundle),
            },
            {
                "target": "hand_esp32s3",
                "version": "1.2.0",
                "sha256": sha,
                "min_weights_schema": "dexmimic.weights.v1",
                "size_bytes": len(self.bundle),
            },
        ]

    async def download_firmware_bundle(self, target: str, version: str) -> tuple[bytes, str | None]:
        return self.bundle, self.header_sha

    async def try_report_firmware_versions(
        self,
        *,
        device_code: str,
        hand_device_code: str,
        glove_version: str,
        hand_version: str,
    ) -> bool:
        self.reported = (glove_version, hand_version)
        return True


async def test_ota_check_apply_and_tamper_rejection(tmp_path: Path) -> None:
    mgr = ConfigManager(tmp_path)
    ota = OtaManager(mgr)
    good_bundle = b"DEXMIMIC_FW_V1.2.0_VERIFIED_PAYLOAD"
    good_client = _FakeOtaSyncClient(good_bundle)

    check = await ota.check_updates(good_client)
    assert check["updates_available_count"] == 2

    applied = await ota.apply_update(good_client)
    assert applied["applied_count"] == 2
    assert mgr.config.firmware_version == "1.2.0"
    assert mgr.config.hand_firmware_version == "1.2.0"
    assert good_client.reported == ("1.2.0", "1.2.0")

    # Tampered SHA-256 header must fail loudly without modifying versions
    mgr2 = ConfigManager(tmp_path / "tamper")
    ota2 = OtaManager(mgr2)
    bad_client = _FakeOtaSyncClient(good_bundle, header_sha="f" * 64)
    with pytest.raises(ValueError, match="SHA-256"):
        await ota2.apply_update(bad_client, target="glove_esp32c3", version="1.2.0")
    assert mgr2.config.firmware_version == "1.1.0"
