import pytest

from app.core.electrical import (
    adc_raw_to_volts,
    compute_replay_error,
    volts_to_flex_resistance_ohms,
)


def test_adc_raw_to_volts_nominal_and_bounds() -> None:
    assert adc_raw_to_volts(0) == 0.0
    assert adc_raw_to_volts(16384) == 2.048
    assert adc_raw_to_volts(32767) == 4.0959
    # 14042 * (4.096 / 32768) = 1.75525 -> Python round-half-to-even = 1.7552
    assert adc_raw_to_volts(14042) == 1.7552
    assert adc_raw_to_volts(8192, gain_fs_volts=2.048) == 0.512


def test_volts_to_flex_resistance_ohms_ok() -> None:
    # Half of VDD (1.65 V) across equal divider -> R_flex == R_pullup (22000.0 Ohm)
    resistance, status = volts_to_flex_resistance_ohms(1.65)
    assert status == "ok"
    assert resistance == 22000.0


@pytest.mark.parametrize(
    ("volts", "expected_status"),
    [
        (3.150, "open_circuit"),
        (3.290, "open_circuit"),
        (3.300, "open_circuit"),
        (3.500, "open_circuit"),
        (0.200, "short_fault"),
        (0.050, "short_fault"),
        (0.000, "short_fault"),
    ],
)
def test_volts_to_flex_resistance_ohms_faults(volts: float, expected_status: str) -> None:
    resistance, status = volts_to_flex_resistance_ohms(volts)
    assert resistance is None
    assert status == expected_status


def test_compute_replay_error_is_symmetric_and_rounded() -> None:
    assert compute_replay_error(45.0, 45.0) == 0.0
    assert compute_replay_error(45.0, 42.5) == 2.5
    assert compute_replay_error(42.5, 45.0) == 2.5
    assert compute_replay_error(10.12345, 10.0) == 0.1235
