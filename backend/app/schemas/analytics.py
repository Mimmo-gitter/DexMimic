from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

DriftVerdict = Literal[
    "healthy",
    "recalibration_advised",
    "sensor_degraded",
    "insufficient_history",
]


class CalibrationSnapshotPoint(BaseModel):
    calibration_id: UUID
    calibration_version: int
    calibrated_at: datetime
    flat_resistance_ohm: float | None
    bent_resistance_ohm: float | None


class ChannelDriftTrend(BaseModel):
    channel_id: int
    channel_code: str
    sample_versions: int
    flat_slope_ohm_per_day: float | None
    bent_slope_ohm_per_day: float | None
    flat_drift_pct: float | None
    bent_drift_pct: float | None
    dynamic_range_change_pct: float | None
    verdict: DriftVerdict
    snapshots: list[CalibrationSnapshotPoint]


class GloveDriftTrendResponse(BaseModel):
    glove_id: UUID
    device_code: str
    profile_count: int
    overall_verdict: DriftVerdict
    localized_message: str
    warning_threshold_pct: float
    critical_threshold_pct: float
    channels: list[ChannelDriftTrend]


class DofKinematicMetrics(BaseModel):
    channel_id: int
    channel_code: str
    sample_count: int
    mae_deg: float
    rmse_deg: float
    p95_error_deg: float
    max_error_deg: float
    pearson_r: float
    phase_lag_ms: float
    peak_velocity: float
    velocity_unit: str
    mean_current_ma: float
    peak_current_ma: float


class SessionKinematicsResponse(BaseModel):
    session_id: UUID
    title: str
    status: str
    unit_system: str
    duration_sec: float
    fallback_duration_sec: float
    fallback_ratio_pct: float
    overall_mae_deg: float | None
    overall_rmse_deg: float | None
    peak_velocity: float
    velocity_limit: float
    velocity_unit: str
    peak_servo_current_ma: float
    contact_threshold_ma: float
    quality_score: float
    per_channel: list[DofKinematicMetrics]


class TimeseriesPoint(BaseModel):
    bucket_ts: datetime
    channel_id: int
    channel_code: str
    mean_target_angle_deg: float
    mean_actual_angle_deg: float
    mean_replay_error_deg: float
    mean_servo_current_ma: float
    sample_count: int


class SessionTimeseriesResponse(BaseModel):
    session_id: UUID
    bucket_ms: int
    points: list[TimeseriesPoint]


class SystemOverviewResponse(BaseModel):
    total_sessions: int
    valid_sessions: int
    failed_excluded_sessions: int
    split_counts: dict[str, int]
    exclusion_reason_counts: dict[str, int]
    total_telemetry_samples: int
    safety_event_counts: dict[str, int]
    total_models: int
    active_model_version: str | None
    mean_valid_replay_error_deg: float | None


class AutoSplitRequest(BaseModel):
    train_ratio: float | None = Field(default=None, gt=0.1, lt=0.95)


class AutoSplitResponse(BaseModel):
    train_ratio_used: float
    assigned_train_count: int
    assigned_held_out_count: int
    skipped_excluded_count: int
    train_session_ids: list[UUID]
    held_out_session_ids: list[UUID]
