"""Virtual Waveshare ESP32-S3 + 6x Feetech STS3215 robotic hand with immutable SafetyLayer."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

import numpy as np

SafetyState = Literal["normal", "contact_halt", "link_loss_hold", "overcurrent_clamp"]


@dataclass(frozen=True)
class SafetyEvent:
    event_type: str
    channel_id: int | None
    measured_value: float
    details: str
    occurred_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True)
class RemoteCommandRejection:
    accepted: bool
    rule: str
    source: str
    command: str
    reason: str
    occurred_at: str


@dataclass(frozen=True)
class SafetyLimits:
    """Immutable hardware safety envelope per VNS BR-C-01 & BR-A-01."""

    min_angle_deg: float = 0.0
    max_angle_deg: float = 80.0
    max_speed_deg_s: float = 120.0
    max_current_ma: float = 800.0
    contact_current_threshold_ma: float = 500.0
    link_loss_timeout_ms: int = 150


class SafetyLayer:
    """Enforces immutable BR-C-01 and BR-A-01 boundaries on the ESP32-S3 hand controller."""

    def __init__(self, limits: SafetyLimits | None = None) -> None:
        self.limits = limits or SafetyLimits()
        self.remote_rejection_count: int = 0
        self.last_rejection: RemoteCommandRejection | None = None

    def clamp_angles(
        self,
        requested_angles: np.ndarray,
    ) -> tuple[np.ndarray, list[SafetyEvent]]:
        """Hard-clamp commanded targets to [0, 80] deg (BR-C-01)."""
        req = np.asarray(requested_angles, dtype=np.float64).reshape(6)
        events: list[SafetyEvent] = []
        clamped = np.empty(6, dtype=np.float64)
        for idx in range(6):
            val = float(req[idx])
            if val > self.limits.max_angle_deg:
                clamped[idx] = self.limits.max_angle_deg
                events.append(
                    SafetyEvent(
                        event_type="angle_clamped",
                        channel_id=idx + 1,
                        measured_value=round(val, 2),
                        details=(
                            f"Target {val:.2f} deg exceeded hard max "
                            f"{self.limits.max_angle_deg:.2f} deg (BR-C-01)."
                        ),
                    )
                )
            elif val < self.limits.min_angle_deg:
                clamped[idx] = self.limits.min_angle_deg
                events.append(
                    SafetyEvent(
                        event_type="angle_clamped",
                        channel_id=idx + 1,
                        measured_value=round(val, 2),
                        details=(
                            f"Target {val:.2f} deg below hard min "
                            f"{self.limits.min_angle_deg:.2f} deg (BR-C-01)."
                        ),
                    )
                )
            else:
                clamped[idx] = val
        return clamped, events

    def apply_slew_limit(
        self,
        current_angles: np.ndarray,
        target_angles: np.ndarray,
        dt_s: float,
    ) -> np.ndarray:
        """Limit angular velocity to max_speed_deg_s (120 deg/s, BR-C-01)."""
        max_step = self.limits.max_speed_deg_s * max(dt_s, 0.001)
        delta = np.clip(target_angles - current_angles, -max_step, max_step)
        return np.clip(current_angles + delta, self.limits.min_angle_deg, self.limits.max_angle_deg)

    def cap_current(self, currents_ma: np.ndarray) -> np.ndarray:
        """Hard-cap reported/commanded motor current at max_current_ma (800 mA)."""
        return np.clip(currents_ma, 0.0, self.limits.max_current_ma)

    def reject_remote_command(
        self,
        *,
        source: str,
        command: str,
        payload: dict[str, Any] | None = None,
    ) -> RemoteCommandRejection:
        """Strictly reject any live motor/servo actuation command from Web/MQTT/LLM (BR-C-01)."""
        self.remote_rejection_count += 1
        rejection = RemoteCommandRejection(
            accepted=False,
            rule="BR-C-01",
            source=source,
            command=command,
            reason=(
                f"Rejected live motor/servo command '{command}' from {source}. "
                "Cloud, Web API, MQTT, and LLM are strictly non-control surfaces (BR-C-01)."
            ),
            occurred_at=datetime.now(UTC).isoformat(),
        )
        self.last_rejection = rejection
        return rejection


@dataclass
class HandStepResult:
    target_angles_deg: np.ndarray
    actual_angles_deg: np.ndarray
    servo_current_ma: np.ndarray
    servo_load_pct: np.ndarray
    safety_state: SafetyState
    events: list[SafetyEvent]


class HandController:
    """Emulates Waveshare ESP32-S3 16MB + 6x Feetech STS3215 smart servo plant."""

    def __init__(self, limits: SafetyLimits | None = None) -> None:
        self.safety = SafetyLayer(limits)
        self.actual_angles = np.zeros(6, dtype=np.float64)
        self.last_target_angles = np.zeros(6, dtype=np.float64)
        self.servo_current_ma = np.full(6, 95.0, dtype=np.float64)
        self.servo_load_pct = np.full(6, 10.0, dtype=np.float64)
        self.safety_state: SafetyState = "normal"

        self._ms_since_last_packet: float = 0.0
        self._injected_contact_channel: int | None = None
        self._injected_contact_ma: float = 0.0
        self._injected_clamp_override: np.ndarray | None = None
        self._contact_halt_logged = False
        self._link_loss_logged = False

    def inject_contact_overload(self, channel_id: int = 3, current_ma: float = 560.0) -> None:
        self._injected_contact_channel = channel_id
        self._injected_contact_ma = float(current_ma)
        self._contact_halt_logged = False

    def inject_angle_clamp_test(self, requested_deg: float = 95.0) -> None:
        self._injected_clamp_override = np.full(6, float(requested_deg), dtype=np.float64)

    def clear_faults(self) -> None:
        self._injected_contact_channel = None
        self._injected_contact_ma = 0.0
        self._injected_clamp_override = None
        self._ms_since_last_packet = 0.0
        self._contact_halt_logged = False
        self._link_loss_logged = False
        self.safety_state = "normal"

    def reset(self) -> None:
        self.clear_faults()
        self.actual_angles = np.zeros(6, dtype=np.float64)
        self.last_target_angles = np.zeros(6, dtype=np.float64)
        self.servo_current_ma = np.full(6, 95.0, dtype=np.float64)
        self.servo_load_pct = np.full(6, 10.0, dtype=np.float64)

    def step(
        self,
        commanded_angles_deg: np.ndarray,
        *,
        dt_s: float = 0.02,
        packet_received: bool = True,
    ) -> HandStepResult:
        """Advance servo plant physics by dt_s through the immutable SafetyLayer."""
        events: list[SafetyEvent] = []
        raw_req = (
            self._injected_clamp_override.copy()
            if self._injected_clamp_override is not None
            else np.asarray(commanded_angles_deg, dtype=np.float64).reshape(6)
        )

        # 1. BR-C-01 hard angle clamp [0, 80] deg
        clamped_target, clamp_events = self.safety.clamp_angles(raw_req)
        events.extend(clamp_events)
        # Keep clamp override active for angle_clamp_test until faults are cleared.

        # 2. BR-A-01 wireless link-loss watchdog (150 ms)
        if packet_received:
            self._ms_since_last_packet = 0.0
            self._link_loss_logged = False
        else:
            self._ms_since_last_packet += max(dt_s, 0.0) * 1000.0

        if self._ms_since_last_packet >= self.safety.limits.link_loss_timeout_ms:
            self.safety_state = "link_loss_hold"
            if not self._link_loss_logged:
                self._link_loss_logged = True
                events.append(
                    SafetyEvent(
                        event_type="wireless_drop",
                        channel_id=None,
                        measured_value=round(self._ms_since_last_packet, 1),
                        details=(
                            f"No glove packet for {self._ms_since_last_packet:.1f} ms "
                            f"(>= {self.safety.limits.link_loss_timeout_ms} ms); "
                            "halted flexion and holding safe pose (BR-A-01)."
                        ),
                    )
                )
            # Hold safe position, relax servo torque current slightly
            self.servo_current_ma = np.full(6, 110.0, dtype=np.float64)
            self.servo_load_pct = np.full(6, 12.0, dtype=np.float64)
            return HandStepResult(
                target_angles_deg=clamped_target,
                actual_angles_deg=self.actual_angles.copy(),
                servo_current_ma=self.servo_current_ma.copy(),
                servo_load_pct=self.servo_load_pct.copy(),
                safety_state=self.safety_state,
                events=events,
            )

        # 3. Estimate servo current & enforce BR-A-01 contact current threshold (500 mA)
        norm_est = clamped_target / max(self.safety.limits.max_angle_deg, 1.0)
        est_currents = np.array(
            [95.0 + norm_est[i] * 240.0 + (i + 1) * 8.0 for i in range(6)],
            dtype=np.float64,
        )
        if self._injected_contact_channel is not None and 1 <= self._injected_contact_channel <= 6:
            est_currents[self._injected_contact_channel - 1] = self._injected_contact_ma

        # Hard current limit cap (800 mA, BR-C-01)
        capped_currents = self.safety.cap_current(est_currents)
        self.servo_current_ma = capped_currents
        self.servo_load_pct = np.clip(10.0 + (capped_currents - 95.0) / 7.5, -100.0, 100.0)

        contact_threshold = self.safety.limits.contact_current_threshold_ma
        overloaded = np.where(capped_currents > contact_threshold)[0]
        if len(overloaded) > 0:
            self.safety_state = "contact_halt"
            if not self._contact_halt_logged:
                self._contact_halt_logged = True
                idx = int(overloaded[0])
                events.append(
                    SafetyEvent(
                        event_type="contact_halt",
                        channel_id=idx + 1,
                        measured_value=round(float(capped_currents[idx]), 1),
                        details=(
                            f"Servo ch{idx + 1} current {capped_currents[idx]:.1f} mA exceeded "
                            f"contact threshold {contact_threshold:.1f} mA; "
                            "halted flexion and holding safe pose (BR-A-01)."
                        ),
                    )
                )
            # Halt flexion: hold current position without advancing toward clamped_target
            return HandStepResult(
                target_angles_deg=clamped_target,
                actual_angles_deg=self.actual_angles.copy(),
                servo_current_ma=self.servo_current_ma.copy(),
                servo_load_pct=self.servo_load_pct.copy(),
                safety_state=self.safety_state,
                events=events,
            )

        # 4. Normal operation: gentle first-order tracking filter + BR-C-01 slew cap (120 deg/s)
        self.safety_state = "normal"
        tau_s = 0.035  # ~35 ms responsive mechanical constant (no compounding slowdown)
        alpha = min(1.0, dt_s / (tau_s + dt_s))
        filtered_target = self.actual_angles + alpha * (clamped_target - self.actual_angles)
        self.actual_angles = self.safety.apply_slew_limit(self.actual_angles, filtered_target, dt_s)
        self.actual_angles = np.clip(
            self.actual_angles, self.safety.limits.min_angle_deg, self.safety.limits.max_angle_deg
        )
        self.last_target_angles = clamped_target.copy()

        return HandStepResult(
            target_angles_deg=clamped_target,
            actual_angles_deg=self.actual_angles.copy(),
            servo_current_ma=self.servo_current_ma.copy(),
            servo_load_pct=self.servo_load_pct.copy(),
            safety_state=self.safety_state,
            events=events,
        )
