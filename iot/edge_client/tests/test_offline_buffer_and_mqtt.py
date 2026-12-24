"""Tests for durable SQLite OfflineBuffer and MQTT BR-C-01 command guard."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from dexmimic_iot.hand_controller import SafetyLayer
from dexmimic_iot.offline_buffer import OfflineBuffer
from dexmimic_iot.protocols.mqtt_client import EdgeMqttClient


class _FlakyBackend:
    def __init__(self, fail_first_n: int = 0) -> None:
        self.fail_first_n = fail_first_n
        self.uploaded: list[dict[str, Any]] = []
        self.calls = 0

    async def upload_session_bundle(self, bundle_dict: dict[str, Any]) -> str:
        self.calls += 1
        if self.calls <= self.fail_first_n:
            raise ConnectionError("API temporarily unreachable")
        self.uploaded.append(bundle_dict)
        return f"remote-session-{len(self.uploaded)}"


async def test_offline_sqlite_spool_persists_and_flushes_zero_loss(tmp_path: Path) -> None:
    buf = OfflineBuffer(tmp_path)
    sample_bundle = {
        "title": "Offline Trial #1",
        "sampling_rate_hz": 50,
        "started_at": "2026-12-24T12:00:00+00:00",
        "ended_at": "2026-12-24T12:00:02+00:00",
        "status": "valid",
        "exclusion_reason": None,
        "notes": "Recorded while API offline",
        "samples": [
            {
                "recorded_at": "2026-12-24T12:00:00+00:00",
                "channel_id": cid,
                "glove_adc_raw": 15000 + cid * 100,
                "glove_calibrated_norm": 0.25,
                "target_angle_deg": 20.0,
                "actual_angle_deg": 18.5,
                "servo_current_ma": 150.0,
                "servo_load_pct": 18.0,
            }
            for cid in range(1, 7)
        ],
        "events": [
            {
                "channel_id": None,
                "event_type": "fallback_interval",
                "occurred_at": "2026-12-24T12:00:01+00:00",
                "measured_value": 80.0,
                "details": "Test fallback event",
            }
        ],
    }

    local_id = buf.enqueue_session(sample_bundle)
    assert local_id
    counts = buf.get_queue_counts()
    assert counts["sessions"] == 1
    assert counts["samples"] == 6
    assert counts["events"] == 1

    # Re-open SQLite file from scratch to verify true durability
    reopened = OfflineBuffer(tmp_path)
    assert reopened.get_queue_counts()["samples"] == 6

    # Failing flush retains row and increments attempts
    offline_api = _FlakyBackend(fail_first_n=1)
    res_fail = await reopened.flush_all(offline_api)
    assert res_fail["uploaded"] == 0
    assert res_fail["remaining"]["sessions"] == 1
    assert reopened.list_pending_sessions()[0]["attempts"] == 1

    # Reconnect succeeds with zero loss
    res_ok = await reopened.flush_all(offline_api)
    assert res_ok["uploaded"] == 1
    assert res_ok["remaining"]["sessions"] == 0
    assert len(offline_api.uploaded) == 1
    assert len(offline_api.uploaded[0]["samples"]) == 6
    assert len(offline_api.uploaded[0]["events"]) == 1


def test_mqtt_allowed_commands_and_br_c_01_rejection() -> None:
    safety = SafetyLayer()
    received_commands: list[str] = []
    received_configs: list[dict[str, Any]] = []

    client = EdgeMqttClient(
        device_code="GLOVE-XIAO-01",
        host="127.0.0.1",
        port=1883,
        safety_layer=safety,
        on_command=lambda cmd, _data: received_commands.append(cmd),
        on_config_set=lambda cfg: received_configs.append(cfg),
    )

    assert client.status_topic == "dexmimic/devices/GLOVE-XIAO-01/status"
    assert client.telemetry_topic == "dexmimic/telemetry/live"
    assert client.alerts_topic == "dexmimic/devices/GLOVE-XIAO-01/alerts"
    assert client.command_topic == "dexmimic/devices/GLOVE-XIAO-01/command"
    assert client.config_set_topic == "dexmimic/devices/GLOVE-XIAO-01/config/set"

    # Allowed non-control commands
    for cmd in ("sync_model", "sync_calibration", "check_ota", "reboot", "factory_reset"):
        res = client.handle_command_message(
            client.command_topic, json.dumps({"command": cmd}).encode("utf-8")
        )
        assert res["accepted"] is True
    assert len(received_commands) == 5

    # Forbidden servo actuation commands (BR-C-01)
    for bad_payload in (
        {"command": "move_servo", "channel_id": 3, "angle_deg": 70.0},
        {"command": "set_angle", "angles": [40, 40, 40, 40, 40, 40]},
        {"command": "sync_model", "target_angles": [80, 80, 80, 80, 80, 80]},
    ):
        res = client.handle_command_message(
            client.command_topic, json.dumps(bad_payload).encode("utf-8")
        )
        assert res["accepted"] is False
        assert res["rule"] == "BR-C-01"

    assert safety.remote_rejection_count == 3
    assert len(client.published_alerts) == 3
    assert all(a["type"] == "br_c_01_violation" for a in client.published_alerts)

    # Config payload smuggling servo command must also be rejected
    cfg_bad = client.handle_config_message(json.dumps({"move_servo": 1}).encode("utf-8"))
    assert cfg_bad["accepted"] is False
    assert cfg_bad["rule"] == "BR-C-01"

    # Normal config update passes cleanly
    cfg_ok = client.handle_config_message(json.dumps({"ema_alpha": 0.35}).encode("utf-8"))
    assert cfg_ok["accepted"] is True
    assert received_configs == [{"ema_alpha": 0.35}]
