"""Electrical & kinematic derivations from the 6-DoF Sensor Glove Assembly Guide & VNS BR-COMP-01.

All quantities below are computed dynamically from primary measured database columns
so base tables remain strictly in 3NF without redundant derived columns.
"""

from typing import Literal

SensorStatus = Literal["ok", "open_circuit", "short_fault"]

ADS1115_POSITIVE_FULL_SCALE = 32768.0


def adc_raw_to_volts(adc_raw: int, gain_fs_volts: float = 4.096) -> float:
    """Convert a signed 16-bit single-ended ADS1115 reading to volts.

    At GAIN_ONE (+/-4.096 V), 1 LSB = 4.096 / 32768 = 0.000125 V (0.125 mV).
    """
    return round(adc_raw * (gain_fs_volts / ADS1115_POSITIVE_FULL_SCALE), 4)


def volts_to_flex_resistance_ohms(
    volts: float,
    *,
    vdd_volts: float = 3.300,
    pullup_ohms: float = 22000.0,
    open_fault_volts: float = 3.150,
    short_fault_volts: float = 0.200,
) -> tuple[float | None, SensorStatus]:
    """Recover physical Spectra Symbol flex resistance from low-side divider voltage.

    Formula: R_flex = R_pullup * (V_AIN / (V_DD - V_AIN))
    Returns (resistance_ohms_or_None, sensor_status).
    """
    if volts >= open_fault_volts or volts >= vdd_volts:
        return None, "open_circuit"
    if volts <= short_fault_volts:
        return None, "short_fault"
    resistance = pullup_ohms * (volts / (vdd_volts - volts))
    return round(resistance, 1), "ok"


def compute_replay_error(target_angle_deg: float, actual_angle_deg: float) -> float:
    """Instantaneous replay error per VNS BR-COMP-01: E_replay(t) = |theta_target - theta_hand|."""
    return round(abs(target_angle_deg - actual_angle_deg), 4)
