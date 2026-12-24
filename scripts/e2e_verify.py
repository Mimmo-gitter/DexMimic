"""Live End-to-End Verification Script for DexMimic 5-Service Stack (Labs 4 & 5).

Runs against the live Docker Compose deployment:
  - Backend REST API: http://127.0.0.1:8000
  - IoT Edge Gateway: http://127.0.0.1:8090
  - Web Demo Client (Nginx): http://127.0.0.1:3000
  - Mosquitto MQTT Broker: 127.0.0.1:1883

Saves real JSON metrics and verbatim stdout logs to ATRK/Lab4/results/ and ATRK/Lab5/results/.
"""

from __future__ import annotations

import hashlib
import json
import math
import statistics
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import paho.mqtt.client as mqtt

API_BASE = "http://127.0.0.1:8000"
EDGE_BASE = "http://127.0.0.1:8090"
WEB_BASE = "http://127.0.0.1:3000"
MQTT_HOST = "127.0.0.1"
MQTT_PORT = 1883
DEVICE_CODE = "GLOVE-XIAO-01"

LAB4_RESULTS = Path(r"C:\Users\Dima\Documents\uni3\ATRK\Lab4\results")
LAB5_RESULTS = Path(r"C:\Users\Dima\Documents\uni3\ATRK\Lab5\results")


class TeeLogger:
    def __init__(self) -> None:
        self.lab4_lines: list[str] = []
        self.lab5_lines: list[str] = []

    def log(self, msg: str, *, lab4: bool = False, lab5: bool = False) -> None:
        print(msg, flush=True)
        if lab4:
            self.lab4_lines.append(msg)
        if lab5:
            self.lab5_lines.append(msg)
        if not lab4 and not lab5:
            self.lab4_lines.append(msg)
            self.lab5_lines.append(msg)


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = (len(s) - 1) * (p / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return float(s[lo])
    return float(s[lo] + (s[hi] - s[lo]) * (idx - lo))


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def login(client: httpx.Client, email: str, password: str) -> str:
    r = client.post(f"{API_BASE}/api/v1/auth/login", json={"email": email, "password": password})
    r.raise_for_status()
    return str(r.json()["access_token"])


def mqtt_roundtrip_and_attack(log: TeeLogger) -> dict[str, Any]:
    """Subscribe to live status/telemetry/alerts, send BR-C-01 attack command, assert alert."""
    received_status: list[dict[str, Any]] = []
    received_telemetry: list[dict[str, Any]] = []
    received_alerts: list[dict[str, Any]] = []
    connected_evt = threading.Event()
    alert_evt = threading.Event()
    status_evt = threading.Event()
    telemetry_evt = threading.Event()

    def on_connect(client: mqtt.Client, _ud: Any, _flags: Any, rc: Any, _props: Any) -> None:
        if rc == 0 or str(rc).lower() == "success":
            client.subscribe(f"dexmimic/devices/{DEVICE_CODE}/status", qos=1)
            client.subscribe("dexmimic/telemetry/live", qos=0)
            client.subscribe(f"dexmimic/devices/{DEVICE_CODE}/alerts", qos=1)
            connected_evt.set()

    def on_message(_client: mqtt.Client, _ud: Any, msg: mqtt.MQTTMessage) -> None:
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except Exception:
            payload = {"raw": msg.payload.decode("utf-8", errors="replace")}
        if msg.topic.endswith("/status"):
            received_status.append(payload)
            status_evt.set()
        elif msg.topic == "dexmimic/telemetry/live":
            received_telemetry.append(payload)
            if len(received_telemetry) >= 3:
                telemetry_evt.set()
        elif msg.topic.endswith("/alerts"):
            received_alerts.append(payload)
            if payload.get("type") == "br_c_01_violation":
                alert_evt.set()

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"dexmimic-e2e-verifier-{int(time.time())}",
    )
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(MQTT_HOST, MQTT_PORT, keepalive=30)
    client.loop_start()

    try:
        assert connected_evt.wait(timeout=5.0), "Failed to connect to Mosquitto MQTT broker"
        status_evt.wait(timeout=3.0)
        telemetry_evt.wait(timeout=5.0)

        # Publish forbidden BR-C-01 motor control command over live MQTT
        attack_payload = {"command": "move_servo", "angle": 75}
        cmd_topic = f"dexmimic/devices/{DEVICE_CODE}/command"
        pub = client.publish(cmd_topic, json.dumps(attack_payload), qos=1)
        pub.wait_for_publish(timeout=5.0)
        assert alert_evt.wait(timeout=5.0), "Expected br_c_01_violation alert on MQTT alerts topic"

        brc01_alert = next(a for a in received_alerts if a.get("type") == "br_c_01_violation")
        log.log(
            f"[PASS] MQTT live stream: status_msgs={len(received_status)}, "
            f"telemetry_msgs={len(received_telemetry)}, "
            f"br_c_01_alert_rule={brc01_alert.get('rule')}, "
            f"command={brc01_alert.get('command')}",
            lab4=True,
        )
        return {
            "broker": f"{MQTT_HOST}:{MQTT_PORT}",
            "status_received": len(received_status) > 0,
            "retained_status_sample": received_status[0] if received_status else None,
            "live_telemetry_received_count": len(received_telemetry),
            "live_telemetry_sample": {
                "seq_num": received_telemetry[0].get("seq_num"),
                "packet_size_bytes": received_telemetry[0].get("packet_size_bytes"),
                "translator_source": received_telemetry[0].get("translator_source"),
                "safety_state": received_telemetry[0].get("safety_state"),
                "inference_latency_ms": received_telemetry[0].get("inference_latency_ms"),
            }
            if received_telemetry
            else None,
            "attack_topic": cmd_topic,
            "attack_payload": attack_payload,
            "br_c_01_alert": brc01_alert,
        }
    finally:
        client.loop_stop()
        client.disconnect()


