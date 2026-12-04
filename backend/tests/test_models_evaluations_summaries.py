from typing import Any

from httpx import AsyncClient


async def test_models_evaluations_train_seam_and_summaries(
    client: AsyncClient,
    actors: dict[str, Any],
) -> None:
    mnt_h = actors["headers"]["maintainer"]
    res_h = actors["headers"]["researcher"]
    op_h = actors["headers"]["operator"]

    # Register numerical baseline as initial active released translator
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

    # Cannot create an active model unless status == 'released' (BR-I-02)
    invalid_active = await client.post(
        "/api/v1/models",
        headers=res_h,
        json={
            "version_tag": "v0.1-unapproved",
            "model_kind": "learned_model",
            "architecture": "mlp_6x32x6",
            "artifact_format": "onnx",
            "status": "candidate",
            "is_active": True,
        },
    )
    assert invalid_active.status_code == 422

    # Prepare one valid 'train' session and one 'failed_excluded' session
    glove = (
        await client.post(
            "/api/v1/gloves",
            headers=mnt_h,
            json={"device_code": "GLOVE-ML-01", "name": "ML Glove"},
        )
    ).json()
    hand = (
        await client.post(
            "/api/v1/hands",
            headers=mnt_h,
            json={
                "device_code": "HAND-ML-01",
                "name": "ML Hand",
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
                "profile_name": "ML Cal",
                "channels": [{"channel_id": 1, "flat_adc_raw": 14042, "bent_adc_raw": 20412}],
            },
        )
    ).json()

    valid_sess = (
        await client.post(
            "/api/v1/sessions",
            headers=op_h,
            json={
                "glove_id": glove["id"],
                "hand_id": hand["id"],
                "calibration_id": cal["id"],
                "model_id": baseline["id"],
                "title": "Clean Train Episode",
                "dataset_split": "train",
                "status": "valid",
                "started_at": "2026-11-26T12:00:00Z",
                "ended_at": "2026-11-26T12:00:12Z",
            },
        )
    ).json()
    # Excluded session must NOT be counted in training
    await client.post(
        "/api/v1/sessions",
        headers=op_h,
        json={
            "glove_id": glove["id"],
            "hand_id": hand["id"],
            "calibration_id": cal["id"],
            "model_id": baseline["id"],
            "title": "Failed Episode",
            "dataset_split": "train",
            "status": "failed_excluded",
            "exclusion_reason": "operator_flagged",
            "started_at": "2026-11-26T12:05:00Z",
            "ended_at": "2026-11-26T12:05:10Z",
        },
    )

    # Ingest complete 6-DoF synchronized telemetry into valid_sess so real ML trainer has frames
    ingest_resp = await client.post(
        f"/api/v1/sessions/{valid_sess['id']}/telemetry",
        headers=op_h,
        json={
            "samples": [
                {
                    "recorded_at": f"2026-11-26T12:00:{sec:02d}Z",
                    "channel_id": cid,
                    "glove_adc_raw": 14500 + sec * 600 + cid * 30,
                    "glove_calibrated_norm": round(min(1.0, 0.1 + sec * 0.12 + cid * 0.01), 4),
                    "target_angle_deg": round(8.0 + sec * 9.0, 2),
                    "actual_angle_deg": round(7.5 + sec * 8.8, 2),
                    "servo_current_ma": 160.0 + sec * 12.0,
                    "servo_load_pct": 20.0 + sec * 3.0,
                }
                for sec in range(1, 7)
                for cid in range(1, 7)
            ]
        },
    )
    assert ingest_resp.status_code == 201

    # Trigger Lab 3 real ML training -> only 1 valid training session is used!
    train_resp = await client.post(
        "/api/v1/models/train",
        headers=res_h,
        json={"version_tag": "v0.3", "architecture": "ridge_poly2_6dof"},
    )
    assert train_resp.status_code == 201
    assert train_resp.json()["training_sessions_used"] == 1
    assert train_resp.json()["train_frame_count"] == 6
    cand_v03 = train_resp.json()["model"]
    assert cand_v03["status"] == "candidate"
    assert cand_v03["artifact_format"] == "json_weights"

    # Evaluate v0.3 vs baseline: 4.100 <= 5.200 -> passed_gate=True & status='approved'
    eval_pass = await client.post(
        "/api/v1/evaluations",
        headers=res_h,
        json={
            "candidate_model_id": cand_v03["id"],
            "baseline_model_id": baseline["id"],
            "held_out_session_count": 6,
            "candidate_mean_error_deg": "4.100",
            "baseline_mean_error_deg": "5.200",
        },
    )
    assert eval_pass.status_code == 201
    assert eval_pass.json()["passed_gate"] is True
    assert (await client.get(f"/api/v1/models/{cand_v03['id']}", headers=res_h)).json()[
        "status"
    ] == "approved"

    # Promote v0.3 to released + active -> baseline is automatically deactivated!
    promoted = await client.patch(
        f"/api/v1/models/{cand_v03['id']}",
        headers=res_h,
        json={"status": "released", "is_active": True},
    )
    assert promoted.status_code == 200
    assert promoted.json()["is_active"] is True
    assert promoted.json()["released_at"] is not None

    active_now = (await client.get("/api/v1/models/active", headers=op_h)).json()
    assert active_now["version_tag"] == "v0.3"
    assert (await client.get(f"/api/v1/models/{baseline['id']}", headers=res_h)).json()[
        "is_active"
    ] is False

    # VNS BR-I-02 rejection case: candidate v0.4 scores 6.1 > 5.2 -> passed_gate=False & rejected
    cand_v04 = (
        await client.post(
            "/api/v1/models",
            headers=res_h,
            json={
                "version_tag": "v0.4",
                "model_kind": "learned_model",
                "architecture": "mlp_6x64x6_onnx",
                "artifact_format": "onnx",
                "status": "candidate",
            },
        )
    ).json()
    eval_fail = await client.post(
        "/api/v1/evaluations",
        headers=res_h,
        json={
            "candidate_model_id": cand_v04["id"],
            "baseline_model_id": baseline["id"],
            "held_out_session_count": 6,
            "candidate_mean_error_deg": "6.100",
            "baseline_mean_error_deg": "5.200",
        },
    )
    assert eval_fail.status_code == 201
    assert eval_fail.json()["passed_gate"] is False
    assert (await client.get(f"/api/v1/models/{cand_v04['id']}", headers=res_h)).json()[
        "status"
    ] == "rejected"

    # Episode Summary (MF-10): auto-generate via DualModeEpisodeSummarizer, read, update, delete
    gen_sum = await client.post(
        f"/api/v1/sessions/{valid_sess['id']}/summary?lang=en-US",
        headers=res_h,
        json={},
    )
    assert gen_sum.status_code == 201
    assert gen_sum.json()["llm_provider"] == "dexmimic_nlg_offline"
    assert "Clean Train Episode" in gen_sum.json()["summary_text"]

    # Duplicate summary returns 409 Conflict
    assert (
        await client.post(f"/api/v1/sessions/{valid_sess['id']}/summary", headers=res_h, json={})
    ).status_code == 409

    upd_sum = await client.put(
        f"/api/v1/sessions/{valid_sess['id']}/summary",
        headers=res_h,
        json={"summary_text": "Edited read-only clinical/research note for episode."},
    )
    assert upd_sum.status_code == 200
    assert "Edited read-only" in upd_sum.json()["summary_text"]

    assert (
        await client.delete(f"/api/v1/sessions/{valid_sess['id']}/summary", headers=res_h)
    ).status_code == 204
