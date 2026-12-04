import math
from datetime import UTC, datetime, timedelta
from typing import Any

from httpx import AsyncClient


def _build_coupled_samples(
    start: datetime,
    n_frames: int,
    amp: float,
    phase_offset: float,
) -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    prev_u = [0.0] * 6
    for step in range(n_frames):
        ts = (start + timedelta(milliseconds=step * 100)).isoformat()
        t_norm = step / max(n_frames - 1, 1)
        u_vec: list[float] = []
        for cid in range(1, 7):
            wave = 0.5 * (1.0 - math.cos(2.0 * math.pi * (t_norm + 0.04 * cid) + phase_offset))
            u_vec.append(round(min(1.0, max(0.0, amp * wave * (0.85 + 0.025 * cid))), 4))

        for idx in range(6):
            cid = idx + 1
            u_i = u_vec[idx]
            du_i = u_i - prev_u[idx]
            nbr = u_vec[min(5, idx + 1)]
            true_angle = 68.0 * (u_i**1.28) + 9.5 * u_i * nbr - 14.0 * du_i
            actual_deg = round(min(80.0, max(0.0, true_angle)), 2)
            target_deg = round(min(80.0, max(0.0, u_i * 78.0)), 2)
            samples.append(
                {
                    "recorded_at": ts,
                    "channel_id": cid,
                    "glove_adc_raw": int(14140 + u_i * (20480 - 14140)),
                    "glove_calibrated_norm": u_i,
                    "target_angle_deg": target_deg,
                    "actual_angle_deg": actual_deg,
                    "servo_current_ma": round(110.0 + u_i * 220.0, 1),
                    "servo_load_pct": round(12.0 + u_i * 30.0, 1),
                }
            )
        prev_u = u_vec
    return samples


