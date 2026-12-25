"""Unit tests for real BLE transport, GlovePacketV1 decoding, and pin swap parity."""

from __future__ import annotations

import pytest

from dexmimic_iot.config_manager import EdgeConfig
from dexmimic_iot.glove_node import DOF_CHANNEL_SPECS, GloveNode, GlovePacketV1
from dexmimic_iot.protocols.ble_client import BleGloveTransport


def test_dof_channel_specs_match_assembled_glove_swap() -> None:
    by_id = {spec.channel_id: spec for spec in DOF_CHANNEL_SPECS}
    assert by_id[2].code == "thumb_curl"
    assert by_id[2].adc_i2c_address == "0x48"
    assert by_id[2].adc_pin == 2
    assert by_id[3].code == "index_curl"
    assert by_id[3].adc_i2c_address == "0x48"
    assert by_id[3].adc_pin == 1


def test_edge_config_ble_fields_validation() -> None:
    cfg = EdgeConfig(
        glove_source="ble",
        ble_device_name="DexMimic-Glove-C3",
        ble_address="AA:BB:CC:DD:EE:FF",
    )
    assert cfg.glove_source == "ble"
    assert cfg.ble_device_name == "DexMimic-Glove-C3"
    assert cfg.ble_address == "AA:BB:CC:DD:EE:FF"


def test_glove_node_frame_from_packet_and_faults() -> None:
    glove = GloveNode(ema_alpha=0.5)
    # Normal flat-to-mid readings, with ch 5 open (3.28 V -> 26240) and ch 6 short (0.05 V -> 400)
    pkt1 = GlovePacketV1(
        seq_num=10,
        timestamp_us=50_000,
        adc_raw=(14200, 17500, 18000, 16000, 26240, 400),
        fault_mask=0xF0,
        battery_pct=255,
    )
    frame1 = glove.frame_from_packet(pkt1)
    assert frame1.seq_num == 10
    assert frame1.timestamp_ms == 50
    assert not frame1.wireless_dropped
    assert frame1.channels[0].sensor_status == "ok"
    assert frame1.channels[4].sensor_status == "open_circuit"
    assert frame1.channels[5].sensor_status == "short_fault"
    assert frame1.channels[4].calibrated_norm == 0.0
    assert frame1.channels[5].calibrated_norm == 0.0

    # Second packet verifies causal EMA smoothing on healthy channel 2 (index 1)
    pkt2 = GlovePacketV1(
        seq_num=11,
        timestamp_us=70_000,
        adc_raw=(14200, 20570, 18000, 16000, 26240, 400),
        fault_mask=0xF0,
        battery_pct=255,
    )
    frame2 = glove.frame_from_packet(pkt2)
    assert frame2.channels[1].raw_norm == pytest.approx(1.0, abs=0.01)
    assert frame1.channels[1].calibrated_norm < frame2.channels[1].calibrated_norm < 1.0


def test_ble_transport_notification_and_freshness() -> None:
    transport = BleGloveTransport()
    pkt, fresh = transport.get_latest_packet(max_age_ms=150.0)
    assert pkt is None
    assert fresh is False

    valid = GlovePacketV1(
        seq_num=7,
        timestamp_us=123_000,
        adc_raw=(14162, 14184, 14206, 14228, 14250, 14272),
        fault_mask=0,
        battery_pct=255,
    )
    raw = bytearray(valid.pack())
    transport._on_notification(None, raw)
    got, fresh = transport.get_latest_packet(max_age_ms=150.0)
    assert got is not None
    assert got.seq_num == 7
    assert fresh is True

    # Stale check simulates BR-A-01 link loss (> max_age_ms)
    transport._last_packet_monotonic = (transport._last_packet_monotonic or 0.0) - 0.5
    _, fresh_after = transport.get_latest_packet(max_age_ms=150.0)
    assert fresh_after is False

    # Corrupt CRC must increment crc_errors and not overwrite latest valid packet
    bad = bytearray(raw)
    bad[10] ^= 0xFF
    transport._on_notification(None, bad)
    st = transport.get_status()
    assert st["packets_received"] == 1
    assert st["crc_errors"] == 1
    assert st["last_error"] is not None


