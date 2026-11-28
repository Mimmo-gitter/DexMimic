from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class TelemetrySampleIn(BaseModel):
    recorded_at: datetime
    channel_id: int = Field(..., ge=1, le=8)
    glove_adc_raw: int = Field(..., ge=0, le=32767, examples=[17731])
    glove_calibrated_norm: float = Field(..., ge=0.0, le=1.0, examples=[0.52])
    target_angle_deg: float = Field(..., ge=0.0, le=180.0, examples=[45.0])
    actual_angle_deg: float = Field(..., ge=0.0, le=180.0, examples=[42.5])
    servo_current_ma: float = Field(..., ge=0.0, examples=[185.0])
    servo_load_pct: float = Field(..., ge=-100.0, le=100.0, examples=[22.5])


class TelemetryBatchCreate(BaseModel):
    samples: list[TelemetrySampleIn] = Field(..., min_length=1, max_length=10000)


class TelemetryBatchResponse(BaseModel):
    session_id: UUID
    inserted_count: int
    batch_mean_replay_error_deg: float
    detected_fault_samples: int
    auto_flagged_excluded: bool


class TelemetrySampleRead(BaseModel):
    recorded_at: datetime
    session_id: UUID
    channel_id: int
    glove_adc_raw: int
    glove_voltage_v: float
    glove_resistance_ohm: float | None
    sensor_status: str
    glove_calibrated_norm: float
    target_angle_deg: float
    actual_angle_deg: float
    replay_error_deg: float
    servo_current_ma: float
    servo_load_pct: float


class DofReplayError(BaseModel):
    channel_id: int
    channel_code: str
    sample_count: int
    mean_replay_error_deg: float
    max_replay_error_deg: float
    p95_replay_error_deg: float


class SessionReplayErrorReport(BaseModel):
    session_id: UUID
    tolerance_deg: float
    exceeds_tolerance: bool
    total_samples: int
    overall_mean_replay_error_deg: float | None
    overall_max_replay_error_deg: float | None
    per_channel: list[DofReplayError]
