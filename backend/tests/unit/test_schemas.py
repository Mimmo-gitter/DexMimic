from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.calibration import CalibrationChannelCreate, CalibrationCreate
from app.schemas.telemetry import TelemetryBatchCreate, TelemetrySampleIn


def test_calibration_channel_requires_monotonic_adc_and_angles() -> None:
    valid = CalibrationChannelCreate(
        channel_id=1,
        flat_adc_raw=14042,
        bent_adc_raw=20412,
    )
    assert valid.max_angle_deg == Decimal("80.00")

    with pytest.raises(ValidationError, match="bent_adc_raw must be strictly greater"):
        CalibrationChannelCreate(channel_id=1, flat_adc_raw=15000, bent_adc_raw=15000)

    with pytest.raises(ValidationError, match="max_angle_deg must be strictly greater"):
        CalibrationChannelCreate(
            channel_id=1,
            flat_adc_raw=14000,
            bent_adc_raw=18000,
            min_angle_deg=Decimal("50.00"),
            max_angle_deg=Decimal("40.00"),
        )


def test_calibration_create_rejects_duplicate_channels() -> None:
    ch = CalibrationChannelCreate(channel_id=3, flat_adc_raw=14000, bent_adc_raw=19000)
    with pytest.raises(ValidationError, match="Duplicate channel_id"):
        CalibrationCreate(
            glove_id=uuid4(),
            profile_name="Test Profile",
            channels=[ch, ch],
        )


def test_telemetry_sample_and_batch_validation() -> None:
    sample = TelemetrySampleIn(
        recorded_at=datetime.now(UTC),
        channel_id=3,
        glove_adc_raw=17731,
        glove_calibrated_norm=0.52,
        target_angle_deg=45.0,
        actual_angle_deg=42.5,
        servo_current_ma=185.0,
        servo_load_pct=22.5,
    )
    batch = TelemetryBatchCreate(samples=[sample])
    assert len(batch.samples) == 1

    with pytest.raises(ValidationError):
        TelemetryBatchCreate(samples=[])

    with pytest.raises(ValidationError):
        TelemetrySampleIn(
            recorded_at=datetime.now(UTC),
            channel_id=9,
            glove_adc_raw=17731,
            glove_calibrated_norm=0.52,
            target_angle_deg=45.0,
            actual_angle_deg=42.5,
            servo_current_ma=185.0,
            servo_load_pct=22.5,
        )
