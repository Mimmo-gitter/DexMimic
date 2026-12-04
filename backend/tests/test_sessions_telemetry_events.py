from typing import Any

from httpx import AsyncClient


async def _bootstrap_session_prereqs(client: AsyncClient, actors: dict[str, Any]) -> dict[str, str]:
    mnt_h = actors["headers"]["maintainer"]
    op_h = actors["headers"]["operator"]
    res_h = actors["headers"]["researcher"]

    glove = (
        await client.post(
            "/api/v1/gloves",
            headers=mnt_h,
            json={"device_code": "GLOVE-SESS-01", "name": "Session Glove"},
        )
    ).json()
    hand = (
        await client.post(
            "/api/v1/hands",
            headers=mnt_h,
            json={
                "device_code": "HAND-SESS-01",
                "name": "Session Hand",
                "servo_brand": "feetech",
                "servo_model": "STS3215",
            },
        )
    ).json()
    cal = (
        await client.post(
            "/api/v1/calibrations",
            headers=op_h,
            json={
                "glove_id": glove["id"],
                "profile_name": "Session Cal",
                "channels": [
                    {"channel_id": cid, "flat_adc_raw": 14042, "bent_adc_raw": 20412}
                    for cid in range(1, 7)
                ],
            },
        )
    ).json()
    model = (
        await client.post(
            "/api/v1/models",
            headers=res_h,
            json={
                "version_tag": "baseline-test-v1",
                "model_kind": "numerical_baseline",
                "architecture": "piecewise_linear",
                "artifact_format": "builtin",
                "status": "released",
                "is_active": True,
            },
        )
    ).json()
    return {
        "glove_id": glove["id"],
        "hand_id": hand["id"],
        "calibration_id": cal["id"],
        "model_id": model["id"],
    }