def test_baseline_translator_mode_has_zero_cross_finger_bleed() -> None:
    import numpy as np

    from dexmimic_iot.model_runtime import EdgeModelRuntime

    rt = EdgeModelRuntime(translator_mode="baseline")
    # Even if a learned model artifact were loaded, baseline mode stays strictly 1:1
    rt._artifact = {"schema_version": "dexmimic.weights.v1"}
    for active_idx in range(6):
        pose = np.zeros(6, dtype=np.float64)
        pose[active_idx] = 0.75
        res = rt.predict_frame(pose)
        assert res.source == "baseline_default"
        assert res.fallback_triggered is False
        assert res.target_angles_deg[active_idx] == pytest.approx(60.0, abs=0.1)
        for other_idx in range(6):
            if other_idx != active_idx:
                assert res.target_angles_deg[other_idx] == pytest.approx(0.0, abs=1e-6)


async def test_ble_calibration_capture_uses_real_packets(tmp_path) -> None:
    from dexmimic_iot.main import EdgeRuntime

    runtime = EdgeRuntime(data_dir=tmp_path, enable_mqtt=False)
    runtime.config_manager.update(
        {"glove_source": "ble", "translator_mode": "baseline"}, allow_identity=False
    )
    ble = BleGloveTransport()
    runtime.ble_transport = ble

    # Feed real bent BLE packet; capture(pose="bent") must return its exact ADC counts
    expected_adc = (19500, 20100, 21200, 20800, 19900, 21500)
    pkt = GlovePacketV1(
        seq_num=100,
        timestamp_us=500_000,
        adc_raw=expected_adc,
        fault_mask=0,
        battery_pct=255,
    )
    ble._on_notification(None, pkt.pack())
    result = await runtime.capture_calibration_snapshot(pose="bent", sample_count=1)
    assert result["pose"] == "bent"
    assert result["sample_count"] == 1
    assert tuple(ch["adc_raw"] for ch in result["channels"]) == expected_adc


def test_hand_controller_snappy_return_respects_br_c_01_slew_limit() -> None:
    import numpy as np

    from dexmimic_iot.hand_controller import HandController

    hand = HandController()
    hand.actual_angles = np.full(6, 80.0, dtype=np.float64)
    prev = hand.actual_angles.copy()
    max_step = 0.0
    for _ in range(45):  # 0.9 s @ 50 Hz
        res = hand.step(np.zeros(6, dtype=np.float64), dt_s=0.02, packet_received=True)
        step_delta = float(np.max(np.abs(res.actual_angles_deg - prev)))
        max_step = max(max_step, step_delta)
        prev = res.actual_angles_deg.copy()

    # Never exceeds BR-C-01 120 deg/s * 0.02 s = 2.4 deg per tick
    assert max_step <= 2.4 + 1e-6
    # Returns from 80 deg -> < 2 deg cleanly in <= 0.9 s
    assert float(np.max(hand.actual_angles)) < 2.0


async def test_ble_calibration_sweep_adapts_short_travel_pinky(tmp_path) -> None:
    from dexmimic_iot.baseline import NumericalBaselineTranslator
    from dexmimic_iot.main import EdgeRuntime

    runtime = EdgeRuntime(data_dir=tmp_path, enable_mqtt=False)
    runtime.config_manager.update(
        {"glove_source": "ble", "translator_mode": "baseline"}, allow_identity=False
    )
    ble = BleGloveTransport()
    runtime.ble_transport = ble

    # Feed flat then bent packets (short-travel pinky 14800..16200)
    flat_pkt = GlovePacketV1(
        seq_num=1,
        timestamp_us=10_000,
        adc_raw=(14500, 14300, 14400, 14500, 14200, 14800),
        fault_mask=0,
        battery_pct=255,
    )
    bent_pkt = GlovePacketV1(
        seq_num=2,
        timestamp_us=50_000,
        adc_raw=(18500, 19200, 20400, 20800, 19500, 16200),
        fault_mask=0,
        battery_pct=255,
    )
    ble._on_notification(None, flat_pkt.pack())

    async def _feed_bent() -> None:
        import asyncio

        await asyncio.sleep(0.08)
        ble._on_notification(None, bent_pkt.pack())

    import asyncio

    feeder = asyncio.create_task(_feed_bent())
    sweep = await runtime.run_calibration_sweep(duration_s=0.25, save_to_backend=False)
    await feeder

    assert sweep["swept"] is True
    assert sweep["samples_seen"] >= 2
    pinky_cal = runtime.glove.calibrations[6]
    assert 14800 <= pinky_cal.flat_adc_raw <= 14900
    assert 16100 <= pinky_cal.bent_adc_raw <= 16200
    # Short-travel pinky full curl now normalizes cleanly to 1.0 (80 deg)
    norm = NumericalBaselineTranslator.normalize_adc(
        16200, pinky_cal.flat_adc_raw, pinky_cal.bent_adc_raw
    )
    assert norm == pytest.approx(1.0)


