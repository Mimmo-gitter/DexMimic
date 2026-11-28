from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class GloveDevice(Base):
    """Registered wearable sensor glove hardware unit (Seeed XIAO ESP32C3 + dual ADS1115)."""

    __tablename__ = "glove_devices"
    __table_args__ = (
        CheckConstraint("hand_side IN ('right', 'left')", name="valid_hand_side"),
        CheckConstraint(
            "power_mode IN ('option_a_usbc', 'option_b_lipo')",
            name="valid_power_mode",
        ),
        CheckConstraint("vdd_volts > 0 AND vdd_volts <= 5.500", name="valid_vdd_volts"),
        CheckConstraint("pullup_ohms > 0", name="valid_pullup_ohms"),
        CheckConstraint(
            "adc_gain_fs_volts IN (6.144, 4.096, 2.048, 1.024, 0.512, 0.256)",
            name="valid_ads1115_gain",
        ),
        CheckConstraint(
            "adc_sample_rate_sps IN (8, 16, 32, 64, 128, 250, 475, 860)",
            name="valid_ads1115_sps",
        ),
        CheckConstraint(
            "open_fault_volts > 0 AND open_fault_volts <= vdd_volts",
            name="valid_open_fault_volts",
        ),
        CheckConstraint(
            "short_fault_volts >= 0 AND short_fault_volts < open_fault_volts",
            name="valid_short_fault_volts",
        ),
        CheckConstraint("rc_filter_cap_nf > 0", name="valid_rc_filter_cap"),
        CheckConstraint(
            "mac_address IS NULL OR mac_address ~ '^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$'",
            name="valid_glove_mac",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    device_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    mcu_model: Mapped[str] = mapped_column(String(64), nullable=False, default="Seeed XIAO ESP32C3")
    hand_side: Mapped[str] = mapped_column(String(8), nullable=False, default="right")
    mac_address: Mapped[str | None] = mapped_column(String(17), unique=True, nullable=True)
    firmware_version: Mapped[str] = mapped_column(String(32), nullable=False, default="0.1.0")
    power_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="option_a_usbc")
    vdd_volts: Mapped[Decimal] = mapped_column(
        Numeric(5, 3), nullable=False, default=Decimal("3.300")
    )
    pullup_ohms: Mapped[Decimal] = mapped_column(
        Numeric(8, 1), nullable=False, default=Decimal("22000.0")
    )
    adc_gain_fs_volts: Mapped[Decimal] = mapped_column(
        Numeric(5, 3), nullable=False, default=Decimal("4.096")
    )
    adc_sample_rate_sps: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=860)
    open_fault_volts: Mapped[Decimal] = mapped_column(
        Numeric(5, 3), nullable=False, default=Decimal("3.150")
    )
    short_fault_volts: Mapped[Decimal] = mapped_column(
        Numeric(5, 3), nullable=False, default=Decimal("0.200")
    )
    rc_filter_cap_nf: Mapped[Decimal] = mapped_column(
        Numeric(6, 1), nullable=False, default=Decimal("100.0")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    registered_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class HandDevice(Base):
    """Registered tendon-driven robotic hand controller (Waveshare ESP32-S3 + 6 smart servos)."""

    __tablename__ = "hand_devices"
    __table_args__ = (
        CheckConstraint("servo_brand IN ('feetech', 'dynamixel')", name="valid_servo_brand"),
        CheckConstraint(
            "wireless_protocol IN ('esp_now', 'ble')",
            name="valid_wireless_protocol",
        ),
        CheckConstraint(
            "max_angle_deg > 0 AND max_angle_deg <= 180.00",
            name="valid_max_angle_deg",
        ),
        CheckConstraint("max_speed_deg_s > 0", name="valid_max_speed_deg_s"),
        CheckConstraint("max_current_ma > 0", name="valid_max_current_ma"),
        CheckConstraint(
            "contact_current_threshold_ma > 0 AND contact_current_threshold_ma <= max_current_ma",
            name="valid_contact_current",
        ),
        CheckConstraint("link_loss_timeout_ms > 0", name="valid_link_loss_timeout"),
        CheckConstraint(
            "mac_address IS NULL OR mac_address ~ '^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$'",
            name="valid_hand_mac",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    device_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    mcu_model: Mapped[str] = mapped_column(
        String(64), nullable=False, default="Waveshare ESP32-S3 16MB"
    )
    servo_brand: Mapped[str] = mapped_column(String(24), nullable=False)
    servo_model: Mapped[str] = mapped_column(String(64), nullable=False)
    mac_address: Mapped[str | None] = mapped_column(String(17), unique=True, nullable=True)
    firmware_version: Mapped[str] = mapped_column(String(32), nullable=False, default="0.1.0")
    wireless_protocol: Mapped[str] = mapped_column(String(16), nullable=False, default="esp_now")
    max_angle_deg: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("80.00")
    )
    max_speed_deg_s: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("120.00")
    )
    max_current_ma: Mapped[Decimal] = mapped_column(
        Numeric(7, 2), nullable=False, default=Decimal("800.00")
    )
    contact_current_threshold_ma: Mapped[Decimal] = mapped_column(
        Numeric(7, 2), nullable=False, default=Decimal("500.00")
    )
    link_loss_timeout_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=150)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    registered_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class DofChannel(Base):
    """Mapping of anatomical DoF channels to physical ADS1115 pins (6 active + 2 spare)."""

    __tablename__ = "dof_channels"
    __table_args__ = (
        CheckConstraint("id BETWEEN 1 AND 8", name="valid_channel_id"),
        CheckConstraint("adc_i2c_address IN ('0x48', '0x49')", name="valid_i2c_address"),
        CheckConstraint("adc_pin BETWEEN 0 AND 3", name="valid_adc_pin"),
        UniqueConstraint("adc_i2c_address", "adc_pin", name="uq_dof_adc_address_pin"),
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(64), nullable=False)
    anatomical_joint: Mapped[str] = mapped_column(String(64), nullable=False)
    adc_i2c_address: Mapped[str] = mapped_column(String(4), nullable=False)
    adc_pin: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
