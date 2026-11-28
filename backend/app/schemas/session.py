from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.summary import EpisodeSummaryRead

DatasetSplit = Literal["unassigned", "train", "held_out"]
SessionStatus = Literal["valid", "failed_excluded"]
ExclusionReason = Literal["operator_flagged", "replay_error_exceeded", "hardware_fault"]
EventType = Literal[
    "fallback_interval",
    "wireless_drop",
    "contact_halt",
    "angle_clamped",
    "sensor_open_circuit",
    "sensor_short_fault",
]


class SessionCreate(BaseModel):
    glove_id: UUID
    hand_id: UUID
    calibration_id: UUID
    model_id: UUID
    title: str = Field(..., min_length=2, max_length=160, examples=["Power Grasp Trial #04"])
    sampling_rate_hz: int = Field(default=50, ge=1, le=860)
    dataset_split: DatasetSplit = "unassigned"
    status: SessionStatus = "valid"
    exclusion_reason: ExclusionReason | None = None
    started_at: datetime
    ended_at: datetime
    notes: str | None = None

    @model_validator(mode="after")
    def validate_session_rules(self) -> "SessionCreate":
        if self.ended_at <= self.started_at:
            raise ValueError("ended_at must be strictly after started_at")
        if self.status == "valid" and self.exclusion_reason is not None:
            raise ValueError("exclusion_reason must be null when status is 'valid'")
        if self.status == "failed_excluded" and self.exclusion_reason is None:
            raise ValueError("exclusion_reason is required when status is 'failed_excluded'")
        return self


class SessionUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=160)
    dataset_split: DatasetSplit | None = None
    status: SessionStatus | None = None
    exclusion_reason: ExclusionReason | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def validate_flag_consistency(self) -> "SessionUpdate":
        if self.status == "valid" and self.exclusion_reason is not None:
            raise ValueError("exclusion_reason must be null when setting status to 'valid'")
        if self.status == "failed_excluded" and self.exclusion_reason is None:
            raise ValueError("exclusion_reason is required when flagging status 'failed_excluded'")
        return self


class SessionEventCreate(BaseModel):
    channel_id: int | None = Field(default=None, ge=1, le=8)
    event_type: EventType
    occurred_at: datetime
    resolved_at: datetime | None = None
    measured_value: float | None = None
    details: str | None = None

    @model_validator(mode="after")
    def validate_times(self) -> "SessionEventCreate":
        if self.resolved_at is not None and self.resolved_at < self.occurred_at:
            raise ValueError("resolved_at cannot be earlier than occurred_at")
        return self


class SessionEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    session_id: UUID
    channel_id: int | None
    event_type: str
    occurred_at: datetime
    resolved_at: datetime | None
    measured_value: float | None
    details: str | None


class SessionRead(BaseModel):
    id: UUID
    operator_id: UUID
    glove_id: UUID
    hand_id: UUID
    calibration_id: UUID
    model_id: UUID
    title: str
    sampling_rate_hz: int
    dataset_split: str
    status: str
    exclusion_reason: str | None
    started_at: datetime
    ended_at: datetime
    duration_sec: float
    notes: str | None
    created_at: datetime
    sample_count: int = 0
    mean_replay_error_deg: float | None = None
    max_replay_error_deg: float | None = None
    mean_servo_current_ma: float | None = None


class SessionDetailRead(SessionRead):
    events: list[SessionEventRead] = Field(default_factory=list)
    summary: EpisodeSummaryRead | None = None
