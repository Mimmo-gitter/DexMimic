"""Integration tests for FastAPI + WebSocket local edge gateway endpoints (`/edge/*`)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from dexmimic_iot.main import EdgeRuntime
from dexmimic_iot.protocols.local_gateway import create_gateway_app


def _make_client(tmp_path: Path) -> tuple[TestClient, EdgeRuntime]:
    runtime = EdgeRuntime(data_dir=tmp_path, enable_mqtt=False)
    app = create_gateway_app(runtime)
    return TestClient(app), runtime


def test_gateway_health_status_telemetry_ws_and_config(tmp_path: Path) -> None:
    client, _runtime = _make_client(tmp_path)

    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["control_boundary"] == "BR-C-01_OFFLINE_ONLY"

    r_status = client.get("/edge/status")
    assert r_status.status_code == 200
    status_body = r_status.json()
    assert status_body["device_code"] == "GLOVE-XIAO-01"
    assert status_body["power_budget"]["sc4_compliant"] is True

    r_tel = client.get("/edge/telemetry/latest")
    assert r_tel.status_code == 200
    tel = r_tel.json()
    assert len(tel["channels"]) == 6
    assert tel["packet_size_bytes"] == 24

    with client.websocket_connect("/edge/ws/telemetry") as ws:
        msg = ws.receive_json()
        assert len(msg["channels"]) == 6

    r_cfg = client.get("/edge/config")
    assert r_cfg.status_code == 200
    assert "api_password" not in r_cfg.json()
    assert r_cfg.json()["api_password_set"] is True

    r_patch = client.patch("/edge/config", json={"ema_alpha": 0.31, "power_mode": "option_b_lipo"})
    assert r_patch.status_code == 200
    assert r_patch.json()["ema_alpha"] == 0.31
    assert r_patch.json()["power_mode"] == "option_b_lipo"


def test_gateway_calibration_capture_and_offline_recording(tmp_path: Path) -> None:
    client, runtime = _make_client(tmp_path)
    # Point API base URL to an unreachable local port so stop spools cleanly to SQLite
    client.patch("/edge/config", json={"api_base_url": "http://127.0.0.1:1"})

    flat = client.post("/edge/calibration/capture", json={"pose": "flat", "sample_count": 5})
    assert flat.status_code == 200
    assert len(flat.json()["channels"]) == 6
    assert all(ch["sensor_status"] == "ok" for ch in flat.json()["channels"])

    bent = client.post("/edge/calibration/capture", json={"pose": "bent", "sample_count": 5})
    assert bent.status_code == 200
    for f_ch, b_ch in zip(flat.json()["channels"], bent.json()["channels"], strict=True):
        assert b_ch["adc_raw"] > f_ch["adc_raw"]

    r_start = client.post("/edge/sessions/start", json={"title": "Gateway Offline Test"})
    assert r_start.status_code == 200
    assert r_start.json()["recording"] is True

    for _ in range(3):
        runtime.step_once(0.02)

    r_stop = client.post(
        "/edge/sessions/stop",
        json={"title": "Gateway Offline Test Final", "mark_failed": True},
    )
    assert r_stop.status_code == 200
    body = r_stop.json()
    assert body["spooled_offline"] is True
    assert body["uploaded"] is False
    assert body["status"] == "failed_excluded"
    assert body["sample_count"] == 18
    assert body["offline_queue"]["sessions"] == 1


def test_gateway_all_simulation_scenarios_and_lifecycle(tmp_path: Path) -> None:
    client, _runtime = _make_client(tmp_path)

    for scenario in (
        "power_grasp",
        "precision_pinch",
        "tripod_grip",
        "contact_overload",
        "wireless_drop",
        "model_stall_80ms",
        "sensor_open_circuit",
        "sensor_short_fault",
        "angle_clamp_test",
        "remote_cmd_attack_brc01",
        "clear_faults",
    ):
        resp = client.post("/edge/simulate/scenario", json={"scenario": scenario, "channel_id": 3})
        assert resp.status_code == 200, f"Scenario {scenario} failed: {resp.text}"
        data = resp.json()
        if scenario == "remote_cmd_attack_brc01":
            assert data["accepted"] is False
            assert data["rule"] == "BR-C-01"

    r_reboot = client.post("/edge/reboot")
    assert r_reboot.status_code == 200
    assert r_reboot.json()["boot_count"] == 2

    r_reset = client.post("/edge/factory-reset")
    assert r_reset.status_code == 200
    assert r_reset.json()["config"]["device_code"] == "GLOVE-XIAO-01"
    assert r_reset.json()["config"]["boot_count"] == 3
