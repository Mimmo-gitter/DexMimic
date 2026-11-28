from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class CalibrationChannelCreate(BaseModel):
    channel_id: int = Field(..., ge=1, le=8)
    flat_adc_raw: int = Field(..., gt=0, lt=32767, examples=[14042])
    bent_adc_raw: int = Field(..., gt=0, lt=32767, examples=[20412])
    min_angle_deg: Decimal = Field(default=Decimal("0.00"), ge=0, le=Decimal("180.00"))
    max_angle_deg: Decimal = Field(default=Decimal("80.00"), gt=0, le=Decimal("180.00"))
    smoothing_alpha: Decimal = Field(default=Decimal("0.250"), gt=0, le=Decimal("1.000"))

    @model_validator(mode="after")
    def validate_monotonic_divider(self) -> "CalibrationChannelCreate":
        if self.bent_adc_raw <= self.flat_adc_raw:
            raise ValueError(
                "bent_adc_raw must be strictly greater than flat_adc_raw "
                "(low-side voltage divider has monotonic positive slope with bend)"
            )
        if self.max_angle_deg <= self.min_angle_deg:
            raise ValueError("max_angle_deg must be strictly greater than min_angle_deg")
        return self


class CalibrationChannelRead(BaseModel):
    channel_id: int
    channel_code: str
    flat_adc_raw: int
    bent_adc_raw: int
    flat_voltage_v: float
    bent_voltage_v: float
    flat_resistance_ohm: float | None
    bent_resistance_ohm: float | None
    flat_sensor_status: str
    bent_sensor_status: str
    min_angle_deg: Decimal
    max_angle_deg: Decimal
    smoothing_alpha: Decimal


class CalibrationCreate(BaseModel):
    glove_id: UUID
    profile_name: str = Field(..., min_length=2, max_length=120, examples=["Morning Calibration"])
    notes: str | None = None
    channels: list[CalibrationChannelCreate] = Field(..., min_length=1, max_length=8)

    @model_validator(mode="after")
    def validate_unique_channels(self) -> "CalibrationCreate":
        ids = [c.channel_id for c in self.channels]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate channel_id entries in calibration profile")
        return self


class CalibrationUpdate(BaseModel):
    profile_name: str | None = Field(default=None, min_length=2, max_length=120)
    notes: str | None = None
    channels: list[CalibrationChannelCreate] | None = Field(
        default=None, min_length=1, max_length=8
    )


class CalibrationRead(BaseModel):
    id: UUID
    operator_id: UUID
    glove_id: UUID
    profile_name: str
    calibration_version: int
    notes: str | None
    calibrated_at: datetime
    channels: list[CalibrationChannelRead]


class CalibrationChannelDrift(BaseModel):
    channel_id: int
    channel_code: str
    delta_flat_adc: int
    delta_bent_adc: int
    delta_flat_voltage_v: float
    delta_bent_voltage_v: float
    delta_flat_resistance_ohm: float | None
    delta_bent_resistance_ohm: float | None


class CalibrationCompareResponse(BaseModel):
    base_calibration_id: UUID
    target_calibration_id: UUID
    base_version: int
    target_version: int
    glove_id: UUID
    channel_drifts: list[CalibrationChannelDrift]