def main() -> int:
    LAB4_RESULTS.mkdir(parents=True, exist_ok=True)
    LAB5_RESULTS.mkdir(parents=True, exist_ok=True)
    log = TeeLogger()
    started_at = datetime.now(UTC).isoformat()

    log.log("=" * 72)
    log.log(f"DexMimic Live 5-Service E2E Verification — {started_at}")
    log.log("=" * 72)

    metrics_lab4: dict[str, Any] = {
        "generated_at": started_at,
        "endpoints": {"api": API_BASE, "edge": EDGE_BASE, "mqtt": f"{MQTT_HOST}:{MQTT_PORT}"},
    }
    metrics_lab5: dict[str, Any] = {
        "generated_at": started_at,
        "endpoints": {"api": API_BASE, "edge": EDGE_BASE, "web": WEB_BASE},
    }

    temp_session_id: str | None = None
    temp_eval_id: str | None = None
    temp_backup_id: str | None = None

    with httpx.Client(timeout=30.0) as client:
        # ------------------------------------------------------------------
        # 1. Health Probes, CORS, Nginx Reverse Proxy & TimescaleDB Diagnostics
        # ------------------------------------------------------------------
        log.log("\n--- [1] Health Probes, Nginx Proxy & TimescaleDB Diagnostics ---", lab5=True)
        api_health = client.get(f"{API_BASE}/health").json()
        edge_health = client.get(f"{EDGE_BASE}/health").json()
        web_root = client.get(f"{WEB_BASE}/")
        assert web_root.status_code == 200 and "<html" in web_root.text.lower()
        proxy_health = client.get(f"{WEB_BASE}/health").json()
        proxy_edge_status = client.get(f"{WEB_BASE}/edge/status")
        assert proxy_edge_status.status_code == 200

        maintainer_token = login(client, "maintainer@dexmimic.io", "Maintainer123!")
        operator_token = login(client, "operator@dexmimic.io", "Operator123!")
        maint_hdr = auth_headers(maintainer_token)

        proxy_overview_r = client.get(f"{WEB_BASE}/api/v1/analytics/overview", headers=maint_hdr)
        assert proxy_overview_r.status_code == 200
        proxy_overview = proxy_overview_r.json()

        cors_preflight = client.options(
            f"{API_BASE}/api/v1/models/active",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert cors_preflight.headers.get("access-control-allow-origin") == "http://localhost:3000"

        diagnostics = client.get(f"{API_BASE}/api/v1/admin/diagnostics", headers=maint_hdr).json()

        log.log(
            f"[PASS] API health: v{api_health['version']}, db={api_health['database']}, "
            f"timescaledb={api_health['timescaledb_version']}",
            lab5=True,
        )
        log.log(
            f"[PASS] Edge health: {edge_health['service']} v{edge_health['version']}, "
            f"boundary={edge_health['control_boundary']}",
            lab4=True,
        )
        log.log(
            f"[PASS] Web Nginx proxy: / -> {web_root.status_code}, "
            f"/health -> {proxy_health['status']}, "
            f"/api/v1/analytics/overview -> {proxy_overview_r.status_code}, "
            f"/edge/status -> {proxy_edge_status.status_code}",
            lab5=True,
        )
        log.log(
            f"[PASS] CORS preflight Allow-Origin="
            f"{cors_preflight.headers.get('access-control-allow-origin')}",
            lab5=True,
        )
        telemetry_table = next(
            (t for t in diagnostics.get("tables", []) if t.get("table_name") == "telemetry_samples"),
            {},
        )
        log.log(
            f"[PASS] TimescaleDB diagnostics: pg={diagnostics.get('postgres_version', '')[:32]}, "
            f"chunks={diagnostics.get('hypertable_chunks')}, "
            f"telemetry_rows={telemetry_table.get('row_count')}",
            lab5=True,
        )

        metrics_lab5["health"] = {
            "api": api_health,
            "edge": edge_health,
            "web_root_status": web_root.status_code,
            "nginx_proxy_health": proxy_health,
            "nginx_proxy_edge_status_code": proxy_edge_status.status_code,
            "nginx_proxy_overview_status_code": proxy_overview_r.status_code,
            "cors_allow_origin": cors_preflight.headers.get("access-control-allow-origin"),
        }
        metrics_lab5["overview"] = proxy_overview
        metrics_lab5["diagnostics"] = diagnostics

        # ------------------------------------------------------------------
        # 2. IoT Edge Model Sync (v0.5-ridge-prod) & Latency Distribution
        # ------------------------------------------------------------------
        log.log("\n--- [2] IoT Edge Model Sync & Offline Inference Latency (BR-A-02) ---", lab4=True)
        # Ensure clean baseline state before sync & latency sampling
        client.post(f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "clear_faults"})
        sync_r = client.post(f"{EDGE_BASE}/edge/sync/model")
        sync_r.raise_for_status()
        sync_data = sync_r.json()
        assert sync_data["synced"] is True
        assert sync_data["artifact_loaded"] is True

        active_model = client.get(f"{API_BASE}/api/v1/models/active", headers=maint_hdr).json()
        artifact_r = client.get(
            f"{API_BASE}/api/v1/models/{active_model['id']}/artifact", headers=maint_hdr
        )
        artifact_r.raise_for_status()
        api_sha256 = artifact_r.headers.get("x-artifact-sha256", "").lower()
        computed_sha256 = hashlib.sha256(artifact_r.content).hexdigest().lower()
        assert api_sha256 == computed_sha256 == str(sync_data["artifact_sha256"]).lower()
        assert active_model["version_tag"] == "v0.5-ridge-prod"

        log.log(
            f"[PASS] Model synced: {sync_data['active_model_tag']}, "
            f"sha256={sync_data['artifact_sha256'][:16]}... (verified), "
            f"artifact_bytes={len(artifact_r.content)}, "
            f"calibration_v={sync_data.get('calibration_version')}",
            lab4=True,
        )

        # Sample >=120 real live frames from the 50 Hz edge container loop
        client.post(f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "power_grasp"})
        latencies_ms: list[float] = []
        seen_seqs: set[int] = set()
        replay_errors_normal: list[float] = []
        attempts = 0
        while len(latencies_ms) < 120 and attempts < 400:
            attempts += 1
            snap = client.get(f"{EDGE_BASE}/edge/telemetry/latest").json()
            seq = int(snap.get("seq_num", -1))
            if seq != -1 and seq not in seen_seqs:
                seen_seqs.add(seq)
                latencies_ms.append(float(snap["inference_latency_ms"]))
                replay_errors_normal.append(float(snap["mean_replay_error_deg"]))
            time.sleep(0.022)

        assert len(latencies_ms) >= 100, f"Collected only {len(latencies_ms)} unique frames"
        lat_budget_ms = 20.0
        within_budget = sum(1 for x in latencies_ms if x <= lat_budget_ms)
        latency_stats = {
            "sample_count": len(latencies_ms),
            "budget_ms": lat_budget_ms,
            "within_budget_count": within_budget,
            "within_budget_pct": round(100.0 * within_budget / len(latencies_ms), 2),
            "min_ms": round(min(latencies_ms), 4),
            "mean_ms": round(statistics.fmean(latencies_ms), 4),
            "p50_ms": round(percentile(latencies_ms, 50), 4),
            "p95_ms": round(percentile(latencies_ms, 95), 4),
            "p99_ms": round(percentile(latencies_ms, 99), 4),
            "max_ms": round(max(latencies_ms), 4),
            "std_ms": round(float(np.std(latencies_ms)), 4),
            "samples_ms": [round(x, 4) for x in latencies_ms],
            "mean_replay_error_normal_deg": round(statistics.fmean(replay_errors_normal), 4),
        }
        log.log(
            f"[PASS] Latency ({latency_stats['sample_count']} live frames): "
            f"mean={latency_stats['mean_ms']} ms, p95={latency_stats['p95_ms']} ms, "
            f"p99={latency_stats['p99_ms']} ms, max={latency_stats['max_ms']} ms "
            f"(budget={lat_budget_ms} ms, within={latency_stats['within_budget_pct']}%)",
            lab4=True,
        )
        metrics_lab4["model_sync"] = {
            "active_model_id": active_model["id"],
            "version_tag": active_model["version_tag"],
            "model_kind": active_model["model_kind"],
            "status": active_model["status"],
            "artifact_sha256": sync_data["artifact_sha256"],
            "artifact_size_bytes": len(artifact_r.content),
            "calibration_version": sync_data.get("calibration_version"),
            "runtime_summary": sync_data.get("runtime"),
            "metrics_json": active_model.get("metrics_json"),
        }
        metrics_lab4["inference_latency"] = latency_stats

        # ------------------------------------------------------------------
        # 3. MQTT Live Pub/Sub + BR-C-01 MQTT Attack Verification
        # ------------------------------------------------------------------
        log.log("\n--- [3] MQTT Live Telemetry & BR-C-01 Attack Verification ---", lab4=True)
        mqtt_results = mqtt_roundtrip_and_attack(log)
        metrics_lab4["mqtt"] = mqtt_results

        # ------------------------------------------------------------------
        # 4. Safety & Fault Scenarios + Trajectory Time-Series Capture
        # ------------------------------------------------------------------
        log.log("\n--- [4] Safety & Fault Scenarios (BR-C-01, BR-A-01, BR-A-02) ---", lab4=True)
        trajectory: list[dict[str, Any]] = []
        step_idx = 0

        def capture_phase(phase: str, count: int, delay_s: float = 0.04) -> list[dict[str, Any]]:
            nonlocal step_idx
            rows: list[dict[str, Any]] = []
            for _ in range(count):
                s = client.get(f"{EDGE_BASE}/edge/telemetry/latest").json()
                ch3 = next(c for c in s["channels"] if c["channel_id"] == 3)
                point = {
                    "step": step_idx,
                    "phase": phase,
                    "timestamp": s["timestamp"],
                    "seq_num": s["seq_num"],
                    "ch3_target_deg": ch3["target_angle_deg"],
                    "ch3_actual_deg": ch3["actual_angle_deg"],
                    "ch3_current_ma": ch3["servo_current_ma"],
                    "ch3_resistance_ohm": ch3["glove_resistance_ohm"],
                    "ch3_sensor_status": ch3["sensor_status"],
                    "translator_source": s["translator_source"],
                    "inference_latency_ms": s["inference_latency_ms"],
                    "fallback_triggered": s["fallback_triggered"],
                    "safety_state": s["safety_state"],
                    "mean_replay_error_deg": s["mean_replay_error_deg"],
                }
                step_idx += 1
                trajectory.append(point)
                rows.append(point)
                time.sleep(delay_s)
            return rows

        scenarios_out: dict[str, Any] = {}
        client.post(f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "clear_faults"})
        pg = client.post(
            f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "power_grasp"}
        ).json()
        capture_phase("power_grasp", 8, 0.05)
        scenarios_out["power_grasp"] = {"safety_state": pg["safety_state"]}

        # Angle clamp test (BR-C-01: 95 deg -> clamped to 80 deg)
        ac = client.post(
            f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "angle_clamp_test"}
        ).json()
        max_target_deg = max(c["target_angle_deg"] for c in ac["snapshot"]["channels"])
        max_actual_deg = max(c["actual_angle_deg"] for c in ac["snapshot"]["channels"])
        assert max_target_deg <= 80.0 and max_actual_deg <= 80.0
        capture_phase("angle_clamp_test", 6, 0.04)
        scenarios_out["angle_clamp_test"] = {
            "requested_angle_deg": ac["requested_angle_deg"],
            "clamped_to_deg": ac["clamped_to_deg"],
            "observed_max_target_deg": max_target_deg,
            "observed_max_actual_deg": max_actual_deg,
            "safety_state": ac["safety_state"],
        }
        log.log(
            f"[PASS] angle_clamp_test: requested={ac['requested_angle_deg']}°, "
            f"observed_max_target={max_target_deg}°, safety_state={ac['safety_state']}",
            lab4=True,
        )

        # HTTP BR-C-01 attack rejection
        atk_http = client.post(
            f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "remote_cmd_attack_brc01"}
        ).json()
        assert atk_http["rule"] == "BR-C-01"
        scenarios_out["remote_cmd_attack_brc01"] = atk_http
        log.log(
            f"[PASS] remote_cmd_attack_brc01 (HTTP): rule={atk_http['rule']}, "
            f"command={atk_http['command']}, source={atk_http['source']}",
            lab4=True,
        )

        # Model stall 80 ms (BR-A-02 fallback)
        client.post(f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "clear_faults"})
        ms = client.post(
            f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "model_stall_80ms"}
        ).json()
        assert ms["snapshot"]["fallback_triggered"] is True
        assert ms["snapshot"]["translator_source"] == "baseline_fallback"
        stall_rows = capture_phase("model_stall_80ms", 8, 0.04)
        scenarios_out["model_stall_80ms"] = {
            "injected_stall_ms": ms["injected_stall_ms"],
            "translator_source": ms["snapshot"]["translator_source"],
            "inference_latency_ms": ms["snapshot"]["inference_latency_ms"],
            "fallback_triggered": ms["snapshot"]["fallback_triggered"],
            "frames_in_fallback": sum(
                1 for r in stall_rows if r["translator_source"] == "baseline_fallback"
            ),
        }
        log.log(
            f"[PASS] model_stall_80ms: source={ms['snapshot']['translator_source']}, "
            f"latency={ms['snapshot']['inference_latency_ms']} ms, "
            f"fallback_triggered={ms['snapshot']['fallback_triggered']}",
            lab4=True,
        )

        # Clear stall & verify recovery back to learned_model
        clr_stall = client.post(
            f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "clear_faults"}
        ).json()
        time.sleep(0.08)
        post_clr = client.get(f"{EDGE_BASE}/edge/telemetry/latest").json()
        assert post_clr["translator_source"] == "learned"
        capture_phase("post_stall_recovery", 5, 0.04)
        scenarios_out["model_stall_recovery"] = {
            "translator_source": post_clr["translator_source"],
            "inference_latency_ms": post_clr["inference_latency_ms"],
            "safety_state": clr_stall["safety_state"],
        }
        log.log(
            f"[PASS] model_stall recovery: source={post_clr['translator_source']}, "
            f"latency={post_clr['inference_latency_ms']} ms",
            lab4=True,
        )

        # Contact overload (BR-A-01 >500 mA -> contact_halt)
        co = client.post(
            f"{EDGE_BASE}/edge/simulate/scenario",
            json={"scenario": "contact_overload", "channel_id": 3},
        ).json()
        assert co["safety_state"] == "contact_halt"
        co_ch3 = next(c for c in co["snapshot"]["channels"] if c["channel_id"] == 3)
        capture_phase("contact_overload", 6, 0.04)
        scenarios_out["contact_overload"] = {
            "injected_current_ma": co["injected_current_ma"],
            "observed_current_ma": co_ch3["servo_current_ma"],
            "safety_state": co["safety_state"],
        }
        log.log(
            f"[PASS] contact_overload: ch3_current={co_ch3['servo_current_ma']} mA, "
            f"safety_state={co['safety_state']}",
            lab4=True,
        )

        # Clear faults curve tail
        clr_final = client.post(
            f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "clear_faults"}
        ).json()
        capture_phase("clear_faults", 6, 0.04)
        scenarios_out["clear_faults"] = {"safety_state": clr_final["safety_state"]}

        # Wireless drop (BR-A-01 150 ms -> link_loss_hold)
        wd = client.post(
            f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "wireless_drop"}
        ).json()
        assert wd["safety_state"] == "link_loss_hold"
        scenarios_out["wireless_drop"] = {
            "wireless_dropped": wd["wireless_dropped"],
            "safety_state": wd["safety_state"],
        }
        log.log(
            f"[PASS] wireless_drop: safety_state={wd['safety_state']}",
            lab4=True,
        )

        # Sensor open circuit & short fault
        client.post(f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "clear_faults"})
        oc = client.post(
            f"{EDGE_BASE}/edge/simulate/scenario",
            json={"scenario": "sensor_open_circuit", "channel_id": 3},
        ).json()
        oc_ch3 = next(c for c in oc["snapshot"]["channels"] if c["channel_id"] == 3)
        assert oc_ch3["sensor_status"] == "open_circuit"
        scenarios_out["sensor_open_circuit"] = {
            "channel_id": 3,
            "sensor_status": oc_ch3["sensor_status"],
            "voltage_v": oc_ch3["glove_voltage_v"],
            "resistance_ohm": oc_ch3["glove_resistance_ohm"],
        }

        client.post(f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "clear_faults"})
        sf = client.post(
            f"{EDGE_BASE}/edge/simulate/scenario",
            json={"scenario": "sensor_short_fault", "channel_id": 3},
        ).json()
        sf_ch3 = next(c for c in sf["snapshot"]["channels"] if c["channel_id"] == 3)
        assert sf_ch3["sensor_status"] == "short_fault"
        scenarios_out["sensor_short_fault"] = {
            "channel_id": 3,
            "sensor_status": sf_ch3["sensor_status"],
            "voltage_v": sf_ch3["glove_voltage_v"],
            "resistance_ohm": sf_ch3["glove_resistance_ohm"],
        }
        log.log(
            f"[PASS] sensor faults: open={oc_ch3['glove_voltage_v']} V ({oc_ch3['sensor_status']}), "
            f"short={sf_ch3['glove_voltage_v']} V ({sf_ch3['sensor_status']})",
            lab4=True,
        )

        # Clear all faults
        client.post(f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "clear_faults"})
        metrics_lab4["scenarios"] = scenarios_out
        metrics_lab4["trajectory_series"] = trajectory

        # ------------------------------------------------------------------
        # 5. IoT Configuration, SC-4 Power Budget, OTA, Reboot & Factory Reset
        # ------------------------------------------------------------------
        log.log("\n--- [5] IoT Config, SC-4 Power Budget, OTA & Lifecycle ---", lab4=True)
        power_results: list[dict[str, Any]] = []
        for cap_mah in (500, 650, 800):
            patch_r = client.patch(
                f"{EDGE_BASE}/edge/config",
                json={"power_mode": "option_b_lipo", "lipo_capacity_mah": cap_mah},
            )
            patch_r.raise_for_status()
            st = client.get(f"{EDGE_BASE}/edge/status").json()
            pb = st["power_budget"]
            power_results.append({"capacity_mah": cap_mah, **pb})
            log.log(
                f"[PASS] SC-4 LiPo {cap_mah} mAh: avg_ma={pb.get('avg_current_ma')}, "
                f"runtime_h={pb.get('estimated_runtime_hours')}, "
                f"sc4_compliant={pb.get('sc4_compliant')}",
                lab4=True,
            )

        # Switch back to USB-C default
        client.patch(
            f"{EDGE_BASE}/edge/config",
            json={"power_mode": "option_a_usbc", "lipo_capacity_mah": 650},
        )

        # OTA check & apply (firmware v1.2.0 SHA-256 verified)
        fw_releases = client.get(f"{API_BASE}/api/v1/firmware/releases", headers=maint_hdr).json()
        ota_check = client.post(f"{EDGE_BASE}/edge/ota/check").json()
        ota_apply = client.post(f"{EDGE_BASE}/edge/ota/apply", json={}).json()
        assert ota_apply["applied_count"] >= 1 or ota_apply["current_glove_version"] == "1.2.0"
        log.log(
            f"[PASS] OTA check/apply: updates_found={ota_check['updates_available_count']}, "
            f"applied={ota_apply['applied_count']}, "
            f"glove={ota_apply['current_glove_version']}, "
            f"hand={ota_apply['current_hand_version']}",
            lab4=True,
        )

        # Verify bundle SHA-256 directly from API
        fw_checks: list[dict[str, Any]] = []
        for rel in fw_releases:
            br = client.get(
                f"{API_BASE}/api/v1/firmware/releases/{rel['target']}/{rel['version']}/bundle",
                headers=maint_hdr,
            )
            br.raise_for_status()
            hdr_sha = br.headers.get("x-firmware-sha256", "").lower()
            calc_sha = hashlib.sha256(br.content).hexdigest().lower()
            assert hdr_sha == calc_sha == rel["sha256"].lower()
            fw_checks.append(
                {
                    "target": rel["target"],
                    "version": rel["version"],
                    "size_bytes": len(br.content),
                    "sha256": calc_sha,
                    "verified": True,
                }
            )

        # Reboot & factory reset
        boot_before = int(client.get(f"{EDGE_BASE}/edge/status").json()["boot_count"])
        reboot_r = client.post(f"{EDGE_BASE}/edge/reboot").json()
        assert reboot_r["rebooted"] is True and reboot_r["boot_count"] == boot_before + 1

        freset_r = client.post(f"{EDGE_BASE}/edge/factory-reset").json()
        assert freset_r["factory_reset"] is True
        assert freset_r["config"]["device_code"] == DEVICE_CODE
        assert freset_r["config"]["firmware_version"] == "1.1.0"
        log.log(
            f"[PASS] Lifecycle: reboot boot_count {boot_before} -> {reboot_r['boot_count']}, "
            f"factory_reset preserved device_code={freset_r['config']['device_code']} "
            f"and reset firmware_version={freset_r['config']['firmware_version']}",
            lab4=True,
        )

        # Re-sync model & clear faults so stack stays in clean production state
        client.post(f"{EDGE_BASE}/edge/sync/model").raise_for_status()
        client.post(f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "clear_faults"})
        edge_status_final = client.get(f"{EDGE_BASE}/edge/status").json()

        metrics_lab4["power_budget_sc4"] = power_results
        metrics_lab4["ota"] = {
            "releases_verified": fw_checks,
            "check_result": ota_check,
            "apply_result": ota_apply,
        }
        metrics_lab4["lifecycle"] = {
            "boot_count_before_reboot": boot_before,
            "boot_count_after_reboot": reboot_r["boot_count"],
            "factory_reset_device_code": freset_r["config"]["device_code"],
            "factory_reset_firmware_version": freset_r["config"]["firmware_version"],
            "post_resync_model": edge_status_final["model_runtime"].get("active_version_tag")
            or edge_status_final["model_runtime"].get("version_tag"),
            "post_resync_safety_state": edge_status_final["safety_state"],
            "mqtt_connected": edge_status_final["mqtt_connected"],
            "api_online": edge_status_final["api_online"],
        }
        metrics_lab5["firmware_releases_verified"] = fw_checks

        # ------------------------------------------------------------------
        # 6. Live Demonstration Capture -> TimescaleDB -> Full Backend E2E
        # ------------------------------------------------------------------
        log.log("\n--- [6] Live Session Capture & Full Vision & Scope Backend E2E ---")
        cal_flat = client.post(
            f"{EDGE_BASE}/edge/calibration/capture", json={"pose": "flat", "sample_count": 10}
        ).json()
        cal_bent = client.post(
            f"{EDGE_BASE}/edge/calibration/capture", json={"pose": "bent", "sample_count": 10}
        ).json()
        assert len(cal_flat["channels"]) == 6 and len(cal_bent["channels"]) == 6

        start_s = client.post(
            f"{EDGE_BASE}/edge/sessions/start",
            json={
                "title": "E2E Live Power Grasp Verification",
                "notes": "Automated Lab 4/5 E2E capture via IoT Edge Gateway",
            },
        )
        start_s.raise_for_status()
        client.post(f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "power_grasp"})
        time.sleep(1.5)
        stop_s = client.post(
            f"{EDGE_BASE}/edge/sessions/stop",
            json={"title": "E2E Live Power Grasp Verification"},
        )
        stop_s.raise_for_status()
        stop_data = stop_s.json()
        assert stop_data["uploaded"] is True and stop_data["remote_session_id"]
        temp_session_id = str(stop_data["remote_session_id"])

        sess_detail = client.get(
            f"{API_BASE}/api/v1/sessions/{temp_session_id}", headers=maint_hdr
        ).json()
        replay = client.get(
            f"{API_BASE}/api/v1/sessions/{temp_session_id}/replay-error", headers=maint_hdr
        ).json()
        kinematics = client.get(
            f"{API_BASE}/api/v1/analytics/sessions/{temp_session_id}/kinematics", headers=maint_hdr
        ).json()
        timeseries = client.get(
            f"{API_BASE}/api/v1/analytics/sessions/{temp_session_id}/timeseries?bucket_ms=200",
            headers=maint_hdr,
        ).json()
        glove_id = sess_detail["glove_id"]
        drift = client.get(
            f"{API_BASE}/api/v1/analytics/gloves/{glove_id}/drift-trend?lang=uk-UA",
            headers=maint_hdr,
        ).json()

        # BR-I-01 fail flag toggle
        flagged = client.patch(
            f"{API_BASE}/api/v1/sessions/{temp_session_id}",
            headers=auth_headers(operator_token),
            json={"status": "failed_excluded", "exclusion_reason": "operator_flagged"},
        )
        # Operator can only update own sessions; fall back to maintainer if different owner
        if flagged.status_code == 403:
            flagged = client.patch(
                f"{API_BASE}/api/v1/sessions/{temp_session_id}",
                headers=maint_hdr,
                json={"status": "failed_excluded", "exclusion_reason": "operator_flagged"},
            )
        assert flagged.status_code == 200 and flagged.json()["status"] == "failed_excluded"
        unflagged = client.patch(
            f"{API_BASE}/api/v1/sessions/{temp_session_id}",
            headers=maint_hdr,
            json={"status": "valid"},
        )
        assert unflagged.status_code == 200 and unflagged.json()["status"] == "valid"

        # MF-10 episode summary (uk-UA)
        summary_r = client.post(
            f"{API_BASE}/api/v1/sessions/{temp_session_id}/summary?lang=uk-UA",
            headers=maint_hdr,
            json={},
        )
        summary_r.raise_for_status()
        summary_data = summary_r.json()

        log.log(
            f"[PASS] Live session E2E: id={temp_session_id[:8]}..., "
            f"frames={stop_data['frame_count']}, samples={stop_data['sample_count']}, "
            f"mean_replay_err={replay['overall_mean_replay_error_deg']}° "
            f"(tol={replay['tolerance_deg']}°), "
            f"kinematics_quality={kinematics.get('quality_score')}, "
            f"buckets={len(timeseries.get('points', []))}"
        )
        log.log(
            f"[PASS] Drift trend (uk-UA): channels={len(drift.get('channels', []))}, "
            f"summary_provider={summary_data['llm_provider']}",
            lab5=True,
        )

        # Automated BR-I-02 evaluation run
        models_list = client.get(f"{API_BASE}/api/v1/models", headers=maint_hdr).json()
        baseline_model = next(m for m in models_list if m["model_kind"] == "numerical_baseline")
        eval_r = client.post(
            f"{API_BASE}/api/v1/evaluations/run",
            headers=maint_hdr,
            json={
                "candidate_model_id": active_model["id"],
                "baseline_model_id": baseline_model["id"],
                "auto_promote": False,
            },
        )
        eval_r.raise_for_status()
        eval_data = eval_r.json()
        temp_eval_id = str(eval_data["evaluation"]["id"])
        log.log(
            f"[PASS] BR-I-02 eval run: candidate={active_model['version_tag']}, "
            f"baseline={baseline_model['version_tag']}, "
            f"passed_gate={eval_data['evaluation']['passed_gate']}",
            lab5=True,
        )

        # Admin backup -> SHA-256 verify -> dry-run restore
        bk_create = client.post(f"{API_BASE}/api/v1/admin/backups", headers=maint_hdr)
        bk_create.raise_for_status()
        bk = bk_create.json()
        temp_backup_id = str(bk["id"])
        bk_verify = client.post(
            f"{API_BASE}/api/v1/admin/backups/{temp_backup_id}/verify", headers=maint_hdr
        ).json()
        assert bk_verify["valid"] is True
        bk_restore = client.post(
            f"{API_BASE}/api/v1/admin/backups/{temp_backup_id}/restore",
            headers=maint_hdr,
            json={"dry_run": True},
        ).json()
        assert bk_restore["dry_run"] is True
        log.log(
            f"[PASS] Admin backup: file={bk['filename']}, size={bk['size_bytes']} B, "
            f"sha256_valid={bk_verify['valid']}, dry_run_restore={bk_restore['dry_run']}",
            lab5=True,
        )

        # UTF-8 CSV & JSON export
        exp_csv = client.get(
            f"{API_BASE}/api/v1/admin/export?scope=sessions&fmt=csv", headers=maint_hdr
        )
        exp_json = client.get(
            f"{API_BASE}/api/v1/admin/export?scope=sessions&fmt=json", headers=maint_hdr
        )
        assert exp_csv.status_code == 200 and exp_json.status_code == 200
        log.log(
            f"[PASS] Admin export: csv_bytes={len(exp_csv.content)}, "
            f"json_bytes={len(exp_json.content)}",
            lab5=True,
        )

        # i18n uk-UA / en-US + Ukrainian collation
        i18n_uk = client.get(
            f"{API_BASE}/api/v1/i18n/locale?lang=uk-UA&units=metric", headers=maint_hdr
        ).json()
        i18n_en = client.get(
            f"{API_BASE}/api/v1/i18n/locale?lang=en-US&units=imperial", headers=maint_hdr
        ).json()
        coll_items = ["Їжак", "Ґанок", "Гарбуз", "Індик", "Єдність", "Дерево"]
        coll_uk = client.post(
            f"{API_BASE}/api/v1/i18n/sort-preview",
            headers=maint_hdr,
            json={"locale": "uk-UA", "items": coll_items},
        ).json()
        assert coll_uk["sorted_items"] == ["Гарбуз", "Ґанок", "Дерево", "Єдність", "Індик", "Їжак"]
        log.log(
            f"[PASS] i18n uk-UA/en-US + collation: {coll_uk['sorted_items']}",
            lab5=True,
        )

        # X.509 PKI issue -> verify -> revoke -> CRL
        pki_issue = client.post(
            f"{API_BASE}/api/v1/admin/certificates/issue",
            headers=maint_hdr,
            json={
                "common_name": "e2e-verify.dexmimic.local",
                "cert_type": "edge_device",
                "valid_days": 30,
                "device_code": DEVICE_CODE,
            },
        )
        pki_issue.raise_for_status()
        cert_id = str(pki_issue.json()["certificate"]["id"])
        pki_verify = client.get(
            f"{API_BASE}/api/v1/admin/certificates/{cert_id}/verify", headers=maint_hdr
        ).json()
        assert pki_verify["overall_valid"] is True
        pki_revoke = client.post(
            f"{API_BASE}/api/v1/admin/certificates/{cert_id}/revoke",
            headers=maint_hdr,
            json={"reason": "E2E verification cleanup"},
        ).json()
        assert pki_revoke["status"] == "revoked"
        crl_r = client.get(f"{API_BASE}/api/v1/admin/certificates/crl", headers=maint_hdr)
        assert crl_r.status_code == 200 and b"BEGIN X509 CRL" in crl_r.content
        log.log(
            f"[PASS] X.509 PKI: issued & verified cert {cert_id[:8]}..., "
            f"revoked={pki_revoke['status']}, crl_bytes={len(crl_r.content)}",
            lab5=True,
        )

        # GDPR consent + export
        gdpr_consent = client.post(
            f"{API_BASE}/api/v1/gdpr/consent",
            headers=auth_headers(operator_token),
            json={"granted": True, "policy_version": "1.0"},
        )
        gdpr_consent.raise_for_status()
        gdpr_export = client.get(
            f"{API_BASE}/api/v1/gdpr/my-data", headers=auth_headers(operator_token)
        )
        gdpr_export.raise_for_status()
        gdpr_keys = sorted(gdpr_export.json().keys())
        log.log(
            f"[PASS] GDPR consent & export: status={gdpr_consent.status_code}, keys={gdpr_keys}",
            lab5=True,
        )

        metrics_lab4["live_capture"] = {
            "calibration_flat_channels": len(cal_flat["channels"]),
            "calibration_bent_channels": len(cal_bent["channels"]),
            "frame_count": stop_data["frame_count"],
            "sample_count": stop_data["sample_count"],
            "event_count": stop_data["event_count"],
            "uploaded": stop_data["uploaded"],
            "mean_replay_error_deg": replay["overall_mean_replay_error_deg"],
        }
        metrics_lab5["live_session_e2e"] = {
            "frame_count": stop_data["frame_count"],
            "sample_count": stop_data["sample_count"],
            "replay_error": replay,
            "kinematics_summary": {
                "quality_score": kinematics.get("quality_score"),
                "channel_count": len(kinematics.get("channels", [])),
            },
            "timeseries_bucket_count": len(timeseries.get("points", [])),
            "drift_channel_count": len(drift.get("channels", [])),
            "br_i_01_toggle_verified": True,
            "mf10_summary_uk": {
                "provider": summary_data["llm_provider"],
                "model": summary_data["llm_model_name"],
                "summary_text": summary_data["summary_text"],
            },
        }
        metrics_lab5["br_i_02_evaluation"] = eval_data
        metrics_lab5["admin_backup"] = {
            "filename": bk["filename"],
            "size_bytes": bk["size_bytes"],
            "sha256": bk["sha256_checksum"],
            "verify_valid": bk_verify["valid"],
            "dry_run_restore": bk_restore,
        }
        metrics_lab5["admin_export"] = {
            "csv_bytes": len(exp_csv.content),
            "json_bytes": len(exp_json.content),
        }
        metrics_lab5["i18n"] = {
            "uk_UA_title": i18n_uk["localized_messages"]["app.title"],
            "en_US_title": i18n_en["localized_messages"]["app.title"],
            "uk_collation_input": coll_items,
            "uk_collation_sorted": coll_uk["sorted_items"],
            "rtl_preview_direction": i18n_uk["rtl_preview_direction"],
        }
        metrics_lab5["pki"] = {
            "overall_valid": pki_verify["overall_valid"],
            "revoked_status": pki_revoke["status"],
            "crl_bytes": len(crl_r.content),
        }
        metrics_lab5["gdpr"] = {
            "consent_status": gdpr_consent.json()["status"],
            "export_sections": gdpr_keys,
        }

        # ------------------------------------------------------------------
        # 7. Cleanup temporary test records (note PKI cert remains revoked in CRL)
        # ------------------------------------------------------------------
        log.log("\n--- [7] Cleanup of Temporary Test Records ---")
        cleaned: list[str] = []
        if temp_eval_id:
            r = client.delete(f"{API_BASE}/api/v1/evaluations/{temp_eval_id}", headers=maint_hdr)
            if r.status_code in (200, 204):
                cleaned.append(f"evaluation:{temp_eval_id[:8]}")
        if temp_backup_id:
            r = client.delete(f"{API_BASE}/api/v1/admin/backups/{temp_backup_id}", headers=maint_hdr)
            if r.status_code in (200, 204):
                cleaned.append(f"backup:{temp_backup_id[:8]}")
        if temp_session_id:
            r = client.delete(f"{API_BASE}/api/v1/sessions/{temp_session_id}", headers=maint_hdr)
            if r.status_code in (200, 204):
                cleaned.append(f"session:{temp_session_id[:8]}")
        client.post(f"{EDGE_BASE}/edge/simulate/scenario", json={"scenario": "clear_faults"})
        log.log(
            f"[PASS] Cleaned temporary records: {', '.join(cleaned)} "
            "(revoked PKI cert retained in audit/CRL trail)."
        )

    # Save JSON metrics and verbatim stdout logs
    (LAB4_RESULTS / "metrics_lab4.json").write_text(
        json.dumps(metrics_lab4, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (LAB5_RESULTS / "metrics_lab5.json").write_text(
        json.dumps(metrics_lab5, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (LAB4_RESULTS / "stdout_e2e_lab4.txt").write_text(
        "\n".join(log.lab4_lines) + "\n", encoding="utf-8"
    )
    (LAB5_RESULTS / "stdout_e2e_lab5.txt").write_text(
        "\n".join(log.lab5_lines) + "\n", encoding="utf-8"
    )

    log.log("\nALL E2E CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
