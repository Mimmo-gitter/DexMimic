from typing import Any

from httpx import AsyncClient


async def test_glove_hand_and_dof_crud_with_constraints(
    client: AsyncClient,
    actors: dict[str, Any],
) -> None:
    op_h = actors["headers"]["operator"]
    mnt_h = actors["headers"]["maintainer"]

    # Operator cannot register hardware
    forbidden = await client.post(
        "/api/v1/gloves",
        headers=op_h,
        json={"device_code": "GLOVE-DENIED", "name": "Denied"},
    )
    assert forbidden.status_code == 403

    # Invalid ADS1115 PGA gain rejected with 422
    bad_gain = await client.post(
        "/api/v1/gloves",
        headers=mnt_h,
        json={"device_code": "GLOVE-BAD", "name": "Bad Gain", "adc_gain_fs_volts": "3.000"},
    )
    assert bad_gain.status_code == 422

    # short_fault >= open_fault rejected with 422
    bad_faults = await client.post(
        "/api/v1/gloves",
        headers=mnt_h,
        json={
            "device_code": "GLOVE-BAD2",
            "name": "Bad Faults",
            "open_fault_volts": "1.000",
            "short_fault_volts": "1.500",
        },
    )
    assert bad_faults.status_code == 422

    # Valid glove CRUD
    g_create = await client.post(
        "/api/v1/gloves",
        headers=mnt_h,
        json={
            "device_code": "GLOVE-XIAO-T1",
            "name": "Right Glove Test",
            "mac_address": "11:22:33:44:55:66",
            "vdd_volts": "3.300",
            "pullup_ohms": "22000.0",
            "adc_gain_fs_volts": "4.096",
        },
    )
    assert g_create.status_code == 201
    gid = g_create.json()["id"]

    # Duplicate device_code returns 409 Conflict
    dup = await client.post(
        "/api/v1/gloves",
        headers=mnt_h,
        json={"device_code": "GLOVE-XIAO-T1", "name": "Dup"},
    )
    assert dup.status_code == 409

    # Operator can read gloves
    g_list = await client.get("/api/v1/gloves", headers=op_h)
    assert g_list.status_code == 200
    assert len(g_list.json()) == 1

    # Update glove to Option B integrated LiPo
    g_patch = await client.patch(
        f"/api/v1/gloves/{gid}",
        headers=mnt_h,
        json={"power_mode": "option_b_lipo", "firmware_version": "1.2.0"},
    )
    assert g_patch.status_code == 200
    assert g_patch.json()["power_mode"] == "option_b_lipo"

    # Robotic hand constraint check: contact_current > max_current -> 422
    bad_hand = await client.post(
        "/api/v1/hands",
        headers=mnt_h,
        json={
            "device_code": "HAND-BAD",
            "name": "Bad Hand",
            "servo_brand": "feetech",
            "servo_model": "STS3215",
            "max_current_ma": "400.00",
            "contact_current_threshold_ma": "600.00",
        },
    )
    assert bad_hand.status_code == 422

    # Valid hand CRUD
    h_create = await client.post(
        "/api/v1/hands",
        headers=mnt_h,
        json={
            "device_code": "HAND-S3-T1",
            "name": "Tendon Hand Test",
            "servo_brand": "dynamixel",
            "servo_model": "XL330-M288",
            "max_angle_deg": "80.00",
            "max_current_ma": "800.00",
            "contact_current_threshold_ma": "500.00",
        },
    )
    assert h_create.status_code == 201
    hid = h_create.json()["id"]

    assert (await client.delete(f"/api/v1/hands/{hid}", headers=mnt_h)).status_code == 204
    assert (await client.delete(f"/api/v1/gloves/{gid}", headers=mnt_h)).status_code == 204

    # DoF channels: 8 total, 6 active by default; maintainer can activate spare channel #7
    all_dofs = (await client.get("/api/v1/dof-channels", headers=op_h)).json()
    active_dofs = (await client.get("/api/v1/dof-channels?active_only=true", headers=op_h)).json()
    assert len(all_dofs) == 8
    assert len(active_dofs) == 6

    ch7 = await client.patch(
        "/api/v1/dof-channels/7",
        headers=mnt_h,
        json={"display_name": "Wrist Flexion", "is_active": True},
    )
    assert ch7.status_code == 200
    assert ch7.json()["is_active"] is True
    assert (
        len((await client.get("/api/v1/dof-channels?active_only=true", headers=op_h)).json()) == 7
    )
