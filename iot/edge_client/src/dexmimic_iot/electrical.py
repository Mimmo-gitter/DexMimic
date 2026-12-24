"""Electrical & kinematic derivations matching backend/app/core/electrical.py exactly."""

from __future__ import annotations

from typing import Literal

SensorStatus = Literal["ok", "open_circuit", "short_fault"]

ADS1115_POSITIVE_FULL_SCALE = 32768.0
DEFAULT_GAIN_FS_VOLTS = 4.096
DEFAULT_VDD_VOLTS = 3.300
DEFAULT_PULLUP_OHMS = 22000.0
DEFAULT_OPEN_FAULT_VOLTS = 3.150
DEFAULT_SHORT_FAULT_VOLTS = 0.200


def adc_raw_to_volts(adc_raw: int, gain_fs_volts: float = DEFAULT_GAIN_FS_VOLTS) -> float:
    """Convert a signed 16-bit single-ended ADS1115 reading to volts.

    At GAIN_ONE (+/-4.096 V), 1 LSB = 4.096 / 32768 = 0.000125 V (0.125 mV).
    """
    return round(adc_raw * (gain_fs_volts / ADS1115_POSITIVE_FULL_SCALE), 4)


def volts_to_adc_raw(volts: float, gain_fs_volts: float = DEFAULT_GAIN_FS_VOLTS) -> int:
    """Convert divider voltage to clamped signed 16-bit single-ended ADS1115 counts."""
    counts = round(volts * (ADS1115_POSITIVE_FULL_SCALE / gain_fs_volts))
    return int(max(0, min(32767, counts)))


def volts_to_flex_resistance_ohms(
    volts: float,
    *,
    vdd_volts: float = DEFAULT_VDD_VOLTS,
    pullup_ohms: float = DEFAULT_PULLUP_OHMS,
    open_fault_volts: float = DEFAULT_OPEN_FAULT_VOLTS,
    short_fault_volts: float = DEFAULT_SHORT_FAULT_VOLTS,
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


def flex_resistance_to_volts(
    resistance_ohms: float,
    *,
    vdd_volts: float = DEFAULT_VDD_VOLTS,
    pullup_ohms: float = DEFAULT_PULLUP_OHMS,
) -> float:
    """Compute low-side divider node voltage V_AIN from flex resistance."""
    if resistance_ohms < 0:
        raise ValueError("resistance_ohms must be non-negative.")
    return round(vdd_volts * (resistance_ohms / (pullup_ohms + resistance_ohms)), 4)


def compute_replay_error(target_angle_deg: float, actual_angle_deg: float) -> float:
    """Instantaneous replay error per VNS BR-COMP-01: E_replay(t) = |theta_target - theta_hand|."""
    return round(abs(target_angle_deg - actual_angle_deg), 4)