async def test_session_telemetry_replay_error_and_events(
    client: AsyncClient,
    actors: dict[str, Any],
) -> None:
    prereqs = await _bootstrap_session_prereqs(client, actors)
    op_h = actors["headers"]["operator"]
    res_h = actors["headers"]["researcher"]

    # Create demonstration session
    sess_resp = await client.post(
        "/api/v1/sessions",
        headers=op_h,
        json={
            **prereqs,
            "title": "BR-COMP-01 Verification Trial",
            "sampling_rate_hz": 50,
            "dataset_split": "train",
            "started_at": "2026-11-26T10:00:00Z",
            "ended_at": "2026-11-26T10:00:10Z",
        },
    )
    assert sess_resp.status_code == 201
    sid = sess_resp.json()["id"]
    assert sess_resp.json()["duration_sec"] == 10.0

    # Reject timestamp outside session bounds
    bad_ts = await client.post(
        f"/api/v1/sessions/{sid}/telemetry",
        headers=op_h,
        json={
            "samples": [
                {
                    "recorded_at": "2026-11-26T10:05:00Z",
                    "channel_id": 1,
                    "glove_adc_raw": 15000,
                    "glove_calibrated_norm": 0.2,
                    "target_angle_deg": 20.0,
                    "actual_angle_deg": 18.0,
                    "servo_current_ma": 120.0,
                    "servo_load_pct": 15.0,
                }
            ]
        },
    )
    assert bad_ts.status_code == 422

    # Ingest batch including VNS BR-COMP-01 example (|62 - 55| = 7.0) + open & short sensor faults
    batch = await client.post(
        f"/api/v1/sessions/{sid}/telemetry",
        headers=op_h,
        json={
            "samples": [
                {
                    "recorded_at": "2026-11-26T10:00:01Z",
                    "channel_id": 1,
                    "glove_adc_raw": 17731,
                    "glove_calibrated_norm": 0.50,
                    "target_angle_deg": 62.0,
                    "actual_angle_deg": 55.0,
                    "servo_current_ma": 200.0,
                    "servo_load_pct": 25.0,
                },
                {
                    "recorded_at": "2026-11-26T10:00:02Z",
                    "channel_id": 1,
                    "glove_adc_raw": 26400,  # 3.30 V -> open_circuit fault
                    "glove_calibrated_norm": 1.0,
                    "target_angle_deg": 40.0,
                    "actual_angle_deg": 37.0,
                    "servo_current_ma": 150.0,
                    "servo_load_pct": 18.0,
                },
                {
                    "recorded_at": "2026-11-26T10:00:02Z",
                    "channel_id": 2,
                    "glove_adc_raw": 0,  # 0.00 V -> short_fault
                    "glove_calibrated_norm": 0.0,
                    "target_angle_deg": 10.0,
                    "actual_angle_deg": 8.0,
                    "servo_current_ma": 100.0,
                    "servo_load_pct": 10.0,
                },
            ]
        },
    )
    assert batch.status_code == 201
    bdata = batch.json()
    assert bdata["inserted_count"] == 3
    assert bdata["detected_fault_samples"] == 2
    assert bdata["batch_mean_replay_error_deg"] == 4.0  # (7 + 3 + 2) / 3
    assert bdata["auto_flagged_excluded"] is False

    # Query telemetry and verify derived fields
    t_resp = await client.get(f"/api/v1/sessions/{sid}/telemetry", headers=res_h)
    assert t_resp.status_code == 200
    samples = t_resp.json()
    assert len(samples) == 3
    assert samples[0]["replay_error_deg"] == 7.0
    assert samples[0]["sensor_status"] == "ok"
    assert samples[1]["sensor_status"] == "open_circuit"
    assert samples[1]["glove_resistance_ohm"] is None
    assert samples[2]["sensor_status"] == "short_fault"

    # Replay error report per DoF (BR-COMP-01)
    rep = (await client.get(f"/api/v1/sessions/{sid}/replay-error", headers=res_h)).json()
    assert rep["total_samples"] == 3
    assert rep["overall_mean_replay_error_deg"] == 4.0
    assert rep["overall_max_replay_error_deg"] == 7.0
    assert rep["exceeds_tolerance"] is False
    assert len(rep["per_channel"]) == 2
    assert rep["per_channel"][0]["mean_replay_error_deg"] == 5.0  # (7 + 3) / 2

    # Log discrete fallback & contact halt events (BR-A-01, BR-A-02)
    ev = await client.post(
        f"/api/v1/sessions/{sid}/events",
        headers=op_h,
        json={
            "event_type": "fallback_interval",
            "occurred_at": "2026-11-26T10:00:03Z",
            "resolved_at": "2026-11-26T10:00:03.080Z",
            "measured_value": 80.0,
            "details": "80 ms model stall -> baseline fallback",
        },
    )
    assert ev.status_code == 201
    eid = ev.json()["id"]

    # Detail endpoint joins SQL view metrics + auto-detected electrical fault events + manual event
    detail = (await client.get(f"/api/v1/sessions/{sid}", headers=res_h)).json()
    assert detail["sample_count"] == 3
    assert detail["mean_replay_error_deg"] == 4.0
    assert len(detail["events"]) == 3
    assert {ev["event_type"] for ev in detail["events"]} == {
        "sensor_open_circuit",
        "sensor_short_fault",
        "fallback_interval",
    }

    # Delete event (researcher allowed)
    assert (
        await client.delete(f"/api/v1/sessions/{sid}/events/{eid}", headers=res_h)
    ).status_code == 204

    # High-error session triggers BR-I-01 auto-exclusion (mean error 18.0 > tolerance 10.0)
    bad_sess = (
        await client.post(
            "/api/v1/sessions",
            headers=op_h,
            json={
                **prereqs,
                "title": "Excessive Replay Error Trial",
                "started_at": "2026-11-26T11:00:00Z",
                "ended_at": "2026-11-26T11:00:05Z",
            },
        )
    ).json()
    high_err = await client.post(
        f"/api/v1/sessions/{bad_sess['id']}/telemetry",
        headers=op_h,
        json={
            "samples": [
                {
                    "recorded_at": "2026-11-26T11:00:01Z",
                    "channel_id": 3,
                    "glove_adc_raw": 19000,
                    "glove_calibrated_norm": 0.7,
                    "target_angle_deg": 70.0,
                    "actual_angle_deg": 52.0,  # 18.0 deg error > 10.0 deg tolerance
                    "servo_current_ma": 220.0,
                    "servo_load_pct": 30.0,
                }
            ]
        },
    )
    assert high_err.status_code == 201
    assert high_err.json()["auto_flagged_excluded"] is True

    flagged = (await client.get(f"/api/v1/sessions/{bad_sess['id']}", headers=op_h)).json()
    assert flagged["status"] == "failed_excluded"
    assert flagged["exclusion_reason"] == "replay_error_exceeded"
