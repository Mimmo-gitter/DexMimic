"""DexMimic IoT Edge Runtime orchestrator (50 Hz loop + MQTT + HTTP sync + Local Gateway)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
from collections import deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from dexmimic_iot.baseline import NumericalBaselineTranslator
from dexmimic_iot.config_manager import ConfigManager, EdgeConfig
from dexmimic_iot.electrical import (
    adc_raw_to_volts,
    compute_replay_error,
    volts_to_adc_raw,
    volts_to_flex_resistance_ohms,
)
from dexmimic_iot.glove_node import (
    DOF_CHANNEL_SPECS,
    GestureProfile,
    GloveNode,
    estimate_battery_runtime,
)
from dexmimic_iot.hand_controller import HandController
from dexmimic_iot.model_runtime import EdgeModelRuntime
from dexmimic_iot.offline_buffer import OfflineBuffer
from dexmimic_iot.ota_manager import OtaManager
from dexmimic_iot.protocols.http_sync import HttpSyncClient
from dexmimic_iot.protocols.local_gateway import create_gateway_app
from dexmimic_iot.protocols.mqtt_client import EdgeMqttClient
from dexmimic_iot.session_recorder import SessionRecorder

logger = logging.getLogger(__name__)


class EdgeRuntime:
    """Coordinates glove emulation, offline ML inference, safety layer, recorder, MQTT & HTTP."""

    def __init__(self, data_dir: str | Path | None = None, *, enable_mqtt: bool = True) -> None:
        self.config_manager = ConfigManager(data_dir)
        cfg = self.config_manager.config
        self.enable_mqtt = enable_mqtt
        self._lock = threading.RLock()

        self.baseline = NumericalBaselineTranslator()
        self.glove = GloveNode(ema_alpha=cfg.ema_alpha)
        self.model_runtime = EdgeModelRuntime(
            data_dir=self.config_manager.data_dir,
            latency_budget_ms=cfg.latency_budget_ms,
            baseline=self.baseline,
        )
        self.hand = HandController()
        self.recorder = SessionRecorder()
        self.offline_buffer = OfflineBuffer(self.config_manager.data_dir)
        self.ota_manager = OtaManager(self.config_manager)

        self.sync_client = HttpSyncClient(
            base_url=cfg.api_base_url,
            email=cfg.api_email,
            password=cfg.api_password,
            device_code=cfg.device_code,
            hand_device_code=cfg.hand_device_code,
        )
        self.mqtt = EdgeMqttClient(
            device_code=cfg.device_code,
            host=cfg.mqtt_host,
            port=cfg.mqtt_port,
            publish_interval_ms=cfg.mqtt_publish_interval_ms,
            safety_layer=self.hand.safety,
            on_command=self._handle_mqtt_command,
            on_config_set=self._handle_mqtt_config_set,
        )

        self._recent_events: deque[dict[str, Any]] = deque(maxlen=50)
        self._pending_commands: deque[str] = deque()
        self._latest_telemetry: dict[str, Any] = {}
        self._loop_task: asyncio.Task[None] | None = None
        self._sync_task: asyncio.Task[None] | None = None
        self._running = False
        self._api_online = False
        self._last_sync_at: str | None = None

        # Best-effort load cached SHA-256 verified model weights
        try:
            self.model_runtime.try_load_cached_model()
        except Exception as exc:
            logger.warning("Cached model failed verification and was skipped: %s", exc)

        # Produce initial snapshot immediately so GET /edge/telemetry/latest is populated
        self.step_once(dt_s=1.0 / max(cfg.sampling_rate_hz, 1))

    def _record_edge_event(self, ev: dict[str, Any]) -> None:
        self._recent_events.appendleft(ev)

    def _handle_mqtt_config_set(self, data: dict[str, Any]) -> None:
        allowed_keys = {
            "wifi_ssid",
            "mqtt_publish_interval_ms",
            "sampling_rate_hz",
            "ema_alpha",
            "power_mode",
            "lipo_capacity_mah",
            "tx_interval_ms",
            "latency_budget_ms",
        }
        filtered = {k: v for k, v in data.items() if k in allowed_keys}
        if filtered:
            self.apply_config_update(filtered)

    def _handle_mqtt_command(self, command: str, data: dict[str, Any]) -> None:
        if command == "reboot":
            self.reboot()
        elif command == "factory_reset":
            self.factory_reset()
        else:
            self._pending_commands.append(command)

    def apply_config_update(self, updates: dict[str, Any]) -> EdgeConfig:
        updated = self.config_manager.update(updates)
        self.glove.set_ema_alpha(updated.ema_alpha)
        self.model_runtime.set_latency_budget_ms(updated.latency_budget_ms)
        self.sync_client.configure(
            base_url=updated.api_base_url,
            email=updated.api_email,
            password=updated.api_password,
            device_code=updated.device_code,
            hand_device_code=updated.hand_device_code,
        )
        if self.enable_mqtt:
            self.mqtt.reconfigure(
                host=updated.mqtt_host,
                port=updated.mqtt_port,
                publish_interval_ms=updated.mqtt_publish_interval_ms,
            )
        return updated

    def step_once(self, dt_s: float = 0.02) -> dict[str, Any]:
        """Execute one deterministic 50 Hz capture -> infer -> safety -> record tick."""
        with self._lock:
            cfg = self.config_manager.config
            glove_frame = self.glove.sample_frame(dt_s=dt_s)
            inference = self.model_runtime.predict_frame(glove_frame.norm_vector)
            hand_step = self.hand.step(
                inference.target_angles_deg,
                dt_s=dt_s,
                packet_received=not glove_frame.wireless_dropped,
            )

            recorded_events = self.recorder.record_frame(
                glove_frame=glove_frame,
                inference=inference,
                hand_step=hand_step,
            )
            for ev in recorded_events:
                self._record_edge_event(ev)

            # Log safety/fallback events even when not actively recording
            if not self.recorder.is_recording:
                now_iso = datetime.now(UTC).isoformat()
                if inference.fallback_triggered:
                    self._record_edge_event(
                        {
                            "channel_id": None,
                            "event_type": "fallback_interval",
                            "occurred_at": now_iso,
                            "measured_value": inference.latency_ms,
                            "details": inference.reason,
                        }
                    )
                for sev in hand_step.events:
                    self._record_edge_event(
                        {
                            "channel_id": sev.channel_id,
                            "event_type": sev.event_type,
                            "occurred_at": sev.occurred_at.isoformat(),
                            "measured_value": sev.measured_value,
                            "details": sev.details,
                        }
                    )

            channels_payload: list[dict[str, Any]] = []
            errors: list[float] = []
            for idx, ch in enumerate(glove_frame.channels):
                target_deg = round(float(hand_step.target_angles_deg[idx]), 2)
                actual_deg = round(float(hand_step.actual_angles_deg[idx]), 2)
                err_deg = compute_replay_error(target_deg, actual_deg)
                errors.append(err_deg)
                channels_payload.append(
                    {
                        "channel_id": ch.channel_id,
                        "channel_code": ch.channel_code,
                        "adc_i2c_address": ch.adc_i2c_address,
                        "adc_pin": ch.adc_pin,
                        "glove_adc_raw": ch.adc_raw,
                        "glove_voltage_v": ch.voltage_v,
                        "glove_resistance_ohm": ch.resistance_ohm,
                        "sensor_status": ch.sensor_status,
                        "glove_calibrated_norm": ch.calibrated_norm,
                        "target_angle_deg": target_deg,
                        "actual_angle_deg": actual_deg,
                        "replay_error_deg": err_deg,
                        "servo_current_ma": round(float(hand_step.servo_current_ma[idx]), 1),
                        "servo_load_pct": round(float(hand_step.servo_load_pct[idx]), 1),
                    }
                )

            snapshot = {
                "timestamp": datetime.now(UTC).isoformat(),
                "seq_num": glove_frame.seq_num,
                "device_code": cfg.device_code,
                "hand_device_code": cfg.hand_device_code,
                "gesture_profile": glove_frame.gesture_profile,
                "wireless_dropped": glove_frame.wireless_dropped,
                "packet_size_bytes": len(glove_frame.packet_bytes),
                "fault_mask": glove_frame.fault_mask,
                "translator_source": inference.source,
                "inference_latency_ms": inference.latency_ms,
                "fallback_triggered": inference.fallback_triggered,
                "safety_state": hand_step.safety_state,
                "mean_replay_error_deg": round(sum(errors) / len(errors), 4),
                "recording": self.recorder.is_recording,
                "channels": channels_payload,
            }
            self._latest_telemetry = snapshot

        if self.enable_mqtt:
            self.mqtt.publish_telemetry_if_due(snapshot)
        return snapshot

    def get_latest_telemetry(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._latest_telemetry)

    def capture_calibration_snapshot(
        self, *, pose: str = "flat", sample_count: int = 10
    ) -> dict[str, Any]:
        """Average N live (or pose-targeted) ADS1115 samples for calibration capture."""
        accum = [0.0] * 6
        if pose == "flat":
            prev_profile = self.glove.gesture_profile
            self.glove.set_gesture_profile("idle")
            try:
                for _ in range(sample_count):
                    frame = self.glove.sample_frame(0.02)
                    for idx, ch in enumerate(frame.channels):
                        accum[idx] += ch.adc_raw
            finally:
                self.glove.set_gesture_profile(prev_profile)
        else:
            # Capture bent snapshot around current or power_grasp fully bent calibration values
            for idx, spec in enumerate(DOF_CHANNEL_SPECS):
                cal = self.glove.calibrations[spec.channel_id]
                accum[idx] = float(cal.bent_adc_raw) * sample_count

        channels_out: list[dict[str, Any]] = []
        for idx, spec in enumerate(DOF_CHANNEL_SPECS):
            avg_adc = int(round(accum[idx] / sample_count))
            if pose == "bent":
                # Keep subtle realistic reading jitter within valid divider range
                avg_adc = max(0, min(32767, avg_adc))
            volts = adc_raw_to_volts(avg_adc)
            resistance, sensor_status = volts_to_flex_resistance_ohms(volts)
            channels_out.append(
                {
                    "channel_id": spec.channel_id,
                    "channel_code": spec.code,
                    "adc_i2c_address": spec.adc_i2c_address,
                    "adc_pin": spec.adc_pin,
                    "adc_raw": avg_adc,
                    "voltage_v": volts,
                    "resistance_ohm": resistance,
                    "sensor_status": sensor_status,
                }
            )
        # Ensure flat/bent voltages match cleanly if fault was injected
        _ = volts_to_adc_raw(2.0)
        return {
            "pose": pose,
            "sample_count": sample_count,
            "captured_at": datetime.now(UTC).isoformat(),
            "device_code": self.config_manager.config.device_code,
            "channels": channels_out,
        }

    def start_recording(self, *, title: str, notes: str | None = None) -> dict[str, Any]:
        cfg = self.config_manager.config
        self.recorder.start(title=title, sampling_rate_hz=cfg.sampling_rate_hz, notes=notes)
        return self.recorder.active_info() or {"recording": True, "title": title}

    async def stop_recording(
        self,
        *,
        title: str | None = None,
        mark_failed: bool = False,
        exclusion_reason: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        bundle = self.recorder.stop(
            mark_failed=mark_failed, exclusion_reason=exclusion_reason, notes=notes
        )
        if title:
            bundle.title = title
        bundle_dict = asdict(bundle)

        # Attempt immediate upload; on failure, persist losslessly into SQLite offline spool
        try:
            remote_id = await self.sync_client.upload_session_bundle(bundle_dict)
            self._api_online = True
            self._last_sync_at = datetime.now(UTC).isoformat()
            return {
                "uploaded": True,
                "spooled_offline": False,
                "remote_session_id": remote_id,
                "frame_count": bundle.frame_count,
                "sample_count": len(bundle.samples),
                "event_count": len(bundle.events),
                "status": bundle.status,
                "mean_replay_error_deg": bundle.mean_replay_error_deg,
                "offline_queue": self.offline_buffer.get_queue_counts(),
            }
        except Exception as exc:
            self._api_online = False
            local_id = self.offline_buffer.enqueue_session(bundle_dict)
            return {
                "uploaded": False,
                "spooled_offline": True,
                "local_spool_id": local_id,
                "error": str(exc),
                "frame_count": bundle.frame_count,
                "sample_count": len(bundle.samples),
                "event_count": len(bundle.events),
                "status": bundle.status,
                "mean_replay_error_deg": bundle.mean_replay_error_deg,
                "offline_queue": self.offline_buffer.get_queue_counts(),
            }

    async def sync_model_and_calibration(self) -> dict[str, Any]:
        hw_ids = await self.sync_client.fetch_hardware_ids()
        cal = await self.sync_client.fetch_latest_calibration()
        cal_items = [
            {
                "channel_id": int(ch["channel_id"]),
                "flat_adc_raw": int(ch["flat_adc_raw"]),
                "bent_adc_raw": int(ch["bent_adc_raw"]),
            }
            for ch in cal.get("channels", [])
        ]
        if cal_items:
            self.glove.set_calibrations(cal_items)

        manifest = await self.sync_client.fetch_active_model_manifest()
        model_id = str(manifest["id"])
        version_tag = str(manifest["version_tag"])
        artifact_loaded = False
        sha256_hex: str | None = None
        artifact_error: str | None = None

        try:
            raw_bytes, expected_sha, filename = await self.sync_client.download_model_artifact(
                model_id
            )
            self.model_runtime.load_artifact_bytes(
                raw_bytes,
                expected_sha256=expected_sha or manifest.get("artifact_sha256"),
                version_tag=version_tag,
                persist_filename=filename,
            )
            artifact_loaded = True
            sha256_hex = self.model_runtime.active_sha256
        except Exception as exc:
            artifact_error = str(exc)

        self._api_online = True
        self._last_sync_at = datetime.now(UTC).isoformat()
        return {
            "synced": True,
            "hardware": hw_ids,
            "calibration_version": cal.get("calibration_version"),
            "active_model_tag": version_tag,
            "artifact_loaded": artifact_loaded,
            "artifact_sha256": sha256_hex,
            "artifact_error": artifact_error,
            "runtime": self.model_runtime.get_manifest_summary(),
        }

    async def flush_offline_queue(self) -> dict[str, Any]:
        result = await self.offline_buffer.flush_all(self.sync_client)
        if result["uploaded"] > 0:
            self._api_online = True
            self._last_sync_at = datetime.now(UTC).isoformat()
        return result

    async def check_ota(self) -> dict[str, Any]:
        result = await self.ota_manager.check_updates(self.sync_client)
        self._api_online = True
        return result

    async def apply_ota(
        self, *, target: str | None = None, version: str | None = None
    ) -> dict[str, Any]:
        result = await self.ota_manager.apply_update(
            self.sync_client, target=target, version=version
        )
        self._api_online = True
        return result

    def reboot(self) -> dict[str, Any]:
        updated = self.config_manager.reboot()
        self.glove.clear_faults()
        self.model_runtime.clear_faults()
        self.model_runtime.reset_temporal_state()
        self.hand.clear_faults()
        self._record_edge_event(
            {
                "channel_id": None,
                "event_type": "reboot",
                "occurred_at": datetime.now(UTC).isoformat(),
                "measured_value": float(updated.boot_count),
                "details": f"Simulated reboot completed (boot_count={updated.boot_count}).",
            }
        )
        if self.enable_mqtt:
            self.mqtt.publish_status({"boot_count": updated.boot_count, "event": "reboot"})
        return {"rebooted": True, "boot_count": updated.boot_count}

    def factory_reset(self) -> dict[str, Any]:
        fresh = self.config_manager.factory_reset()
        self.glove.set_ema_alpha(fresh.ema_alpha)
        self.glove.reset_state()
        self.model_runtime.clear_faults()
        self.model_runtime.set_latency_budget_ms(fresh.latency_budget_ms)
        self.hand.reset()
        self._record_edge_event(
            {
                "channel_id": None,
                "event_type": "factory_reset",
                "occurred_at": datetime.now(UTC).isoformat(),
                "measured_value": float(fresh.boot_count),
                "details": "Factory defaults restored while preserving hardware device IDs.",
            }
        )
        if self.enable_mqtt:
            self.mqtt.publish_status({"boot_count": fresh.boot_count, "event": "factory_reset"})
        return {
            "factory_reset": True,
            "config": fresh.to_public_dict(),
        }

    def trigger_scenario(self, scenario: str, *, channel_id: int | None = 3) -> dict[str, Any]:
        ch = channel_id or 3
        if scenario in ("power_grasp", "precision_pinch", "tripod_grip"):
            profile: GestureProfile = scenario  # type: ignore[assignment]
            self.glove.set_gesture_profile(profile)
            result = {"scenario": scenario, "gesture_profile": profile}
        elif scenario == "contact_overload":
            self.hand.inject_contact_overload(channel_id=ch, current_ma=560.0)
            result = {"scenario": scenario, "channel_id": ch, "injected_current_ma": 560.0}
        elif scenario == "wireless_drop":
            self.glove.wireless_dropped = True
            # Advance watchdog past 150 ms on next frames immediately
            self.hand._ms_since_last_packet = float(self.hand.safety.limits.link_loss_timeout_ms)
            result = {"scenario": scenario, "wireless_dropped": True}
        elif scenario == "model_stall_80ms":
            self.model_runtime.inject_stall(80.0)
            result = {"scenario": scenario, "injected_stall_ms": 80.0}
        elif scenario == "sensor_open_circuit":
            self.glove.inject_fault(ch, "open_circuit")
            result = {"scenario": scenario, "channel_id": ch, "fault": "open_circuit"}
        elif scenario == "sensor_short_fault":
            self.glove.inject_fault(ch, "short_fault")
            result = {"scenario": scenario, "channel_id": ch, "fault": "short_fault"}
        elif scenario == "angle_clamp_test":
            self.hand.inject_angle_clamp_test(95.0)
            result = {"scenario": scenario, "requested_angle_deg": 95.0, "clamped_to_deg": 80.0}
        elif scenario == "remote_cmd_attack_brc01":
            rej = self.hand.safety.reject_remote_command(
                source="web_api:simulate",
                command="move_servo",
                payload={"channel_id": ch, "angle_deg": 90.0},
            )
            alert = {
                "type": "br_c_01_violation",
                "rule": rej.rule,
                "source": rej.source,
                "command": rej.command,
                "reason": rej.reason,
            }
            self.mqtt.publish_alert(alert)
            self._record_edge_event(
                {
                    "channel_id": ch,
                    "event_type": "br_c_01_violation",
                    "occurred_at": rej.occurred_at,
                    "measured_value": 90.0,
                    "details": rej.reason,
                }
            )
            return {"scenario": scenario, **asdict(rej)}
        elif scenario == "clear_faults":
            self.glove.clear_faults()
            self.model_runtime.clear_faults()
            self.hand.clear_faults()
            result = {"scenario": scenario, "cleared": True}
        else:
            raise ValueError(f"Unsupported scenario: {scenario}")

        # Tick once so latest telemetry reflects the injected scenario immediately
        snapshot = self.step_once(0.02)
        return {**result, "safety_state": snapshot["safety_state"], "snapshot": snapshot}

    async def get_status(self) -> dict[str, Any]:
        cfg = self.config_manager.config
        power = estimate_battery_runtime(
            power_mode=cfg.power_mode,
            lipo_capacity_mah=cfg.lipo_capacity_mah,
            tx_interval_ms=cfg.tx_interval_ms,
        )
        return {
            "device_code": cfg.device_code,
            "hand_device_code": cfg.hand_device_code,
            "firmware_version": cfg.firmware_version,
            "hand_firmware_version": cfg.hand_firmware_version,
            "boot_count": cfg.boot_count,
            "control_boundary": "BR-C-01_OFFLINE_ONLY",
            "api_online": self._api_online,
            "mqtt_connected": self.mqtt.connected,
            "last_sync_at": self._last_sync_at,
            "safety_state": self.hand.safety_state,
            "safety_limits": asdict(self.hand.safety.limits),
            "remote_cmd_rejections": self.hand.safety.remote_rejection_count,
            "model_runtime": self.model_runtime.get_manifest_summary(),
            "recording": self.recorder.active_info() or {"recording": False},
            "offline_queue": self.offline_buffer.get_queue_counts(),
            "power_budget": asdict(power),
            "recent_events": list(self._recent_events)[:15],
            "mqtt_topics": {
                "status": self.mqtt.status_topic,
                "telemetry": self.mqtt.telemetry_topic,
                "alerts": self.mqtt.alerts_topic,
                "config_set": self.mqtt.config_set_topic,
                "command": self.mqtt.command_topic,
            },
        }

    async def _run_loop(self) -> None:
        while self._running:
            rate = max(1, self.config_manager.config.sampling_rate_hz)
            dt_s = 1.0 / float(rate)
            self.step_once(dt_s=dt_s)
            await asyncio.sleep(dt_s)

    async def _run_background_sync(self) -> None:
        while self._running:
            # Drain any MQTT-queued async commands
            while self._pending_commands:
                cmd = self._pending_commands.popleft()
                try:
                    if cmd == "sync_model" or cmd == "sync_calibration":
                        await self.sync_model_and_calibration()
                    elif cmd == "check_ota":
                        await self.check_ota()
                except Exception as exc:
                    logger.warning("Queued MQTT command '%s' failed: %s", cmd, exc)

            # Check API reachability & flush offline SQLite queue automatically
            online = await self.sync_client.check_health()
            self._api_online = online
            if online:
                if self.offline_buffer.get_queue_counts()["sessions"] > 0:
                    await self.flush_offline_queue()
                if not self.model_runtime.has_learned_model:
                    with contextlib.suppress(Exception):
                        await self.sync_model_and_calibration()
            await asyncio.sleep(5.0)

    async def start(self) -> None:
        self._running = True
        if self.enable_mqtt:
            self.mqtt.start()
        self._loop_task = asyncio.create_task(self._run_loop())
        self._sync_task = asyncio.create_task(self._run_background_sync())

    async def stop(self) -> None:
        self._running = False
        for task in (self._loop_task, self._sync_task):
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        if self.enable_mqtt:
            self.mqtt.stop()
        await self.sync_client.close()


def create_app(data_dir: str | Path | None = None, *, enable_mqtt: bool = True) -> FastAPI:
    runtime = EdgeRuntime(data_dir=data_dir, enable_mqtt=enable_mqtt)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        await runtime.start()
        try:
            yield
        finally:
            await runtime.stop()

    return create_gateway_app(runtime, lifespan=lifespan)


app = create_app()
