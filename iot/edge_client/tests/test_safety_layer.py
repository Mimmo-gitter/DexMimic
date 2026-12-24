"""Tests for immutable SafetyLayer and ESP32-S3 HandController (BR-C-01 & BR-A-01)."""

from __future__ import annotations

import numpy as np

from dexmimic_iot.hand_controller import HandController


def test_br_c_01_angle_clamp_and_slew_rate() -> None:
    hand = HandController()
    # Command 95 deg (above 80) and -12 deg (below 0)
    requested = np.array([95.0, -12.0, 45.0, 80.0, 100.0, 0.0])
    step = hand.step(requested, dt_s=0.02, packet_received=True)

    assert step.target_angles_deg[0] == 80.0
    assert step.target_angles_deg[1] == 0.0
    assert step.target_angles_deg[4] == 80.0
    clamp_types = [ev.event_type for ev in step.events]
    assert clamp_types.count("angle_clamped") == 3

    # Slew cap 120 deg/s * 0.02 s = 2.4 deg max per step before plant lag
    assert step.actual_angles_deg[0] <= 2.4 + 1e-6


def test_br_c_01_current_cap_and_remote_command_rejection() -> None:
    hand = HandController()
    # Inject extreme 1200 mA -> hard cap at 800 mA
    hand.inject_contact_overload(channel_id=2, current_ma=1200.0)
    step = hand.step(np.full(6, 50.0), dt_s=0.02, packet_received=True)
    assert step.servo_current_ma[1] == 800.0
    assert step.safety_state == "contact_halt"
    assert any(ev.event_type == "contact_halt" for ev in step.events)

    # Remote actuation command must be strictly rejected and never move servos
    prev_angles = hand.actual_angles.copy()
    rej = hand.safety.reject_remote_command(
        source="mqtt:command", command="move_servo", payload={"angle_deg": 75.0}
    )
    assert rej.accepted is False
    assert rej.rule == "BR-C-01"
    assert hand.safety.remote_rejection_count == 1
    np.testing.assert_array_equal(hand.actual_angles, prev_angles)


def test_br_a_01_contact_halt_holds_position() -> None:
    hand = HandController()
    for _ in range(15):
        hand.step(np.full(6, 60.0), dt_s=0.02, packet_received=True)
    held_pose = hand.actual_angles.copy()
    assert held_pose[0] > 5.0

    hand.inject_contact_overload(channel_id=3, current_ma=560.0)
    halted = hand.step(np.full(6, 78.0), dt_s=0.02, packet_received=True)
    assert halted.safety_state == "contact_halt"
    np.testing.assert_array_equal(halted.actual_angles_deg, held_pose)
    assert any(ev.event_type == "contact_halt" and ev.channel_id == 3 for ev in halted.events)


def test_br_a_01_wireless_link_loss_watchdog_150ms() -> None:
    hand = HandController()
    for _ in range(10):
        hand.step(np.full(6, 55.0), dt_s=0.02, packet_received=True)
    held_pose = hand.actual_angles.copy()

    # Drop packets for 140 ms (below 150 ms) -> still normal
    for _ in range(7):
        res = hand.step(np.full(6, 75.0), dt_s=0.02, packet_received=False)
    assert res.safety_state == "normal"

    # At 160 ms (>= 150 ms) -> link_loss_hold & wireless_drop event
    drop_res = hand.step(np.full(6, 75.0), dt_s=0.02, packet_received=False)
    assert drop_res.safety_state == "link_loss_hold"
    assert any(ev.event_type == "wireless_drop" for ev in drop_res.events)
    pose_at_hold = drop_res.actual_angles_deg.copy()

    # Subsequent dropped frames keep holding exact pose
    next_res = hand.step(np.full(6, 80.0), dt_s=0.02, packet_received=False)
    assert next_res.safety_state == "link_loss_hold"
    np.testing.assert_array_equal(next_res.actual_angles_deg, pose_at_hold)
    assert pose_at_hold[0] >= held_pose[0]
