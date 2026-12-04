from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.hardware import GloveDevice, HandDevice


class DemonstrationSession(Base):
    """Synchronized glove-and-hand demonstration episode archived in the catalogue (BR-F-01)."""

    __tablename__ = "demonstration_sessions"
    __table_args__ = (
        CheckConstraint(
            "sampling_rate_hz BETWEEN 1 AND 860",
            name="valid_sampling_rate_hz",
        ),
        CheckConstraint(
            "dataset_split IN ('unassigned', 'train', 'held_out')",
            name="valid_dataset_split",
        ),
        CheckConstraint(
            "status IN ('valid', 'failed_excluded')",
            name="valid_session_status",
        ),
        CheckConstraint(
            "(status = 'valid' AND exclusion_reason IS NULL) OR "
            "(status = 'failed_excluded' AND exclusion_reason IN "
            "('operator_flagged', 'replay_error_exceeded', 'hardware_fault'))",
            name="br_i_01_exclusion_consistency",
        ),
        CheckConstraint("ended_at > started_at", name="valid_session_time_window"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    operator_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    glove_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("glove_devices.id", ondelete="RESTRICT"),
        nullable=False,
    )
    hand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hand_devices.id", ondelete="RESTRICT"),
        nullable=False,
    )
    calibration_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("calibration_profiles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("translation_models.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    sampling_rate_hz: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=50)
    dataset_split: Mapped[str] = mapped_column(String(16), nullable=False, default="unassigned")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="valid", index=True)
    exclusion_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    glove: Mapped[GloveDevice] = relationship()
    hand: Mapped[HandDevice] = relationship()
    events: Mapped[list[SessionEvent]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
    )
    summary: Mapped[EpisodeSummary | None] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        uselist=False,
    )


class TelemetrySample(Base):
    """TimescaleDB hypertable for synchronized per-DoF telemetry frames (BR-F-01, BR-COMP-01)."""

    __tablename__ = "telemetry_samples"
    __table_args__ = (
        CheckConstraint("glove_adc_raw BETWEEN 0 AND 32767", name="valid_glove_adc_raw"),
        CheckConstraint(
            "glove_calibrated_norm >= 0.0 AND glove_calibrated_norm <= 1.0",
            name="valid_glove_calibrated_norm",
        ),
        CheckConstraint(
            "target_angle_deg >= 0.0 AND target_angle_deg <= 180.0",
            name="valid_target_angle_deg",
        ),
        CheckConstraint(
            "actual_angle_deg >= 0.0 AND actual_angle_deg <= 180.0",
            name="valid_actual_angle_deg",
        ),
        CheckConstraint("servo_current_ma >= 0.0", name="valid_servo_current_ma"),
        CheckConstraint(
            "servo_load_pct >= -100.0 AND servo_load_pct <= 100.0",
            name="valid_servo_load_pct",
        ),
        Index(
            "ix_telemetry_session_channel_time",
            "session_id",
            "channel_id",
            "recorded_at",
        ),
    )

    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("demonstration_sessions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    channel_id: Mapped[int] = mapped_column(
        SmallInteger,
        ForeignKey("dof_channels.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    glove_adc_raw: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    glove_calibrated_norm: Mapped[float] = mapped_column(Float, nullable=False)
    target_angle_deg: Mapped[float] = mapped_column(Float, nullable=False)
    actual_angle_deg: Mapped[float] = mapped_column(Float, nullable=False)
    servo_current_ma: Mapped[float] = mapped_column(Float, nullable=False)
    servo_load_pct: Mapped[float] = mapped_column(Float, nullable=False)


class SessionEvent(Base):
    """Discrete safety, fallback, and sensor fault events logged in a session (BR-A-01, BR-A-02)."""

    __tablename__ = "session_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('fallback_interval', 'wireless_drop', 'contact_halt', "
            "'angle_clamped', 'sensor_open_circuit', 'sensor_short_fault')",
            name="valid_event_type",
        ),
        CheckConstraint(
            "resolved_at IS NULL OR resolved_at >= occurred_at",
            name="valid_event_resolution_time",
        ),
        Index("ix_session_events_session_time", "session_id", "occurred_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("demonstration_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    channel_id: Mapped[int | None] = mapped_column(
        SmallInteger,
        ForeignKey("dof_channels.id", ondelete="RESTRICT"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    measured_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)

    session: Mapped[DemonstrationSession] = relationship(back_populates="events")


class EpisodeSummary(Base):
    """Optional plain-text episode summary isolated from numerical control data (MF-10, CR-7)."""

    __tablename__ = "episode_summaries"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("demonstration_sessions.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    llm_provider: Mapped[str] = mapped_column(String(64), nullable=False)
    llm_model_name: Mapped[str] = mapped_column(String(64), nullable=False)
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    generated_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    session: Mapped[DemonstrationSession] = relationship(back_populates="summary")
