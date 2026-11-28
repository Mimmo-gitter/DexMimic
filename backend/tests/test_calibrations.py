from typing import Any

from httpx import AsyncClient


async def test_calibration_crud_ohms_law_and_drift_comparison(
    client: AsyncClient,
    actors: dict[str, Any],
) -> None:
    op_h = actors["headers"]["operator"]
    mnt_h = actors["headers"]["maintainer"]

    glove = (
        await client.post(
            "/api/v1/gloves",
            headers=mnt_h,
            json={
                "device_code": "GLOVE-CAL-01",
                "name": "Calibration Test Glove",
                "vdd_volts": "3.300",
                "pullup_ohms": "22000.0",
                "adc_gain_fs_volts": "4.096",
            },
        )
    ).json()

    # Violating monotonic low-side divider law (bent <= flat) -> 422
    bad_cal = await client.post(
        "/api/v1/calibrations",
        headers=op_h,
        json={
            "glove_id": glove["id"],
            "profile_name": "Invalid Inverted Slope",
            "channels": [
                {"channel_id": 1, "flat_adc_raw": 20000, "bent_adc_raw": 14000},
            ],
        },
    )
    assert bad_cal.status_code == 422

    # Create Calibration v1 using exact Assembly Guide values:
    # 14042 counts @ GAIN_ONE -> 1.7552 V -> ~25,005 Ohm; 20412 counts -> 2.5515 V -> ~75,004 Ohm
    cal1_resp = await client.post(
        "/api/v1/calibrations",
        headers=op_h,
        json={
            "glove_id": glove["id"],
            "profile_name": "Cold Calibration v1",
            "channels": [
                {"channel_id": 1, "flat_adc_raw": 14042, "bent_adc_raw": 20412},
                {"channel_id": 2, "flat_adc_raw": 14100, "bent_adc_raw": 20500},
            ],
        },
    )
    assert cal1_resp.status_code == 201
    cal1 = cal1_resp.json()
    assert cal1["calibration_version"] == 1
    ch1 = cal1["channels"][0]
    assert abs(ch1["flat_voltage_v"] - 1.7552) < 0.001
    assert abs(ch1["flat_resistance_ohm"] - 25005.0) < 30.0
    assert abs(ch1["bent_voltage_v"] - 2.5515) < 0.001
    assert abs(ch1["bent_resistance_ohm"] - 75004.0) < 50.0
    assert ch1["flat_sensor_status"] == "ok"

    # Create Calibration v2 with upward drift (+150 flat counts, +200 bent counts)
    cal2_resp = await client.post(
        "/api/v1/calibrations",
        headers=op_h,
        json={
            "glove_id": glove["id"],
            "profile_name": "Warm Calibration v2",
            "channels": [
                {"channel_id": 1, "flat_adc_raw": 14192, "bent_adc_raw": 20612},
                {"channel_id": 2, "flat_adc_raw": 14250, "bent_adc_raw": 20700},
            ],
        },
    )
    assert cal2_resp.status_code == 201
    cal2 = cal2_resp.json()
    assert cal2["calibration_version"] == 2

    # Longitudinal drift comparison (MF-2)
    cmp_resp = await client.get(
        f"/api/v1/calibrations/compare?base_id={cal1['id']}&target_id={cal2['id']}",
        headers=op_h,
    )
    assert cmp_resp.status_code == 200
    cmp_data = cmp_resp.json()
    assert cmp_data["base_version"] == 1
    assert cmp_data["target_version"] == 2
    assert len(cmp_data["channel_drifts"]) == 2
    assert cmp_data["channel_drifts"][0]["delta_flat_adc"] == 150
    assert cmp_data["channel_drifts"][0]["delta_bent_adc"] == 200
    assert cmp_data["channel_drifts"][0]["delta_flat_resistance_ohm"] > 0

    # Update & delete calibration v2
    upd = await client.patch(
        f"/api/v1/calibrations/{cal2['id']}",
        headers=op_h,
        json={"notes": "Verified drift after 30 min wear"},
    )
    assert upd.status_code == 200
    assert upd.json()["notes"] == "Verified drift after 30 min wear"
    assert (
        await client.delete(f"/api/v1/calibrations/{cal2['id']}", headers=op_h)
    ).status_code == 204
