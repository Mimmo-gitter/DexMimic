from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.hardware import DofChannel, GloveDevice


class CalibrationProfile(Base):
    """Versioned calibration snapshot for a specific operator and sensor glove (MF-2)."""

    __tablename__ = "calibration_profiles"
    __table_args__ = (
        CheckConstraint("calibration_version >= 1", name="valid_calibration_version"),
        UniqueConstraint(
            "operator_id",
            "glove_id",
            "calibration_version",
            name="uq_calibration_operator_glove_version",
        ),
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
        index=True,
    )
    profile_name: Mapped[str] = mapped_column(String(120), nullable=False)
    calibration_version: Mapped[int] = mapped_column(Integer, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    calibrated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    glove: Mapped[GloveDevice] = relationship()
    channel_params: Mapped[list[CalibrationChannelParam]] = relationship(
        back_populates="profile",
        cascade="all, delete-orphan",
        order_by="CalibrationChannelParam.channel_id",
    )


class CalibrationChannelParam(Base):
    """Per-DoF flat/bent ADC calibration points enforcing monotonic low-side divider slope."""

    __tablename__ = "calibration_channel_params"
    __table_args__ = (
        CheckConstraint(
            "flat_adc_raw > 0 AND flat_adc_raw < 32767",
            name="valid_flat_adc_raw",
        ),
        CheckConstraint(
            "bent_adc_raw > flat_adc_raw AND bent_adc_raw < 32767",
            name="valid_monotonic_bent_adc_raw",
        ),
        CheckConstraint("min_angle_deg >= 0.00", name="valid_min_angle_deg"),
        CheckConstraint(
            "max_angle_deg > min_angle_deg AND max_angle_deg <= 180.00",
            name="valid_max_angle_range",
        ),
        CheckConstraint(
            "smoothing_alpha > 0 AND smoothing_alpha <= 1.000",
            name="valid_smoothing_alpha",
        ),
    )

    calibration_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("calibration_profiles.id", ondelete="CASCADE"),
        primary_key=True,
    )
    channel_id: Mapped[int] = mapped_column(
        SmallInteger,
        ForeignKey("dof_channels.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    flat_adc_raw: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    bent_adc_raw: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    min_angle_deg: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0.00")
    )
    max_angle_deg: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("80.00")
    )
    smoothing_alpha: Mapped[Decimal] = mapped_column(
        Numeric(4, 3), nullable=False, default=Decimal("0.250")
    )

    profile: Mapped[CalibrationProfile] = relationship(back_populates="channel_params")
    channel: Mapped[DofChannel] = relationship()
