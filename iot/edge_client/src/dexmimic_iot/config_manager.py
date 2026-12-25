"""Persistent JSON configuration store (NVS-equivalent) with Pydantic validation."""

from __future__ import annotations

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

PowerMode = Literal["option_a_usbc", "option_b_lipo"]
GloveSource = Literal["simulator", "ble"]
TranslatorMode = Literal["auto", "baseline", "learned"]

STARTUP_ENV_OVERRIDE_KEYS = frozenset(
    {"glove_source", "translator_mode", "ema_alpha", "ble_device_name", "ble_address"}
)

IMMUTABLE_IDENTITY_FIELDS = frozenset({"device_code", "hand_device_code"})


class EdgeConfig(BaseModel):
    """Validated edge runtime configuration persisted to `config.json`."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    device_code: str = Field(default="GLOVE-XIAO-01", min_length=2, max_length=64)
    hand_device_code: str = Field(default="HAND-S3-01", min_length=2, max_length=64)
    wifi_ssid: str = Field(default="DexMimic-Lab-WiFi", min_length=1, max_length=64)
    api_base_url: str = Field(default="http://api:8000", min_length=1, max_length=256)
    api_email: str = Field(default="operator@dexmimic.io", min_length=3, max_length=160)
    api_password: str = Field(default="Operator123!", min_length=1, max_length=160)
    mqtt_host: str = Field(default="mqtt", min_length=1, max_length=128)
    mqtt_port: int = Field(default=1883, ge=1, le=65535)
    mqtt_publish_interval_ms: int = Field(default=100, ge=20, le=10000)
    sampling_rate_hz: int = Field(default=50, ge=1, le=860)
    ema_alpha: float = Field(default=0.22, gt=0.0, le=1.0)
    power_mode: PowerMode = "option_a_usbc"
    glove_source: GloveSource = "simulator"
    translator_mode: TranslatorMode = "auto"
    ble_device_name: str = Field(default="DexMimic-Glove-C3", min_length=1, max_length=64)
    ble_address: str | None = Field(default=None, max_length=64)
    lipo_capacity_mah: int = Field(default=650, ge=100, le=5000)
    tx_interval_ms: int = Field(default=20, ge=5, le=1000)
    latency_budget_ms: float = Field(default=20.0, gt=0.0, le=500.0)
    firmware_version: str = Field(default="1.1.0", min_length=1, max_length=32)
    hand_firmware_version: str = Field(default="1.1.0", min_length=1, max_length=32)
    boot_count: int = Field(default=1, ge=1)
    updated_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_public_dict(self) -> dict[str, Any]:
        """Return config dictionary with password masked for safe telemetry/API exposure."""
        data = self.model_dump()
        data["api_password_set"] = bool(data.pop("api_password", ""))
        return data


class ConfigManager:
    """Thread-safe NVS-equivalent persistent configuration manager."""

    def __init__(self, data_dir: str | Path | None = None) -> None:
        resolved = data_dir if data_dir is not None else os.environ.get("EDGE_DATA_DIR", "./data")
        self.data_dir = Path(resolved)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = self.data_dir / "config.json"
        self._lock = threading.RLock()
        self._config = self._load_or_init()

    @property
    def config(self) -> EdgeConfig:
        with self._lock:
            return self._config.model_copy(deep=True)

    def _load_or_init(self) -> EdgeConfig:
        if self.config_path.is_file():
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            cfg = EdgeConfig.model_validate(raw)
            if self._apply_env_overrides(cfg, only_keys=STARTUP_ENV_OVERRIDE_KEYS):
                self._persist(cfg)
            return cfg
        defaults = EdgeConfig()
        self._apply_env_overrides(defaults)
        self._persist(defaults)
        return defaults

    @staticmethod
    def _apply_env_overrides(cfg: EdgeConfig, *, only_keys: frozenset[str] | None = None) -> bool:
        env_map: dict[str, tuple[str, type[Any]]] = {
            "EDGE_DEVICE_CODE": ("device_code", str),
            "EDGE_HAND_DEVICE_CODE": ("hand_device_code", str),
            "EDGE_API_BASE_URL": ("api_base_url", str),
            "EDGE_API_EMAIL": ("api_email", str),
            "EDGE_API_PASSWORD": ("api_password", str),
            "EDGE_MQTT_HOST": ("mqtt_host", str),
            "EDGE_MQTT_PORT": ("mqtt_port", int),
            "EDGE_MQTT_PUBLISH_INTERVAL_MS": ("mqtt_publish_interval_ms", int),
            "EDGE_SAMPLING_RATE_HZ": ("sampling_rate_hz", int),
            "EDGE_EMA_ALPHA": ("ema_alpha", float),
            "EDGE_POWER_MODE": ("power_mode", str),
            "EDGE_GLOVE_SOURCE": ("glove_source", str),
            "EDGE_TRANSLATOR_MODE": ("translator_mode", str),
            "EDGE_BLE_DEVICE_NAME": ("ble_device_name", str),
            "EDGE_BLE_ADDRESS": ("ble_address", str),
            "EDGE_LIPO_CAPACITY_MAH": ("lipo_capacity_mah", int),
        }
        changed = False
        for env_key, (attr, caster) in env_map.items():
            if only_keys is not None and attr not in only_keys:
                continue
            val = os.environ.get(env_key)
            if val is not None and val.strip() != "":
                casted = caster(val.strip())
                if getattr(cfg, attr) != casted:
                    setattr(cfg, attr, casted)
                    changed = True
        return changed

    def _persist(self, cfg: EdgeConfig) -> None:
        tmp_path = self.config_path.with_suffix(".json.tmp")
        payload = json.dumps(cfg.model_dump(), indent=2, sort_keys=True)
        tmp_path.write_text(payload, encoding="utf-8")
        tmp_path.replace(self.config_path)

    def update(self, patch: dict[str, Any], *, allow_identity: bool = False) -> EdgeConfig:
        """Validate and atomically persist partial config updates."""
        with self._lock:
            merged = self._config.model_dump()
            for key, value in patch.items():
                if value is None:
                    continue
                if key in IMMUTABLE_IDENTITY_FIELDS and not allow_identity:
                    raise ValueError(f"Hardware identity field '{key}' is immutable.")
                merged[key] = value
            merged["updated_at"] = datetime.now(UTC).isoformat()
            validated = EdgeConfig.model_validate(merged)
            self._config = validated
            self._persist(validated)
            return validated.model_copy(deep=True)

    def reboot(self) -> EdgeConfig:
        """Simulate MCU reboot by incrementing persisted boot_count."""
        with self._lock:
            updated = self._config.model_dump()
            updated["boot_count"] = int(updated["boot_count"]) + 1
            updated["updated_at"] = datetime.now(UTC).isoformat()
            validated = EdgeConfig.model_validate(updated)
            self._config = validated
            self._persist(validated)
            return validated.model_copy(deep=True)

    def factory_reset(self) -> EdgeConfig:
        """Restore immutable defaults while preserving hardware identity fields and boot_count."""
        with self._lock:
            current = self._config
            fresh = EdgeConfig(
                device_code=current.device_code,
                hand_device_code=current.hand_device_code,
                boot_count=current.boot_count + 1,
                updated_at=datetime.now(UTC).isoformat(),
            )
            self._config = fresh
            self._persist(fresh)
            return fresh.model_copy(deep=True)
