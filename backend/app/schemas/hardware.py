from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAC_REGEX = r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$"
ADS1115_GAINS = (
    Decimal("6.144"),
    Decimal("4.096"),
    Decimal("2.048"),
    Decimal("1.024"),
    Decimal("0.512"),
    Decimal("0.256"),
)
ADS1115_RATES = (8, 16, 32, 64, 128, 250, 475, 860)


class GloveCreate(BaseModel):
    device_code: str = Field(..., min_length=2, max_length=64, examples=["GLOVE-XIAO-02"])
    name: str = Field(..., min_length=2, max_length=120, examples=["DexMimic Right-Hand Glove #2"])
    mcu_model: str = Field(default="Seeed XIAO ESP32C3", max_length=64)
    hand_side: Literal["right", "left"] = "right"
    mac_address: str | None = Field(default=None, pattern=MAC_REGEX, examples=["AA:BB:CC:DD:EE:02"])
    firmware_version: str = Field(default="0.1.0", max_length=32)
    power_mode: Literal["option_a_usbc", "option_b_lipo"] = "option_a_usbc"
    vdd_volts: Decimal = Field(default=Decimal("3.300"), gt=0, le=Decimal("5.500"))
    pullup_ohms: Decimal = Field(default=Decimal("22000.0"), gt=0)
    adc_gain_fs_volts: Decimal = Field(default=Decimal("4.096"))
    adc_sample_rate_sps: int = Field(default=860)
    open_fault_volts: Decimal = Field(default=Decimal("3.150"), gt=0)
    short_fault_volts: Decimal = Field(default=Decimal("0.200"), ge=0)
    rc_filter_cap_nf: Decimal = Field(default=Decimal("100.0"), gt=0)

    @model_validator(mode="after")
    def validate_electrical_bounds(self) -> "GloveCreate":
        if self.adc_gain_fs_volts not in ADS1115_GAINS:
            raise ValueError(f"adc_gain_fs_volts must be one of {[str(g) for g in ADS1115_GAINS]}")
        if self.adc_sample_rate_sps not in ADS1115_RATES:
            raise ValueError(f"adc_sample_rate_sps must be one of {list(ADS1115_RATES)}")
        if self.open_fault_volts > self.vdd_volts:
            raise ValueError("open_fault_volts cannot exceed vdd_volts")
        if self.short_fault_volts >= self.open_fault_volts:
            raise ValueError("short_fault_volts must be strictly less than open_fault_volts")
        return self


class GloveUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    firmware_version: str | None = Field(default=None, max_length=32)
    power_mode: Literal["option_a_usbc", "option_b_lipo"] | None = None
    vdd_volts: Decimal | None = Field(default=None, gt=0, le=Decimal("5.500"))
    pullup_ohms: Decimal | None = Field(default=None, gt=0)
    adc_gain_fs_volts: Decimal | None = None
    adc_sample_rate_sps: int | None = None
    open_fault_volts: Decimal | None = Field(default=None, gt=0)
    short_fault_volts: Decimal | None = Field(default=None, ge=0)
    rc_filter_cap_nf: Decimal | None = Field(default=None, gt=0)
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_optional_bounds(self) -> "GloveUpdate":
        if self.adc_gain_fs_volts is not None and self.adc_gain_fs_volts not in ADS1115_GAINS:
            raise ValueError(f"adc_gain_fs_volts must be one of {[str(g) for g in ADS1115_GAINS]}")
        if self.adc_sample_rate_sps is not None and self.adc_sample_rate_sps not in ADS1115_RATES:
            raise ValueError(f"adc_sample_rate_sps must be one of {list(ADS1115_RATES)}")
        return self


class GloveRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    device_code: str
    name: str
    mcu_model: str
    hand_side: str
    mac_address: str | None
    firmware_version: str
    power_mode: str
    vdd_volts: Decimal
    pullup_ohms: Decimal
    adc_gain_fs_volts: Decimal
    adc_sample_rate_sps: int
    open_fault_volts: Decimal
    short_fault_volts: Decimal
    rc_filter_cap_nf: Decimal
    is_active: bool
    registered_by: UUID
    created_at: datetime


class HandCreate(BaseModel):
    device_code: str = Field(..., min_length=2, max_length=64, examples=["HAND-S3-02"])
    name: str = Field(..., min_length=2, max_length=120, examples=["DexMimic Tendon Hand #2"])
    mcu_model: str = Field(default="Waveshare ESP32-S3 16MB", max_length=64)
    servo_brand: Literal["feetech", "dynamixel"] = "feetech"
    servo_model: str = Field(..., min_length=2, max_length=64, examples=["Feetech STS3215"])
    mac_address: str | None = Field(default=None, pattern=MAC_REGEX, examples=["AA:BB:CC:DD:FF:02"])
    firmware_version: str = Field(default="0.1.0", max_length=32)
    wireless_protocol: Literal["esp_now", "ble"] = "esp_now"
    max_angle_deg: Decimal = Field(default=Decimal("80.00"), gt=0, le=Decimal("180.00"))
    max_speed_deg_s: Decimal = Field(default=Decimal("120.00"), gt=0)
    max_current_ma: Decimal = Field(default=Decimal("800.00"), gt=0)
    contact_current_threshold_ma: Decimal = Field(default=Decimal("500.00"), gt=0)
    link_loss_timeout_ms: int = Field(default=150, gt=0)

    @model_validator(mode="after")
    def validate_safety_thresholds(self) -> "HandCreate":
        if self.contact_current_threshold_ma > self.max_current_ma:
            raise ValueError("contact_current_threshold_ma cannot exceed max_current_ma")
        return self


class HandUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    firmware_version: str | None = Field(default=None, max_length=32)
    wireless_protocol: Literal["esp_now", "ble"] | None = None
    max_angle_deg: Decimal | None = Field(default=None, gt=0, le=Decimal("180.00"))
    max_speed_deg_s: Decimal | None = Field(default=None, gt=0)
    max_current_ma: Decimal | None = Field(default=None, gt=0)
    contact_current_threshold_ma: Decimal | None = Field(default=None, gt=0)
    link_loss_timeout_ms: int | None = Field(default=None, gt=0)
    is_active: bool | None = None


class HandRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    device_code: str
    name: str
    mcu_model: str
    servo_brand: str
    servo_model: str
    mac_address: str | None
    firmware_version: str
    wireless_protocol: str
    max_angle_deg: Decimal
    max_speed_deg_s: Decimal
    max_current_ma: Decimal
    contact_current_threshold_ma: Decimal
    link_loss_timeout_ms: int
    is_active: bool
    registered_by: UUID
    created_at: datetime


class DofChannelUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=64)
    anatomical_joint: str | None = Field(default=None, min_length=2, max_length=64)
    is_active: bool | None = None


class DofChannelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    display_name: str
    anatomical_joint: str
    adc_i2c_address: str
    adc_pin: int
    is_active: bool