async def test_lab3_ml_training_cv_eval_rollback_and_analytics(
    client: AsyncClient,
    actors: dict[str, Any],
) -> None:
    mnt_h = actors["headers"]["maintainer"]
    res_h = actors["headers"]["researcher"]
    op_h = actors["headers"]["operator"]

    glove = (
        await client.post(
            "/api/v1/gloves",
            headers=mnt_h,
            json={"device_code": "GLOVE-L3-01", "name": "Lab3 Glove"},
        )
    ).json()
    hand = (
        await client.post(
            "/api/v1/hands",
            headers=mnt_h,
            json={
                "device_code": "HAND-L3-01",
                "name": "Lab3 Hand",
                "servo_brand": "feetech",
                "servo_model": "STS3215",
                "max_angle_deg": "80.00",
                "max_speed_deg_s": "120.00",
                "max_current_ma": "800.00",
                "contact_current_threshold_ma": "500.00",
            },
        )
    ).json()

    # Create 3 sequential calibrations with progressive drift for OLS drift-trend analysis
    for idx, shift in enumerate((0, 220, 950)):
        r = await client.post(
            "/api/v1/calibrations",
            headers=op_h,
            json={
                "glove_id": glove["id"],
                "profile_name": f"Cal v{idx + 1}",
                "channels": [
                    {
                        "channel_id": cid,
                        "flat_adc_raw": 14042 + shift + cid * 10,
                        "bent_adc_raw": 20412 + shift // 2 + cid * 15,
                    }
                    for cid in range(1, 7)
                ],
            },
        )
        assert r.status_code == 201

    drift = await client.get(
        f"/api/v1/analytics/gloves/{glove['id']}/drift-trend?lang=uk-UA",
        headers=res_h,
    )
    assert drift.status_code == 200
    dbody = drift.json()
    assert dbody["profile_count"] == 3
    assert len(dbody["channels"]) == 6
    assert dbody["overall_verdict"] in ("recalibration_advised", "sensor_degraded")

    baseline = (
        await client.post(
            "/api/v1/models",
            headers=res_h,
            json={
                "version_tag": "baseline-v1.0",
                "model_kind": "numerical_baseline",
                "architecture": "piecewise_linear_v1",
                "artifact_format": "builtin",
                "status": "released",
                "is_active": True,
            },
        )
    ).json()

    cal_id = (
        await client.get(f"/api/v1/calibrations?glove_id={glove['id']}", headers=op_h)
    ).json()[0]["id"]

    # Create 5 unassigned valid sessions + 1 failed_excluded session, then auto-split
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    valid_session_ids: list[str] = []
    for i in range(5):
        s_start = t0 + timedelta(minutes=i * 2)
        s = (
            await client.post(
                "/api/v1/sessions",
                headers=op_h,
                json={
                    "glove_id": glove["id"],
                    "hand_id": hand["id"],
                    "calibration_id": cal_id,
                    "model_id": baseline["id"],
                    "title": f"Coupled Episode #{i + 1}",
                    "dataset_split": "unassigned",
                    "started_at": s_start.isoformat(),
                    "ended_at": (s_start + timedelta(seconds=10)).isoformat(),
                },
            )
        ).json()
        valid_session_ids.append(s["id"])
        ing = await client.post(
            f"/api/v1/sessions/{s['id']}/telemetry",
            headers=op_h,
            json={"samples": _build_coupled_samples(s_start, 24, 0.90 + 0.02 * i, 0.25 * i)},
        )
        assert ing.status_code == 201

    # Session with >= 5 open_circuit faults triggers hardware_fault auto-exclusion + events
    fault_start = t0 + timedelta(minutes=20)
    fault_sess = (
        await client.post(
            "/api/v1/sessions",
            headers=op_h,
            json={
                "glove_id": glove["id"],
                "hand_id": hand["id"],
                "calibration_id": cal_id,
                "model_id": baseline["id"],
                "title": "Faulty Cable Trial",
                "dataset_split": "unassigned",
                "started_at": fault_start.isoformat(),
                "ended_at": (fault_start + timedelta(seconds=5)).isoformat(),
            },
        )
    ).json()
    fault_ing = await client.post(
        f"/api/v1/sessions/{fault_sess['id']}/telemetry",
        headers=op_h,
        json={
            "samples": [
                {
                    "recorded_at": (fault_start + timedelta(milliseconds=k * 100)).isoformat(),
                    "channel_id": 1,
                    "glove_adc_raw": 26500,  # open circuit >= 3.15 V
                    "glove_calibrated_norm": 1.0,
                    "target_angle_deg": 75.0,
                    "actual_angle_deg": 74.0,
                    "servo_current_ma": 550.0,  # > 500 mA contact halt
                    "servo_load_pct": 45.0,
                }
                for k in range(5)
            ]
        },
    )
    assert fault_ing.status_code == 201
    assert fault_ing.json()["auto_flagged_excluded"] is True
    fault_detail = (await client.get(f"/api/v1/sessions/{fault_sess['id']}", headers=res_h)).json()
    assert fault_detail["exclusion_reason"] == "hardware_fault"
    assert len(fault_detail["events"]) == 10  # 5 open_circuit + 5 contact_halt

    # Auto-split unassigned valid sessions (4 train, 1 held_out; skips failed_excluded!)
    split_resp = await client.post(
        "/api/v1/sessions/auto-split",
        headers=res_h,
        json={"train_ratio": 0.8},
    )
    assert split_resp.status_code == 200
    sdata = split_resp.json()
    assert sdata["assigned_train_count"] == 4
    assert sdata["assigned_held_out_count"] == 1
    assert sdata["skipped_excluded_count"] == 1

    # Train Ridge Poly-2 model with session-grouped k-fold CV
    ridge_resp = await client.post(
        "/api/v1/models/train",
        headers=res_h,
        json={"version_tag": "v0.5-ridge", "architecture": "ridge_poly2_6dof"},
    )
    assert ridge_resp.status_code == 201
    rbody = ridge_resp.json()
    assert rbody["training_sessions_used"] == 4
    assert rbody["train_frame_count"] == 96
    assert rbody["best_lambda"] is not None
    assert rbody["cv_mae_deg"] is not None
    ridge_id = rbody["model"]["id"]

    # Train MLP 6x32x6 model
    mlp_resp = await client.post(
        "/api/v1/models/train",
        headers=res_h,
        json={"version_tag": "v0.5-mlp", "architecture": "mlp_6x32x6"},
    )
    assert mlp_resp.status_code == 201
    assert mlp_resp.json()["best_lambda"] is not None

    # Automated held-out evaluation vs baseline -> Ridge beats baseline & passes BR-I-02 gate!
    eval_resp = await client.post(
        "/api/v1/evaluations/run",
        headers=res_h,
        json={"candidate_model_id": ridge_id, "baseline_model_id": baseline["id"]},
    )
    assert eval_resp.status_code == 201
    ebody = eval_resp.json()
    assert ebody["held_out_frame_count"] == 24
    assert ebody["evaluation"]["passed_gate"] is True
    assert ebody["candidate_status"] == "approved"
    assert ebody["improvement_deg"] > 0
    assert len(ebody["per_channel"]) == 6

    # Download verified artifact & run offline preview (BR-C-01)
    art = await client.get(f"/api/v1/models/{ridge_id}/artifact", headers=op_h)
    assert art.status_code == 200
    assert art.headers["x-artifact-sha256"] == rbody["model"]["artifact_sha256"]

    pred = await client.post(
        f"/api/v1/models/{ridge_id}/predict-offline",
        headers=op_h,
        json={
            "frames": [{"glove_calibrated_norm": [0.4] * 6}, {"glove_calibrated_norm": [0.7] * 6}]
        },
    )
    assert pred.status_code == 200
    assert len(pred.json()["predictions"]) == 2
    assert "BR-C-01" in pred.json()["offline_control_boundary"]

    # Promote Ridge to released+active, then rollback to baseline-v1.0
    prom = await client.patch(
        f"/api/v1/models/{ridge_id}",
        headers=res_h,
        json={"status": "released", "is_active": True},
    )
    assert prom.status_code == 200
    assert prom.json()["is_active"] is True

    rb = await client.post("/api/v1/models/rollback", headers=res_h, json={})
    assert rb.status_code == 200
    assert rb.json()["version_tag"] == "baseline-v1.0"
    assert rb.json()["is_active"] is True

    # Session kinematics, TimescaleDB time_bucket timeseries & overview
    kin = await client.get(
        f"/api/v1/analytics/sessions/{valid_session_ids[0]}/kinematics?units=imperial",
        headers=res_h,
    )
    assert kin.status_code == 200
    assert kin.json()["velocity_unit"] == "rad/s"
    assert len(kin.json()["per_channel"]) == 6
    assert 0.0 <= kin.json()["quality_score"] <= 100.0

    ts_resp = await client.get(
        f"/api/v1/analytics/sessions/{valid_session_ids[0]}/timeseries?bucket_ms=500&channel_id=3",
        headers=res_h,
    )
    assert ts_resp.status_code == 200
    assert len(ts_resp.json()["points"]) >= 1

    ov = await client.get("/api/v1/analytics/overview", headers=res_h)
    assert ov.status_code == 200
    assert ov.json()["valid_sessions"] == 5
    assert ov.json()["failed_excluded_sessions"] == 1

    # Ukrainian episode summary (MF-10)
    sum_uk = await client.post(
        f"/api/v1/sessions/{valid_session_ids[0]}/summary?lang=uk-UA",
        headers=res_h,
        json={},
    )
    assert sum_uk.status_code == 201
    assert "Епізод" in sum_uk.json()["summary_text"]
