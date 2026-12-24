"""Tests for electrical math parity, GlovePacketV1 binary packing, and GloveNode emulation."""

from __future__ import annotations

import pytest

from dexmimic_iot.electrical import (
    adc_raw_to_volts,
    compute_replay_error,
    flex_resistance_to_volts,
    volts_to_adc_raw,
    volts_to_flex_resistance_ohms,
)
from dexmimic_iot.glove_node import GloveNode, GlovePacketV1


def test_adc_and_ohms_law_roundtrip() -> None:
    # Flat ~25 kOhm, bent ~75 kOhm with R_pullup = 22 kOhm, V_DD = 3.300 V
    v_flat = flex_resistance_to_volts(25000.0)
    assert abs(v_flat - 1.7553) < 0.001
    adc_flat = volts_to_adc_raw(v_flat)
    assert abs(adc_raw_to_volts(adc_flat) - v_flat) < 0.0005
    r_recovered, status = volts_to_flex_resistance_ohms(adc_raw_to_volts(adc_flat))
    assert status == "ok"
    assert r_recovered is not None
    assert abs(r_recovered - 25000.0) < 50.0


def test_open_and_short_fault_detection() -> None:
    r_open, st_open = volts_to_flex_resistance_ohms(3.150)
    assert r_open is None and st_open == "open_circuit"

    r_short, st_short = volts_to_flex_resistance_ohms(0.200)
    assert r_short is None and st_short == "short_fault"


def test_replay_error_br_comp_01() -> None:
    assert compute_replay_error(45.25, 41.00) == 4.25
    assert compute_replay_error(30.0, 35.5) == 5.5


def test_glove_packet_v1_pack_unpack_and_crc() -> None:
    pkt = GlovePacketV1(
        seq_num=42,
        timestamp_us=1_000_000,
        adc_raw=(14162, 15000, 16500, 17800, 19000, 20400),
        fault_mask=0x44,  # ch 3 open-circuit bitmask
        battery_pct=255,
    )
    raw = pkt.pack()
    assert len(raw) == 24
    decoded = GlovePacketV1.unpack(raw)
    assert decoded.seq_num == 42
    assert decoded.timestamp_us == 1_000_000
    assert decoded.adc_raw == pkt.adc_raw
    assert decoded.fault_mask == 0x44
    assert decoded.battery_pct == 255

    # Corrupted byte must fail CRC-16 check
    tampered = bytearray(raw)
    tampered[10] ^= 0xFF
    with pytest.raises(ValueError, match="CRC-16"):
        GlovePacketV1.unpack(bytes(tampered))


def test_glove_node_gestures_ema_and_fault_injection() -> None:
    glove = GloveNode(ema_alpha=0.22, seed=7)
    glove.set_gesture_profile("power_grasp")
    frames = [glove.sample_frame(0.02) for _ in range(15)]
    assert len(frames[-1].channels) == 6
    assert all(ch.sensor_status == "ok" for ch in frames[-1].channels)
    assert all(0.0 <= ch.calibrated_norm <= 1.0 for ch in frames[-1].channels)

    # Inject open circuit on ch 3 and short fault on ch 5
    glove.inject_fault(3, "open_circuit")
    glove.inject_fault(5, "short_fault")
    fault_frame = glove.sample_frame(0.02)
    assert fault_frame.channels[2].sensor_status == "open_circuit"
    assert fault_frame.channels[2].voltage_v >= 3.150
    assert fault_frame.channels[4].sensor_status == "short_fault"
    assert fault_frame.channels[4].voltage_v <= 0.200
    assert fault_frame.fault_mask == ((1 << 2) | (1 << 4))

    glove.clear_faults()
    recovered = glove.sample_frame(0.02)
    assert recovered.fault_mask == 0
