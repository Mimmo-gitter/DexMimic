"""Synchronized 6-DoF demonstration frame recorder (BR-F-01, BR-COMP-01)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from dexmimic_iot.electrical import compute_replay_error
from dexmimic_iot.glove_node import GloveFrame
from dexmimic_iot.hand_controller import HandStepResult, SafetyEvent
from dexmimic_iot.model_runtime import InferenceResult

VALID_EVENT_TYPES = frozenset(
    {
        "fallback_interval",
        "wireless_drop",
        "contact_halt",
        "angle_clamped",
        "sensor_open_circuit",
        "sensor_short_fault",
    }
)


@dataclass
class RecordedSessionBundle:
    title: str
    sampling_rate_hz: int
    started_at: str
    ended_at: str
    status: str
    exclusion_reason: str | None
    notes: str | None
    samples: list[dict[str, Any]]
    events: list[dict[str, Any]]
    mean_replay_error_deg: float | None
    max_replay_error_deg: float | None
    frame_count: int


@dataclass
class _ActiveRecording:
    title: str
    sampling_rate_hz: int
    started_at: datetime
    notes: str | None = None
    samples: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    replay_errors: list[float] = field(default_factory=list)
    frame_count: int = 0
    last_sensor_faults: set[tuple[int, str]] = field(default_factory=set)


class SessionRecorder:
    """Buffers synchronized 6-DoF samples, E_replay(t), and discrete safety/fault events."""

    def __init__(self) -> None:
        self._active: _ActiveRecording | None = None

    @property
    def is_recording(self) -> bool:
        return self._active is not None

    def active_info(self) -> dict[str, Any] | None:
        if self._active is None:
            return None
        mean_err = (
            round(sum(self._active.replay_errors) / len(self._active.replay_errors), 4)
            if self._active.replay_errors
            else None
        )
        return {
            "recording": True,
            "title": self._active.title,
            "started_at": self._active.started_at.isoformat(),
            "sampling_rate_hz": self._active.sampling_rate_hz,
            "frame_count": self._active.frame_count,
            "sample_count": len(self._active.samples),
            "event_count": len(self._active.events),
            "mean_replay_error_deg": mean_err,
        }

    def start(self, *, title: str, sampling_rate_hz: int = 50, notes: str | None = None) -> None:
        if self._active is not None:
            raise RuntimeError("A recording session is already active.")
        self._active = _ActiveRecording(
            title=title,
            sampling_rate_hz=sampling_rate_hz,
            started_at=datetime.now(UTC),
            notes=notes,
        )

    def record_frame(
        self,
        *,
        glove_frame: GloveFrame,
        inference: InferenceResult,
        hand_step: HandStepResult,
        recorded_at: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """Append one synchronized 6-DoF frame and any newly triggered events."""
        if self._active is None:
            return []
        ts = recorded_at or datetime.now(UTC)
        if ts < self._active.started_at:
            ts = self._active.started_at
        ts_iso = ts.isoformat()
        emitted_events: list[dict[str, Any]] = []

        # Record all 6 channels atomically with shared timestamp
        for idx, ch in enumerate(glove_frame.channels):
            target_deg = round(float(hand_step.target_angles_deg[idx]), 2)
            actual_deg = round(float(hand_step.actual_angles_deg[idx]), 2)
            current_ma = round(float(hand_step.servo_current_ma[idx]), 1)
            load_pct = round(float(hand_step.servo_load_pct[idx]), 1)
            err = compute_replay_error(target_deg, actual_deg)
            self._active.replay_errors.append(err)
            self._active.samples.append(
                {
                    "recorded_at": ts_iso,
                    "channel_id": ch.channel_id,
                    "glove_adc_raw": int(ch.adc_raw),
                    "glove_calibrated_norm": round(float(ch.calibrated_norm), 4),
                    "target_angle_deg": target_deg,
                    "actual_angle_deg": actual_deg,
                    "servo_current_ma": current_ma,
                    "servo_load_pct": load_pct,
                }
            )

        # Sensor open/short edge events (deduplicated while fault remains steady)
        current_faults: set[tuple[int, str]] = set()
        for ch in glove_frame.channels:
            if ch.sensor_status in ("open_circuit", "short_fault"):
                ev_type = (
                    "sensor_open_circuit"
                    if ch.sensor_status == "open_circuit"
                    else "sensor_short_fault"
                )
                key = (ch.channel_id, ev_type)
                current_faults.add(key)
                if key not in self._active.last_sensor_faults:
                    ev = {
                        "channel_id": ch.channel_id,
                        "event_type": ev_type,
                        "occurred_at": ts_iso,
                        "measured_value": round(float(ch.voltage_v), 4),
                        "details": (
                            f"Channel {ch.channel_id} ({ch.channel_code}) "
                            f"reported {ch.sensor_status} ({ch.voltage_v:.4f} V)."
                        ),
                    }
                    self._active.events.append(ev)
                    emitted_events.append(ev)
        self._active.last_sensor_faults = current_faults

        # BR-A-02 fallback event
        if inference.fallback_triggered:
            ev = {
                "channel_id": None,
                "event_type": "fallback_interval",
                "occurred_at": ts_iso,
                "measured_value": round(float(inference.latency_ms), 3),
                "details": inference.reason or "Baseline fallback activated (BR-A-02).",
            }
            self._active.events.append(ev)
            emitted_events.append(ev)

        # Hand safety events (BR-C-01 / BR-A-01)
        for safety_ev in hand_step.events:
            ev = self._convert_safety_event(safety_ev, ts_iso)
            if ev is not None:
                self._active.events.append(ev)
                emitted_events.append(ev)

        self._active.frame_count += 1
        return emitted_events

    @staticmethod
    def _convert_safety_event(safety_ev: SafetyEvent, fallback_ts: str) -> dict[str, Any] | None:
        if safety_ev.event_type not in VALID_EVENT_TYPES:
            return None
        return {
            "channel_id": safety_ev.channel_id,
            "event_type": safety_ev.event_type,
            "occurred_at": (
                safety_ev.occurred_at.isoformat() if safety_ev.occurred_at else fallback_ts
            ),
            "measured_value": float(safety_ev.measured_value),
            "details": safety_ev.details,
        }

    def stop(
        self,
        *,
        mark_failed: bool = False,
        exclusion_reason: str | None = None,
        notes: str | None = None,
    ) -> RecordedSessionBundle:
        if self._active is None:
            raise RuntimeError("No active recording session to stop.")
        rec = self._active
        self._active = None
        ended_at = datetime.now(UTC)
        # Ensure ended_at is strictly after started_at and >= latest sample timestamp
        if rec.samples:
            max_sample_ts = max(datetime.fromisoformat(s["recorded_at"]) for s in rec.samples)
            if ended_at <= max_sample_ts:
                ended_at = max_sample_ts
        if ended_at <= rec.started_at:
            from datetime import timedelta

            ended_at = rec.started_at + timedelta(milliseconds=50)

        status = "failed_excluded" if mark_failed else "valid"
        reason = (exclusion_reason or "operator_flagged") if mark_failed else None
        mean_err = (
            round(sum(rec.replay_errors) / len(rec.replay_errors), 4) if rec.replay_errors else None
        )
        max_err = round(max(rec.replay_errors), 4) if rec.replay_errors else None
        return RecordedSessionBundle(
            title=rec.title,
            sampling_rate_hz=rec.sampling_rate_hz,
            started_at=rec.started_at.isoformat(),
            ended_at=ended_at.isoformat(),
            status=status,
            exclusion_reason=reason,
            notes=notes if notes is not None else rec.notes,
            samples=rec.samples,
            events=rec.events,
            mean_replay_error_deg=mean_err,
            max_replay_error_deg=max_err,
            frame_count=rec.frame_count,
        )
