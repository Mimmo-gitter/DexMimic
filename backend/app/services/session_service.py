from typing import Any

from app.core.electrical import (
    adc_raw_to_volts,
    compute_replay_error,
    volts_to_flex_resistance_ohms,
)
from app.models.hardware import GloveDevice
from app.models.session import DemonstrationSession, TelemetrySample
from app.schemas.session import SessionDetailRead, SessionEventRead, SessionRead
from app.schemas.summary import EpisodeSummaryRead
from app.schemas.telemetry import TelemetrySampleRead


def build_session_read(
    session: DemonstrationSession,
    metrics: dict[str, Any] | None = None,
) -> SessionRead:
    m = metrics or {}
    duration_sec = round((session.ended_at - session.started_at).total_seconds(), 3)
    return SessionRead(
        id=session.id,
        operator_id=session.operator_id,
        glove_id=session.glove_id,
        hand_id=session.hand_id,
        calibration_id=session.calibration_id,
        model_id=session.model_id,
        title=session.title,
        sampling_rate_hz=session.sampling_rate_hz,
        dataset_split=session.dataset_split,
        status=session.status,
        exclusion_reason=session.exclusion_reason,
        started_at=session.started_at,
        ended_at=session.ended_at,
        duration_sec=duration_sec,
        notes=session.notes,
        created_at=session.created_at,
        sample_count=int(m.get("sample_count", 0)),
        mean_replay_error_deg=m.get("mean_replay_error_deg"),
        max_replay_error_deg=m.get("max_replay_error_deg"),
        mean_servo_current_ma=m.get("mean_servo_current_ma"),
    )


def build_session_detail_read(
    session: DemonstrationSession,
    metrics: dict[str, Any] | None = None,
) -> SessionDetailRead:
    base = build_session_read(session, metrics)
    events = [SessionEventRead.model_validate(ev) for ev in session.events]
    summary = (
        EpisodeSummaryRead.model_validate(session.summary) if session.summary is not None else None
    )
    return SessionDetailRead(
        **base.model_dump(),
        events=events,
        summary=summary,
    )


def enrich_telemetry_sample(sample: TelemetrySample, glove: GloveDevice) -> TelemetrySampleRead:
    volts = adc_raw_to_volts(sample.glove_adc_raw, float(glove.adc_gain_fs_volts))
    resistance, status = volts_to_flex_resistance_ohms(
        volts,
        vdd_volts=float(glove.vdd_volts),
        pullup_ohms=float(glove.pullup_ohms),
        open_fault_volts=float(glove.open_fault_volts),
        short_fault_volts=float(glove.short_fault_volts),
    )
    return TelemetrySampleRead(
        recorded_at=sample.recorded_at,
        session_id=sample.session_id,
        channel_id=sample.channel_id,
        glove_adc_raw=sample.glove_adc_raw,
        glove_voltage_v=volts,
        glove_resistance_ohm=resistance,
        sensor_status=status,
        glove_calibrated_norm=sample.glove_calibrated_norm,
        target_angle_deg=sample.target_angle_deg,
        actual_angle_deg=sample.actual_angle_deg,
        replay_error_deg=compute_replay_error(sample.target_angle_deg, sample.actual_angle_deg),
        servo_current_ma=sample.servo_current_ma,
        servo_load_pct=sample.servo_load_pct,
    )