async def test_fetch_latest_calibration_prefers_newest_timestamp_over_version() -> None:
    from unittest.mock import AsyncMock, MagicMock

    from dexmimic_iot.protocols.http_sync import HttpSyncClient

    client = HttpSyncClient(base_url="http://localhost:8000", email="a@b.c", password="x")
    client._glove_id = "glove-1"
    mock_resp = MagicMock()
    mock_resp.json.return_value = [
        {
            "id": "old-v3",
            "profile_name": "Longitudinal Drift Check (Day 10)",
            "calibration_version": 3,
            "calibrated_at": "2026-11-30T10:15:00Z",
        },
        {
            "id": "new-v2",
            "profile_name": "test",
            "calibration_version": 2,
            "calibrated_at": "2026-12-24T18:14:08.239964Z",
        },
    ]
    client._request = AsyncMock(return_value=mock_resp)  # type: ignore[method-assign]
    latest = await client.fetch_latest_calibration()
    assert latest["id"] == "new-v2"
    assert latest["profile_name"] == "test"
    assert client._calibration_id == "new-v2"
    await client.close()


def test_apply_calibration_profile_updates_glove_and_status(tmp_path) -> None:
    from unittest.mock import AsyncMock

    from fastapi.testclient import TestClient

    from dexmimic_iot.main import EdgeRuntime
    from dexmimic_iot.protocols.local_gateway import create_gateway_app

    runtime = EdgeRuntime(data_dir=tmp_path, enable_mqtt=False)
    sample_profile = {
        "id": "6891d1b9-a363-4fa2-b211-a397efcff516",
        "profile_name": "test",
        "calibration_version": 2,
        "calibrated_at": "2026-12-24T18:14:08.239964Z",
        "channels": [
            {
                "channel_id": 1,
                "flat_adc_raw": 15292,
                "bent_adc_raw": 15656,
                "min_angle_deg": "0.00",
                "max_angle_deg": "80.00",
            },
            {
                "channel_id": 2,
                "flat_adc_raw": 14275,
                "bent_adc_raw": 17125,
                "min_angle_deg": "0.00",
                "max_angle_deg": "80.00",
            },
            {
                "channel_id": 3,
                "flat_adc_raw": 14720,
                "bent_adc_raw": 19474,
                "min_angle_deg": "0.00",
                "max_angle_deg": "80.00",
            },
            {
                "channel_id": 4,
                "flat_adc_raw": 15015,
                "bent_adc_raw": 19822,
                "min_angle_deg": "0.00",
                "max_angle_deg": "80.00",
            },
            {
                "channel_id": 5,
                "flat_adc_raw": 14101,
                "bent_adc_raw": 19200,
                "min_angle_deg": "0.00",
                "max_angle_deg": "80.00",
            },
            {
                "channel_id": 6,
                "flat_adc_raw": 15206,
                "bent_adc_raw": 15463,
                "min_angle_deg": "0.00",
                "max_angle_deg": "80.00",
            },
        ],
    }
    runtime.sync_client.fetch_calibration_by_id = AsyncMock(  # type: ignore[method-assign]
        return_value=sample_profile
    )

    tc = TestClient(create_gateway_app(runtime))
    resp = tc.post(
        "/edge/calibration/apply",
        json={"calibration_id": "6891d1b9-a363-4fa2-b211-a397efcff516"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["applied"] is True
    assert body["active_calibration"]["profile_name"] == "test"
    assert runtime.glove.calibrations[6].flat_adc_raw == 15206
    assert runtime.glove.calibrations[6].bent_adc_raw == 15463

    st = tc.get("/edge/status")
    assert st.status_code == 200
    assert st.json()["active_calibration"]["profile_name"] == "test"
    assert st.json()["active_calibration"]["calibration_version"] == 2
